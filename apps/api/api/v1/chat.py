"""Phase 5 Chat Copilot & Pin-to-Dashboard API endpoints."""

from __future__ import annotations

import asyncio
import json
import uuid
from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import APIRouter, Query, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field

from ai.copilot import ChartContext, stream_copilot_turn
from ai.provider import LLMProvider, get_llm_provider
from contracts.models import ChartSpec, ChatTurn, GlobalFilter
from core.config import Settings
from core.public_mode import resolve_byok_gemini_provider, resolve_workspace_root
from engine.errors import WorkspaceNotFoundError
from engine.storage import (
    WorkspacePaths,
    delete_pinned_widget,
    load_chat_history,
    load_pinned_widgets,
    save_pinned_widget,
)

router = APIRouter(prefix="/api/v1/workspaces", tags=["copilot"])
_SSE_KEEPALIVE_SEC = 10.0


class ChatRequest(BaseModel):
    """Strict POST body for Talk-to-Your-Data Copilot SSE endpoint."""

    model_config = ConfigDict(extra="forbid", strict=True)

    message: Annotated[str, Field(min_length=1, max_length=2000)]
    session_id: str | None = None
    active_filters: list[GlobalFilter] = Field(default_factory=list)
    chart_context: ChartContext | None = None


class PinWidgetRequest(BaseModel):
    """Pin a verified Copilot-generated ChartSpec onto the active dashboard."""

    model_config = ConfigDict(extra="forbid", strict=True)

    chart: ChartSpec


class PinWidgetResponse(BaseModel):
    """Confirmation payload after persisting or removing a pinned widget."""

    model_config = ConfigDict(extra="forbid", strict=True)

    workspace_id: str
    chart_id: str
    pinned: bool
    total_pinned: int


def _get_settings(request: Request) -> Settings:
    return request.app.state.settings


def _resolve_provider(request: Request) -> LLMProvider:
    override: LLMProvider | None = getattr(request.app.state, "llm_provider_override", None)
    if override is not None:
        return override
    cfg = _get_settings(request)
    byok = resolve_byok_gemini_provider(request, cfg)
    if byok is not None:
        return byok
    return get_llm_provider(cfg)


def _encode_sse(event: str, data: dict[str, object]) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


@router.post("/{workspace_id}/chat")
async def chat_with_data_sse(
    request: Request,
    workspace_id: str,
    body: ChatRequest,
) -> StreamingResponse:
    """Stream Copilot SSE turn backed by DuckDB/Python sandboxes and fact-checker."""
    cfg = _get_settings(request)
    paths = WorkspacePaths.for_workspace(resolve_workspace_root(request, cfg), workspace_id)
    await asyncio.to_thread(paths.require_exists)
    provider = _resolve_provider(request)
    session_id = body.session_id or f"sess_{uuid.uuid4().hex[:10]}"

    async def _gen() -> AsyncIterator[str]:
        stream_iter = stream_copilot_turn(
            paths=paths,
            provider=provider,
            session_id=session_id,
            message=body.message,
            active_filters=body.active_filters,
            chart_context=body.chart_context,
            sql_timeout_ms=cfg.apex_sql_timeout_ms,
            max_rows_cap=cfg.apex_sql_max_rows,
            memory_limit_mb=cfg.apex_python_max_memory_mb,
            python_timeout_sec=cfg.apex_python_timeout_sec,
        ).__aiter__()
        pending_task: asyncio.Task[dict[str, object]] | None = None
        try:
            while True:
                if await request.is_disconnected():
                    break
                if pending_task is None:
                    pending_task = asyncio.create_task(stream_iter.__anext__())
                done, _ = await asyncio.wait({pending_task}, timeout=_SSE_KEEPALIVE_SEC)
                if not done:
                    yield ": keepalive\n\n"
                    continue
                try:
                    evt = pending_task.result()
                except StopAsyncIteration:
                    break
                finally:
                    pending_task = None
                data = evt["data"]
                if isinstance(data, dict):
                    yield _encode_sse(str(evt["event"]), data)
        finally:
            if pending_task is not None and not pending_task.done():
                pending_task.cancel()

    return StreamingResponse(
        _gen(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.get("/{workspace_id}/chat/history", response_model=list[ChatTurn])
async def get_chat_history(
    request: Request,
    workspace_id: str,
    session_id: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
) -> list[ChatTurn]:
    """Load persisted Copilot conversation turns for the workspace."""
    cfg = _get_settings(request)
    paths = WorkspacePaths.for_workspace(resolve_workspace_root(request, cfg), workspace_id)
    raw_turns = await asyncio.to_thread(
        load_chat_history,
        paths,
        session_id=session_id,
        limit=limit,
    )
    return [ChatTurn.model_validate_json(t) for t in raw_turns]


@router.post("/{workspace_id}/widgets/pin", response_model=PinWidgetResponse, status_code=201)
async def pin_chart_widget(
    request: Request,
    workspace_id: str,
    body: PinWidgetRequest,
) -> PinWidgetResponse:
    """Persist a verified chat chart onto the dashboard so it survives reloads."""
    cfg = _get_settings(request)
    paths = WorkspacePaths.for_workspace(resolve_workspace_root(request, cfg), workspace_id)

    def _pin() -> PinWidgetResponse:
        paths.require_exists()
        save_pinned_widget(
            paths,
            chart_id=body.chart.chart_id,
            chart_json=body.chart.model_dump_json(),
        )
        total = len(load_pinned_widgets(paths))
        return PinWidgetResponse(
            workspace_id=paths.workspace_id,
            chart_id=body.chart.chart_id,
            pinned=True,
            total_pinned=total,
        )

    return await asyncio.to_thread(_pin)


@router.delete("/{workspace_id}/widgets/{chart_id}", response_model=PinWidgetResponse)
async def unpin_chart_widget(
    request: Request,
    workspace_id: str,
    chart_id: str,
) -> PinWidgetResponse:
    """Remove a pinned chart widget from the workspace."""
    cfg = _get_settings(request)
    paths = WorkspacePaths.for_workspace(resolve_workspace_root(request, cfg), workspace_id)

    def _unpin() -> PinWidgetResponse:
        removed = delete_pinned_widget(paths, chart_id=chart_id)
        if not removed:
            raise WorkspaceNotFoundError(
                f"Pinned widget '{chart_id}' was not found.",
                code="widget_not_found",
            )
        total = len(load_pinned_widgets(paths))
        return PinWidgetResponse(
            workspace_id=paths.workspace_id,
            chart_id=chart_id,
            pinned=False,
            total_pinned=total,
        )

    return await asyncio.to_thread(_unpin)
