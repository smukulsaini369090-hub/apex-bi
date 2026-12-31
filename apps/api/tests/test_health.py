"""Tests for APEX BI FastAPI health endpoint, config, and structured JSON logging."""

from __future__ import annotations

import json
import logging
from pathlib import Path

from fastapi.testclient import TestClient

from core.config import Settings
from core.logging import JsonLogFormatter, redact_text
from main import APP_VERSION, create_app


def test_health_endpoint_returns_ok_and_request_id(tmp_path: Path) -> None:
    cfg = Settings(
        apex_env="test",
        apex_workspace_root=tmp_path / "workspaces",
        llm_provider="disabled",
    )
    client = TestClient(create_app(cfg))
    response = client.get("/health", headers={"X-Request-ID": "req-phase0-check"})

    assert response.status_code == 200
    assert response.headers["X-Request-ID"] == "req-phase0-check"

    body = response.json()
    assert body["status"] == "ok"
    assert body["service"] == "apex-bi-api"
    assert body["version"] == APP_VERSION
    assert body["environment"] == "test"
    assert body["llm_provider"] == "disabled"
    assert body["workspace_root_writable"] is True
    assert body["timestamp"].endswith("Z")

    assert list((tmp_path / "workspaces").glob(".apex_write_probe_*")) == []


def test_json_log_formatter_redacts_secrets() -> None:
    synthetic_bearer = "Bearer " + "sample" + "token" + "12345678"
    synthetic_google_pattern = "AIza" + "SyTestFixture" + "1234567890"
    synthetic_env_val = "AIza" + "EnvValue" + "0987654321"

    formatter = JsonLogFormatter()
    record = logging.LogRecord(
        name="apex_bi.test",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg=f"Attempted call with {synthetic_bearer} and {synthetic_google_pattern}",
        args=(),
        exc_info=None,
    )
    record.request_id = "req-123"
    record.fields = {
        "gemini_api_key": synthetic_env_val,
        "safe_field": "ok",
    }

    parsed = json.loads(formatter.format(record))
    assert parsed["level"] == "INFO"
    assert parsed["request_id"] == "req-123"
    assert "sampletoken12345678" not in parsed["message"]
    assert synthetic_google_pattern not in parsed["message"]
    assert parsed["fields"]["gemini_api_key"] == "XXXX...YYYY"
    assert parsed["fields"]["safe_field"] == "ok"


def test_redact_text_masks_openai_style_keys() -> None:
    synthetic_openai_pattern = "sk-" + "1234567890abcdef" + "123456"
    masked = redact_text(f"key={synthetic_openai_pattern}")
    assert synthetic_openai_pattern not in masked
    assert "XXXX...YYYY" in masked
