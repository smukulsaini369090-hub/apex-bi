"""Phase 7 tests: PDF/PPTX/CSV/XLSX/Parquet exports, formula neutralization & workspace CRUD."""

from __future__ import annotations

import csv
import io
import zipfile
from pathlib import Path

from fastapi.testclient import TestClient
from openpyxl import load_workbook
from pptx import Presentation

from contracts.models import (
    AnomalyPoint,
    AxisEncoding,
    ChartLayout,
    ChartSpec,
    DashboardSpec,
    KPISpec,
    LineageMeta,
    SeriesEncoding,
)
from core.config import Settings
from engine.exports import build_content_disposition, neutralize_spreadsheet_cell
from engine.storage import WorkspacePaths, save_dashboard_spec, save_pinned_widget
from main import create_app

REPO_ROOT = Path(__file__).resolve().parents[3]
BENCH_DIR = REPO_ROOT / "data" / "benchmarks"
HASH = "a" * 64


def _make_app_and_client(tmp_path: Path) -> tuple[TestClient, Path]:
    ws_root = tmp_path / "workspaces"
    cfg = Settings(apex_env="test", apex_workspace_root=ws_root, llm_provider="disabled")
    return TestClient(create_app(cfg)), ws_root


def _seed_dashboard(ws_root: Path, ws_id: str) -> None:
    paths = WorkspacePaths.for_workspace(ws_root, ws_id)
    lin = LineageMeta(
        query_id="q_p7_kpi",
        engine="duckdb",
        code="SELECT ROUND(SUM(gross_revenue), 2) AS value FROM dataset_cleaned",
        code_language="sql",
        rows_scanned=24250,
        rows_returned=1,
        nulls_excluded=0,
        execution_ms=11.4,
        dataset_version_hash=HASH,
        cache_hit=False,
        executed_at="2026-12-31T15:00:00Z",
    )
    kpi = KPISpec(
        kpi_id="kpi_rev",
        title="Total Revenue",
        value_format="currency",
        currency_code="USD",
        sql=lin.code,
        value=7386303.18,
        delta_pct=8.5,
        status="verified",
        lineage=lin,
    )
    chart = ChartSpec(
        chart_id="chart_cat",
        title="Revenue by Category",
        subtitle="Verified DuckDB aggregation",
        chart_type="bar",
        sql="SELECT category, SUM(gross_revenue) AS revenue FROM dataset_cleaned GROUP BY category",
        x_axis=AxisEncoding(field="category", label="Category", type="category"),
        y_axes=[AxisEncoding(field="revenue", label="Revenue", type="value")],
        series=[SeriesEncoding(field="revenue", label="Revenue", value_format="currency")],
        layout=ChartLayout(col_span=12, row_span=2, order=0),
        data=[
            {"category": "Beauty", "revenue": 1537197.12},
            {"category": "Electronics", "revenue": 1490000.0},
            {"category": "Home", "revenue": 1410000.0},
        ],
        status="verified",
        lineage=lin.model_copy(update={"query_id": "q_p7_chart"}),
    )
    dash = DashboardSpec(
        dashboard_id="dash_p7",
        workspace_id=ws_id,
        dataset_version_hash=HASH,
        title="Executive E-Commerce Brief",
        domain="ecommerce",
        executive_summary="Beauty led all categories with verified DuckDB revenue totals.",
        kpis=[kpi],
        charts=[chart],
        generated_at="2026-12-31T15:00:00Z",
        fact_checked=True,
    )
    save_dashboard_spec(paths, dataset_version_hash=HASH, dashboard_json=dash.model_dump_json())
    pinned = chart.model_copy(
        update={
            "chart_id": "chart_pinned_wf",
            "title": "Pinned Variance Waterfall",
            "chart_type": "waterfall",
            "data": [
                {"category": "Beauty", "revenue": 250000.0},
                {"category": "Home", "revenue": -85000.0},
            ],
        }
    )
    save_pinned_widget(paths, chart_id=pinned.chart_id, chart_json=pinned.model_dump_json())


def test_formula_neutralization_and_rfc5987_header() -> None:
    assert neutralize_spreadsheet_cell("=CMD|' /C calc'!A0") == "'=CMD|' /C calc'!A0"
    assert neutralize_spreadsheet_cell("+SUM(1,2)") == "'+SUM(1,2)"
    assert neutralize_spreadsheet_cell("-10+20") == "'-10+20"
    assert neutralize_spreadsheet_cell("@HYPERLINK('http://x')") == "'@HYPERLINK('http://x')"
    assert neutralize_spreadsheet_cell("\t=1+1") == "'\t=1+1"
    assert neutralize_spreadsheet_cell("\r=1+1") == "'\r=1+1"
    # Numeric values remain untouched.
    assert neutralize_spreadsheet_cell(123.45) == 123.45
    assert neutralize_spreadsheet_cell(-42) == -42

    hdr = build_content_disposition('../../evil\r\nname "test"', "pdf")
    assert "\r" not in hdr and "\n" not in hdr
    assert ".." not in hdr
    assert "filename*=" in hdr
    assert hdr.endswith(".pdf")


def test_exports_pdf_pptx_and_safe_csv_xlsx_parquet(tmp_path: Path) -> None:
    client, ws_root = _make_app_and_client(tmp_path)

    # 1. Upload dirty file containing Excel formula-injection payloads.
    evil_csv = (
        "note,amount,category\n"
        "\"=CMD|' /C calc'!A0\",100.5,Beauty\n"
        '"+2+3",200.0,Beauty\n'
        '"-100+1",50.0,Home\n'
        '"@SUM(A1:A2)",75.0,Home\n'
        '"clean row",300.0,Electronics\n'
    )
    up = client.post(
        "/api/v1/workspaces/upload",
        files={"file": ("formula_test.csv", evil_csv.encode("utf-8"), "text/csv")},
    )
    assert up.status_code == 201, up.text
    ws_id = str(up.json()["workspace_id"])
    _seed_dashboard(ws_root, ws_id)

    anom = AnomalyPoint(
        anomaly_id="anom_1",
        workspace_id=ws_id,
        metric_column="amount",
        timestamp="2026-06-01",
        observed_value=999.0,
        expected_value=120.0,
        deviation_score=6.2,
        detector="modified_zscore",
        direction="spike",
        severity="high",
        lineage=LineageMeta(
            query_id="q_anom_1",
            engine="composite",
            code="SELECT 1",
            code_language="python",
            rows_scanned=5,
            rows_returned=1,
            nulls_excluded=0,
            execution_ms=3.1,
            dataset_version_hash=HASH,
            cache_hit=False,
            executed_at="2026-12-31T15:00:00Z",
        ),
    )

    # 2. PDF export (multi-page %PDF- header + Content-Disposition).
    r_pdf = client.post(
        f"/api/v1/workspaces/{ws_id}/export/pdf",
        json={"anomalies": [anom.model_dump()]},
    )
    assert r_pdf.status_code == 200, r_pdf.text
    assert r_pdf.content.startswith(b"%PDF-")
    assert len(r_pdf.content) > 5000
    assert "application/pdf" in r_pdf.headers["content-type"]
    assert "attachment;" in r_pdf.headers["content-disposition"]

    # 3. PPTX export (valid Office ZIP with expected slides).
    r_pptx = client.post(
        f"/api/v1/workspaces/{ws_id}/export/pptx",
        json={"anomalies": [anom.model_dump()]},
    )
    assert r_pptx.status_code == 200, r_pptx.text
    assert r_pptx.content.startswith(b"PK")
    with zipfile.ZipFile(io.BytesIO(r_pptx.content)) as zf:
        assert "ppt/presentation.xml" in zf.namelist()
    prs = Presentation(io.BytesIO(r_pptx.content))
    # Title + Exec Summary + KPIs + 2 charts (bar + pinned waterfall) + Anomalies + Lineage
    assert len(prs.slides) >= 6

    # 4. Filtered CSV export with formula neutralization.
    r_csv = client.post(
        f"/api/v1/workspaces/{ws_id}/export/csv",
        json={
            "target_view": "dataset_cleaned",
            "active_filters": [{"column": "category", "operator": "eq", "values": ["Beauty"]}],
        },
    )
    assert r_csv.status_code == 200, r_csv.text
    parsed_rows = list(csv.reader(io.StringIO(r_csv.content.decode("utf-8"))))
    assert len(parsed_rows) == 3  # header + 2 Beauty rows
    assert parsed_rows[1][0].startswith("'=")
    assert parsed_rows[2][0].startswith("'+")

    # 5. XLSX export with formula neutralization.
    r_xlsx = client.post(
        f"/api/v1/workspaces/{ws_id}/export/xlsx",
        json={"target_view": "dataset_cleaned"},
    )
    assert r_xlsx.status_code == 200, r_xlsx.text
    assert r_xlsx.content.startswith(b"PK")
    wb = load_workbook(io.BytesIO(r_xlsx.content), read_only=True)
    ws = wb.active
    assert ws is not None
    notes = [row[0] for row in ws.iter_rows(min_row=2, values_only=True)]
    wb.close()
    assert any(isinstance(n, str) and n.startswith("'=") for n in notes)
    assert any(isinstance(n, str) and n.startswith("'@") for n in notes)

    # 6. Parquet export (PAR1 magic bytes).
    r_pq = client.post(
        f"/api/v1/workspaces/{ws_id}/export/parquet",
        json={"target_view": "dataset_cleaned"},
    )
    assert r_pq.status_code == 200, r_pq.text
    assert r_pq.content.startswith(b"PAR1")


def test_workspace_crud_lifecycle_and_traversal_block(tmp_path: Path) -> None:
    client, ws_root = _make_app_and_client(tmp_path)
    ecom = BENCH_DIR / "ecommerce_dirty.csv"
    assert ecom.is_file()
    with ecom.open("rb") as fh:
        up = client.post(
            "/api/v1/workspaces/upload",
            files={"file": ("ecommerce_dirty.csv", fh, "text/csv")},
        )
    assert up.status_code == 201
    ws_id = str(up.json()["workspace_id"])
    _seed_dashboard(ws_root, ws_id)

    # GET detail includes enriched summary metadata.
    det = client.get(f"/api/v1/workspaces/{ws_id}")
    assert det.status_code == 200
    d_json = det.json()
    assert d_json["row_count"] == 24250
    assert d_json["has_dashboard"] is True
    assert d_json["pinned_count"] == 1
    assert d_json["health_score"] is not None

    # PATCH rename updates dataset_name and persists in list.
    ren = client.patch(
        f"/api/v1/workspaces/{ws_id}",
        json={"dataset_name": "Q4 Board Dataset"},
    )
    assert ren.status_code == 200
    assert ren.json()["dataset_name"] == "Q4 Board Dataset"
    listed = client.get("/api/v1/workspaces").json()
    assert any(
        w["workspace_id"] == ws_id and w["dataset_name"] == "Q4 Board Dataset" for w in listed
    )

    # Invalid workspace ID / traversal blocked cleanly.
    bad = client.delete("/api/v1/workspaces/..%5C..%5Cetc")
    assert bad.status_code in (400, 404)

    # DELETE removes directory cleanly on Windows.
    dele = client.delete(f"/api/v1/workspaces/{ws_id}")
    assert dele.status_code == 200
    assert dele.json()["deleted"] is True
    assert not (ws_root / ws_id).exists()
    assert client.get(f"/api/v1/workspaces/{ws_id}").status_code == 404
