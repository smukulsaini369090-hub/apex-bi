"""Phase 3 tests: PII masking, SQL self-healing, fact-checking, SSE, persistence, OpenAI adapter."""

from __future__ import annotations

import json
import os
from collections.abc import AsyncIterator
from pathlib import Path
from typing import TypeVar

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import BaseModel

from ai.context_builder import build_dataset_context
from ai.fact_checker import check_narrative_facts, scrub_unverified_sentences
from ai.provider import ModelTier, OpenAICompatProvider, build_llm_provider
from ai.schemas import (
    ChartBlueprint,
    DashboardBlueprint,
    DashboardEnvelope,
    DomainStrategy,
    KPIBlueprint,
    NarrativeDraft,
    SelfHealedSQL,
)
from contracts.models import AxisEncoding, ChartLayout, DashboardSpec, SeriesEncoding
from core.config import Settings
from main import create_app

TModel = TypeVar("TModel", bound=BaseModel)
REPO_ROOT = Path(__file__).resolve().parents[3]
BENCH_DIR = REPO_ROOT / "data" / "benchmarks"


class ScriptedLLMProvider:
    """Deterministic test double executing ONLY in tests/ against real DuckDB sandboxes."""

    provider_name = "scripted_test"

    def __init__(
        self,
        *,
        strategy: DomainStrategy,
        blueprint: DashboardBlueprint,
        heals: dict[str, list[str]],
        narratives: list[NarrativeDraft],
    ) -> None:
        self._strategy = strategy
        self._blueprint = blueprint
        self._heals = {k: list(v) for k, v in heals.items()}
        self._narratives = list(narratives)
        self.recorded_prompts: list[tuple[str, str]] = []

    def model_for_tier(self, tier: ModelTier) -> str:
        return "scripted-fast" if tier == "fast" else "scripted-reasoning"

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
        self.recorded_prompts.append((response_model.__name__, user_prompt))

        if response_model is DomainStrategy:
            return response_model.model_validate(self._strategy.model_dump())
        if response_model is DashboardBlueprint:
            return response_model.model_validate(self._blueprint.model_dump())
        if response_model is SelfHealedSQL:
            for widget_id, queue in self._heals.items():
                if f"Widget: {widget_id}" in user_prompt and queue:
                    return response_model.model_validate(
                        SelfHealedSQL(
                            sql=queue.pop(0), fix_summary="Corrected column."
                        ).model_dump()
                    )
            return response_model.model_validate(
                SelfHealedSQL(sql="SELECT nonexistent_still_bad FROM dataset_cleaned").model_dump()
            )
        if response_model is NarrativeDraft:
            draft = (
                self._narratives.pop(0)
                if self._narratives
                else NarrativeDraft(
                    executive_summary=(
                        "Verified summary based strictly on executed dataset outputs."
                    ),
                    cited_keys=[],
                )
            )
            return response_model.model_validate(draft.model_dump())
        raise AssertionError(f"Unexpected response_model: {response_model}")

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


def _parse_sse_stream(raw_text: str) -> list[tuple[str, dict[str, object]]]:
    events: list[tuple[str, dict[str, object]]] = []
    for block in raw_text.strip().split("\n\n"):
        if not block.strip():
            continue
        evt_name = ""
        data_line = ""
        for line in block.splitlines():
            if line.startswith("event:"):
                evt_name = line[6:].strip()
            elif line.startswith("data:"):
                data_line = line[5:].strip()
        if evt_name and data_line:
            events.append((evt_name, json.loads(data_line)))
    return events


def _upload_benchmark(client: TestClient, filename: str, mime: str) -> str:
    path = BENCH_DIR / filename
    assert path.is_file(), f"Missing benchmark file {path}"
    with path.open("rb") as fh:
        resp = client.post(
            "/api/v1/workspaces/upload",
            files={"file": (filename, fh, mime)},
        )
    assert resp.status_code == 201, resp.text
    return str(resp.json()["workspace_id"])


def test_context_builder_redacts_pii_and_limits_samples(tmp_path: Path) -> None:
    cfg = Settings(
        apex_env="test",
        apex_workspace_root=tmp_path / "workspaces",
        llm_provider="disabled",
    )
    app = create_app(cfg)
    client = TestClient(app)
    ws_id = _upload_benchmark(client, "ecommerce_dirty.csv", "text/csv")

    from engine.storage import WorkspacePaths

    paths = WorkspacePaths.for_workspace(cfg.resolved_workspace_root, ws_id)
    ctx = build_dataset_context(paths)
    prompt = ctx.to_prompt_block()

    assert len(ctx.sample_rows) == 5
    assert "customer_email" in ctx.redacted_columns
    assert "customer_phone" in ctx.redacted_columns
    assert "<UNTRUSTED_DATASET_METADATA>" in prompt
    assert "</UNTRUSTED_DATASET_METADATA>" in prompt
    assert "@example.test" not in prompt
    assert "+1-555-" not in prompt
    assert "[REDACTED_EMAIL]" in prompt
    assert "[REDACTED_PHONE]" in prompt


def test_full_pipeline_self_heal_fact_check_sse_and_stale_detection(tmp_path: Path) -> None:
    cfg = Settings(
        apex_env="test",
        apex_workspace_root=tmp_path / "workspaces",
        llm_provider="disabled",
    )
    app = create_app(cfg)
    client = TestClient(app)
    ws_id = _upload_benchmark(client, "ecommerce_dirty.csv", "text/csv")

    # Fetch real total revenue via Phase 2 SQL sandbox so our narrative test correction is exact.
    real_rev_resp = client.post(
        "/api/v1/query/sql",
        json={
            "workspace_id": ws_id,
            "sql": "SELECT ROUND(SUM(gross_revenue), 2) AS value FROM dataset_cleaned",
        },
    )
    assert real_rev_resp.status_code == 200
    real_total = float(real_rev_resp.json()["rows"][0]["value"])
    real_total_millions = real_total / 1_000_000.0

    # Script deliberately broken SQL (bad column), blocked SQLi, and permanently broken chart.
    strategy = DomainStrategy(
        domain="ecommerce",
        dashboard_title="E-Commerce Revenue Command Center",
        primary_metrics=["gross_revenue", "quantity"],
        primary_time_column="order_date",
        recommended_dimensions=["category", "region", "channel"],
    )
    blueprint = DashboardBlueprint(
        title="E-Commerce Revenue Command Center",
        domain="ecommerce",
        kpis=[
            KPIBlueprint(
                kpi_id="kpi_total_rev",
                title="Gross Revenue",
                metric_column="gross_revenue",
                value_format="currency",
                currency_code="USD",
                # Deliberate bad column -> self-heals on attempt 1!
                sql="SELECT SUM(total_sales_wrong_col) AS value FROM dataset_cleaned",
                delta_sql=(
                    "SELECT ROUND(SUM(gross_revenue) * 0.9, 2) AS previous_value "
                    "FROM dataset_cleaned"
                ),
            ),
            KPIBlueprint(
                kpi_id="kpi_orders",
                title="Clean Orders",
                value_format="number",
                sql="SELECT COUNT(*) AS value FROM dataset_cleaned",
            ),
        ],
        charts=[
            ChartBlueprint(
                chart_id="chart_rev_by_cat",
                title="Revenue by Category",
                chart_type="bar",
                # Deliberate sandbox violation -> self-heals on attempt 1!
                sql="SELECT * FROM read_csv('/etc/passwd')",
                x_axis=AxisEncoding(field="category", label="Category", type="category"),
                y_axes=[AxisEncoding(field="revenue", label="Revenue", type="value")],
                series=[SeriesEncoding(field="revenue", label="Revenue", value_format="currency")],
                cross_filter_column="category",
                layout=ChartLayout(col_span=6, row_span=2, order=0),
            ),
            ChartBlueprint(
                chart_id="chart_hopeless",
                title="Unfixable Chart",
                chart_type="line",
                sql="SELECT nope FROM dataset_cleaned",
                x_axis=AxisEncoding(field="nope", label="Nope", type="time"),
                y_axes=[AxisEncoding(field="y", label="Y", type="value")],
                series=[SeriesEncoding(field="y", label="Y")],
                layout=ChartLayout(col_span=6, row_span=2, order=1),
            ),
        ],
    )

    heals = {
        "kpi_total_rev": ["SELECT ROUND(SUM(gross_revenue), 2) AS value FROM dataset_cleaned"],
        "chart_rev_by_cat": [
            "SELECT category, ROUND(SUM(gross_revenue), 2) AS revenue "
            "FROM dataset_cleaned GROUP BY category ORDER BY revenue DESC"
        ],
        # chart_hopeless intentionally fails all 3 retries -> gracefully omitted.
    }

    narratives = [
        # First draft contains deliberate hallucination ($99.99M)!
        NarrativeDraft(
            executive_summary="Total gross revenue reached $99.99M across 24,250 clean orders.",
            cited_keys=["kpi_total_rev.value", "kpi_orders.value"],
        ),
        # Correction draft cites exact verified figures only.
        NarrativeDraft(
            executive_summary=(
                f"Total gross revenue reached ${real_total_millions:.2f}M "
                "across 24,250 clean orders."
            ),
            cited_keys=["kpi_total_rev.value", "kpi_orders.value"],
        ),
    ]

    app.state.llm_provider_override = ScriptedLLMProvider(
        strategy=strategy,
        blueprint=blueprint,
        heals=heals,
        narratives=narratives,
    )

    sse_resp = client.post(f"/api/v1/workspaces/{ws_id}/dashboard/generate")
    assert sse_resp.status_code == 200
    assert "text/event-stream" in sse_resp.headers["content-type"]

    events = _parse_sse_stream(sse_resp.text)
    event_names = [e[0] for e in events]
    assert "stage_started" in event_names
    assert "stage_completed" in event_names
    assert "self_heal_retry" in event_names
    assert "kpi_ready" in event_names
    assert "chart_ready" in event_names
    assert "fact_check_result" in event_names
    assert event_names[-1] == "dashboard_complete"

    # Verify self-healing fired for kpi_total_rev, chart_rev_by_cat, and chart_hopeless (x3).
    healed_ids = [str(d["widget_id"]) for name, d in events if name == "self_heal_retry"]
    assert "kpi_total_rev" in healed_ids
    assert "chart_rev_by_cat" in healed_ids
    assert healed_ids.count("chart_hopeless") == 3

    # Verify fact-checker caught $99.99M and forced correction pass.
    fc_event = next(d for name, d in events if name == "fact_check_result")
    assert fc_event["status"] == "corrected"
    assert fc_event["correction_attempts"] == 1
    assert fc_event["unverified_claims"] == []

    # Validate final dashboard against canonical DashboardSpec contract.
    done_payload = events[-1][1]
    env = DashboardEnvelope.model_validate(done_payload)
    dash = DashboardSpec.model_validate(env.dashboard.model_dump())
    assert dash.fact_checked is True
    assert len(dash.kpis) == 2
    assert len(dash.charts) == 1  # chart_hopeless omitted gracefully
    assert dash.charts[0].chart_id == "chart_rev_by_cat"
    assert dash.charts[0].lineage is not None
    assert dash.kpis[0].value == pytest.approx(real_total, rel=1e-4)
    assert dash.kpis[0].delta_pct is not None
    assert "$99.99M" not in dash.executive_summary

    # Verify persistence via GET /dashboard (not stale).
    get_resp = client.get(f"/api/v1/workspaces/{ws_id}/dashboard")
    assert get_resp.status_code == 200
    loaded = DashboardEnvelope.model_validate(get_resp.json())
    assert loaded.is_stale is False
    assert loaded.dashboard.dashboard_id == dash.dashboard_id

    # Mutate cleaning recipe -> version hash changes -> GET /dashboard flags is_stale=True!
    recipe = client.get(f"/api/v1/workspaces/{ws_id}/recipe").json()
    dedup_step = next(s for s in recipe["steps"] if s["operation"] == "drop_duplicates")
    apply_resp = client.post(
        f"/api/v1/workspaces/{ws_id}/cleaning/apply",
        json={"toggles": {dedup_step["step_id"]: False}},
    )
    assert apply_resp.status_code == 200
    stale_resp = client.get(f"/api/v1/workspaces/{ws_id}/dashboard")
    assert stale_resp.status_code == 200
    assert stale_resp.json()["is_stale"] is True


def test_pipeline_runs_on_finance_xlsx_and_saas_csv(tmp_path: Path) -> None:
    cfg = Settings(
        apex_env="test",
        apex_workspace_root=tmp_path / "workspaces",
        llm_provider="disabled",
    )
    app = create_app(cfg)
    client = TestClient(app)

    fin_ws = _upload_benchmark(
        client,
        "finance_multisheet.xlsx",
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    app.state.llm_provider_override = ScriptedLLMProvider(
        strategy=DomainStrategy(
            domain="finance",
            dashboard_title="Finance Ledger Overview",
            primary_metrics=["amount"],
        ),
        blueprint=DashboardBlueprint(
            title="Finance Ledger Overview",
            domain="finance",
            kpis=[
                KPIBlueprint(
                    kpi_id="kpi_entries",
                    title="Ledger Entries",
                    value_format="number",
                    sql="SELECT COUNT(*) AS value FROM dataset_cleaned",
                )
            ],
            charts=[
                ChartBlueprint(
                    chart_id="chart_acct",
                    title="Amount by Account Type",
                    chart_type="bar",
                    sql=(
                        "SELECT account_type, ROUND(SUM(amount), 2) AS total_amt "
                        "FROM dataset_cleaned GROUP BY account_type ORDER BY total_amt DESC"
                    ),
                    x_axis=AxisEncoding(field="account_type", label="Account", type="category"),
                    y_axes=[AxisEncoding(field="total_amt", label="Amount", type="value")],
                    series=[
                        SeriesEncoding(field="total_amt", label="Amount", value_format="currency")
                    ],
                    layout=ChartLayout(col_span=12, row_span=2, order=0),
                )
            ],
        ),
        heals={},
        narratives=[
            NarrativeDraft(
                executive_summary="Ledger overview verified from cleaned DuckDB views.",
                cited_keys=["kpi_entries.value"],
            )
        ],
    )
    r_fin = client.post(f"/api/v1/workspaces/{fin_ws}/dashboard/generate")
    assert r_fin.status_code == 200
    assert _parse_sse_stream(r_fin.text)[-1][0] == "dashboard_complete"

    saas_ws = _upload_benchmark(client, "saas_metrics_dirty.csv", "text/csv")
    app.state.llm_provider_override = ScriptedLLMProvider(
        strategy=DomainStrategy(
            domain="saas",
            dashboard_title="SaaS Metrics Overview",
            primary_metrics=["mrr", "arr"],
        ),
        blueprint=DashboardBlueprint(
            title="SaaS Metrics Overview",
            domain="saas",
            kpis=[
                KPIBlueprint(
                    kpi_id="kpi_accts",
                    title="Accounts",
                    value_format="number",
                    sql="SELECT COUNT(*) AS value FROM dataset_cleaned",
                )
            ],
            charts=[
                ChartBlueprint(
                    chart_id="chart_tier",
                    title="MRR by Plan Tier",
                    chart_type="treemap",
                    sql=(
                        "SELECT plan_tier, ROUND(SUM(mrr), 2) AS total_mrr "
                        "FROM dataset_cleaned WHERE mrr IS NOT NULL GROUP BY plan_tier"
                    ),
                    x_axis=AxisEncoding(field="plan_tier", label="Tier", type="category"),
                    y_axes=[AxisEncoding(field="total_mrr", label="MRR", type="value")],
                    series=[
                        SeriesEncoding(field="total_mrr", label="MRR", value_format="currency")
                    ],
                    layout=ChartLayout(col_span=12, row_span=2, order=0),
                )
            ],
        ),
        heals={},
        narratives=[
            NarrativeDraft(
                executive_summary="SaaS overview compiled cleanly from verified queries.",
                cited_keys=["kpi_accts.value"],
            )
        ],
    )
    r_saas = client.post(f"/api/v1/workspaces/{saas_ws}/dashboard/generate")
    assert r_saas.status_code == 200
    assert _parse_sse_stream(r_saas.text)[-1][0] == "dashboard_complete"


def test_fact_checker_math_and_sentence_scrub() -> None:
    pool = {"kpi_rev": {"value": 1537197.12, "delta_pct": 0.1302}}
    ok_report = check_narrative_facts(
        "Revenue hit $1.54M in 2026, up 13.02% versus Q1.",
        pool,
        cited_keys=["kpi_rev.value", "kpi_rev.delta_pct"],
    )
    assert ok_report.status == "passed"
    assert ok_report.unverified_claims == []

    bad_report = check_narrative_facts(
        "Revenue hit $1.54M overall. Margin jumped to $9.99M last month.",
        pool,
    )
    assert bad_report.status == "flagged"
    assert len(bad_report.unverified_claims) == 1
    assert bad_report.unverified_claims[0].raw_text == "$9.99M"
    scrubbed = scrub_unverified_sentences(
        "Revenue hit $1.54M overall. Margin jumped to $9.99M last month.",
        bad_report.unverified_claims,
    )
    assert "$9.99M" not in scrubbed
    assert "$1.54M" in scrubbed


@pytest.mark.anyio
async def test_openai_compat_adapter_handles_429_and_json_fallback() -> None:
    calls: list[dict[str, object]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        calls.append(body)
        if len(calls) == 1:
            return httpx.Response(429, headers={"Retry-After": "0.01"}, json={"error": "rate"})
        if len(calls) == 2:
            # Simulate router rejecting response_format=json_schema
            return httpx.Response(400, json={"error": "json_schema unsupported"})
        # Third call succeeds in json_object mode with fenced JSON
        content = (
            "```json\n"
            '{"domain":"saas","dashboard_title":"ARR Health","primary_metrics":["mrr"]}\n'
            "```"
        )
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": content}}]},
        )

    provider = OpenAICompatProvider(
        base_url="http://mock-router.local/v1",
        api_key="test-placeholder",
        fast_model="fast-model",
        reasoning_model="reason-model",
        timeout_sec=10,
        max_retries=2,
        transport=httpx.MockTransport(handler),
    )
    result = await provider.generate_structured(
        tier="fast",
        system_prompt="Classify domain.",
        user_prompt="Dataset stats.",
        response_model=DomainStrategy,
    )
    assert result.domain == "saas"
    assert result.dashboard_title == "ARR Health"
    assert len(calls) == 3
    assert calls[0]["model"] == "fast-model"
    assert calls[2]["response_format"] == {"type": "json_object"}


def test_generate_fails_closed_503_when_llm_disabled(tmp_path: Path) -> None:
    cfg = Settings(
        apex_env="test",
        apex_workspace_root=tmp_path / "workspaces",
        llm_provider="disabled",
    )
    client = TestClient(create_app(cfg))
    ws_id = _upload_benchmark(client, "saas_metrics_dirty.csv", "text/csv")
    resp = client.post(f"/api/v1/workspaces/{ws_id}/dashboard/generate")
    assert resp.status_code == 503
    assert resp.json()["error"]["code"] == "llm_disabled"


def test_gemini_key_pool_deduplicates_and_redacts_aq_tokens() -> None:
    from pydantic import SecretStr

    from core.logging import redact_text

    k1 = "k_" + "alpha_1111"
    k2 = "k_" + "beta_2222"
    cfg = Settings(
        llm_provider="gemini",
        gemini_api_key=SecretStr(k1),
        gemini_api_keys=SecretStr(f"{k1}, {k2}, {k2}"),
    )
    assert cfg.resolved_gemini_api_keys == [k1, k2]

    aq_sample = "".join(["AQ", ".", "SyntheticExampleToken123456"])
    assert aq_sample not in redact_text(f"upstream failed with {aq_sample}")
    assert "XXXX...YYYY" in redact_text(f"upstream failed with {aq_sample}")


@pytest.mark.live_llm
@pytest.mark.anyio
async def test_live_llm_smoke_opt_in() -> None:
    if os.environ.get("RUN_LIVE_LLM_TESTS") != "1":
        pytest.skip("Set RUN_LIVE_LLM_TESTS=1 to run live LLM test.")
    cfg = Settings()
    provider = build_llm_provider(cfg)
    res = await provider.generate_structured(
        tier="fast",
        system_prompt="Return a valid DomainStrategy JSON.",
        user_prompt="Columns: order_date (Date), revenue (Double), category (String).",
        response_model=DomainStrategy,
    )
    assert res.domain in (
        "sales",
        "ecommerce",
        "finance",
        "saas",
        "hr",
        "marketing",
        "operations",
        "generic",
    )
