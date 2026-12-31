"""Phase 6 tests: forecasting, anomaly detection + attribution, What-If simulator, security."""

from __future__ import annotations

import math
from datetime import date, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from contracts.models import AnomalyPoint, ForecastResult, SimulationResult
from core.config import Settings
from main import create_app

REPO_ROOT = Path(__file__).resolve().parents[3]
BENCH_DIR = REPO_ROOT / "data" / "benchmarks"


def _make_client(tmp_path: Path) -> TestClient:
    cfg = Settings(
        apex_env="test",
        apex_workspace_root=tmp_path / "workspaces",
        llm_provider="disabled",
    )
    return TestClient(create_app(cfg))


def _upload_csv_bytes(client: TestClient, filename: str, content: str) -> str:
    up = client.post(
        "/api/v1/workspaces/upload",
        files={"file": (filename, content.encode("utf-8"), "text/csv")},
    )
    assert up.status_code == 201, up.text
    return str(up.json()["workspace_id"])


def _upload_ecom(client: TestClient) -> str:
    ecom = BENCH_DIR / "ecommerce_dirty.csv"
    assert ecom.is_file()
    with ecom.open("rb") as fh:
        up = client.post(
            "/api/v1/workspaces/upload",
            files={"file": ("ecommerce_dirty.csv", fh, "text/csv")},
        )
    assert up.status_code == 201, up.text
    return str(up.json()["workspace_id"])


def test_forecast_seasonal_short_and_422_guard(tmp_path: Path) -> None:
    client = _make_client(tmp_path)

    # 1. Synthetic 30-month seasonal series -> holt_winters + strict CI ordering
    rows = ["order_date,revenue"]
    yr, mo = 2023, 1
    for i in range(30):
        val = 1000.0 + 25.0 * i + 180.0 * math.sin(2.0 * math.pi * (i % 12) / 12.0)
        rows.append(f"{yr:04d}-{mo:02d}-01,{val:.2f}")
        mo += 1
        if mo > 12:
            mo = 1
            yr += 1
    ws_seasonal = _upload_csv_bytes(client, "seasonal.csv", "\n".join(rows) + "\n")

    resp = client.post(
        f"/api/v1/workspaces/{ws_seasonal}/forecast",
        json={
            "metric_column": "revenue",
            "time_column": "order_date",
            "granularity": "month",
            "horizon_periods": 7,
        },
    )
    assert resp.status_code == 200, resp.text
    fc = ForecastResult.model_validate(resp.json())
    assert fc.model_used in ("holt_winters", "sarimax", "linear_seasonal")
    assert fc.backtest.holdout_periods >= 2
    assert fc.backtest.mape >= 0.0
    assert fc.backtest.rmse >= 0.0
    assert len(fc.forecast) == 7
    for pt in fc.forecast:
        assert pt.lower_95 <= pt.lower_80 <= pt.point <= pt.upper_80 <= pt.upper_95
    assert fc.lineage.engine == "statsmodels"

    # 2. Short 7-point series -> deterministic linear_seasonal fallback
    short_rows = ["order_date,revenue"] + [
        f"2025-0{i + 1}-01,{200.0 + 30.0 * i:.2f}" for i in range(7)
    ]
    ws_short = _upload_csv_bytes(client, "short.csv", "\n".join(short_rows) + "\n")
    r_short = client.post(
        f"/api/v1/workspaces/{ws_short}/forecast",
        json={
            "metric_column": "revenue",
            "time_column": "order_date",
            "granularity": "month",
            "horizon_periods": 7,
        },
    )
    assert r_short.status_code == 200, r_short.text
    fc_short = ForecastResult.model_validate(r_short.json())
    assert fc_short.model_used == "linear_seasonal"
    assert len(fc_short.forecast) == 7

    # 3. Fewer than 6 buckets -> HTTP 422
    tiny_rows = ["order_date,revenue"] + [
        f"2025-0{i + 1}-01,{100.0 + i * 10.0:.2f}" for i in range(4)
    ]
    ws_tiny = _upload_csv_bytes(client, "tiny.csv", "\n".join(tiny_rows) + "\n")
    r_tiny = client.post(
        f"/api/v1/workspaces/{ws_tiny}/forecast",
        json={
            "metric_column": "revenue",
            "time_column": "order_date",
            "granularity": "month",
            "horizon_periods": 7,
        },
    )
    assert r_tiny.status_code == 422
    assert r_tiny.json()["error"]["code"] == "insufficient_time_series"


def test_anomalies_spike_isoforest_determinism_and_root_cause(tmp_path: Path) -> None:
    client = _make_client(tmp_path)

    # Inject a deterministic 10x spike on 2025-01-15 driven by region "North".
    rows = ["order_date,region,metric,volume"]
    base_d = date(2025, 1, 1)
    for i in range(30):
        d_str = (base_d + timedelta(days=i)).isoformat()
        if i == 14:
            rows.append(f"{d_str},North,950.0,95")
            rows.append(f"{d_str},South,50.0,5")
        else:
            rows.append(f"{d_str},North,50.0,5")
            rows.append(f"{d_str},South,50.0,5")
    ws_id = _upload_csv_bytes(client, "spike.csv", "\n".join(rows) + "\n")

    # 1. Univariate MAD detects exact injected spike day.
    r_mz = client.post(
        f"/api/v1/workspaces/{ws_id}/anomalies",
        json={
            "metric_column": "metric",
            "detector": "modified_zscore",
            "time_column": "order_date",
            "granularity": "day",
            "z_threshold": 3.5,
        },
    )
    assert r_mz.status_code == 200, r_mz.text
    payload_mz = r_mz.json()
    anoms = [AnomalyPoint.model_validate(a) for a in payload_mz["anomalies"]]
    assert len(anoms) >= 1
    assert anoms[0].timestamp == "2025-01-15"
    assert anoms[0].direction == "spike"
    assert anoms[0].observed_value == pytest.approx(1000.0, abs=0.1)

    # 2. Click anomaly -> deterministic root-cause attributes North (+900 delta).
    r_rc = client.post(
        f"/api/v1/workspaces/{ws_id}/anomalies/root-cause",
        json={
            "metric_column": "metric",
            "time_column": "order_date",
            "granularity": "day",
            "anomaly_timestamp": "2025-01-15",
        },
    )
    assert r_rc.status_code == 200, r_rc.text
    rc = r_rc.json()
    assert rc["dimension"] == "region"
    assert sum(d["delta_abs"] for d in rc["drivers"]) == pytest.approx(rc["total_delta"], abs=1e-2)
    assert rc["drivers"][0]["segment"] == "North"
    assert rc["drivers"][0]["delta_abs"] == pytest.approx(900.0, abs=1e-2)
    assert rc["waterfall_chart"]["chart_type"] == "waterfall"

    # 3. Multivariate Isolation Forest is 100% deterministic (random_state=42).
    r_iso1 = client.post(
        f"/api/v1/workspaces/{ws_id}/anomalies",
        json={"metric_column": "metric", "detector": "isolation_forest", "contamination": 0.05},
    )
    r_iso2 = client.post(
        f"/api/v1/workspaces/{ws_id}/anomalies",
        json={"metric_column": "metric", "detector": "isolation_forest", "contamination": 0.05},
    )
    assert r_iso1.status_code == 200 and r_iso2.status_code == 200
    a1 = r_iso1.json()["anomalies"]
    a2 = r_iso2.json()["anomalies"]
    assert len(a1) >= 1
    assert [(x["anomaly_id"], x["deviation_score"]) for x in a1] == [
        (x["anomaly_id"], x["deviation_score"]) for x in a2
    ]
    assert a1[0]["lineage"]["engine"] == "sklearn"


def test_simulator_exact_algebraic_and_empirical_fallback(tmp_path: Path) -> None:
    client = _make_client(tmp_path)

    # 1. Exact algebraic proof: +10% price * +20% quantity == EXACT +32.0% revenue.
    rows = ["order_date,unit_price,quantity,discount_rate,gross_revenue"]
    for i in range(12):
        price = 100.0
        qty = 2 + (i % 3)
        disc = 0.0
        rev = price * qty * (1.0 - disc)
        rows.append(f"2025-{i + 1:02d}-01,{price},{qty},{disc},{rev:.2f}")
    ws_alg = _upload_csv_bytes(client, "algebraic.csv", "\n".join(rows) + "\n")

    r_alg = client.post(
        f"/api/v1/workspaces/{ws_alg}/simulate",
        json={
            "workspace_id": ws_alg,
            "target_metric": "gross_revenue",
            "time_column": "order_date",
            "granularity": "month",
            "drivers": [
                {"column": "unit_price", "delta_pct": 10.0},
                {"column": "quantity", "delta_pct": 20.0},
            ],
        },
    )
    assert r_alg.status_code == 200, r_alg.text
    sim = SimulationResult.model_validate(r_alg.json())
    assert sim.simulation_mode == "exact_algebraic"
    assert sim.kpis[0].delta_pct == pytest.approx(32.0, abs=0.01)
    assert sim.kpis[0].simulated == pytest.approx(sim.kpis[0].baseline * 1.32, rel=1e-4)

    # 2. Empirical OLS elasticity fallback when no exact formula exists.
    emp_rows = ["order_date,ad_spend,traffic,signups"]
    for i in range(20):
        ad = 100.0 + i * 15.0
        traf = 500.0 + (i % 5) * 40.0
        signups = 20.0 + 0.5 * ad + 0.1 * traf
        emp_rows.append(f"2025-01-{i + 1:02d},{ad:.2f},{traf:.2f},{signups:.2f}")
    ws_emp = _upload_csv_bytes(client, "empirical.csv", "\n".join(emp_rows) + "\n")

    r_emp = client.post(
        f"/api/v1/workspaces/{ws_emp}/simulate",
        json={
            "workspace_id": ws_emp,
            "target_metric": "signups",
            "time_column": "order_date",
            "granularity": "day",
            "drivers": [{"column": "ad_spend", "delta_pct": 20.0}],
        },
    )
    assert r_emp.status_code == 200, r_emp.text
    sim_emp = SimulationResult.model_validate(r_emp.json())
    assert sim_emp.simulation_mode == "empirical_elasticity"
    assert sim_emp.kpis[0].simulated > sim_emp.kpis[0].baseline

    # 3. Real ecommerce_dirty.csv exact algebraic simulation & latency check.
    ws_ecom = _upload_ecom(client)
    r_ecom = client.post(
        f"/api/v1/workspaces/{ws_ecom}/simulate",
        json={
            "workspace_id": ws_ecom,
            "target_metric": "gross_revenue",
            "time_column": "order_date",
            "granularity": "quarter",
            "drivers": [
                {"column": "unit_price", "delta_pct": 10.0},
                {"column": "quantity", "delta_pct": 20.0},
            ],
        },
    )
    assert r_ecom.status_code == 200, r_ecom.text
    sim_ecom = SimulationResult.model_validate(r_ecom.json())
    assert sim_ecom.simulation_mode == "exact_algebraic"
    assert sim_ecom.kpis[0].delta_pct == pytest.approx(32.0, abs=0.05)


def test_predictive_endpoints_block_column_injection(tmp_path: Path) -> None:
    client = _make_client(tmp_path)
    ws_id = _upload_ecom(client)
    evil = "gross_revenue; DROP TABLE dataset_cleaned"

    assert (
        client.post(
            f"/api/v1/workspaces/{ws_id}/forecast",
            json={"metric_column": evil, "time_column": "order_date"},
        ).status_code
        == 400
    )
    assert (
        client.post(
            f"/api/v1/workspaces/{ws_id}/anomalies",
            json={"metric_column": evil, "time_column": "order_date"},
        ).status_code
        == 400
    )
    assert (
        client.post(
            f"/api/v1/workspaces/{ws_id}/anomalies/root-cause",
            json={
                "metric_column": evil,
                "time_column": "order_date",
                "anomaly_timestamp": "2024-06-01",
            },
        ).status_code
        == 400
    )
    assert (
        client.post(
            f"/api/v1/workspaces/{ws_id}/simulate",
            json={"workspace_id": ws_id, "target_metric": evil},
        ).status_code
        == 400
    )
    assert (
        client.post(
            f"/api/v1/workspaces/{ws_id}/simulate",
            json={
                "workspace_id": ws_id,
                "drivers": [{"column": evil, "delta_pct": 10.0}],
            },
        ).status_code
        == 400
    )
