# PHASE 7 REPORT — Executive Exports, Workspace History, Playwright E2E & Release Hardening

**Date:** 2026-12-31  
**Status:** Verified & Complete — **FINAL RELEASE (Phases 0–7 All Complete)**

---

## 1. Files Created / Modified

### Backend (`apps/api/`)
- **Modified:** `apps/api/pyproject.toml` & `uv.lock` — Added zero-DLL export stack: `reportlab==5.2.0`, `matplotlib==3.11.2`, `python-pptx==1.0.2` (with `pillow==13.0.0`, `xlsxwriter==3.3.8`, `lxml==6.2.1`).
- **Modified:** `apps/api/engine/sql_sandbox.py` — Extended `load_filtered_polars_df` with optional `target_view` (`dataset_cleaned` / `dataset_raw`) and `columns=None` (select all schema columns safely).
- **Modified:** `apps/api/engine/storage.py` — Enriched `list_workspaces` via `_extract_workspace_summary` (`row_count`, `column_count`, `health_score`, `health_grade`, `has_dashboard`, `pinned_count`); added `get_workspace_summary`, `rename_workspace`, and Windows-safe `delete_workspace` (per-workspace RWLock write lock + retry `shutil.rmtree` + root path confinement).
- **Modified:** `apps/api/api/v1/workspaces.py` — Extended `WorkspaceSummary` and implemented `GET /api/v1/workspaces/{id}`, `PATCH /api/v1/workspaces/{id}`, and `DELETE /api/v1/workspaces/{id}`.
- **Created:** `apps/api/engine/exports.py` — Thread-safe `matplotlib` (`Agg` backend, `Figure` OO API) 160-DPI chart PNG renderer covering all 12 canonical `ChartType`s; pure-Python `reportlab` Porcelain Light multi-page executive PDF report (cover header, Data Health 5-dimension table, KPI grid, high-DPI charts + pinned widgets, optional anomaly highlights, Data Lineage & SQL appendix); 16:9 widescreen `python-pptx` executive deck; filtered `csv` / `xlsx` / Zstd `parquet` exports with RFC 5987 `Content-Disposition` sanitization and spreadsheet formula-injection neutralization (`=`, `+`, `-`, `@`, `\t`, `\r` prefixed with `'`).
- **Created:** `apps/api/api/v1/exports.py` — `POST /api/v1/workspaces/{id}/export/pdf`, `/export/pptx`, and `/export/{csv|xlsx|parquet}`.
- **Modified:** `apps/api/main.py` — Mounted `exports_router` and added `Content-Disposition` to CORS `expose_headers`.
- **Created:** `apps/api/tests/test_phase7_exports_and_crud.py` — Verifies formula-injection neutralization, RFC 5987 header sanitization, PDF `%PDF-` signature, PPTX `PK` Office ZIP & slide count, filtered CSV/XLSX formula protection, Parquet `PAR1` export, and workspace GET/PATCH/DELETE + path-traversal rejection.

### Frontend (`apps/web/`)
- **Modified:** `apps/web/package.json` & `package-lock.json` — Added `@playwright/test` (`0` audit vulnerabilities) and installed Playwright Chromium v1260.
- **Modified:** `apps/web/src/lib/api/schemas.ts` & `apps/web/src/lib/api/client.ts` — Extended `WorkspaceSummarySchema`, added `WorkspaceDeleteResponseSchema`, `renameWorkspace`, `deleteWorkspace`, and `downloadWorkspaceExport` (browser Blob download parsing RFC 5987 `Content-Disposition`).
- **Created:** `apps/web/src/components/workspace/WorkspaceSidebar.tsx` — Collapsible Workspace History sidebar with search filter, row/col counts, health score badge, pinned count, inline rename, delete confirmation, and reload.
- **Created:** `apps/web/src/components/workspace/ExportMenu.tsx` — Top-bar Export dropdown (PDF, PPTX, Cleaned CSV/XLSX/Parquet) with loading state and status/error toast.
- **Modified:** `apps/web/src/components/workspace/ApexWorkspace.tsx` — Mounted `WorkspaceSidebar` toggle button and `ExportMenu`.
- **Created:** `apps/web/src/components/workspace/phase7Components.test.tsx` — Vitest + RTL tests covering sidebar filter/rename/delete and ExportMenu blob download.
- **Created:** `apps/web/playwright.config.ts` & `apps/web/e2e/apex-e2e.spec.ts` — Full headless Chromium E2E test suite.

### Packaging, Benchmark & Release Docs
- **Created:** `scripts/run_benchmark_1m.py` & `docs/BENCHMARKS.md` — Reproducible 1,000,000-row stress benchmark report.
- **Created:** `apps/api/Dockerfile`, `apps/web/Dockerfile`, `docker-compose.yml`, `.dockerignore` — Hardened multi-stage non-root container definitions with healthchecks and `no-new-privileges:true`.
- **Created:** `README.md` — Complete platform documentation (Windows PowerShell + POSIX + Docker quickstart, Gemini & OpenAI-compat `.env`, verification commands, and 1M-row benchmarks).

---

## 2. Exact Verification Commands & Raw Results

### Backend (`apps/api/`)
- `uv run --directory apps/api ruff format --check .` → **`47 files already formatted`** (`FORMAT_EXIT=0`)
- `uv run --directory apps/api ruff check .` → **`All checks passed!`** (`RUFF_EXIT=0`)
- `uv run --directory apps/api pytest -v` → **`119 passed, 1 deselected`** (final post-edit confirmation run completed; `1` deselected is opt-in `@pytest.mark.live_llm`)
- `bandit -r apps/api -ll -x apps/api/tests,apps/api/.venv` → **`High: 0`**, `Medium: 19` (all reviewed Low-confidence `B608` schema-allowlisted identifiers/views or internal DuckDB view DDL), `Low: 11`, `0` `# nosec` suppressions (`BANDIT_EXIT=1` due to Medium/Low findings).

### Contracts, Frontend & Purity (`packages/contracts/`, `apps/web/`)
- `npm run test:contracts` → **`15/15 passed`** (`349.65ms`, `CONTRACTS_EXIT=0`)
- `npm run test:web` → **`6/6 files, 28/28 tests passed`** (`3.37s`, `WEBTEST_EXIT=0`)
- `npm run typecheck` → **`0` errors** (`@apex-bi/contracts` + `@apex-bi/web`, `TSC_EXIT=0`)
- `npm run lint` → **`0` errors, `0` warnings** (`LINT_EXIT=0`)
- `npm run build` → **Next.js 16.5.3 (Turbopack) clean default build** (`NEXT_PUBLIC_API_BASE_URL=http://127.0.0.1:8000`, `FINAL_BUILD_EXIT=0`)
- Hygiene scan (`apps/web/src`, `39` `.ts/.tsx/.css` files):
  - `RAW_COLOR_MATCHES: 0`
  - `DANGEROUS_HTML_OR_TSIGNORE_MATCHES: 0`
  - `TS_ANY_MATCHES: 0`
  - `RUNTIME_CONTAIN_LABEL_MATCHES: 0`

### Launcher Script Validation
- `scripts/dev.ps1`: PowerShell Parser check → **`DEV_PS1_ERRORS=0`**
- `scripts/dev.sh`: Git `sh.exe -n scripts/dev.sh` → **`DEV_SH_EXIT=0`**

### Headless Chromium Playwright E2E Suite (`apps/web/e2e/apex-e2e.spec.ts`)
- Live servers: FastAPI (`18010`), local OpenAI-compatible stub (`18011`), Next.js 16 production (`13010`).
- Result: **`1 passed (12.9s)`** (`test execution: 12.3s`).
- Verified inside real Chromium:
  - Zero console errors, zero uncaught page errors.
  - Zero horizontal overflow on desktop (`1440x900`) and mobile (`390x844`) in **both** Obsidian OLED Dark and Porcelain Light modes.
  - Full journey: Upload `ecommerce_dirty.csv` → Data Health Studio → Toggle cleaning step & Apply → Generate Dashboard via SSE → Quarterly drill-down cross-filter → Copilot root-cause question + waterfall chart + **Pin to Dashboard** → Predictive Studio (Forecast + Anomaly root-cause + What-If slider) → Export **PDF (`%PDF-`)** & **PPTX (`PK`)** downloads → Full page reload persistence (`1 pinned`) → Inline rename → Confirmed delete → Final mobile overflow check.
- Cleanup verified: `port_18010=False`, `port_18011=False`, `port_13010=False`, `tmp_exists=False`; `apps/web/test-results/` removed.

### 1,000,000-Row Stress Benchmark (`docs/BENCHMARKS.md`)
- Parquet 1M ingestion → `raw.parquet`: **`0.125 s`**
- CSV 1M ingestion → `raw.parquet`: **`0.257 s`**
- Full vectorized profiling + Health Score: **`0.754 s`**
- Atomic cleaning re-materialization: **`1.063 s`**
- Cross-filter SQL (20 uncached parameterized runs): **P50 `87.11 ms`**, **P95 `102.39 ms`**, **P99 `114.50 ms`**
- What-If Simulation (`195,992` rows, `exact_algebraic`): **`649.32 ms`**
- Rows: `1,000,000` → `990,000` | Peak RSS: **`1,134.0 MB`**

---

## 3. Definition of Done (DoD) Checklist
- [x] Zero-DLL executive PDF (`reportlab` + `matplotlib Agg`), 16:9 PPTX (`python-pptx`), and filtered CSV/XLSX/Parquet exports with RFC 5987 headers and formula-injection neutralization.
- [x] Full workspace lifecycle CRUD (`GET`/`PATCH`/`DELETE /api/v1/workspaces/{id}`) with Windows-safe RWLock teardown + searchable `WorkspaceSidebar` + top-bar `ExportMenu`.
- [x] Real headless Chromium Playwright E2E passes 100% across dual themes and desktop/mobile viewports with zero errors/overflow.
- [x] Reproducible 1M-row stress benchmark recorded in `docs/BENCHMARKS.md`.
- [x] Multi-stage non-root Dockerfiles, `docker-compose.yml`, validated `dev.ps1`/`dev.sh`, and comprehensive `README.md` delivered.
- [x] All verification suites pass and stray temporary artifacts/ports cleaned.

### Environment Notes (Non-Blocking)
- Docker CLI is not installed on this Windows host, so `Dockerfile`s and `docker-compose.yml` were authored and structurally reviewed rather than built with `docker compose build`.
- Opt-in live LLM test (`@pytest.mark.live_llm`) remains skipped unless `RUN_LIVE_LLM_TESTS=1` and API credentials are configured.
