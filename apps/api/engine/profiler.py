"""Vectorized Polars statistical profiler and weighted 0-100 Data Health scorer.

Strictly avoids ``.to_pandas()`` and full-column Python loops for bounded RAM
and sub-5s profiling on 1,000,000-row datasets.
"""

from __future__ import annotations

import math
import re
import time
from pathlib import Path
from typing import Literal

import polars as pl

from contracts.models import (
    ColumnProfile,
    DataHealthReport,
    DatasetProfile,
    HealthDimension,
    HealthFinding,
    HealthGrade,
    NumericStats,
    PIIType,
    PIIWarning,
    SemanticType,
    SourceFormat,
    TimeGranularity,
    ValueFrequency,
)
from engine.storage import utc_now_iso

# Vectorized regex detectors (Rust regex engine inside Polars — no Python loops).
CURRENCY_STR_REGEX = r"^\s*\(?[+\-]?\s*[$₹€£¥]\s*[\d,]+(?:\.\d+)?\s*\)?\-?\s*$"
CURRENCY_PLAIN_COMMA_REGEX = r"^\s*\(?[+\-]?\d{1,3}(?:,\d{3})+(?:\.\d+)?\)?\-?\s*$"
PERCENT_STR_REGEX = r"^\s*[+\-]?\d+(?:\.\d+)?\s*%\s*$"
NUMERIC_STR_REGEX = r"^\s*[+\-]?\d+(?:\.\d+)?\s*$"

ISO_DATETIME_REGEX = (
    r"^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:?\d{2})?$"
)
ISO_DATE_REGEX = r"^\d{4}-\d{2}-\d{2}$"
DMY_SLASH_REGEX = r"^(?:0?[1-9]|[12]\d|3[01])/(?:0?[1-9]|1[0-2])/\d{4}$"
DMY_DASH_REGEX = r"^(?:0?[1-9]|[12]\d|3[01])-(?:0?[1-9]|1[0-2])-\d{4}$"
YMD_SLASH_REGEX = r"^\d{4}/(?:0?[1-9]|1[0-2])/(?:0?[1-9]|[12]\d|3[01])$"

PII_PATTERNS: tuple[tuple[PIIType, str, Literal["low", "medium", "high", "critical"]], ...] = (
    ("email", r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}", "high"),
    ("phone", r"^\s*\+?\d[\d\s\-().]{8,18}\d\s*$", "high"),
    ("credit_card", r"^\s*(?:\d[ \-]*?){13,19}\s*$", "critical"),
    ("ssn", r"^\s*\d{3}-\d{2}-\d{4}\s*$", "critical"),
    ("ip_address", r"^\s*(?:\d{1,3}\.){3}\d{1,3}\s*$", "medium"),
)

_CURRENCY_NAME_HINTS = (
    "revenue",
    "price",
    "cost",
    "amount",
    "salary",
    "mrr",
    "arr",
    "budget",
    "forecast",
    "profit",
    "spend",
    "fee",
    "tax",
    "balance",
    "sales",
    "income",
    "expense",
)
_PERCENT_NAME_HINTS = ("rate", "pct", "percent", "margin", "ratio", "discount", "share")
_ID_NAME_RE = re.compile(r"(?:^id$|_id$|uuid|sku|_code$|entry_id|order_id|account_id|user_id)")
_GEO_NAME_RE = re.compile(
    r"(?:country|region|city|state|province|postal|zip|territory|continent|latitude|longitude)"
)
_TIME_NAME_RE = re.compile(r"(?:date|time|timestamp|_at$|period|quarter|month|year)")

_BOOL_LITERALS = frozenset({"true", "false", "yes", "no", "y", "n", "t", "f", "0", "1"})
_TOP_K = 5


def _safe_float(value: object, default: float = 0.0) -> float:
    if isinstance(value, bool) or value is None:
        return default
    if isinstance(value, (int, float)):
        num = float(value)
        return num if math.isfinite(num) else default
    if isinstance(value, str):
        try:
            num = float(value)
            return num if math.isfinite(num) else default
        except ValueError:
            return default
    return default


def _safe_opt_float(value: object) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        num = float(value)
        return num if math.isfinite(num) else None
    if isinstance(value, str):
        try:
            num = float(value)
            return num if math.isfinite(num) else None
        except ValueError:
            return None
    return None


def _redact_pii_sample(value: str, pii_type: PIIType) -> str:
    text = value.strip()
    if pii_type == "email" and "@" in text:
        local, domain = text.split("@", 1)
        head = local[:1] if local else "*"
        return f"{head}***@{domain}"
    if pii_type == "phone":
        digits = [c for c in text if c.isdigit()]
        tail = "".join(digits[-4:]) if len(digits) >= 4 else "****"
        return f"***-***-{tail}"
    if pii_type == "credit_card":
        digits = [c for c in text if c.isdigit()]
        tail = "".join(digits[-4:]) if len(digits) >= 4 else "****"
        return f"****-****-****-{tail}"
    if pii_type == "ssn":
        return f"***-**-{text[-4:]}" if len(text) >= 4 else "***-**-****"
    return f"{text[:3]}***.***" if len(text) > 3 else "***"


def _is_numeric_dtype(dtype: pl.DataType) -> bool:
    return dtype.is_numeric()


def _is_temporal_dtype(dtype: pl.DataType) -> bool:
    return dtype in (pl.Date, pl.Datetime) or isinstance(dtype, pl.Datetime)


def _is_string_dtype(dtype: pl.DataType) -> bool:
    return dtype in (pl.String, pl.Utf8, pl.Categorical)


def _parse_mixed_date_expr(col_name: str) -> pl.Expr:
    """Vectorized coalesced multi-format date parser (returns Date, nulls if unparseable)."""
    trimmed = pl.col(col_name).cast(pl.String).str.strip_chars()
    # Extract YYYY-MM-DD prefix cleanly for ISO datetimes (avoids timezone offset failures).
    iso_prefix = trimmed.str.extract(r"^(\d{4}-\d{2}-\d{2})(?:[T ]|$)", 1)
    return pl.coalesce(
        [
            iso_prefix.str.to_date(format="%Y-%m-%d", strict=False),
            trimmed.str.to_date(format="%Y/%m/%d", strict=False),
            trimmed.str.to_date(format="%d/%m/%Y", strict=False),
            trimmed.str.to_date(format="%d-%m-%Y", strict=False),
            trimmed.str.to_date(format="%m/%d/%Y", strict=False),
        ]
    )


def _compute_time_series_meta(
    df: pl.DataFrame,
    time_columns: list[str],
) -> tuple[str | None, TimeGranularity | None, int]:
    """Identify primary time dimension, median granularity, and calendar gap count."""
    if not time_columns:
        return None, None, 0

    best_col = time_columns[0]
    for col in time_columns:
        if _TIME_NAME_RE.search(col.lower()):
            best_col = col
            break

    dtype = df.schema[best_col]
    if _is_temporal_dtype(dtype):
        ts_series = df.get_column(best_col).cast(pl.Date, strict=False)
    else:
        ts_series = df.select(_parse_mixed_date_expr(best_col).alias("_d")).get_column("_d")

    unique_dates = ts_series.drop_nulls().unique().sort()
    if unique_dates.len() < 3:
        return best_col, "day" if unique_dates.len() >= 1 else None, 0

    diffs_days = unique_dates.diff().dt.total_days().drop_nulls()
    if diffs_days.len() == 0:
        return best_col, "day", 0

    median_step = _safe_float(diffs_days.median(), 1.0)
    if median_step <= 0:
        return best_col, "day", 0

    if median_step <= 1.5:
        granularity: TimeGranularity = "day"
    elif median_step <= 10.0:
        granularity = "week"
    elif median_step <= 45.0:
        granularity = "month"
    elif median_step <= 120.0:
        granularity = "quarter"
    else:
        granularity = "year"

    gap_count = int((diffs_days > max(median_step * 2.0, median_step + 1.0)).sum())
    return best_col, granularity, gap_count


def _detect_column_metrics(
    series: pl.Series,
    row_count: int,
    *,
    pii_warnings: list[PIIWarning],
) -> tuple[ColumnProfile, dict[str, int]]:
    """Compute vectorized statistical + semantic profile for a single Polars Series."""
    col_name = series.name
    lower_name = col_name.lower()
    dtype = series.dtype
    null_count = int(series.null_count())
    non_null_count = max(0, row_count - null_count)
    null_rate = round(null_count / row_count, 6) if row_count > 0 else 0.0
    distinct_count = int(series.n_unique()) - (1 if null_count > 0 else 0)
    distinct_count = max(0, distinct_count)
    cardinality_ratio = (
        round(min(1.0, distinct_count / non_null_count), 6) if non_null_count > 0 else 0.0
    )

    quality_flags: dict[str, int] = {
        "whitespace_rows": 0,
        "case_collision_variants": 0,
        "mixed_date_formats": 0,
        "unparsed_currency_or_date": 0,
        "outliers": 0,
    }

    # Bound sample preview to 5 items; mask if PII matched.
    raw_samples = series.head(5).to_list()
    numeric_stats: NumericStats | None = None
    top_values: list[ValueFrequency] = []
    min_date: str | None = None
    max_date: str | None = None
    detected_formats: list[str] = []
    semantic_type: SemanticType = "free_text"

    if dtype == pl.Boolean:
        semantic_type = "boolean"
        if non_null_count > 0:
            vc = series.drop_nulls().value_counts(sort=True).head(_TOP_K)
            for val, cnt in vc.iter_rows():
                top_values.append(
                    ValueFrequency(
                        value=str(val),
                        count=int(cnt),
                        ratio=round(int(cnt) / non_null_count, 6),
                    )
                )

    elif _is_numeric_dtype(dtype):
        if _ID_NAME_RE.search(lower_name) and cardinality_ratio >= 0.85:
            semantic_type = "identifier"
        elif any(h in lower_name for h in _CURRENCY_NAME_HINTS):
            semantic_type = "currency"
        elif any(h in lower_name for h in _PERCENT_NAME_HINTS):
            semantic_type = "percentage"
        elif dtype.is_integer() and distinct_count <= 25:
            semantic_type = "numeric_discrete"
        else:
            semantic_type = "numeric_continuous"

        if non_null_count > 0:
            non_null = series.drop_nulls().cast(pl.Float64)
            agg = non_null.to_frame("_v").select(
                pl.col("_v").min().alias("min"),
                pl.col("_v").max().alias("max"),
                pl.col("_v").mean().alias("mean"),
                pl.col("_v").median().alias("median"),
                pl.col("_v").std().alias("std"),
                pl.col("_v").quantile(0.05).alias("p5"),
                pl.col("_v").quantile(0.25).alias("p25"),
                pl.col("_v").quantile(0.75).alias("p75"),
                pl.col("_v").quantile(0.95).alias("p95"),
                pl.col("_v").skew().alias("skew"),
            )
            stats_row = agg.row(0, named=True)
            p25 = _safe_float(stats_row["p25"])
            p75 = _safe_float(stats_row["p75"])
            iqr = p75 - p25
            outlier_count = 0
            if iqr > 0:
                lower_fence = p25 - 1.5 * iqr
                upper_fence = p75 + 1.5 * iqr
                outlier_count = int(((non_null < lower_fence) | (non_null > upper_fence)).sum())
            quality_flags["outliers"] = outlier_count

            numeric_stats = NumericStats(
                min=round(_safe_float(stats_row["min"]), 6),
                max=round(_safe_float(stats_row["max"]), 6),
                mean=round(_safe_float(stats_row["mean"]), 6),
                median=round(_safe_float(stats_row["median"]), 6),
                std=round(max(0.0, _safe_float(stats_row["std"])), 6),
                p5=round(_safe_float(stats_row["p5"]), 6),
                p25=round(p25, 6),
                p75=round(p75, 6),
                p95=round(_safe_float(stats_row["p95"]), 6),
                skewness=_safe_opt_float(stats_row["skew"]),
                outlier_count=outlier_count,
            )

    elif _is_temporal_dtype(dtype):
        semantic_type = "datetime"
        if non_null_count > 0:
            s_min = series.min()
            s_max = series.max()
            min_date = str(s_min) if s_min is not None else None
            max_date = str(s_max) if s_max is not None else None
            detected_formats.append(str(dtype))

    elif _is_string_dtype(dtype):
        str_series = series.cast(pl.String)
        non_null_str = str_series.drop_nulls()
        if non_null_count > 0:
            # Vectorized whitespace & casing consistency checks.
            trimmed = non_null_str.str.strip_chars()
            ws_count = int((non_null_str != trimmed).sum())
            quality_flags["whitespace_rows"] = ws_count

            # Check semantic regex hits across the column (Rust vectorized).
            n = non_null_str.len()
            curr_hits = int(trimmed.str.contains(CURRENCY_STR_REGEX).sum())
            plain_comma_hits = int(trimmed.str.contains(CURRENCY_PLAIN_COMMA_REGEX).sum())
            pct_hits = int(trimmed.str.contains(PERCENT_STR_REGEX).sum())
            num_hits = int(trimmed.str.contains(NUMERIC_STR_REGEX).sum())
            date_iso_hits = int(trimmed.str.contains(ISO_DATE_REGEX).sum())
            date_dt_hits = int(trimmed.str.contains(ISO_DATETIME_REGEX).sum())
            date_dmy_slash = int(trimmed.str.contains(DMY_SLASH_REGEX).sum())
            date_dmy_dash = int(trimmed.str.contains(DMY_DASH_REGEX).sum())
            date_ymd_slash = int(trimmed.str.contains(YMD_SLASH_REGEX).sum())
            any_date_hits = (
                date_iso_hits + date_dt_hits + date_dmy_slash + date_dmy_dash + date_ymd_slash
            )

            # Format tracking for consistency scoring.
            fmt_count = 0
            if date_iso_hits > 0:
                detected_formats.append("YYYY-MM-DD")
                fmt_count += 1
            if date_dt_hits > 0:
                detected_formats.append("ISO-8601-datetime")
                fmt_count += 1
            if date_dmy_slash > 0:
                detected_formats.append("DD/MM/YYYY")
                fmt_count += 1
            if date_dmy_dash > 0:
                detected_formats.append("DD-MM-YYYY")
                fmt_count += 1
            if date_ymd_slash > 0:
                detected_formats.append("YYYY/MM/DD")
                fmt_count += 1

            # Check PII patterns vectorized (skip obvious numeric-only columns for speed).
            sample_mask_pii: PIIType | None = None
            if any_date_hits < n * 0.5 and (curr_hits + num_hits) < n * 0.8:
                for pii_type, pattern, severity in PII_PATTERNS:
                    # Skip phone regex on tiny short codes; keep accurate.
                    if (
                        pii_type == "email"
                        and "@" not in "".join(str(x or "") for x in raw_samples)
                        and "mail" not in lower_name
                        and int(trimmed.str.contains("@", literal=True).sum()) == 0
                    ):
                        continue
                    if pii_type == "credit_card" and not any(
                        k in lower_name for k in ("card", "cc", "pan", "payment")
                    ):
                        continue
                    if pii_type == "ssn" and "ssn" not in lower_name and "social" not in lower_name:
                        continue
                    hits = int(trimmed.str.contains(pattern).sum())
                    if hits > 0 and (
                        hits / n >= 0.05 or pii_type in ("email", "ssn", "credit_card")
                    ):
                        sample_match = trimmed.filter(trimmed.str.contains(pattern)).head(1)
                        redacted = (
                            _redact_pii_sample(str(sample_match.item()), pii_type)
                            if sample_match.len() > 0
                            else "***"
                        )
                        pii_warnings.append(
                            PIIWarning(
                                column_name=col_name,
                                pii_type=pii_type,
                                match_count=hits,
                                sample_redacted=redacted,
                                severity=severity,
                            )
                        )
                        if sample_mask_pii is None:
                            sample_mask_pii = pii_type

            if sample_mask_pii is not None:
                raw_samples = [
                    _redact_pii_sample(str(v), sample_mask_pii) if v is not None else None
                    for v in raw_samples
                ]

            if curr_hits / n >= 0.25 or (
                (curr_hits + plain_comma_hits + num_hits) / n >= 0.70
                and any(h in lower_name for h in _CURRENCY_NAME_HINTS)
            ):
                semantic_type = "currency"
                detected_formats.append("currency_string")
                quality_flags["unparsed_currency_or_date"] = max(
                    0, n - (curr_hits + plain_comma_hits + num_hits)
                )
            elif pct_hits / n >= 0.50:
                semantic_type = "percentage"
                detected_formats.append("percentage_string")
                quality_flags["unparsed_currency_or_date"] = max(0, n - pct_hits)
            elif any_date_hits / n >= 0.60:
                semantic_type = "datetime"
                if fmt_count > 1:
                    quality_flags["mixed_date_formats"] = fmt_count
                quality_flags["unparsed_currency_or_date"] = max(0, n - any_date_hits)
                parsed_dates = (
                    non_null_str.to_frame(col_name)
                    .select(_parse_mixed_date_expr(col_name).alias("_d"))["_d"]
                    .drop_nulls()
                )
                if parsed_dates.len() > 0:
                    min_date = str(parsed_dates.min())
                    max_date = str(parsed_dates.max())
            elif _GEO_NAME_RE.search(lower_name):
                semantic_type = "geo"
            elif _ID_NAME_RE.search(lower_name) and cardinality_ratio >= 0.85:
                semantic_type = "identifier"
            else:
                # Check boolean literal set on low cardinality strings.
                lower_distinct = trimmed.str.to_lowercase().unique()
                if lower_distinct.len() <= 4 and set(lower_distinct.to_list()).issubset(
                    _BOOL_LITERALS
                ):
                    semantic_type = "boolean"
                else:
                    mean_len = _safe_float(trimmed.str.len_chars().mean(), 0.0)
                    if distinct_count <= 200 or (cardinality_ratio <= 0.25 and mean_len <= 40):
                        semantic_type = "categorical"
                        # Detect casing collisions (e.g. "North" vs " north " vs "NORTH").
                        u_trimmed = trimmed.n_unique()
                        u_lower = trimmed.str.to_lowercase().n_unique()
                        if u_trimmed > u_lower:
                            quality_flags["case_collision_variants"] = int(u_trimmed - u_lower)
                    elif mean_len > 36:
                        semantic_type = "free_text"
                    else:
                        semantic_type = "categorical" if cardinality_ratio < 0.5 else "free_text"

            # Populate top-K frequencies for categorical / geo / boolean columns.
            if semantic_type in ("categorical", "geo", "boolean") and distinct_count <= 10_000:
                vc = trimmed.value_counts(sort=True).head(_TOP_K)
                for val, cnt in vc.iter_rows():
                    top_values.append(
                        ValueFrequency(
                            value=str(val) if val is not None else None,
                            count=int(cnt),
                            ratio=round(int(cnt) / n, 6),
                        )
                    )

    # Ensure sample_values strictly respect JsonScalar types and max_length=5.
    normalized_samples: list[str | int | float | bool | None] = []
    for item in raw_samples[:5]:
        if item is None or isinstance(item, (str, bool, int)):
            normalized_samples.append(item)
        elif isinstance(item, float):
            normalized_samples.append(round(item, 6) if math.isfinite(item) else None)
        else:
            normalized_samples.append(str(item))

    profile = ColumnProfile(
        name=col_name,
        physical_dtype=str(dtype),
        semantic_type=semantic_type,
        null_count=null_count,
        null_rate=null_rate,
        distinct_count=distinct_count,
        cardinality_ratio=cardinality_ratio,
        sample_values=normalized_samples,
        numeric_stats=numeric_stats,
        top_values=top_values,
        min_date=min_date,
        max_date=max_date,
        detected_formats=detected_formats,
    )
    return profile, quality_flags


def _compute_grade(score: float) -> HealthGrade:
    if score >= 90.0:
        return "A"
    if score >= 80.0:
        return "B"
    if score >= 70.0:
        return "C"
    if score >= 60.0:
        return "D"
    return "F"


def profile_parquet(
    parquet_path: Path,
    *,
    workspace_id: str,
    dataset_name: str,
    source_format: SourceFormat,
    dataset_version_hash: str,
    file_size_bytes: int,
    encoding: str = "utf-8",
    sheet_name: str | None = None,
) -> tuple[DatasetProfile, DataHealthReport]:
    """Profile a Parquet file vectorized in Polars and compute its 0-100 Health Report."""
    t0 = time.perf_counter()
    df = pl.read_parquet(parquet_path)
    row_count = df.height
    col_count = df.width

    # Exact duplicate count computed vectorized in Rust (fast even at 1M rows).
    unique_count = int(df.unique(maintain_order=False).height) if row_count > 0 else 0
    duplicate_row_count = max(0, row_count - unique_count)
    duplicate_row_rate = round(duplicate_row_count / row_count, 6) if row_count > 0 else 0.0

    columns: list[ColumnProfile] = []
    pii_warnings: list[PIIWarning] = []
    time_cols: list[str] = []

    findings: list[HealthFinding] = []
    consistency_affected: list[str] = []
    validity_affected: list[str] = []
    completeness_affected: list[str] = []

    total_cells = max(1, row_count * max(1, col_count))
    total_nulls = 0
    consistency_penalty = 0.0
    validity_penalty = 0.0

    for col_name in df.columns:
        # Internal flag columns added by cleaner should not drag down health metrics.
        is_internal_flag = col_name.endswith("__is_outlier")
        series = df.get_column(col_name)
        col_prof, flags = _detect_column_metrics(series, row_count, pii_warnings=pii_warnings)
        columns.append(col_prof)

        if is_internal_flag:
            continue

        if col_prof.semantic_type == "datetime":
            time_cols.append(col_name)

        total_nulls += col_prof.null_count
        if col_prof.null_count > 0:
            completeness_affected.append(col_name)
            if col_prof.null_rate >= 0.05:
                findings.append(
                    HealthFinding(
                        finding_id=f"nulls-{col_name}",
                        dimension="completeness",
                        severity="critical" if col_prof.null_rate >= 0.25 else "warning",
                        column_name=col_name,
                        message=(
                            f"Column '{col_name}' contains {col_prof.null_count} nulls "
                            f"({col_prof.null_rate * 100:.1f}%)."
                        ),
                        affected_count=col_prof.null_count,
                        recommended_action="Optionally enable null imputation in CleaningRecipe.",
                    )
                )

        if flags["whitespace_rows"] > 0:
            consistency_affected.append(col_name)
            consistency_penalty += min(12.0, (flags["whitespace_rows"] / max(1, row_count)) * 40.0)
            findings.append(
                HealthFinding(
                    finding_id=f"ws-{col_name}",
                    dimension="consistency",
                    severity="warning",
                    column_name=col_name,
                    message=(
                        f"Column '{col_name}' has {flags['whitespace_rows']} values "
                        "with leading/trailing whitespace."
                    ),
                    affected_count=flags["whitespace_rows"],
                    recommended_action="Enable trim_whitespace step.",
                )
            )

        if flags["case_collision_variants"] > 0:
            if col_name not in consistency_affected:
                consistency_affected.append(col_name)
            consistency_penalty += min(15.0, flags["case_collision_variants"] * 4.0)
            findings.append(
                HealthFinding(
                    finding_id=f"case-{col_name}",
                    dimension="consistency",
                    severity="warning",
                    column_name=col_name,
                    message=(
                        f"Column '{col_name}' has {flags['case_collision_variants']} "
                        "mixed-casing category variant(s)."
                    ),
                    affected_count=flags["case_collision_variants"],
                    recommended_action="Enable standardize_casing step.",
                )
            )

        if flags["mixed_date_formats"] > 1:
            if col_name not in consistency_affected:
                consistency_affected.append(col_name)
            consistency_penalty += min(20.0, (flags["mixed_date_formats"] - 1) * 10.0)
            findings.append(
                HealthFinding(
                    finding_id=f"datefmt-{col_name}",
                    dimension="consistency",
                    severity="warning",
                    column_name=col_name,
                    message=(
                        f"Column '{col_name}' mixes {flags['mixed_date_formats']} date formats "
                        f"({', '.join(col_prof.detected_formats)})."
                    ),
                    affected_count=row_count - col_prof.null_count,
                    recommended_action="Enable normalize_dates step.",
                )
            )

        if flags["unparsed_currency_or_date"] > 0:
            validity_affected.append(col_name)
            validity_penalty += min(
                20.0, (flags["unparsed_currency_or_date"] / max(1, row_count)) * 100.0
            )
            findings.append(
                HealthFinding(
                    finding_id=f"parse-{col_name}",
                    dimension="validity",
                    severity="warning",
                    column_name=col_name,
                    message=(
                        f"Column '{col_name}' has {flags['unparsed_currency_or_date']} "
                        "values not matching expected semantic format."
                    ),
                    affected_count=flags["unparsed_currency_or_date"],
                    recommended_action="Inspect malformed values after coercion.",
                )
            )

        # Raw string currency/percentage columns also count toward validity penalty until parsed.
        if _is_string_dtype(df.schema[col_name]) and col_prof.semantic_type in (
            "currency",
            "percentage",
        ):
            if col_name not in validity_affected:
                validity_affected.append(col_name)
            validity_penalty += 10.0
            findings.append(
                HealthFinding(
                    finding_id=f"strnum-{col_name}",
                    dimension="validity",
                    severity="warning",
                    column_name=col_name,
                    message=(
                        f"Column '{col_name}' stores {col_prof.semantic_type} values as strings."
                    ),
                    affected_count=row_count - col_prof.null_count,
                    recommended_action="Enable parse_currency / coerce_type step.",
                )
            )

        if flags["outliers"] > 0:
            if col_name not in validity_affected:
                validity_affected.append(col_name)
            outlier_ratio = flags["outliers"] / max(1, row_count)
            validity_penalty += min(12.0, outlier_ratio * 80.0)
            findings.append(
                HealthFinding(
                    finding_id=f"outlier-{col_name}",
                    dimension="validity",
                    severity="info" if outlier_ratio < 0.02 else "warning",
                    column_name=col_name,
                    message=(
                        f"Column '{col_name}' contains {flags['outliers']} IQR outlier(s) "
                        f"({outlier_ratio * 100:.2f}%)."
                    ),
                    affected_count=flags["outliers"],
                    recommended_action=(
                        "Flag outliers (rows kept intact unless drop_outliers enabled)."
                    ),
                )
            )

    primary_time_col, granularity, gap_count = _compute_time_series_meta(df, time_cols)

    # Duplicate finding.
    if duplicate_row_count > 0:
        findings.append(
            HealthFinding(
                finding_id="dup-rows",
                dimension="uniqueness",
                severity="critical" if duplicate_row_rate >= 0.05 else "warning",
                column_name=None,
                message=(
                    f"Detected {duplicate_row_count} exact duplicate rows "
                    f"({duplicate_row_rate * 100:.2f}%)."
                ),
                affected_count=duplicate_row_count,
                recommended_action="Enable drop_duplicates step in CleaningRecipe.",
            )
        )

    if gap_count > 0 and primary_time_col is not None:
        findings.append(
            HealthFinding(
                finding_id=f"timegap-{primary_time_col}",
                dimension="timeliness",
                severity="info",
                column_name=primary_time_col,
                message=(
                    f"Detected {gap_count} calendar gap(s) in '{primary_time_col}' "
                    f"({granularity or 'unknown'} series)."
                ),
                affected_count=gap_count,
                recommended_action="Review missing periods before time-series forecasting.",
            )
        )

    for w in pii_warnings:
        findings.append(
            HealthFinding(
                finding_id=f"pii-{w.column_name}-{w.pii_type}",
                dimension="validity",
                severity="info",
                column_name=w.column_name,
                message=(
                    f"Potential {w.pii_type} PII detected in '{w.column_name}' "
                    f"({w.match_count} matches; sample {w.sample_redacted})."
                ),
                affected_count=w.match_count,
                recommended_action="Avoid exposing raw PII in LLM prompts or public exports.",
            )
        )

    completeness_score = round(max(0.0, min(100.0, (1.0 - total_nulls / total_cells) * 100.0)), 2)
    consistency_score = round(max(0.0, min(100.0, 100.0 - consistency_penalty)), 2)
    uniqueness_score = round(max(0.0, min(100.0, (1.0 - duplicate_row_rate) * 100.0)), 2)
    validity_score = round(max(0.0, min(100.0, 100.0 - validity_penalty)), 2)
    if primary_time_col is not None:
        timeliness_score = round(max(0.0, min(100.0, 100.0 - min(40.0, gap_count * 2.5))), 2)
        timeliness_summary = (
            f"Primary time column '{primary_time_col}' ({granularity}) with {gap_count} gap(s)."
        )
    else:
        timeliness_score = 90.0
        timeliness_summary = "No temporal column detected; neutral baseline applied."

    dimensions = [
        HealthDimension(
            name="completeness",
            score=completeness_score,
            weight=0.25,
            summary=f"{total_nulls} null cells across {total_cells} total cells.",
            affected_columns=completeness_affected,
        ),
        HealthDimension(
            name="consistency",
            score=consistency_score,
            weight=0.20,
            summary=(
                "Consistent formatting detected."
                if not consistency_affected
                else f"Formatting drift across {len(consistency_affected)} column(s)."
            ),
            affected_columns=consistency_affected,
        ),
        HealthDimension(
            name="uniqueness",
            score=uniqueness_score,
            weight=0.20,
            summary=(
                f"{duplicate_row_count} exact duplicate row(s) ({duplicate_row_rate * 100:.2f}%)."
            ),
            affected_columns=[],
        ),
        HealthDimension(
            name="validity",
            score=validity_score,
            weight=0.20,
            summary=(
                "Column formats and distributions look valid."
                if not validity_affected
                else f"Type/outlier notices across {len(validity_affected)} column(s)."
            ),
            affected_columns=validity_affected,
        ),
        HealthDimension(
            name="timeliness",
            score=timeliness_score,
            weight=0.15,
            summary=timeliness_summary,
            affected_columns=[primary_time_col] if primary_time_col else [],
        ),
    ]

    overall_score = round(sum(d.score * d.weight for d in dimensions), 2)
    now_iso = utc_now_iso()
    duration_ms = round((time.perf_counter() - t0) * 1000.0, 2)

    profile = DatasetProfile(
        workspace_id=workspace_id,
        dataset_name=dataset_name,
        source_format=source_format,
        dataset_version_hash=dataset_version_hash,
        sheet_name=sheet_name,
        row_count=row_count,
        column_count=col_count,
        file_size_bytes=file_size_bytes,
        duplicate_row_count=duplicate_row_count,
        duplicate_row_rate=duplicate_row_rate,
        encoding=encoding,
        has_time_dimension=primary_time_col is not None,
        primary_time_column=primary_time_col,
        time_granularity=granularity,
        time_gap_count=gap_count,
        columns=columns,
        pii_warnings=pii_warnings,
        profiled_at=now_iso,
        profile_duration_ms=duration_ms,
    )

    health = DataHealthReport(
        workspace_id=workspace_id,
        dataset_version_hash=dataset_version_hash,
        overall_score=overall_score,
        grade=_compute_grade(overall_score),
        dimensions=dimensions,
        findings=findings,
        evaluated_at=now_iso,
    )

    return profile, health
