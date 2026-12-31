"""Phase 9 tests: masked AI settings store, SSRF guards, live probes & hot-reload."""

from __future__ import annotations

import json
import logging
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import pytest
from google.genai import errors as genai_errors
from httpx import ASGITransport, AsyncClient
from pydantic import BaseModel

from ai.provider import GeminiProvider, get_llm_provider
from ai.settings_store import (
    get_effective_ai_config,
    mask_api_key,
    settings_file_path,
    validate_openai_base_url,
)
from core.config import Settings
from core.logging import JsonLogFormatter
from engine.errors import InvalidRequestError, LLMNotConfiguredError
from main import create_app


def _make_settings(tmp_path: Path, **overrides: object) -> Settings:
    return Settings(
        apex_env="test",
        apex_workspace_root=tmp_path / "workspaces",
        llm_provider="disabled",
        gemini_api_key=None,
        gemini_api_keys=None,
        openai_compat_api_key=None,
        openai_compat_base_url="",
        **overrides,
    )


class _TinyAnswer(BaseModel):
    answer: str


def test_mask_api_key_never_exposes_plaintext() -> None:
    sample_aq = "AQ.Ab8RN6TEST_FAKE_KEY_9999oFcg"
    sample_aiza = "AIzaSyTEST_FAKE_KEY_123456Ub6Q"
    assert mask_api_key(sample_aq) == "AQ.A...oFcg"
    assert mask_api_key(sample_aiza) == "AIza...Ub6Q"
    assert mask_api_key("short") == "****"


@pytest.mark.parametrize(
    "blocked_url",
    [
        "file:///etc/passwd",
        "ftp://example.com/v1",
        "gopher://127.0.0.1:70",
        "http://user:pass@localhost:11434/v1",
        "https://user:pass@api.example.com/v1",
        "http://169.254.169.254/latest/meta-data",
        "http://169.254.170.2/v2/credentials",
        "http://metadata.google.internal/computeMetadata/v1",
        "https://metadata.google.internal/computeMetadata/v1",
        "http://remote.example.com/v1",
        "https://0.0.0.0/v1",
        "http://localhost:11434/v1?secret=1",
    ],
)
def test_ssrf_blocks_unsafe_router_urls(blocked_url: str) -> None:
    with pytest.raises(InvalidRequestError):
        validate_openai_base_url(blocked_url)


@pytest.mark.parametrize(
    "allowed_url",
    [
        "http://localhost:4000/v1",
        "http://127.0.0.1:11434/v1",
        "http://localhost:1234/v1/",
        "https://openrouter.ai/api/v1",
    ],
)
def test_ssrf_allows_local_and_https_routers(allowed_url: str) -> None:
    cleaned = validate_openai_base_url(allowed_url)
    assert cleaned.startswith(("http://", "https://"))
    assert not cleaned.endswith("/")


def test_json_log_formatter_redacts_api_keys_and_xgak_headers() -> None:
    formatter = JsonLogFormatter()
    fake_secret = "AQ.Ab8RN6SYNTHETIC_SECRET_VALUE_ZZ99"
    record = logging.LogRecord(
        name="apex_bi.test",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg=f"probing key {fake_secret}",
        args=(),
        exc_info=None,
    )
    record.fields = {
        "api_keys": [fake_secret],
        "x-goog-api-key": fake_secret,
        "provider": "gemini",
    }
    output = formatter.format(record)
    assert fake_secret not in output
    assert "XXXX...YYYY" in output


@pytest.mark.anyio
async def test_settings_lifecycle_masked_get_hot_reload_keep_keys_and_delete(
    tmp_path: Path,
) -> None:
    cfg = _make_settings(tmp_path)
    app = create_app(cfg)
    transport = ASGITransport(app=app)
    secret_one = "AIzaSyFAKE_TEST_ALPHA_KEY_0001"
    secret_two = "AQ.Ab8RN6FAKE_TEST_BETA_KEY_0002"

    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # Cold start -> offline_mode
        res0 = await client.get("/api/v1/settings/ai")
        assert res0.status_code == 200
        data0 = res0.json()
        assert data0["status"] == "offline_mode"
        assert data0["source"] == "none"
        assert data0["provider"] == "none"
        assert data0["offline_features_ready"] is True
        assert data0["ai_features_ready"] is False
        with pytest.raises(LLMNotConfiguredError):
            get_llm_provider(cfg)

        # Save Gemini settings atomically
        save_res = await client.put(
            "/api/v1/settings/ai",
            json={
                "provider": "gemini",
                "api_keys": [secret_one, secret_two],
                "fast_model": "gemini-3.5-flash-lite",
                "reasoning_model": "gemini-3.5-pro",
            },
        )
        assert save_res.status_code == 200
        saved = save_res.json()
        assert saved["status"] == "connected"
        assert saved["source"] == "frontend"
        assert saved["key_count"] == 2
        assert saved["masked_keys"] == ["AIza...0001", "AQ.A...0002"]
        assert secret_one not in save_res.text
        assert secret_two not in save_res.text
        assert settings_file_path(cfg).is_file()

        # Hot-reload resolves GeminiProvider immediately with ZERO restart
        provider = get_llm_provider(cfg)
        assert provider.provider_name == "gemini"
        assert provider.model_for_tier("fast") == "gemini-3.5-flash-lite"
        assert provider.model_for_tier("reasoning") == "gemini-3.5-pro"

        # /health reflects live effective provider
        health_res = await client.get("/health")
        assert health_res.status_code == 200
        assert health_res.json()["llm_provider"] == "gemini"

        # Model switch with keep_existing_keys=True preserves stored keys
        update_res = await client.put(
            "/api/v1/settings/ai",
            json={
                "provider": "gemini",
                "fast_model": "gemini-3.5-flash-lite",
                "reasoning_model": "gemini-3.5-flash-lite",
                "keep_existing_keys": True,
            },
        )
        assert update_res.status_code == 200
        updated = update_res.json()
        assert updated["key_count"] == 2
        assert updated["masked_keys"] == ["AIza...0001", "AQ.A...0002"]
        assert updated["reasoning_model"] == "gemini-3.5-flash-lite"

        # GET never returns raw secrets
        get_res = await client.get("/api/v1/settings/ai")
        assert get_res.status_code == 200
        assert secret_one not in get_res.text
        assert secret_two not in get_res.text

        # DELETE reverts cleanly to offline_mode
        del_res = await client.delete("/api/v1/settings/ai")
        assert del_res.status_code == 200
        assert del_res.json()["status"] == "offline_mode"
        assert del_res.json()["ai_features_ready"] is False
        assert not settings_file_path(cfg).exists()
        assert get_effective_ai_config(cfg).provider == "none"


@pytest.mark.anyio
async def test_gemini_live_probe_uses_xgak_header_and_maps_error_guidance(
    tmp_path: Path,
) -> None:
    cfg = _make_settings(tmp_path)
    app = create_app(cfg)
    captured_headers: list[dict[str, str]] = []
    captured_urls: list[str] = []

    def _mock_handler(request: httpx.Request) -> httpx.Response:
        captured_urls.append(str(request.url))
        captured_headers.append(dict(request.headers))
        key_val = request.headers.get("x-goog-api-key", "")
        if key_val.endswith("GOOD"):
            if "/models?pageSize=" in str(request.url):
                return httpx.Response(
                    200,
                    json={
                        "models": [
                            {
                                "name": "models/gemini-2.5-flash",
                                "supportedGenerationMethods": ["generateContent"],
                            },
                            {
                                "name": "models/gemini-3.5-flash-lite",
                                "supportedGenerationMethods": ["generateContent"],
                            },
                            {
                                "name": "models/gemini-3.5-pro",
                                "supportedGenerationMethods": ["generateContent"],
                            },
                        ]
                    },
                )
            return httpx.Response(
                200,
                json={"candidates": [{"content": {"parts": [{"text": '{"status":"ok"}'}]}}]},
            )
        if key_val.endswith("E401"):
            return httpx.Response(401, json={"error": {"message": "unauthorized"}})
        if key_val.endswith("E403"):
            return httpx.Response(403, json={"error": {"message": "forbidden"}})
        if key_val.endswith("E429"):
            return httpx.Response(429, json={"error": {"message": "quota exceeded"}})
        return httpx.Response(500, json={"error": {"message": "boom"}})

    app.state.settings_probe_transport = httpx.MockTransport(_mock_handler)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        # 1. Valid key uses x-goog-api-key (never Bearer, never query string key)
        ok_res = await client.post(
            "/api/v1/settings/ai/test",
            json={"provider": "gemini", "api_keys": ["AQ.FAKE_TEST_KEY_GOOD"]},
        )
        assert ok_res.status_code == 200
        payload = ok_res.json()
        assert payload["ok"] is True
        assert payload["verified_key_count"] == 1
        assert payload["recommended_fast_model"] == "gemini-3.5-flash-lite"
        assert payload["recommended_reasoning_model"] == "gemini-3.5-flash-lite"
        assert "AQ.FAKE_TEST_KEY_GOOD" not in ok_res.text
        assert all("authorization" not in {k.lower() for k in h} for h in captured_headers)
        assert all("key=" not in u.lower() for u in captured_urls)
        assert all(any(k.lower() == "x-goog-api-key" for k in h) for h in captured_headers)

        # 2. Plain-English guidance for 401, 403, 429
        for suffix, expected_status, expected_word in [
            ("E401", 401, "401"),
            ("E403", 403, "403"),
            ("E429", 429, "429"),
        ]:
            err_res = await client.post(
                "/api/v1/settings/ai/test",
                json={"provider": "gemini", "api_keys": [f"AIzaFAKE_KEY_{suffix}"]},
            )
            assert err_res.status_code == 200
            err_data = err_res.json()
            assert err_data["ok"] is False
            assert err_data["http_status"] == expected_status
            assert expected_word in err_data["headline"]
            assert err_data["guidance"]


@pytest.mark.anyio
async def test_openai_compat_probe_and_ssrf_rejection(tmp_path: Path) -> None:
    cfg = _make_settings(tmp_path)
    app = create_app(cfg)

    def _mock_router(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/models"):
            return httpx.Response(
                200,
                json={"data": [{"id": "qwen2.5-coder:14b"}, {"id": "llama3.2:latest"}]},
            )
        return httpx.Response(404)

    app.state.settings_probe_transport = httpx.MockTransport(_mock_router)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        # Local router succeeds and auto-discovers models
        res = await client.post(
            "/api/v1/settings/ai/test",
            json={"provider": "openai_compat", "base_url": "http://localhost:11434/v1"},
        )
        assert res.status_code == 200
        body = res.json()
        assert body["ok"] is True
        assert body["detected_models"] == ["qwen2.5-coder:14b", "llama3.2:latest"]
        assert body["recommended_fast_model"] == "qwen2.5-coder:14b"

        # SSRF attempt rejected with HTTP 400
        ssrf_res = await client.post(
            "/api/v1/settings/ai/test",
            json={"provider": "openai_compat", "base_url": "http://169.254.169.254/latest"},
        )
        assert ssrf_res.status_code == 400

        # Save local router & hot-reload OpenAICompatProvider
        save_res = await client.put(
            "/api/v1/settings/ai",
            json={
                "provider": "openai_compat",
                "base_url": "http://localhost:11434/v1",
                "fast_model": "qwen2.5-coder:14b",
                "reasoning_model": "llama3.2:latest",
            },
        )
        assert save_res.status_code == 200
        assert get_llm_provider(cfg).provider_name == "openai_compat"


@pytest.mark.anyio
async def test_gemini_multi_key_429_rotates_immediately_without_failure() -> None:
    provider = GeminiProvider(
        api_key="FAKE_KEY_ONE_1111",
        api_keys=["FAKE_KEY_TWO_2222"],
        fast_model="gemini-3.5-flash-lite",
        reasoning_model="gemini-3.5-flash-lite",
        max_retries=2,
    )
    err_429 = genai_errors.APIError(
        429,
        {"error": {"code": 429, "message": "Resource exhausted", "status": "RESOURCE_EXHAUSTED"}},
    )
    mock_one = AsyncMock(side_effect=err_429)
    mock_two = AsyncMock(
        return_value=SimpleNamespace(text=json.dumps({"answer": "verified-from-backup"}))
    )
    provider._clients = [
        SimpleNamespace(aio=SimpleNamespace(models=SimpleNamespace(generate_content=mock_one))),
        SimpleNamespace(aio=SimpleNamespace(models=SimpleNamespace(generate_content=mock_two))),
    ]  # type: ignore[assignment]

    result = await provider.generate_structured(
        tier="fast",
        system_prompt="Return answer JSON.",
        user_prompt="ping",
        response_model=_TinyAnswer,
    )
    assert result.answer == "verified-from-backup"
    assert mock_one.await_count == 1
    assert mock_two.await_count == 1


@pytest.mark.anyio
async def test_gemini_multi_key_rotates_on_400_api_key_invalid() -> None:
    provider = GeminiProvider(
        api_key="3186_BAD_NON_KEY_5593",
        api_keys=["AQ.FAKE_VALID_BACKUP_KEY"],
        fast_model="gemini-3.5-flash-lite",
        reasoning_model="gemini-3.5-flash-lite",
        max_retries=1,
    )
    err_400 = genai_errors.APIError(
        400,
        {
            "error": {
                "code": 400,
                "message": "API key not valid. Please pass a valid API key.",
                "status": "INVALID_ARGUMENT",
            }
        },
    )
    mock_one = AsyncMock(side_effect=err_400)
    mock_two = AsyncMock(
        return_value=SimpleNamespace(text=json.dumps({"answer": "rotated-past-400"}))
    )
    provider._clients = [
        SimpleNamespace(aio=SimpleNamespace(models=SimpleNamespace(generate_content=mock_one))),
        SimpleNamespace(aio=SimpleNamespace(models=SimpleNamespace(generate_content=mock_two))),
    ]  # type: ignore[assignment]

    result = await provider.generate_structured(
        tier="fast",
        system_prompt="Return answer JSON.",
        user_prompt="ping",
        response_model=_TinyAnswer,
    )
    assert result.answer == "rotated-past-400"
    assert mock_one.await_count == 1
    assert mock_two.await_count == 1


def test_gemini_model_picker_excludes_image_tts_and_non_text_models() -> None:
    from api.v1.settings import _is_text_gemini_model, _pick_gemini_models

    raw = [
        "gemini-3-pro-image",
        "gemini-3.1-flash-image",
        "gemini-2.5-flash-preview-tts",
        "gemini-3.5-transcribe",
        "gemini-robotics-er-2-preview",
        "gemini-3.1-pro-preview-customtools",
        "gemini-nano-banana-3",
        "gemini-3.5-flash-lite",
        "gemini-3.5-flash",
    ]
    filtered = [m for m in raw if _is_text_gemini_model(m)]
    assert filtered == ["gemini-3.5-flash-lite", "gemini-3.5-flash"]
    fast_pick, reasoning_pick = _pick_gemini_models(raw, None, None)
    assert fast_pick == "gemini-3.5-flash-lite"
    assert reasoning_pick == "gemini-3.5-flash-lite"
