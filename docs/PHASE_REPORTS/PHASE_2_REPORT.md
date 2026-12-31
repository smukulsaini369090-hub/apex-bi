# Phase 2 Verification Report — Fail-Closed Zero-Hallucination Query & Compute Sandbox

**Project:** APEX BI  
**Phase:** 2  
**Status:** Complete & Verified  
**Date:** 2026-12-31

---

## 1. Files Created / Modified

### Dependencies (`apps/api/pyproject.toml`)
- Added runtime dependencies: `sqlglot==30.41.0`, `scipy==1.18.1`, `statsmodels==0.15.0`, `scikit-learn==1.10.0`.
- Promoted `psutil==7.2.2` from `dev` to runtime dependencies (powers cross-platform RSS memory watchdog and process-tree termination on Windows 11).

### Sandbox Engines & Exceptions (`apps/api/engine/`)
- `apps/api/engine/errors.py` — Added `SecurityViolationError` (`403`), `QueryTimeoutError` (`408`), `QueryExecutionError` (`422`), `MemoryLimitExceededError` (`422`).
- `apps/api/engine/sql_sandbox.py` — Defense-in-depth DuckDB SQL execution sandbox:
  - Leading forbidden-statement guard (`EXPORT`, `IMPORT`, `COPY`, `ATTACH`, `DETACH`, `INSTALL`, `LOAD`, `PRAGMA`, `CALL`, `DROP`, `CREATE`, `ALTER`, `INSERT`, `UPDATE`, `DELETE`, `TRUNCATE`, `MERGE`, `SET`, `GRANT`, `REVOKE`, `USE`) returning deterministic HTTP `403`.
  - `sqlglot` (`duckdb` dialect) AST allowlist accepting strictly single read-only `SELECT` / `WITH` / `UNION` / `INTERSECT` / `EXCEPT` queries.
  - Rejects all DDL/DML/Command/Pragma/Attach/Copy/Load/Set AST nodes anywhere in the tree, qualified external catalog/schema references (`main.*`, `temp.*`), unauthorized table names (only `dataset_cleaned`, `dataset_raw`, and query-local CTEs), and external/file/network/metadata functions (`read_csv*`, `read_parquet`, `read_json*`, `glob`, `httpfs`, `http_*`, `sqlite_*`, `postgres_*`, `mysql_*`, `s3_*`, `azure_*`, `gcs_*`, `pragma_*`, `duckdb_*`, `getenv`, `current_setting`, etc.).
  - DuckDB 2.0.1 engine-layer lockdown (empirically verified): `autoinstall_known_extensions=False`, `autoload_known_extensions=False`, `allow_community_extensions=False`, pre-registered workspace views -> `SET allowed_paths = [raw, cleaned]` -> `SET enable_external_access = false` -> `SET lock_configuration = true`.
  - Real watchdog timeout via `threading.Timer` calling `conn.interrupt()` (`408 query_timeout`).
  - Parameterized `?` bindings and parameterized `active_filters` cross-filter materialization via `CREATE TEMP TABLE _apex_filtered AS SELECT * FROM ... WHERE ...` (avoids DuckDB's restriction on prepared params inside `CREATE VIEW`).
  - Preview `LIMIT + 1` cap for exact `truncated` reporting, SHA-256 disk cache (`workspace_dir/cache/<hash>.json`, capped at 200 entries), host-path error sanitization, and mandatory `LineageMeta` (`engine="duckdb"`).
- `apps/api/engine/py_sandbox.py` — Windows-safe isolated Python analytics worker:
  - Strict AST validator allowing imports ONLY from `{polars, numpy, scipy, statsmodels, sklearn, math, statistics, datetime, collections, itertools, json}` (relative imports blocked).
  - Blocks all dunder identifiers and attributes (`__class__`, `__mro__`, `__subclasses__`, `__globals__`, `__builtins__`, `__code__`, `__import__`, etc.) and dangerous builtins (`open`, `eval`, `exec`, `compile`, `getattr`, `setattr`, `delattr`, `globals`, `locals`, `vars`, `dir`, `breakpoint`, `input`, `help`, `memoryview`, `object`, `type`, `super`, `classmethod`, `staticmethod`, `property`).
  - Runtime defense-in-depth inside worker: restricted `SAFE_BUILTINS` dict + `_guarded_import` delegating to captured `builtins.__import__` strictly when `level == 0` and root module is allowlisted (preserves Python submodule semantics for `import statsmodels.api as sm`).
  - Stripped subprocess environment (inherits zero `GEMINI_API_KEY`, `OPENAI_API_KEY`, `OPENAI_COMPAT_API_KEY`, or arbitrary host secrets; sets `PYTHONNOUSERSITE=1`, `PYTHONDONTWRITEBYTECODE=1`, `PYTHONUNBUFFERED=1`, and bounded BLAS/Polars threads).
  - Cross-platform Windows 11 `psutil` RSS watchdog (polling every `50ms`, killing full process tree on cap breach -> `422 memory_limit_exceeded`) + wall-clock timeout kill (`408 query_timeout`).
  - Redirected user stdout/stderr so stray prints never corrupt JSON output; host-path sanitization on errors; deterministic SHA-256 caching; strict `VerifiedQueryResult` output with `LineageMeta` (`engine="python_sandbox"`, `code_language="python"`).

### API Routes (`apps/api/api/v1/query.py` & `apps/api/main.py`)
- `POST /api/v1/query/sql` — Canonical `QueryRequest` -> `VerifiedQueryResult`.
- `POST /api/v1/query/python` — Strict `PythonQueryRequest` -> `VerifiedQueryResult`.
- Registered `query_router` in `apps/api/main.py`.

### Tests (`apps/api/tests/`)
- `apps/api/tests/test_phase2_sql_sandbox.py` — 39 tests (34 adversarial SQL payloads, DuckDB engine-layer external-access block, SQLi bound-parameter check, parameterized `active_filters`, CTE/window/UNION/LIMIT/cache/lineage, cross-join timeout interruption, and error path redaction).
- `apps/api/tests/test_phase2_py_sandbox.py` — 31 tests (26 adversarial AST escapes, stripped env secret test, infinite-loop kill, memory-bomb RSS kill, real `scipy.stats.pearsonr` + `statsmodels.OLS` + `scikit-learn` `LinearRegression` + Polars cohort pivot + cache hit, and missing-`result` error test).

---

## 2. Exact Verification Commands & Results

| Check | Command | Result |
| :--- | :--- | :--- |
| Dependency sync | `uv sync --directory apps/api` | **PASS** — `sqlglot 30.41.0`, `scipy 1.18.1`, `statsmodels 0.15.0`, `scikit-learn 1.10.0` (15 packages installed) |
| Ruff format check | `uv run --directory apps/api ruff format --check .` | **PASS** — 26 files already formatted |
| Ruff lint check | `uv run --directory apps/api ruff check .` | **PASS** — All checks passed |
| Full Pytest suite | `uv run --directory apps/api pytest -v` | **PASS** — **100 passed, 1 Starlette deprecation warning in 22.61s** |
| Bandit SAST scan | `bandit -r apps/api -ll -x tests,.venv -q` | **PASS (reviewed)** — **0 High**, 8 Medium (`B608` reviewed internal DuckDB view DDL / AST-validated subquery cap / parameterized `filter_sql`), 5 Low, 0 `# nosec` suppressions |
| Live HTTP Smoke Test (`uvicorn` port `18002`) | Upload `ecommerce_dirty.csv` -> `POST /api/v1/query/sql` (2x cached + blocked `read_csv`) & `POST /api/v1/query/python` (`scipy.stats.pearsonr` + blocked `import os`) | **PASS** — SQL: 5 rows, `scanned=24250`, `15.27ms`, `cache_hit_2nd=True`, top=`Beauty ($1,537,197.12)`; Python: `n=23413`, `pearson_r=0.2453`, `p_value=0.0`, `engine=python_sandbox`, `2159.46ms`; `sql_403=403`, `py_403=403`, port `18002` clean |

---

## 3. Definition of Done & Guardrails Checklist

- [x] **Defense-in-Depth SQL Sandbox:** `sqlglot` DuckDB AST allowlist + leading forbidden-keyword guard + DuckDB 2.0.1 `allowed_paths` + `enable_external_access=false` + `lock_configuration=true` + extension disabling + `conn.interrupt()` watchdog + preview `LIMIT` cap + parameterized bindings + SHA-256 cache + `LineageMeta`.
- [x] **Windows-Safe Isolated Python Sandbox:** `psutil` RSS watchdog + tree kill (zero Unix `resource.setrlimit`), wall-clock timeout, stripped secret-free env (`PYTHONNOUSERSITE=1`, `PYTHONDONTWRITEBYTECODE=1`), strict AST import/builtin/dunder allowlist, runtime `_guarded_import`, read-only Parquet input, contract-validated `VerifiedQueryResult` + `LineageMeta`.
- [x] **API Routes & Error Hygiene:** `POST /api/v1/query/sql` and `POST /api/v1/query/python` return clean `400`/`403`/`408`/`422` structured errors with zero stack traces or host filesystem paths leaked.
- [x] **Adversarial & Analytical Tests:** 100/100 Pytest passing across Phases 0–2.

---

## 4. Discovered Edge Cases & Architectural Decisions

1. **Contract Engine Literal (`"python_sandbox"`):** Canonical `EngineType` in `packages/contracts/` defines `"python_sandbox"` (not `"python"`) with `code_language="python"`. Kept strictly aligned across Pydantic v2, Draft 2020-12 JSON Schema, and Zod v4.
2. **DuckDB 2.0.1 `allowed_paths` + `enable_external_access`:** Empirical probing revealed `allowed_paths` cannot be set before DB start and alone did not block `read_csv('secret.csv')` — combining `SET allowed_paths = [...]` followed by `SET enable_external_access = false` and `SET lock_configuration = true` keeps pre-registered workspace views readable while raising `PermissionException` on external file reads.
3. **DuckDB Prepared Params in DDL:** `CREATE TEMP VIEW ... WHERE col = ?` raises `Binder Error`. Switched cross-filter isolation to `CREATE TEMP TABLE _apex_filtered AS SELECT * FROM ... WHERE ...` with bound `?` params so filter bindings remain completely separated from user SQL placeholders.
4. **Python `_guarded_import` Submodule Semantics:** `importlib.import_module("statsmodels.api")` returns the leaf submodule instead of the top-level package expected by `import statsmodels.api as sm`. Delegating to captured real `builtins.__import__` after enforcing `level == 0 and root in ALLOWED` fixed `statsmodels` / `scipy` / `sklearn` imports while blocking forbidden modules cleanly.
5. **Cold vs. Warm Scientific Library Imports:** First-time uncached bytecode import of `statsmodels` + `pandas` + `scipy` on Python 3.13 Windows took ~10s; subsequent runs with cached `.venv` bytecode take ~2.1–3.4s end-to-end inside the isolated subprocess (while keeping `PYTHONDONTWRITEBYTECODE=1` on worker runs).
6. **Note on `cross_sql` Benchmark Power:** DuckDB 2.0.1 evaluated a 5^11 (`48,828,125`-row) cross-join `COUNT(*)` in `119.72ms`; expanded the timeout test to 5^14 (~6.1B combinations, `timeout_ms=150`) to deterministically trigger `conn.interrupt()` (`HTTP 408`).
