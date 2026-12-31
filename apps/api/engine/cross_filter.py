"""Parameterized parallel cross-filtering & AST-safe time-granularity drill-down engine."""

from __future__ import annotations

import asyncio
import math
import time
from typing import Literal

import sqlglot
from sqlglot import exp

from contracts.models import (
    ChartSpec,
    DashboardSpec,
    GlobalFilter,
    KPISpec,
    QueryRequest,
    VerifiedQueryResult,
)
from engine.errors import ApexError, InvalidRequestError
from engine.sql_sandbox import execute_sandboxed_sql
from engine.storage import WorkspacePaths, open_ephemeral_duckdb

TimeGranularityDrill = Literal["year", "quarter", "month", "day"]


def rewrite_time_granularity_sql(sql: str, granularity: TimeGranularityDrill | None) -> str:
    """Safely rewrite DATE_TRUNC() granularity via sqlglot AST (zero string regex hacks)."""
    if granularity is None:
        return sql
    try:
        tree = sqlglot.parse_one(sql, read="duckdb")
    except Exception:
        return sql

    changed = False
    for node in tree.find_all(exp.TimestampTrunc, exp.DateTrunc):
        node.set("unit", exp.Var(this=granularity))
        changed = True
    for anon in tree.find_all(exp.Anonymous):
        if anon.name.lower() == "date_trunc" and anon.expressions:
            anon.expressions[0] = exp.Literal.string(granularity)
            changed = True

    return tree.sql(dialect="duckdb") if changed else sql


def _validate_filters_against_schema(
    paths: WorkspacePaths,
    active_filters: list[GlobalFilter],
) -> tuple[int, set[str]]:
    with open_ephemeral_duckdb(paths, view="cleaned", memory_limit_mb=256) as conn:
        schema_rows = conn.execute("DESCRIBE dataset_cleaned").fetchall()
        valid_cols = {str(r[0]) for r in schema_rows}
        total_rows = int(conn.execute("SELECT COUNT(*) FROM dataset_cleaned").fetchone()[0])

    for flt in active_filters:
        if flt.column not in valid_cols:
            raise InvalidRequestError(
                f"Unknown filter column '{flt.column}'.",
                code="invalid_filter_column",
            )
        if flt.operator == "between" and len(flt.values) < 2:
            raise InvalidRequestError(
                "Filter operator 'between' requires two values.",
                code="invalid_filter_values",
            )
        if len(flt.values) == 0:
            raise InvalidRequestError(
                "Filter must contain at least one value.",
                code="invalid_filter_values",
            )
    return total_rows, valid_cols


def _extract_scalar(res: VerifiedQueryResult) -> float | str | None:
    if res.row_count == 0 or not res.rows:
        return None
    row = res.rows[0]
    val = row.get("value") if "value" in row else next(iter(row.values()), None)
    if val is None or isinstance(val, bool):
        return None
    if isinstance(val, (int, float)):
        return round(float(val), 4) if math.isfinite(float(val)) else None
    return str(val)


async def recompute_dashboard_with_filters(
    *,
    paths: WorkspacePaths,
    dashboard: DashboardSpec | None,
    pinned_charts: list[ChartSpec],
    active_filters: list[GlobalFilter],
    time_granularity: TimeGranularityDrill | None = None,
    max_rows_cap: int = 10_000,
    sql_timeout_ms: int = 15_000,
    memory_limit_mb: int = 1024,
    max_concurrency: int = 6,
) -> dict[str, object]:
    """Re-execute KPIs, charts, and pinned widgets concurrently with parameterized filters."""
    t0 = time.perf_counter()
    total_rows, _ = await asyncio.to_thread(
        _validate_filters_against_schema,
        paths,
        active_filters,
    )

    semaphore = asyncio.Semaphore(max(1, max_concurrency))

    async def _run_count() -> int:
        if not active_filters:
            return total_rows
        req = QueryRequest(
            workspace_id=paths.workspace_id,
            target_view="dataset_cleaned",
            sql="SELECT COUNT(*) AS cnt FROM dataset_cleaned",
            active_filters=active_filters,
            limit=1,
            timeout_ms=sql_timeout_ms,
            use_cache=True,
        )
        async with semaphore:
            res = await asyncio.to_thread(
                execute_sandboxed_sql,
                paths,
                req,
                max_rows_cap=1,
                memory_limit_mb=memory_limit_mb,
            )
        val = res.rows[0].get("cnt") if res.rows else 0
        return int(val) if isinstance(val, (int, float)) else 0

    async def _run_kpi(kpi: KPISpec) -> KPISpec:
        req = QueryRequest(
            workspace_id=paths.workspace_id,
            target_view="dataset_cleaned",
            sql=kpi.sql,
            active_filters=active_filters,
            limit=50,
            timeout_ms=sql_timeout_ms,
            use_cache=True,
        )
        try:
            async with semaphore:
                res = await asyncio.to_thread(
                    execute_sandboxed_sql,
                    paths,
                    req,
                    max_rows_cap=50,
                    memory_limit_mb=memory_limit_mb,
                )
            new_val = _extract_scalar(res)
            delta_abs = kpi.delta_abs
            delta_pct = kpi.delta_pct
            delta_dir = kpi.delta_direction
            if isinstance(new_val, (int, float)) and kpi.previous_value is not None:
                delta_abs = round(new_val - kpi.previous_value, 4)
                delta_pct = (
                    round((delta_abs / abs(kpi.previous_value)) * 100.0, 2)
                    if kpi.previous_value != 0
                    else None
                )
                delta_dir = "flat" if abs(delta_abs) < 1e-9 else ("up" if delta_abs > 0 else "down")
            return kpi.model_copy(
                update={
                    "value": new_val,
                    "delta_abs": delta_abs,
                    "delta_pct": delta_pct,
                    "delta_direction": delta_dir,
                    "status": "verified",
                    "error_message": None,
                    "lineage": res.lineage,
                }
            )
        except ApexError as exc:
            return kpi.model_copy(
                update={"status": "error", "error_message": exc.message, "value": None}
            )

    async def _run_chart(chart: ChartSpec) -> ChartSpec:
        rewritten = (
            rewrite_time_granularity_sql(chart.sql, time_granularity)
            if chart.x_axis.type == "time"
            else chart.sql
        )
        req = QueryRequest(
            workspace_id=paths.workspace_id,
            target_view="dataset_cleaned",
            sql=rewritten,
            active_filters=active_filters,
            limit=min(max_rows_cap, 2000),
            timeout_ms=sql_timeout_ms,
            use_cache=True,
        )
        try:
            async with semaphore:
                res = await asyncio.to_thread(
                    execute_sandboxed_sql,
                    paths,
                    req,
                    max_rows_cap=min(max_rows_cap, 2000),
                    memory_limit_mb=memory_limit_mb,
                )
            return chart.model_copy(
                update={
                    "data": res.rows,
                    "status": "verified",
                    "error_message": None,
                    "lineage": res.lineage,
                }
            )
        except ApexError as exc:
            return chart.model_copy(
                update={"status": "error", "error_message": exc.message, "data": []}
            )

    kpis_in = dashboard.kpis if dashboard else []
    charts_in = dashboard.charts if dashboard else []

    matched_task = _run_count()
    kpi_tasks = [_run_kpi(k) for k in kpis_in]
    chart_tasks = [_run_chart(c) for c in charts_in]
    pin_tasks = [_run_chart(c) for c in pinned_charts]

    all_results = await asyncio.gather(matched_task, *kpi_tasks, *chart_tasks, *pin_tasks)
    matched_rows = int(all_results[0])
    cursor = 1
    kpis_out = list(all_results[cursor : cursor + len(kpi_tasks)])
    cursor += len(kpi_tasks)
    charts_out = list(all_results[cursor : cursor + len(chart_tasks)])
    cursor += len(chart_tasks)
    pins_out = list(all_results[cursor : cursor + len(pin_tasks)])

    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    return {
        "kpis": kpis_out,
        "charts": charts_out,
        "pinned_charts": pins_out,
        "matched_rows": matched_rows,
        "total_rows": total_rows,
        "execution_ms": elapsed_ms,
        "active_filters": active_filters,
        "time_granularity": time_granularity,
    }
