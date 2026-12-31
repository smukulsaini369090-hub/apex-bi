"""Deterministic DuckDB root-cause variance & contribution decomposition engine."""

from __future__ import annotations

import math
import time
import uuid
from dataclasses import dataclass

from contracts.models import (
    AxisEncoding,
    ChartLayout,
    ChartSpec,
    DatasetProfile,
    DriverContribution,
    GlobalFilter,
    LineageMeta,
    QueryRequest,
    SeriesEncoding,
)
from engine.errors import InvalidRequestError
from engine.sql_sandbox import execute_sandboxed_sql
from engine.storage import WorkspacePaths, load_workspace_meta, utc_now_iso


@dataclass(frozen=True)
class RootCauseResult:
    """Exact additive root-cause decomposition paired with a verified Waterfall chart."""

    metric_column: str
    dimension: str
    baseline_label: str
    current_label: str
    baseline_total: float
    current_total: float
    total_delta: float
    delta_pct: float | None
    drivers: list[DriverContribution]
    waterfall_chart: ChartSpec
    lineage: LineageMeta


def _quote_ident(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _safe_float(val: object) -> float:
    if isinstance(val, bool) or val is None:
        return 0.0
    if isinstance(val, (int, float)):
        f = float(val)
        return f if math.isfinite(f) else 0.0
    if isinstance(val, str):
        try:
            f = float(val)
            return f if math.isfinite(f) else 0.0
        except ValueError:
            return 0.0
    return 0.0


def _pick_columns(
    profile: DatasetProfile,
    *,
    metric_column: str | None,
    dimension_column: str | None,
    time_column: str | None,
) -> tuple[str, list[str], str | None]:
    col_names = {c.name for c in profile.columns}

    chosen_metric = metric_column if (metric_column and metric_column in col_names) else None
    if chosen_metric is None:
        numeric_cols = [
            c.name
            for c in profile.columns
            if c.numeric_stats is not None
            and not c.name.endswith("__is_outlier")
            and c.semantic_type in ("currency", "numeric_continuous", "numeric_discrete")
        ]
        if not numeric_cols:
            raise InvalidRequestError(
                "No numeric metric column is available for root-cause decomposition."
            )
        # Prefer currency/revenue-like columns.
        preferred = next(
            (
                c
                for c in numeric_cols
                if any(k in c.lower() for k in ("revenue", "sales", "mrr", "amount", "profit"))
            ),
            numeric_cols[0],
        )
        chosen_metric = preferred

    chosen_time = time_column if (time_column and time_column in col_names) else None
    if chosen_time is None:
        chosen_time = (
            profile.primary_time_column if profile.primary_time_column in col_names else None
        )

    if dimension_column and dimension_column in col_names:
        candidate_dims = [dimension_column]
    else:
        candidate_dims = [
            c.name
            for c in profile.columns
            if c.name not in (chosen_metric, chosen_time)
            and not c.name.endswith("__is_outlier")
            and c.semantic_type in ("categorical", "geo", "boolean")
            and 2 <= c.distinct_count <= 40
        ]
        if not candidate_dims:
            candidate_dims = [
                c.name
                for c in profile.columns
                if c.name not in (chosen_metric, chosen_time)
                and not c.name.endswith("__is_outlier")
                and 2 <= c.distinct_count <= 40
            ]
    if not candidate_dims:
        raise InvalidRequestError(
            "No categorical dimension column (2-40 distinct values) found for decomposition."
        )

    return chosen_metric, candidate_dims, chosen_time


def run_root_cause_decomposition(
    paths: WorkspacePaths,
    *,
    metric_column: str | None = None,
    dimension_column: str | None = None,
    time_column: str | None = None,
    active_filters: list[GlobalFilter] | None = None,
    top_k: int = 6,
) -> RootCauseResult:
    """Decompose period-over-period variance across dimensions with exact additivity."""
    meta = load_workspace_meta(paths)
    profile_json = meta.get("profile_cleaned_json") or meta["profile_raw_json"]
    profile = DatasetProfile.model_validate_json(str(profile_json))
    filters = active_filters or []

    metric, candidate_dims, chosen_time = _pick_columns(
        profile,
        metric_column=metric_column,
        dimension_column=dimension_column,
        time_column=time_column,
    )
    m_id = _quote_ident(metric)
    t0 = time.perf_counter()

    # Determine deterministic split point (midpoint date if time exists, else row half split).
    baseline_label = "Prior Period"
    current_label = "Current Period"
    period_expr = ""
    params: list[str | int | float | bool | None] = []

    if chosen_time is not None:
        t_id = _quote_ident(chosen_time)
        bounds_sql = (
            f"SELECT MIN({t_id}) AS min_t, MAX({t_id}) AS max_t "
            f"FROM dataset_cleaned WHERE {t_id} IS NOT NULL"
        )
        bounds_res = execute_sandboxed_sql(
            paths,
            QueryRequest(
                workspace_id=paths.workspace_id,
                target_view="dataset_cleaned",
                sql=bounds_sql,
                active_filters=filters,
                limit=5,
                use_cache=True,
            ),
        )
        if bounds_res.row_count > 0 and bounds_res.rows[0].get("min_t") is not None:
            min_t = str(bounds_res.rows[0]["min_t"])
            max_t = str(bounds_res.rows[0]["max_t"])
            if min_t != max_t:
                mid_sql = (
                    f"SELECT MEDIAN(CAST({t_id} AS DATE)) AS mid_t "
                    f"FROM dataset_cleaned WHERE {t_id} IS NOT NULL"
                )
                try:
                    mid_res = execute_sandboxed_sql(
                        paths,
                        QueryRequest(
                            workspace_id=paths.workspace_id,
                            target_view="dataset_cleaned",
                            sql=mid_sql,
                            active_filters=filters,
                            limit=5,
                            use_cache=True,
                        ),
                    )
                    split_val = (
                        str(mid_res.rows[0]["mid_t"])
                        if mid_res.row_count > 0 and mid_res.rows[0].get("mid_t")
                        else min_t
                    )
                except Exception:
                    split_val = min_t
                period_expr = (
                    f"CASE WHEN CAST({t_id} AS VARCHAR) <= ? THEN 'baseline' ELSE 'current' END"
                )
                params = [split_val]
                baseline_label = f"≤ {split_val}"
                current_label = f"> {split_val}"

    if not period_expr:
        # Deterministic row-position half split when no usable temporal axis exists.
        cnt_res = execute_sandboxed_sql(
            paths,
            QueryRequest(
                workspace_id=paths.workspace_id,
                target_view="dataset_cleaned",
                sql="SELECT COUNT(*) AS cnt FROM dataset_cleaned",
                active_filters=filters,
                limit=1,
                use_cache=True,
            ),
        )
        total_rows = int(_safe_float(cnt_res.rows[0]["cnt"])) if cnt_res.rows else 0
        if total_rows < 2:
            raise InvalidRequestError("At least 2 rows are required for variance decomposition.")
        half = total_rows // 2
        baseline_label = f"Rows 1-{half}"
        current_label = f"Rows {half + 1}-{total_rows}"
        period_expr = "CASE WHEN _apex_rn <= ? THEN 'baseline' ELSE 'current' END"
        params = [half]

    # Pick the candidate dimension explaining the largest absolute segment swing.
    best_dim = candidate_dims[0]
    best_swing = -1.0
    best_res = None
    best_sql = ""

    for dim in candidate_dims[:5]:
        d_id = _quote_ident(dim)
        if "_apex_rn" in period_expr:
            sql = (
                f"WITH numbered AS ("
                f"  SELECT *, ROW_NUMBER() OVER () AS _apex_rn FROM dataset_cleaned"
                f"), labeled AS ("
                f"  SELECT COALESCE(CAST({d_id} AS VARCHAR), '(null)') AS segment, "
                f"         {period_expr} AS bucket, "
                f"         COALESCE(CAST({m_id} AS DOUBLE), 0.0) AS val "
                f"  FROM numbered"
                f") "
                f"SELECT segment, "
                f"  ROUND(SUM(CASE WHEN bucket = 'baseline' THEN val ELSE 0.0 END), 4) "
                f"    AS baseline_value, "
                f"  ROUND(SUM(CASE WHEN bucket = 'current' THEN val ELSE 0.0 END), 4) "
                f"    AS current_value "
                f"FROM labeled GROUP BY segment"
            )
        else:
            sql = (
                f"WITH labeled AS ("
                f"  SELECT COALESCE(CAST({d_id} AS VARCHAR), '(null)') AS segment, "
                f"         {period_expr} AS bucket, "
                f"         COALESCE(CAST({m_id} AS DOUBLE), 0.0) AS val "
                f"  FROM dataset_cleaned"
                f") "
                f"SELECT segment, "
                f"  ROUND(SUM(CASE WHEN bucket = 'baseline' THEN val ELSE 0.0 END), 4) "
                f"    AS baseline_value, "
                f"  ROUND(SUM(CASE WHEN bucket = 'current' THEN val ELSE 0.0 END), 4) "
                f"    AS current_value "
                f"FROM labeled GROUP BY segment"
            )

        res = execute_sandboxed_sql(
            paths,
            QueryRequest(
                workspace_id=paths.workspace_id,
                target_view="dataset_cleaned",
                sql=sql,
                params=params,
                active_filters=filters,
                limit=200,
                use_cache=True,
            ),
        )
        swing = sum(
            abs(_safe_float(r.get("current_value")) - _safe_float(r.get("baseline_value")))
            for r in res.rows
        )
        if swing > best_swing:
            best_swing = swing
            best_dim = dim
            best_res = res
            best_sql = sql

    assert best_res is not None
    all_segments: list[DriverContribution] = []
    baseline_total = 0.0
    current_total = 0.0
    for r in best_res.rows:
        b = _safe_float(r.get("baseline_value"))
        c = _safe_float(r.get("current_value"))
        seg_label = str(r.get("segment") or "(null)")
        if seg_label == "(null)" and abs(b) < 1e-9 and abs(c) < 1e-9:
            continue
        baseline_total += b
        current_total += c
        all_segments.append(
            DriverContribution(
                dimension=best_dim,
                segment=seg_label,
                baseline_value=round(b, 4),
                current_value=round(c, 4),
                delta_abs=round(c - b, 4),
                contribution_pct=0.0,
            )
        )

    baseline_total = round(baseline_total, 4)
    current_total = round(current_total, 4)
    total_delta = round(current_total - baseline_total, 4)
    delta_pct = (
        round((total_delta / abs(baseline_total)) * 100.0, 2) if baseline_total != 0 else None
    )

    all_segments.sort(key=lambda d: abs(d.delta_abs), reverse=True)
    top_drivers = all_segments[: max(1, top_k)]
    tail_segments = all_segments[max(1, top_k) :]

    drivers: list[DriverContribution] = []
    for d in top_drivers:
        pct = round((d.delta_abs / total_delta) * 100.0, 2) if abs(total_delta) > 1e-9 else 0.0
        drivers.append(d.model_copy(update={"contribution_pct": pct}))

    if tail_segments:
        other_b = round(sum(t.baseline_value for t in tail_segments), 4)
        other_c = round(sum(t.current_value for t in tail_segments), 4)
        other_d = round(total_delta - sum(d.delta_abs for d in drivers), 4)
        other_pct = round((other_d / total_delta) * 100.0, 2) if abs(total_delta) > 1e-9 else 0.0
        drivers.append(
            DriverContribution(
                dimension=best_dim,
                segment="Other (Residual)",
                baseline_value=other_b,
                current_value=other_c,
                delta_abs=other_d,
                contribution_pct=other_pct,
            )
        )

    # Guarantee exact rounding additivity against total_delta.
    drift = round(total_delta - sum(d.delta_abs for d in drivers), 4)
    if drivers and abs(drift) > 0:
        last = drivers[-1]
        drivers[-1] = last.model_copy(update={"delta_abs": round(last.delta_abs + drift, 4)})

    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    lineage = LineageMeta(
        query_id=f"q_rc_{uuid.uuid4().hex[:10]}",
        engine="duckdb",
        code=best_sql,
        code_language="sql",
        rows_scanned=best_res.lineage.rows_scanned,
        rows_returned=len(drivers),
        nulls_excluded=best_res.lineage.nulls_excluded,
        execution_ms=elapsed_ms,
        dataset_version_hash=best_res.lineage.dataset_version_hash,
        cache_hit=best_res.lineage.cache_hit,
        executed_at=utc_now_iso(),
    )

    waterfall_rows = [
        {"segment": d.segment, "delta_abs": d.delta_abs, "contribution_pct": d.contribution_pct}
        for d in drivers
    ]
    waterfall_chart = ChartSpec(
        chart_id=f"chart_rc_{uuid.uuid4().hex[:8]}",
        title=f"{metric} Variance Drivers by {best_dim}",
        subtitle=f"{baseline_label} → {current_label} (total Δ {total_delta:+,.2f})",
        chart_type="waterfall",
        sql=best_sql,
        x_axis=AxisEncoding(field="segment", label=best_dim, type="category"),
        y_axes=[AxisEncoding(field="delta_abs", label=f"Δ {metric}", type="value")],
        series=[
            SeriesEncoding(
                field="delta_abs",
                label="Variance Contribution",
                axis_index=0,
                value_format="number",
                color_slot=1,
            )
        ],
        drill_hierarchy=[],
        cross_filter_column=best_dim,
        layout=ChartLayout(col_span=12, row_span=2, order=0),
        data=waterfall_rows,
        status="verified",
        error_message=None,
        lineage=lineage,
    )

    return RootCauseResult(
        metric_column=metric,
        dimension=best_dim,
        baseline_label=baseline_label,
        current_label=current_label,
        baseline_total=baseline_total,
        current_total=current_total,
        total_delta=total_delta,
        delta_pct=delta_pct,
        drivers=drivers,
        waterfall_chart=waterfall_chart,
        lineage=lineage,
    )


def run_period_pair_root_cause(
    paths: WorkspacePaths,
    *,
    metric_column: str,
    time_column: str,
    granularity: str,
    baseline_period: str,
    current_period: str,
    active_filters: list[GlobalFilter] | None = None,
    top_k: int = 6,
) -> RootCauseResult:
    """Compare two exact truncated time buckets across categorical dimensions."""
    if granularity not in ("day", "week", "month", "quarter", "year"):
        raise InvalidRequestError(f"Unsupported granularity '{granularity}'.")

    meta = load_workspace_meta(paths)
    profile_json = meta.get("profile_cleaned_json") or meta["profile_raw_json"]
    profile = DatasetProfile.model_validate_json(str(profile_json))
    col_names = {c.name for c in profile.columns}
    if metric_column not in col_names:
        raise InvalidRequestError(f"Unknown metric column '{metric_column}'.")
    if time_column not in col_names:
        raise InvalidRequestError(f"Unknown time column '{time_column}'.")

    filters = active_filters or []
    candidate_dims = [
        c.name
        for c in profile.columns
        if c.name not in (metric_column, time_column)
        and not c.name.endswith("__is_outlier")
        and c.semantic_type in ("categorical", "geo", "boolean")
        and 2 <= c.distinct_count <= 40
    ]
    if not candidate_dims:
        candidate_dims = [
            c.name
            for c in profile.columns
            if c.name not in (metric_column, time_column)
            and not c.name.endswith("__is_outlier")
            and 2 <= c.distinct_count <= 40
        ]
    if not candidate_dims:
        raise InvalidRequestError(
            "No categorical dimension column (2-40 distinct values) found for attribution."
        )

    m_id = _quote_ident(metric_column)
    t_id = _quote_ident(time_column)
    t0 = time.perf_counter()

    best_dim = candidate_dims[0]
    best_swing = -1.0
    best_res = None
    best_sql = ""

    for dim in candidate_dims[:5]:
        d_id = _quote_ident(dim)
        sql = (
            f"WITH bucketed AS ("
            f"  SELECT COALESCE(CAST({d_id} AS VARCHAR), '(null)') AS segment, "
            f"    CAST(DATE_TRUNC('{granularity}', TRY_CAST({t_id} AS TIMESTAMP)) AS DATE) "
            f"      AS bdate, "
            f"    COALESCE(TRY_CAST({m_id} AS DOUBLE), 0.0) AS val "
            f"  FROM dataset_cleaned "
            f"  WHERE TRY_CAST({t_id} AS TIMESTAMP) IS NOT NULL"
            f") "
            f"SELECT segment, "
            f"  ROUND(SUM(CASE WHEN CAST(bdate AS VARCHAR) = ? THEN val ELSE 0.0 END), 4) "
            f"    AS baseline_value, "
            f"  ROUND(SUM(CASE WHEN CAST(bdate AS VARCHAR) = ? THEN val ELSE 0.0 END), 4) "
            f"    AS current_value "
            f"FROM bucketed "
            f"WHERE CAST(bdate AS VARCHAR) IN (?, ?) "
            f"GROUP BY segment"
        )
        res = execute_sandboxed_sql(
            paths,
            QueryRequest(
                workspace_id=paths.workspace_id,
                target_view="dataset_cleaned",
                sql=sql,
                params=[baseline_period, current_period, baseline_period, current_period],
                active_filters=filters,
                limit=200,
                use_cache=True,
            ),
        )
        swing = sum(
            abs(_safe_float(r.get("current_value")) - _safe_float(r.get("baseline_value")))
            for r in res.rows
        )
        if swing > best_swing:
            best_swing = swing
            best_dim = dim
            best_res = res
            best_sql = sql

    assert best_res is not None
    all_segments: list[DriverContribution] = []
    baseline_total = 0.0
    current_total = 0.0
    for r in best_res.rows:
        b = _safe_float(r.get("baseline_value"))
        c = _safe_float(r.get("current_value"))
        seg_label = str(r.get("segment") or "(null)")
        if seg_label == "(null)" and abs(b) < 1e-9 and abs(c) < 1e-9:
            continue
        baseline_total += b
        current_total += c
        all_segments.append(
            DriverContribution(
                dimension=best_dim,
                segment=seg_label,
                baseline_value=round(b, 4),
                current_value=round(c, 4),
                delta_abs=round(c - b, 4),
                contribution_pct=0.0,
            )
        )

    baseline_total = round(baseline_total, 4)
    current_total = round(current_total, 4)
    total_delta = round(current_total - baseline_total, 4)
    delta_pct = (
        round((total_delta / abs(baseline_total)) * 100.0, 2) if baseline_total != 0 else None
    )

    all_segments.sort(key=lambda d: abs(d.delta_abs), reverse=True)
    top_drivers = all_segments[: max(1, top_k)]
    tail_segments = all_segments[max(1, top_k) :]

    drivers: list[DriverContribution] = []
    for d in top_drivers:
        pct = round((d.delta_abs / total_delta) * 100.0, 2) if abs(total_delta) > 1e-9 else 0.0
        drivers.append(d.model_copy(update={"contribution_pct": pct}))

    if tail_segments:
        other_b = round(sum(t.baseline_value for t in tail_segments), 4)
        other_c = round(sum(t.current_value for t in tail_segments), 4)
        other_d = round(total_delta - sum(d.delta_abs for d in drivers), 4)
        other_pct = round((other_d / total_delta) * 100.0, 2) if abs(total_delta) > 1e-9 else 0.0
        drivers.append(
            DriverContribution(
                dimension=best_dim,
                segment="Other (Residual)",
                baseline_value=other_b,
                current_value=other_c,
                delta_abs=other_d,
                contribution_pct=other_pct,
            )
        )

    drift = round(total_delta - sum(d.delta_abs for d in drivers), 4)
    if drivers and abs(drift) > 0:
        last = drivers[-1]
        drivers[-1] = last.model_copy(update={"delta_abs": round(last.delta_abs + drift, 4)})

    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    lineage = LineageMeta(
        query_id=f"q_rca_{uuid.uuid4().hex[:10]}",
        engine="duckdb",
        code=best_sql,
        code_language="sql",
        rows_scanned=best_res.lineage.rows_scanned,
        rows_returned=len(drivers),
        nulls_excluded=best_res.lineage.nulls_excluded,
        execution_ms=elapsed_ms,
        dataset_version_hash=best_res.lineage.dataset_version_hash,
        cache_hit=best_res.lineage.cache_hit,
        executed_at=utc_now_iso(),
    )
    waterfall_rows = [
        {"segment": d.segment, "delta_abs": d.delta_abs, "contribution_pct": d.contribution_pct}
        for d in drivers
    ]
    waterfall_chart = ChartSpec(
        chart_id=f"chart_rca_{uuid.uuid4().hex[:8]}",
        title=f"Anomaly Attribution: {metric_column} by {best_dim}",
        subtitle=f"{baseline_period} -> {current_period} (Δ {total_delta:+,.2f})",
        chart_type="waterfall",
        sql=best_sql,
        x_axis=AxisEncoding(field="segment", label=best_dim, type="category"),
        y_axes=[AxisEncoding(field="delta_abs", label=f"Δ {metric_column}", type="value")],
        series=[
            SeriesEncoding(
                field="delta_abs",
                label="Variance Contribution",
                axis_index=0,
                value_format="number",
                color_slot=1,
            )
        ],
        drill_hierarchy=[],
        cross_filter_column=best_dim,
        layout=ChartLayout(col_span=12, row_span=2, order=0),
        data=waterfall_rows,
        status="verified",
        error_message=None,
        lineage=lineage,
    )
    return RootCauseResult(
        metric_column=metric_column,
        dimension=best_dim,
        baseline_label=baseline_period,
        current_label=current_period,
        baseline_total=baseline_total,
        current_total=current_total,
        total_delta=total_delta,
        delta_pct=delta_pct,
        drivers=drivers,
        waterfall_chart=waterfall_chart,
        lineage=lineage,
    )
