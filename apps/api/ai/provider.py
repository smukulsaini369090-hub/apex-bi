"""Resilient dual-provider LLM abstraction (google-genai v3 SDK + OpenAI-compatible HTTP)."""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import re
import secrets
import threading
import time
from collections.abc import AsyncIterator
from typing import Literal, Protocol, TypeVar

import httpx
from google import genai
from google.genai import errors as genai_errors
from google.genai import types as genai_types
from pydantic import BaseModel, ValidationError

from ai.settings_store import get_effective_ai_config, get_settings_generation
from core.config import Settings
from core.logging import redact_text
from engine.errors import LLMNotConfiguredError, LLMProviderError

logger = logging.getLogger("apex_bi.ai.provider")

ModelTier = Literal["fast", "reasoning"]
TModel = TypeVar("TModel", bound=BaseModel)

_TRANSIENT_HTTP_CODES = frozenset({429, 500, 502, 503, 504})
_MODEL_FALLBACK_HTTP_CODES = frozenset({404, 408, 500, 502, 503, 504})
_KEY_ROTATION_HTTP_CODES = frozenset({401, 403, 429})
_RATE_LIMIT_COOLDOWN_SEC = 50.0
_UNSUPPORTED_SCHEMA_KEYS = frozenset(
    {
        "$schema",
        "$id",
        "$defs",
        "definitions",
        "title",
        "description",
        "default",
        "additionalProperties",
        "examples",
        "minLength",
        "maxLength",
        "minimum",
        "maximum",
        "exclusiveMinimum",
        "exclusiveMaximum",
        "minItems",
        "maxItems",
        "pattern",
    }
)
_FENCE_RE = re.compile(r"```(?:json)?\s*([\s\S]*?)```", re.IGNORECASE)


def _key_fingerprint(raw_key: str) -> str:
    """Return non-reversible SHA-256 fingerprint for circuit-breaker state (never raw key)."""
    return hashlib.sha256(raw_key.encode("utf-8")).hexdigest()[:16]


class _GeminiCircuitBreaker:
    """Process-scoped key health tracker reset cleanly on settings hot-reload."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._generation = -1
        self._permanent_dead: set[str] = set()
        self._cooldown_until: dict[str, float] = {}

    def _sync_generation(self) -> None:
        gen = get_settings_generation()
        if gen != self._generation:
            self._generation = gen
            self._permanent_dead.clear()
            self._cooldown_until.clear()

    def reset(self) -> None:
        with self._lock:
            self._permanent_dead.clear()
            self._cooldown_until.clear()
            self._generation = get_settings_generation()

    def mark_dead(self, fingerprint: str) -> None:
        with self._lock:
            self._sync_generation()
            self._permanent_dead.add(fingerprint)
            self._cooldown_until.pop(fingerprint, None)

    def mark_rate_limited(
        self, fingerprint: str, cooldown_sec: float = _RATE_LIMIT_COOLDOWN_SEC
    ) -> None:
        with self._lock:
            self._sync_generation()
            self._cooldown_until[fingerprint] = time.monotonic() + max(1.0, cooldown_sec)

    def is_dead(self, fingerprint: str) -> bool:
        with self._lock:
            self._sync_generation()
            return fingerprint in self._permanent_dead

    def is_cooling_down(self, fingerprint: str) -> bool:
        with self._lock:
            self._sync_generation()
            until = self._cooldown_until.get(fingerprint, 0.0)
            if until <= time.monotonic():
                self._cooldown_until.pop(fingerprint, None)
                return False
            return True

    def pick_healthy_order(self, fingerprints: list[str], start_idx: int) -> list[int]:
        """Return candidate client indices: healthy first, then cooling-down, skipping dead."""
        with self._lock:
            self._sync_generation()
            now = time.monotonic()
            healthy: list[int] = []
            cooling: list[int] = []
            n = len(fingerprints)
            for offset in range(n):
                idx = (start_idx + offset) % n
                fp = fingerprints[idx]
                if fp in self._permanent_dead:
                    continue
                until = self._cooldown_until.get(fp, 0.0)
                if until > now:
                    cooling.append(idx)
                else:
                    self._cooldown_until.pop(fp, None)
                    healthy.append(idx)
            if healthy:
                return healthy + cooling
            if cooling:
                return cooling
            # If every key was flagged dead, return empty list so caller fails fast cleanly.
            return []


_GEMINI_BREAKER = _GeminiCircuitBreaker()


def reset_gemini_circuit_breaker() -> None:
    """Explicitly clear Gemini key breaker state (used by tests & settings resets)."""
    _GEMINI_BREAKER.reset()


def sanitize_json_schema_for_gemini(schema: dict[str, object]) -> dict[str, object]:
    """Dereference $defs/$ref and strip JSON Schema keywords rejected by Gemini."""
    defs_raw = schema.get("$defs")
    defs = defs_raw if isinstance(defs_raw, dict) else {}

    def _clean(node: object, depth: int = 0) -> object:
        if depth > 12:
            return {"type": "object"}
        if isinstance(node, list):
            return [_clean(item, depth + 1) for item in node]
        if not isinstance(node, dict):
            return node

        ref = node.get("$ref")
        if isinstance(ref, str) and ref.startswith("#/$defs/"):
            target_name = ref.removeprefix("#/$defs/")
            target = defs.get(target_name)
            if isinstance(target, dict):
                merged = dict(target)
                for k, v in node.items():
                    if k != "$ref":
                        merged[k] = v
                return _clean(merged, depth + 1)

        any_of = node.get("anyOf")
        if isinstance(any_of, list):
            non_null = [
                opt for opt in any_of if not (isinstance(opt, dict) and opt.get("type") == "null")
            ]
            has_null = len(non_null) < len(any_of)
            if len(non_null) == 1:
                cleaned_single = _clean(non_null[0], depth + 1)
                if isinstance(cleaned_single, dict):
                    if has_null:
                        cleaned_single["nullable"] = True
                    return cleaned_single
            return {"anyOf": [_clean(opt, depth + 1) for opt in any_of]}

        out: dict[str, object] = {}
        for k, v in node.items():
            if k in _UNSUPPORTED_SCHEMA_KEYS:
                continue
            if k == "properties" and isinstance(v, dict):
                out[k] = {str(pk): _clean(pv, depth + 1) for pk, pv in v.items()}
            elif k == "items":
                out[k] = _clean(v, depth + 1)
            else:
                out[k] = _clean(v, depth + 1)
        return out

    result = _clean(schema)
    return result if isinstance(result, dict) else {"type": "object"}


def _is_permanent_invalid_key(status: int | None, exc: Exception) -> bool:
    if status in (401, 403):
        return True
    if status == 400:
        low = str(exc).lower()
        return "api key not valid" in low or "api_key_invalid" in low
    return False


def _should_rotate_gemini_key(status: int | None, exc: Exception) -> bool:
    if status in _KEY_ROTATION_HTTP_CODES:
        return True
    return _is_permanent_invalid_key(status, exc)


def _short_gemini_error_message(exc: Exception) -> str:
    raw = str(getattr(exc, "message", None) or exc).strip().replace("\n", " ")
    cleaned = redact_text(raw)
    if len(cleaned) > 180:
        cleaned = cleaned[:177] + "..."
    return cleaned


class LLMProvider(Protocol):
    """Interchangeable provider interface decoupling AI agents from vendor SDKs."""

    provider_name: str

    def model_for_tier(self, tier: ModelTier) -> str: ...

    async def generate_structured(
        self,
        *,
        tier: ModelTier,
        system_prompt: str,
        user_prompt: str,
        response_model: type[TModel],
        temperature: float = 0.1,
    ) -> TModel: ...

    def stream_text(
        self,
        *,
        tier: ModelTier,
        system_prompt: str,
        user_prompt: str,
        temperature: float = 0.2,
    ) -> AsyncIterator[str]: ...


def extract_json_object(raw_text: str) -> str:
    """Safely extract the outermost JSON object from raw or fenced LLM text."""
    stripped = raw_text.strip()
    if stripped.startswith("{") and stripped.endswith("}"):
        return stripped

    fence_match = _FENCE_RE.search(stripped)
    if fence_match:
        candidate = fence_match.group(1).strip()
        if candidate.startswith("{"):
            return candidate

    start = stripped.find("{")
    if start == -1:
        raise ValueError("No JSON object opening brace found in LLM response.")

    depth = 0
    in_string = False
    escape = False
    for idx in range(start, len(stripped)):
        ch = stripped[idx]
        if in_string:
            if escape:
                escape = False
            elif ch == "\\":
                escape = True
            elif ch == '"':
                in_string = False
            continue
        if ch == '"':
            in_string = True
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return stripped[start : idx + 1]

    raise ValueError("Unbalanced JSON braces in LLM response.")


def parse_structured_response[T: BaseModel](raw_text: str, response_model: type[T]) -> T:
    """Validate raw LLM text against a Pydantic v2 model with fenced-JSON recovery."""
    try:
        return response_model.model_validate_json(raw_text.strip())
    except ValidationError:
        pass
    except ValueError:
        pass

    extracted = extract_json_object(raw_text)
    payload = json.loads(extracted)
    return response_model.model_validate(payload)


def _backoff_seconds(attempt: int, retry_after_header: str | None = None) -> float:
    if retry_after_header:
        try:
            header_wait = float(retry_after_header.strip())
            if 0.0 < header_wait <= 10.0:
                return header_wait
        except ValueError:
            pass
    base = min(6.0, 0.35 * (2**attempt))
    jitter = 0.05 + (secrets.randbelow(300) / 1000.0)
    return base + jitter


class GeminiProvider:
    """Primary provider using the official google-genai v3.x Python SDK."""

    provider_name = "gemini"

    def __init__(
        self,
        *,
        api_key: str,
        api_keys: list[str] | None = None,
        fast_model: str,
        reasoning_model: str,
        timeout_sec: int = 45,
        max_retries: int = 3,
    ) -> None:
        pool: list[str] = []
        for candidate in [api_key, *(api_keys or [])]:
            cleaned = candidate.strip()
            if cleaned and cleaned not in pool:
                pool.append(cleaned)
        if not pool:
            raise ValueError("At least one Gemini API key is required.")
        self._fast_model = fast_model
        self._reasoning_model = reasoning_model
        self._max_retries = max_retries
        self._timeout_ms = timeout_sec * 1000
        self._clients = [
            genai.Client(
                api_key=key,
                http_options=genai_types.HttpOptions(timeout=self._timeout_ms),
            )
            for key in pool
        ]
        self._key_fps = [_key_fingerprint(key) for key in pool]
        self._active_idx = 0

    def _rotate_client(self) -> bool:
        if len(self._clients) <= 1:
            return False
        order = _GEMINI_BREAKER.pick_healthy_order(
            self._key_fps,
            (self._active_idx + 1) % len(self._clients),
        )
        if not order:
            return False
        next_idx = order[0]
        if next_idx == self._active_idx:
            return False
        self._active_idx = next_idx
        return True

    def model_for_tier(self, tier: ModelTier) -> str:
        return self._fast_model if tier == "fast" else self._reasoning_model

    async def _generate_structured_for_model(
        self,
        *,
        model_name: str,
        system_prompt: str,
        user_prompt: str,
        response_model: type[TModel],
        temperature: float,
    ) -> TModel:
        raw_schema = response_model.model_json_schema()
        clean_schema = sanitize_json_schema_for_gemini(raw_schema)
        modes = ("json_schema", "json_object", "plain")
        last_err: Exception | None = None
        last_status: int | None = None

        for mode in modes:
            config = genai_types.GenerateContentConfig(
                system_instruction=system_prompt,
                temperature=temperature,
            )
            if mode == "json_schema":
                config.response_mime_type = "application/json"
                config.response_json_schema = clean_schema
            elif mode == "json_object":
                config.response_mime_type = "application/json"

            prompt_text = user_prompt
            if mode != "json_schema":
                prompt_text = (
                    f"{user_prompt}\n\nRespond ONLY with a valid JSON object matching this "
                    f"JSON Schema:\n{json.dumps(clean_schema)}"
                )

            order = _GEMINI_BREAKER.pick_healthy_order(self._key_fps, self._active_idx)
            if not order:
                raise LLMProviderError(
                    "All configured Gemini API keys were rejected as invalid. "
                    "Open AI Settings to add a valid key."
                )
            self._active_idx = order[0]
            max_key_hops = max(0, len(order) - 1)
            key_hops = 0

            for attempt in range(self._max_retries + max_key_hops + 1):
                client = self._clients[self._active_idx]
                fp = self._key_fps[self._active_idx]
                try:
                    response = await client.aio.models.generate_content(
                        model=model_name,
                        contents=prompt_text,
                        config=config,
                    )
                    text = response.text or ""
                    if not text.strip():
                        raise ValueError("Gemini returned an empty text payload.")
                    return parse_structured_response(text, response_model)
                except genai_errors.APIError as exc:
                    status = getattr(exc, "code", None)
                    last_err = exc
                    last_status = status
                    if _is_permanent_invalid_key(status, exc):
                        _GEMINI_BREAKER.mark_dead(fp)
                    elif status == 429:
                        _GEMINI_BREAKER.mark_rate_limited(fp)

                    if (
                        _should_rotate_gemini_key(status, exc)
                        and key_hops < max_key_hops
                        and self._rotate_client()
                    ):
                        key_hops += 1
                        logger.warning(
                            "gemini_key_rotated",
                            extra={
                                "fields": {
                                    "status": status,
                                    "key_slot": self._active_idx + 1,
                                    "pool_size": len(self._clients),
                                    "model": model_name,
                                }
                            },
                        )
                        continue
                    if status in _TRANSIENT_HTTP_CODES and attempt < self._max_retries:
                        wait_s = _backoff_seconds(attempt)
                        logger.warning(
                            "gemini_transient_retry",
                            extra={
                                "fields": {
                                    "status": status,
                                    "attempt": attempt + 1,
                                    "model": model_name,
                                }
                            },
                        )
                        await asyncio.sleep(wait_s)
                        continue
                    if (
                        status == 400
                        and mode in ("json_schema", "json_object")
                        and not _is_permanent_invalid_key(status, exc)
                    ):
                        # Schema-related HTTP 400: downgrade cleanly to looser JSON prompt mode.
                        logger.warning(
                            "gemini_schema_mode_downgrade",
                            extra={"fields": {"mode": mode, "model": model_name}},
                        )
                        break
                    detail = _short_gemini_error_message(exc)
                    raise LLMProviderError(
                        f"Gemini request failed (status={status}): {detail}"
                        if detail
                        else f"Gemini request failed (status={status})."
                    ) from exc
                except (ValueError, json.JSONDecodeError, ValidationError) as exc:
                    last_err = exc
                    logger.warning(
                        "gemini_structured_parse_fallback",
                        extra={"fields": {"mode": mode, "attempt": attempt + 1}},
                    )
                    break
                except (httpx.TimeoutException, httpx.TransportError, TimeoutError) as exc:
                    last_err = exc
                    last_status = 408
                    if attempt < self._max_retries:
                        await asyncio.sleep(_backoff_seconds(attempt))
                        continue
                    raise LLMProviderError("Gemini request timed out.") from exc

        detail = _short_gemini_error_message(last_err) if last_err else ""
        suffix = f" (status={last_status})" if last_status is not None else ""
        raise LLMProviderError(
            redact_text(f"Gemini failed to produce valid structured output{suffix}: {detail}")
        )

    async def generate_structured(
        self,
        *,
        tier: ModelTier,
        system_prompt: str,
        user_prompt: str,
        response_model: type[TModel],
        temperature: float = 0.1,
    ) -> TModel:
        primary_model = self.model_for_tier(tier)
        try:
            return await self._generate_structured_for_model(
                model_name=primary_model,
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                response_model=response_model,
                temperature=temperature,
            )
        except LLMProviderError as exc:
            if tier == "reasoning" and self._fast_model != primary_model:
                low = exc.message.lower()
                recoverable = any(
                    marker in low
                    for marker in (
                        "status=503",
                        "status=504",
                        "status=500",
                        "status=502",
                        "status=404",
                        "timed out",
                    )
                )
                if recoverable:
                    logger.warning(
                        "gemini_model_fallback",
                        extra={
                            "fields": {
                                "from_model": primary_model,
                                "to_model": self._fast_model,
                            }
                        },
                    )
                    return await self._generate_structured_for_model(
                        model_name=self._fast_model,
                        system_prompt=system_prompt,
                        user_prompt=user_prompt,
                        response_model=response_model,
                        temperature=temperature,
                    )
            raise

    async def stream_text(
        self,
        *,
        tier: ModelTier,
        system_prompt: str,
        user_prompt: str,
        temperature: float = 0.2,
    ) -> AsyncIterator[str]:
        model_name = self.model_for_tier(tier)
        config = genai_types.GenerateContentConfig(
            system_instruction=system_prompt,
            temperature=temperature,
        )
        order = _GEMINI_BREAKER.pick_healthy_order(self._key_fps, self._active_idx)
        if not order:
            raise LLMProviderError(
                "All configured Gemini API keys were rejected as invalid. "
                "Open AI Settings to add a valid key."
            )
        self._active_idx = order[0]
        max_hops = max(0, len(order) - 1)
        for hop in range(max_hops + 1):
            client = self._clients[self._active_idx]
            fp = self._key_fps[self._active_idx]
            try:
                stream = await client.aio.models.generate_content_stream(
                    model=model_name,
                    contents=user_prompt,
                    config=config,
                )
                async for chunk in stream:
                    if chunk.text:
                        yield chunk.text
                return
            except genai_errors.APIError as exc:
                status = getattr(exc, "code", None)
                if _is_permanent_invalid_key(status, exc):
                    _GEMINI_BREAKER.mark_dead(fp)
                elif status == 429:
                    _GEMINI_BREAKER.mark_rate_limited(fp)
                if (
                    _should_rotate_gemini_key(status, exc)
                    and hop < max_hops
                    and self._rotate_client()
                ):
                    logger.warning(
                        "gemini_key_rotated",
                        extra={
                            "fields": {
                                "status": status,
                                "key_slot": self._active_idx + 1,
                                "pool_size": len(self._clients),
                            }
                        },
                    )
                    continue
                raise LLMProviderError(f"Gemini streaming failed (status={status}).") from exc


class OpenAICompatProvider:
    """Secondary pluggable HTTP adapter for OpenAI-compatible routers or local LLMs."""

    provider_name = "openai_compat"

    def __init__(
        self,
        *,
        base_url: str,
        api_key: str | None,
        fast_model: str,
        reasoning_model: str,
        timeout_sec: int = 45,
        max_retries: int = 3,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._endpoint = base_url.rstrip("/") + "/chat/completions"
        self._api_key = api_key
        self._fast_model = fast_model
        self._reasoning_model = reasoning_model
        self._timeout_sec = timeout_sec
        self._max_retries = max_retries
        self._transport = transport

    def model_for_tier(self, tier: ModelTier) -> str:
        return self._fast_model if tier == "fast" else self._reasoning_model

    def _headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json", "Accept": "application/json"}
        if self._api_key:
            headers["Authorization"] = f"Bearer {self._api_key}"
        return headers

    async def generate_structured(
        self,
        *,
        tier: ModelTier,
        system_prompt: str,
        user_prompt: str,
        response_model: type[TModel],
        temperature: float = 0.1,
    ) -> TModel:
        model_name = self.model_for_tier(tier)
        schema_dict = response_model.model_json_schema()
        modes = ("json_schema", "json_object", "plain")
        last_err: Exception | None = None

        async with httpx.AsyncClient(
            timeout=self._timeout_sec,
            transport=self._transport,
        ) as client:
            for mode in modes:
                prompt_text = user_prompt
                if mode != "json_schema":
                    prompt_text = (
                        f"{user_prompt}\n\nRespond ONLY with a valid JSON object matching "
                        f"this JSON Schema:\n{json.dumps(schema_dict)}"
                    )

                body: dict[str, object] = {
                    "model": model_name,
                    "temperature": temperature,
                    "messages": [
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": prompt_text},
                    ],
                }
                if mode == "json_schema":
                    body["response_format"] = {
                        "type": "json_schema",
                        "json_schema": {
                            "name": response_model.__name__,
                            "schema": schema_dict,
                        },
                    }
                elif mode == "json_object":
                    body["response_format"] = {"type": "json_object"}

                for attempt in range(self._max_retries + 1):
                    try:
                        resp = await client.post(
                            self._endpoint,
                            headers=self._headers(),
                            json=body,
                        )
                    except (httpx.TimeoutException, httpx.TransportError) as exc:
                        last_err = exc
                        if attempt < self._max_retries:
                            await asyncio.sleep(_backoff_seconds(attempt))
                            continue
                        raise LLMProviderError(
                            "OpenAI-compatible endpoint timed out or failed."
                        ) from exc

                    if resp.status_code in _TRANSIENT_HTTP_CODES:
                        last_err = LLMProviderError(f"OpenAI-compatible HTTP {resp.status_code}.")
                        if attempt < self._max_retries:
                            retry_after = resp.headers.get("Retry-After")
                            logger.warning(
                                "openai_compat_transient_retry",
                                extra={
                                    "fields": {
                                        "status": resp.status_code,
                                        "attempt": attempt + 1,
                                    }
                                },
                            )
                            await asyncio.sleep(_backoff_seconds(attempt, retry_after))
                            continue
                        raise last_err

                    if resp.status_code == 400 and mode in ("json_schema", "json_object"):
                        # Downgrade response_format cleanly for routers lacking strict schema mode.
                        break

                    if resp.status_code >= 400:
                        raise LLMProviderError(
                            f"OpenAI-compatible endpoint returned HTTP {resp.status_code}."
                        )

                    try:
                        data = resp.json()
                        content = str(data["choices"][0]["message"]["content"])
                        return parse_structured_response(content, response_model)
                    except (KeyError, IndexError, TypeError, ValueError, ValidationError) as exc:
                        last_err = exc
                        logger.warning(
                            "openai_compat_parse_fallback",
                            extra={"fields": {"mode": mode}},
                        )
                        break

        raise LLMProviderError(
            redact_text(f"OpenAI-compatible provider failed structured parsing: {last_err}")
        )

    async def stream_text(
        self,
        *,
        tier: ModelTier,
        system_prompt: str,
        user_prompt: str,
        temperature: float = 0.2,
    ) -> AsyncIterator[str]:
        model_name = self.model_for_tier(tier)
        body = {
            "model": model_name,
            "temperature": temperature,
            "stream": True,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        async with (
            httpx.AsyncClient(timeout=self._timeout_sec, transport=self._transport) as client,
            client.stream("POST", self._endpoint, headers=self._headers(), json=body) as resp,
        ):
            if resp.status_code >= 400:
                raise LLMProviderError(
                    f"OpenAI-compatible streaming failed with HTTP {resp.status_code}."
                )
            async for line in resp.aiter_lines():
                if not line.startswith("data:"):
                    continue
                raw = line[5:].strip()
                if not raw or raw == "[DONE]":
                    break
                try:
                    evt = json.loads(raw)
                    delta = evt["choices"][0].get("delta", {}).get("content")
                    if isinstance(delta, str) and delta:
                        yield delta
                except (KeyError, IndexError, ValueError):
                    continue


def build_llm_provider(settings: Settings) -> LLMProvider:
    """Instantiate the configured LLM provider without exposing secret credentials."""
    if settings.llm_provider == "disabled":
        raise LLMNotConfiguredError(
            "AI orchestration is disabled (LLM_PROVIDER=disabled).",
            code="llm_disabled",
        )

    if settings.llm_provider == "gemini":
        key_pool = settings.resolved_gemini_api_keys
        if not key_pool:
            raise LLMNotConfiguredError(
                "GEMINI_API_KEY is not configured. Set GEMINI_API_KEY or GEMINI_API_KEYS "
                "or switch LLM_PROVIDER=openai_compat.",
                code="gemini_key_missing",
            )
        return GeminiProvider(
            api_key=key_pool[0],
            api_keys=key_pool[1:],
            fast_model=settings.gemini_fast_model,
            reasoning_model=settings.gemini_reasoning_model,
            timeout_sec=settings.llm_timeout_sec,
            max_retries=settings.llm_max_retries,
        )

    api_key = (
        settings.openai_compat_api_key.get_secret_value().strip()
        if settings.openai_compat_api_key is not None
        else None
    )
    return OpenAICompatProvider(
        base_url=settings.openai_compat_base_url,
        api_key=api_key or None,
        fast_model=settings.resolved_openai_fast_model,
        reasoning_model=settings.resolved_openai_reasoning_model,
        timeout_sec=settings.llm_timeout_sec,
        max_retries=settings.llm_max_retries,
    )


def get_llm_provider(settings: Settings) -> LLMProvider:
    """Resolve the active runtime LLM provider dynamically (zero restart after save)."""
    effective = get_effective_ai_config(settings)
    if effective.provider == "none":
        error_code = "llm_disabled" if settings.llm_provider == "disabled" else "llm_not_configured"
        raise LLMNotConfiguredError(
            "Connect an AI provider in Settings to run Ask AI or build an automatic dashboard.",
            code=error_code,
        )

    if effective.provider == "gemini":
        if not effective.api_keys:
            raise LLMNotConfiguredError(
                "No Gemini API key is configured. Open AI Settings to add a key.",
                code="gemini_key_missing",
            )
        fast_model = effective.fast_model or settings.gemini_fast_model
        reasoning_model = effective.reasoning_model or fast_model
        return GeminiProvider(
            api_key=effective.api_keys[0],
            api_keys=list(effective.api_keys[1:]),
            fast_model=fast_model,
            reasoning_model=reasoning_model,
            timeout_sec=settings.llm_timeout_sec,
            max_retries=settings.llm_max_retries,
        )

    if not effective.base_url:
        raise LLMNotConfiguredError(
            "No OpenAI-compatible Base URL is configured. Open AI Settings to connect a router.",
            code="openai_base_url_missing",
        )
    fast_model = effective.fast_model or settings.resolved_openai_fast_model
    reasoning_model = effective.reasoning_model or fast_model
    return OpenAICompatProvider(
        base_url=effective.base_url,
        api_key=effective.api_keys[0] if effective.api_keys else None,
        fast_model=fast_model,
        reasoning_model=reasoning_model,
        timeout_sec=settings.llm_timeout_sec,
        max_retries=settings.llm_max_retries,
    )
