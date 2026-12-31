"""Phase 5 tests: parameterized cross-filtering, root-cause additivity, Copilot SSE, pinning."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from pathlib import Path
from typing import TypeVar

import pytest
from fastapi.testclient import TestClient
from pydantic import BaseModel

from ai.copilot import CopilotNarrativeDraft, CopilotPlan
from ai.provider import ModelTier
from ai.schemas import (
    ChartBlueprint,
    DashboardBlueprint,
    DomainStrategy,
    KPIBlueprint,
    NarrativeDraft,
    SelfHealedSQL,
)
from contracts.models import AxisEncoding, ChartLayout, ChartSpec, ChatTurn, SeriesEncoding
from core.config import Settings
from engine.cross_filter import rewrite_time_granularity_sql
from engine.root_cause import run_root_cause_decomposition
from engine.storage import WorkspacePaths
from main import create_app

TModel = TypeVar("TModel", bound=BaseModel)
REPO_ROOT = Path(__file__).resolve().parents[3]
BENCH_DIR = REPO_ROOT / "data" / "benchmarks"


class ScriptedPhase5Provider:
    """Deterministic LLM double used strictly in tests/ against real DuckDB sandboxes."""

    provider_name = "scripted_p5"

    def __init__(
        self,
        *,
        strategy: DomainStrategy | None = None,
        blueprint: DashboardBlueprint | None = None,
        copilot_plans: list[CopilotPlan] | None = None,
        heals: list[str] | None = None,
        copilot_narratives: list[CopilotNarrativeDraft] | None = None,
    ) -> None:
        self._strategy = strategy
        self._blueprint = blueprint
        self._copilot_plans = list(copilot_plans or [])
        self._heals = list(heals or [])
        self._copilot_narratives = list(copilot_narratives or [])
        self.prompts: list[tuple[str, str]] = []

    def model_for_tier(self, tier: ModelTier) -> str:
        return "p5-fast" if tier == "fast" else "p5-reasoning"

    async def generate_structured(
        self,
        *,
        tier: ModelTier,
        system_prompt: str,
        user_prompt: str,
        response_model: type[TModel],
        temperature: float = 0.1,
    ) -> TModel:
        _ = (tier, system_prompt, temperature)
        self.prompts.append((response_model.__name__, user_prompt))

        if response_model is DomainStrategy and self._strategy is not None:
            return response_model.model_validate(self._strategy.model_dump())
        if response_model is DashboardBlueprint and self._blueprint is not None:
            return response_model.model_validate(self._blueprint.model_dump())
        if response_model is NarrativeDraft:
            return response_model.model_validate(
                NarrativeDraft(
                    executive_summary="Dashboard summary verified directly from DuckDB outputs.",
                    cited_keys=[],
                ).model_dump()
            )
        if response_model is CopilotPlan:
            plan = self._copilot_plans.pop(0)
            return response_model.model_validate(plan.model_dump())
        if response_model is SelfHealedSQL:
            sql = self._heals.pop(0)
            return response_model.model_validate(
                SelfHealedSQL(sql=sql, fix_summary="Fixed column name.").model_dump()
            )
        if response_model is CopilotNarrativeDraft:
            draft = self._copilot_narratives.pop(0)
            return response_model.model_validate(draft.model_dump())
        raise AssertionError(f"Unexpected model request: {response_model}")

    async def stream_text(
        self,
        *,
        tier: ModelTier,
        system_prompt: str,
        user_prompt: str,
        temperature: float = 0.2,
    ) -> AsyncIterator[str]:
        _ = (tier, system_prompt, user_prompt, temperature)
        yield "ok"


def _parse_sse(raw: str) -> list[tuple[str, dict[str, object]]]:
    out: list[tuple[str, dict[str, object]]] = []
    for block in raw.strip().split("\n\n"):
        if not block.strip():
            continue
        evt = ""
        data = ""
        for line in block.splitlines():
            if line.startswith("event:"):
                evt = line[6:].strip()
            elif line.startswith("data:"):
                data = line[5:].strip()
        if evt and data:
            out.append((evt, json.loads(data)))
    return out


def _setup_ecom_workspace(tmp_path: Path) -> tuple[TestClient, object, str, Path]:
    ws_root = tmp_path / "workspaces"
    cfg = Settings(
        apex_env="test",
        apex_workspace_root=ws_root,
        llm_provider="disabled",
    )
    app = create_app(cfg)
    client = TestClient(app)
    ecom = BENCH_DIR / "ecommerce_dirty.csv"
    assert ecom.is_file()
    with ecom.open("rb") as fh:
        up = client.post(
            "/api/v1/workspaces/upload",
            files={"file": ("ecommerce_dirty.csv", fh, "text/csv")},
        )
    assert up.status_code == 201, up.text
    return client, app, str(up.json()["workspace_id"]), ws_root


def test_time_granularity_ast_rewrite() -> None:
    sql = (
        "SELECT DATE_TRUNC('month', order_date) AS period, SUM(gross_revenue) AS rev "
        "FROM dataset_cleaned GROUP BY period ORDER BY period"
    )
    q_sql = rewrite_time_granularity_sql(sql, "quarter")
    assert "'quarter'" in q_sql.lower()
    y_sql = rewrite_time_granularity_sql(sql, "year")
    assert "'year'" in y_sql.lower()


def test_cross_filter_security_accuracy_and_drill_down(tmp_path: Path) -> None:
    client, app, ws_id, _ = _setup_ecom_workspace(tmp_path)

    app.state.llm_provider_override = ScriptedPhase5Provider(
        strategy=DomainStrategy(
            domain="ecommerce",
            dashboard_title="E-Commerce",
            primary_metrics=["gross_revenue"],
            primary_time_column="order_date",
            recommended_dimensions=["category", "region"],
        ),
        blueprint=DashboardBlueprint(
            title="E-Commerce",
            domain="ecommerce",
            kpis=[
                KPIBlueprint(
                    kpi_id="kpi_rev",
                    title="Total Revenue",
                    value_format="currency",
                    currency_code="USD",
                    sql="SELECT ROUND(SUM(gross_revenue), 2) AS value FROM dataset_cleaned",
                )
            ],
            charts=[
                ChartBlueprint(
                    chart_id="chart_trend",
                    title="Revenue Trend",
                    chart_type="line",
                    sql=(
                        "SELECT CAST(DATE_TRUNC('month', order_date) AS VARCHAR) AS period, "
                        "ROUND(SUM(gross_revenue), 2) AS revenue "
                        "FROM dataset_cleaned WHERE order_date IS NOT NULL "
                        "GROUP BY period ORDER BY period"
                    ),
                    x_axis=AxisEncoding(field="period", label="Period", type="time"),
                    y_axes=[AxisEncoding(field="revenue", label="Revenue", type="value")],
                    series=[
                        SeriesEncoding(field="revenue", label="Revenue", value_format="currency")
                    ],
                    layout=ChartLayout(col_span=12, row_span=2, order=0),
                )
            ],
        ),
    )

    gen = client.post(f"/api/v1/workspaces/{ws_id}/dashboard/generate")
    assert gen.status_code == 200
    assert _parse_sse(gen.text)[-1][0] == "dashboard_complete"

    # 1. Adversarial filter column injection rejected cleanly.
    bad_col = client.post(
        f"/api/v1/workspaces/{ws_id}/dashboard/filter",
        json={
            "active_filters": [
                {
                    "column": "category; DROP TABLE dataset_cleaned",
                    "operator": "eq",
                    "values": ["Beauty"],
                }
            ]
        },
    )
    assert bad_col.status_code == 400
    assert bad_col.json()["error"]["code"] == "invalid_filter_column"

    # 2. Adversarial SQLi inside filter value matches 0 rows safely.
    sqli_val = client.post(
        f"/api/v1/workspaces/{ws_id}/dashboard/filter",
        json={
            "active_filters": [{"column": "category", "operator": "eq", "values": ["' OR '1'='1"]}]
        },
    )
    assert sqli_val.status_code == 200
    assert sqli_val.json()["matched_rows"] == 0

    # 3. Real cross-filter accuracy against Beauty category ground truth.
    truth = client.post(
        "/api/v1/query/sql",
        json={
            "workspace_id": ws_id,
            "sql": (
                "SELECT ROUND(SUM(gross_revenue), 2) AS v "
                "FROM dataset_cleaned WHERE category = 'Beauty'"
            ),
        },
    )
    beauty_expected = float(truth.json()["rows"][0]["v"])

    flt = client.post(
        f"/api/v1/workspaces/{ws_id}/dashboard/filter",
        json={
            "active_filters": [{"column": "category", "operator": "eq", "values": ["Beauty"]}],
            "time_granularity": "quarter",
        },
    )
    assert flt.status_code == 200, flt.text
    fj = flt.json()
    assert 0 < fj["matched_rows"] < fj["total_rows"]
    assert fj["kpis"][0]["value"] == pytest.approx(beauty_expected, rel=1e-4)
    assert fj["kpis"][0]["lineage"]["engine"] == "duckdb"
    assert fj["time_granularity"] == "quarter"
    assert len(fj["charts"][0]["data"]) < 20  # quarterly buckets < monthly buckets


def test_root_cause_decomposition_additivity_and_waterfall(tmp_path: Path) -> None:
    _, _, ws_id, ws_root = _setup_ecom_workspace(tmp_path)
    paths = WorkspacePaths.for_workspace(ws_root, ws_id)

    rc = run_root_cause_decomposition(
        paths,
        metric_column="gross_revenue",
        dimension_column="category",
    )
    assert rc.dimension == "category"
    assert len(rc.drivers) >= 2
    assert sum(d.delta_abs for d in rc.drivers) == pytest.approx(rc.total_delta, abs=1e-2)
    assert rc.waterfall_chart.chart_type == "waterfall"
    assert rc.waterfall_chart.lineage is not None


def test_copilot_sse_self_heal_fact_check_history_and_pin_persistence(tmp_path: Path) -> None:
    client, app, ws_id, _ = _setup_ecom_workspace(tmp_path)

    # Fetch real total for Beauty category to test exact fact-check correction.
    truth = client.post(
        "/api/v1/query/sql",
        json={
            "workspace_id": ws_id,
            "sql": (
                "SELECT category, ROUND(SUM(gross_revenue), 2) AS total_rev "
                "FROM dataset_cleaned WHERE gross_revenue IS NOT NULL "
                "GROUP BY category ORDER BY total_rev DESC"
            ),
        },
    )
    top_row = truth.json()["rows"][0]
    top_cat = str(top_row["category"])
    top_rev = float(top_row["total_rev"])

    provider = ScriptedPhase5Provider(
        copilot_plans=[
            # Turn 1: deliberate broken column SQL -> heals on attempt 1!
            CopilotPlan(
                mode="sql",
                sql=(
                    "SELECT category, SUM(nonexistent_rev) AS total_rev "
                    "FROM dataset_cleaned GROUP BY category"
                ),
                chart_title="Top Categories by Revenue",
                chart_type="bar",
                x_field="category",
                y_field="total_rev",
                value_format="currency",
            ),
            # Turn 2: root_cause decomposition mode
            CopilotPlan(
                mode="root_cause",
                metric_column="gross_revenue",
                dimension_column="category",
            ),
        ],
        heals=[
            "SELECT category, ROUND(SUM(gross_revenue), 2) AS total_rev "
            "FROM dataset_cleaned WHERE gross_revenue IS NOT NULL "
            "GROUP BY category ORDER BY total_rev DESC"
        ],
        copilot_narratives=[
            # Turn 1 draft 1: deliberate hallucinated figure ($77.77M)
            CopilotNarrativeDraft(
                message=f"{top_cat} led with $77.77M in revenue.",
                cited_keys=["sql_result.rows[0].total_rev"],
            ),
            # Turn 1 corrected draft: exact verified value
            CopilotNarrativeDraft(
                message=f"{top_cat} led with ${top_rev:,.2f} in verified revenue.",
                cited_keys=["sql_result.rows[0].total_rev"],
            ),
            # Turn 2 root-cause narrative
            CopilotNarrativeDraft(
                message="Variance decomposition completed deterministically across categories.",
                cited_keys=["root_cause.total_delta"],
            ),
        ],
    )
    app.state.llm_provider_override = provider

    # Execute Turn 1 with an active global filter.
    r1 = client.post(
        f"/api/v1/workspaces/{ws_id}/chat",
        json={
            "message": "Compare top categories by revenue",
            "session_id": "sess_p5",
            "active_filters": [],
            "chart_context": {"title": "Overview", "sql": "SELECT 1"},
        },
    )
    assert r1.status_code == 200
    evts1 = _parse_sse(r1.text)
    names1 = [e[0] for e in evts1]
    assert "thinking" in names1
    assert "query_executing" in names1
    assert "self_heal_retry" in names1
    assert "chart_ready" in names1
    assert "fact_check_result" in names1
    assert "token" in names1
    assert names1[-1] == "turn_complete"

    fc1 = next(d for n, d in evts1 if n == "fact_check_result")
    assert fc1["status"] == "corrected"
    assert fc1["unverified_claims"] == []
    turn1 = ChatTurn.model_validate(evts1[-1][1]["turn"])
    assert "$77.77M" not in turn1.message
    assert len(turn1.inline_charts) == 1
    pinned_candidate = ChartSpec.model_validate(turn1.inline_charts[0].model_dump())

    # Execute Turn 2 (root_cause mode).
    r2 = client.post(
        f"/api/v1/workspaces/{ws_id}/chat",
        json={
            "message": "Why did gross_revenue change?",
            "session_id": "sess_p5",
        },
    )
    assert r2.status_code == 200
    evts2 = _parse_sse(r2.text)
    names2 = [e[0] for e in evts2]
    assert "root_cause_ready" in names2
    assert "chart_ready" in names2
    turn2 = ChatTurn.model_validate(evts2[-1][1]["turn"])
    assert len(turn2.root_cause_drivers) >= 2
    assert turn2.inline_charts[0].chart_type == "waterfall"

    # Verify history persistence (2 user + 2 assistant turns).
    hist = client.get(f"/api/v1/workspaces/{ws_id}/chat/history?session_id=sess_p5")
    assert hist.status_code == 200
    turns = [ChatTurn.model_validate(t) for t in hist.json()]
    assert len(turns) == 4
    assert [t.role for t in turns] == ["user", "assistant", "user", "assistant"]

    # Pin chart from Turn 1 -> verify recomputation under cross-filter -> unpin.
    pin_resp = client.post(
        f"/api/v1/workspaces/{ws_id}/widgets/pin",
        json={"chart": pinned_candidate.model_dump()},
    )
    assert pin_resp.status_code == 201
    assert pin_resp.json()["pinned"] is True
    assert pin_resp.json()["total_pinned"] == 1

    flt = client.post(
        f"/api/v1/workspaces/{ws_id}/dashboard/filter",
        json={"active_filters": [{"column": "category", "operator": "eq", "values": [top_cat]}]},
    )
    assert flt.status_code == 200
    pinned_after = flt.json()["pinned_charts"]
    assert len(pinned_after) == 1
    assert len(pinned_after[0]["data"]) == 1
    assert pinned_after[0]["data"][0]["category"] == top_cat

    unpin_resp = client.delete(f"/api/v1/workspaces/{ws_id}/widgets/{pinned_candidate.chart_id}")
    assert unpin_resp.status_code == 200
    assert unpin_resp.json()["total_pinned"] == 0

    # Deleting again returns 404.
    unpin_again = client.delete(f"/api/v1/workspaces/{ws_id}/widgets/{pinned_candidate.chart_id}")
    assert unpin_again.status_code == 404
