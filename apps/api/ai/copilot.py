"""Conversational 'Talk to Your Data' Copilot with SQL/Python sandboxes & fact-checking."""

from __future__ import annotations

import asyncio
import json
import uuid
from collections.abc import AsyncIterator
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from ai.context_builder import build_dataset_context
from ai.fact_checker import build_deterministic_summary, check_narrative_facts
from ai.provider import LLMProvider
from ai.schemas import FactCheckReport, SelfHealedSQL
from ai.sql_guard import has_finite_numeric_rows, rewrite_safe_divisions, validate_semantic_sql
from contracts.models import (
    AxisEncoding,
    ChartLayout,
    ChartSpec,
    ChartType,
    ChatTurn,
    DriverContribution,
    GlobalFilter,
    LineageMeta,
    QueryRequest,
    SeriesEncoding,
    ValueFormat,
)
from engine.errors import (
    ApexError,
    InvalidRequestError,
    QueryExecutionError,
    QueryTimeoutError,
    SecurityViolationError,
)
from engine.py_sandbox import execute_sandboxed_python
from engine.root_cause import run_root_cause_decomposition
from engine.sql_sandbox import execute_sandboxed_sql
from engine.storage import WorkspacePaths, load_chat_history, save_chat_turn, utc_now_iso

MAX_SELF_HEAL_RETRIES = 3


class CopilotPlan(BaseModel):
    """Structured execution plan chosen by the Copilot router."""

    model_config = ConfigDict(extra="ignore")

    mode: Literal["sql", "python", "root_cause"] = "sql"
    sql: str | None = None
    python_code: str | None = None
    metric_column: str | None = None
    dimension_column: str | None = None
    time_column: str | None = None
    chart_title: str | None = None
    chart_type: ChartType = "bar"
    x_field: str | None = None
    y_field: str | None = None
    value_format: ValueFormat = "number"


class CopilotNarrativeDraft(BaseModel):
    """Narrator draft citing exact executed JSON keys (zero LLM arithmetic)."""

    model_config = ConfigDict(extra="ignore")

    message: str = Field(min_length=5, max_length=2500)
    cited_keys: list[str] = Field(default_factory=list)


class ChartContext(BaseModel):
    """Optional focused chart handoff from 'Ask AI about this Chart'."""

    model_config = ConfigDict(extra="forbid", strict=True)

    chart_id: str | None = None
    title: str
    sql: str | None = None


_PLAN_SYSTEM = (
    "You are the APEX BI Copilot Query Planner. "
    "Given the PII-redacted dataset schema and user question, choose the best deterministic "
    "execution mode:\n"
    "- 'root_cause' for 'why did X drop/increase/change' variance attribution questions.\n"
    "- 'python' for correlation, regression, hypothesis test, clustering, or cohort math "
    "(assign output to variable `result`; `df` is the loaded Polars DataFrame).\n"
    "- 'sql' for all aggregations, comparisons, rankings, trends, and filters using ONLY a "
    "single read-only DuckDB SELECT/WITH query referencing view 'dataset_cleaned'.\n"
    "Include optional chart_title, chart_type, x_field, y_field when a visualization helps. "
    "NEVER compute numeric answers yourself."
)

_HEAL_SYSTEM = (
    "You are the APEX BI SQL Self-Healing Engineer. Fix the failed DuckDB query so it runs "
    "cleanly against view 'dataset_cleaned' using exact column names from the schema."
)

_NARRATOR_SYSTEM = (
    "You are the APEX BI Copilot Analyst. Summarize ONLY the verified JSON result outputs "
    "provided. ZERO MENTAL MATH: never calculate, guess, or fabricate any number absent from "
    "the executed JSON pool. Cite exact keys in cited_keys. Keep responses crisp and direct. "
    "Format large numbers cleanly with commas and up to 2 decimals (e.g. 4,119,640.70, not "
    "4119640.7), preserve exact signs, refer to columns in plain language (e.g. Total Sales "
    "instead of Total_Sales), and for root-cause answers explicitly state the compared "
    "baseline_label and current_label date windows."
)


def _sse(event: str, data: dict[str, object]) -> dict[str, object]:
    return {"event": event, "data": data}


def _chunk_tokens(text: str, words_per_chunk: int = 4) -> list[str]:
    words = text.split(" ")
    chunks: list[str] = []
    for i in range(0, len(words), words_per_chunk):
        piece = " ".join(words[i : i + words_per_chunk])
        if i + words_per_chunk < len(words):
            piece += " "
        chunks.append(piece)
    return chunks


def _build_inline_chart(
    *,
    plan: CopilotPlan,
    sql_used: str,
    rows: list[dict[str, str | int | float | bool | None]],
    col_names: list[str],
    lineage: LineageMeta,
) -> ChartSpec | None:
    if not rows or len(col_names) < 2:
        return None
    x_field = plan.x_field if (plan.x_field and plan.x_field in col_names) else col_names[0]
    y_field = (
        plan.y_field
        if (plan.y_field and plan.y_field in col_names and plan.y_field != x_field)
        else next((c for c in col_names if c != x_field), col_names[0])
    )
    # Only render inline chart if y_field contains at least one numeric value.
    has_numeric_y = any(isinstance(r.get(y_field), (int, float)) for r in rows[:20])
    if not has_numeric_y:
        return None

    x_type: Literal["category", "time", "value"] = (
        "time"
        if any(k in x_field.lower() for k in ("date", "month", "quarter", "year"))
        else "category"
    )
    return ChartSpec(
        chart_id=f"chart_chat_{uuid.uuid4().hex[:8]}",
        title=plan.chart_title or f"{y_field} by {x_field}",
        subtitle="Generated from verified Copilot query",
        chart_type=plan.chart_type,
        sql=sql_used,
        x_axis=AxisEncoding(field=x_field, label=x_field, type=x_type),
        y_axes=[AxisEncoding(field=y_field, label=y_field, type="value")],
        series=[
            SeriesEncoding(
                field=y_field,
                label=y_field,
                axis_index=0,
                value_format=plan.value_format,
                color_slot=1,
            )
        ],
        drill_hierarchy=[],
        cross_filter_column=x_field if x_type == "category" else None,
        layout=ChartLayout(col_span=6, row_span=2, order=0),
        data=rows[:200],
        status="verified",
        error_message=None,
        lineage=lineage,
    )


async def stream_copilot_turn(
    *,
    paths: WorkspacePaths,
    provider: LLMProvider,
    session_id: str,
    message: str,
    active_filters: list[GlobalFilter],
    chart_context: ChartContext | None = None,
    sql_timeout_ms: int = 15_000,
    max_rows_cap: int = 5_000,
    memory_limit_mb: int = 1024,
    python_timeout_sec: int = 15,
) -> AsyncIterator[dict[str, object]]:
    """Execute one conversational Copilot turn with sandbox verification & fact-checking."""
    user_turn = ChatTurn(
        turn_id=f"turn_u_{uuid.uuid4().hex[:10]}",
        session_id=session_id,
        workspace_id=paths.workspace_id,
        role="user",
        message=message.strip(),
        active_filters=active_filters,
        cited_result_keys=[],
        fact_check_status="not_applicable",
        inline_charts=[],
        root_cause_drivers=[],
        lineage=[],
        created_at=utc_now_iso(),
    )
    await asyncio.to_thread(
        save_chat_turn,
        paths,
        turn_id=user_turn.turn_id,
        session_id=session_id,
        role="user",
        turn_json=user_turn.model_dump_json(),
        created_at=user_turn.created_at,
    )

    yield _sse("thinking", {"stage": "planning", "session_id": session_id})

    try:
        ctx = await asyncio.to_thread(build_dataset_context, paths)
    except ApexError as exc:
        yield _sse("error", {"code": exc.code, "message": exc.message})
        return

    # Compact recent history (last 4 turns, message text only — zero raw data).
    raw_history = await asyncio.to_thread(load_chat_history, paths, session_id=session_id, limit=6)
    recent_lines: list[str] = []
    for raw_t in raw_history[-5:-1]:
        try:
            t_obj = ChatTurn.model_validate_json(raw_t)
            recent_lines.append(f"{t_obj.role.upper()}: {t_obj.message[:260]}")
        except ValueError:
            continue

    filter_block = (
        json.dumps([f.model_dump() for f in active_filters], ensure_ascii=False)
        if active_filters
        else "None"
    )
    chart_ctx_block = (
        f"Focused Chart: {chart_context.title}\nFocused Chart SQL: {chart_context.sql or 'N/A'}"
        if chart_context
        else "Focused Chart: None"
    )
    history_block = "\n".join(recent_lines) if recent_lines else "None"

    try:
        plan = await provider.generate_structured(
            tier="fast",
            system_prompt=_PLAN_SYSTEM,
            user_prompt=(
                f"{ctx.to_prompt_block()}\n\n"
                f"Active Global Filters: {filter_block}\n"
                f"{chart_ctx_block}\n"
                f"Recent Conversation:\n{history_block}\n\n"
                f"User Question: {message.strip()}"
            ),
            response_model=CopilotPlan,
            temperature=0.05,
        )
    except ApexError as exc:
        yield _sse("error", {"code": exc.code, "message": exc.message})
        return

    lineage_list: list[LineageMeta] = []
    inline_charts: list[ChartSpec] = []
    root_cause_drivers: list[DriverContribution] = []
    verified_pool: dict[str, object] = {}

    if plan.mode == "root_cause":
        yield _sse(
            "query_executing",
            {
                "mode": "root_cause",
                "metric": plan.metric_column,
                "dimension": plan.dimension_column,
            },
        )
        try:
            rc = await asyncio.to_thread(
                run_root_cause_decomposition,
                paths,
                metric_column=plan.metric_column,
                dimension_column=plan.dimension_column,
                time_column=plan.time_column,
                active_filters=active_filters,
            )
        except ApexError as exc:
            yield _sse("error", {"code": exc.code, "message": exc.message})
            return

        root_cause_drivers = rc.drivers
        inline_charts = [rc.waterfall_chart]
        lineage_list = [rc.lineage]
        verified_pool = {
            "root_cause": {
                "metric": rc.metric_column,
                "dimension": rc.dimension,
                "baseline_total": rc.baseline_total,
                "current_total": rc.current_total,
                "total_delta": rc.total_delta,
                "delta_pct": rc.delta_pct,
                "drivers": [d.model_dump() for d in rc.drivers],
            }
        }
        yield _sse(
            "root_cause_ready",
            {
                "metric_column": rc.metric_column,
                "dimension": rc.dimension,
                "baseline_label": rc.baseline_label,
                "current_label": rc.current_label,
                "baseline_total": rc.baseline_total,
                "current_total": rc.current_total,
                "total_delta": rc.total_delta,
                "delta_pct": rc.delta_pct,
                "drivers": [d.model_dump() for d in rc.drivers],
            },
        )
        yield _sse("chart_ready", {"chart": rc.waterfall_chart.model_dump()})

    elif plan.mode == "python" and plan.python_code:
        yield _sse("query_executing", {"mode": "python"})
        try:
            py_res = await asyncio.to_thread(
                execute_sandboxed_python,
                paths,
                code=plan.python_code,
                target_view="dataset_cleaned",
                timeout_sec=python_timeout_sec,
                max_memory_mb=memory_limit_mb,
                limit=min(max_rows_cap, 500),
                use_cache=True,
            )
        except ApexError as exc:
            yield _sse("error", {"code": exc.code, "message": exc.message})
            return

        lineage_list = [py_res.lineage]
        verified_pool = {
            "python_result": {
                "row_count": py_res.row_count,
                "rows": py_res.rows[:15],
                "summary_stats": py_res.summary_stats,
            }
        }
        chart = _build_inline_chart(
            plan=plan,
            sql_used=py_res.lineage.code,
            rows=py_res.rows,
            col_names=[c.name for c in py_res.columns],
            lineage=py_res.lineage,
        )
        if chart is not None:
            inline_charts = [chart]
            yield _sse("chart_ready", {"chart": chart.model_dump()})

    else:
        current_sql = rewrite_safe_divisions(
            (plan.sql or "SELECT COUNT(*) AS value FROM dataset_cleaned").strip()
        )
        yield _sse("query_executing", {"mode": "sql", "sql": current_sql})

        sql_res = None
        for attempt in range(MAX_SELF_HEAL_RETRIES + 1):
            try:
                semantic_issues = validate_semantic_sql(
                    current_sql,
                    column_roles=ctx.column_roles,
                )
                if semantic_issues:
                    raise QueryExecutionError(semantic_issues[0])
                req = QueryRequest(
                    workspace_id=paths.workspace_id,
                    target_view="dataset_cleaned",
                    sql=current_sql,
                    active_filters=active_filters,
                    limit=min(max_rows_cap, 500),
                    timeout_ms=sql_timeout_ms,
                    use_cache=True,
                )
                sql_res = await asyncio.to_thread(
                    execute_sandboxed_sql,
                    paths,
                    req,
                    max_rows_cap=min(max_rows_cap, 500),
                    memory_limit_mb=memory_limit_mb,
                )
                if not has_finite_numeric_rows(sql_res.rows):
                    raise QueryExecutionError(
                        "Query returned non-finite numeric values (NaN/Infinity)."
                    )
                break
            except (
                SecurityViolationError,
                QueryExecutionError,
                QueryTimeoutError,
                InvalidRequestError,
            ) as exc:
                if attempt >= MAX_SELF_HEAL_RETRIES:
                    yield _sse("error", {"code": exc.code, "message": exc.message})
                    return
                retry_num = attempt + 1
                yield _sse(
                    "self_heal_retry",
                    {
                        "widget_id": "copilot_sql",
                        "widget_kind": "chat_sql",
                        "attempt": retry_num,
                        "max_retries": MAX_SELF_HEAL_RETRIES,
                        "error": exc.message[:220],
                    },
                )
                healed = await provider.generate_structured(
                    tier="reasoning",
                    system_prompt=_HEAL_SYSTEM,
                    user_prompt=(
                        f"Question: {message.strip()}\n"
                        f"Exact dataset_cleaned schema:\n{ctx.schema_summary_text()}\n\n"
                        f"Failed SQL:\n{current_sql}\n\n"
                        f"Sanitized error:\n{exc.message}\n\n"
                        "Return corrected DuckDB SQL."
                    ),
                    response_model=SelfHealedSQL,
                    temperature=0.05,
                )
                current_sql = rewrite_safe_divisions(healed.sql.strip())

        assert sql_res is not None
        lineage_list = [sql_res.lineage]
        verified_pool = {
            "sql_result": {
                "row_count": sql_res.row_count,
                "truncated": sql_res.truncated,
                "rows": sql_res.rows[:20],
            }
        }
        chart = _build_inline_chart(
            plan=plan,
            sql_used=current_sql,
            rows=sql_res.rows,
            col_names=[c.name for c in sql_res.columns],
            lineage=sql_res.lineage,
        )
        if chart is not None:
            inline_charts = [chart]
            yield _sse("chart_ready", {"chart": chart.model_dump()})

    pool_json = json.dumps(verified_pool, indent=2, ensure_ascii=False)
    try:
        draft = await provider.generate_structured(
            tier="reasoning",
            system_prompt=_NARRATOR_SYSTEM,
            user_prompt=(
                f"Question: {message.strip()}\n"
                f"Active Filters: {filter_block}\n"
                f"Verified JSON Query Outputs:\n{pool_json}\n\n"
                "Answer concisely citing exact JSON keys in cited_keys."
            ),
            response_model=CopilotNarrativeDraft,
            temperature=0.1,
        )
    except ApexError as exc:
        yield _sse("error", {"code": exc.code, "message": exc.message})
        return

    final_text = draft.message.strip()
    cited_keys = list(draft.cited_keys)
    fc_report: FactCheckReport = check_narrative_facts(
        final_text,
        verified_pool,
        cited_keys=cited_keys,
        correction_attempts=0,
    )

    if fc_report.unverified_claims:
        initial_bad = len(fc_report.unverified_claims)
        bad_str = ", ".join(c.raw_text for c in fc_report.unverified_claims)
        try:
            corrected = await provider.generate_structured(
                tier="reasoning",
                system_prompt=_NARRATOR_SYSTEM,
                user_prompt=(
                    f"FACT-CHECK FAILURE: These figures are NOT in the verified JSON: {bad_str}.\n"
                    f"Verified JSON ONLY:\n{pool_json}\n\n"
                    "Rewrite using ONLY exact verified figures."
                ),
                response_model=CopilotNarrativeDraft,
                temperature=0.0,
            )
            final_text = corrected.message.strip()
            cited_keys = list(corrected.cited_keys)
            fc_report = check_narrative_facts(
                final_text,
                verified_pool,
                cited_keys=cited_keys,
                correction_attempts=1,
                repaired_claims_count=initial_bad,
            )
        except ApexError:
            pass

    if fc_report.unverified_claims:
        repaired_total = max(fc_report.repaired_claims_count, len(fc_report.unverified_claims))
        det_summary, det_cited = build_deterministic_summary(
            dataset_name=ctx.dataset_name,
            row_count=ctx.row_count,
            verified_results=verified_pool,
        )
        final_text = det_summary
        cited_keys = det_cited
        fc_report = check_narrative_facts(
            final_text,
            verified_pool,
            cited_keys=cited_keys,
            correction_attempts=max(1, fc_report.correction_attempts),
            repaired_claims_count=repaired_total,
            fallback_used=True,
        )

    yield _sse("fact_check_result", fc_report.model_dump())

    # Stream verified prose ONLY after fact-check passes/scrubs so hallucinated digits never flash.
    for chunk in _chunk_tokens(final_text):
        yield _sse("token", {"delta": chunk})

    fc_status: Literal["passed", "corrected", "not_applicable", "failed"] = (
        "passed"
        if fc_report.status == "passed"
        else ("corrected" if fc_report.status == "corrected" else "failed")
    )

    assistant_turn = ChatTurn(
        turn_id=f"turn_a_{uuid.uuid4().hex[:10]}",
        session_id=session_id,
        workspace_id=paths.workspace_id,
        role="assistant",
        message=final_text,
        active_filters=active_filters,
        cited_result_keys=cited_keys,
        fact_check_status=fc_status,
        inline_charts=inline_charts,
        root_cause_drivers=root_cause_drivers,
        lineage=lineage_list,
        created_at=utc_now_iso(),
    )
    await asyncio.to_thread(
        save_chat_turn,
        paths,
        turn_id=assistant_turn.turn_id,
        session_id=session_id,
        role="assistant",
        turn_json=assistant_turn.model_dump_json(),
        created_at=assistant_turn.created_at,
    )
    yield _sse("turn_complete", {"turn": assistant_turn.model_dump()})
