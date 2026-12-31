# APEX BI — Phased Execution Tasks

## Phase 0 (Complete)
- [x] Governance, architecture blueprint, 12 canonical contracts, FastAPI `/health`, Next.js 16 dual-theme shell, dev scripts, benchmark generator, and `PHASE_0_REPORT.md`.

## Phase 1 (Complete)
- [x] Windows-safe storage, upload security guard, streaming ingestion, vectorized Polars profiler + 0–100 Health Score, non-destructive cleaning recipe, Phase 1 API routes, 1M-row stress SLAs, and `PHASE_1_REPORT.md`.

## Phase 2 (Complete)
- [x] `sqlglot` AST + DuckDB 2.0.1 engine-layer SQL sandbox, Windows `psutil` isolated Python analytics sandbox, `/api/v1/query/sql` & `/python`, 100/100 Pytest, and `PHASE_2_REPORT.md`.

## Phase 3 (Complete)
- [x] `google-genai` v3.12.0 + OpenAI-compat dual provider, PII-masked context builder, 5-stage orchestrator with 3x SQL self-healing loop, deterministic numeric fact-checker, SSE streaming + persistence, 106/106 Pytest, and `PHASE_3_REPORT.md`.

## Phase 4 (Complete)
- [x] Task 4.1: Add `echarts@6.1.0`, `zustand@5.1.1`, `@tanstack/react-table@8.21.3`, `@tanstack/react-virtual@3.15.6`, Vitest/RTL; expose `X-Request-ID` in FastAPI CORS; move theme bootstrap to `public/theme-init.js`.
- [x] Task 4.2: Implement Zod-validated API client, chunk-safe POST SSE `ReadableStream` parser, OKLCH runtime token resolver, formatters, and Zustand store (`apps/web/src/lib/`, `apps/web/src/store/`).
- [x] Task 4.3: Build universal 12-type ECharts Canvas engine, `ChartCard` toolbar (reorder/resize/expand/lineage/PNG/CSV), and `KpiCardStrip`.
- [x] Task 4.4: Build `ApexWorkspace`, `UploadDropzone`, `SheetPickerModal`, `PipelineStepper` (+ stale banner), `CommandPalette` (`Ctrl+K`), `LineageDrawer`, `ExpandedChartModal`, `HealthStudio`, and virtualized `DataExplorer`.
- [x] Task 4.5: Pass 13/13 contract tests, 18/18 Vitest tests, strict `tsc`, ESLint, Next.js 16 production build, 0 raw hex/rgb/hsl/any/`dangerouslySetInnerHTML`, 106/106 backend Pytest, live full-stack CORS/upload smoke check, and write `docs/PHASE_REPORTS/PHASE_4_REPORT.md`.

## Phase 5 (Complete)
- [x] Task 5.1: Add `chat_turns` & `pinned_widgets` tables in `storage.py`, deterministic additive root-cause decomposition (`root_cause.py` + `waterfall` `ChartSpec`), and AST-safe `cross_filter.py` (`TimestampTrunc`/`DateTrunc` rewrite + bounded-concurrency parameterized recompute).
- [x] Task 5.2: Implement `copilot.py` (SQL/Python/root-cause routing, 3× SQL self-healing, `fact_checker` comma-decimal fix + scrub guard), `api/v1/chat.py`, `POST /dashboard/filter`, and `pinned_charts` loading in `GET /dashboard`.
- [x] Task 5.3: Wire frontend schemas/SSE/client/store, `GlobalFilterBar`, `CopilotDrawer`, `EChartsCanvas` click/`dataZoom` cross-filters, `ChartCard` `Y/Q/M/D` drill & "Ask AI about this Chart" handoff, `CommandPalette`, and `ApexWorkspace` pinned widgets grid.
- [x] Task 5.4: Pass `ruff`, `110/110` Pytest (`1` opt-in deselected), `bandit` (`0` High), `13/13` contract tests, `23/23` Vitest tests, strict `tsc`, ESLint, Next.js 16 build, `0` raw colors/`any`/`@ts-ignore`/`dangerouslySetInnerHTML`, live full-stack Phase 5 smoke check (`94.06ms` server cross-filter), and write `docs/PHASE_REPORTS/PHASE_5_REPORT.md`.

## Phase 6 (Complete)
- [x] Task 6.1: Reuse `ForecastResult` & `AnomalyPoint` verbatim; add `SimulationRequest` & `SimulationResult` across Pydantic v2, Draft 2020-12 JSON Schema, Zod v4, and parity fixtures (`15/15`).
- [x] Task 6.2: Implement `forecasting.py` (Holt-Winters / SARIMAX / OLS, zero-leakage backtest, ordered CIs, `<6` bucket `422`), `anomalies.py` (rolling leave-one-out MAD + deterministic `IsolationForest(random_state=42)` + period-pair root-cause), `simulator.py` (`exact_algebraic` ratio-anchored + `empirical_elasticity` OLS), `load_filtered_polars_df`, and `api/v1/predictive.py`.
- [x] Task 6.3: Build Predictive & Scenarios Studio (`ForecastPanel`, `AnomalyPanel`, `SimulatorPanel`, `PredictiveStudio`), Dashboard anomaly `markPoint` overlay + root-cause routing, Command Palette shortcut, and migrate `grid.containLabel` to ECharts 6 `grid.outerBounds`.
- [x] Task 6.4: Pass `ruff` (`44` files), `116/116` Pytest (`1` opt-in deselected), `bandit` (`0` High), `15/15` contract tests, `26/26` Vitest tests, strict `tsc`, ESLint, Next.js 16 build, `0` raw colors/`any`/`@ts-ignore`/`dangerouslySetInnerHTML`/runtime `containLabel`, live smoke check (`holt_winters` forecast, `3` MAD / `50` IsoForest anomalies, exact `0.0%` & `32.0%` simulation at `136.98ms` server), and write `docs/PHASE_REPORTS/PHASE_6_REPORT.md`.

## Phase 7 (Complete — Final Release)
- [x] Task 7.1: Install `reportlab`, `matplotlib`, `python-pptx`; implement `engine/exports.py` (`Agg` 160-DPI PNG, Porcelain Light PDF, 16:9 PPTX, formula-safe CSV/XLSX/Parquet, RFC 5987 headers) and `api/v1/exports.py`.
- [x] Task 7.2: Extend `storage.py` & `api/v1/workspaces.py` with enriched `WorkspaceSummary` and `GET`/`PATCH`/`DELETE /api/v1/workspaces/{id}`; build `WorkspaceSidebar`, `ExportMenu`, and wire into `ApexWorkspace`.
- [x] Task 7.3: Run reproducible 1M-row stress benchmark (`scripts/run_benchmark_1m.py` → `docs/BENCHMARKS.md`: `0.125s` PQ, `0.257s` CSV, `0.754s` profile, `1.063s` clean, `87.11ms` P50 / `102.39ms` P95 SQL).
- [x] Task 7.4: Author hardened non-root `Dockerfile`s, `docker-compose.yml`, `.dockerignore`, and root `README.md`; validate `dev.ps1` (`0` parse errors) and `dev.sh` (`sh -n` exit `0`).
- [x] Task 7.5: Pass headless Chromium Playwright E2E (`1 passed, 12.9s`, dual-theme desktop+mobile, zero console/page/overflow errors), `119/119` Pytest, `ruff` (`47` files), `bandit` (`0` High), `15/15` contracts, `28/28` Vitest, `tsc`, ESLint, Next.js 16 default build, hygiene scans (`0` violations), and write `docs/PHASE_REPORTS/PHASE_7_REPORT.md`.

## Phase 8 — Studio-Grade Zero-Confusion UX Overhaul
- [x] Phase 8A (Complete): Clean-slate Top-5 UI/UX stack (`DESIGN.md`, `ui-ux-pro-max`, `impeccable`, `web-design-guidelines`, `shadcn/ui`, `@axe-core/playwright`, `apex-ux-clarity`), static-allowlisted `/samples` API (`+4` Pytest), `uxCopy.ts`, root `TooltipProvider` + `Toaster`, 4-tab shell, 3-step onboarding + 1-click sample cards, `CommandDialog`, `SheetPickerModal` `Dialog`, `WorkspaceSidebar` `Sheet` + rename/delete `Dialog`s, `bg-accent` contrast fix, `124/124` Pytest, `32/32` Vitest, `0` purity leaks, `PHASE_8A_REPORT.md`.
- [x] Phase 8B (Complete): Screen-by-screen studio redesign (`EChartsCanvas` portal resize fix, `PipelineStepper`, `GlobalFilterBar`, `KpiCardStrip`, `ChartCard` 3-icon + `DropdownMenu`, `LineageDrawer` `Sheet`, `ExpandedChartModal` `Dialog`, `HealthStudio` `Switch`es, `DataExplorer` `Tabs`, `CopilotDrawer` `Sheet` + starter chips + `Pin to Overview`, `PredictiveStudio` `Tabs` + `Forecast Accuracy` + `Slider`s + `cleanDuplicateLabel`, 4-card `ExportStudio`), `15/15` contracts, `36/36` Vitest, `0` purity leaks across `59` files, `124/124` Pytest solo, `PHASE_8B_REPORT.md`.
- [x] Phase 8C (Complete): `impeccable` + `web-design-guidelines` `file:line` fixes (`Slider` thumb `aria-label`, heading hierarchy `<h1>→<h2>→<h3>`, `overscroll-contain`, `focus-visible`, `…`, `touch-action: manipulation`, dark `<select>`, `DataExplorer` `<TabsContent>` ARIA fix, `sonner` toast contrast fix, `<pre tabIndex={0}>`, `z-40`/`z-[400]`/`z-[500]` overlay stacking, `buildChartOption` axis clearance + ISO date trim, symmetric `KpiCardStrip`), Playwright + `@axe-core/playwright` dual-theme WCAG AA E2E (`1 passed, 20.8s`, `0` critical/serious violations), default prod build (`127.0.0.1:8000`), `124/124` Pytest solo, `bandit` (`0` High), `15/15` contracts, `36/36` Vitest, `0` purity leaks across `59` files, and `PHASE_8C_REPORT.md`.

## Phase 9 — Zero-Terminal Frontend AI Setup Hub & 1-Click Launchers (Complete)
- [x] Task 9.1: Add `AISettingsStatus`, `AISettingsTestRequest`, `AISettingsTestResult`, `AISettingsSaveRequest` (+ `AIKeyCheckResult`) to `apps/api/contracts/models.py`, Draft 2020-12 JSON Schemas, Zod v4 mirrors, and parity fixtures (`18` schemas, `19/19` tests).
- [x] Task 9.2: Build atomic `ai/settings_store.py` (POSIX `0600`, masking, SSRF guard, precedence `frontend -> .env -> offline`), dynamic `get_llm_provider()` hot-reload in `ai/provider.py` (preserving `llm_disabled` code), `api/v1/settings.py` (`x-goog-api-key` live probe + OpenAI `/models` discovery), `_SECRET_FIELD_NAMES` updates, `_system` skip in `storage.py`, and `22` new backend tests (`test_phase9_ai_settings.py`).
- [x] Task 9.3: Build `AiStatusBadge`, `AiSetupCards` (3 Smart Setup Cards + Connected State management), `AiSetupDialog`, `Step 0` collapsible onboarding banner, `CommandPalette` entry, proactive/503 auto-intercept + auto-resume in `ApexWorkspace` & `CopilotDrawer`, and `5` new Vitest tests (`phase9AiSetup.test.tsx`).
- [x] Task 9.4: Create `Start APEX BI.bat` (CRLF, explicit `"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe"`), `Start APEX BI.command` (POSIX LF), and update `README.md` Quickstart #1.
- [x] Task 9.5: Apply `impeccable` + `web-design-guidelines` polish (`focus-visible:ring-2`, `translate="no"`, `text-ink` contrast on `bg-accent-subtle`, `max-w-5xl`, `popover z-[500]`, `sonner expand visibleToasts={3}`), pass Playwright + `@axe-core/playwright` (`1 passed, 19.4s`), `150/150` Pytest solo, `ruff` (`51` files), `bandit` (`0` High), `19/19` contracts, `41/41` Vitest, `tsc`, ESLint, default prod build, `0/0/0/0/0` purity scan (`63` files), and write `docs/PHASE_REPORTS/PHASE_9_REPORT.md`.

## Phase 10 — Bulletproof Post-API-Key AI Pipeline (Complete)
- [x] Task 10.1: Add structured JSON Gemini key probe (`api/v1/settings.py`), settings generation counter (`ai/settings_store.py`), `_GeminiCircuitBreaker`, `sanitize_json_schema_for_gemini()` (stripping state-heavy grammar bounds -> `0` HTTP `400` downgrades live), and `reasoning -> fast` fallback (`ai/provider.py`).
- [x] Task 10.2: Build `ai/sql_guard.py` (semantic role classification, non-additive `SUM` blocking, `NULLIF` division AST rewrite, finite-value check, safety-floor dashboard blueprint), enrich `context_builder.py`, clamp `ChartBlueprint` presentation indices (`ai/schemas.py`), upgrade `fact_checker.py` (word scales, multipliers, strict sign parity, self-verifying `build_deterministic_summary()`), and add Stage 4 transient-error fallback in `orchestrator.py`.
- [x] Task 10.3: Add per-workspace `409 build_already_running` lock, `10s` SSE keepalives & disconnect cleanup (`dashboard.py`, `chat.py`), `FactCheckReportSchema` Zod mirror fields (`lib/api/schemas.ts`), `PipelineStepper` recovery CTAs, revenue-prioritized `CopilotDrawer` chips, and mobile-responsive `sonner.tsx`.
- [x] Task 10.4: Add `test_phase10_ai_accuracy_stability.py` (`10` tests), pass `ruff` (`53` files), solo `162/162` Pytest (`1` deselected), `bandit` (`0` High), `19/19` contracts, `42/42` Vitest, `tsc`, ESLint, Next.js `16.5.3` build (`127.0.0.1:8000`), `0/0/0/0/0` purity scan (`63` files), live 4-dataset Gemini E2E + 2 Copilot turns (`LIVE_ALL_OK=TRUE`, `0` schema downgrades, `0` parse fallbacks, `0` unverified claims), and write `docs/PHASE_REPORTS/PHASE_10_REPORT.md`.

## Phase 11 — Production Packaging, v1.0.0 & Vercel Live Deployment
- [x] Task 11.1: Audit `.gitignore` (exclude `.env*` except `.env.example`, `ai_settings.json`, `data/workspaces/`, `apps/api/data/`, `stress_*`, `.vercel/`), confirm `SECRET_LEAKS=0` (`328` files), `FORBIDDEN_STAGED=0`, `FILES_OVER_5MB=0`.
- [x] Task 11.2: Add hosted preview mode (`runtimeConfig.ts`, `HostedPreviewBanner.tsx`, updated `ApiHealthBadge`/`UploadDropzone`/`ApexWorkspace`/`client.ts`/`CopilotDrawer`), `vercel.json`, `.vercelignore`, `LICENSE` (MIT), `.github/workflows/ci.yml`, `render.yaml`, `skipif` CI guard on `test_phase1_stress_1m.py`, and polished `README.md`.
- [x] Task 11.3: Pass full post-polish gate (`ruff` clean, solo `162/162` Pytest, Bandit `0` High, `19/19` contracts, `42/42` Vitest, `tsc`, ESLint, Next.js `16.5.3` build, `0/0/0/0/0` purity scan across `65` files).
- [x] Task 11.4: Deploy `https://apex-bi.vercel.app` live via Vercel CLI (`READY`, `HTTP 200`, Playwright `1440×900` & `390×844` verified with `0` console/page/network/overflow errors), commit locally (`main` + annotated `v1.0.0`), and write `docs/RELEASE_V1_REPORT.md`.
- [ ] Task 11.5: Run the one-shot `gh repo create --push` / `git push origin v1.0.0` / `gh release create v1.0.0` block from `docs/RELEASE_V1_REPORT.md` in your terminal (autonomous `git push` blocked by pre-tool hook).
