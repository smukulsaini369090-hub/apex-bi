"""Phase 2 Query API: fail-closed SQL & isolated Python analytics endpoints."""

from __future__ import annotations

import asyncio
from typing import Annotated

from fastapi import APIRouter, Request
from pydantic import BaseModel, ConfigDict, Field

from contracts.models import QueryRequest, TargetView, VerifiedQueryResult
from core.config import Settings
from core.public_mode import resolve_workspace_root
from engine.py_sandbox import execute_sandboxed_python
from engine.sql_sandbox import execute_sandboxed_sql
from engine.storage import WorkspacePaths

router = APIRouter(prefix="/api/v1/query", tags=["query"])


class PythonQueryRequest(BaseModel):
    """Strict request contract for isolated Python statistical execution."""

    model_config = ConfigDict(extra="forbid", strict=True)

    workspace_id: Annotated[str, Field(min_length=1)]
    target_view: TargetView = "dataset_cleaned"
    code: Annotated[str, Field(min_length=1, max_length=20000)]
    timeout_sec: Annotated[int, Field(ge=1, le=60)] = 15
    max_memory_mb: Annotated[int, Field(ge=128, le=4096)] = 1024
    limit: Annotated[int, Field(ge=1, le=10000)] = 1000
    use_cache: bool = True


def _get_settings(request: Request) -> Settings:
    return request.app.state.settings


@router.post("/sql", response_model=VerifiedQueryResult)
async def run_sql_query(request: Request, body: QueryRequest) -> VerifiedQueryResult:
    """Execute read-only AST-validated DuckDB SQL with mandatory LineageMeta."""
    cfg = _get_settings(request)
    paths = WorkspacePaths.for_workspace(resolve_workspace_root(request, cfg), body.workspace_id)
    effective_timeout = min(body.timeout_ms, cfg.apex_sql_timeout_ms)
    scoped_req = body.model_copy(update={"timeout_ms": effective_timeout})

    return await asyncio.to_thread(
        execute_sandboxed_sql,
        paths,
        scoped_req,
        max_rows_cap=cfg.apex_sql_max_rows,
        memory_limit_mb=cfg.apex_python_max_memory_mb,
    )


@router.post("/python", response_model=VerifiedQueryResult)
async def run_python_query(request: Request, body: PythonQueryRequest) -> VerifiedQueryResult:
    """Execute AST-allowlisted Python analytics in a stripped, RSS-guarded subprocess."""
    cfg = _get_settings(request)
    paths = WorkspacePaths.for_workspace(resolve_workspace_root(request, cfg), body.workspace_id)
    effective_timeout = min(body.timeout_sec, cfg.apex_python_timeout_sec)
    effective_mem = min(body.max_memory_mb, cfg.apex_python_max_memory_mb)

    return await asyncio.to_thread(
        execute_sandboxed_python,
        paths,
        code=body.code,
        target_view=body.target_view,
        timeout_sec=effective_timeout,
        max_memory_mb=effective_mem,
        limit=body.limit,
        use_cache=body.use_cache,
    )
