"""Windows-safe workspace storage, atomic Parquet writes, SQLite WAL, and DuckDB views."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import sqlite3
import threading
import time
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

import duckdb
import polars as pl

from engine.errors import InvalidRequestError, WorkspaceNotFoundError

WORKSPACE_ID_RE = re.compile(r"^[A-Za-z0-9_-]{4,64}$")
HASH_CHUNK_BYTES = 1024 * 1024


def utc_now_iso() -> str:
    """Return canonical ISO-8601 UTC timestamp string."""
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


def generate_workspace_id() -> str:
    """Generate an opaque, filesystem-safe UUID-backed workspace identifier."""
    return f"ws_{uuid.uuid4().hex[:16]}"


def validate_workspace_id(workspace_id: str) -> str:
    """Validate workspace ID strictly to block path traversal."""
    if not WORKSPACE_ID_RE.fullmatch(workspace_id):
        raise InvalidRequestError(
            "Invalid workspace identifier format.",
            code="invalid_workspace_id",
        )
    return workspace_id


def sha256_file(path: Path) -> str:
    """Compute SHA-256 hex digest using bounded streaming reads."""
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        while True:
            chunk = fh.read(HASH_CHUNK_BYTES)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


class _RWLock:
    """Lightweight writer-preferring reader/writer lock for per-workspace Windows safety."""

    def __init__(self) -> None:
        self._cond = threading.Condition(threading.Lock())
        self._readers = 0
        self._writer = False
        self._waiting_writers = 0

    @contextmanager
    def read_lock(self) -> Iterator[None]:
        with self._cond:
            while self._writer or self._waiting_writers > 0:
                self._cond.wait()
            self._readers += 1
        try:
            yield
        finally:
            with self._cond:
                self._readers -= 1
                if self._readers == 0:
                    self._cond.notify_all()

    @contextmanager
    def write_lock(self) -> Iterator[None]:
        with self._cond:
            self._waiting_writers += 1
            try:
                while self._writer or self._readers > 0:
                    self._cond.wait()
                self._writer = True
            finally:
                self._waiting_writers -= 1
        try:
            yield
        finally:
            with self._cond:
                self._writer = False
                self._cond.notify_all()


_LOCKS_GUARD = threading.Lock()
_WORKSPACE_LOCKS: dict[str, _RWLock] = {}


def get_workspace_lock(workspace_id: str) -> _RWLock:
    """Return process-scoped RWLock for a workspace."""
    with _LOCKS_GUARD:
        lock = _WORKSPACE_LOCKS.get(workspace_id)
        if lock is None:
            lock = _RWLock()
            _WORKSPACE_LOCKS[workspace_id] = lock
        return lock


def atomic_replace(src: Path, dst: Path, *, retries: int = 8) -> None:
    """Atomically move temp file over destination with brief Windows retry backoff."""
    delay = 0.02
    for attempt in range(retries):
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if attempt == retries - 1:
                raise
            time.sleep(delay)
            delay = min(delay * 2.0, 0.4)


def atomic_write_parquet_df(df: pl.DataFrame, target_path: Path) -> str:
    """Write DataFrame to temp Parquet file, swap atomically, and return SHA-256."""
    target_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = target_path.with_name(f".{target_path.name}.{uuid.uuid4().hex}.tmp")
    try:
        df.write_parquet(tmp_path, compression="zstd")
        digest = sha256_file(tmp_path)
        atomic_replace(tmp_path, target_path)
        return digest
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise


def atomic_sink_parquet(lf: pl.LazyFrame, target_path: Path) -> str:
    """Stream LazyFrame directly to Zstd Parquet temp file, swap atomically, return SHA-256."""
    target_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = target_path.with_name(f".{target_path.name}.{uuid.uuid4().hex}.tmp")
    try:
        lf.sink_parquet(tmp_path, compression="zstd")
        digest = sha256_file(tmp_path)
        atomic_replace(tmp_path, target_path)
        return digest
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise


@dataclass(frozen=True)
class WorkspacePaths:
    """Confined filesystem paths for a single local workspace."""

    workspace_id: str
    root_dir: Path
    workspace_dir: Path
    raw_parquet: Path
    cleaned_parquet: Path
    duckdb_file: Path
    meta_sqlite: Path
    source_xlsx: Path
    staging_dir: Path

    @classmethod
    def for_workspace(cls, workspace_root: Path, workspace_id: str) -> WorkspacePaths:
        wid = validate_workspace_id(workspace_id)
        resolved_root = workspace_root.expanduser().resolve()
        ws_dir = (resolved_root / wid).resolve()
        if not ws_dir.is_relative_to(resolved_root):
            raise InvalidRequestError(
                "Workspace path escaped configured root.",
                code="path_escape_blocked",
            )
        return cls(
            workspace_id=wid,
            root_dir=resolved_root,
            workspace_dir=ws_dir,
            raw_parquet=ws_dir / "raw.parquet",
            cleaned_parquet=ws_dir / "cleaned.parquet",
            duckdb_file=ws_dir / "workspace.duckdb",
            meta_sqlite=ws_dir / "meta.sqlite",
            source_xlsx=ws_dir / "source_original.xlsx",
            staging_dir=ws_dir / "_staging",
        )

    def ensure_dirs(self) -> None:
        self.workspace_dir.mkdir(parents=True, exist_ok=True)
        self.staging_dir.mkdir(parents=True, exist_ok=True)

    def require_exists(self) -> None:
        if not self.workspace_dir.is_dir() or not self.meta_sqlite.is_file():
            raise WorkspaceNotFoundError(f"Workspace '{self.workspace_id}' was not found.")


def _escape_sql_literal(value: str) -> str:
    return value.replace("'", "''")


def _parquet_view_sql(
    view_name: Literal["dataset_raw", "dataset_cleaned"], parquet_path: Path
) -> str:
    escaped_path = _escape_sql_literal(parquet_path.resolve().as_posix())
    if view_name == "dataset_raw":
        return (
            "CREATE OR REPLACE VIEW dataset_raw AS SELECT * FROM read_parquet('"
            + escaped_path
            + "')"
        )
    return (
        "CREATE OR REPLACE VIEW dataset_cleaned AS SELECT * FROM read_parquet('"
        + escaped_path
        + "')"
    )


def refresh_workspace_duckdb(paths: WorkspacePaths) -> None:
    """Create/update catalog views inside workspace.duckdb with a short-lived lock."""
    conn = duckdb.connect(str(paths.duckdb_file))
    try:
        if paths.raw_parquet.is_file():
            conn.execute(_parquet_view_sql("dataset_raw", paths.raw_parquet))
        if paths.cleaned_parquet.is_file():
            conn.execute(_parquet_view_sql("dataset_cleaned", paths.cleaned_parquet))
    finally:
        conn.close()


@contextmanager
def open_ephemeral_duckdb(
    paths: WorkspacePaths,
    *,
    view: Literal["raw", "cleaned", "both"] = "both",
    memory_limit_mb: int = 1024,
) -> Iterator[duckdb.DuckDBPyConnection]:
    """Open an isolated in-memory DuckDB connection reading Parquet views safely on Windows."""
    lock = get_workspace_lock(paths.workspace_id)
    with lock.read_lock():
        limit_str = f"{max(128, int(memory_limit_mb))}MB"
        conn = duckdb.connect(":memory:", config={"memory_limit": limit_str})
        try:
            if view in ("raw", "both") and paths.raw_parquet.is_file():
                conn.execute(_parquet_view_sql("dataset_raw", paths.raw_parquet))
            if view in ("cleaned", "both") and paths.cleaned_parquet.is_file():
                conn.execute(_parquet_view_sql("dataset_cleaned", paths.cleaned_parquet))
            yield conn
        finally:
            conn.close()


def _connect_meta(meta_path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(str(meta_path), timeout=5.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA synchronous = NORMAL")
    conn.execute("PRAGMA busy_timeout = 5000")
    return conn


def init_meta_db(paths: WorkspacePaths) -> None:
    """Initialize workspace SQLite metadata store."""
    conn = _connect_meta(paths.meta_sqlite)
    try:
        with conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS workspace_meta (
                    workspace_id TEXT PRIMARY KEY,
                    dataset_name TEXT NOT NULL,
                    source_format TEXT NOT NULL,
                    encoding TEXT NOT NULL,
                    file_size_bytes INTEGER NOT NULL,
                    raw_version_hash TEXT NOT NULL,
                    cleaned_version_hash TEXT,
                    selected_sheet TEXT,
                    available_sheets_json TEXT NOT NULL,
                    profile_raw_json TEXT NOT NULL,
                    profile_cleaned_json TEXT,
                    health_raw_json TEXT NOT NULL,
                    health_cleaned_json TEXT,
                    recipe_json TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS dashboards (
                    workspace_id TEXT PRIMARY KEY,
                    dataset_version_hash TEXT NOT NULL,
                    dashboard_json TEXT NOT NULL,
                    fact_check_json TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS chat_turns (
                    turn_id TEXT PRIMARY KEY,
                    session_id TEXT NOT NULL,
                    workspace_id TEXT NOT NULL,
                    role TEXT NOT NULL,
                    turn_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS pinned_widgets (
                    workspace_id TEXT NOT NULL,
                    chart_id TEXT NOT NULL,
                    chart_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    PRIMARY KEY (workspace_id, chart_id)
                )
                """
            )
    finally:
        conn.close()


def save_workspace_meta(
    paths: WorkspacePaths,
    *,
    dataset_name: str,
    source_format: str,
    encoding: str,
    file_size_bytes: int,
    raw_version_hash: str,
    cleaned_version_hash: str | None,
    selected_sheet: str | None,
    available_sheets: list[str],
    profile_raw_json: str,
    profile_cleaned_json: str | None,
    health_raw_json: str,
    health_cleaned_json: str | None,
    recipe_json: str | None,
) -> None:
    """Upsert workspace metadata atomically in short-lived SQLite transaction."""
    init_meta_db(paths)
    now = utc_now_iso()
    conn = _connect_meta(paths.meta_sqlite)
    try:
        with conn:
            conn.execute(
                """
                INSERT INTO workspace_meta (
                    workspace_id, dataset_name, source_format, encoding, file_size_bytes,
                    raw_version_hash, cleaned_version_hash, selected_sheet, available_sheets_json,
                    profile_raw_json, profile_cleaned_json, health_raw_json, health_cleaned_json,
                    recipe_json, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(workspace_id) DO UPDATE SET
                    dataset_name = excluded.dataset_name,
                    source_format = excluded.source_format,
                    encoding = excluded.encoding,
                    file_size_bytes = excluded.file_size_bytes,
                    raw_version_hash = excluded.raw_version_hash,
                    cleaned_version_hash = excluded.cleaned_version_hash,
                    selected_sheet = excluded.selected_sheet,
                    available_sheets_json = excluded.available_sheets_json,
                    profile_raw_json = excluded.profile_raw_json,
                    profile_cleaned_json = excluded.profile_cleaned_json,
                    health_raw_json = excluded.health_raw_json,
                    health_cleaned_json = excluded.health_cleaned_json,
                    recipe_json = excluded.recipe_json,
                    updated_at = excluded.updated_at
                """,
                (
                    paths.workspace_id,
                    dataset_name,
                    source_format,
                    encoding,
                    file_size_bytes,
                    raw_version_hash,
                    cleaned_version_hash,
                    selected_sheet,
                    json.dumps(available_sheets),
                    profile_raw_json,
                    profile_cleaned_json,
                    health_raw_json,
                    health_cleaned_json,
                    recipe_json,
                    now,
                    now,
                ),
            )
    finally:
        conn.close()


def load_workspace_meta(paths: WorkspacePaths) -> dict[str, object]:
    """Load persisted workspace metadata row as dict."""
    paths.require_exists()
    conn = _connect_meta(paths.meta_sqlite)
    try:
        row = conn.execute(
            "SELECT * FROM workspace_meta WHERE workspace_id = ?",
            (paths.workspace_id,),
        ).fetchone()
        if row is None:
            raise WorkspaceNotFoundError(f"Workspace '{paths.workspace_id}' metadata missing.")
        return dict(row)
    finally:
        conn.close()


def update_cleaned_meta(
    paths: WorkspacePaths,
    *,
    cleaned_version_hash: str,
    profile_cleaned_json: str,
    health_cleaned_json: str,
    recipe_json: str,
) -> None:
    """Update cleaned snapshot metadata after recipe materialization."""
    now = utc_now_iso()
    conn = _connect_meta(paths.meta_sqlite)
    try:
        with conn:
            conn.execute(
                """
                UPDATE workspace_meta
                SET cleaned_version_hash = ?,
                    profile_cleaned_json = ?,
                    health_cleaned_json = ?,
                    recipe_json = ?,
                    updated_at = ?
                WHERE workspace_id = ?
                """,
                (
                    cleaned_version_hash,
                    profile_cleaned_json,
                    health_cleaned_json,
                    recipe_json,
                    now,
                    paths.workspace_id,
                ),
            )
    finally:
        conn.close()


def _extract_workspace_summary(conn: sqlite3.Connection) -> dict[str, object] | None:
    row = conn.execute(
        """
        SELECT workspace_id, dataset_name, source_format, file_size_bytes,
               raw_version_hash, cleaned_version_hash, selected_sheet,
               available_sheets_json, profile_cleaned_json, profile_raw_json,
               health_cleaned_json, health_raw_json, created_at, updated_at
        FROM workspace_meta
        LIMIT 1
        """
    ).fetchone()
    if row is None:
        return None
    item: dict[str, object] = {
        "workspace_id": row["workspace_id"],
        "dataset_name": row["dataset_name"],
        "source_format": row["source_format"],
        "file_size_bytes": row["file_size_bytes"],
        "raw_version_hash": row["raw_version_hash"],
        "cleaned_version_hash": row["cleaned_version_hash"],
        "selected_sheet": row["selected_sheet"],
        "available_sheets": json.loads(str(row["available_sheets_json"])),
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
        "row_count": None,
        "column_count": None,
        "health_score": None,
        "health_grade": None,
        "has_dashboard": False,
        "pinned_count": 0,
    }
    prof_raw = row["profile_cleaned_json"] or row["profile_raw_json"]
    if prof_raw:
        try:
            p_obj = json.loads(str(prof_raw))
            item["row_count"] = int(p_obj.get("row_count", 0))
            item["column_count"] = int(p_obj.get("column_count", 0))
        except (ValueError, TypeError):
            pass
    hlth_raw = row["health_cleaned_json"] or row["health_raw_json"]
    if hlth_raw:
        try:
            h_obj = json.loads(str(hlth_raw))
            item["health_score"] = float(h_obj.get("overall_score", 0.0))
            item["health_grade"] = str(h_obj.get("grade", "")) or None
        except (ValueError, TypeError):
            pass
    try:
        dash_row = conn.execute("SELECT 1 FROM dashboards LIMIT 1").fetchone()
        item["has_dashboard"] = dash_row is not None
    except sqlite3.Error:
        pass
    try:
        pin_row = conn.execute("SELECT COUNT(*) FROM pinned_widgets").fetchone()
        item["pinned_count"] = int(pin_row[0]) if pin_row else 0
    except sqlite3.Error:
        pass
    return item


def list_workspaces(workspace_root: Path) -> list[dict[str, object]]:
    """Enumerate valid local workspaces sorted by most recently updated."""
    resolved_root = workspace_root.expanduser().resolve()
    if not resolved_root.is_dir():
        return []
    entries: list[dict[str, object]] = []
    for child in resolved_root.iterdir():
        if (
            not child.is_dir()
            or child.name.startswith("_")
            or not WORKSPACE_ID_RE.fullmatch(child.name)
        ):
            continue
        meta_file = child / "meta.sqlite"
        if not meta_file.is_file():
            continue
        try:
            conn = _connect_meta(meta_file)
            try:
                summary = _extract_workspace_summary(conn)
                if summary is not None:
                    entries.append(summary)
            finally:
                conn.close()
        except sqlite3.Error:
            continue
    entries.sort(key=lambda r: str(r.get("updated_at", "")), reverse=True)
    return entries


def get_workspace_summary(paths: WorkspacePaths) -> dict[str, object]:
    """Return enriched summary metadata for a single workspace."""
    paths.require_exists()
    conn = _connect_meta(paths.meta_sqlite)
    try:
        summary = _extract_workspace_summary(conn)
        if summary is None:
            raise WorkspaceNotFoundError(f"Workspace '{paths.workspace_id}' metadata missing.")
        return summary
    finally:
        conn.close()


def rename_workspace(paths: WorkspacePaths, *, new_name: str) -> dict[str, object]:
    """Safely rename a workspace display name and bump updated_at."""
    cleaned = new_name.strip()
    if not cleaned or len(cleaned) > 120:
        raise InvalidRequestError(
            "Workspace name must be between 1 and 120 characters.",
            code="invalid_workspace_name",
        )
    paths.require_exists()
    lock = get_workspace_lock(paths.workspace_id)
    with lock.write_lock():
        now = utc_now_iso()
        conn = _connect_meta(paths.meta_sqlite)
        try:
            with conn:
                cur = conn.execute(
                    "UPDATE workspace_meta SET dataset_name = ?, updated_at = ? "
                    "WHERE workspace_id = ?",
                    (cleaned, now, paths.workspace_id),
                )
                if cur.rowcount == 0:
                    raise WorkspaceNotFoundError(
                        f"Workspace '{paths.workspace_id}' metadata missing."
                    )
            summary = _extract_workspace_summary(conn)
            if summary is None:
                raise WorkspaceNotFoundError(f"Workspace '{paths.workspace_id}' metadata missing.")
            return summary
        finally:
            conn.close()


def delete_workspace(paths: WorkspacePaths, *, retries: int = 8) -> None:
    """Safely delete a workspace directory on Windows with write-lock and retry backoff."""
    paths.require_exists()
    if not paths.workspace_dir.is_relative_to(paths.root_dir):
        raise InvalidRequestError(
            "Workspace path escaped configured root.",
            code="path_escape_blocked",
        )
    lock = get_workspace_lock(paths.workspace_id)
    with lock.write_lock():
        delay = 0.05
        for attempt in range(retries):
            try:
                shutil.rmtree(paths.workspace_dir)
                break
            except (PermissionError, OSError):
                if attempt == retries - 1:
                    raise
                time.sleep(delay)
                delay = min(delay * 2.0, 0.5)
    with _LOCKS_GUARD:
        _WORKSPACE_LOCKS.pop(paths.workspace_id, None)


def save_dashboard_spec(
    paths: WorkspacePaths,
    *,
    dataset_version_hash: str,
    dashboard_json: str,
    fact_check_json: str | None = None,
) -> None:
    """Persist validated DashboardSpec and fact-check report inside meta.sqlite."""
    init_meta_db(paths)
    now = utc_now_iso()
    conn = _connect_meta(paths.meta_sqlite)
    try:
        with conn:
            conn.execute(
                """
                INSERT INTO dashboards (
                    workspace_id, dataset_version_hash, dashboard_json,
                    fact_check_json, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(workspace_id) DO UPDATE SET
                    dataset_version_hash = excluded.dataset_version_hash,
                    dashboard_json = excluded.dashboard_json,
                    fact_check_json = excluded.fact_check_json,
                    updated_at = excluded.updated_at
                """,
                (
                    paths.workspace_id,
                    dataset_version_hash,
                    dashboard_json,
                    fact_check_json,
                    now,
                    now,
                ),
            )
    finally:
        conn.close()


def load_dashboard_spec(paths: WorkspacePaths) -> dict[str, object] | None:
    """Load persisted DashboardSpec row or return None if not yet generated."""
    paths.require_exists()
    init_meta_db(paths)
    conn = _connect_meta(paths.meta_sqlite)
    try:
        row = conn.execute(
            """
            SELECT workspace_id, dataset_version_hash, dashboard_json,
                   fact_check_json, created_at, updated_at
            FROM dashboards
            WHERE workspace_id = ?
            """,
            (paths.workspace_id,),
        ).fetchone()
        return dict(row) if row is not None else None
    finally:
        conn.close()


def save_chat_turn(
    paths: WorkspacePaths,
    *,
    turn_id: str,
    session_id: str,
    role: str,
    turn_json: str,
    created_at: str,
) -> None:
    """Persist a single verified ChatTurn into workspace SQLite metadata."""
    init_meta_db(paths)
    conn = _connect_meta(paths.meta_sqlite)
    try:
        with conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO chat_turns (
                    turn_id, session_id, workspace_id, role, turn_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?)
                """,
                (turn_id, session_id, paths.workspace_id, role, turn_json, created_at),
            )
    finally:
        conn.close()


def load_chat_history(
    paths: WorkspacePaths,
    *,
    session_id: str | None = None,
    limit: int = 100,
) -> list[str]:
    """Load persisted ChatTurn JSON strings ordered chronologically."""
    paths.require_exists()
    init_meta_db(paths)
    conn = _connect_meta(paths.meta_sqlite)
    try:
        if session_id:
            rows = conn.execute(
                """
                SELECT turn_json FROM chat_turns
                WHERE workspace_id = ? AND session_id = ?
                ORDER BY created_at ASC, rowid ASC
                LIMIT ?
                """,
                (paths.workspace_id, session_id, max(1, min(500, limit))),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT turn_json FROM chat_turns
                WHERE workspace_id = ?
                ORDER BY created_at ASC, rowid ASC
                LIMIT ?
                """,
                (paths.workspace_id, max(1, min(500, limit))),
            ).fetchall()
        return [str(r[0]) for r in rows]
    finally:
        conn.close()


def save_pinned_widget(paths: WorkspacePaths, *, chart_id: str, chart_json: str) -> None:
    """Persist a pinned ChartSpec so it survives reloads and responds to cross-filters."""
    init_meta_db(paths)
    conn = _connect_meta(paths.meta_sqlite)
    try:
        with conn:
            conn.execute(
                """
                INSERT INTO pinned_widgets (workspace_id, chart_id, chart_json, created_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(workspace_id, chart_id) DO UPDATE SET
                    chart_json = excluded.chart_json
                """,
                (paths.workspace_id, chart_id, chart_json, utc_now_iso()),
            )
    finally:
        conn.close()


def delete_pinned_widget(paths: WorkspacePaths, *, chart_id: str) -> bool:
    """Delete a pinned widget by chart_id and return True if removed."""
    paths.require_exists()
    init_meta_db(paths)
    conn = _connect_meta(paths.meta_sqlite)
    try:
        with conn:
            cur = conn.execute(
                "DELETE FROM pinned_widgets WHERE workspace_id = ? AND chart_id = ?",
                (paths.workspace_id, chart_id),
            )
            return cur.rowcount > 0
    finally:
        conn.close()


def load_pinned_widgets(paths: WorkspacePaths) -> list[str]:
    """Load persisted pinned ChartSpec JSON payloads ordered by creation."""
    paths.require_exists()
    init_meta_db(paths)
    conn = _connect_meta(paths.meta_sqlite)
    try:
        rows = conn.execute(
            """
            SELECT chart_json FROM pinned_widgets
            WHERE workspace_id = ?
            ORDER BY created_at ASC, rowid ASC
            """,
            (paths.workspace_id,),
        ).fetchall()
        return [str(r[0]) for r in rows]
    finally:
        conn.close()
