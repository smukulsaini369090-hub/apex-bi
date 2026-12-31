"""Non-destructive, reversible CleaningRecipe generator & atomic materializer."""

from __future__ import annotations

import re
import time
import uuid

import polars as pl

from contracts.models import (
    CleaningDiffSummary,
    CleaningRecipe,
    CleaningStep,
    DataHealthReport,
    DatasetProfile,
    SourceFormat,
)
from engine.errors import CleaningError
from engine.profiler import _parse_mixed_date_expr, profile_parquet
from engine.storage import (
    WorkspacePaths,
    atomic_write_parquet_df,
    get_workspace_lock,
    refresh_workspace_duckdb,
    utc_now_iso,
)

_CODE_STYLE_RE = re.compile(r"^[A-Za-z]{2,4}-\d+$")


def build_currency_expr(col_name: str) -> pl.Expr:
    """Vectorized currency parser supporting $, ₹, €, £, ¥, commas, (neg), and trailing -."""
    raw = pl.col(col_name).cast(pl.String).str.strip_chars()
    is_paren_neg = raw.str.starts_with("(") & raw.str.ends_with(")")
    is_trail_neg = raw.str.ends_with("-") & (~raw.str.starts_with("-"))
    cleaned = raw.str.replace_all(r"[$₹€£¥,\s()]", "").str.strip_chars_end("-")
    parsed = cleaned.cast(pl.Float64, strict=False)
    return pl.when(is_paren_neg | is_trail_neg).then(-parsed.abs()).otherwise(parsed)


def build_percentage_expr(col_name: str, *, scale: str = "ratio") -> pl.Expr:
    """Vectorized percentage parser ('15%' -> 0.15 ratio or 15.0 points)."""
    cleaned = pl.col(col_name).cast(pl.String).str.strip_chars().str.replace_all(r"[%\s,]", "")
    parsed = cleaned.cast(pl.Float64, strict=False)
    return parsed / 100.0 if scale == "ratio" else parsed


def _is_string_dtype(dtype: str) -> bool:
    return dtype in ("String", "Utf8", "Categorical")


def _looks_like_code_column(samples: list[str | int | float | bool | None]) -> bool:
    non_empty = [str(s).strip() for s in samples if s is not None and str(s).strip()]
    if not non_empty:
        return False
    hits = sum(1 for s in non_empty if _CODE_STYLE_RE.match(s))
    return hits / len(non_empty) >= 0.5


def generate_default_recipe(
    profile: DatasetProfile,
    health: DataHealthReport,
) -> CleaningRecipe:
    """Deterministically propose reversible cleaning steps from raw DatasetProfile."""
    steps: list[CleaningStep] = []
    findings_by_col: dict[str, set[str]] = {}
    for f in health.findings:
        if f.column_name:
            findings_by_col.setdefault(f.column_name, set()).add(f.finding_id.split("-", 1)[0])

    if profile.duplicate_row_count > 0:
        steps.append(
            CleaningStep(
                step_id="step-drop-duplicates",
                operation="drop_duplicates",
                column_name=None,
                enabled=True,
                reversible=True,
                rationale=(
                    f"Remove {profile.duplicate_row_count} exact duplicate row(s) "
                    "while preserving immutable raw.parquet."
                ),
                params={"keep": "any"},
                estimated_affected_rows=profile.duplicate_row_count,
            )
        )

    for col in profile.columns:
        tags = findings_by_col.get(col.name, set())
        is_str = _is_string_dtype(col.physical_dtype)

        if is_str and "ws" in tags:
            steps.append(
                CleaningStep(
                    step_id=f"step-trim-{col.name}",
                    operation="trim_whitespace",
                    column_name=col.name,
                    enabled=True,
                    reversible=True,
                    rationale=f"Trim leading/trailing whitespace in '{col.name}'.",
                    params={},
                    estimated_affected_rows=max(0, profile.row_count - col.null_count),
                )
            )

        if is_str and "case" in tags:
            mode = "upper" if _looks_like_code_column(col.sample_values) else "title"
            steps.append(
                CleaningStep(
                    step_id=f"step-case-{col.name}",
                    operation="standardize_casing",
                    column_name=col.name,
                    enabled=True,
                    reversible=True,
                    rationale=f"Unify mixed casing variants in '{col.name}' using {mode} case.",
                    params={"mode": mode},
                    estimated_affected_rows=max(0, profile.row_count - col.null_count),
                )
            )

        if is_str and col.semantic_type == "currency":
            steps.append(
                CleaningStep(
                    step_id=f"step-currency-{col.name}",
                    operation="parse_currency",
                    column_name=col.name,
                    enabled=True,
                    reversible=True,
                    rationale=(
                        f"Parse currency strings ($, ₹, €, commas, accounting negatives) "
                        f"in '{col.name}' to Float64."
                    ),
                    params={"target_dtype": "Float64"},
                    estimated_affected_rows=max(0, profile.row_count - col.null_count),
                )
            )

        if is_str and col.semantic_type == "percentage":
            steps.append(
                CleaningStep(
                    step_id=f"step-pct-{col.name}",
                    operation="coerce_type",
                    column_name=col.name,
                    enabled=True,
                    reversible=True,
                    rationale=f"Parse percentage strings in '{col.name}' to decimal ratio Float64.",
                    params={"source_semantic": "percentage", "scale": "ratio"},
                    estimated_affected_rows=max(0, profile.row_count - col.null_count),
                )
            )

        if is_str and col.semantic_type == "datetime":
            steps.append(
                CleaningStep(
                    step_id=f"step-date-{col.name}",
                    operation="normalize_dates",
                    column_name=col.name,
                    enabled=True,
                    reversible=True,
                    rationale=(
                        f"Normalize heterogeneous date formats in '{col.name}' "
                        f"({', '.join(col.detected_formats) or 'mixed'}) to ISO Date."
                    ),
                    params={"formats": ",".join(col.detected_formats)},
                    estimated_affected_rows=max(0, profile.row_count - col.null_count),
                )
            )

        if col.null_count > 0:
            strategy = "median" if col.numeric_stats is not None else "constant"
            fill_value = "Unknown" if strategy == "constant" else None
            steps.append(
                CleaningStep(
                    step_id=f"step-impute-{col.name}",
                    operation="impute_nulls",
                    column_name=col.name,
                    enabled=False,
                    reversible=True,
                    rationale=(
                        f"Optional null imputation for {col.null_count} missing value(s) "
                        f"in '{col.name}' (disabled by default to preserve raw truth)."
                    ),
                    params={"strategy": strategy, "fill_value": fill_value},
                    estimated_affected_rows=col.null_count,
                )
            )

        has_raw_outliers = col.numeric_stats is not None and col.numeric_stats.outlier_count > 0
        is_parsed_currency = is_str and col.semantic_type == "currency"
        if has_raw_outliers or is_parsed_currency:
            est_outliers = col.numeric_stats.outlier_count if col.numeric_stats is not None else 0
            outlier_rationale = (
                f"Flag {est_outliers} IQR outlier(s) in '{col.name}__is_outlier' "
                "without deleting rows."
                if has_raw_outliers
                else f"Flag post-parse IQR outliers in '{col.name}__is_outlier' "
                "without deleting rows."
            )
            drop_rationale = (
                f"Optional: exclude {est_outliers} IQR outlier row(s) from '{col.name}' "
                "(disabled by default)."
                if has_raw_outliers
                else f"Optional: exclude post-parse IQR outlier rows from '{col.name}' "
                "(disabled by default)."
            )
            steps.append(
                CleaningStep(
                    step_id=f"step-flag-outlier-{col.name}",
                    operation="flag_outliers",
                    column_name=col.name,
                    enabled=True,
                    reversible=True,
                    rationale=outlier_rationale,
                    params={"method": "iqr", "multiplier": 1.5},
                    estimated_affected_rows=est_outliers,
                )
            )
            steps.append(
                CleaningStep(
                    step_id=f"step-drop-outlier-{col.name}",
                    operation="drop_outliers",
                    column_name=col.name,
                    enabled=False,
                    reversible=True,
                    rationale=drop_rationale,
                    params={"method": "iqr", "multiplier": 1.5},
                    estimated_affected_rows=est_outliers,
                )
            )

    return CleaningRecipe(
        recipe_id=f"rcp_{uuid.uuid4().hex[:12]}",
        workspace_id=profile.workspace_id,
        source_version_hash=profile.dataset_version_hash,
        target_version_hash=None,
        steps=steps,
        diff_summary=None,
        updated_at=utc_now_iso(),
    )


def _count_total_nulls(df: pl.DataFrame, *, exclude_flags: bool = True) -> int:
    total = 0
    for col_name in df.columns:
        if exclude_flags and col_name.endswith("__is_outlier"):
            continue
        total += int(df.get_column(col_name).null_count())
    return total


def _apply_step(
    df: pl.DataFrame,
    step: CleaningStep,
    columns_modified: set[str],
    counters: dict[str, int],
) -> pl.DataFrame:
    if not step.enabled:
        return df

    op = step.operation
    col = step.column_name

    if op == "drop_duplicates":
        before = df.height
        df = df.unique(maintain_order=False)
        counters["duplicates_removed"] += max(0, before - df.height)
        return df

    if col is None or col not in df.columns:
        return df

    if op == "trim_whitespace":
        if df.schema[col] in (pl.String, pl.Utf8):
            df = df.with_columns(pl.col(col).str.strip_chars().alias(col))
            columns_modified.add(col)
        return df

    if op == "standardize_casing":
        if df.schema[col] in (pl.String, pl.Utf8):
            mode = str(step.params.get("mode", "title")).lower()
            base = pl.col(col).str.strip_chars()
            if mode == "upper":
                expr = base.str.to_uppercase()
            elif mode == "lower":
                expr = base.str.to_lowercase()
            else:
                expr = base.str.to_titlecase()
            df = df.with_columns(expr.alias(col))
            columns_modified.add(col)
        return df

    if op == "parse_currency":
        df = df.with_columns(build_currency_expr(col).alias(col))
        columns_modified.add(col)
        return df

    if op == "coerce_type":
        source_sem = str(step.params.get("source_semantic", "numeric"))
        if source_sem == "percentage":
            scale = str(step.params.get("scale", "ratio"))
            df = df.with_columns(build_percentage_expr(col, scale=scale).alias(col))
        else:
            target = str(step.params.get("target_dtype", "Float64"))
            dtype_map: dict[str, type[pl.DataType]] = {
                "Float64": pl.Float64,
                "Int64": pl.Int64,
                "String": pl.String,
            }
            target_pl = dtype_map.get(target, pl.Float64)
            df = df.with_columns(pl.col(col).cast(target_pl, strict=False).alias(col))
        columns_modified.add(col)
        return df

    if op == "normalize_dates":
        df = df.with_columns(_parse_mixed_date_expr(col).alias(col))
        columns_modified.add(col)
        return df

    if op == "impute_nulls":
        strategy = str(step.params.get("strategy", "median")).lower()
        dtype = df.schema[col]
        if dtype.is_numeric():
            if strategy == "mean":
                fill = df.get_column(col).mean()
            elif strategy == "constant":
                raw_fill = step.params.get("fill_value", 0.0)
                fill = float(raw_fill) if isinstance(raw_fill, (int, float)) else 0.0
            else:
                fill = df.get_column(col).median()
            if fill is not None:
                df = df.with_columns(pl.col(col).fill_null(fill).alias(col))
                columns_modified.add(col)
        elif dtype in (pl.String, pl.Utf8):
            if strategy == "mode":
                mode_series = df.get_column(col).drop_nulls().mode()
                fill_str = str(mode_series.item(0)) if mode_series.len() > 0 else "Unknown"
            else:
                raw_fill = step.params.get("fill_value")
                fill_str = str(raw_fill) if raw_fill is not None else "Unknown"
            df = df.with_columns(pl.col(col).fill_null(fill_str).alias(col))
            columns_modified.add(col)
        return df

    if op in ("flag_outliers", "drop_outliers"):
        if not df.schema[col].is_numeric():
            return df
        mult = (
            float(step.params.get("multiplier", 1.5))
            if isinstance(step.params.get("multiplier"), (int, float))
            else 1.5
        )
        s = df.get_column(col).cast(pl.Float64)
        q1 = s.quantile(0.25)
        q3 = s.quantile(0.75)
        if q1 is None or q3 is None:
            return df
        iqr = float(q3) - float(q1)
        if iqr <= 0:
            return df
        low = float(q1) - mult * iqr
        high = float(q3) + mult * iqr
        mask_expr = pl.col(col).is_not_null() & (
            (pl.col(col).cast(pl.Float64) < low) | (pl.col(col).cast(pl.Float64) > high)
        )
        if op == "flag_outliers":
            flag_col = f"{col}__is_outlier"
            df = df.with_columns(mask_expr.alias(flag_col))
            flagged = int(df.get_column(flag_col).sum())
            counters["outliers_flagged"] += flagged
            columns_modified.add(flag_col)
        else:
            df = df.filter(~mask_expr)
            columns_modified.add(col)
        return df

    return df


def apply_recipe_atomic(
    paths: WorkspacePaths,
    recipe: CleaningRecipe,
    *,
    dataset_name: str,
    source_format: SourceFormat,
    file_size_bytes: int,
    encoding: str,
    sheet_name: str | None,
    raw_profile: DatasetProfile,
    raw_health: DataHealthReport,
    reprofile: bool = True,
) -> tuple[CleaningRecipe, DatasetProfile, DataHealthReport]:
    """Re-materialize cleaned.parquet atomically from raw.parquet under per-workspace write lock."""
    if not paths.raw_parquet.is_file():
        raise CleaningError("Immutable raw.parquet is missing for this workspace.")

    t0 = time.perf_counter()
    df = pl.read_parquet(paths.raw_parquet)
    rows_before = df.height
    nulls_before = _count_total_nulls(df, exclude_flags=True)

    columns_modified: set[str] = set()
    counters: dict[str, int] = {"duplicates_removed": 0, "outliers_flagged": 0}

    # Deterministic ordering: whitespace -> casing -> parsing -> dedup -> impute -> outliers.
    order_rank = {
        "trim_whitespace": 1,
        "standardize_casing": 2,
        "parse_currency": 3,
        "coerce_type": 3,
        "normalize_dates": 3,
        "drop_duplicates": 4,
        "impute_nulls": 5,
        "flag_outliers": 6,
        "drop_outliers": 7,
    }
    ordered_steps = sorted(recipe.steps, key=lambda s: order_rank.get(s.operation, 99))
    for step in ordered_steps:
        df = _apply_step(df, step, columns_modified, counters)

    rows_after = df.height
    nulls_after = _count_total_nulls(df, exclude_flags=True)

    # Hold exclusive per-workspace write lock strictly during atomic swap + DuckDB view refresh.
    lock = get_workspace_lock(paths.workspace_id)
    with lock.write_lock():
        cleaned_hash = atomic_write_parquet_df(df, paths.cleaned_parquet)
        refresh_workspace_duckdb(paths)

    materialization_ms = round((time.perf_counter() - t0) * 1000.0, 2)

    if reprofile:
        cleaned_profile, cleaned_health = profile_parquet(
            paths.cleaned_parquet,
            workspace_id=paths.workspace_id,
            dataset_name=dataset_name,
            source_format=source_format,
            dataset_version_hash=cleaned_hash,
            file_size_bytes=file_size_bytes,
            encoding=encoding,
            sheet_name=sheet_name,
        )
    else:
        cleaned_profile = raw_profile
        cleaned_health = raw_health

    diff = CleaningDiffSummary(
        rows_before=rows_before,
        rows_after=rows_after,
        nulls_before=nulls_before,
        nulls_after=nulls_after,
        duplicates_removed=counters["duplicates_removed"],
        outliers_flagged=counters["outliers_flagged"],
        columns_modified=sorted(columns_modified),
        health_score_before=raw_health.overall_score,
        health_score_after=cleaned_health.overall_score,
        materialization_ms=materialization_ms,
    )

    updated_recipe = CleaningRecipe(
        recipe_id=recipe.recipe_id,
        workspace_id=paths.workspace_id,
        source_version_hash=raw_profile.dataset_version_hash,
        target_version_hash=cleaned_hash,
        steps=recipe.steps,
        diff_summary=diff,
        updated_at=utc_now_iso(),
    )
    return updated_recipe, cleaned_profile, cleaned_health
