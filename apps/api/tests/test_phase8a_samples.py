"""Phase 8A tests for static-allowlisted 1-click sample dataset endpoints."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from core.config import Settings
from main import create_app


def _make_client(tmp_path: Path) -> TestClient:
    cfg = Settings(apex_workspace_root=tmp_path / "workspaces", llm_provider="disabled")
    return TestClient(create_app(settings=cfg))


def test_list_sample_datasets_returns_three_allowlisted_items(tmp_path: Path) -> None:
    client = _make_client(tmp_path)
    resp = client.get("/api/v1/workspaces/samples")
    assert resp.status_code == 200
    items = resp.json()
    assert len(items) == 3
    ids = [item["sample_id"] for item in items]
    assert ids == ["ecommerce", "finance", "saas"]
    assert all(item["available"] is True for item in items)
    assert all(item["file_size_bytes"] > 0 for item in items)


def test_load_sample_dataset_runs_real_phase1_pipeline(tmp_path: Path) -> None:
    client = _make_client(tmp_path)
    resp = client.post("/api/v1/workspaces/samples/ecommerce")
    assert resp.status_code == 201
    payload = resp.json()
    assert payload["dataset_name"] == "E-commerce Sales & Orders"
    assert payload["source_format"] == "csv"
    assert payload["profile_cleaned"]["row_count"] > 0
    assert payload["health_cleaned"]["overall_score"] >= 0
    assert payload["recipe"]["steps"]

    # Confirm persisted workspace appears in history list.
    ws_list = client.get("/api/v1/workspaces").json()
    assert any(w["workspace_id"] == payload["workspace_id"] for w in ws_list)


def test_load_sample_finance_exposes_multisheet_metadata(tmp_path: Path) -> None:
    client = _make_client(tmp_path)
    resp = client.post("/api/v1/workspaces/samples/finance")
    assert resp.status_code == 201
    payload = resp.json()
    assert payload["source_format"] == "xlsx"
    assert len(payload["available_sheets"]) >= 2


def test_load_sample_rejects_unknown_and_traversal_ids(tmp_path: Path) -> None:
    client = _make_client(tmp_path)
    for bad_id in ("unknown", "stress_ecommerce_1m", "etc_passwd"):
        resp = client.post(f"/api/v1/workspaces/samples/{bad_id}")
        assert resp.status_code == 404
        assert resp.json()["error"]["code"] == "sample_not_found"

    # Encoded traversal is blocked at the router layer with HTTP 404.
    traversal_resp = client.post("/api/v1/workspaces/samples/..%2F..%2F.env")
    assert traversal_resp.status_code == 404
