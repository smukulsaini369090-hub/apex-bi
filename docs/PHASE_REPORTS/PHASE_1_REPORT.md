# Phase 1 Verification Report — High-Speed Ingestion, Auto-Profiling & Non-Destructive Cleaning Engine

**Project:** APEX BI  
**Phase:** 1  
**Status:** Complete & Verified  
**Date:** 2026-12-31

---

## 1. Files Created / Modified

### Dependencies (`apps/api/pyproject.toml`)
- Added runtime dependencies: `duckdb==2.0.1`, `fastexcel==0.22.0`, `python-multipart==0.0.37`, `charset-normalizer==3.5.3`.
- Added dev dependency: `psutil==7.2.2` (RSS memory verification in stress tests).

### Analytical Engine (`apps/api/engine/`)
- `apps/api/engine/__init__.py`
- `apps/api/engine/errors.py` — Typed `ApexError` hierarchy mapped deterministically to HTTP `400`/`404`/`413`/`415`/`422` JSON envelopes.
- `apps/api/engine/storage.py` — Path-confined `WorkspacePaths` (`is_relative_to`), opaque UUID `ws_<16hex>` IDs, writer-preferring `_RWLock` per workspace, atomic temp-file + `os.replace()` Parquet writes with Windows `PermissionError` retry backoff, short-lived SQLite WAL transactions (`meta.sqlite`), short-lived `workspace.duckdb` view refresh, and ephemeral `:memory:` DuckDB read connections (`config={"memory_limit": ...}`) reading `dataset_raw` / `dataset_cleaned` Parquet views with zero persistent file locks.
- `apps/api/engine/upload_guard.py` — Streaming chunked upload reader (`1 MiB` chunks, instant HTTP `413` abort without RAM buffering), empty-file rejection, POSIX/Windows basename sanitization, extension allowlist (`415`), `PAR1` header+footer magic verification, XLSX `PK` zip verification + entry count/uncompressed size/compression ratio zip-bomb protection + ZipSlip path blocking + streaming XML `<!DOCTYPE` / `<!ENTITY` XXE blocking, binary-spoof rejection for text formats, and UTF-8 / UTF-8-BOM / `charset-normalizer` / Latin-1 streaming transcoding.
- `apps/api/engine/ingestion.py` — Multi-format ingestion into immutable `raw.parquet`: CSV/TSV delimiter sniffing (`,`, `\t`, `;`, `|`) + Polars streaming `scan_csv` with lossless mixed-type string fallback, Rust-backed `fastexcel` multi-sheet inspection/selection/diagonal merge (with `__source_sheet` provenance), JSON arrays & single-list object wrappers, streaming `scan_ndjson`, and streaming `scan_parquet`.
- `apps/api/engine/profiler.py` — Fully vectorized Polars profiling (zero `.to_pandas()`, zero full-column Python loops): semantic type inference (`currency`, `percentage`, `datetime`, `boolean`, `identifier`, `geo`, `categorical`, `free_text`, `numeric_continuous`, `numeric_discrete`), numeric percentiles/skew/IQR outliers, vectorized PII detection with redacted samples (`***`), mixed date format detection, time-series granularity/gap analysis, and weighted 5-dimension **Data Health Score (0–100)**.
- `apps/api/engine/cleaner.py` — Deterministic reversible `CleaningRecipe` generator and atomic materializer: whitespace trimming, casing standardization (code-aware `upper` vs label `title`), vectorized currency parsing (`$`, `₹`, `€`, `£`, `¥`, commas, `(neg)` accounting parentheses, trailing `-`), percentage parsing, coalesced heterogeneous date normalization (ISO datetime, `YYYY-MM-DD`, `YYYY/MM/DD`, `DD/MM/YYYY`, `DD-MM-YYYY`, `MM/DD/YYYY`), exact deduplication, opt-in null imputation (`enabled=False` by default), non-destructive outlier flagging (`flag_outliers` `enabled=True` appending `<col>__is_outlier`), and opt-in outlier removal (`drop_outliers` `enabled=False` by default). Post-parse outlier steps are emitted automatically for string currency columns too.

### FastAPI Routes (`apps/api/api/v1/workspaces.py` & `apps/api/main.py`)
- `GET /api/v1/workspaces`
- `POST /api/v1/workspaces/upload`
- `GET /api/v1/workspaces/{workspace_id}/sheets`
- `POST /api/v1/workspaces/{workspace_id}/sheets/select`
- `GET /api/v1/workspaces/{workspace_id}/profile?view=cleaned|raw`
- `GET /api/v1/workspaces/{workspace_id}/health?view=cleaned|raw`
- `GET /api/v1/workspaces/{workspace_id}/recipe`
- `POST /api/v1/workspaces/{workspace_id}/cleaning/apply`
- `GET /api/v1/workspaces/{workspace_id}/rows?view=cleaned|raw&page=...&page_size=...&sort_by=...&sort_dir=...&search=...` (strictly validated `sort_by` + parameterized `ILIKE`/`LIMIT`/`OFFSET` + mandatory `LineageMeta`)
- Registered `ApexError` exception handler in `apps/api/main.py`.

### Tests (`apps/api/tests/`)
- `test_upload_security.py` — 7 adversarial upload/traversal/XXE/zip-bomb/encoding recovery tests.
- `test_phase1_pipeline.py` — 5 end-to-end tests covering currency/date/outlier toggles, JSON/NDJSON, `ecommerce_dirty.csv`, `finance_multisheet.xlsx` (inspection + switch + merge), `saas_metrics_dirty.csv`, and Windows concurrent DuckDB reads alongside atomic `cleaned.parquet` swaps.
- `test_phase1_stress_1m.py` — 2 stress tests against real 1,000,000-row Parquet and CSV benchmark datasets with measured wall-clock time and `psutil` RSS.

---

## 2. Exact Verification Commands & Results

| Check | Command | Result |
| :--- | :--- | :--- |
| Dependency sync | `uv sync --directory apps/api` | **PASS** — `duckdb 2.0.1`, `fastexcel 0.22.0`, `python-multipart 0.0.37`, `charset-normalizer 3.5.3`, `psutil 7.2.2` |
| Ruff format check | `uv run --directory apps/api ruff format --check .` | **PASS** — 21 files already formatted |
| Ruff lint check | `uv run --directory apps/api ruff check .` | **PASS** — All checks passed |
| Full Pytest suite | `uv run --directory apps/api pytest -v` | **PASS** — **30 passed, 1 Starlette deprecation warning in 5.27s** |
| 1M-Row Stress (Parquet) | `pytest -v tests/test_phase1_stress_1m.py -s` | **PASS** — `ingest=0.118s`, **`profile=0.803s`** (<5.0s SLA), **`clean_remat=0.288s`** (<2.0s SLA), `rss_start=80.6MB`, `rss_prof=492.6MB`, `rss_end=784.0MB`, `1,000,000 -> 990,000` rows (10,000 dupes removed) |
| 1M-Row Stress (CSV) | `pytest -v tests/test_phase1_stress_1m.py -s` | **PASS** — `ingest=0.300s`, `rss_start=784.0MB`, `rss_end=717.3MB`, `1,000,000` rows × `11` cols |
| Live HTTP Smoke Test | `uvicorn main:app --port 18001` + `httpx` upload/profile/health/rows | **PASS** — `ws_c5bf938323844ecf`: `raw_rows=25000`, `clean_rows=24250`, `health_before=88.98`, `health_after=97.99`, `page_rows=5`, `engine=duckdb`, port `18001` clean |
| Bandit SAST Scan | `bandit -r apps/api -ll -x tests,.venv -q` | **PASS (reviewed)** — **0 High, 0 Medium-confidence**; 3 Low-confidence `B608` hits on internal allowlisted `dataset_raw`/`dataset_cleaned` view DDL and parameterized pagination query (`sort_by` validated strictly against `DESCRIBE` column list) |

---

## 3. Definition of Done & Guardrails Checklist

- [x] **Windows 11 DuckDB Concurrency Safety:** No long-lived write locks on `workspace.duckdb`; atomic temp-file + `os.replace()` swaps with per-workspace `_RWLock` and Windows retry backoff; ephemeral `:memory:` DuckDB reads verified under 16 concurrent reads + 2 simultaneous cleaning swaps with 0 errors.
- [x] **Fail-Closed Upload Security:** Streaming 1 MiB chunk limit (413), empty check (400), extension allowlist (415), basename sanitization, UUID workspace IDs, `PAR1` magic bytes, XLSX zip-bomb ratio + ZipSlip + XML `DOCTYPE`/`ENTITY` guards, binary-spoof checks, and UTF-8 / UTF-8-BOM / Latin-1 recovery all tested and passing.
- [x] **Real-World Dirty Data Accuracy:** Multi-sheet XLSX inspection/selection/merge verified on `finance_multisheet.xlsx` (`Ledger`, `CostCenters`, `Budgets`); currency (`$`, `₹`, `€`, `£`, commas, `(neg)`, trailing `-`), heterogeneous dates (`YYYY-MM-DD`, `DD/MM/YYYY`, `MM/DD/YYYY`, ISO timestamps), and non-destructive outlier flagging verified end-to-end.
- [x] **Bounded-RAM Vectorized Profiling:** Zero `.to_pandas()` or full-column Python loops; 1M-row Parquet profiled in `0.803s` (6.2× faster than `<5.0s` SLA) and re-materialized in `0.288s` (6.9× faster than `<2.0s` SLA).
- [x] **Contracts & Routes:** All Phase 1 endpoints (`/upload`, `/sheets`, `/sheets/select`, `/profile`, `/health`, `/recipe`, `/cleaning/apply`, `/rows`) return strict `packages/contracts/` Pydantic v2 schemas including `LineageMeta`.

---

## 4. Discovered Edge Cases & Architectural Decisions

1. **String Currency Outlier Detection:** On dirty CSVs where `amount` arrives as strings (`"$1,250.50"`), `raw_profile` has `numeric_stats=None`. Updated `generate_default_recipe()` to emit `flag_outliers` (`enabled=True`) and `drop_outliers` (`enabled=False`) for string columns classified as `currency` as well, ensuring post-parse IQR outliers are always flagged while keeping rows intact by default.
2. **FastAPI `Annotated` Uploads:** Used `Annotated[UploadFile, File(...)]` and `Annotated[..., Form()]` across `workspaces.py` so Ruff `B008` passes natively with zero `# noqa` suppressions.
3. **Semgrep / Bandit SQL Noise Reduction:** Replaced `SET memory_limit = ...` string execution with DuckDB's native `config={"memory_limit": ...}` constructor option and explicit constant branches for `dataset_raw` / `dataset_cleaned` DDL and `DESCRIBE` / `COUNT(*)` statements. No `# nosec` suppressions were added.
4. **Swarm Plugin Note:** `@[plugin:swarm]` was attached in the prompt metadata, but `/swarm` was not explicitly invoked; Phase 1's tightly coupled engine modules were implemented directly in a single coherent pass with zero coordination drift.
5. **Known Minor Notice:** `StarletteDeprecationWarning` referencing `httpx2` from `fastapi.testclient` remains a non-blocking upstream notice (all 30 tests pass).
6. **Follow-Up (Phase 2):** `apps/api/engine/sql_sandbox.py` (AST-validated arbitrary SQL via `sqlglot`) and `apps/api/engine/py_sandbox.py` (restricted Python subprocess worker) will reuse `WorkspacePaths` and `open_ephemeral_duckdb` directly.
