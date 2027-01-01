"""Phase 9 runtime AI settings, live key probe, model auto-discovery & hot-reload API."""

from __future__ import annotations

import json
import logging
import re

import httpx
from fastapi import APIRouter, Request

from ai.settings_store import (
    dedupe_keys,
    delete_ai_settings,
    get_effective_ai_config,
    get_masked_status,
    mask_api_key,
    save_ai_settings,
    validate_openai_base_url,
)
from contracts.models import (
    AIKeyCheckResult,
    AISettingsSaveRequest,
    AISettingsStatus,
    AISettingsTestRequest,
    AISettingsTestResult,
)
from core.config import Settings
from core.logging import redact_text
from core.public_mode import PublicModeForbiddenError
from engine.errors import InvalidRequestError

logger = logging.getLogger("apex_bi.api.settings")
router = APIRouter(prefix="/api/v1/settings", tags=["settings"])

_GEMINI_API_BASE = "https://generativelanguage.googleapis.com/v1beta"
_PROBE_TIMEOUT_SEC = 15.0
_MODEL_ID_RE = re.compile(r"^[A-Za-z0-9._-]{1,120}$")
_NON_TEXT_GEMINI_TOKENS = (
    "-image",
    "-tts",
    "-transcribe",
    "-audio",
    "-embedding",
    "-live",
    "-robotics",
    "-computer-use",
    "nano-banana",
    "veo",
    "imagen",
    "lyria",
    "customtools",
)


def _is_text_gemini_model(model_id: str) -> bool:
    low = model_id.lower()
    if "gemini" not in low:
        return False
    return not any(tok in low for tok in _NON_TEXT_GEMINI_TOKENS)


def _get_settings(request: Request) -> Settings:
    return request.app.state.settings


def _get_probe_transport(request: Request) -> httpx.AsyncBaseTransport | None:
    return getattr(request.app.state, "settings_probe_transport", None)


def _pick_gemini_models(
    detected: list[str],
    requested_fast: str | None,
    requested_reasoning: str | None,
) -> tuple[str | None, str | None]:
    text_models = [m for m in detected if _is_text_gemini_model(m)]
    pool = text_models or detected
    if not pool:
        return requested_fast, requested_reasoning

    def _rank_fast(name: str) -> tuple[int, str]:
        low = name.lower()
        if "3.5-flash-lite" in low or "3.1-flash-lite" in low or "3-flash-lite" in low:
            return (0, low)
        if "flash-lite" in low and "2.0" not in low and "1.5" not in low:
            return (1, low)
        if "3.5-flash" in low or "3-flash" in low:
            return (2, low)
        if "flash" in low and "2.5" not in low and "2.0" not in low and "1.5" not in low:
            return (3, low)
        if "flash" in low:
            return (4, low)
        return (9, low)

    def _rank_reasoning(name: str) -> tuple[int, str]:
        low = name.lower()
        if "3.5-flash-lite" in low or "3.1-flash-lite" in low or "3-flash-lite" in low:
            return (0, low)
        if "3.5-pro" in low or "3.1-pro-preview" in low or "3.1-pro" in low or "3-pro" in low:
            return (1, low)
        if "pro" in low and "2.5" not in low and "2.0" not in low and "1.5" not in low:
            return (2, low)
        if "flash-lite" in low and "2.0" not in low and "1.5" not in low:
            return (3, low)
        if "3.5-flash" in low or "3.6-flash" in low or "3-flash" in low:
            return (4, low)
        if "pro" in low:
            return (5, low)
        return (9, low)

    fast_pick = (
        requested_fast if requested_fast and requested_fast in pool else min(pool, key=_rank_fast)
    )
    reasoning_pick = (
        requested_reasoning
        if requested_reasoning and requested_reasoning in pool
        else min(pool, key=_rank_reasoning)
    )
    return fast_pick, reasoning_pick


def _pick_openai_models(
    detected: list[str],
    requested_fast: str | None,
    requested_reasoning: str | None,
) -> tuple[str | None, str | None]:
    if not detected:
        return requested_fast, requested_reasoning
    fast_pick = requested_fast if requested_fast and requested_fast in detected else detected[0]
    reasoning_pick = (
        requested_reasoning
        if requested_reasoning and requested_reasoning in detected
        else fast_pick
    )
    return fast_pick, reasoning_pick


def _gemini_error_copy(status_code: int) -> tuple[str, str]:
    if status_code == 400:
        return (
            "API key was rejected (HTTP 400).",
            "Check that you copied a full Gemini API key (AIza… or AQ.…), "
            "not a project ID or number.",
        )
    if status_code == 401:
        return (
            "API key was rejected (HTTP 401).",
            "Check that you copied the full key from Google AI Studio without extra spaces.",
        )
    if status_code == 403:
        return (
            "API key lacks permission or is restricted (HTTP 403).",
            "Enable the Gemini API for this project or create a fresh key in Google AI Studio.",
        )
    if status_code == 429:
        return (
            "Rate limit reached on this key (HTTP 429).",
            "Wait a moment and retry, or add backup keys so APEX BI rotates automatically.",
        )
    if status_code == 404:
        return (
            "Requested Gemini model is not available (HTTP 404).",
            "Choose one of the detected models from the Advanced list.",
        )
    return (
        f"Google Gemini returned HTTP {status_code}.",
        "Verify your key, quota, and internet connection, then retry.",
    )


async def _probe_gemini_key(
    client: httpx.AsyncClient,
    api_key: str,
    requested_fast: str | None,
    requested_reasoning: str | None,
) -> tuple[AIKeyCheckResult, list[str], str | None, str | None]:
    masked = mask_api_key(api_key)
    headers = {
        "x-goog-api-key": api_key,
        "Accept": "application/json",
    }
    try:
        list_resp = await client.get(f"{_GEMINI_API_BASE}/models?pageSize=100", headers=headers)
    except httpx.TimeoutException:
        return (
            AIKeyCheckResult(
                masked_preview=masked,
                status="error",
                http_status=408,
                reason="Timed out reaching Google Gemini",
            ),
            [],
            None,
            None,
        )
    except httpx.TransportError:
        return (
            AIKeyCheckResult(
                masked_preview=masked,
                status="error",
                http_status=0,
                reason="Network error reaching Google Gemini",
            ),
            [],
            None,
            None,
        )

    if list_resp.status_code != 200:
        headline, _ = _gemini_error_copy(list_resp.status_code)
        check_status = (
            "rate_limited"
            if list_resp.status_code == 429
            else "invalid"
            if list_resp.status_code in (400, 401, 403, 404)
            else "error"
        )
        return (
            AIKeyCheckResult(
                masked_preview=masked,
                status=check_status,
                http_status=list_resp.status_code,
                reason=headline,
            ),
            [],
            None,
            None,
        )

    detected: list[str] = []
    try:
        data = list_resp.json()
        raw_models = data.get("models", []) if isinstance(data, dict) else []
        for item in raw_models:
            if not isinstance(item, dict):
                continue
            methods = item.get("supportedGenerationMethods", [])
            if isinstance(methods, list) and methods and "generateContent" not in methods:
                continue
            raw_name = str(item.get("name", "")).strip()
            short = raw_name.removeprefix("models/").strip()
            if short and _is_text_gemini_model(short) and short not in detected:
                detected.append(short)
    except ValueError:
        detected = []

    fast_pick, reasoning_pick = _pick_gemini_models(detected, requested_fast, requested_reasoning)
    probe_model = fast_pick or "gemini-3.5-flash-lite"
    if not _MODEL_ID_RE.fullmatch(probe_model):
        raise InvalidRequestError(
            "Model identifier contains invalid characters.",
            code="invalid_model_name",
        )

    try:
        gen_resp = await client.post(
            f"{_GEMINI_API_BASE}/models/{probe_model}:generateContent",
            headers={**headers, "Content-Type": "application/json"},
            json={
                "contents": [
                    {"parts": [{"text": 'Return strictly this JSON object: {"status":"ok"}'}]}
                ],
                "generationConfig": {
                    "maxOutputTokens": 32,
                    "responseMimeType": "application/json",
                },
            },
        )
    except httpx.TimeoutException:
        return (
            AIKeyCheckResult(
                masked_preview=masked,
                status="error",
                http_status=408,
                reason="Model list worked, but generation test timed out",
            ),
            detected,
            fast_pick,
            reasoning_pick,
        )
    except httpx.TransportError:
        return (
            AIKeyCheckResult(
                masked_preview=masked,
                status="error",
                http_status=0,
                reason="Network error during model generation test",
            ),
            detected,
            fast_pick,
            reasoning_pick,
        )

    if gen_resp.status_code != 200:
        headline, _ = _gemini_error_copy(gen_resp.status_code)
        check_status = (
            "rate_limited"
            if gen_resp.status_code == 429
            else "invalid"
            if gen_resp.status_code in (400, 401, 403, 404)
            else "error"
        )
        return (
            AIKeyCheckResult(
                masked_preview=masked,
                status=check_status,
                http_status=gen_resp.status_code,
                reason=headline,
            ),
            detected,
            fast_pick,
            reasoning_pick,
        )

    try:
        gen_data = gen_resp.json()
        raw_text = str(gen_data["candidates"][0]["content"]["parts"][0].get("text", "")).strip()
        if raw_text and "{" in raw_text:
            json.loads(raw_text[raw_text.find("{") : raw_text.rfind("}") + 1])
        elif raw_text:
            raise ValueError("Model returned non-JSON payload.")
    except (KeyError, IndexError, TypeError, ValueError):
        return (
            AIKeyCheckResult(
                masked_preview=masked,
                status="error",
                http_status=200,
                reason=f"Model {probe_model} failed structured JSON probe",
            ),
            detected,
            fast_pick,
            reasoning_pick,
        )

    return (
        AIKeyCheckResult(
            masked_preview=masked,
            status="valid",
            http_status=200,
            reason=f"Verified structured JSON live ({probe_model})",
        ),
        detected,
        fast_pick,
        reasoning_pick,
    )


async def _test_gemini(
    body: AISettingsTestRequest,
    cfg: Settings,
    transport: httpx.AsyncBaseTransport | None,
) -> AISettingsTestResult:
    keys = dedupe_keys(body.api_keys)
    if not keys:
        effective = get_effective_ai_config(cfg)
        if effective.provider == "gemini" and effective.api_keys:
            keys = list(effective.api_keys)
    if not keys:
        raise InvalidRequestError(
            "Paste at least one Google Gemini API key before testing.",
            code="gemini_key_required",
        )

    all_models: list[str] = []
    results: list[AIKeyCheckResult] = []
    fast_rec: str | None = body.fast_model
    reasoning_rec: str | None = body.reasoning_model
    verified_count = 0

    async with httpx.AsyncClient(timeout=_PROBE_TIMEOUT_SEC, transport=transport) as client:
        for key in keys:
            check, models, f_pick, r_pick = await _probe_gemini_key(
                client,
                key,
                body.fast_model,
                body.reasoning_model,
            )
            results.append(check)
            for model in models:
                if model not in all_models:
                    all_models.append(model)
            if f_pick and not fast_rec:
                fast_rec = f_pick
            if r_pick and not reasoning_rec:
                reasoning_rec = r_pick
            if check.status == "valid":
                verified_count += 1
                if f_pick:
                    fast_rec = f_pick
                if r_pick:
                    reasoning_rec = r_pick

    if verified_count > 0:
        if all_models and (not fast_rec or fast_rec not in all_models):
            fast_rec, reasoning_rec = _pick_gemini_models(
                all_models,
                body.fast_model,
                body.reasoning_model,
            )
        headline = (
            f"Connected to Google Gemini ({verified_count} of {len(keys)} key"
            f"{'s' if len(keys) != 1 else ''} verified)."
        )
        guidance: str | None = None
        if verified_count < len(keys):
            guidance = "At least one backup key failed verification. Check the per-key badges."
        return AISettingsTestResult(
            ok=True,
            provider="gemini",
            http_status=200,
            headline=headline,
            guidance=guidance,
            detected_models=all_models,
            recommended_fast_model=fast_rec or cfg.gemini_fast_model,
            recommended_reasoning_model=reasoning_rec or fast_rec or cfg.gemini_reasoning_model,
            verified_key_count=verified_count,
            per_key_results=results,
        )

    first_fail = results[0]
    fail_code = first_fail.http_status if first_fail.http_status is not None else 0
    headline, guidance = (
        _gemini_error_copy(fail_code)
        if fail_code >= 400
        else (
            first_fail.reason,
            "Check your internet connection or firewall, then retry.",
        )
    )
    return AISettingsTestResult(
        ok=False,
        provider="gemini",
        http_status=fail_code,
        headline=headline,
        guidance=guidance,
        detected_models=all_models,
        recommended_fast_model=fast_rec,
        recommended_reasoning_model=reasoning_rec,
        verified_key_count=0,
        per_key_results=results,
    )


async def _test_openai_compat(
    body: AISettingsTestRequest,
    cfg: Settings,
    transport: httpx.AsyncBaseTransport | None,
) -> AISettingsTestResult:
    raw_base = (body.base_url or "").strip()
    if not raw_base:
        effective = get_effective_ai_config(cfg)
        if effective.provider == "openai_compat" and effective.base_url:
            raw_base = effective.base_url
    validated_url = validate_openai_base_url(raw_base)

    keys = dedupe_keys(body.api_keys)
    api_key = keys[0] if keys else None
    headers = {"Accept": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"

    async with httpx.AsyncClient(timeout=_PROBE_TIMEOUT_SEC, transport=transport) as client:
        try:
            resp = await client.get(f"{validated_url}/models", headers=headers)
        except httpx.TimeoutException:
            return AISettingsTestResult(
                ok=False,
                provider="openai_compat",
                http_status=408,
                headline="Timed out contacting router endpoint.",
                guidance="Verify your local AI server (Ollama, LM Studio, or LiteLLM) is running.",
                verified_key_count=0,
            )
        except httpx.TransportError:
            return AISettingsTestResult(
                ok=False,
                provider="openai_compat",
                http_status=0,
                headline="Could not reach router endpoint.",
                guidance=(
                    "Start your local server (for example Ollama or LM Studio) "
                    "and verify the Base URL port."
                ),
                verified_key_count=0,
            )

    if resp.status_code != 200:
        if resp.status_code in (401, 403):
            guidance = "This router requires a valid Bearer API key. Add it and retry."
        elif resp.status_code == 404:
            guidance = "Ensure the Base URL ends with /v1 (for example http://localhost:11434/v1)."
        elif resp.status_code == 429:
            guidance = "Router rate limit hit. Wait briefly and test again."
        else:
            guidance = "Check router logs and verify /models is enabled."
        return AISettingsTestResult(
            ok=False,
            provider="openai_compat",
            http_status=resp.status_code,
            headline=f"Router returned HTTP {resp.status_code}.",
            guidance=guidance,
            verified_key_count=0,
        )

    detected: list[str] = []
    try:
        data = resp.json()
        rows = data.get("data", []) if isinstance(data, dict) else []
        for item in rows:
            if isinstance(item, dict):
                model_id = str(item.get("id", "")).strip()
                if model_id and model_id not in detected:
                    detected.append(model_id)
    except ValueError:
        detected = []

    fast_pick, reasoning_pick = _pick_openai_models(
        detected,
        body.fast_model,
        body.reasoning_model,
    )
    headline = (
        f"Connected — detected {len(detected)} model{'s' if len(detected) != 1 else ''}."
        if detected
        else "Router responded (HTTP 200), but returned no model IDs."
    )
    return AISettingsTestResult(
        ok=True,
        provider="openai_compat",
        http_status=200,
        headline=headline,
        guidance=(
            "Enter a model name manually below if your router omits /models metadata."
            if not detected
            else None
        ),
        detected_models=detected,
        recommended_fast_model=fast_pick or cfg.resolved_openai_fast_model,
        recommended_reasoning_model=reasoning_pick
        or fast_pick
        or cfg.resolved_openai_reasoning_model,
        verified_key_count=1,
    )


@router.get("/ai", response_model=AISettingsStatus)
async def get_ai_settings(request: Request) -> AISettingsStatus:
    """Return current masked AI configuration status (zero plaintext secrets)."""
    return get_masked_status(_get_settings(request))


@router.post("/ai/test", response_model=AISettingsTestResult)
async def test_ai_settings(
    request: Request,
    body: AISettingsTestRequest,
) -> AISettingsTestResult:
    """Live-test Gemini or OpenAI-compatible credentials and detect available models."""
    cfg = _get_settings(request)
    transport = _get_probe_transport(request)
    logger.info(
        "ai_settings_test_started",
        extra={"fields": {"provider": body.provider, "key_count": len(body.api_keys)}},
    )
    if body.provider == "gemini":
        result = await _test_gemini(body, cfg, transport)
    else:
        result = await _test_openai_compat(body, cfg, transport)
    logger.info(
        "ai_settings_test_completed",
        extra={
            "fields": {
                "provider": body.provider,
                "ok": result.ok,
                "http_status": result.http_status,
                "verified_key_count": result.verified_key_count,
                "detected_count": len(result.detected_models),
            }
        },
    )
    return result


@router.put("/ai", response_model=AISettingsStatus)
async def update_ai_settings(
    request: Request,
    body: AISettingsSaveRequest,
) -> AISettingsStatus:
    """Persist runtime AI settings atomically and hot-reload immediately."""
    cfg = _get_settings(request)
    if cfg.apex_public_mode:
        raise PublicModeForbiddenError(
            "Saving server-wide API keys is disabled in public mode. "
            "Paste your key in the browser tab to use it ephemerally via X-Apex-Gemini-Key."
        )
    status = save_ai_settings(
        cfg,
        provider=body.provider,
        api_keys=body.api_keys,
        base_url=body.base_url,
        fast_model=body.fast_model,
        reasoning_model=body.reasoning_model,
        keep_existing_keys=body.keep_existing_keys,
    )
    logger.info(
        "ai_settings_saved",
        extra={
            "fields": {
                "provider": status.provider,
                "key_count": status.key_count,
                "fast_model": status.fast_model,
                "reasoning_model": status.reasoning_model,
                "base_url": redact_text(status.base_url or ""),
            }
        },
    )
    return status


@router.delete("/ai", response_model=AISettingsStatus)
async def disconnect_ai_settings(request: Request) -> AISettingsStatus:
    """Delete frontend-saved AI settings and revert to .env or Offline Analytics Mode."""
    cfg = _get_settings(request)
    if cfg.apex_public_mode:
        raise PublicModeForbiddenError(
            "Disconnecting server-wide AI settings is disabled in public mode."
        )
    status = delete_ai_settings(cfg)
    logger.info(
        "ai_settings_disconnected",
        extra={"fields": {"fallback_source": status.source, "provider": status.provider}},
    )
    return status
