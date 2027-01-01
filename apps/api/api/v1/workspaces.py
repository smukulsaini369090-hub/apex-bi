"""Phase 1 Workspace API: upload, sheets, profile, health, cleaning/apply, and rows."""

from __future__ import annotations

import asyncio
import json
import math
import shutil
import time
import uuid
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Annotated, Literal

from fastapi import APIRouter, File, Form, Query, Request, UploadFile
from pydantic import BaseModel, ConfigDict, Field

from contracts.models import (
    CleaningRecipe,
    CleaningStep,
    DataHealthReport,
    DatasetProfile,
    JsonScalar,
    LineageMeta,
    QueryColumn,
    SourceFormat,
    VerifiedQueryResult,
)
from core.config import Settings
from core.public_mode import resolve_effective_upload_limit_mb, resolve_workspace_root
from engine.cleaner import apply_recipe_atomic, generate_default_recipe
from engine.errors import (
    ApexError,
    InvalidRequestError,
)
from engine.ingestion import ingest_upload_to_raw, ingest_xlsx_to_raw, list_xlsx_sheets
from engine.profiler import profile_parquet
from engine.storage import (
    WorkspacePaths,
    delete_workspace,
    generate_workspace_id,
    get_workspace_summary,
    list_workspaces,
    load_workspace_meta,
    open_ephemeral_duckdb,
    rename_workspace,
    save_workspace_meta,
    update_cleaned_meta,
    utc_now_iso,
)
from engine.upload_guard import stream_upload_to_temp, validate_local_file

router = APIRouter(prefix="/api/v1/workspaces", tags=["workspaces"])


class WorkspaceUploadResponse(BaseModel):
    """Response payload returned after streaming upload, profiling, and initial cleaning."""

    model_config = ConfigDict(extra="forbid", strict=True)

    workspace_id: str
    dataset_name: str
    source_format: SourceFormat
    available_sheets: list[str]
    selected_sheet: str | None = None
    profile_raw: DatasetProfile
    profile_cleaned: DatasetProfile
    health_raw: DataHealthReport
    health_cleaned: DataHealthReport
    recipe: CleaningRecipe


class WorkspaceSummary(BaseModel):
    """Enriched workspace record for sidebar listing & reload."""

    model_config = ConfigDict(extra="forbid", strict=True)

    workspace_id: str
    dataset_name: str
    source_format: SourceFormat
    file_size_bytes: int
    raw_version_hash: str
    cleaned_version_hash: str | None = None
    selected_sheet: str | None = None
    available_sheets: list[str]
    created_at: str
    updated_at: str
    row_count: int | None = None
    column_count: int | None = None
    health_score: float | None = None
    health_grade: str | None = None
    has_dashboard: bool = False
    pinned_count: int = 0


class WorkspaceRenameRequest(BaseModel):
    """Safe display-name rename payload."""

    model_config = ConfigDict(extra="forbid", strict=True)

    dataset_name: Annotated[str, Field(min_length=1, max_length=120)]


class WorkspaceDeleteResponse(BaseModel):
    """Deletion confirmation payload."""

    model_config = ConfigDict(extra="forbid", strict=True)

    workspace_id: str
    deleted: bool


class SheetSelectRequest(BaseModel):
    """Switch or merge sheets from an already-uploaded XLSX workbook."""

    model_config = ConfigDict(extra="forbid", strict=True)

    sheet_name: str | None = None
    sheet_names: list[str] = Field(default_factory=list)
    merge_sheets: bool = False


class SheetsInfoResponse(BaseModel):
    """Available sheet metadata for an uploaded XLSX workspace."""

    model_config = ConfigDict(extra="forbid", strict=True)

    workspace_id: str
    available_sheets: list[str]
    selected_sheet: str | None = None


class CleaningApplyRequest(BaseModel):
    """Apply updated cleaning steps or boolean toggle map against raw.parquet."""

    model_config = ConfigDict(extra="forbid", strict=True)

    steps: list[CleaningStep] | None = None
    toggles: dict[str, bool] | None = None


class CleaningApplyResponse(BaseModel):
    """Result returned after atomic cleaned.parquet re-materialization."""

    model_config = ConfigDict(extra="forbid", strict=True)

    workspace_id: str
    recipe: CleaningRecipe
    profile_cleaned: DatasetProfile
    health_cleaned: DataHealthReport


class SampleDatasetInfo(BaseModel):
    """Allowlisted local sample dataset metadata for 1-click onboarding."""

    model_config = ConfigDict(extra="forbid", strict=True)

    sample_id: Literal["ecommerce", "finance", "saas"]
    title: str
    subtitle: str
    filename: str
    source_format: SourceFormat
    file_size_bytes: int
    available: bool


_REPO_ROOT = Path(__file__).resolve().parents[4]
_BENCHMARKS_DIR = _REPO_ROOT / "data" / "benchmarks"

_SAMPLE_SPECS: tuple[
    tuple[Literal["ecommerce", "finance", "saas"], str, str, str, SourceFormat], ...
] = (
    (
        "ecommerce",
        "E-commerce Sales & Orders",
        "25K rows · Orders, revenue, regions & messy dates",
        "ecommerce_dirty.csv",
        "csv",
    ),
    (
        "finance",
        "Company Finance Ledger",
        "Multi-sheet Excel · Ledger, cost centers & budgets",
        "finance_multisheet.xlsx",
        "xlsx",
    ),
    (
        "saas",
        "SaaS Subscriptions & Churn",
        "10K rows · MRR, plans, churn & retention cohorts",
        "saas_metrics_dirty.csv",
        "csv",
    ),
)
_SAMPLE_ALLOWLIST: dict[
    str, tuple[Literal["ecommerce", "finance", "saas"], str, str, str, SourceFormat]
] = {spec[0]: spec for spec in _SAMPLE_SPECS}


def _resolve_sample_path(filename: str) -> Path:
    resolved = (_BENCHMARKS_DIR / filename).resolve()
    if resolved.parent != _BENCHMARKS_DIR.resolve():
        raise InvalidRequestError("Invalid sample dataset path.")
    return resolved


def _get_settings(request: Request) -> Settings:
    return request.app.state.settings


def _to_json_scalar(value: object) -> JsonScalar:
    if value is None or isinstance(value, (str, bool, int)):
        return value
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, Decimal):
        f = float(value)
        return f if math.isfinite(f) else None
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    return str(value)


def _quote_ident(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _finalize_workspace_pipeline(
    paths: WorkspacePaths,
    *,
    dataset_name: str,
    source_format: SourceFormat,
    encoding: str,
    file_size_bytes: int,
    raw_version_hash: str,
    available_sheets: list[str],
    selected_sheet: str | None,
) -> WorkspaceUploadResponse:
    raw_profile, raw_health = profile_parquet(
        paths.raw_parquet,
        workspace_id=paths.workspace_id,
        dataset_name=dataset_name,
        source_format=source_format,
        dataset_version_hash=raw_version_hash,
        file_size_bytes=file_size_bytes,
        encoding=encoding,
        sheet_name=selected_sheet,
    )
    default_recipe = generate_default_recipe(raw_profile, raw_health)
    final_recipe, cleaned_profile, cleaned_health = apply_recipe_atomic(
        paths,
        default_recipe,
        dataset_name=dataset_name,
        source_format=source_format,
        file_size_bytes=file_size_bytes,
        encoding=encoding,
        sheet_name=selected_sheet,
        raw_profile=raw_profile,
        raw_health=raw_health,
        reprofile=True,
    )

    save_workspace_meta(
        paths,
        dataset_name=dataset_name,
        source_format=source_format,
        encoding=encoding,
        file_size_bytes=file_size_bytes,
        raw_version_hash=raw_version_hash,
        cleaned_version_hash=final_recipe.target_version_hash,
        selected_sheet=selected_sheet,
        available_sheets=available_sheets,
        profile_raw_json=raw_profile.model_dump_json(),
        profile_cleaned_json=cleaned_profile.model_dump_json(),
        health_raw_json=raw_health.model_dump_json(),
        health_cleaned_json=cleaned_health.model_dump_json(),
        recipe_json=final_recipe.model_dump_json(),
    )

    return WorkspaceUploadResponse(
        workspace_id=paths.workspace_id,
        dataset_name=dataset_name,
        source_format=source_format,
        available_sheets=available_sheets,
        selected_sheet=selected_sheet,
        profile_raw=raw_profile,
        profile_cleaned=cleaned_profile,
        health_raw=raw_health,
        health_cleaned=cleaned_health,
        recipe=final_recipe,
    )


def _cleanup_dir(paths: WorkspacePaths) -> None:
    if paths.workspace_dir.exists():
        shutil.rmtree(paths.workspace_dir, ignore_errors=True)


@router.get("", response_model=list[WorkspaceSummary])
async def get_workspaces(request: Request) -> list[WorkspaceSummary]:
    cfg = _get_settings(request)
    rows = await asyncio.to_thread(list_workspaces, resolve_workspace_root(request, cfg))
    return [WorkspaceSummary.model_validate(row) for row in rows]


@router.get("/samples", response_model=list[SampleDatasetInfo])
async def get_sample_datasets() -> list[SampleDatasetInfo]:
    """List allowlisted local benchmark datasets for 1-click onboarding."""
    items: list[SampleDatasetInfo] = []
    for sample_id, title, subtitle, filename, source_fmt in _SAMPLE_SPECS:
        sample_path = _resolve_sample_path(filename)
        exists = sample_path.is_file()
        items.append(
            SampleDatasetInfo(
                sample_id=sample_id,
                title=title,
                subtitle=subtitle,
                filename=filename,
                source_format=source_fmt,
                file_size_bytes=sample_path.stat().st_size if exists else 0,
                available=exists,
            )
        )
    return items


@router.post("/samples/{sample_id}", response_model=WorkspaceUploadResponse, status_code=201)
async def load_sample_dataset(
    request: Request,
    sample_id: str,
) -> WorkspaceUploadResponse:
    """Load an allowlisted local benchmark file through the real Phase 1 pipeline."""
    spec = _SAMPLE_ALLOWLIST.get(sample_id)
    if spec is None:
        raise ApexError(
            f"Unknown sample dataset '{sample_id}'.",
            code="sample_not_found",
            status_code=404,
        )
    _, title, _, filename, _ = spec
    sample_path = _resolve_sample_path(filename)
    if not sample_path.is_file():
        raise ApexError(
            f"Sample dataset '{filename}' is not available on disk.",
            code="sample_missing",
            status_code=404,
        )

    cfg = _get_settings(request)
    max_bytes = resolve_effective_upload_limit_mb(cfg) * 1024 * 1024
    workspace_id = generate_workspace_id()
    paths = WorkspacePaths.for_workspace(resolve_workspace_root(request, cfg), workspace_id)
    paths.ensure_dirs()

    staged_copy = paths.staging_dir / filename
    transcoded_path = None
    try:

        def _process() -> WorkspaceUploadResponse:
            nonlocal transcoded_path
            shutil.copy2(sample_path, staged_copy)
            byte_size = staged_copy.stat().st_size
            validated = validate_local_file(
                staged_copy,
                filename,
                paths.staging_dir,
                max_bytes=max_bytes,
            )
            transcoded_path = validated.transcoded_utf8_path

            if validated.source_format == "xlsx":
                shutil.copy2(validated.staged_path, paths.source_xlsx)

            ingest = ingest_upload_to_raw(
                validated,
                paths.raw_parquet,
            )
            return _finalize_workspace_pipeline(
                paths,
                dataset_name=title,
                source_format=validated.source_format,
                encoding=validated.encoding,
                file_size_bytes=byte_size,
                raw_version_hash=ingest.raw_version_hash,
                available_sheets=ingest.available_sheets,
                selected_sheet=ingest.selected_sheet,
            )

        return await asyncio.to_thread(_process)
    except ApexError:
        _cleanup_dir(paths)
        raise
    except Exception:
        _cleanup_dir(paths)
        raise
    finally:
        staged_copy.unlink(missing_ok=True)
        if transcoded_path is not None:
            transcoded_path.unlink(missing_ok=True)
        if paths.staging_dir.exists():
            shutil.rmtree(paths.staging_dir, ignore_errors=True)


@router.get("/{workspace_id}", response_model=WorkspaceSummary)
async def get_workspace_detail(request: Request, workspace_id: str) -> WorkspaceSummary:
    """Return enriched metadata for one local workspace."""
    cfg = _get_settings(request)
    paths = WorkspacePaths.for_workspace(resolve_workspace_root(request, cfg), workspace_id)
    summary = await asyncio.to_thread(get_workspace_summary, paths)
    return WorkspaceSummary.model_validate(summary)


@router.patch("/{workspace_id}", response_model=WorkspaceSummary)
async def patch_workspace_name(
    request: Request,
    workspace_id: str,
    body: WorkspaceRenameRequest,
) -> WorkspaceSummary:
    """Rename a saved workspace display label safely."""
    cfg = _get_settings(request)
    paths = WorkspacePaths.for_workspace(resolve_workspace_root(request, cfg), workspace_id)
    summary = await asyncio.to_thread(rename_workspace, paths, new_name=body.dataset_name)
    return WorkspaceSummary.model_validate(summary)


@router.delete("/{workspace_id}", response_model=WorkspaceDeleteResponse)
async def remove_workspace(request: Request, workspace_id: str) -> WorkspaceDeleteResponse:
    """Delete a local workspace directory and metadata cleanly on Windows."""
    cfg = _get_settings(request)
    paths = WorkspacePaths.for_workspace(resolve_workspace_root(request, cfg), workspace_id)
    await asyncio.to_thread(delete_workspace, paths)
    return WorkspaceDeleteResponse(workspace_id=paths.workspace_id, deleted=True)


@router.post("/upload", response_model=WorkspaceUploadResponse, status_code=201)
async def upload_dataset(
    request: Request,
    file: Annotated[UploadFile, File(...)],
    dataset_name: Annotated[str | None, Form()] = None,
    sheet_name: Annotated[str | None, Form()] = None,
    sheets_json: Annotated[str | None, Form()] = None,
    merge_sheets: Annotated[bool, Form()] = False,
) -> WorkspaceUploadResponse:
    """Stream upload through fail-closed checks, ingest, profile, and auto-clean."""
    cfg = _get_settings(request)
    max_bytes = resolve_effective_upload_limit_mb(cfg) * 1024 * 1024
    workspace_id = generate_workspace_id()
    paths = WorkspacePaths.for_workspace(resolve_workspace_root(request, cfg), workspace_id)
    paths.ensure_dirs()

    sheet_names: list[str] | None = None
    if sheets_json:
        try:
            parsed_sheets = json.loads(sheets_json)
            if not isinstance(parsed_sheets, list) or not all(
                isinstance(s, str) for s in parsed_sheets
            ):
                raise InvalidRequestError("sheets_json must be a JSON array of sheet name strings.")
            sheet_names = parsed_sheets
        except json.JSONDecodeError as exc:
            _cleanup_dir(paths)
            raise InvalidRequestError(f"Invalid sheets_json payload: {exc}") from exc

    staged_path = None
    transcoded_path = None
    try:
        staged_path, byte_size, file_sha = await stream_upload_to_temp(
            file,
            paths.staging_dir,
            max_bytes=max_bytes,
        )

        def _process() -> WorkspaceUploadResponse:
            nonlocal transcoded_path
            validated = validate_local_file(
                staged_path,
                file.filename,
                paths.staging_dir,
                max_bytes=max_bytes,
                file_sha256=file_sha,
            )
            transcoded_path = validated.transcoded_utf8_path

            # Preserve validated source workbook for instant multi-sheet switching later.
            if validated.source_format == "xlsx":
                shutil.copy2(validated.staged_path, paths.source_xlsx)

            ingest = ingest_upload_to_raw(
                validated,
                paths.raw_parquet,
                sheet_name=sheet_name,
                sheet_names=sheet_names,
                merge_sheets=merge_sheets,
            )
            display_name = (dataset_name or validated.original_filename).strip()[:160]
            if not display_name:
                display_name = validated.original_filename

            return _finalize_workspace_pipeline(
                paths,
                dataset_name=display_name,
                source_format=validated.source_format,
                encoding=validated.encoding,
                file_size_bytes=byte_size,
                raw_version_hash=ingest.raw_version_hash,
                available_sheets=ingest.available_sheets,
                selected_sheet=ingest.selected_sheet,
            )

        return await asyncio.to_thread(_process)
    except ApexError:
        _cleanup_dir(paths)
        raise
    except Exception:
        _cleanup_dir(paths)
        raise
    finally:
        if staged_path is not None:
            staged_path.unlink(missing_ok=True)
        if transcoded_path is not None:
            transcoded_path.unlink(missing_ok=True)
        if paths.staging_dir.exists():
            shutil.rmtree(paths.staging_dir, ignore_errors=True)


@router.get("/{workspace_id}/sheets", response_model=SheetsInfoResponse)
async def get_workspace_sheets(request: Request, workspace_id: str) -> SheetsInfoResponse:
    cfg = _get_settings(request)
    paths = WorkspacePaths.for_workspace(resolve_workspace_root(request, cfg), workspace_id)
    meta = await asyncio.to_thread(load_workspace_meta, paths)
    available = json.loads(str(meta["available_sheets_json"]))
    if not available and paths.source_xlsx.is_file():
        available = await asyncio.to_thread(list_xlsx_sheets, paths.source_xlsx)
    return SheetsInfoResponse(
        workspace_id=paths.workspace_id,
        available_sheets=available,
        selected_sheet=str(meta["selected_sheet"]) if meta.get("selected_sheet") else None,
    )


@router.post("/{workspace_id}/sheets/select", response_model=WorkspaceUploadResponse)
async def select_workspace_sheet(
    request: Request,
    workspace_id: str,
    body: SheetSelectRequest,
) -> WorkspaceUploadResponse:
    """Re-ingest a selected sheet (or merged sheet subset) from saved XLSX source."""
    cfg = _get_settings(request)
    paths = WorkspacePaths.for_workspace(resolve_workspace_root(request, cfg), workspace_id)

    def _switch() -> WorkspaceUploadResponse:
        meta = load_workspace_meta(paths)
        if str(meta["source_format"]) != "xlsx" or not paths.source_xlsx.is_file():
            raise InvalidRequestError("Sheet selection is only supported for XLSX workspaces.")
        ingest = ingest_xlsx_to_raw(
            paths.source_xlsx,
            paths.raw_parquet,
            sheet_name=body.sheet_name,
            sheet_names=body.sheet_names or None,
            merge_sheets=body.merge_sheets,
        )
        return _finalize_workspace_pipeline(
            paths,
            dataset_name=str(meta["dataset_name"]),
            source_format="xlsx",
            encoding=str(meta["encoding"]),
            file_size_bytes=int(str(meta["file_size_bytes"])),
            raw_version_hash=ingest.raw_version_hash,
            available_sheets=ingest.available_sheets,
            selected_sheet=ingest.selected_sheet,
        )

    return await asyncio.to_thread(_switch)


@router.get("/{workspace_id}/profile", response_model=DatasetProfile)
async def get_workspace_profile(
    request: Request,
    workspace_id: str,
    view: Literal["cleaned", "raw"] = Query(default="cleaned"),
) -> DatasetProfile:
    cfg = _get_settings(request)
    paths = WorkspacePaths.for_workspace(resolve_workspace_root(request, cfg), workspace_id)
    meta = await asyncio.to_thread(load_workspace_meta, paths)
    key = (
        "profile_cleaned_json"
        if view == "cleaned" and meta.get("profile_cleaned_json")
        else "profile_raw_json"
    )
    return DatasetProfile.model_validate_json(str(meta[key]))


@router.get("/{workspace_id}/health", response_model=DataHealthReport)
async def get_workspace_health(
    request: Request,
    workspace_id: str,
    view: Literal["cleaned", "raw"] = Query(default="cleaned"),
) -> DataHealthReport:
    cfg = _get_settings(request)
    paths = WorkspacePaths.for_workspace(resolve_workspace_root(request, cfg), workspace_id)
    meta = await asyncio.to_thread(load_workspace_meta, paths)
    key = (
        "health_cleaned_json"
        if view == "cleaned" and meta.get("health_cleaned_json")
        else "health_raw_json"
    )
    return DataHealthReport.model_validate_json(str(meta[key]))


@router.get("/{workspace_id}/recipe", response_model=CleaningRecipe)
async def get_workspace_recipe(request: Request, workspace_id: str) -> CleaningRecipe:
    cfg = _get_settings(request)
    paths = WorkspacePaths.for_workspace(resolve_workspace_root(request, cfg), workspace_id)
    meta = await asyncio.to_thread(load_workspace_meta, paths)
    if not meta.get("recipe_json"):
        raise InvalidRequestError("No cleaning recipe has been generated for this workspace.")
    return CleaningRecipe.model_validate_json(str(meta["recipe_json"]))


@router.post("/{workspace_id}/cleaning/apply", response_model=CleaningApplyResponse)
async def apply_workspace_cleaning(
    request: Request,
    workspace_id: str,
    body: CleaningApplyRequest,
) -> CleaningApplyResponse:
    """Re-materialize cleaned.parquet atomically with toggled/updated recipe steps."""
    cfg = _get_settings(request)
    paths = WorkspacePaths.for_workspace(resolve_workspace_root(request, cfg), workspace_id)

    def _apply() -> CleaningApplyResponse:
        meta = load_workspace_meta(paths)
        raw_profile = DatasetProfile.model_validate_json(str(meta["profile_raw_json"]))
        raw_health = DataHealthReport.model_validate_json(str(meta["health_raw_json"]))
        current_recipe = (
            CleaningRecipe.model_validate_json(str(meta["recipe_json"]))
            if meta.get("recipe_json")
            else generate_default_recipe(raw_profile, raw_health)
        )

        if body.steps is not None:
            next_steps = body.steps
        elif body.toggles is not None:
            next_steps = [
                step.model_copy(update={"enabled": body.toggles[step.step_id]})
                if step.step_id in body.toggles
                else step
                for step in current_recipe.steps
            ]
        else:
            next_steps = current_recipe.steps

        next_recipe = current_recipe.model_copy(update={"steps": next_steps})
        source_fmt: SourceFormat = str(meta["source_format"])  # type: ignore[assignment]

        final_recipe, cleaned_profile, cleaned_health = apply_recipe_atomic(
            paths,
            next_recipe,
            dataset_name=str(meta["dataset_name"]),
            source_format=source_fmt,
            file_size_bytes=int(str(meta["file_size_bytes"])),
            encoding=str(meta["encoding"]),
            sheet_name=str(meta["selected_sheet"]) if meta.get("selected_sheet") else None,
            raw_profile=raw_profile,
            raw_health=raw_health,
            reprofile=True,
        )

        if final_recipe.target_version_hash is None:
            raise InvalidRequestError("Cleaning failed to produce a target dataset version hash.")

        update_cleaned_meta(
            paths,
            cleaned_version_hash=final_recipe.target_version_hash,
            profile_cleaned_json=cleaned_profile.model_dump_json(),
            health_cleaned_json=cleaned_health.model_dump_json(),
            recipe_json=final_recipe.model_dump_json(),
        )

        return CleaningApplyResponse(
            workspace_id=paths.workspace_id,
            recipe=final_recipe,
            profile_cleaned=cleaned_profile,
            health_cleaned=cleaned_health,
        )

    return await asyncio.to_thread(_apply)


@router.get("/{workspace_id}/rows", response_model=VerifiedQueryResult)
async def get_workspace_rows(
    request: Request,
    workspace_id: str,
    view: Literal["cleaned", "raw"] = Query(default="cleaned"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=500),
    sort_by: str | None = Query(default=None),
    sort_dir: Literal["asc", "desc"] = Query(default="asc"),
    search: str | None = Query(default=None, max_length=200),
) -> VerifiedQueryResult:
    """Paginate, sort, and search dataset rows via short-lived ephemeral DuckDB connection."""
    cfg = _get_settings(request)
    paths = WorkspacePaths.for_workspace(resolve_workspace_root(request, cfg), workspace_id)

    def _query_rows() -> VerifiedQueryResult:
        meta = load_workspace_meta(paths)
        view_name = "dataset_cleaned" if view == "cleaned" else "dataset_raw"
        version_hash = str(
            meta["cleaned_version_hash"]
            if view == "cleaned" and meta.get("cleaned_version_hash")
            else meta["raw_version_hash"]
        )
        t0 = time.perf_counter()

        with open_ephemeral_duckdb(paths, view=view, memory_limit_mb=512) as conn:
            describe_sql = (
                "DESCRIBE dataset_cleaned" if view == "cleaned" else "DESCRIBE dataset_raw"
            )
            count_sql = (
                "SELECT COUNT(*) FROM dataset_cleaned"
                if view == "cleaned"
                else "SELECT COUNT(*) FROM dataset_raw"
            )
            schema_rows = conn.execute(describe_sql).fetchall()
            col_names = [str(r[0]) for r in schema_rows]
            col_types = [str(r[1]) for r in schema_rows]

            if sort_by is not None and sort_by not in col_names:
                raise InvalidRequestError(f"Unknown sort column '{sort_by}'.")

            params: list[object] = []
            where_clause = ""
            if search and search.strip():
                pattern = f"%{search.strip()}%"
                predicates = [f"CAST({_quote_ident(c)} AS VARCHAR) ILIKE ?" for c in col_names]
                where_clause = " WHERE " + " OR ".join(predicates)
                params.extend([pattern] * len(col_names))

            total_scanned = int(conn.execute(count_sql).fetchone()[0])
            matched_count = (
                int(
                    conn.execute(
                        count_sql + where_clause,
                        params,
                    ).fetchone()[0]
                )
                if where_clause
                else total_scanned
            )

            order_clause = ""
            if sort_by is not None:
                direction = "DESC" if sort_dir == "desc" else "ASC"
                order_clause = f" ORDER BY {_quote_ident(sort_by)} {direction} NULLS LAST"

            offset = (page - 1) * page_size
            sql = f"SELECT * FROM {view_name}{where_clause}{order_clause} LIMIT ? OFFSET ?"
            page_params = [*params, page_size, offset]
            cursor = conn.execute(sql, page_params)
            raw_rows = cursor.fetchall()

        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        rows = [
            {col_names[idx]: _to_json_scalar(val) for idx, val in enumerate(row_tuple)}
            for row_tuple in raw_rows
        ]
        nulls_in_page = sum(1 for row in rows for val in row.values() if val is None)

        return VerifiedQueryResult(
            columns=[
                QueryColumn(name=name, dtype=dtype)
                for name, dtype in zip(col_names, col_types, strict=True)
            ],
            rows=rows,
            row_count=len(rows),
            truncated=(offset + len(rows)) < matched_count,
            summary_stats={
                "total_rows": total_scanned,
                "matched_rows": matched_count,
                "page": page,
                "page_size": page_size,
                "sort_by": sort_by,
                "sort_dir": sort_dir if sort_by else None,
            },
            lineage=LineageMeta(
                query_id=f"q_rows_{uuid.uuid4().hex[:10]}",
                engine="duckdb",
                code=sql,
                code_language="sql",
                rows_scanned=total_scanned,
                rows_returned=len(rows),
                nulls_excluded=nulls_in_page,
                execution_ms=elapsed_ms,
                dataset_version_hash=version_hash,
                cache_hit=False,
                executed_at=utc_now_iso(),
            ),
        )

    return await asyncio.to_thread(_query_rows)
