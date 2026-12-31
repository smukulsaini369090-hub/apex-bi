"""Atomic local AI runtime settings store with strict masking & SSRF validation.

Persistence lives at `<workspace_root>/_system/ai_settings.json` (already excluded
from git via `data/workspaces/`). Plaintext secrets are NEVER returned by public
status helpers and NEVER written to logs.
"""

from __future__ import annotations

import ipaddress
import json
import os
import threading
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from contracts.models import AISettingsInputProvider, AISettingsStatus
from core.config import Settings
from engine.errors import InvalidRequestError
from engine.storage import atomic_replace, utc_now_iso

_STORE_LOCK = threading.RLock()
_SETTINGS_GENERATION = 0
_SYSTEM_DIR = "_system"
_SETTINGS_FILENAME = "ai_settings.json"
_MAX_KEYS = 5

_LOOPBACK_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})
_BLOCKED_METADATA_HOSTS = frozenset(
    {
        "metadata.google.internal",
        "metadata.goog",
        "169.254.169.254",
        "169.254.170.2",
        "fd00:ec2::254",
    }
)


@dataclass(frozen=True)
class EffectiveAIConfig:
    """Internal runtime AI config (never serialize directly to HTTP responses)."""

    source: Literal["frontend", "env", "none"]
    provider: Literal["gemini", "openai_compat", "none"]
    api_keys: tuple[str, ...]
    base_url: str | None
    fast_model: str | None
    reasoning_model: str | None
    available_models: tuple[str, ...]
    updated_at: str | None


def settings_file_path(settings: Settings) -> Path:
    """Return confined path for persisted frontend AI settings."""
    return settings.resolved_workspace_root / _SYSTEM_DIR / _SETTINGS_FILENAME


def get_settings_generation() -> int:
    """Return monotonic counter bumped on every save/delete to reset runtime breakers."""
    with _STORE_LOCK:
        return _SETTINGS_GENERATION


def mask_api_key(raw_key: str) -> str:
    """Mask an API key for safe display (e.g., `AQ.A...oFcg` or `AIza...Ub6Q`)."""
    cleaned = raw_key.strip()
    if len(cleaned) <= 8:
        return "****"
    return f"{cleaned[:4]}...{cleaned[-4:]}"


def dedupe_keys(keys: list[str] | tuple[str, ...]) -> list[str]:
    """Trim, drop blanks, deduplicate preserving order, and cap at 5 keys."""
    seen: list[str] = []
    for raw in keys:
        item = raw.strip()
        if item and item not in seen:
            seen.append(item)
            if len(seen) >= _MAX_KEYS:
                break
    return seen


def validate_openai_base_url(raw_url: str) -> str:
    """Validate OpenAI-compatible router URL with strict SSRF protections.

    Allows `http://localhost:*`, `http://127.0.0.1:*`, `http://[::1]:*`, and
    valid `https://` endpoints. Blocks non-HTTP(S) schemes, embedded credentials,
    remote unencrypted HTTP, link-local/unspecified/multicast IPs, and cloud
    metadata hosts.
    """
    cleaned = raw_url.strip().rstrip("/")
    if not cleaned:
        raise InvalidRequestError(
            "Enter a valid router Base URL (for example http://localhost:11434/v1).",
            code="invalid_base_url",
        )

    parsed = urlsplit(cleaned)
    scheme = parsed.scheme.lower()
    if scheme not in ("http", "https"):
        raise InvalidRequestError(
            "Only http://localhost or https:// router URLs are allowed.",
            code="ssrf_scheme_blocked",
        )

    if parsed.username or parsed.password or "@" in parsed.netloc:
        raise InvalidRequestError(
            "Embedded credentials in the router URL are not allowed.",
            code="ssrf_credentials_blocked",
        )

    hostname = (parsed.hostname or "").strip().lower().rstrip(".")
    if not hostname:
        raise InvalidRequestError(
            "Router URL must include a valid host.",
            code="invalid_base_url",
        )

    if hostname in _BLOCKED_METADATA_HOSTS:
        raise InvalidRequestError(
            "Cloud metadata addresses are blocked for security.",
            code="ssrf_metadata_blocked",
        )

    if parsed.query or parsed.fragment:
        raise InvalidRequestError(
            "Router Base URL must not contain query parameters or fragments.",
            code="invalid_base_url",
        )

    try:
        ip_obj = ipaddress.ip_address(hostname)
    except ValueError:
        ip_obj = None

    if ip_obj is not None:
        if ip_obj.is_link_local or ip_obj.is_unspecified or ip_obj.is_multicast:
            raise InvalidRequestError(
                "Link-local, unspecified, and multicast IP addresses are blocked.",
                code="ssrf_ip_blocked",
            )
        if scheme == "http" and not ip_obj.is_loopback:
            raise InvalidRequestError(
                "Remote OpenAI-compatible endpoints must use https://.",
                code="insecure_remote_http",
            )
    elif scheme == "http" and hostname not in _LOOPBACK_HOSTS:
        raise InvalidRequestError(
            "Remote OpenAI-compatible endpoints must use https:// "
            "(plain http:// is allowed only for localhost / 127.0.0.1).",
            code="insecure_remote_http",
        )

    return cleaned


def _read_frontend_file(path: Path) -> EffectiveAIConfig | None:
    if not path.is_file():
        return None
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(raw, dict):
        return None

    provider = raw.get("provider")
    if provider not in ("gemini", "openai_compat"):
        return None

    raw_keys = raw.get("api_keys", [])
    keys = (
        tuple(dedupe_keys([k for k in raw_keys if isinstance(k, str)]))
        if isinstance(raw_keys, list)
        else ()
    )
    if provider == "gemini" and not keys:
        return None

    base_url_raw = raw.get("base_url")
    base_url: str | None = None
    if provider == "openai_compat":
        if not isinstance(base_url_raw, str):
            return None
        try:
            base_url = validate_openai_base_url(base_url_raw)
        except InvalidRequestError:
            return None

    fast_model = raw.get("fast_model")
    reasoning_model = raw.get("reasoning_model")
    avail_raw = raw.get("available_models", [])
    available_models = (
        tuple(str(m).strip() for m in avail_raw if isinstance(m, str) and m.strip())
        if isinstance(avail_raw, list)
        else ()
    )
    updated_at = raw.get("updated_at")

    return EffectiveAIConfig(
        source="frontend",
        provider=provider,
        api_keys=keys,
        base_url=base_url,
        fast_model=str(fast_model).strip()
        if isinstance(fast_model, str) and fast_model.strip()
        else None,
        reasoning_model=(
            str(reasoning_model).strip()
            if isinstance(reasoning_model, str) and reasoning_model.strip()
            else None
        ),
        available_models=available_models,
        updated_at=str(updated_at) if isinstance(updated_at, str) and updated_at else None,
    )


def get_effective_ai_config(settings: Settings) -> EffectiveAIConfig:
    """Resolve effective AI configuration: frontend store -> .env -> offline_mode."""
    with _STORE_LOCK:
        frontend_cfg = _read_frontend_file(settings_file_path(settings))
    if frontend_cfg is not None:
        return frontend_cfg

    if settings.llm_provider == "gemini":
        env_keys = tuple(dedupe_keys(settings.resolved_gemini_api_keys))
        if env_keys:
            return EffectiveAIConfig(
                source="env",
                provider="gemini",
                api_keys=env_keys,
                base_url=None,
                fast_model=settings.gemini_fast_model,
                reasoning_model=settings.gemini_reasoning_model,
                available_models=tuple(
                    dict.fromkeys([settings.gemini_fast_model, settings.gemini_reasoning_model])
                ),
                updated_at=None,
            )

    if settings.llm_provider == "openai_compat" and settings.openai_compat_base_url.strip():
        env_key = (
            settings.openai_compat_api_key.get_secret_value().strip()
            if settings.openai_compat_api_key is not None
            else ""
        )
        return EffectiveAIConfig(
            source="env",
            provider="openai_compat",
            api_keys=(env_key,) if env_key else (),
            base_url=settings.openai_compat_base_url.strip().rstrip("/"),
            fast_model=settings.resolved_openai_fast_model,
            reasoning_model=settings.resolved_openai_reasoning_model,
            available_models=tuple(
                dict.fromkeys(
                    [
                        settings.resolved_openai_fast_model,
                        settings.resolved_openai_reasoning_model,
                    ]
                )
            ),
            updated_at=None,
        )

    return EffectiveAIConfig(
        source="none",
        provider="none",
        api_keys=(),
        base_url=None,
        fast_model=None,
        reasoning_model=None,
        available_models=(),
        updated_at=None,
    )


def get_masked_status(settings: Settings) -> AISettingsStatus:
    """Return strictly masked public AI status (zero plaintext secret egress)."""
    cfg = get_effective_ai_config(settings)
    if cfg.source == "frontend":
        status_val: Literal["connected", "offline_mode", "env_configured"] = "connected"
    elif cfg.source == "env":
        status_val = "env_configured"
    else:
        status_val = "offline_mode"

    return AISettingsStatus(
        status=status_val,
        source=cfg.source,
        provider=cfg.provider,
        masked_keys=[mask_api_key(k) for k in cfg.api_keys],
        key_count=len(cfg.api_keys),
        base_url=cfg.base_url,
        fast_model=cfg.fast_model,
        reasoning_model=cfg.reasoning_model,
        available_models=list(cfg.available_models),
        offline_features_ready=True,
        ai_features_ready=(cfg.provider != "none"),
        updated_at=cfg.updated_at,
    )


def save_ai_settings(
    settings: Settings,
    *,
    provider: AISettingsInputProvider,
    api_keys: list[str],
    base_url: str | None = None,
    fast_model: str | None = None,
    reasoning_model: str | None = None,
    available_models: list[str] | None = None,
    keep_existing_keys: bool = False,
) -> AISettingsStatus:
    """Atomically persist runtime AI settings and return masked status."""
    with _STORE_LOCK:
        current = get_effective_ai_config(settings)
        cleaned_keys = dedupe_keys(api_keys)

        if not cleaned_keys and keep_existing_keys and current.provider == provider:
            cleaned_keys = list(current.api_keys)

        if provider == "gemini":
            if not cleaned_keys:
                raise InvalidRequestError(
                    "Provide at least one valid Google Gemini API key.",
                    code="gemini_key_required",
                )
            resolved_base_url: str | None = None
            resolved_fast = (fast_model or "").strip() or settings.gemini_fast_model
            resolved_reasoning = (reasoning_model or "").strip() or resolved_fast
        else:
            raw_base = (base_url or "").strip() or (
                current.base_url if current.provider == "openai_compat" else None
            )
            if not raw_base:
                raise InvalidRequestError(
                    "Enter a valid OpenAI-compatible router Base URL.",
                    code="invalid_base_url",
                )
            resolved_base_url = validate_openai_base_url(raw_base)
            resolved_fast = (fast_model or "").strip() or settings.resolved_openai_fast_model
            resolved_reasoning = (reasoning_model or "").strip() or resolved_fast

        models_pool: list[str] = []
        for candidate in [*(available_models or []), resolved_fast, resolved_reasoning]:
            item = candidate.strip()
            if item and item not in models_pool:
                models_pool.append(item)

        payload = {
            "provider": provider,
            "api_keys": cleaned_keys,
            "base_url": resolved_base_url,
            "fast_model": resolved_fast,
            "reasoning_model": resolved_reasoning,
            "available_models": models_pool,
            "updated_at": utc_now_iso(),
        }

        target = settings_file_path(settings)
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = target.with_name(f".{target.name}.{uuid.uuid4().hex}.tmp")
        try:
            tmp_path.write_text(
                json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
                encoding="utf-8",
                newline="\n",
            )
            if os.name != "nt":
                os.chmod(tmp_path, 0o600)
            atomic_replace(tmp_path, target)
            if os.name != "nt":
                os.chmod(target, 0o600)
            global _SETTINGS_GENERATION
            _SETTINGS_GENERATION += 1
        except Exception:
            tmp_path.unlink(missing_ok=True)
            raise

    return get_masked_status(settings)


def delete_ai_settings(settings: Settings) -> AISettingsStatus:
    """Remove frontend-saved AI settings and fall back to env or offline mode."""
    with _STORE_LOCK:
        target = settings_file_path(settings)
        target.unlink(missing_ok=True)
        global _SETTINGS_GENERATION
        _SETTINGS_GENERATION += 1
    return get_masked_status(settings)
