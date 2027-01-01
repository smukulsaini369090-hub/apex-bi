"""APEX BI FastAPI application entrypoint (Phase 0 foundation)."""

from __future__ import annotations

import logging
import time
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict

from ai.settings_store import get_effective_ai_config
from api.v1.chat import router as chat_router
from api.v1.dashboard import router as dashboard_router
from api.v1.exports import router as exports_router
from api.v1.predictive import router as predictive_router
from api.v1.query import router as query_router
from api.v1.settings import router as settings_router
from api.v1.workspaces import router as workspaces_router
from core.config import Settings, get_settings
from core.logging import configure_logging
from core.public_mode import (
    BYOK_GEMINI_HEADER,
    SESSION_HEADER,
    SlidingWindowLimiter,
    client_rate_key,
    evict_expired_sessions,
)
from engine.errors import ApexError

APP_VERSION = "0.1.0"
logger = logging.getLogger("apex_bi.api")


class HealthResponse(BaseModel):
    """Strict health payload mirrored in @apex-bi/contracts."""

    model_config = ConfigDict(extra="forbid", strict=True)

    status: Literal["ok", "degraded"]
    service: str
    version: str
    environment: Literal["development", "test", "production"]
    llm_provider: Literal["gemini", "openai_compat", "disabled"]
    workspace_root_writable: bool
    timestamp: str


def _is_directory_writable(directory: Path) -> bool:
    """Verify local workspace storage is writable without leaving leftover files."""
    try:
        directory.mkdir(parents=True, exist_ok=True)
        probe = directory / f".apex_write_probe_{uuid.uuid4().hex}"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink(missing_ok=True)
        return True
    except OSError:
        return False


def create_app(settings: Settings | None = None) -> FastAPI:
    """Construct the FastAPI application with explicit runtime settings."""
    cfg = settings or get_settings()
    configure_logging(cfg.apex_log_level)

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        cfg.resolved_workspace_root.mkdir(parents=True, exist_ok=True)
        if cfg.apex_public_mode:
            evict_expired_sessions(cfg.resolved_workspace_root, cfg.apex_public_session_ttl_hours)
        logger.info(
            "apex_bi_api_started",
            extra={
                "fields": {
                    "version": APP_VERSION,
                    "env": cfg.apex_env,
                    "public_mode": cfg.apex_public_mode,
                    "llm_provider": cfg.llm_provider,
                    "workspace_root": str(cfg.resolved_workspace_root),
                }
            },
        )
        yield
        logger.info("apex_bi_api_stopped")

    application = FastAPI(
        title="APEX BI API",
        version=APP_VERSION,
        description="Deterministic, local-first AI Analytics & Business Intelligence API",
        lifespan=lifespan,
    )
    application.state.settings = cfg
    limiter = SlidingWindowLimiter()

    application.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.cors_origins_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=[
            "Content-Type",
            "Authorization",
            "X-Request-ID",
            "Idempotency-Key",
            SESSION_HEADER,
            BYOK_GEMINI_HEADER,
        ],
        expose_headers=["X-Request-ID", "Content-Disposition", "X-Apex-Public-Mode"],
    )

    @application.middleware("http")
    async def structured_request_logger(
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        request_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex
        start = time.perf_counter()

        if cfg.apex_public_mode and request.method != "OPTIONS" and request.url.path != "/health":
            rkey = client_rate_key(request)
            path = request.url.path
            if path.endswith("/dashboard/generate") or path.endswith("/chat"):
                bucket, limit = f"ai:{rkey}", cfg.apex_public_ai_per_min
            elif path.endswith("/workspaces/upload") or "/workspaces/samples/" in path:
                bucket, limit = f"up:{rkey}", cfg.apex_public_upload_per_min
            else:
                bucket, limit = f"gen:{rkey}", cfg.apex_public_rate_per_min
            allowed, retry_after = limiter.allow(bucket, limit=limit)
            if not allowed:
                return JSONResponse(
                    status_code=429,
                    content={
                        "error": {
                            "code": "rate_limited",
                            "message": "Rate limit exceeded. Please wait briefly and retry.",
                            "request_id": request_id,
                        }
                    },
                    headers={
                        "X-Request-ID": request_id,
                        "Retry-After": str(retry_after),
                        "X-Apex-Public-Mode": "true",
                    },
                )

        try:
            response = await call_next(request)
        except Exception:
            elapsed_ms = round((time.perf_counter() - start) * 1000.0, 2)
            logger.exception(
                "http_request_failed",
                extra={
                    "request_id": request_id,
                    "fields": {
                        "method": request.method,
                        "path": request.url.path,
                        "duration_ms": elapsed_ms,
                    },
                },
            )
            return JSONResponse(
                status_code=500,
                content={
                    "error": {
                        "code": "internal_server_error",
                        "message": "An unexpected internal error occurred.",
                        "request_id": request_id,
                    }
                },
                headers={"X-Request-ID": request_id},
            )

        elapsed_ms = round((time.perf_counter() - start) * 1000.0, 2)
        response.headers["X-Request-ID"] = request_id
        response.headers["X-Apex-Public-Mode"] = "true" if cfg.apex_public_mode else "false"
        logger.info(
            "http_request_completed",
            extra={
                "request_id": request_id,
                "fields": {
                    "method": request.method,
                    "path": request.url.path,
                    "status_code": response.status_code,
                    "duration_ms": elapsed_ms,
                },
            },
        )
        return response

    @application.exception_handler(ApexError)
    async def apex_error_handler(request: Request, exc: ApexError) -> JSONResponse:
        request_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "error": {
                    "code": exc.code,
                    "message": exc.message,
                    "request_id": request_id,
                }
            },
            headers={"X-Request-ID": request_id},
        )

    @application.get("/health", response_model=HealthResponse, tags=["system"])
    async def health_check() -> HealthResponse:
        writable = _is_directory_writable(cfg.resolved_workspace_root)
        effective_ai = get_effective_ai_config(cfg)
        provider_label: Literal["gemini", "openai_compat", "disabled"] = (
            "disabled" if effective_ai.provider == "none" else effective_ai.provider
        )
        return HealthResponse(
            status="ok" if writable else "degraded",
            service="apex-bi-api",
            version=APP_VERSION,
            environment=cfg.apex_env,
            llm_provider=provider_label,
            workspace_root_writable=writable,
            timestamp=datetime.now(UTC).isoformat().replace("+00:00", "Z"),
        )

    application.include_router(workspaces_router)
    application.include_router(query_router)
    application.include_router(dashboard_router)
    application.include_router(chat_router)
    application.include_router(predictive_router)
    application.include_router(exports_router)
    application.include_router(settings_router)

    return application


app = create_app()
