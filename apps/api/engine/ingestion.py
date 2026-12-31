"""High-speed multi-format streaming ingestion to immutable raw.parquet."""

from __future__ import annotations

import csv
import json
import re
from dataclasses import dataclass
from pathlib import Path

import fastexcel
import polars as pl
from polars.exceptions import ComputeError, PolarsError

from contracts.models import SourceFormat
from engine.errors import IngestionError, InvalidRequestError
from engine.storage import atomic_sink_parquet, atomic_write_parquet_df
from engine.upload_guard import ValidatedUpload

_CANDIDATE_DELIMITERS = (",", "\t", ";", "|")
_COL_SANITIZE_RE = re.compile(r"\s+")


@dataclass(frozen=True)
class IngestionResult:
    """Metadata produced after materializing immutable raw.parquet."""

    raw_version_hash: str
    row_count: int
    column_count: int
    available_sheets: list[str]
    selected_sheet: str | None


def _normalize_column_names(names: list[str]) -> list[str]:
    """Ensure non-empty, trimmed, unique column names without losing columns."""
    seen: dict[str, int] = {}
    out: list[str] = []
    for idx, raw in enumerate(names, start=1):
        cleaned = _COL_SANITIZE_RE.sub(" ", str(raw).strip()).strip()
        if not cleaned:
            cleaned = f"column_{idx}"
        count = seen.get(cleaned, 0) + 1
        seen[cleaned] = count
        if count > 1:
            out.append(f"{cleaned}_{count}")
        else:
            out.append(cleaned)
    return out


def sniff_delimiter(path: Path, source_format: SourceFormat) -> str:
    """Detect CSV/TSV delimiter cleanly from the first 32 KiB."""
    default_delim = "\t" if source_format == "tsv" else ","
    try:
        with path.open("r", encoding="utf-8", errors="replace") as fh:
            sample = fh.read(32_768)
    except OSError:
        return default_delim

    lines = [ln for ln in sample.splitlines() if ln.strip()][:25]
    if not lines:
        return default_delim

    # Prefer consistency of column count across sampled rows.
    best_delim = default_delim
    best_score = (-1, -1)
    for delim in _CANDIDATE_DELIMITERS:
        counts: list[int] = []
        for ln in lines:
            try:
                parsed = next(csv.reader([ln], delimiter=delim))
                counts.append(len(parsed))
            except csv.Error:
                counts.append(0)
        if not counts or max(counts) <= 1:
            continue
        mode_count = max(set(counts), key=counts.count)
        consistent = sum(1 for c in counts if c == mode_count)
        score = (consistent * 100 if mode_count > 1 else 0) + mode_count
        # Slight tie-break favoring format's canonical delimiter.
        bonus = 1 if delim == default_delim else 0
        if (score, bonus) > (best_score[0], best_score[1]):
            best_score = (score, bonus)
            best_delim = delim

    return best_delim


def list_xlsx_sheets(xlsx_path: Path) -> list[str]:
    """List workbook sheet names using Rust-backed fastexcel."""
    try:
        reader = fastexcel.read_excel(xlsx_path)
        sheets = list(reader.sheet_names)
    except Exception as exc:
        raise IngestionError(f"Unable to inspect XLSX sheets: {exc}") from exc
    if not sheets:
        raise IngestionError("XLSX workbook contains no readable sheets.")
    return sheets


def _load_xlsx_sheet(xlsx_path: Path, sheet_name: str) -> pl.DataFrame:
    """Load one XLSX sheet preserving mixed-type dirty cells losslessly as strings."""
    try:
        reader = fastexcel.read_excel(xlsx_path)
        sheet = reader.load_sheet_by_name(sheet_name, dtypes="string")
        df = sheet.to_polars()
    except Exception:
        # Retry with default inference if strict string loading hits edge sheet formatting.
        try:
            df = pl.read_excel(xlsx_path, sheet_name=sheet_name, infer_schema_length=0)
        except Exception as inner:
            raise IngestionError(f"Failed reading XLSX sheet '{sheet_name}': {inner}") from inner

    renamed = _normalize_column_names(list(df.columns))
    if renamed != list(df.columns):
        df = df.rename(dict(zip(df.columns, renamed, strict=True)))
    return df


def ingest_xlsx_to_raw(
    xlsx_path: Path,
    raw_parquet_path: Path,
    *,
    sheet_name: str | None = None,
    sheet_names: list[str] | None = None,
    merge_sheets: bool = False,
) -> IngestionResult:
    """Ingest selected single sheet or merged sheets from XLSX into raw.parquet."""
    available = list_xlsx_sheets(xlsx_path)

    if merge_sheets:
        targets = sheet_names if sheet_names else available
        invalid = [s for s in targets if s not in available]
        if invalid:
            raise InvalidRequestError(
                f"Unknown XLSX sheet(s): {', '.join(invalid)}. Available: {', '.join(available)}."
            )
        frames: list[pl.DataFrame] = []
        for sname in targets:
            part = _load_xlsx_sheet(xlsx_path, sname)
            part = part.with_columns(pl.lit(sname).alias("__source_sheet"))
            frames.append(part)
        df = pl.concat(frames, how="diagonal_relaxed")
        selected_label = ",".join(targets)
    else:
        chosen = sheet_name or available[0]
        if chosen not in available:
            raise InvalidRequestError(
                f"Unknown XLSX sheet '{chosen}'. Available: {', '.join(available)}."
            )
        df = _load_xlsx_sheet(xlsx_path, chosen)
        selected_label = chosen

    if df.width == 0:
        raise IngestionError("Selected XLSX sheet has no columns.")

    raw_hash = atomic_write_parquet_df(df, raw_parquet_path)
    return IngestionResult(
        raw_version_hash=raw_hash,
        row_count=df.height,
        column_count=df.width,
        available_sheets=available,
        selected_sheet=selected_label,
    )


def _ingest_delimited(source_path: Path, raw_parquet_path: Path, fmt: SourceFormat) -> str:
    """Stream CSV/TSV via Polars LazyFrame with lossless mixed-type fallback."""
    delim = sniff_delimiter(source_path, fmt)

    try:
        lf = pl.scan_csv(
            source_path,
            separator=delim,
            infer_schema_length=10_000,
            try_parse_dates=False,
            truncate_ragged_lines=True,
            ignore_errors=False,
            low_memory=True,
        )
        schema_names = list(lf.collect_schema().names())
        if not schema_names:
            raise IngestionError("Uploaded delimited file contains no header columns.")
        renamed = _normalize_column_names(schema_names)
        if renamed != schema_names:
            lf = lf.rename(dict(zip(schema_names, renamed, strict=True)))
        return atomic_sink_parquet(lf, raw_parquet_path)
    except (ComputeError, PolarsError):
        # Retry with all-string schema so dirty mixed values (e.g. "$1,250" after 10k ints)
        # never trigger silent data loss or dropped rows.
        try:
            lf = pl.scan_csv(
                source_path,
                separator=delim,
                infer_schema_length=0,
                try_parse_dates=False,
                truncate_ragged_lines=True,
                ignore_errors=False,
                low_memory=True,
            )
            schema_names = list(lf.collect_schema().names())
            if not schema_names:
                raise IngestionError("Uploaded delimited file contains no header columns.")
            renamed = _normalize_column_names(schema_names)
            if renamed != schema_names:
                lf = lf.rename(dict(zip(schema_names, renamed, strict=True)))
            return atomic_sink_parquet(lf, raw_parquet_path)
        except Exception as exc:
            raise IngestionError(f"Failed to parse {fmt.upper()} file: {exc}") from exc


def _ingest_json(source_path: Path, raw_parquet_path: Path, fmt: SourceFormat) -> str:
    """Ingest JSON array/object-wrapped records or NDJSON/JSONL into raw.parquet."""
    if fmt == "ndjson":
        try:
            lf = pl.scan_ndjson(source_path, infer_schema_length=5_000)
            schema_names = list(lf.collect_schema().names())
            if not schema_names:
                raise IngestionError("Uploaded NDJSON file contains no tabular fields.")
            renamed = _normalize_column_names(schema_names)
            if renamed != schema_names:
                lf = lf.rename(dict(zip(schema_names, renamed, strict=True)))
            return atomic_sink_parquet(lf, raw_parquet_path)
        except (ComputeError, PolarsError) as exc:
            raise IngestionError(f"Failed to parse NDJSON file: {exc}") from exc

    # Standard JSON file: handle top-level array OR dict wrapping a list of records.
    try:
        payload = json.loads(source_path.read_text(encoding="utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise IngestionError(f"Invalid JSON syntax: {exc}") from exc

    records: object = payload
    if isinstance(payload, dict):
        list_candidates = [
            v
            for v in payload.values()
            if isinstance(v, list) and all(isinstance(x, dict) for x in v)
        ]
        records = list_candidates[0] if len(list_candidates) == 1 else [payload]

    if not isinstance(records, list) or len(records) == 0:
        raise IngestionError("JSON file must contain a non-empty array of row objects.")
    if not all(isinstance(item, dict) for item in records):
        raise IngestionError("JSON array elements must be objects representing rows.")

    try:
        df = pl.DataFrame(records, strict=False, infer_schema_length=None)
    except Exception:
        # Stringify heterogeneous nested columns cleanly rather than dropping records.
        normalized_rows = [
            {k: (json.dumps(v) if isinstance(v, (dict, list)) else v) for k, v in row.items()}
            for row in records
        ]
        df = pl.DataFrame(normalized_rows, strict=False, infer_schema_length=None)

    renamed = _normalize_column_names(list(df.columns))
    if renamed != list(df.columns):
        df = df.rename(dict(zip(df.columns, renamed, strict=True)))
    return atomic_write_parquet_df(df, raw_parquet_path)


def _ingest_parquet(source_path: Path, raw_parquet_path: Path) -> str:
    """Validate and copy Parquet stream to immutable raw.parquet with Zstd normalization."""
    try:
        lf = pl.scan_parquet(source_path)
        schema_names = list(lf.collect_schema().names())
        if not schema_names:
            raise IngestionError("Uploaded Parquet file contains no columns.")
        renamed = _normalize_column_names(schema_names)
        if renamed != schema_names:
            lf = lf.rename(dict(zip(schema_names, renamed, strict=True)))
        return atomic_sink_parquet(lf, raw_parquet_path)
    except (ComputeError, PolarsError) as exc:
        raise IngestionError(f"Failed to read Parquet file: {exc}") from exc


def ingest_upload_to_raw(
    upload: ValidatedUpload,
    raw_parquet_path: Path,
    *,
    sheet_name: str | None = None,
    sheet_names: list[str] | None = None,
    merge_sheets: bool = False,
) -> IngestionResult:
    """Ingest any validated upload into immutable raw.parquet using Polars streaming."""
    data_path = upload.transcoded_utf8_path or upload.staged_path
    available_sheets: list[str] = []
    selected_sheet: str | None = None

    if upload.source_format == "xlsx":
        return ingest_xlsx_to_raw(
            upload.staged_path,
            raw_parquet_path,
            sheet_name=sheet_name,
            sheet_names=sheet_names,
            merge_sheets=merge_sheets,
        )
    if upload.source_format in ("csv", "tsv"):
        raw_hash = _ingest_delimited(data_path, raw_parquet_path, upload.source_format)
    elif upload.source_format in ("json", "ndjson"):
        raw_hash = _ingest_json(data_path, raw_parquet_path, upload.source_format)
    elif upload.source_format == "parquet":
        raw_hash = _ingest_parquet(data_path, raw_parquet_path)
    else:
        raise IngestionError(f"Unsupported ingestion format '{upload.source_format}'.")

    # Fast header/count scan from materialized Zstd parquet.
    lf = pl.scan_parquet(raw_parquet_path)
    col_count = len(lf.collect_schema().names())
    row_count = int(lf.select(pl.len()).collect().item())
    return IngestionResult(
        raw_version_hash=raw_hash,
        row_count=row_count,
        column_count=col_count,
        available_sheets=available_sheets,
        selected_sheet=selected_sheet,
    )
