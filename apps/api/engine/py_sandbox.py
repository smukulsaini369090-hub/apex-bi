"""Windows-safe isolated Python analytics sandbox with AST allowlist & RSS watchdog."""

from __future__ import annotations

import ast
import hashlib
import json
import os
import re
import subprocess
import sys
import time
import uuid
from pathlib import Path
from typing import Literal

import psutil

from contracts.models import (
    JsonScalar,
    LineageMeta,
    QueryColumn,
    VerifiedQueryResult,
)
from engine.errors import (
    InvalidRequestError,
    MemoryLimitExceededError,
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

ALLOWED_ROOT_MODULES = frozenset(
    {
        "polars",
        "numpy",
        "scipy",
        "statsmodels",
        "sklearn",
        "math",
        "statistics",
        "datetime",
        "collections",
        "itertools",
        "json",
    }
)

BLOCKED_BUILTINS = frozenset(
    {
        "open",
        "eval",
        "exec",
        "compile",
        "getattr",
        "setattr",
        "delattr",
        "globals",
        "locals",
        "vars",
        "dir",
        "breakpoint",
        "input",
        "help",
        "memoryview",
        "object",
        "type",
        "super",
        "classmethod",
        "staticmethod",
        "property",
        "__import__",
    }
)

# Isolated worker entrypoint executed in a separate subprocess with stripped environment.
_WORKER_SCRIPT = r"""
import builtins
import contextlib
import io
import json
import math
import sys
from datetime import date, datetime

import polars as pl

ALLOWED = frozenset({
    "polars", "numpy", "scipy", "statsmodels", "sklearn",
    "math", "statistics", "datetime", "collections", "itertools", "json",
})
_REAL_IMPORT = builtins.__import__

SAFE_BUILTINS = {
    "abs": abs, "all": all, "any": any, "bool": bool, "dict": dict,
    "divmod": divmod, "enumerate": enumerate, "filter": filter, "float": float,
    "frozenset": frozenset, "int": int, "isinstance": isinstance, "len": len,
    "list": list, "map": map, "max": max, "min": min, "pow": pow, "range": range,
    "repr": repr, "round": round, "set": set, "sorted": sorted, "str": str,
    "sum": sum, "tuple": tuple, "zip": zip, "print": lambda *a, **k: None,
    "True": True, "False": False, "None": None,
    "ValueError": ValueError, "TypeError": TypeError, "KeyError": KeyError,
    "ZeroDivisionError": ZeroDivisionError, "IndexError": IndexError,
}

def _guarded_import(name, globals=None, locals=None, fromlist=(), level=0):
    if level != 0:
        raise ImportError("Relative imports are blocked.")
    root = name.split(".", 1)[0]
    if root not in ALLOWED:
        raise ImportError(f"Module '{root}' is blocked by the analytics sandbox.")
    return _REAL_IMPORT(name, globals, locals, fromlist, level)

SAFE_BUILTINS["__import__"] = _guarded_import

def _scalar(val):
    if val is None or isinstance(val, (str, bool, int)):
        return val
    if isinstance(val, float):
        return val if math.isfinite(val) else None
    if hasattr(val, "item"):
        try:
            inner = val.item()
            if isinstance(inner, float):
                return inner if math.isfinite(inner) else None
            if inner is None or isinstance(inner, (str, bool, int)):
                return inner
        except Exception:
            pass
    if isinstance(val, (datetime, date)):
        return val.isoformat()
    return str(val)

def _normalize_output(obj, limit):
    if isinstance(obj, pl.DataFrame):
        truncated = obj.height > limit
        clipped = obj.head(limit)
        cols = [{"name": str(c), "dtype": str(dt)} for c, dt in clipped.schema.items()]
        rows = [{k: _scalar(v) for k, v in row.items()} for row in clipped.to_dicts()]
        return cols, rows, truncated, {}
    if isinstance(obj, pl.LazyFrame):
        return _normalize_output(obj.head(limit + 1).collect(), limit)
    if isinstance(obj, list):
        truncated = len(obj) > limit
        clipped = obj[:limit]
        if not clipped:
            return [], [], False, {}
        if all(isinstance(x, dict) for x in clipped):
            col_names = []
            seen = set()
            for r in clipped:
                for k in r:
                    ks = str(k)
                    if ks not in seen:
                        seen.add(ks)
                        col_names.append(ks)
            rows = [{k: _scalar(r.get(k)) for k in col_names} for r in clipped]
            cols = [{"name": k, "dtype": "JSON"} for k in col_names]
            return cols, rows, truncated, {}
        rows = [{"value": _scalar(x)} for x in clipped]
        return [{"name": "value", "dtype": "JSON"}], rows, truncated, {}
    if isinstance(obj, dict):
        if "rows" in obj and isinstance(obj["rows"], list):
            cols, rows, truncated, _ = _normalize_output(obj["rows"], limit)
            raw_stats = obj.get("summary_stats", {})
            stats = (
                {str(k): _scalar(v) for k, v in raw_stats.items()}
                if isinstance(raw_stats, dict)
                else {}
            )
            if "columns" in obj and isinstance(obj["columns"], list) and obj["columns"]:
                cols = [
                    {"name": str(c["name"]), "dtype": str(c.get("dtype", "JSON"))}
                    for c in obj["columns"]
                    if isinstance(c, dict) and "name" in c
                ]
            return cols, rows, truncated, stats
        flat = {str(k): _scalar(v) for k, v in obj.items()}
        cols = [{"name": k, "dtype": "JSON"} for k in flat]
        return cols, [flat], False, {}
    return [{"name": "value", "dtype": "JSON"}], [{"value": _scalar(obj)}], False, {}

def main():
    raw_payload = sys.stdin.read()
    req = json.loads(raw_payload)
    parquet_path = req["parquet_path"]
    code = req["code"]
    limit = int(req["limit"])

    lf = pl.scan_parquet(parquet_path)
    df = lf.collect()
    rows_scanned = int(df.height)

    sandbox_globals = {
        "__builtins__": SAFE_BUILTINS,
        "pl": pl,
        "df": df,
        "lf": lf,
    }
    sandbox_locals = {}

    compiled = compile(code, "<apex_sandbox>", "exec")
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        exec(compiled, sandbox_globals, sandbox_locals)

    if "result" not in sandbox_locals and "result" not in sandbox_globals:
        raise ValueError("Python script must assign output to a variable named 'result'.")

    out_obj = sandbox_locals.get("result", sandbox_globals.get("result"))
    cols, rows, truncated, stats = _normalize_output(out_obj, limit)
    sys.stdout.write(json.dumps({
        "ok": True,
        "rows_scanned": rows_scanned,
        "columns": cols,
        "rows": rows,
        "truncated": truncated,
        "summary_stats": stats,
    }))

if __name__ == "__main__":
    try:
        main()
    except ImportError as exc:
        sys.stdout.write(json.dumps({"ok": False, "kind": "security", "error": str(exc)}))
        sys.exit(2)
    except Exception as exc:
        err_msg = f"{type(exc).__name__}: {exc}"
        sys.stdout.write(json.dumps({"ok": False, "kind": "runtime", "error": err_msg}))
        sys.exit(1)
"""


def validate_python_ast(code: str) -> None:
    """Strictly validate user/AI Python code AST prior to subprocess spawn."""
    if not code or not code.strip():
        raise InvalidRequestError("Python code must not be empty.", code="empty_python")
    if "\x00" in code:
        raise SecurityViolationError("Python code contains null bytes.", code="python_null_byte")
    if len(code) > 20_000:
        raise InvalidRequestError("Python code exceeds maximum length (20,000 chars).")

    try:
        tree = ast.parse(code, filename="<apex_sandbox>", mode="exec")
    except SyntaxError as exc:
        raise InvalidRequestError(f"Python syntax error at line {exc.lineno}: {exc.msg}") from exc

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                root = alias.name.split(".", 1)[0]
                if root not in ALLOWED_ROOT_MODULES:
                    raise SecurityViolationError(
                        f"Import '{alias.name}' is blocked by the Python sandbox.",
                        code="python_import_blocked",
                    )

        elif isinstance(node, ast.ImportFrom):
            if node.level and node.level > 0:
                raise SecurityViolationError(
                    "Relative imports are blocked by the Python sandbox.",
                    code="python_import_blocked",
                )
            if not node.module:
                raise SecurityViolationError(
                    "Empty import module is blocked.",
                    code="python_import_blocked",
                )
            root = node.module.split(".", 1)[0]
            if root not in ALLOWED_ROOT_MODULES:
                raise SecurityViolationError(
                    f"Import from '{node.module}' is blocked by the Python sandbox.",
                    code="python_import_blocked",
                )

        elif isinstance(node, ast.Attribute):
            if node.attr.startswith("__"):
                raise SecurityViolationError(
                    f"Dunder attribute access '{node.attr}' is forbidden.",
                    code="python_dunder_blocked",
                )

        elif isinstance(node, ast.Name):
            if node.id.startswith("__"):
                raise SecurityViolationError(
                    f"Dunder identifier '{node.id}' is forbidden.",
                    code="python_dunder_blocked",
                )
            if node.id in BLOCKED_BUILTINS:
                raise SecurityViolationError(
                    f"Builtin '{node.id}' is forbidden by the Python sandbox.",
                    code="python_builtin_blocked",
                )


def _build_stripped_env() -> dict[str, str]:
    """Build minimal subprocess environment inheriting zero API keys or user secrets."""
    env: dict[str, str] = {
        "PYTHONNOUSERSITE": "1",
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTHONUNBUFFERED": "1",
        "OMP_NUM_THREADS": "2",
        "OPENBLAS_NUM_THREADS": "2",
        "MKL_NUM_THREADS": "2",
        "POLARS_MAX_THREADS": "2",
    }
    # Preserve strictly OS loader variables required by Windows/POSIX C extensions.
    for key in ("SYSTEMROOT", "WINDIR", "PATHEXT", "TMP", "TEMP"):
        val = os.environ.get(key)
        if val:
            env[key] = val
    return env


_WIN_PATH_RE = re.compile(r"[A-Za-z]:[\\/][^\s'\"]+")
_POSIX_PATH_RE = re.compile(r"/(?:tmp|var|etc|home|Users|mnt)/[^\s'\"]+")


def _sanitize_worker_error(message: str, paths: WorkspacePaths) -> str:
    cleaned = message
    for candidate in (
        str(paths.workspace_dir),
        paths.workspace_dir.as_posix(),
        str(paths.root_dir),
        paths.root_dir.as_posix(),
    ):
        cleaned = cleaned.replace(candidate, "<workspace>")
    cleaned = _WIN_PATH_RE.sub("<path>", cleaned)
    cleaned = _POSIX_PATH_RE.sub("<path>", cleaned)
    return cleaned[:350]


def _kill_process_tree(pid: int) -> None:
    try:
        parent = psutil.Process(pid)
    except psutil.NoSuchProcess:
        return
    children = parent.children(recursive=True)
    for child in children:
        try:
            child.kill()
        except psutil.NoSuchProcess:
            continue
    try:
        parent.kill()
    except psutil.NoSuchProcess:
        return
    psutil.wait_procs([*children, parent], timeout=2.0)


def _tree_rss_mb(pid: int) -> float:
    try:
        parent = psutil.Process(pid)
        total = parent.memory_info().rss
        for child in parent.children(recursive=True):
            try:
                total += child.memory_info().rss
            except psutil.NoSuchProcess:
                continue
        return total / (1024.0 * 1024.0)
    except (psutil.NoSuchProcess, psutil.AccessDenied):
        return 0.0


def _cache_key(code: str, target_view: str, limit: int, version_hash: str) -> str:
    payload = json.dumps(
        {
            "engine": "python_sandbox",
            "code": code.strip(),
            "view": target_view,
            "limit": limit,
            "dataset_version_hash": version_hash,
        },
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def _load_cached(cache_path: Path) -> VerifiedQueryResult | None:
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


def _save_cached(cache_path: Path, result: VerifiedQueryResult) -> None:
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = cache_path.with_name(f".{cache_path.name}.{uuid.uuid4().hex}.tmp")
    try:
        tmp_path.write_text(result.model_dump_json(), encoding="utf-8")
        atomic_replace(tmp_path, cache_path)
    except OSError:
        tmp_path.unlink(missing_ok=True)


def execute_sandboxed_python(
    paths: WorkspacePaths,
    *,
    code: str,
    target_view: Literal["dataset_cleaned", "dataset_raw"] = "dataset_cleaned",
    timeout_sec: int = 15,
    max_memory_mb: int = 1024,
    limit: int = 1000,
    use_cache: bool = True,
) -> VerifiedQueryResult:
    """Validate AST and run analytics code in an isolated, resource-guarded subprocess."""
    meta = load_workspace_meta(paths)
    validate_python_ast(code)

    parquet_path = paths.cleaned_parquet if target_view == "dataset_cleaned" else paths.raw_parquet
    if not parquet_path.is_file():
        raise InvalidRequestError(f"Target dataset view '{target_view}' is not available.")

    version_hash = str(
        meta["cleaned_version_hash"]
        if target_view == "dataset_cleaned" and meta.get("cleaned_version_hash")
        else meta["raw_version_hash"]
    )
    cache_path = (
        paths.workspace_dir
        / "cache"
        / f"py_{_cache_key(code, target_view, limit, version_hash)}.json"
    )
    if use_cache:
        hit = _load_cached(cache_path)
        if hit is not None:
            return hit

    worker_input = json.dumps(
        {
            "parquet_path": str(parquet_path.resolve()),
            "code": code,
            "limit": limit,
        }
    ).encode("utf-8")

    lock = get_workspace_lock(paths.workspace_id)
    with lock.read_lock():
        t0 = time.perf_counter()
        proc = subprocess.Popen(
            [sys.executable, "-c", _WORKER_SCRIPT],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=_build_stripped_env(),
            shell=False,
        )
        assert proc.stdin is not None
        assert proc.stdout is not None
        assert proc.stderr is not None

        # Send payload and close stdin without blocking watchdog polling.
        try:
            proc.stdin.write(worker_input)
            proc.stdin.close()
        except BrokenPipeError:
            pass

        deadline = t0 + max(1, int(timeout_sec))
        while proc.poll() is None:
            if time.perf_counter() > deadline:
                _kill_process_tree(proc.pid)
                raise QueryTimeoutError(
                    f"Python analytics worker exceeded timeout of {timeout_sec}s."
                )
            rss_mb = _tree_rss_mb(proc.pid)
            if rss_mb > max_memory_mb:
                _kill_process_tree(proc.pid)
                raise MemoryLimitExceededError(
                    f"Python analytics worker exceeded memory cap ({max_memory_mb} MB)."
                )
            time.sleep(0.05)

        stdout_bytes = proc.stdout.read()
        stderr_bytes = proc.stderr.read()
        proc.stdout.close()
        proc.stderr.close()

    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    raw_out = stdout_bytes.decode("utf-8", errors="replace").strip()

    if not raw_out:
        err_preview = _sanitize_worker_error(
            stderr_bytes.decode("utf-8", errors="replace").strip(),
            paths,
        )
        raise QueryExecutionError(
            f"Python worker exited with code {proc.returncode} and no output. {err_preview}".strip()
        )

    try:
        envelope = json.loads(raw_out)
    except json.JSONDecodeError as exc:
        raise QueryExecutionError("Python worker returned malformed JSON output.") from exc

    if not envelope.get("ok"):
        kind = envelope.get("kind")
        msg = _sanitize_worker_error(str(envelope.get("error", "Worker execution failed.")), paths)
        if kind == "security":
            raise SecurityViolationError(msg, code="python_runtime_blocked")
        raise QueryExecutionError(msg, code="python_execution_error")

    columns = [
        QueryColumn(name=str(c["name"]), dtype=str(c["dtype"])) for c in envelope.get("columns", [])
    ]
    rows: list[dict[str, JsonScalar]] = envelope.get("rows", [])
    nulls_excluded = sum(1 for row in rows for val in row.values() if val is None)

    result = VerifiedQueryResult(
        columns=columns,
        rows=rows,
        row_count=len(rows),
        truncated=bool(envelope.get("truncated", False)),
        summary_stats=envelope.get("summary_stats", {}),
        lineage=LineageMeta(
            query_id=f"q_py_{uuid.uuid4().hex[:12]}",
            engine="python_sandbox",
            code=code.strip(),
            code_language="python",
            rows_scanned=int(envelope.get("rows_scanned", 0)),
            rows_returned=len(rows),
            nulls_excluded=nulls_excluded,
            execution_ms=elapsed_ms,
            dataset_version_hash=version_hash,
            cache_hit=False,
            executed_at=utc_now_iso(),
        ),
    )
    if use_cache:
        _save_cached(cache_path, result)
    return result
