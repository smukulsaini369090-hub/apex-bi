"""Defense-in-depth DuckDB SQL sandbox with sqlglot AST validation, locking, and cache."""

from __future__ import annotations

import hashlib
import json
import math
import re
import threading
import time
import uuid
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Literal

import duckdb
import polars as pl
import sqlglot
from sqlglot import exp
from sqlglot.errors import ParseError, SqlglotError

from contracts.models import (
    GlobalFilter,
    JsonScalar,
    LineageMeta,
    QueryColumn,
    QueryRequest,
    VerifiedQueryResult,
)
from engine.errors import (
    InvalidRequestError,
    QueryExecutionError,
    QueryTimeoutError,
    SecurityViolationError,
)
from engine.storage import (
    WorkspacePaths,
    atomic_replace,
    get_workspace_lock,
    load_workspace_meta,
    utc_now_iso,
)

ALLOWED_VIEWS = frozenset({"dataset_cleaned", "dataset_raw"})
ALLOWED_ROOT_NODES = (exp.Select, exp.Union, exp.Intersect, exp.Except)

FORBIDDEN_AST_NODE_NAMES = frozenset(
    {
        "Alter",
        "Attach",
        "Command",
        "Copy",
        "Create",
        "Delete",
        "Detach",
        "Drop",
        "Export",
        "Import",
        "Insert",
        "Install",
        "Load",
        "Merge",
        "Pragma",
        "ReadCSV",
        "ReadParquet",
        "Set",
        "Transaction",
        "TruncateTable",
        "Update",
        "Use",
    }
)

BLOCKED_FUNCTIONS = frozenset(
    {
        "read_csv",
        "read_csv_auto",
        "read_parquet",
        "parquet_scan",
        "read_json",
        "read_json_auto",
        "read_json_objects",
        "read_ndjson",
        "read_ndjson_auto",
        "read_ndjson_objects",
        "read_text",
        "read_blob",
        "glob",
        "httpfs",
        "http_get",
        "http_post",
        "sqlite_scan",
        "sqlite_attach",
        "postgres_scan",
        "postgres_attach",
        "mysql_scan",
        "mysql_attach",
        "iceberg_scan",
        "delta_scan",
        "excel_scan",
        "st_read",
        "sniff_csv",
        "getenv",
        "current_setting",
        "copy_database",
        "export_database",
        "import_database",
        "install",
        "load",
        "attach",
        "detach",
        "checkpoint",
        "force_checkpoint",
        "enable_profiling",
        "query",
        "query_table",
        "system",
        "shell",
    }
)
BLOCKED_FUNCTION_PREFIXES = (
    "read_",
    "sqlite_",
    "postgres_",
    "mysql_",
    "http",
    "s3_",
    "azure_",
    "gcs_",
    "pragma_",
    "duckdb_",
    "export_",
    "import_",
    "install_",
    "load_",
)

_FORBIDDEN_LEADING_KEYWORDS = frozenset(
    {
        "alter",
        "attach",
        "call",
        "copy",
        "create",
        "delete",
        "detach",
        "drop",
        "export",
        "grant",
        "import",
        "insert",
        "install",
        "load",
        "merge",
        "pragma",
        "revoke",
        "set",
        "truncate",
        "update",
        "use",
    }
)
_WINDOWS_PATH_RE = re.compile(r"[A-Za-z]:[\\/][^\s'\"]+")
_POSIX_TMP_RE = re.compile(r"/(?:tmp|var|etc|home|Users|mnt)/[^\s'\"]+")
_MAX_CACHE_FILES = 200


def _sanitize_error_message(message: str, paths: WorkspacePaths | None = None) -> str:
    """Strip host filesystem paths from DuckDB errors before returning to callers."""
    cleaned = message
    if paths is not None:
        for candidate in (
            str(paths.workspace_dir),
            paths.workspace_dir.as_posix(),
            str(paths.root_dir),
            paths.root_dir.as_posix(),
        ):
            cleaned = cleaned.replace(candidate, "<workspace>")
    cleaned = _WINDOWS_PATH_RE.sub("<path>", cleaned)
    cleaned = _POSIX_TMP_RE.sub("<path>", cleaned)
    return cleaned[:400]


def _escape_sql_literal(value: str) -> str:
    return value.replace("'", "''")


def _quote_ident(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _to_json_scalar(value: object) -> JsonScalar:
    if value is None or isinstance(value, (str, bool, int)):
        return value
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, Decimal):
        num = float(value)
        return num if math.isfinite(num) else None
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    return str(value)


def _check_function_name(raw_name: str) -> None:
    lower = raw_name.strip().lower()
    if not lower:
        return
    if lower in BLOCKED_FUNCTIONS or lower.startswith(BLOCKED_FUNCTION_PREFIXES):
        raise SecurityViolationError(
            f"SQL function '{lower}' is blocked by the security sandbox.",
            code="sql_function_blocked",
        )


def validate_sql_ast(sql: str) -> tuple[str, int]:
    """Validate SQL strictly as a single read-only SELECT/WITH AST in DuckDB dialect.

    Returns ``(normalized_sql, placeholder_count)``.
    """
    if not sql or not sql.strip():
        raise InvalidRequestError("SQL query must not be empty.", code="empty_sql")
    if "\x00" in sql:
        raise SecurityViolationError("SQL query contains null bytes.", code="sql_null_byte")
    if len(sql) > 20_000:
        raise InvalidRequestError("SQL query exceeds maximum length (20,000 chars).")

    first_token_match = re.match(r"^\s*(?:--[^\n]*\n\s*|/\*.*?\*/\s*)*([A-Za-z_]+)", sql, re.DOTALL)
    if first_token_match and first_token_match.group(1).lower() in _FORBIDDEN_LEADING_KEYWORDS:
        raise SecurityViolationError(
            f"SQL statement '{first_token_match.group(1).upper()}' is forbidden.",
            code="sql_statement_type_blocked",
        )

    try:
        statements = [stmt for stmt in sqlglot.parse(sql, read="duckdb") if stmt is not None]
    except (ParseError, SqlglotError) as exc:
        raise InvalidRequestError(f"SQL syntax error: {exc}", code="sql_syntax_error") from exc

    if len(statements) == 0:
        raise InvalidRequestError("SQL query contains no executable statement.", code="empty_sql")
    if len(statements) > 1:
        raise SecurityViolationError(
            "Multi-statement SQL queries are forbidden.",
            code="sql_multi_statement_blocked",
        )

    root = statements[0]
    if not isinstance(root, ALLOWED_ROOT_NODES):
        raise SecurityViolationError(
            f"Only read-only SELECT/WITH queries are allowed (got {type(root).__name__}).",
            code="sql_statement_type_blocked",
        )

    cte_names = {cte.alias_or_name.lower() for cte in root.find_all(exp.CTE) if cte.alias_or_name}
    allowed_tables = ALLOWED_VIEWS | cte_names
    placeholder_count = 0

    for node in root.walk():
        node_type_name = type(node).__name__
        if node_type_name in FORBIDDEN_AST_NODE_NAMES:
            raise SecurityViolationError(
                f"Forbidden SQL construct detected: {node_type_name}.",
                code="sql_construct_blocked",
            )

        if isinstance(node, exp.Placeholder):
            placeholder_count += 1
            continue

        if isinstance(node, exp.Table):
            if node.catalog or node.db:
                raise SecurityViolationError(
                    "Qualified external schema/catalog references are forbidden.",
                    code="sql_catalog_blocked",
                )
            table_name = node.name.strip().lower()
            if not table_name:
                continue
            if table_name not in allowed_tables:
                raise SecurityViolationError(
                    f"Unauthorized table reference '{node.name}'. "
                    "Allowed views: dataset_cleaned, dataset_raw.",
                    code="sql_table_blocked",
                )

        if isinstance(node, exp.Anonymous):
            _check_function_name(node.name)
        elif isinstance(node, exp.Func):
            sql_name = getattr(node, "sql_name", None)
            if callable(sql_name):
                name_val = sql_name()
                if isinstance(name_val, str):
                    _check_function_name(name_val)

    normalized_sql = root.sql(dialect="duckdb").strip().rstrip(";").strip()
    return normalized_sql, placeholder_count


def _build_filter_clause(
    filters: list[GlobalFilter],
    valid_columns: set[str],
) -> tuple[str, list[object]]:
    """Build parameterized WHERE predicate for active global cross-filters."""
    if not filters:
        return "", []
    clauses: list[str] = []
    bindings: list[object] = []

    for flt in filters:
        if flt.column not in valid_columns:
            raise InvalidRequestError(f"Unknown filter column '{flt.column}'.")
        ident = _quote_ident(flt.column)
        op = flt.operator
        vals = flt.values
        if op == "eq":
            clauses.append(f"{ident} = ?")
            bindings.append(vals[0])
        elif op == "neq":
            clauses.append(f"{ident} != ?")
            bindings.append(vals[0])
        elif op in ("in", "not_in"):
            placeholders = ", ".join("?" for _ in vals)
            kw = "IN" if op == "in" else "NOT IN"
            clauses.append(f"{ident} {kw} ({placeholders})")
            bindings.extend(vals)
        elif op == "gt":
            clauses.append(f"{ident} > ?")
            bindings.append(vals[0])
        elif op == "gte":
            clauses.append(f"{ident} >= ?")
            bindings.append(vals[0])
        elif op == "lt":
            clauses.append(f"{ident} < ?")
            bindings.append(vals[0])
        elif op == "lte":
            clauses.append(f"{ident} <= ?")
            bindings.append(vals[0])
        elif op == "between":
            if len(vals) < 2:
                raise InvalidRequestError("Operator 'between' requires two boundary values.")
            clauses.append(f"{ident} BETWEEN ? AND ?")
            bindings.extend([vals[0], vals[1]])
        elif op == "contains":
            clauses.append(f"CAST({ident} AS VARCHAR) ILIKE ?")
            bindings.append(f"%{vals[0]}%")

    return " WHERE " + " AND ".join(clauses), bindings


def _cache_key(
    *,
    normalized_sql: str,
    params: list[JsonScalar],
    target_view: Literal["dataset_cleaned", "dataset_raw"],
    limit: int,
    version_hash: str,
    filters: list[GlobalFilter],
) -> str:
    payload = {
        "sql": normalized_sql,
        "params": params,
        "view": target_view,
        "limit": limit,
        "dataset_version_hash": version_hash,
        "active_filters": [f.model_dump() for f in filters],
    }
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _prune_cache(cache_dir: Path) -> None:
    files = sorted(cache_dir.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
    for stale in files[_MAX_CACHE_FILES:]:
        stale.unlink(missing_ok=True)


def _load_cached_result(cache_path: Path) -> VerifiedQueryResult | None:
    if not cache_path.is_file():
        return None
    try:
        cached = VerifiedQueryResult.model_validate_json(cache_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    updated_lineage = cached.lineage.model_copy(
        update={"cache_hit": True, "executed_at": utc_now_iso()}
    )
    return cached.model_copy(update={"lineage": updated_lineage})


def _save_cached_result(cache_path: Path, result: VerifiedQueryResult) -> None:
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = cache_path.with_name(f".{cache_path.name}.{uuid.uuid4().hex}.tmp")
    try:
        tmp_path.write_text(result.model_dump_json(), encoding="utf-8")
        atomic_replace(tmp_path, cache_path)
        _prune_cache(cache_path.parent)
    except OSError:
        tmp_path.unlink(missing_ok=True)


def _create_sandboxed_duckdb(
    paths: WorkspacePaths,
    *,
    memory_limit_mb: int,
) -> duckdb.DuckDBPyConnection:
    """Create locked-down in-memory DuckDB connection exposing only workspace Parquet views.

    Empirically verified on DuckDB 2.0.1: setting ``allowed_paths`` followed by
    ``enable_external_access = false`` and ``lock_configuration = true`` allows
    reading the pre-registered workspace views while blocking arbitrary filesystem
    and network operations inside the engine itself.
    """
    cfg: dict[str, str | bool | int] = {
        "memory_limit": f"{max(128, int(memory_limit_mb))}MB",
        "autoinstall_known_extensions": False,
        "autoload_known_extensions": False,
        "allow_community_extensions": False,
        "threads": 4,
    }
    conn = duckdb.connect(":memory:", config=cfg)
    allowed_paths: list[str] = []

    if paths.raw_parquet.is_file():
        raw_posix = _escape_sql_literal(paths.raw_parquet.resolve().as_posix())
        allowed_paths.append(raw_posix)
        conn.execute("CREATE VIEW dataset_raw AS SELECT * FROM read_parquet('" + raw_posix + "')")
    if paths.cleaned_parquet.is_file():
        clean_posix = _escape_sql_literal(paths.cleaned_parquet.resolve().as_posix())
        allowed_paths.append(clean_posix)
        conn.execute(
            "CREATE VIEW dataset_cleaned AS SELECT * FROM read_parquet('" + clean_posix + "')"
        )

    if allowed_paths:
        quoted = ", ".join("'" + p + "'" for p in allowed_paths)
        conn.execute("SET allowed_paths = [" + quoted + "]")

    conn.execute("SET enable_external_access = false")
    conn.execute("SET lock_configuration = true")
    return conn


def execute_sandboxed_sql(
    paths: WorkspacePaths,
    req: QueryRequest,
    *,
    max_rows_cap: int = 10_000,
    memory_limit_mb: int = 1024,
) -> VerifiedQueryResult:
    """Validate, cache, execute (with watchdog timeout), and return lineage-bound SQL results."""
    meta = load_workspace_meta(paths)
    normalized_sql, placeholder_count = validate_sql_ast(req.sql)

    if placeholder_count != len(req.params):
        raise InvalidRequestError(
            f"Query expects {placeholder_count} bound parameter(s), received {len(req.params)}.",
            code="sql_param_mismatch",
        )

    effective_limit = min(req.limit, max_rows_cap)
    version_hash = str(
        meta["cleaned_version_hash"]
        if req.target_view == "dataset_cleaned" and meta.get("cleaned_version_hash")
        else meta["raw_version_hash"]
    )
    cache_id = _cache_key(
        normalized_sql=normalized_sql,
        params=req.params,
        target_view=req.target_view,
        limit=effective_limit,
        version_hash=version_hash,
        filters=req.active_filters,
    )
    cache_path = paths.workspace_dir / "cache" / f"{cache_id}.json"

    if req.use_cache:
        hit = _load_cached_result(cache_path)
        if hit is not None:
            return hit

    lock = get_workspace_lock(paths.workspace_id)
    with lock.read_lock():
        conn = _create_sandboxed_duckdb(paths, memory_limit_mb=memory_limit_mb)
        timed_out = threading.Event()

        def _interrupt() -> None:
            timed_out.set()
            try:
                conn.interrupt()
            except Exception:
                return

        timer = threading.Timer(req.timeout_ms / 1000.0, _interrupt)
        timer.daemon = True
        t0 = time.perf_counter()

        try:
            # Verify schema columns and optionally apply parameterized global cross-filters.
            describe_sql = (
                "DESCRIBE dataset_cleaned"
                if req.target_view == "dataset_cleaned"
                else "DESCRIBE dataset_raw"
            )
            count_sql = (
                "SELECT COUNT(*) FROM dataset_cleaned"
                if req.target_view == "dataset_cleaned"
                else "SELECT COUNT(*) FROM dataset_raw"
            )
            view_schema = conn.execute(describe_sql).fetchall()
            valid_cols = {str(row[0]) for row in view_schema}
            rows_scanned = int(conn.execute(count_sql).fetchone()[0])

            filter_sql, filter_params = _build_filter_clause(req.active_filters, valid_cols)
            exec_sql = normalized_sql
            exec_params: list[object] = list(req.params)

            if filter_sql:
                if req.target_view == "dataset_cleaned":
                    base_sql = (
                        "CREATE TEMP TABLE _apex_filtered AS "
                        "SELECT * FROM dataset_cleaned" + filter_sql
                    )
                    conn.execute(base_sql, filter_params)
                    conn.execute("DROP VIEW dataset_cleaned")
                    conn.execute("CREATE VIEW dataset_cleaned AS SELECT * FROM _apex_filtered")
                else:
                    base_sql = (
                        "CREATE TEMP TABLE _apex_filtered AS SELECT * FROM dataset_raw" + filter_sql
                    )
                    conn.execute(base_sql, filter_params)
                    conn.execute("DROP VIEW dataset_raw")
                    conn.execute("CREATE VIEW dataset_raw AS SELECT * FROM _apex_filtered")

            capped_sql = (
                "SELECT * FROM (" + exec_sql + ") AS _apex_subq LIMIT " + str(effective_limit + 1)
            )
            timer.start()
            cursor = conn.execute(capped_sql, exec_params)
            col_names = [desc[0] for desc in (cursor.description or [])]
            col_types = [str(desc[1]) for desc in (cursor.description or [])]
            raw_rows = cursor.fetchall()
        except duckdb.InterruptException as exc:
            raise QueryTimeoutError(
                f"SQL query exceeded timeout of {req.timeout_ms}ms and was interrupted."
            ) from exc
        except duckdb.PermissionException as exc:
            raise SecurityViolationError(
                _sanitize_error_message(str(exc), paths),
                code="sql_permission_denied",
            ) from exc
        except duckdb.Error as exc:
            if timed_out.is_set():
                raise QueryTimeoutError(
                    f"SQL query exceeded timeout of {req.timeout_ms}ms and was interrupted."
                ) from exc
            raise QueryExecutionError(
                _sanitize_error_message(str(exc), paths),
                code="sql_execution_error",
            ) from exc
        finally:
            timer.cancel()
            conn.close()

    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    truncated = len(raw_rows) > effective_limit
    limited_rows = raw_rows[:effective_limit]

    rows: list[dict[str, JsonScalar]] = [
        {col_names[idx]: _to_json_scalar(val) for idx, val in enumerate(row_tuple)}
        for row_tuple in limited_rows
    ]
    nulls_excluded = sum(1 for row in rows for val in row.values() if val is None)

    result = VerifiedQueryResult(
        columns=[
            QueryColumn(name=name, dtype=dtype)
            for name, dtype in zip(col_names, col_types, strict=True)
        ],
        rows=rows,
        row_count=len(rows),
        truncated=truncated,
        summary_stats={"limit_applied": effective_limit, "target_view": req.target_view},
        lineage=LineageMeta(
            query_id=f"q_sql_{uuid.uuid4().hex[:12]}",
            engine="duckdb",
            code=normalized_sql,
            code_language="sql",
            rows_scanned=rows_scanned,
            rows_returned=len(rows),
            nulls_excluded=nulls_excluded,
            execution_ms=elapsed_ms,
            dataset_version_hash=version_hash,
            cache_hit=False,
            executed_at=utc_now_iso(),
        ),
    )
    if req.use_cache:
        _save_cached_result(cache_path, result)
    return result


def load_filtered_polars_df(
    paths: WorkspacePaths,
    *,
    columns: list[str] | None = None,
    target_view: Literal["dataset_cleaned", "dataset_raw"] = "dataset_cleaned",
    active_filters: list[GlobalFilter] | None = None,
    max_rows: int = 200_000,
    memory_limit_mb: int = 1024,
) -> tuple[pl.DataFrame, int, str]:
    """Load strictly allowlisted columns from locked DuckDB into Polars with bound filters."""
    meta = load_workspace_meta(paths)
    use_raw = target_view == "dataset_raw"
    version_hash = str(
        meta["raw_version_hash"]
        if use_raw
        else (meta.get("cleaned_version_hash") or meta["raw_version_hash"])
    )

    conn = _create_sandboxed_duckdb(paths, memory_limit_mb=memory_limit_mb)
    try:
        describe_sql = "DESCRIBE dataset_raw" if use_raw else "DESCRIBE dataset_cleaned"
        schema_rows = conn.execute(describe_sql).fetchall()
        ordered_cols = [str(r[0]) for r in schema_rows]
        valid_cols = set(ordered_cols)
        selected = ordered_cols if columns is None else list(columns)
        if not selected:
            raise InvalidRequestError("At least one column must be requested.")
        for col in selected:
            if col not in valid_cols:
                raise InvalidRequestError(
                    f"Unknown column '{col}'.",
                    code="invalid_column",
                )
        filter_sql, filter_params = _build_filter_clause(active_filters or [], valid_cols)
        count_sql = (
            "SELECT COUNT(*) FROM dataset_raw" + filter_sql
            if use_raw
            else "SELECT COUNT(*) FROM dataset_cleaned" + filter_sql
        )
        rows_scanned = int(conn.execute(count_sql, filter_params).fetchone()[0])

        select_list = ", ".join(_quote_ident(c) for c in selected)
        safe_limit = max(1, min(int(max_rows), 500_000))
        view_ident = "dataset_raw" if use_raw else "dataset_cleaned"
        data_sql = f"SELECT {select_list} FROM {view_ident}{filter_sql} LIMIT ?"
        raw_rows = conn.execute(data_sql, [*filter_params, safe_limit]).fetchall()
    finally:
        conn.close()

    if not raw_rows:
        return pl.DataFrame({c: [] for c in selected}), rows_scanned, version_hash

    col_data: dict[str, list[object]] = {c: [] for c in selected}
    for row in raw_rows:
        for idx, col in enumerate(selected):
            val = row[idx]
            if isinstance(val, Decimal):
                col_data[col].append(float(val))
            elif isinstance(val, (date, datetime)):
                col_data[col].append(val.isoformat())
            else:
                col_data[col].append(val)

    return pl.DataFrame(col_data, strict=False), rows_scanned, version_hash
