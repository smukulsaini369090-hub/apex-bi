"""Fail-closed upload security: streaming byte limits, magic bytes, zip-bomb & XXE guards."""

from __future__ import annotations

import codecs
import hashlib
import re
import uuid
import zipfile
from dataclasses import dataclass
from pathlib import Path, PurePosixPath, PureWindowsPath

from charset_normalizer import from_bytes
from fastapi import UploadFile

from contracts.models import SourceFormat
from engine.errors import (
    PayloadTooLargeError,
    UnsupportedFormatError,
    UploadValidationError,
)

UPLOAD_CHUNK_BYTES = 1024 * 1024
ALLOWED_EXTENSIONS: dict[str, SourceFormat] = {
    ".csv": "csv",
    ".tsv": "tsv",
    ".xlsx": "xlsx",
    ".json": "json",
    ".ndjson": "ndjson",
    ".jsonl": "ndjson",
    ".parquet": "parquet",
}
_SAFE_NAME_RE = re.compile(r"[^A-Za-z0-9._-]+")
_XML_DANGEROUS_RE = re.compile(rb"<!\s*(DOCTYPE|ENTITY)\b", re.IGNORECASE)
_BINARY_SIGNATURES: tuple[tuple[bytes, str], ...] = (
    (b"%PDF", "PDF binary"),
    (b"\x7fELF", "ELF executable"),
    (b"MZ", "Windows PE executable"),
    (b"\x89PNG\r\n\x1a\n", "PNG image"),
    (b"\xff\xd8\xff", "JPEG image"),
    (b"PK\x03\x04", "ZIP/Office archive"),
    (b"\x1f\x8b", "GZIP archive"),
    (b"PAR1", "Parquet binary"),
    (b"SQLite format 3\x00", "SQLite database"),
)

MAX_XLSX_ENTRIES = 256
MAX_XLSX_UNCOMPRESSED_BYTES = 512 * 1024 * 1024
MAX_XLSX_COMPRESSION_RATIO = 100.0
MAX_XLSX_SINGLE_XML_CHECK_BYTES = 64 * 1024 * 1024


@dataclass(frozen=True)
class ValidatedUpload:
    """Verified upload artifact ready for Polars streaming ingestion."""

    staged_path: Path
    original_filename: str
    source_format: SourceFormat
    file_size_bytes: int
    raw_file_sha256: str
    encoding: str
    transcoded_utf8_path: Path | None = None


def sanitize_filename(raw_name: str | None) -> str:
    """Strip directory components and illegal chars; block dotfiles and empty names."""
    if not raw_name or "\x00" in raw_name:
        raise UploadValidationError("Upload filename is missing or contains null bytes.")

    # Handle Windows and POSIX separators regardless of host OS.
    basename = PureWindowsPath(PurePosixPath(raw_name).name).name.strip()
    if not basename or basename in {".", ".."}:
        raise UploadValidationError("Upload filename is invalid after sanitization.")

    cleaned = _SAFE_NAME_RE.sub("_", basename).lstrip(".")
    if not cleaned:
        raise UploadValidationError("Upload filename contains no valid characters.")

    suffix = Path(cleaned).suffix.lower()
    stem = cleaned[: len(cleaned) - len(suffix)] if suffix else cleaned
    stem = stem[:120].strip("._") or "dataset"
    return f"{stem}{suffix}"


def resolve_format(safe_filename: str) -> SourceFormat:
    """Map sanitized filename suffix to allowlisted SourceFormat or fail closed (415)."""
    ext = Path(safe_filename).suffix.lower()
    fmt = ALLOWED_EXTENSIONS.get(ext)
    if fmt is None:
        allowed = ", ".join(sorted(ALLOWED_EXTENSIONS.keys()))
        raise UnsupportedFormatError(
            f"Unsupported file extension '{ext or '(none)'}'. Allowed: {allowed}."
        )
    return fmt


async def stream_upload_to_temp(
    upload_file: UploadFile,
    staging_dir: Path,
    *,
    max_bytes: int,
) -> tuple[Path, int, str]:
    """Stream UploadFile in bounded chunks, rejecting oversized/empty payloads immediately."""
    staging_dir.mkdir(parents=True, exist_ok=True)
    safe_name = sanitize_filename(upload_file.filename)
    suffix = Path(safe_name).suffix.lower()
    staged_path = staging_dir / f"upload_{uuid.uuid4().hex}{suffix}"

    digest = hashlib.sha256()
    total_bytes = 0
    try:
        with staged_path.open("wb") as out:
            while True:
                chunk = await upload_file.read(UPLOAD_CHUNK_BYTES)
                if not chunk:
                    break
                total_bytes += len(chunk)
                if total_bytes > max_bytes:
                    raise PayloadTooLargeError(
                        f"Upload exceeded maximum allowed size of {max_bytes // (1024 * 1024)} MB."
                    )
                digest.update(chunk)
                out.write(chunk)
    except Exception:
        staged_path.unlink(missing_ok=True)
        raise
    finally:
        await upload_file.close()

    if total_bytes == 0:
        staged_path.unlink(missing_ok=True)
        raise UploadValidationError("Uploaded file is empty (0 bytes).")

    return staged_path, total_bytes, digest.hexdigest()


def _validate_parquet_magic(path: Path, file_size: int) -> None:
    if file_size < 12:
        raise UploadValidationError("Parquet file is too small to contain valid PAR1 magic bytes.")
    with path.open("rb") as fh:
        header = fh.read(4)
        fh.seek(-4, 2)
        footer = fh.read(4)
    if header != b"PAR1" or footer != b"PAR1":
        raise UploadValidationError(
            "Invalid Parquet signature: file must start and end with PAR1 magic bytes."
        )


def _validate_xlsx_archive(path: Path, file_size: int) -> None:
    with path.open("rb") as fh:
        header = fh.read(4)
    if header not in (b"PK\x03\x04", b"PK\x05\x06"):
        raise UploadValidationError("Invalid XLSX signature: missing PK zip header.")

    try:
        with zipfile.ZipFile(path, mode="r") as zf:
            infos = zf.infolist()
            if len(infos) == 0:
                raise UploadValidationError("XLSX archive is empty.")
            if len(infos) > MAX_XLSX_ENTRIES:
                raise UploadValidationError(
                    f"XLSX archive exceeds max entry limit ({MAX_XLSX_ENTRIES})."
                )

            total_uncompressed = 0
            has_workbook = False
            for info in infos:
                name = info.filename
                if (
                    "\\" in name
                    or name.startswith("/")
                    or ".." in PurePosixPath(name).parts
                    or re.match(r"^[A-Za-z]:", name)
                ):
                    raise UploadValidationError(
                        f"XLSX archive contains unsafe entry path: '{name}'."
                    )

                if info.file_size < 0:
                    raise UploadValidationError("XLSX archive contains negative entry size.")

                total_uncompressed += info.file_size
                if total_uncompressed > MAX_XLSX_UNCOMPRESSED_BYTES:
                    raise UploadValidationError(
                        "XLSX uncompressed size exceeds safety ceiling (zip-bomb protection)."
                    )

                if name == "xl/workbook.xml":
                    has_workbook = True

                lower_name = name.lower()
                if lower_name.endswith((".xml", ".rels")):
                    # Check compressed/uncompressed ratio per XML member too
                    if (
                        info.file_size > 5 * 1024 * 1024
                        and info.compress_size > 0
                        and (info.file_size / info.compress_size) > MAX_XLSX_COMPRESSION_RATIO
                    ):
                        raise UploadValidationError(
                            f"XLSX member '{name}' exceeded safe compression ratio."
                        )
                    if info.file_size > MAX_XLSX_SINGLE_XML_CHECK_BYTES:
                        raise UploadValidationError(
                            f"XLSX XML member '{name}' exceeds safe scan size limit."
                        )
                    with zf.open(info, mode="r") as member:
                        overlap = b""
                        scanned = 0
                        while True:
                            chunk = member.read(256 * 1024)
                            if not chunk:
                                break
                            scanned += len(chunk)
                            if scanned > MAX_XLSX_SINGLE_XML_CHECK_BYTES:
                                raise UploadValidationError(
                                    f"XLSX member '{name}' expanded beyond declared size."
                                )
                            window = overlap + chunk
                            if _XML_DANGEROUS_RE.search(window):
                                raise UploadValidationError(
                                    "XLSX archive contains forbidden XML DOCTYPE or ENTITY."
                                )
                            overlap = window[-32:]

            if not has_workbook:
                raise UploadValidationError(
                    "Invalid XLSX archive: missing required xl/workbook.xml."
                )

            if file_size > 0 and total_uncompressed > 5 * 1024 * 1024:
                ratio = total_uncompressed / max(file_size, 1)
                if ratio > MAX_XLSX_COMPRESSION_RATIO:
                    raise UploadValidationError(
                        f"XLSX compression ratio ({ratio:.1f}x) exceeds safety limit."
                    )
    except zipfile.BadZipFile as exc:
        raise UploadValidationError("Uploaded XLSX file is corrupted or not a valid zip.") from exc


def _reject_binary_text_spoof(head: bytes, source_format: SourceFormat) -> None:
    if b"\x00" in head:
        raise UploadValidationError(
            f"Uploaded {source_format.upper()} file contains binary null bytes."
        )
    for sig, desc in _BINARY_SIGNATURES:
        if head.startswith(sig):
            raise UploadValidationError(
                f"Magic bytes match {desc}, not a text {source_format.upper()} dataset."
            )


def _detect_and_transcode_text(path: Path, staging_dir: Path) -> tuple[str, Path | None]:
    """Detect UTF-8 / UTF-8-BOM / Latin-1 (via charset-normalizer) and transcode if needed."""
    with path.open("rb") as fh:
        sample = fh.read(256 * 1024)

    if sample.startswith(codecs.BOM_UTF8):
        out_path = staging_dir / f"utf8_{uuid.uuid4().hex}{path.suffix}"
        _stream_transcode_to_utf8(path, out_path, source_encoding="utf-8-sig")
        return "utf-8-sig", out_path

    # Validate full file as strict UTF-8 streaming (fast path for standard UTF-8 files).
    decoder = codecs.getincrementaldecoder("utf-8")(errors="strict")
    is_valid_utf8 = True
    try:
        with path.open("rb") as fh:
            while True:
                chunk = fh.read(UPLOAD_CHUNK_BYTES)
                if not chunk:
                    decoder.decode(b"", final=True)
                    break
                decoder.decode(chunk, final=False)
    except UnicodeDecodeError:
        is_valid_utf8 = False

    if is_valid_utf8:
        return "utf-8", None

    # Fallback: detect encoding from sample; default safely to latin-1.
    best = from_bytes(sample).best()
    detected = best.encoding if best is not None and best.encoding else "latin-1"
    if detected.lower() in {"utf_8", "utf-8", "ascii"}:
        detected = "latin-1"

    out_path = staging_dir / f"utf8_{uuid.uuid4().hex}{path.suffix}"
    try:
        _stream_transcode_to_utf8(path, out_path, source_encoding=detected)
        return detected, out_path
    except UnicodeDecodeError:
        out_path.unlink(missing_ok=True)
        _stream_transcode_to_utf8(path, out_path, source_encoding="latin-1")
        return "latin-1", out_path


def _stream_transcode_to_utf8(src: Path, dst: Path, *, source_encoding: str) -> None:
    decoder = codecs.getincrementaldecoder(source_encoding)(errors="strict")
    try:
        with src.open("rb") as fin, dst.open("w", encoding="utf-8", newline="") as fout:
            while True:
                chunk = fin.read(UPLOAD_CHUNK_BYTES)
                if not chunk:
                    tail = decoder.decode(b"", final=True)
                    if tail:
                        fout.write(tail)
                    break
                text = decoder.decode(chunk, final=False)
                if text:
                    fout.write(text)
    except Exception:
        dst.unlink(missing_ok=True)
        raise


def validate_local_file(
    file_path: Path,
    original_filename: str,
    staging_dir: Path,
    *,
    max_bytes: int,
    file_sha256: str | None = None,
) -> ValidatedUpload:
    """Validate an already-staged local file (reused by upload endpoint and direct tests)."""
    safe_filename = sanitize_filename(original_filename)
    source_format = resolve_format(safe_filename)

    file_size = file_path.stat().st_size
    if file_size == 0:
        raise UploadValidationError("Uploaded file is empty (0 bytes).")
    if file_size > max_bytes:
        raise PayloadTooLargeError(
            f"Upload exceeded maximum allowed size of {max_bytes // (1024 * 1024)} MB."
        )

    digest = file_sha256
    if digest is None:
        h = hashlib.sha256()
        with file_path.open("rb") as fh:
            while True:
                chunk = fh.read(UPLOAD_CHUNK_BYTES)
                if not chunk:
                    break
                h.update(chunk)
        digest = h.hexdigest()

    if source_format == "parquet":
        _validate_parquet_magic(file_path, file_size)
        return ValidatedUpload(
            staged_path=file_path,
            original_filename=safe_filename,
            source_format="parquet",
            file_size_bytes=file_size,
            raw_file_sha256=digest,
            encoding="binary",
        )

    if source_format == "xlsx":
        _validate_xlsx_archive(file_path, file_size)
        return ValidatedUpload(
            staged_path=file_path,
            original_filename=safe_filename,
            source_format="xlsx",
            file_size_bytes=file_size,
            raw_file_sha256=digest,
            encoding="binary-xlsx",
        )

    with file_path.open("rb") as fh:
        head = fh.read(8192)
    _reject_binary_text_spoof(head, source_format)
    encoding, transcoded_path = _detect_and_transcode_text(file_path, staging_dir)

    return ValidatedUpload(
        staged_path=file_path,
        original_filename=safe_filename,
        source_format=source_format,
        file_size_bytes=file_size,
        raw_file_sha256=digest,
        encoding=encoding,
        transcoded_utf8_path=transcoded_path,
    )
