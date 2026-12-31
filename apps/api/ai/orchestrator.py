"""5-stage autonomous dashboard orchestrator with 3x SQL self-healing & fact-checking."""

from __future__ import annotations

import asyncio
import json
import logging
import math
import uuid
from collections.abc import AsyncIterator
from typing import Literal

from ai.context_builder import DatasetContext, build_dataset_context
from ai.fact_checker import (
    build_deterministic_summary,
    check_narrative_facts,
)
from ai.provider import LLMProvider
from ai.schemas import (
    ChartBlueprint,
    DashboardBlueprint,
    DashboardEnvelope,
    DomainStrategy,
    FactCheckReport,
    KPIBlueprint,
    NarrativeDraft,
    SelfHealedSQL,
)
from ai.sql_guard import (
    build_deterministic_fallback_blueprint,
    has_finite_numeric_rows,
    rewrite_safe_divisions,
    validate_semantic_sql,
)
from contracts.models import (
    ChartSpec,
    DashboardSpec,
    KPISpec,
    QueryRequest,
    VerifiedQueryResult,
)
from engine.errors import (
    ApexError,
    InvalidRequestError,
    QueryExecutionError,
    QueryTimeoutError,
    SecurityViolationError,
)
from engine.sql_sandbox import execute_sandboxed_sql
from engine.storage import WorkspacePaths, save_dashboard_spec, utc_now_iso

logger = logging.getLogger("apex_bi.ai.orchestrator")

MAX_SELF_HEAL_RETRIES = 3

_STAGE1_SYSTEM = (
    "You are Agent 1 (Domain & Schema Strategist) in APEX BI. "
    "Classify the dataset's business domain, choose primary metric columns, "
    "identify the primary time column (if any), and select key slicing dimensions. "
    "Use ONLY real column names from duckdb_columns. Never perform arithmetic."
)

_STAGE2_SYSTEM = (
    "You are Agent 2 (Dashboard Blueprint Architect) in APEX BI. "
    "Design 4-6 executive KPIs and 6-8 complementary, diverse charts using ONLY real "
    "column names from duckdb_view 'dataset_cleaned'. "
    "HARD SQL & MATH ACCURACY RULES:\n"
    "1. Every SQL query MUST be a single read-only DuckDB SELECT or WITH query referencing "
    "ONLY dataset_cleaned. ALWAYS double-quote EVERY column identifier (handles spaces, "
    'hyphens, #, %, parentheses, and reserved words like "Order", "Group", "Date").\n'
    "2. NEVER SUM() columns with [role=identifier] (use COUNT(DISTINCT ...)) or "
    "[role=non_additive_measure] like rates, ratios, percentages, prices, scores, or years "
    "(use AVG(...), MEDIAN(...), or weighted ratio SUM(a)/NULLIF(SUM(b), 0)).\n"
    "3. Always wrap denominators in NULLIF(denom, 0). Always add ORDER BY + LIMIT 12 on "
    "categorical bar/treemap charts and chronological ORDER BY on time-series charts.\n"
    "4. For KPIs, return a single finite numeric scalar column aliased AS value. "
    "For delta_sql (optional, when a time column exists), return a single numeric column "
    "aliased AS previous_value representing the comparison period. "
    "Match value_format accurately (percentage | currency | number).\n"
    "5. For charts, ensure SQL output column aliases exactly match x_axis.field and every "
    "series[i].field. Set series[i].color_slot to an integer 1..8 (never 0), axis_index to 0 or 1, "
    "layout.col_span to 6 or 12, and layout.row_span to 2..4. "
    "Use only supported chart_type values: line, area, bar, stacked_bar, "
    "combo_dual_axis, scatter, heatmap, treemap, funnel, waterfall, boxplot, kpi_sparkline. "
    "Never invent fake data or literal mock rows."
)

_HEAL_SYSTEM = (
    "You are Agent 3 (SQL Self-Healing Engineer) in APEX BI. "
    "Fix the failed DuckDB SQL query so it executes cleanly against view 'dataset_cleaned'. "
    "Return ONLY a single read-only SELECT or WITH query using exact column names from the "
    "provided schema. Never reference external files, functions, or other tables."
)

_STAGE4_SYSTEM = (
    "You are Agent 4 (Executive Statistical Narrator) in APEX BI. "
    "Write a concise, board-ready executive summary strictly from the verified JSON query "
    "outputs provided. ZERO MENTAL MATH: NEVER compute, estimate, or invent any number that "
    "does not appear directly in the verified JSON pool (rounding an existing figure like "
    "1537197.12 to $1.54M is permitted). Cite exact JSON result keys in cited_keys. "
    "Do not use hype words or filler."
)


def _format_sse(event: str, data: dict[str, object]) -> dict[str, object]:
    return {"event": event, "data": data}


def _extract_scalar_number(result: VerifiedQueryResult, preferred_alias: str) -> float | None:
    if result.row_count == 0 or not result.rows:
        return None
    row = result.rows[0]
    candidate = row.get(preferred_alias)
    if candidate is None:
        # Fall back to first column value returned.
        candidate = next(iter(row.values()), None)
    if isinstance(candidate, bool) or candidate is None:
        return None
    if isinstance(candidate, (int, float)):
        val = float(candidate)
        return val if math.isfinite(val) else None
    if isinstance(candidate, str):
        try:
            val = float(candidate)
            return val if math.isfinite(val) else None
        except ValueError:
            return None
    return None


def _compute_delta(
    current: float | None,
    previous: float | None,
) -> tuple[float | None, float | None, Literal["up", "down", "flat"] | None]:
    if current is None or previous is None:
        return None, None, None
    delta_abs = round(current - previous, 4)
    delta_pct = round(((current - previous) / abs(previous)) * 100.0, 2) if previous != 0 else None
    if abs(delta_abs) < 1e-9:
        direction: Literal["up", "down", "flat"] = "flat"
    elif delta_abs > 0:
        direction = "up"
    else:
        direction = "down"
    return delta_abs, delta_pct, direction


async def _execute_with_self_heal(
    *,
    provider: LLMProvider,
    paths: WorkspacePaths,
    ctx: DatasetContext,
    widget_id: str,
    widget_kind: Literal["kpi", "chart", "kpi_delta"],
    initial_sql: str,
    required_fields: list[str],
    value_format: Literal["number", "compact_number", "currency", "percentage", "duration", "ratio"]
    | None = None,
    sql_timeout_ms: int,
    max_rows_cap: int,
    memory_limit_mb: int,
    semaphore: asyncio.Semaphore,
    events_queue: asyncio.Queue[dict[str, object]],
) -> tuple[VerifiedQueryResult | None, str]:
    """Run SQL in Phase 2 sandbox with semantic BI guard and self-healing retries."""
    current_sql = rewrite_safe_divisions(initial_sql.strip())
    schema_text = ctx.schema_summary_text()
    last_error = ""

    for attempt in range(MAX_SELF_HEAL_RETRIES + 1):
        try:
            semantic_issues = validate_semantic_sql(
                current_sql,
                column_roles=ctx.column_roles,
                value_format=value_format,
            )
            if semantic_issues:
                raise QueryExecutionError(semantic_issues[0])

            req = QueryRequest(
                workspace_id=paths.workspace_id,
                target_view="dataset_cleaned",
                sql=current_sql,
                limit=max_rows_cap,
                timeout_ms=sql_timeout_ms,
                use_cache=True,
            )
            async with semaphore:
                res = await asyncio.to_thread(
                    execute_sandboxed_sql,
                    paths,
                    req,
                    max_rows_cap=max_rows_cap,
                    memory_limit_mb=memory_limit_mb,
                )

            if res.row_count == 0:
                raise QueryExecutionError("Query returned 0 rows.")

            if not has_finite_numeric_rows(res.rows):
                raise QueryExecutionError(
                    "Query returned non-finite numeric values (NaN/Infinity). "
                    "Guard divisions with NULLIF(denom, 0)."
                )

            if widget_kind == "kpi" and res.row_count > 1:
                raise QueryExecutionError(
                    f"KPI SQL must return exactly 1 scalar row, but returned {res.row_count} rows."
                )

            if required_fields:
                returned_cols = {c.name for c in res.columns}
                missing = [f for f in required_fields if f not in returned_cols]
                if missing:
                    raise QueryExecutionError(
                        f"Missing expected output column(s): {', '.join(missing)}. "
                        f"Returned columns: {', '.join(sorted(returned_cols))}."
                    )

            return res, current_sql
        except (
            SecurityViolationError,
            QueryExecutionError,
            QueryTimeoutError,
            InvalidRequestError,
        ) as exc:
            last_error = exc.message
            if attempt >= MAX_SELF_HEAL_RETRIES:
                logger.warning(
                    "widget_sql_exhausted_retries",
                    extra={
                        "fields": {
                            "widget_id": widget_id,
                            "widget_kind": widget_kind,
                            "error": last_error[:200],
                        }
                    },
                )
                return None, current_sql

            retry_num = attempt + 1
            await events_queue.put(
                _format_sse(
                    "self_heal_retry",
                    {
                        "widget_id": widget_id,
                        "widget_kind": widget_kind,
                        "attempt": retry_num,
                        "max_retries": MAX_SELF_HEAL_RETRIES,
                        "error": last_error[:240],
                    },
                )
            )
            heal_prompt = (
                f"Widget: {widget_id} ({widget_kind})\n"
                f"Required output column aliases: {required_fields or ['value']}\n"
                f"Exact dataset_cleaned DuckDB schema:\n{schema_text}\n\n"
                f"Failed SQL:\n{current_sql}\n\n"
                f"Sanitized error:\n{last_error}\n\n"
                "Return corrected DuckDB SQL."
            )
            try:
                healed = await provider.generate_structured(
                    tier="reasoning",
                    system_prompt=_HEAL_SYSTEM,
                    user_prompt=heal_prompt,
                    response_model=SelfHealedSQL,
                    temperature=0.05,
                )
                current_sql = rewrite_safe_divisions(healed.sql.strip())
            except ApexError as heal_exc:
                last_error = heal_exc.message
                return None, current_sql

    return None, current_sql


async def _run_kpi_widget(
    *,
    bp: KPIBlueprint,
    provider: LLMProvider,
    paths: WorkspacePaths,
    ctx: DatasetContext,
    sql_timeout_ms: int,
    max_rows_cap: int,
    memory_limit_mb: int,
    semaphore: asyncio.Semaphore,
    events_queue: asyncio.Queue[dict[str, object]],
) -> KPISpec | None:
    res, final_sql = await _execute_with_self_heal(
        provider=provider,
        paths=paths,
        ctx=ctx,
        widget_id=bp.kpi_id,
        widget_kind="kpi",
        initial_sql=bp.sql,
        required_fields=[],
        value_format=bp.value_format,
        sql_timeout_ms=sql_timeout_ms,
        max_rows_cap=min(max_rows_cap, 200),
        memory_limit_mb=memory_limit_mb,
        semaphore=semaphore,
        events_queue=events_queue,
    )
    if res is None:
        return None

    value = _extract_scalar_number(res, "value")
    if value is None:
        first_val = next(iter(res.rows[0].values()), None) if res.rows else None
        if isinstance(first_val, str):
            display_val: float | str | None = first_val
        else:
            return None
    else:
        display_val = round(value, 4)

    prev_val: float | None = None
    delta_abs: float | None = None
    delta_pct: float | None = None
    delta_dir: Literal["up", "down", "flat"] | None = None

    if bp.delta_sql and isinstance(display_val, float):
        delta_res, _ = await _execute_with_self_heal(
            provider=provider,
            paths=paths,
            ctx=ctx,
            widget_id=bp.kpi_id,
            widget_kind="kpi_delta",
            initial_sql=bp.delta_sql,
            required_fields=[],
            sql_timeout_ms=sql_timeout_ms,
            max_rows_cap=10,
            memory_limit_mb=memory_limit_mb,
            semaphore=semaphore,
            events_queue=events_queue,
        )
        if delta_res is not None:
            prev_val = _extract_scalar_number(delta_res, "previous_value")
            if prev_val is not None:
                prev_val = round(prev_val, 4)
            delta_abs, delta_pct, delta_dir = _compute_delta(display_val, prev_val)

    kpi = KPISpec(
        kpi_id=bp.kpi_id,
        title=bp.title,
        metric_column=bp.metric_column,
        value_format=bp.value_format,
        currency_code=bp.currency_code,
        sql=final_sql,
        value=display_val,
        previous_value=prev_val,
        delta_abs=delta_abs,
        delta_pct=delta_pct,
        delta_direction=delta_dir,
        positive_is_good=bp.positive_is_good,
        sparkline=[],
        status="verified",
        error_message=None,
        lineage=res.lineage,
    )
    await events_queue.put(_format_sse("kpi_ready", {"kpi": kpi.model_dump()}))
    return kpi


async def _run_chart_widget(
    *,
    bp: ChartBlueprint,
    provider: LLMProvider,
    paths: WorkspacePaths,
    ctx: DatasetContext,
    sql_timeout_ms: int,
    max_rows_cap: int,
    memory_limit_mb: int,
    semaphore: asyncio.Semaphore,
    events_queue: asyncio.Queue[dict[str, object]],
) -> ChartSpec | None:
    required_cols = [bp.x_axis.field, *(s.field for s in bp.series)]
    # Preserve order while deduplicating.
    dedup_required = list(dict.fromkeys(required_cols))

    res, final_sql = await _execute_with_self_heal(
        provider=provider,
        paths=paths,
        ctx=ctx,
        widget_id=bp.chart_id,
        widget_kind="chart",
        initial_sql=bp.sql,
        required_fields=dedup_required,
        sql_timeout_ms=sql_timeout_ms,
        max_rows_cap=min(max_rows_cap, 2000),
        memory_limit_mb=memory_limit_mb,
        semaphore=semaphore,
        events_queue=events_queue,
    )
    if res is None:
        return None

    chart = ChartSpec(
        chart_id=bp.chart_id,
        title=bp.title,
        subtitle=bp.subtitle,
        chart_type=bp.chart_type,
        sql=final_sql,
        x_axis=bp.x_axis,
        y_axes=bp.y_axes,
        series=bp.series,
        drill_hierarchy=bp.drill_hierarchy,
        cross_filter_column=bp.cross_filter_column,
        layout=bp.layout,
        data=res.rows,
        status="verified",
        error_message=None,
        lineage=res.lineage,
    )
    await events_queue.put(_format_sse("chart_ready", {"chart": chart.model_dump()}))
    return chart


def _build_verified_results_pool(
    kpis: list[KPISpec],
    charts: list[ChartSpec],
) -> dict[str, object]:
    """Build exact JSON result pool exposed to Narrator & Fact-Checker (zero raw rows)."""
    pool: dict[str, object] = {}
    for kpi in kpis:
        entry: dict[str, object] = {"title": kpi.title, "value": kpi.value}
        if kpi.previous_value is not None:
            entry["previous_value"] = kpi.previous_value
        if kpi.delta_abs is not None:
            entry["delta_abs"] = kpi.delta_abs
        if kpi.delta_pct is not None:
            entry["delta_pct"] = kpi.delta_pct
        pool[kpi.kpi_id] = entry
    for chart in charts:
        pool[chart.chart_id] = {
            "title": chart.title,
            "row_count": len(chart.data),
            "rows": chart.data[:12],
        }
    return pool


def _combine_narrative_text(draft: NarrativeDraft) -> str:
    parts = [draft.executive_summary.strip()]
    for bullet in draft.key_takeaways:
        clean = bullet.strip()
        if clean:
            parts.append(clean)
    return " ".join(parts).strip()


async def generate_dashboard_stream(
    *,
    paths: WorkspacePaths,
    provider: LLMProvider,
    sql_timeout_ms: int = 15_000,
    max_rows_cap: int = 10_000,
    memory_limit_mb: int = 1024,
    max_sql_concurrency: int = 4,
) -> AsyncIterator[dict[str, object]]:
    """Run the 5-stage autonomous analytics pipeline, yielding SSE events live."""
    try:
        ctx = await asyncio.to_thread(build_dataset_context, paths)
    except ApexError as exc:
        yield _format_sse("error", {"code": exc.code, "message": exc.message})
        return

    prompt_block = ctx.to_prompt_block()

    # ------------------------------------------------------------------
    # STAGE 1: Domain & Schema Strategist (FAST tier)
    # ------------------------------------------------------------------
    yield _format_sse(
        "stage_started",
        {
            "stage": "domain_strategy",
            "stage_index": 1,
            "provider": provider.provider_name,
            "model": provider.model_for_tier("fast"),
        },
    )
    try:
        strategy = await provider.generate_structured(
            tier="fast",
            system_prompt=_STAGE1_SYSTEM,
            user_prompt=(
                f"{prompt_block}\n\n"
                "Classify the business domain, select primary metrics, time column, "
                "and top slicing dimensions."
            ),
            response_model=DomainStrategy,
            temperature=0.1,
        )
    except ApexError as exc:
        yield _format_sse("error", {"code": exc.code, "message": exc.message})
        return

    yield _format_sse(
        "stage_completed",
        {
            "stage": "domain_strategy",
            "stage_index": 1,
            "domain": strategy.domain,
            "dashboard_title": strategy.dashboard_title,
        },
    )

    # ------------------------------------------------------------------
    # STAGE 2: Dashboard Blueprint Architect (REASONING tier)
    # ------------------------------------------------------------------
    yield _format_sse(
        "stage_started",
        {
            "stage": "blueprint_planning",
            "stage_index": 2,
            "model": provider.model_for_tier("reasoning"),
        },
    )
    try:
        blueprint = await provider.generate_structured(
            tier="reasoning",
            system_prompt=_STAGE2_SYSTEM,
            user_prompt=(
                f"{prompt_block}\n\n"
                f"Domain Strategy:\n{strategy.model_dump_json(indent=2)}\n\n"
                "Generate 4-6 executive KPIs and 6-8 diverse charts using ONLY real "
                "dataset_cleaned columns."
            ),
            response_model=DashboardBlueprint,
            temperature=0.1,
        )
    except ApexError as exc:
        yield _format_sse("error", {"code": exc.code, "message": exc.message})
        return

    yield _format_sse(
        "stage_completed",
        {
            "stage": "blueprint_planning",
            "stage_index": 2,
            "planned_kpis": len(blueprint.kpis),
            "planned_charts": len(blueprint.charts),
        },
    )

    # ------------------------------------------------------------------
    # STAGE 3: Verified Compute & 3x Self-Healing SQL Loop
    # ------------------------------------------------------------------
    yield _format_sse(
        "stage_started",
        {
            "stage": "verified_execution",
            "stage_index": 3,
            "max_retries": MAX_SELF_HEAL_RETRIES,
        },
    )

    semaphore = asyncio.Semaphore(max(1, max_sql_concurrency))
    events_queue: asyncio.Queue[dict[str, object]] = asyncio.Queue()

    async def _run_all_widgets() -> tuple[list[KPISpec], list[ChartSpec]]:
        kpi_tasks = [
            _run_kpi_widget(
                bp=k_bp,
                provider=provider,
                paths=paths,
                ctx=ctx,
                sql_timeout_ms=sql_timeout_ms,
                max_rows_cap=max_rows_cap,
                memory_limit_mb=memory_limit_mb,
                semaphore=semaphore,
                events_queue=events_queue,
            )
            for k_bp in blueprint.kpis
        ]
        chart_tasks = [
            _run_chart_widget(
                bp=c_bp,
                provider=provider,
                paths=paths,
                ctx=ctx,
                sql_timeout_ms=sql_timeout_ms,
                max_rows_cap=max_rows_cap,
                memory_limit_mb=memory_limit_mb,
                semaphore=semaphore,
                events_queue=events_queue,
            )
            for c_bp in blueprint.charts
        ]
        raw_results = await asyncio.gather(*kpi_tasks, *chart_tasks)
        k_out = [r for r in raw_results[: len(kpi_tasks)] if isinstance(r, KPISpec)]
        c_out = [r for r in raw_results[len(kpi_tasks) :] if isinstance(r, ChartSpec)]
        return k_out, c_out

    runner_task = asyncio.create_task(_run_all_widgets())
    while not runner_task.done() or not events_queue.empty():
        try:
            evt = await asyncio.wait_for(events_queue.get(), timeout=0.05)
            yield evt
        except TimeoutError:
            continue

    verified_kpis, verified_charts = await runner_task
    omitted_kpis = len(blueprint.kpis) - len(verified_kpis)
    omitted_charts = len(blueprint.charts) - len(verified_charts)

    if not verified_kpis and not verified_charts:
        logger.warning(
            "dashboard_safety_floor_activated",
            extra={"fields": {"workspace_id": paths.workspace_id}},
        )
        fallback_bp = build_deterministic_fallback_blueprint(
            dataset_name=ctx.dataset_name,
            duckdb_columns=ctx.duckdb_columns,
            column_roles=ctx.column_roles,
        )
        fb_kpis: list[KPISpec] = []
        fb_charts: list[ChartSpec] = []
        for k_bp in fallback_bp.kpis:
            k_res = await _run_kpi_widget(
                bp=k_bp,
                provider=provider,
                paths=paths,
                ctx=ctx,
                sql_timeout_ms=sql_timeout_ms,
                max_rows_cap=max_rows_cap,
                memory_limit_mb=memory_limit_mb,
                semaphore=semaphore,
                events_queue=events_queue,
            )
            if k_res is not None:
                fb_kpis.append(k_res)
        for c_bp in fallback_bp.charts:
            c_res = await _run_chart_widget(
                bp=c_bp,
                provider=provider,
                paths=paths,
                ctx=ctx,
                sql_timeout_ms=sql_timeout_ms,
                max_rows_cap=max_rows_cap,
                memory_limit_mb=memory_limit_mb,
                semaphore=semaphore,
                events_queue=events_queue,
            )
            if c_res is not None:
                fb_charts.append(c_res)
        while not events_queue.empty():
            yield events_queue.get_nowait()
        verified_kpis, verified_charts = fb_kpis, fb_charts

    if not verified_kpis and not verified_charts:
        yield _format_sse(
            "error",
            {
                "code": "no_verified_widgets",
                "message": "No verified SQL widgets could be executed for this dataset.",
            },
        )
        return

    yield _format_sse(
        "stage_completed",
        {
            "stage": "verified_execution",
            "stage_index": 3,
            "verified_kpis": len(verified_kpis),
            "verified_charts": len(verified_charts),
            "omitted_kpis": omitted_kpis,
            "omitted_charts": omitted_charts,
        },
    )

    # ------------------------------------------------------------------
    # STAGE 4: Executive Narrator + Deterministic Fact-Checker
    # ------------------------------------------------------------------
    yield _format_sse(
        "stage_started",
        {
            "stage": "executive_narration",
            "stage_index": 4,
            "model": provider.model_for_tier("reasoning"),
        },
    )
    verified_pool = _build_verified_results_pool(verified_kpis, verified_charts)
    pool_json = json.dumps(verified_pool, indent=2, ensure_ascii=False)

    try:
        draft = await provider.generate_structured(
            tier="reasoning",
            system_prompt=_STAGE4_SYSTEM,
            user_prompt=(
                f"Dataset: {ctx.dataset_name} ({ctx.row_count} cleaned rows)\n"
                f"Verified JSON Query Outputs:\n{pool_json}\n\n"
                "Write a crisp executive summary citing exact JSON keys in cited_keys."
            ),
            response_model=NarrativeDraft,
            temperature=0.1,
        )
        combined_text = _combine_narrative_text(draft)
        fact_report: FactCheckReport = check_narrative_facts(
            combined_text,
            verified_pool,
            cited_keys=draft.cited_keys,
            correction_attempts=0,
        )
    except ApexError as exc:
        logger.warning(
            "narration_provider_error_fallback",
            extra={"fields": {"workspace_id": paths.workspace_id, "code": exc.code}},
        )
        det_summary, det_cited = build_deterministic_summary(
            dataset_name=ctx.dataset_name,
            row_count=ctx.row_count,
            verified_results=verified_pool,
        )
        combined_text = det_summary
        draft = NarrativeDraft(executive_summary=det_summary, cited_keys=det_cited)
        fact_report = check_narrative_facts(
            combined_text,
            verified_pool,
            cited_keys=det_cited,
            correction_attempts=0,
            fallback_used=True,
        )

    if fact_report.unverified_claims:
        initial_bad_count = len(fact_report.unverified_claims)
        bad_list = [f"{c.raw_text} ({c.parsed_value})" for c in fact_report.unverified_claims]
        correction_prompt = (
            "FACT-CHECK FAILURE: The previous summary contained unverified numeric claims that "
            f"do not match any executed query result: {', '.join(bad_list)}.\n\n"
            f"Verified JSON Query Outputs ONLY:\n{pool_json}\n\n"
            "Rewrite the executive summary using ONLY numbers present in the verified JSON above. "
            "Cite exact keys in cited_keys."
        )
        try:
            corrected_draft = await provider.generate_structured(
                tier="reasoning",
                system_prompt=_STAGE4_SYSTEM,
                user_prompt=correction_prompt,
                response_model=NarrativeDraft,
                temperature=0.0,
            )
            combined_text = _combine_narrative_text(corrected_draft)
            draft = corrected_draft
            fact_report = check_narrative_facts(
                combined_text,
                verified_pool,
                cited_keys=draft.cited_keys,
                correction_attempts=1,
                repaired_claims_count=initial_bad_count,
            )
        except ApexError:
            # Fall through to deterministic verified summary below.
            pass

    if fact_report.unverified_claims:
        repaired_total = max(
            fact_report.repaired_claims_count,
            len(fact_report.unverified_claims),
        )
        det_summary, det_cited = build_deterministic_summary(
            dataset_name=ctx.dataset_name,
            row_count=ctx.row_count,
            verified_results=verified_pool,
        )
        combined_text = det_summary
        fact_report = check_narrative_facts(
            combined_text,
            verified_pool,
            cited_keys=det_cited,
            correction_attempts=max(1, fact_report.correction_attempts),
            repaired_claims_count=repaired_total,
            fallback_used=True,
        )

    yield _format_sse("fact_check_result", fact_report.model_dump())
    yield _format_sse(
        "stage_completed",
        {
            "stage": "executive_narration",
            "stage_index": 4,
            "fact_check_status": fact_report.status,
        },
    )

    # ------------------------------------------------------------------
    # STAGE 5: Contract Validation & SQLite Persistence
    # ------------------------------------------------------------------
    yield _format_sse("stage_started", {"stage": "persistence", "stage_index": 5})

    dashboard = DashboardSpec(
        dashboard_id=f"dash_{uuid.uuid4().hex[:12]}",
        workspace_id=paths.workspace_id,
        dataset_version_hash=ctx.dataset_version_hash,
        title=blueprint.title,
        domain=blueprint.domain,
        executive_summary=combined_text,
        kpis=verified_kpis,
        charts=verified_charts,
        active_filters=[],
        generated_at=utc_now_iso(),
        fact_checked=fact_report.status in ("passed", "corrected"),
    )

    await asyncio.to_thread(
        save_dashboard_spec,
        paths,
        dataset_version_hash=ctx.dataset_version_hash,
        dashboard_json=dashboard.model_dump_json(),
        fact_check_json=fact_report.model_dump_json(),
    )

    envelope = DashboardEnvelope(
        workspace_id=paths.workspace_id,
        dashboard=dashboard,
        current_dataset_version_hash=ctx.dataset_version_hash,
        is_stale=False,
        fact_check=fact_report,
        updated_at=dashboard.generated_at,
    )
    yield _format_sse("stage_completed", {"stage": "persistence", "stage_index": 5})
    yield _format_sse("dashboard_complete", envelope.model_dump())
