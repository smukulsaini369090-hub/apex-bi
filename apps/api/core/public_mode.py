"""Public multi-user session isolation, ephemeral BYOK keys & rate limiting."""

from __future__ import annotations

import logging
import re
import shutil
import threading
import time
from collections import deque
from pathlib import Path

from fastapi import Request

from ai.provider import GeminiProvider, LLMProvider
from core.config import Settings
from engine.errors import ApexError, InvalidRequestError

logger = logging.getLogger("apex_bi.public_mode")

SESSION_HEADER = "X-Apex-Session"
BYOK_GEMINI_HEADER = "X-Apex-Gemini-Key"
_SESSION_ID_RE = re.compile(r"^[A-Za-z0-9_-]{16,64}$")


class RateLimitExceededError(ApexError):
    """Structured HTTP 429 error raised by sliding-window limiter in public mode."""

    def __init__(
        self, message: str = "Rate limit exceeded. Please wait briefly and retry."
    ) -> None:
        super().__init__(message, code="rate_limited", status_code=429)


class PublicModeForbiddenError(ApexError):
    """Structured HTTP 403 error blocking server-wide mutation in public mode."""

    def __init__(self, message: str) -> None:
        super().__init__(message, code="public_mode_disabled", status_code=403)


class SlidingWindowLimiter:
    """Thread-safe in-memory sliding-window limiter for public multi-user deployments."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._buckets: dict[str, deque[float]] = {}

    def allow(self, key: str, *, limit: int, window_sec: float = 60.0) -> tuple[bool, int]:
        now = time.monotonic()
        cutoff = now - window_sec
        with self._lock:
            dq = self._buckets.get(key)
            if dq is None:
                dq = deque()
                self._buckets[key] = dq
            while dq and dq[0] <= cutoff:
                dq.popleft()
            if len(dq) >= limit:
                retry_after = max(1, int(window_sec - (now - dq[0])) + 1)
                return False, retry_after
            dq.append(now)
            # Bound dictionary growth softly on long-running public demos.
            if len(self._buckets) > 4096:
                stale_keys = [k for k, v in self._buckets.items() if not v or v[-1] <= cutoff]
                for sk in stale_keys[:1024]:
                    self._buckets.pop(sk, None)
            return True, 0


def extract_session_id(request: Request) -> str | None:
    raw = (request.headers.get(SESSION_HEADER) or "").strip()
    if not raw:
        return None
    if not _SESSION_ID_RE.fullmatch(raw):
        raise InvalidRequestError(
            "Invalid X-Apex-Session header format.",
            code="invalid_session_id",
        )
    return raw


def resolve_workspace_root(request: Request, cfg: Settings) -> Path:
    """Return isolated per-visitor root in public mode, or shared local root in desktop mode."""
    base = cfg.resolved_workspace_root
    if not cfg.apex_public_mode:
        return base

    session_id = extract_session_id(request)
    if session_id is None:
        raise InvalidRequestError(
            "Missing X-Apex-Session header required in public multi-user mode.",
            code="missing_session_id",
        )
    sessions_dir = (base / "sessions").resolve()
    scoped = (sessions_dir / session_id).resolve()
    if not scoped.is_relative_to(sessions_dir):
        raise InvalidRequestError(
            "Session path escaped workspace root.",
            code="invalid_session_id",
        )
    scoped.mkdir(parents=True, exist_ok=True)
    return scoped


def resolve_effective_upload_limit_mb(cfg: Settings) -> int:
    if cfg.apex_public_mode:
        return min(cfg.apex_max_upload_mb, cfg.apex_public_max_upload_mb)
    return cfg.apex_max_upload_mb


def resolve_byok_gemini_provider(request: Request, cfg: Settings) -> LLMProvider | None:
    """Build ephemeral per-request GeminiProvider from visitor header (never persisted/logged)."""
    if not cfg.apex_public_mode:
        return None
    raw_key = (request.headers.get(BYOK_GEMINI_HEADER) or "").strip()
    if not raw_key:
        return None
    if len(raw_key) < 16 or len(raw_key) > 256 or any(ch.isspace() for ch in raw_key):
        raise InvalidRequestError(
            "Provided X-Apex-Gemini-Key header is malformed.",
            code="invalid_api_key_header",
        )
    return GeminiProvider(
        api_key=raw_key,
        fast_model=cfg.gemini_fast_model,
        reasoning_model=cfg.gemini_reasoning_model,
        timeout_sec=cfg.llm_timeout_sec,
        max_retries=cfg.llm_max_retries,
    )


def client_rate_key(request: Request) -> str:
    raw_session = (request.headers.get(SESSION_HEADER) or "").strip()
    if raw_session and _SESSION_ID_RE.fullmatch(raw_session):
        return f"sess:{raw_session}"
    forwarded = (request.headers.get("X-Forwarded-For") or "").split(",")[0].strip()
    ip = forwarded or (request.client.host if request.client else "unknown")
    return f"ip:{ip}"


def evict_expired_sessions(base_root: Path, ttl_hours: int) -> int:
    """Remove idle session folders older than ttl_hours (best-effort, never raises)."""
    sessions_dir = base_root / "sessions"
    if not sessions_dir.is_dir():
        return 0
    cutoff = time.time() - (ttl_hours * 3600)
    removed = 0
    for child in list(sessions_dir.iterdir()):
        if not child.is_dir():
            continue
        try:
            if child.stat().st_mtime < cutoff:
                shutil.rmtree(child, ignore_errors=True)
                removed += 1
        except OSError:
            continue
    if removed:
        logger.info("public_sessions_evicted", extra={"fields": {"count": removed}})
    return removed
