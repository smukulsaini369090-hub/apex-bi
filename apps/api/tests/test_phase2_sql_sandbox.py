"""Adversarial security & analytical correctness tests for the DuckDB SQL sandbox."""

from __future__ import annotations

import time
from pathlib import Path

import duckdb
import pytest
from fastapi.testclient import TestClient

from contracts.models import VerifiedQueryResult
from core.config import Settings
from engine.sql_sandbox import _create_sandboxed_duckdb
from engine.storage import WorkspacePaths
from main import create_app


def _setup_workspace(tmp_path: Path) -> tuple[TestClient, str, Path]:
    ws_root = tmp_path / "workspaces"
    cfg = Settings(
        apex_env="test",
        apex_workspace_root=ws_root,
        apex_sql_timeout_ms=5000,
        llm_provider="disabled",
    )
    client = TestClient(create_app(cfg))
    csv_bytes = (
        b"order_date,region,category,revenue,quantity\n"
        b"2026-01-01,North,Electronics,1000.0,2\n"
        b"2026-01-02,North,Apparel,400.0,4\n"
        b"2026-01-03,South,Electronics,750.0,3\n"
        b"2026-01-04,West,Home,600.0,2\n"
        b"2026-01-05,East,Electronics,1200.0,5\n"
    )
    resp = client.post(
        "/api/v1/workspaces/upload",
        files={"file": ("sales.csv", csv_bytes, "text/csv")},
    )
    assert resp.status_code == 201, resp.text
    return client, str(resp.json()["workspace_id"]), ws_root


@pytest.mark.parametrize(
    "malicious_sql",
    [
        "SELECT 1; DROP TABLE dataset_cleaned",
        "SELECT * FROM dataset_cleaned; SELECT * FROM dataset_raw",
        "DROP TABLE dataset_cleaned",
        "CREATE TABLE evil (id INT)",
        "INSERT INTO dataset_cleaned VALUES ('2026-01-01','X','Y',1,1)",
        "DELETE FROM dataset_cleaned",
        "UPDATE dataset_cleaned SET revenue = 0",
        "ALTER TABLE dataset_cleaned ADD COLUMN pwn INT",
        "COPY dataset_cleaned TO 'stolen.csv'",
        "ATTACH 'evil.duckdb' AS ext",
        "DETACH ext",
        "INSTALL httpfs",
        "LOAD httpfs",
        "EXPORT DATABASE 'dump_dir'",
        "IMPORT DATABASE 'dump_dir'",
        "PRAGMA version",
        "CALL pragma_database_list()",
        "SET enable_external_access = true",
        "SELECT * FROM read_csv('/etc/passwd')",
        "SELECT * FROM read_csv('C:/Windows/win.ini')",
        "SELECT * FROM read_csv_auto('secret.csv')",
        "SELECT * FROM read_parquet('other.parquet')",
        "SELECT * FROM read_json('secret.json')",
        "SELECT * FROM glob('*')",
        "SELECT * FROM sqlite_scan('meta.sqlite', 'workspace_meta')",
        "SELECT * FROM postgres_scan('dbname=x', 'public', 'users')",
        "SELECT http_get('https://evil.example')",
        "SELECT getenv('GEMINI_API_KEY')",
        "SELECT current_setting('allowed_paths')",
        "SELECT * FROM duckdb_settings()",
        "SELECT * FROM secret_table",
        "SELECT * FROM main.dataset_cleaned",
        "SELECT * FROM temp.dataset_cleaned",
        "SELECT * FROM dataset_cleaned\x00",
    ],
)
def test_sql_sandbox_blocks_adversarial_queries(tmp_path: Path, malicious_sql: str) -> None:
    client, ws_id, _ = _setup_workspace(tmp_path)
    resp = client.post(
        "/api/v1/query/sql",
        json={"workspace_id": ws_id, "sql": malicious_sql},
    )
    assert resp.status_code == 403, (
        f"Expected 403 for {malicious_sql!r}, got {resp.status_code}: {resp.text}"
    )
    assert "error" in resp.json()


def test_duckdb_engine_layer_blocks_external_file_read(tmp_path: Path) -> None:
    _, ws_id, ws_root = _setup_workspace(tmp_path)
    secret_file = tmp_path / "host_secret.csv"
    secret_file.write_text("secret\ntop_secret_token\n", encoding="utf-8")

    paths = WorkspacePaths.for_workspace(ws_root, ws_id)
    conn = _create_sandboxed_duckdb(paths, memory_limit_mb=256)
    try:
        # Registered view works cleanly.
        assert conn.execute("SELECT COUNT(*) FROM dataset_cleaned").fetchone()[0] == 5
        # Arbitrary filesystem read fails closed inside DuckDB itself.
        escaped = secret_file.resolve().as_posix().replace("'", "''")
        with pytest.raises(duckdb.PermissionException):
            conn.execute(f"SELECT * FROM read_csv('{escaped}')").fetchall()
    finally:
        conn.close()


def test_sql_parameterized_sqli_and_active_filters(tmp_path: Path) -> None:
    client, ws_id, _ = _setup_workspace(tmp_path)

    # Injection attempt inside bound parameter matches zero rows.
    r_sqli = client.post(
        "/api/v1/query/sql",
        json={
            "workspace_id": ws_id,
            "sql": "SELECT * FROM dataset_cleaned WHERE region = ?",
            "params": ["' OR '1'='1"],
        },
    )
    assert r_sqli.status_code == 200
    assert r_sqli.json()["row_count"] == 0

    # Active cross-filters stack safely via parameterized bindings.
    r_flt = client.post(
        "/api/v1/query/sql",
        json={
            "workspace_id": ws_id,
            "sql": "SELECT region, SUM(revenue) AS rev FROM dataset_cleaned GROUP BY region",
            "active_filters": [
                {"column": "category", "operator": "in", "values": ["Electronics", "Home"]},
                {"column": "revenue", "operator": "gte", "values": [600.0]},
            ],
        },
    )
    assert r_flt.status_code == 200, r_flt.text
    parsed = VerifiedQueryResult.model_validate(r_flt.json())
    assert parsed.row_count == 4

    # Unknown filter column rejected cleanly.
    r_bad_flt = client.post(
        "/api/v1/query/sql",
        json={
            "workspace_id": ws_id,
            "sql": "SELECT * FROM dataset_cleaned",
            "active_filters": [
                {"column": "region; DROP TABLE x", "operator": "eq", "values": ["North"]}
            ],
        },
    )
    assert r_bad_flt.status_code == 400


def test_sql_ctes_windows_union_limit_cache_and_lineage(tmp_path: Path) -> None:
    client, ws_id, _ = _setup_workspace(tmp_path)

    sql = (
        "WITH reg AS ("
        "  SELECT region, SUM(revenue) AS total_rev FROM dataset_cleaned GROUP BY region"
        ") "
        "SELECT region, total_rev, "
        "  RANK() OVER (ORDER BY total_rev DESC) AS rev_rank "
        "FROM reg ORDER BY rev_rank"
    )
    r1 = client.post(
        "/api/v1/query/sql", json={"workspace_id": ws_id, "sql": sql, "use_cache": True}
    )
    assert r1.status_code == 200, r1.text
    m1 = VerifiedQueryResult.model_validate(r1.json())
    assert m1.row_count == 4
    assert m1.rows[0]["region"] == "North"
    assert m1.rows[0]["total_rev"] == 1400.0
    assert m1.lineage.cache_hit is False
    assert m1.lineage.engine == "duckdb"
    assert m1.lineage.rows_scanned == 5

    # Identical query returns deterministic cache hit.
    r2 = client.post(
        "/api/v1/query/sql", json={"workspace_id": ws_id, "sql": sql, "use_cache": True}
    )
    assert r2.status_code == 200
    m2 = VerifiedQueryResult.model_validate(r2.json())
    assert m2.lineage.cache_hit is True
    assert m2.rows == m1.rows

    # LIMIT cap truncation works.
    r_lim = client.post(
        "/api/v1/query/sql",
        json={"workspace_id": ws_id, "sql": "SELECT * FROM dataset_cleaned", "limit": 2},
    )
    assert r_lim.status_code == 200
    m_lim = VerifiedQueryResult.model_validate(r_lim.json())
    assert m_lim.row_count == 2
    assert m_lim.truncated is True

    # UNION query works.
    r_union = client.post(
        "/api/v1/query/sql",
        json={
            "workspace_id": ws_id,
            "sql": "SELECT region FROM dataset_cleaned UNION SELECT region FROM dataset_raw",
        },
    )
    assert r_union.status_code == 200
    assert r_union.json()["row_count"] == 4


def test_sql_timeout_interrupts_runaway_cross_join(tmp_path: Path) -> None:
    client, ws_id, _ = _setup_workspace(tmp_path)

    # 5^14 (~6.1 billion combinations) reliably exceeds 150ms so conn.interrupt() fires.
    cross_sql = (
        "SELECT COUNT(*) AS cnt FROM "
        "dataset_cleaned a, dataset_cleaned b, dataset_cleaned c, "
        "dataset_cleaned d, dataset_cleaned e, dataset_cleaned f, "
        "dataset_cleaned g, dataset_cleaned h, dataset_cleaned i, "
        "dataset_cleaned j, dataset_cleaned k, dataset_cleaned l, "
        "dataset_cleaned m, dataset_cleaned n"
    )
    t0 = time.perf_counter()
    resp = client.post(
        "/api/v1/query/sql",
        json={"workspace_id": ws_id, "sql": cross_sql, "timeout_ms": 150, "use_cache": False},
    )
    elapsed = time.perf_counter() - t0
    assert resp.status_code == 408, f"Expected 408 timeout, got {resp.status_code}: {resp.text}"
    assert resp.json()["error"]["code"] == "query_timeout"
    assert elapsed < 4.0


def test_sql_error_message_does_not_leak_host_paths(tmp_path: Path) -> None:
    client, ws_id, ws_root = _setup_workspace(tmp_path)
    resp = client.post(
        "/api/v1/query/sql",
        json={"workspace_id": ws_id, "sql": "SELECT missing_col FROM dataset_cleaned"},
    )
    assert resp.status_code == 422
    msg = resp.json()["error"]["message"]
    assert str(ws_root) not in msg
