"""Phase 10 tests: circuit breaker, schema sanitizer, semantic BI math, safety floor & FC."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from pathlib import Path
from types import SimpleNamespace
from typing import TypeVar
from unittest.mock import AsyncMock

import httpx
import pytest
from fastapi.testclient import TestClient
from google.genai import errors as genai_errors
from httpx import ASGITransport, AsyncClient
from pydantic import BaseModel

from ai.fact_checker import build_deterministic_summary, check_narrative_facts
from ai.orchestrator import generate_dashboard_stream
from ai.provider import (
    GeminiProvider,
    reset_gemini_circuit_breaker,
    sanitize_json_schema_for_gemini,
)
from ai.schemas import (
    DashboardBlueprint,
    DomainStrategy,
    NarrativeDraft,
    SelfHealedSQL,
)
from ai.sql_guard import (
    build_deterministic_fallback_blueprint,
    classify_semantic_role,
    rewrite_safe_divisions,
    validate_semantic_sql,
)
from core.config import Settings
from engine.storage import WorkspacePaths
from main import create_app

T = TypeVar("T", bound=BaseModel)


class _MiniResp(BaseModel):
    status: str


class _NestedInner(BaseModel):
    label: str
    score: float | None = None


class _NestedOuter(BaseModel):
    title: str
    items: list[_NestedInner]


def _ingest_csv(tmp_path: Path, name: str, csv_text: str) -> WorkspacePaths:
    ws_root = tmp_path / "workspaces"
    ws_root.mkdir(parents=True, exist_ok=True)
    cfg = Settings(apex_env="test", apex_workspace_root=ws_root, llm_provider="disabled")
    client = TestClient(create_app(cfg))
    resp = client.post(
        "/api/v1/workspaces/upload",
        files={"file": (name, csv_text.encode("utf-8"), "text/csv")},
    )
    assert resp.status_code == 201, resp.text
    return WorkspacePaths.for_workspace(ws_root, str(resp.json()["workspace_id"]))


def test_gemini_schema_sanitizer_dereferences_defs_and_strips_draft_keywords() -> None:
    raw = _NestedOuter.model_json_schema()
    assert "$defs" in raw
    clean = sanitize_json_schema_for_gemini(raw)
    serialized = json.dumps(clean)
    assert "$defs" not in serialized
    assert "$ref" not in serialized
    assert '"additionalProperties"' not in serialized
    assert '"default"' not in serialized

    def _has_metadata_title(node: object, *, in_properties: bool = False) -> bool:
        if isinstance(node, dict):
            for k, v in node.items():
                if k == "title" and not in_properties:
                    return True
                if k == "properties" and isinstance(v, dict):
                    if any(_has_metadata_title(prop_schema) for prop_schema in v.values()):
                        return True
                elif _has_metadata_title(v):
                    return True
        elif isinstance(node, list):
            return any(_has_metadata_title(item) for item in node)
        return False

    assert not _has_metadata_title(clean)
    assert '"nullable": true' in serialized


def test_semantic_sql_guard_blocks_bad_sums_and_rewrites_divisions() -> None:
    roles = {
        "customer_id": "identifier",
        "order_year": "non_additive_measure",
        "discount_pct": "non_additive_measure",
        "unit_price": "non_additive_measure",
        "quantity": "additive_measure",
        "revenue": "additive_measure",
    }

    for bad_sql in [
        'SELECT SUM("customer_id") AS value FROM dataset_cleaned',
        'SELECT SUM("order_year") AS value FROM dataset_cleaned',
        'SELECT SUM("discount_pct") AS value FROM dataset_cleaned',
        'SELECT SUM("unit_price") AS value FROM dataset_cleaned',
    ]:
        issues = validate_semantic_sql(bad_sql, column_roles=roles)
        assert issues, f"Expected semantic math violation for: {bad_sql}"

    # Valid weighted expression & COUNT(DISTINCT) pass cleanly
    assert not validate_semantic_sql(
        'SELECT SUM("unit_price" * "quantity") AS value FROM dataset_cleaned',
        column_roles=roles,
    )
    assert not validate_semantic_sql(
        'SELECT COUNT(DISTINCT "customer_id") AS value FROM dataset_cleaned',
        column_roles=roles,
    )

    # Division rewrite wraps column denominator in NULLIF(..., 0)
    raw_div = 'SELECT SUM("revenue") / SUM("quantity") AS avg_price FROM dataset_cleaned'
    assert validate_semantic_sql(raw_div, column_roles=roles)
    rewritten = rewrite_safe_divisions(raw_div)
    assert "NULLIF(" in rewritten.upper()
    assert not validate_semantic_sql(rewritten, column_roles=roles)

    # Role classification catches messy Excel columns
    assert (
        classify_semantic_role(
            name="Order ID #",
            duckdb_type="BIGINT",
            semantic_type="identifier",
            cardinality_ratio=1.0,
            distinct_count=100,
            row_count=100,
        )
        == "identifier"
    )
    assert (
        classify_semantic_role(
            name="Margin (%)",
            duckdb_type="DOUBLE",
            semantic_type="percentage",
            cardinality_ratio=0.5,
            distinct_count=50,
            row_count=100,
        )
        == "non_additive_measure"
    )


def test_fact_checker_catches_sign_scale_word_and_builds_deterministic_summary() -> None:
    pool = {
        "kpi_rev": {"title": "Total Revenue", "value": 1_500_000.0},
        "kpi_delta": {"title": "YoY Change", "value": -12.0},
        "ch_cat": {"title": "Revenue by Category", "rows": [{"category": "Home", "rev": 640_000}]},
    }

    # Fabricated currency
    rep1 = check_narrative_facts("Total revenue reached $99.9M.", pool)
    assert rep1.unverified_claims and not rep1.verified

    # Sign inversion (+12% vs stored -12%)
    rep2 = check_narrative_facts("Revenue grew +12% year-over-year.", pool)
    assert rep2.unverified_claims and not rep2.verified

    # Wrong scale (1.5K vs 1.5M)
    rep3 = check_narrative_facts("Revenue reached $1.5K.", pool)
    assert rep3.unverified_claims and not rep3.verified

    # Written word scale (99 million)
    rep4 = check_narrative_facts("Revenue hit 99 million last quarter.", pool)
    assert rep4.unverified_claims and not rep4.verified

    # Exact valid match (including rounding + correct sign)
    rep_ok = check_narrative_facts(
        "Total revenue is $1.5M with a -12.0% change.",
        pool,
        cited_keys=["kpi_rev", "kpi_delta"],
    )
    assert rep_ok.verified and not rep_ok.unverified_claims

    # Deterministic fallback summary strictly verifies 100%
    summary, cited = build_deterministic_summary(
        dataset_name="Sales",
        row_count=100,
        verified_results=pool,
    )
    rep_det = check_narrative_facts(summary, pool, cited_keys=cited, fallback_used=True)
    assert rep_det.verified and rep_det.fallback_used and rep_det.status == "corrected"


@pytest.mark.anyio
async def test_circuit_breaker_skips_dead_key_and_falls_back_reasoning_to_fast() -> None:
    reset_gemini_circuit_breaker()
    provider = GeminiProvider(
        api_key="BAD_DEAD_KEY_0001",
        api_keys=["GOOD_VALID_KEY_0002"],
        fast_model="gemini-3.5-flash-lite",
        reasoning_model="gemini-3.5-flash",
        max_retries=0,
    )
    dead_err = genai_errors.APIError(
        400,
        {
            "error": {
                "code": 400,
                "message": "API key not valid. Please pass a valid API key.",
                "status": "INVALID_ARGUMENT",
            }
        },
    )
    timeout_err = genai_errors.APIError(
        504,
        {"error": {"code": 504, "message": "Deadline expired", "status": "DEADLINE_EXCEEDED"}},
    )
    dead_mock = AsyncMock(side_effect=dead_err)

    async def _good_side_effect(*, model: str, contents: str, config: object) -> object:
        if model == "gemini-3.5-flash":
            raise timeout_err
        return SimpleNamespace(text=json.dumps({"status": "ok"}))

    good_mock = AsyncMock(side_effect=_good_side_effect)
    provider._clients = [
        SimpleNamespace(aio=SimpleNamespace(models=SimpleNamespace(generate_content=dead_mock))),
        SimpleNamespace(aio=SimpleNamespace(models=SimpleNamespace(generate_content=good_mock))),
    ]  # type: ignore[assignment]

    # Call 1: rotates past dead key AND falls back from slow reasoning model (504) -> fast model
    res1 = await provider.generate_structured(
        tier="reasoning",
        system_prompt="Return status JSON.",
        user_prompt="ping",
        response_model=_MiniResp,
    )
    assert res1.status == "ok"
    assert dead_mock.await_count == 1

    # Call 2: circuit breaker skips dead key completely (await count stays 1!)
    res2 = await provider.generate_structured(
        tier="fast",
        system_prompt="Return status JSON.",
        user_prompt="ping2",
        response_model=_MiniResp,
    )
    assert res2.status == "ok"
    assert dead_mock.await_count == 1
    reset_gemini_circuit_breaker()


@pytest.mark.anyio
async def test_gemini_schema_400_downgrades_to_json_object_mode() -> None:
    reset_gemini_circuit_breaker()
    provider = GeminiProvider(
        api_key="GOOD_SCHEMA_TEST_KEY",
        fast_model="gemini-3.5-flash-lite",
        reasoning_model="gemini-3.5-flash-lite",
        max_retries=0,
    )
    call_count = 0

    async def _schema_fail_once(*, model: str, contents: str, config: object) -> object:
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            raise genai_errors.APIError(
                400,
                {
                    "error": {
                        "code": 400,
                        "message": "Invalid JSON schema constraint",
                        "status": "INVALID_ARGUMENT",
                    }
                },
            )
        return SimpleNamespace(text=json.dumps({"status": "downgraded_ok"}))

    provider._clients = [
        SimpleNamespace(
            aio=SimpleNamespace(
                models=SimpleNamespace(generate_content=AsyncMock(side_effect=_schema_fail_once))
            )
        )
    ]  # type: ignore[assignment]
    res = await provider.generate_structured(
        tier="fast",
        system_prompt="Return status JSON.",
        user_prompt="hi",
        response_model=_MiniResp,
    )
    assert res.status == "downgraded_ok"
    assert call_count == 2
    reset_gemini_circuit_breaker()


@pytest.mark.anyio
async def test_probe_rejects_non_json_structured_output(tmp_path: Path) -> None:
    cfg = Settings(apex_env="test", apex_workspace_root=tmp_path / "ws", llm_provider="disabled")
    app = create_app(cfg)

    def _bad_json_probe(request: httpx.Request) -> httpx.Response:
        if "/models?pageSize=" in str(request.url):
            return httpx.Response(
                200,
                json={
                    "models": [
                        {
                            "name": "models/gemini-3-pro-image",
                            "supportedGenerationMethods": ["generateContent"],
                        },
                        {
                            "name": "models/gemini-3.5-flash-lite",
                            "supportedGenerationMethods": ["generateContent"],
                        },
                    ]
                },
            )
        return httpx.Response(
            200,
            json={"candidates": [{"content": {"parts": [{"text": "NOT JSON AT ALL"}]}}]},
        )

    app.state.settings_probe_transport = httpx.MockTransport(_bad_json_probe)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        res = await client.post(
            "/api/v1/settings/ai/test",
            json={"provider": "gemini", "api_keys": ["AQ.FAKE_PROBE_KEY_9999"]},
        )
        assert res.status_code == 200
        body = res.json()
        assert body["ok"] is False
        assert body["per_key_results"][0]["status"] == "error"
        assert "structured JSON" in body["per_key_results"][0]["reason"]
        assert "gemini-3-pro-image" not in body["detected_models"]


class _ScriptedPhase10Provider:
    provider_name = "scripted"

    def __init__(self, *, mode: str) -> None:
        self._mode = mode
        self._narrative_calls = 0

    def model_for_tier(self, tier: str) -> str:
        return "scripted-model"

    async def generate_structured(
        self,
        *,
        tier: str,
        system_prompt: str,
        user_prompt: str,
        response_model: type[T],
        temperature: float = 0.1,
    ) -> T:
        if response_model is DomainStrategy:
            return DomainStrategy(
                domain="generic",
                dashboard_title="Torture Test Dashboard",
                primary_metrics=["Group"] if self._mode == "safety_floor" else ["Total ($)"],
                recommended_dimensions=["Group"],
            )  # type: ignore[return-value]

        if response_model is DashboardBlueprint:
            if self._mode == "safety_floor":
                return DashboardBlueprint.model_validate(
                    {
                        "title": "Broken Plan",
                        "domain": "generic",
                        "kpis": [
                            {
                                "kpi_id": "kpi_bad",
                                "title": "Bad",
                                "sql": "SELECT missing_col AS value FROM dataset_cleaned",
                            }
                        ],
                        "charts": [
                            {
                                "chart_id": "ch_bad",
                                "title": "Bad Chart",
                                "chart_type": "bar",
                                "sql": "SELECT missing_x AS x, missing_y AS y FROM dataset_cleaned",
                                "x_axis": {"field": "x", "label": "X", "type": "category"},
                                "y_axes": [{"field": "y", "label": "Y", "type": "value"}],
                                "series": [{"field": "y", "label": "Y", "color_slot": 1}],
                                "layout": {"col_span": 6, "row_span": 3, "order": 0},
                            }
                        ],
                    }
                )  # type: ignore[return-value]
            return DashboardBlueprint.model_validate(
                {
                    "title": "Messy Excel Dashboard",
                    "domain": "sales",
                    "kpis": [
                        {
                            "kpi_id": "kpi_total",
                            "title": "Total Sales",
                            "metric_column": "Total ($)",
                            "value_format": "currency",
                            # Deliberate binder error -> self-heal!
                            "sql": "SELECT SUM(wrong_sales_col) AS value FROM dataset_cleaned",
                        }
                    ],
                    "charts": [
                        {
                            "chart_id": "ch_good",
                            "title": "Sales by Group",
                            "chart_type": "bar",
                            "sql": (
                                'SELECT "Group" AS grp, SUM("Total ($)") AS total '
                                "FROM dataset_cleaned GROUP BY 1 ORDER BY 2 DESC LIMIT 10"
                            ),
                            "x_axis": {"field": "grp", "label": "Group", "type": "category"},
                            "y_axes": [{"field": "total", "label": "Total", "type": "value"}],
                            "series": [
                                {
                                    "field": "total",
                                    "label": "Total",
                                    "value_format": "currency",
                                    "color_slot": 1,
                                }
                            ],
                            "layout": {"col_span": 6, "row_span": 3, "order": 0},
                        },
                        {
                            "chart_id": "ch_hopeless",
                            "title": "Hopeless Broken Chart",
                            "chart_type": "bar",
                            "sql": "SELECT nonexistent AS x, 1 AS y FROM dataset_cleaned",
                            "x_axis": {"field": "x", "label": "X", "type": "category"},
                            "y_axes": [{"field": "y", "label": "Y", "type": "value"}],
                            "series": [{"field": "y", "label": "Y", "color_slot": 2}],
                            "layout": {"col_span": 6, "row_span": 3, "order": 1},
                        },
                    ],
                }
            )  # type: ignore[return-value]

        if response_model is SelfHealedSQL:
            if "kpi_total" in user_prompt:
                return SelfHealedSQL(
                    sql='SELECT SUM("Total ($)") AS value FROM dataset_cleaned',
                    fix_summary="Quoted exact messy header",
                )  # type: ignore[return-value]
            return SelfHealedSQL(
                sql="SELECT still_missing AS value FROM dataset_cleaned",
                fix_summary="Unfixable",
            )  # type: ignore[return-value]

        if response_model is NarrativeDraft:
            self._narrative_calls += 1
            # Always hallucinate to prove Pass 3 deterministic verified fallback!
            return NarrativeDraft(
                executive_summary="Total sales skyrocketed to $999.9M (+850%).",
                cited_keys=["kpi_total"],
            )  # type: ignore[return-value]

        raise AssertionError(f"Unexpected model: {response_model}")

    async def stream_text(
        self,
        *,
        tier: str,
        system_prompt: str,
        user_prompt: str,
        temperature: float = 0.2,
    ) -> AsyncIterator[str]:
        yield "ok"


@pytest.mark.anyio
async def test_messy_headers_self_heal_isolate_broken_chart_and_deterministic_fallback(
    tmp_path: Path,
) -> None:
    csv_data = (
        '"Order","Group","Margin (%)","Total ($)","Date"\n'
        "1,Alpha,12.5,$100.00,2026-01-01\n"
        "2,Beta,18.0,$250.50,2026-01-02\n"
        "3,Alpha,10.0,$150.00,2026-01-03\n"
        "4,Gamma,22.0,$400.00,2026-01-04\n"
    )
    paths = _ingest_csv(tmp_path, "messy_excel.csv", csv_data)
    events = [
        evt
        async for evt in generate_dashboard_stream(
            paths=paths,
            provider=_ScriptedPhase10Provider(mode="messy"),
            max_sql_concurrency=2,
        )
    ]
    names = [e["event"] for e in events]
    assert "self_heal_retry" in names
    assert "dashboard_complete" in names
    complete = next(e["data"] for e in events if e["event"] == "dashboard_complete")
    assert isinstance(complete, dict)
    dash = complete["dashboard"]
    fc = complete["fact_check"]
    assert dash["fact_checked"] is True
    assert fc["fallback_used"] is True
    assert fc["verified"] is True
    assert len(dash["kpis"]) == 1
    assert dash["kpis"][0]["value"] == pytest.approx(900.5, abs=0.01)
    # Broken chart isolated cleanly; valid chart survived
    assert len(dash["charts"]) == 1
    assert dash["charts"][0]["chart_id"] == "ch_good"


@pytest.mark.anyio
async def test_all_categorical_tiny_dataset_activates_deterministic_safety_floor(
    tmp_path: Path,
) -> None:
    csv_data = "Team,Status\n" + "\n".join(
        f"Team_{i % 3},{'Open' if i % 2 == 0 else 'Closed'}" for i in range(8)
    )
    paths = _ingest_csv(tmp_path, "tiny_categorical.csv", csv_data)
    events = [
        evt
        async for evt in generate_dashboard_stream(
            paths=paths,
            provider=_ScriptedPhase10Provider(mode="safety_floor"),
            max_sql_concurrency=2,
        )
    ]
    complete = next(e["data"] for e in events if e["event"] == "dashboard_complete")
    assert isinstance(complete, dict)
    assert len(complete["dashboard"]["kpis"]) >= 1
    assert len(complete["dashboard"]["charts"]) >= 1
    # Phase 1 non-destructive deduplication collapses (i % 3, i % 2) pairs into 6 unique rows.
    assert complete["dashboard"]["kpis"][0]["value"] == 6

    # Also test standalone fallback builder directly
    fb = build_deterministic_fallback_blueprint(
        dataset_name="Tiny",
        duckdb_columns=[
            {"name": "Team", "duckdb_type": "VARCHAR"},
            {"name": "Status", "duckdb_type": "VARCHAR"},
        ],
        column_roles={"Team": "categorical_dimension", "Status": "categorical_dimension"},
    )
    assert fb.kpis and fb.charts


def test_chart_blueprint_clamps_zero_indexed_llm_presentation_bounds() -> None:
    from ai.schemas import ChartBlueprint

    bp = ChartBlueprint.model_validate(
        {
            "chart_id": "ch_clamp",
            "title": "Clamp Test",
            "chart_type": "bar",
            "sql": 'SELECT "a" AS x, SUM("b") AS y FROM dataset_cleaned GROUP BY 1',
            "x_axis": {"field": "x", "label": "X", "type": "category"},
            "y_axes": [{"field": "y", "label": "Y", "type": "value"}],
            "series": [{"field": "y", "label": "Y", "color_slot": 0, "axis_index": 2}],
            "layout": {"col_span": 16, "row_span": 0, "order": -3},
        }
    )
    assert bp.series[0].color_slot == 1
    assert bp.series[0].axis_index == 1
    assert bp.layout.col_span == 12
    assert bp.layout.row_span == 1
    assert bp.layout.order == 0


@pytest.mark.anyio
async def test_concurrent_dashboard_build_returns_409_lock(tmp_path: Path) -> None:
    csv_data = "Order,Amount,Date\n1,100,2026-01-01\n2,200,2026-01-02\n"
    paths = _ingest_csv(tmp_path, "lock_test.csv", csv_data)
    ws_root = tmp_path / "workspaces"
    ws_id = paths.workspace_id

    class _SlowProvider(_ScriptedPhase10Provider):
        async def generate_structured(
            self,
            *,
            tier: str,
            system_prompt: str,
            user_prompt: str,
            response_model: type[T],
            temperature: float = 0.1,
        ) -> T:
            await asyncio.sleep(0.25)
            return await super().generate_structured(
                tier=tier,
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                response_model=response_model,
                temperature=temperature,
            )

    cfg = Settings(apex_env="test", apex_workspace_root=ws_root, llm_provider="disabled")
    app = create_app(cfg)
    app.state.llm_provider_override = _SlowProvider(mode="safety_floor")

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        req1 = asyncio.create_task(client.post(f"/api/v1/workspaces/{ws_id}/dashboard/generate"))
        await asyncio.sleep(0.05)
        req2 = await client.post(f"/api/v1/workspaces/{ws_id}/dashboard/generate")
        assert req2.status_code == 409
        assert req2.json()["error"]["code"] == "build_already_running"
        res1 = await req1
        assert res1.status_code == 200
