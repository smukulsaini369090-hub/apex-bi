"""Deterministic univariate (MAD) and multivariate (Isolation Forest) anomaly detection."""

from __future__ import annotations

import math
import time
import uuid
from typing import Literal

import numpy as np
from sklearn.ensemble import IsolationForest
from sklearn.impute import SimpleImputer
from sklearn.preprocessing import RobustScaler

from contracts.models import (
    AnomalyDetector,
    AnomalyDirection,
    AnomalyPoint,
    DatasetProfile,
    GlobalFilter,
    LineageMeta,
    QueryRequest,
    SeverityLevel,
)
from engine.errors import InvalidRequestError
from engine.root_cause import RootCauseResult, run_period_pair_root_cause
from engine.sql_sandbox import execute_sandboxed_sql, load_filtered_polars_df
from engine.storage import WorkspacePaths, load_workspace_meta, open_ephemeral_duckdb, utc_now_iso

AnomalyGranularity = Literal["day", "week", "month", "quarter"]
_ALLOWED_GRANULARITIES = {"day", "week", "month", "quarter"}
_MAX_ISO_ROWS = 20_000


def _quote_ident(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _safe_float(val: object, fallback: float = 0.0) -> float:
    if isinstance(val, bool) or val is None:
        return fallback
    if isinstance(val, (int, float)):
        f = float(val)
        return f if math.isfinite(f) else fallback
    if isinstance(val, str):
        try:
            f = float(val)
            return f if math.isfinite(f) else fallback
        except ValueError:
            return fallback
    return fallback


def _severity_from_z(score: float) -> SeverityLevel:
    if score >= 8.0:
        return "critical"
    if score >= 5.5:
        return "high"
    if score >= 4.2:
        return "medium"
    return "low"


def _severity_from_rank(idx: int, total: int) -> SeverityLevel:
    if total <= 1:
        return "high"
    ratio = idx / max(1, total - 1)
    if ratio <= 0.1:
        return "critical"
    if ratio <= 0.35:
        return "high"
    if ratio <= 0.7:
        return "medium"
    return "low"


def _validate_col_exists(paths: WorkspacePaths, column: str, code: str) -> set[str]:
    with open_ephemeral_duckdb(paths, view="cleaned", memory_limit_mb=256) as conn:
        valid_cols = {str(r[0]) for r in conn.execute("DESCRIBE dataset_cleaned").fetchall()}
    if column not in valid_cols:
        raise InvalidRequestError(f"Unknown column '{column}'.", code=code)
    return valid_cols


def _robust_scale(values: np.ndarray, global_vals: np.ndarray) -> tuple[float, float]:
    """Return (median, scale) with safe MAD -> IQR/1.349 -> std -> floor fallback."""
    med = float(np.median(values))
    mad = float(np.median(np.abs(values - med)))
    if mad > 1e-12:
        return med, mad

    # When local window is flat (MAD == 0), fall back to global MAD / IQR / std.
    g_med = float(np.median(global_vals))
    g_mad = float(np.median(np.abs(global_vals - g_med)))
    if g_mad > 1e-12:
        return med, g_mad

    q75, q25 = np.percentile(global_vals, [75, 25])
    iqr_scale = float(q75 - q25) / 1.349
    if iqr_scale > 1e-12:
        return med, iqr_scale

    std_val = float(np.std(global_vals)) * 0.6745
    if std_val > 1e-12:
        return med, std_val

    return med, 1.0


def detect_anomalies(
    paths: WorkspacePaths,
    *,
    metric_column: str,
    detector: AnomalyDetector = "modified_zscore",
    time_column: str | None = None,
    granularity: AnomalyGranularity = "month",
    z_threshold: float = 3.5,
    contamination: float = 0.02,
    active_filters: list[GlobalFilter] | None = None,
    max_results: int = 50,
) -> tuple[list[AnomalyPoint], LineageMeta]:
    """Detect deterministic univariate time-series or multivariate row anomalies."""
    if granularity not in _ALLOWED_GRANULARITIES:
        raise InvalidRequestError(
            f"Unsupported granularity '{granularity}'.",
            code="invalid_granularity",
        )
    if z_threshold < 1.5 or z_threshold > 10.0:
        raise InvalidRequestError(
            "z_threshold must be between 1.5 and 10.0.",
            code="invalid_threshold",
        )
    if contamination <= 0.0 or contamination > 0.25:
        raise InvalidRequestError(
            "contamination must be in (0.0, 0.25].",
            code="invalid_contamination",
        )

    valid_cols = _validate_col_exists(paths, metric_column, "invalid_metric_column")
    filters = active_filters or []
    t0 = time.perf_counter()

    if detector == "modified_zscore":
        if not time_column or time_column not in valid_cols:
            raise InvalidRequestError(
                f"A valid time_column is required for modified_zscore (got '{time_column}').",
                code="invalid_time_column",
            )
        m_id = _quote_ident(metric_column)
        t_id = _quote_ident(time_column)
        sql = (
            f"SELECT CAST(DATE_TRUNC('{granularity}', TRY_CAST({t_id} AS TIMESTAMP)) AS DATE) "
            f"  AS bucket, "
            f"  ROUND(SUM(TRY_CAST({m_id} AS DOUBLE)), 4) AS value "
            f"FROM dataset_cleaned "
            f"WHERE TRY_CAST({t_id} AS TIMESTAMP) IS NOT NULL "
            f"  AND TRY_CAST({m_id} AS DOUBLE) IS NOT NULL "
            f"GROUP BY bucket ORDER BY bucket ASC"
        )
        agg = execute_sandboxed_sql(
            paths,
            QueryRequest(
                workspace_id=paths.workspace_id,
                target_view="dataset_cleaned",
                sql=sql,
                active_filters=filters,
                limit=2000,
                use_cache=True,
            ),
        )
        series = [
            (str(r["bucket"])[:10], _safe_float(r.get("value")))
            for r in agg.rows
            if r.get("bucket") is not None
        ]
        n = len(series)
        if n < 5:
            raise InvalidRequestError(
                f"At least 5 time buckets are required for modified_zscore detection (found {n}).",
                status_code=422,
                code="insufficient_time_series",
            )

        vals = np.asarray([v for _, v in series], dtype=float)
        half_win = min(5, max(2, n // 4))
        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        lineage = LineageMeta(
            query_id=f"q_anom_{uuid.uuid4().hex[:10]}",
            engine="composite",
            code=f"{sql}\n# Detector: rolling leave-one-out MAD z-score (threshold={z_threshold})",
            code_language="python",
            rows_scanned=agg.lineage.rows_scanned,
            rows_returned=0,
            nulls_excluded=agg.lineage.nulls_excluded,
            execution_ms=elapsed_ms,
            dataset_version_hash=agg.lineage.dataset_version_hash,
            cache_hit=agg.lineage.cache_hit,
            executed_at=utc_now_iso(),
        )

        found: list[AnomalyPoint] = []
        for idx, (ts, obs) in enumerate(series):
            lo = max(0, idx - half_win)
            hi = min(n, idx + half_win + 1)
            # Exclude the target point itself so an extreme spike cannot mask itself.
            neighbors = np.concatenate([vals[lo:idx], vals[idx + 1 : hi]])
            if len(neighbors) < 3:
                neighbors = np.delete(vals, idx)
            global_excl = np.delete(vals, idx)
            med, scale = _robust_scale(neighbors, global_excl)
            score = abs(0.6745 * (obs - med) / scale)
            if math.isfinite(score) and score >= z_threshold:
                direction: AnomalyDirection = "spike" if obs >= med else "drop"
                found.append(
                    AnomalyPoint(
                        anomaly_id=f"anom_mz_{ts}_{idx}",
                        workspace_id=paths.workspace_id,
                        metric_column=metric_column,
                        dimension_label=f"{granularity} bucket {ts}",
                        timestamp=ts,
                        row_index=None,
                        observed_value=round(obs, 4),
                        expected_value=round(med, 4),
                        deviation_score=round(score, 4),
                        detector="modified_zscore",
                        direction=direction,
                        severity=_severity_from_z(score),
                        root_cause_summary=(
                            f"Click to decompose {metric_column} drivers vs. prior {granularity}."
                        ),
                        lineage=lineage,
                    )
                )

        found.sort(key=lambda a: a.deviation_score, reverse=True)
        trimmed = found[:max_results]
        final_lineage = lineage.model_copy(
            update={
                "rows_returned": len(trimmed),
                "execution_ms": round((time.perf_counter() - t0) * 1000.0, 2),
            }
        )
        return [a.model_copy(update={"lineage": final_lineage}) for a in trimmed], final_lineage

    # Multivariate detector: deterministic IsolationForest(random_state=42).
    meta = load_workspace_meta(paths)
    profile_json = meta.get("profile_cleaned_json") or meta["profile_raw_json"]
    profile = DatasetProfile.model_validate_json(str(profile_json))

    numeric_cols = [
        c.name
        for c in profile.columns
        if c.numeric_stats is not None
        and not c.name.endswith("__is_outlier")
        and c.name in valid_cols
        and c.semantic_type != "identifier"
    ]
    if metric_column not in numeric_cols:
        numeric_cols.insert(0, metric_column)
    if len(numeric_cols) < 2:
        raise InvalidRequestError(
            "Isolation Forest requires at least 2 numeric columns.",
            status_code=422,
            code="insufficient_numeric_columns",
        )
    feature_cols = numeric_cols[:10]
    label_col = next(
        (
            c.name
            for c in profile.columns
            if c.semantic_type in ("categorical", "geo") and c.name in valid_cols
        ),
        None,
    )
    select_cols = list(feature_cols)
    if label_col and label_col not in select_cols:
        select_cols.append(label_col)
    if time_column and time_column in valid_cols and time_column not in select_cols:
        select_cols.append(time_column)

    df, rows_scanned, version_hash = load_filtered_polars_df(
        paths,
        columns=select_cols,
        active_filters=filters,
        max_rows=_MAX_ISO_ROWS,
    )
    n_rows = df.height
    if n_rows < 20:
        raise InvalidRequestError(
            f"At least 20 rows are required for Isolation Forest detection (found {n_rows}).",
            status_code=422,
            code="insufficient_rows",
        )

    raw_matrix = np.column_stack(
        [
            df[col].cast(float, strict=False).to_numpy()
            if df[col].dtype.is_numeric()
            else np.asarray([_safe_float(v, math.nan) for v in df[col].to_list()], dtype=float)
            for col in feature_cols
        ]
    )
    imputer = SimpleImputer(strategy="median")
    imputed = imputer.fit_transform(raw_matrix)
    scaler = RobustScaler()
    scaled = scaler.fit_transform(imputed)

    safe_contam = min(0.10, max(0.005, contamination))
    clf = IsolationForest(
        n_estimators=100,
        contamination=safe_contam,
        random_state=42,
        n_jobs=1,
    )
    preds = clf.fit_predict(scaled)
    decision = clf.decision_function(scaled)

    metric_idx = feature_cols.index(metric_column)
    metric_med = float(np.median(imputed[:, metric_idx]))
    outlier_indices = np.where(preds == -1)[0]

    ranked = sorted(
        outlier_indices.tolist(),
        key=lambda i: float(decision[i]),
    )[:max_results]

    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    lineage = LineageMeta(
        query_id=f"q_iso_{uuid.uuid4().hex[:10]}",
        engine="sklearn",
        code=(
            f"IsolationForest(n_estimators=100, contamination={safe_contam}, random_state=42) "
            f"on features={feature_cols}"
        ),
        code_language="python",
        rows_scanned=rows_scanned,
        rows_returned=len(ranked),
        nulls_excluded=int(np.isnan(raw_matrix).sum()),
        execution_ms=elapsed_ms,
        dataset_version_hash=version_hash,
        cache_hit=False,
        executed_at=utc_now_iso(),
    )

    label_vals = df[label_col].to_list() if (label_col and label_col in df.columns) else None
    ts_vals = df[time_column].to_list() if (time_column and time_column in df.columns) else None

    results: list[AnomalyPoint] = []
    for rank_idx, row_idx in enumerate(ranked):
        obs_val = float(imputed[row_idx, metric_idx])
        dev_score = max(0.0, round(float(-decision[row_idx]) * 10.0, 4))
        dim_lbl = (
            f"{label_col}={label_vals[row_idx]}"
            if label_vals is not None and label_vals[row_idx] is not None
            else f"row #{row_idx}"
        )
        ts_str = (
            str(ts_vals[row_idx])[:10]
            if ts_vals is not None and ts_vals[row_idx] is not None
            else None
        )
        results.append(
            AnomalyPoint(
                anomaly_id=f"anom_iso_{row_idx}",
                workspace_id=paths.workspace_id,
                metric_column=metric_column,
                dimension_label=dim_lbl,
                timestamp=ts_str,
                row_index=int(row_idx),
                observed_value=round(obs_val, 4),
                expected_value=round(metric_med, 4),
                deviation_score=dev_score,
                detector="isolation_forest",
                direction="multivariate_outlier",
                severity=_severity_from_rank(rank_idx, len(ranked)),
                root_cause_summary=(
                    f"Joint outlier across {len(feature_cols)} numeric features "
                    f"(median {metric_column}: {metric_med:,.2f})."
                ),
                lineage=lineage,
            )
        )
    return results, lineage


def attribute_anomaly_root_cause(
    paths: WorkspacePaths,
    *,
    metric_column: str,
    time_column: str,
    granularity: AnomalyGranularity,
    anomaly_timestamp: str,
    active_filters: list[GlobalFilter] | None = None,
    top_k: int = 6,
) -> RootCauseResult:
    """Attribute a detected time-series anomaly vs. its immediately preceding period."""
    if granularity not in _ALLOWED_GRANULARITIES:
        raise InvalidRequestError(f"Unsupported granularity '{granularity}'.")
    valid_cols = _validate_col_exists(paths, metric_column, "invalid_metric_column")
    if time_column not in valid_cols:
        raise InvalidRequestError(
            f"Unknown time column '{time_column}'.",
            code="invalid_time_column",
        )

    filters = active_filters or []
    t_id = _quote_ident(time_column)
    target_bucket = anomaly_timestamp[:10]
    sql_buckets = (
        f"SELECT DISTINCT "
        f"  CAST(DATE_TRUNC('{granularity}', TRY_CAST({t_id} AS TIMESTAMP)) AS DATE) AS bucket "
        f"FROM dataset_cleaned "
        f"WHERE TRY_CAST({t_id} AS TIMESTAMP) IS NOT NULL "
        f"ORDER BY bucket ASC"
    )
    res = execute_sandboxed_sql(
        paths,
        QueryRequest(
            workspace_id=paths.workspace_id,
            target_view="dataset_cleaned",
            sql=sql_buckets,
            active_filters=filters,
            limit=2000,
            use_cache=True,
        ),
    )
    buckets = [str(r["bucket"])[:10] for r in res.rows if r.get("bucket") is not None]
    if target_bucket not in buckets:
        raise InvalidRequestError(
            f"Anomaly period '{target_bucket}' was not found in active filtered dataset.",
            status_code=422,
            code="anomaly_period_not_found",
        )
    pos = buckets.index(target_bucket)
    if pos > 0:
        baseline_bucket = buckets[pos - 1]
    elif len(buckets) > 1:
        baseline_bucket = buckets[1]
    else:
        raise InvalidRequestError(
            "Need at least two distinct time buckets to attribute an anomaly.",
            status_code=422,
            code="insufficient_time_series",
        )

    return run_period_pair_root_cause(
        paths,
        metric_column=metric_column,
        time_column=time_column,
        granularity=granularity,
        baseline_period=baseline_bucket,
        current_period=target_bucket,
        active_filters=filters,
        top_k=top_k,
    )
