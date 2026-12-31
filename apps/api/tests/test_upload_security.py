"""Adversarial upload security and encoding recovery tests (Phase 1)."""

from __future__ import annotations

import io
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from core.config import Settings
from engine.errors import UploadValidationError
from engine.upload_guard import sanitize_filename
from main import create_app


def _make_client(tmp_path: Path, *, max_upload_mb: int = 10) -> TestClient:
    cfg = Settings(
        apex_env="test",
        apex_workspace_root=tmp_path / "workspaces",
        apex_max_upload_mb=max_upload_mb,
        llm_provider="disabled",
    )
    return TestClient(create_app(cfg))


def _build_xlsx_bytes(
    extra_entries: dict[str, bytes] | None = None, *, include_workbook: bool = True
) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(
            "[Content_Types].xml",
            b'<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"/>',
        )
        if include_workbook:
            zf.writestr(
                "xl/workbook.xml",
                b'<?xml version="1.0" encoding="UTF-8"?><workbook/>',
            )
        if extra_entries:
            for name, content in extra_entries.items():
                zf.writestr(name, content)
    return buf.getvalue()


def test_sanitize_filename_blocks_traversal_and_null_bytes() -> None:
    assert sanitize_filename("../../etc/passwd.csv") == "passwd.csv"
    assert sanitize_filename(r"C:\Windows\System32\sales.xlsx") == "sales.xlsx"
    assert sanitize_filename(".hidden.csv") == "hidden.csv"
    assert sanitize_filename("weird name (2026)!.csv") == "weird_name_2026.csv"

    with pytest.raises(UploadValidationError):
        sanitize_filename("evil\x00.csv")
    with pytest.raises(UploadValidationError):
        sanitize_filename("..")
    with pytest.raises(UploadValidationError):
        sanitize_filename("")


def test_upload_rejects_oversized_payload_streaming(tmp_path: Path) -> None:
    client = _make_client(tmp_path, max_upload_mb=1)
    # 2 MB payload exceeds 1 MB cap
    oversized = b"a,b\n" + (b"1,2\n" * 530_000)
    resp = client.post(
        "/api/v1/workspaces/upload",
        files={"file": ("big.csv", oversized, "text/csv")},
    )
    assert resp.status_code == 413
    assert resp.json()["error"]["code"] == "payload_too_large"
    # Ensure failed workspace directory was cleaned up
    ws_root = tmp_path / "workspaces"
    assert not ws_root.exists() or list(ws_root.iterdir()) == []


def test_upload_rejects_empty_and_unsupported_extensions(tmp_path: Path) -> None:
    client = _make_client(tmp_path)

    empty_resp = client.post(
        "/api/v1/workspaces/upload",
        files={"file": ("empty.csv", b"", "text/csv")},
    )
    assert empty_resp.status_code == 400

    exe_resp = client.post(
        "/api/v1/workspaces/upload",
        files={"file": ("script.exe", b"echo hi", "application/octet-stream")},
    )
    assert exe_resp.status_code == 415


def test_upload_rejects_invalid_parquet_magic_and_spoofed_csv(tmp_path: Path) -> None:
    client = _make_client(tmp_path)

    bad_pq = client.post(
        "/api/v1/workspaces/upload",
        files={
            "file": (
                "fake.parquet",
                b"not really a parquet file at all",
                "application/octet-stream",
            )
        },
    )
    assert bad_pq.status_code == 400
    assert "PAR1" in bad_pq.json()["error"]["message"]

    pdf_as_csv = client.post(
        "/api/v1/workspaces/upload",
        files={"file": ("report.csv", b"%PDF-1.7\n%binary", "text/csv")},
    )
    assert pdf_as_csv.status_code == 400

    null_as_csv = client.post(
        "/api/v1/workspaces/upload",
        files={"file": ("bin.csv", b"a,b\n1\x00,2\n", "text/csv")},
    )
    assert null_as_csv.status_code == 400


def test_upload_rejects_xlsx_xxe_zipslip_and_zip_bomb(tmp_path: Path) -> None:
    client = _make_client(tmp_path)

    # XXE entity expansion payload inside xl/sharedStrings.xml
    xxe_bytes = _build_xlsx_bytes(
        extra_entries={
            "xl/sharedStrings.xml": (
                b'<?xml version="1.0"?><!DOCTYPE lolz [<!ENTITY lol "lol">]><sst>&lol;</sst>'
            )
        }
    )
    xxe_resp = client.post(
        "/api/v1/workspaces/upload",
        files={
            "file": (
                "xxe.xlsx",
                xxe_bytes,
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
    )
    assert xxe_resp.status_code == 400
    assert "DOCTYPE or ENTITY" in xxe_resp.json()["error"]["message"]

    # ZipSlip entry path inside archive
    zipslip_bytes = _build_xlsx_bytes(extra_entries={"../escape.xml": b"<evil/>"})
    slip_resp = client.post(
        "/api/v1/workspaces/upload",
        files={
            "file": (
                "slip.xlsx",
                zipslip_bytes,
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
    )
    assert slip_resp.status_code == 400
    assert "unsafe entry path" in slip_resp.json()["error"]["message"]

    # Missing workbook.xml
    missing_wb = _build_xlsx_bytes(include_workbook=False)
    wb_resp = client.post(
        "/api/v1/workspaces/upload",
        files={
            "file": (
                "nowb.xlsx",
                missing_wb,
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
    )
    assert wb_resp.status_code == 400

    # High compression ratio XML zip-bomb simulation (>6 MB zeros compresses >100x)
    bomb_payload = b" " * (7 * 1024 * 1024)
    bomb_bytes = _build_xlsx_bytes(extra_entries={"xl/worksheets/sheet1.xml": bomb_payload})
    bomb_resp = client.post(
        "/api/v1/workspaces/upload",
        files={
            "file": (
                "bomb.xlsx",
                bomb_bytes,
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
    )
    assert bomb_resp.status_code == 400
    assert "compression ratio" in bomb_resp.json()["error"]["message"]


def test_workspace_id_traversal_rejected(tmp_path: Path) -> None:
    client = _make_client(tmp_path)
    resp = client.get("/api/v1/workspaces/bad$id!/profile")
    assert resp.status_code == 400
    assert resp.json()["error"]["code"] == "invalid_workspace_id"


def test_utf8_bom_and_latin1_csv_recovery(tmp_path: Path) -> None:
    client = _make_client(tmp_path)

    bom_csv = "\ufeffproduct,amount\nWidget,$10.50\nGadget,$25.00\n".encode("utf-8")
    r_bom = client.post(
        "/api/v1/workspaces/upload",
        files={"file": ("bom.csv", bom_csv, "text/csv")},
    )
    assert r_bom.status_code == 201
    bom_data = r_bom.json()
    assert bom_data["profile_raw"]["encoding"] == "utf-8-sig"
    assert bom_data["profile_raw"]["columns"][0]["name"] == "product"

    latin1_csv = "city,revenue\nZürich,£1,200.50\nCafé,£850.00\n".encode("latin-1")
    r_l1 = client.post(
        "/api/v1/workspaces/upload",
        files={"file": ("latin.csv", latin1_csv, "text/csv")},
    )
    assert r_l1.status_code == 201
    l1_data = r_l1.json()
    assert l1_data["profile_raw"]["encoding"].lower() != "utf-8"
    assert l1_data["profile_cleaned"]["row_count"] == 2
