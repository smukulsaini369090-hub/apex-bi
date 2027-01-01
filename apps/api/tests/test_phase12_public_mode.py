"""Phase 12 tests: public multi-user session isolation, ephemeral BYOK & rate limits."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from core.config import Settings
from core.public_mode import BYOK_GEMINI_HEADER, SESSION_HEADER, SlidingWindowLimiter
from main import create_app


def _make_public_client(tmp_path: Path, **overrides: object) -> TestClient:
    cfg = Settings(
        apex_env="test",
        apex_workspace_root=tmp_path / "workspaces",
        apex_public_mode=True,
        llm_provider="disabled",
        **overrides,
    )
    return TestClient(create_app(cfg))


def test_public_mode_requires_valid_session_header(tmp_path: Path) -> None:
    client = _make_public_client(tmp_path)

    r_missing = client.get("/api/v1/workspaces")
    assert r_missing.status_code == 400
    assert r_missing.json()["error"]["code"] == "missing_session_id"

    r_bad = client.get("/api/v1/workspaces", headers={SESSION_HEADER: "../escape"})
    assert r_bad.status_code == 400
    assert r_bad.json()["error"]["code"] == "invalid_session_id"

    # /health stays public and advertises X-Apex-Public-Mode: true
    h = client.get("/health")
    assert h.status_code == 200
    assert h.headers.get("x-apex-public-mode") == "true"


def test_public_mode_isolates_visitors_completely(tmp_path: Path) -> None:
    client = _make_public_client(tmp_path)
    sess_a = "sess_visitor_alpha_111111"
    sess_b = "sess_visitor_beta_2222222"

    # Visitor A uploads a dataset
    csv_bytes = b"Region,Sales\nNorth,100\nSouth,250\n"
    up_a = client.post(
        "/api/v1/workspaces/upload",
        headers={SESSION_HEADER: sess_a},
        files={"file": ("alpha.csv", csv_bytes, "text/csv")},
    )
    assert up_a.status_code == 201, up_a.text
    ws_id = up_a.json()["workspace_id"]

    # Visitor A sees their workspace
    list_a = client.get("/api/v1/workspaces", headers={SESSION_HEADER: sess_a})
    assert list_a.status_code == 200
    assert [w["workspace_id"] for w in list_a.json()] == [ws_id]

    # Visitor B sees ZERO workspaces and CANNOT access, query, or delete Visitor A's workspace
    list_b = client.get("/api/v1/workspaces", headers={SESSION_HEADER: sess_b})
    assert list_b.status_code == 200
    assert list_b.json() == []

    assert (
        client.get(f"/api/v1/workspaces/{ws_id}", headers={SESSION_HEADER: sess_b}).status_code
        == 404
    )
    assert (
        client.post(
            "/api/v1/query/sql",
            headers={SESSION_HEADER: sess_b},
            json={
                "workspace_id": ws_id,
                "target_view": "dataset_cleaned",
                "sql": "SELECT COUNT(*) AS cnt FROM dataset_cleaned",
            },
        ).status_code
        == 404
    )
    assert (
        client.delete(f"/api/v1/workspaces/{ws_id}", headers={SESSION_HEADER: sess_b}).status_code
        == 404
    )

    # Visitor A's workspace is still intact
    assert (
        client.get(f"/api/v1/workspaces/{ws_id}", headers={SESSION_HEADER: sess_a}).status_code
        == 200
    )


def test_public_mode_blocks_server_wide_ai_key_mutation_and_accepts_ephemeral_byok(
    tmp_path: Path,
) -> None:
    client = _make_public_client(tmp_path)
    sess_a = "sess_visitor_alpha_111111"

    put_res = client.put(
        "/api/v1/settings/ai",
        headers={SESSION_HEADER: sess_a},
        json={"provider": "gemini", "api_keys": ["AIzaFAKE_KEY_VALUE_123456"]},
    )
    assert put_res.status_code == 403
    assert put_res.json()["error"]["code"] == "public_mode_disabled"

    del_res = client.delete("/api/v1/settings/ai", headers={SESSION_HEADER: sess_a})
    assert del_res.status_code == 403
    assert del_res.json()["error"]["code"] == "public_mode_disabled"

    # Malformed BYOK header rejected cleanly with HTTP 400 (never writes to disk)
    csv_bytes = b"A,B\n1,2\n3,4\n"
    up_a = client.post(
        "/api/v1/workspaces/upload",
        headers={SESSION_HEADER: sess_a},
        files={"file": ("tiny.csv", csv_bytes, "text/csv")},
    )
    ws_id = up_a.json()["workspace_id"]
    bad_byok = client.post(
        f"/api/v1/workspaces/{ws_id}/dashboard/generate",
        headers={SESSION_HEADER: sess_a, BYOK_GEMINI_HEADER: "short"},
    )
    assert bad_byok.status_code == 400
    assert bad_byok.json()["error"]["code"] == "invalid_api_key_header"

    # Confirm nothing persisted under _system/ai_settings.json
    assert not (tmp_path / "workspaces" / "_system" / "ai_settings.json").exists()


def test_public_mode_rate_limiter_enforces_429(tmp_path: Path) -> None:
    limiter = SlidingWindowLimiter()
    for _ in range(3):
        allowed, retry = limiter.allow("k1", limit=3, window_sec=60.0)
        assert allowed and retry == 0
    allowed, retry = limiter.allow("k1", limit=3, window_sec=60.0)
    assert not allowed and retry >= 1

    client = _make_public_client(tmp_path, apex_public_rate_per_min=10)
    sess_a = "sess_rate_limit_test_1111"
    statuses = [
        client.get("/api/v1/workspaces", headers={SESSION_HEADER: sess_a}).status_code
        for _ in range(12)
    ]
    assert 429 in statuses
    assert statuses[-1] == 429


def test_local_mode_header_remains_false_and_requires_no_session(tmp_path: Path) -> None:
    cfg = Settings(
        apex_env="test",
        apex_workspace_root=tmp_path / "workspaces",
        apex_public_mode=False,
        llm_provider="disabled",
    )
    client = TestClient(create_app(cfg))
    h = client.get("/health")
    assert h.status_code == 200
    assert h.headers.get("x-apex-public-mode") == "false"
    assert client.get("/api/v1/workspaces").status_code == 200
