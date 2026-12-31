"""Phase 1 end-to-end pipeline tests: dirty formats, cleaning toggles, XLSX sheets, concurrency."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from fastapi.testclient import TestClient

from contracts.models import (
    CleaningRecipe,
    DataHealthReport,
    DatasetProfile,
    VerifiedQueryResult,
)
from core.config import Settings
from main import create_app

REPO_ROOT = Path(__file__).resolve().parents[3]
BENCH_DIR = REPO_ROOT / "data" / "benchmarks"


def _make_client(tmp_path: Path) -> TestClient:
    cfg = Settings(
        apex_env="test",
        apex_workspace_root=tmp_path / "workspaces",
        apex_max_upload_mb=250,
        llm_provider="disabled",
    )
    return TestClient(create_app(cfg))


def test_currency_dates_semicolon_and_non_destructive_outliers(tmp_path: Path) -> None:
    client = _make_client(tmp_path)
    csv_text = "\n".join(
        [
            "order_id;order_date;region;amount;discount",
            "1;2025-04-01; north ;$1,250.50;10%",
            "2;25/04/2025;NORTH;(1,250.00);5%",
            "3;04/25/2025;South;₹45,000;0%",
            "4;2025-04-28T12:30:00Z; south ;€980.25;15%",
            "5;2025-04-29;East;340.50-;0%",
            "6;2025-04-30;West;$1,100.00;5%",
            "7;2025-05-01;West;$1,050.00;5%",
            "8;2025-05-02;East;$990.00;5%",
            "9;2025-05-03;North;$1,120.00;5%",
            "10;2025-05-04;South;$995,000.00;0%",
            "1;2025-04-01; north ;$1,250.50;10%",
        ]
    ).encode("utf-8")

    resp = client.post(
        "/api/v1/workspaces/upload",
        files={"file": ("dirty_mix.csv", csv_text, "text/csv")},
    )
    assert resp.status_code == 201, resp.text
    payload = resp.json()
    ws_id = payload["workspace_id"]

    # Default cleaning: dedup 11->10, keep extreme outlier row flagged (NOT dropped!).
    recipe = CleaningRecipe.model_validate(payload["recipe"])
    assert recipe.diff_summary is not None
    assert recipe.diff_summary.rows_before == 11
    assert recipe.diff_summary.rows_after == 10
    assert recipe.diff_summary.duplicates_removed == 1
    assert recipe.diff_summary.outliers_flagged >= 1

    rows_resp = client.get(f"/api/v1/workspaces/{ws_id}/rows?view=cleaned&page_size=50")
    assert rows_resp.status_code == 200
    rows_model = VerifiedQueryResult.model_validate(rows_resp.json())
    assert rows_model.row_count == 10
    assert any(c.name == "amount__is_outlier" for c in rows_model.columns)
    assert rows_model.lineage.engine == "duckdb"
    assert rows_model.lineage.rows_scanned == 10

    amounts_by_id = {str(r["order_id"]): r["amount"] for r in rows_model.rows}
    assert amounts_by_id["1"] == 1250.5
    assert amounts_by_id["2"] == -1250.0
    assert amounts_by_id["3"] == 45000.0
    assert amounts_by_id["4"] == 980.25
    assert amounts_by_id["5"] == -340.5

    # All mixed date formats parsed without silent loss.
    assert all(r["order_date"] is not None for r in rows_model.rows)

    # Toggle drop_outliers ON -> drops extreme row, health recomputes cleanly.
    drop_step = next(
        s for s in recipe.steps if s.operation == "drop_outliers" and s.column_name == "amount"
    )
    apply_resp = client.post(
        f"/api/v1/workspaces/{ws_id}/cleaning/apply",
        json={"toggles": {drop_step.step_id: True}},
    )
    assert apply_resp.status_code == 200
    applied_recipe = CleaningRecipe.model_validate(apply_resp.json()["recipe"])
    assert applied_recipe.diff_summary is not None
    assert applied_recipe.diff_summary.rows_after < 10

    # Toggle drop_outliers back OFF -> restores full 10 rows from immutable raw.parquet.
    restore_resp = client.post(
        f"/api/v1/workspaces/{ws_id}/cleaning/apply",
        json={"toggles": {drop_step.step_id: False}},
    )
    assert restore_resp.status_code == 200
    restored_recipe = CleaningRecipe.model_validate(restore_resp.json()["recipe"])
    assert restored_recipe.diff_summary is not None
    assert restored_recipe.diff_summary.rows_after == 10


def test_json_object_wrapper_and_ndjson_ingestion(tmp_path: Path) -> None:
    client = _make_client(tmp_path)

    wrapped_json = b'{"meta": "v1", "records": [{"id": 1, "val": 12.5}, {"id": 2, "val": 30.0}]}'
    r1 = client.post(
        "/api/v1/workspaces/upload",
        files={"file": ("wrapped.json", wrapped_json, "application/json")},
    )
    assert r1.status_code == 201
    assert r1.json()["profile_cleaned"]["row_count"] == 2

    ndjson_bytes = b'{"id": 1, "name": "alpha"}\n{"id": 2, "name": "beta"}\n'
    r2 = client.post(
        "/api/v1/workspaces/upload",
        files={"file": ("stream.ndjson", ndjson_bytes, "application/x-ndjson")},
    )
    assert r2.status_code == 201
    assert r2.json()["profile_cleaned"]["row_count"] == 2


def test_benchmark_ecommerce_dirty_and_rows_security(tmp_path: Path) -> None:
    ecom_path = BENCH_DIR / "ecommerce_dirty.csv"
    assert ecom_path.is_file(), "Run scripts/generate_benchmarks.py first."

    client = _make_client(tmp_path)
    with ecom_path.open("rb") as fh:
        resp = client.post(
            "/api/v1/workspaces/upload",
            files={"file": ("ecommerce_dirty.csv", fh, "text/csv")},
        )
    assert resp.status_code == 201, resp.text
    ws_id = resp.json()["workspace_id"]

    profile_raw = DatasetProfile.model_validate(resp.json()["profile_raw"])
    profile_clean = DatasetProfile.model_validate(resp.json()["profile_cleaned"])
    health_raw = DataHealthReport.model_validate(resp.json()["health_raw"])
    health_clean = DataHealthReport.model_validate(resp.json()["health_cleaned"])

    assert profile_raw.row_count == 25_000
    assert profile_raw.duplicate_row_count > 0
    assert len(profile_raw.pii_warnings) >= 2
    assert all("***" in w.sample_redacted for w in profile_raw.pii_warnings)
    assert health_clean.overall_score > health_raw.overall_score
    assert profile_clean.row_count < profile_raw.row_count  # exact dupes removed

    # Validate GET endpoints
    assert client.get(f"/api/v1/workspaces/{ws_id}/profile?view=cleaned").status_code == 200
    assert client.get(f"/api/v1/workspaces/{ws_id}/health?view=raw").status_code == 200

    # Pagination, sorting, parameterized search
    rows_resp = client.get(
        f"/api/v1/workspaces/{ws_id}/rows?view=cleaned&page=2&page_size=25&sort_by=gross_revenue&sort_dir=desc&search=North"
    )
    assert rows_resp.status_code == 200
    rows_model = VerifiedQueryResult.model_validate(rows_resp.json())
    assert rows_model.row_count == 25
    assert rows_model.lineage.dataset_version_hash == profile_clean.dataset_version_hash

    # Reject SQL injection attempt in sort_by
    bad_sort = client.get(f"/api/v1/workspaces/{ws_id}/rows?sort_by=gross_revenue;DROP%20TABLE%20x")
    assert bad_sort.status_code == 400


def test_benchmark_finance_multisheet_xlsx_and_merge(tmp_path: Path) -> None:
    xlsx_path = BENCH_DIR / "finance_multisheet.xlsx"
    assert xlsx_path.is_file()

    client = _make_client(tmp_path)
    with xlsx_path.open("rb") as fh:
        resp = client.post(
            "/api/v1/workspaces/upload",
            files={
                "file": (
                    "finance_multisheet.xlsx",
                    fh,
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                )
            },
        )
    assert resp.status_code == 201, resp.text
    data = resp.json()
    ws_id = data["workspace_id"]
    assert data["available_sheets"] == ["Ledger", "CostCenters", "Budgets"]
    assert data["selected_sheet"] == "Ledger"
    assert data["profile_raw"]["row_count"] > 5000

    # Switch to Budgets sheet without re-uploading.
    sw_resp = client.post(
        f"/api/v1/workspaces/{ws_id}/sheets/select",
        json={"sheet_name": "Budgets"},
    )
    assert sw_resp.status_code == 200
    assert sw_resp.json()["selected_sheet"] == "Budgets"
    assert sw_resp.json()["profile_raw"]["row_count"] == 24

    # Merge CostCenters + Budgets with __source_sheet provenance column.
    merge_resp = client.post(
        f"/api/v1/workspaces/{ws_id}/sheets/select",
        json={"sheet_names": ["CostCenters", "Budgets"], "merge_sheets": True},
    )
    assert merge_resp.status_code == 200
    merged = merge_resp.json()
    assert merged["profile_raw"]["row_count"] == 28
    assert any(c["name"] == "__source_sheet" for c in merged["profile_raw"]["columns"])


def test_benchmark_saas_and_windows_concurrent_reads_during_cleaning(tmp_path: Path) -> None:
    saas_path = BENCH_DIR / "saas_metrics_dirty.csv"
    assert saas_path.is_file()

    client = _make_client(tmp_path)
    with saas_path.open("rb") as fh:
        resp = client.post(
            "/api/v1/workspaces/upload",
            files={"file": ("saas_metrics_dirty.csv", fh, "text/csv")},
        )
    assert resp.status_code == 201
    ws_id = resp.json()["workspace_id"]
    recipe = CleaningRecipe.model_validate(resp.json()["recipe"])
    first_step_id = recipe.steps[0].step_id

    def _read_page(page_num: int) -> int:
        r = client.get(f"/api/v1/workspaces/{ws_id}/rows?view=cleaned&page={page_num}&page_size=20")
        assert r.status_code == 200, r.text
        VerifiedQueryResult.model_validate(r.json())
        return r.status_code

    def _apply_toggle(enabled: bool) -> int:
        r = client.post(
            f"/api/v1/workspaces/{ws_id}/cleaning/apply",
            json={"toggles": {first_step_id: enabled}},
        )
        assert r.status_code == 200, r.text
        return r.status_code

    # Run concurrent DuckDB reads alongside atomic cleaned.parquet swaps on Windows.
    with ThreadPoolExecutor(max_workers=8) as pool:
        futures = [pool.submit(_read_page, (i % 5) + 1) for i in range(16)]
        futures.append(pool.submit(_apply_toggle, False))
        futures.append(pool.submit(_apply_toggle, True))
        results = [f.result() for f in futures]

    assert all(code == 200 for code in results)
