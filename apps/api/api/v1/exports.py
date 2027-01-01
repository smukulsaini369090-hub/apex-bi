"""Phase 7 Export API: executive PDF, 16:9 PPTX, and formula-safe CSV/XLSX/Parquet downloads."""

from __future__ import annotations

import asyncio
from typing import Literal

from fastapi import APIRouter, Request
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field

from contracts.models import AnomalyPoint, GlobalFilter, TargetView
from core.config import Settings
from core.public_mode import resolve_workspace_root
from engine.errors import InvalidRequestError
from engine.exports import build_pdf_report, build_pptx_deck, export_dataset_bytes
from engine.storage import WorkspacePaths

router = APIRouter(prefix="/api/v1/workspaces", tags=["exports"])


class ExecutiveExportRequest(BaseModel):
    """Optional anomaly highlights bundled into PDF/PPTX executive exports."""

    model_config = ConfigDict(extra="forbid", strict=True)

    anomalies: list[AnomalyPoint] = Field(default_factory=list)


class DataExportRequest(BaseModel):
    """Optional view and parameterized cross-filters applied to dataset exports."""

    model_config = ConfigDict(extra="forbid", strict=True)

    target_view: TargetView = "dataset_cleaned"
    active_filters: list[GlobalFilter] = Field(default_factory=list)


def _get_settings(request: Request) -> Settings:
    return request.app.state.settings


@router.post("/{workspace_id}/export/pdf")
async def export_workspace_pdf(
    request: Request,
    workspace_id: str,
    body: ExecutiveExportRequest | None = None,
) -> Response:
    """Export institutional multi-page boardroom PDF report with lineage appendix."""
    cfg = _get_settings(request)
    paths = WorkspacePaths.for_workspace(resolve_workspace_root(request, cfg), workspace_id)
    anomalies = body.anomalies if body else None
    payload, content_disp = await asyncio.to_thread(build_pdf_report, paths, anomalies=anomalies)
    return Response(
        content=payload,
        media_type="application/pdf",
        headers={
            "Content-Disposition": content_disp,
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.post("/{workspace_id}/export/pptx")
async def export_workspace_pptx(
    request: Request,
    workspace_id: str,
    body: ExecutiveExportRequest | None = None,
) -> Response:
    """Export 16:9 widescreen executive PowerPoint deck with lineage appendix."""
    cfg = _get_settings(request)
    paths = WorkspacePaths.for_workspace(resolve_workspace_root(request, cfg), workspace_id)
    anomalies = body.anomalies if body else None
    payload, content_disp = await asyncio.to_thread(build_pptx_deck, paths, anomalies=anomalies)
    return Response(
        content=payload,
        media_type="application/vnd.openxmlformats-officedocument.presentationml.presentation",
        headers={
            "Content-Disposition": content_disp,
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.post("/{workspace_id}/export/{fmt}")
async def export_workspace_data(
    request: Request,
    workspace_id: str,
    fmt: Literal["csv", "xlsx", "parquet"],
    body: DataExportRequest | None = None,
) -> Response:
    """Export cleaned/raw dataset honoring cross-filters and formula-injection guards."""
    if fmt not in ("csv", "xlsx", "parquet"):
        raise InvalidRequestError(f"Unsupported export format '{fmt}'.")
    cfg = _get_settings(request)
    paths = WorkspacePaths.for_workspace(resolve_workspace_root(request, cfg), workspace_id)
    view = body.target_view if body else "dataset_cleaned"
    filters = body.active_filters if body else []
    payload, media_type, content_disp = await asyncio.to_thread(
        export_dataset_bytes,
        paths,
        fmt=fmt,
        target_view=view,
        active_filters=filters,
    )
    return Response(
        content=payload,
        media_type=media_type,
        headers={
            "Content-Disposition": content_disp,
            "X-Content-Type-Options": "nosniff",
        },
    )
