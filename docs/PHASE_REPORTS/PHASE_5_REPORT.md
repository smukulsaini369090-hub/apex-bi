# PHASE 5 REPORT — Global Cross-Filtering, Drill-Downs & "Talk to Your Data" Copilot

**Date:** 2026-12-31  
**Status:** Verified & Complete (STOP gate active — awaiting `PROCEED TO PHASE 6`)

---

## 1. Files Created / Modified

### Backend (`apps/api/`)
- **Modified:** `apps/api/engine/storage.py` — Added `chat_turns` and `pinned_widgets` SQLite tables plus `save_chat_turn`, `load_chat_history`, `save_pinned_widget`, `delete_pinned_widget`, and `load_pinned_widgets`.
- **Created:** `apps/api/engine/root_cause.py` — Deterministic DuckDB period-split variance/contribution decomposition engine (`run_root_cause_decomposition`) with exact residual additivity correction and verified `waterfall` `ChartSpec` + `LineageMeta` output (uses typed `SeriesEncoding`).
- **Created:** `apps/api/engine/cross_filter.py` — `rewrite_time_granularity_sql` using `sqlglot` AST traversal (`exp.TimestampTrunc`, `exp.DateTrunc`, and `exp.Anonymous` `date_trunc`), schema validation against `DESCRIBE dataset_cleaned`, and bounded-concurrency `recompute_dashboard_with_filters`.
- **Modified:** `apps/api/ai/schemas.py` — Added `pinned_charts: list[ChartSpec]` to `DashboardEnvelope`.
- **Modified:** `apps/api/ai/fact_checker.py` — Fixed comma-formatted decimal parsing in `_CLAIM_RE` (`\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?`) so currency strings like `$1,537,197.12` match as a single claim instead of splitting `.12` as an unverified digit.
- **Created:** `apps/api/ai/copilot.py` — Conversational Copilot orchestrator (`stream_copilot_turn`) supporting `sql`, `python`, and `root_cause` modes, 3× SQL self-healing loop, PII-redacted schema context, deterministic `fact_checker` + 1 correction pass + `scrub_unverified_sentences` prior to streaming `token` chunks, and SQLite turn persistence.
- **Created:** `apps/api/api/v1/chat.py` — `POST /api/v1/workspaces/{id}/chat` (POST SSE), `GET /api/v1/workspaces/{id}/chat/history` (returns `list[ChatTurn]`), `POST /api/v1/workspaces/{id}/widgets/pin` (`201`), and `DELETE /api/v1/workspaces/{id}/widgets/{chart_id}`.
- **Modified:** `apps/api/api/v1/dashboard.py` — Added `DashboardFilterRequest`, `DashboardFilterResponse`, `POST /api/v1/workspaces/{id}/dashboard/filter`, and populated `pinned_charts` in `GET /api/v1/workspaces/{id}/dashboard`. Fixed import ordering (`I001`).
- **Modified:** `apps/api/main.py` — Mounted `chat_router`.
- **Created:** `apps/api/tests/test_phase5_crossfilter_copilot.py` — Unit and integration tests covering `sqlglot` AST time-granularity rewrite, adversarial filter column/value SQLi probes, cross-filter accuracy and quarterly drill-down, root-cause exact additivity + waterfall `ChartSpec`, scripted-LLM Copilot SSE self-healing + fact-check correction + history reload + Pin/Unpin persistence and cross-filter recomputation.

### Frontend (`apps/web/`)
- **Modified:** `apps/web/src/lib/api/schemas.ts` — Added `TimeGranularityDrillSchema`, `DashboardFilterResponseSchema`, `PinWidgetResponseSchema`, `pinned_charts` on `DashboardEnvelopeSchema`, and `CopilotSSEEvent` union / `parseCopilotSSEEvent`.
- **Modified:** `apps/web/src/lib/api/sse.ts` — Added `streamCopilotChat` chunk-safe POST SSE stream parser.
- **Modified:** `apps/web/src/lib/api/client.ts` — Added `filterWorkspaceDashboard`, `getChatHistory`, `pinChartWidget`, and `unpinChartWidget`.
- **Modified:** `apps/web/src/store/workspaceStore.ts` — Added global filter pills (`upsertGlobalFilter` toggle-on-reclick, remove, clear), time-granularity drill state, `pinnedCharts`, and Copilot drawer/streaming/chart-context state.
- **Created:** `apps/web/src/components/workspace/GlobalFilterBar.tsx` — Active filter pills, matched row counts, individual pill removal, and 1-click "Clear All Filters".
- **Created:** `apps/web/src/components/copilot/CopilotDrawer.tsx` — Collapsible right-hand Copilot drawer with active filter badge, starter questions, streaming assistant response, inline ECharts visualization, root-cause driver breakdown, collapsible Verified SQL & Lineage accordion, fact-check badge, 1-click Pin to Dashboard button, and defensive `scrollIntoView` availability guard.
- **Modified:** `apps/web/src/components/charts/EChartsCanvas.tsx` — Added `onPointClick` and debounced `onRangeSelect` (`datazoom`) listeners with strict `unknown` narrowing (zero `any`, zero `@ts-ignore`).
- **Modified:** `apps/web/src/components/charts/ChartCard.tsx` — Added `Y/Q/M/D` drill buttons, "Ask AI about this Chart" handoff button, Unpin button, and click/range cross-filter forwarding.
- **Modified:** `apps/web/src/components/workspace/CommandPalette.tsx` — Added "Open AI Copilot (Talk to Your Data)".
- **Modified:** `apps/web/src/components/workspace/ApexWorkspace.tsx` — Mounted `GlobalFilterBar`, `CopilotDrawer`, header "Copilot" button, filter/drill/unpin handlers, chat history loading on workspace switch, and Pinned Copilot Widgets section.
- **Created:** `apps/web/src/components/workspace/phase5Components.test.tsx` — Vitest + RTL tests covering `GlobalFilterBar`, `workspaceStore` filter toggle/remove transitions, "Ask AI about this Chart" handoff, chunked Copilot POST SSE parsing, and inline chart Pin-to-Dashboard flow (with a test-only `EChartsCanvas` stub for jsdom canvas compatibility).

---

## 2. Exact Verification Commands & Raw Results

### Backend (`apps/api/`)
- `uv run --directory apps/api ruff format .` → `3 files reformatted, 36 files left unchanged`
- `uv run --directory apps/api ruff format --check .` → `39 files already formatted` (`FORMAT_EXIT=0`)
- `uv run --directory apps/api ruff check .` → `All checks passed!` (`RUFF_EXIT=0`)
- `uv run --directory apps/api pytest -v` → **`110 passed, 1 deselected in 28.27s`** (`PYTEST_EXIT=0`; 1 deselected is opt-in `@pytest.mark.live_llm`)
- `bandit -r apps/api -ll -x apps/api/tests,apps/api/.venv` → `Total issues: High: 0, Medium: 12, Low: 7` (0 `# nosec` suppressions; 8 pre-existing Medium `B608` from Phases 1–2 plus 4 new Low-confidence Medium `B608` in `apps/api/engine/root_cause.py:161,180,241,259` where identifiers come strictly from `DatasetProfile.columns` quoted via `_quote_ident()` and run solely through `execute_sandboxed_sql`). Note: Bandit exits `1` when any Medium/Low finding is present.

### Contracts, Frontend & Purity (`packages/contracts/`, `apps/web/`)
- `npm run test:contracts` → **`13/13 passed`** (`344.11ms`, `CONTRACTS_EXIT=0`)
- `npm run test:web` → **`4 passed (4), 23 passed (23)`** (`2.80s`, `WEBTEST_EXIT=0`)
- `npm run typecheck` → **0 errors** across `@apex-bi/contracts` and `@apex-bi/web` (`TSC_EXIT=0`)
- `npm run lint` → **0 errors, 0 warnings** (`LINT_EXIT=0`)
- `npm run build` → **Next.js 16.5.3 (Turbopack) clean build** (`Compiled successfully in 2.4s`, TypeScript `3.9s`, static prerender `/` and `/_not-found`, `BUILD_EXIT=0`)
- Hygiene regex scan across `apps/web/src` (`31` `.ts/.tsx/.css` files):
  - `RAW_COLOR_MATCHES: 0`
  - `DANGEROUS_HTML_OR_TSIGNORE_MATCHES: 0`
  - `TS_ANY_MATCHES: 0`

### Live Full-Stack Smoke Check (`18006` FastAPI, `18007` local OpenAI-compat stub, `13006` Next.js production)
- `WEB_ROOT`: `HTTP 200 OK`
- `UPLOAD` (`ecommerce_dirty.csv`): `HTTP 201`, `rows_cleaned=24250`
- `DASHBOARD_SSE`: `events=14`, `last=dashboard_complete`, `cors=http://localhost:3000`
- `CROSS_FILTER` (`category = "Beauty"`, `time_granularity = "quarter"`): `HTTP 200`, `matched=4943/24250`, `beauty_rev=1537197.12` (exact match to independent SQL `1537197.12`), `quarter_buckets=11`, **`server_ms=94.06`**, **`wall_ms=117.1`** (<150ms target)
- `COPILOT_SSE`: `events=['thinking', 'query_executing', 'chart_ready', 'fact_check_result', 'token', 'token', 'turn_complete']`, `inline_chart=chart_chat_4013f221`, `wall_ms=130.2`
- `CHAT_HISTORY`: `turns=2`
- `PIN_LIFECYCLE`: `pin=201`, `reload=1`, `filtered_pin_rows=1` (Beauty only), `unpin_total=0`
- `CLEANUP`: `port_18006=False`, `port_18007=False`, `port_13006=False`, `tmp_exists=False`

---

## 3. Definition of Done (DoD) Checklist
- [x] `POST /api/v1/workspaces/{id}/dashboard/filter` validates filter columns against `DESCRIBE dataset_cleaned`, binds filter values via parameterized `sql_sandbox` temp-table filtering, supports `year|quarter|month|day` AST drill-down, and meets `<150ms` cross-filter latency (`94.06ms` server / `117.1ms` wall-clock on `ecommerce_dirty.csv`).
- [x] Deterministic root-cause variance decomposition (`apps/api/engine/root_cause.py`) asserts exact additivity (`sum(delta_abs) == total_delta`) and returns a verified `waterfall` `ChartSpec` with `LineageMeta`.
- [x] Copilot SSE endpoint (`POST /chat`), history reload (`GET /chat/history`), and widget pin/unpin (`POST /widgets/pin`, `DELETE /widgets/{chart_id}`) persist in `meta.sqlite`, enforce PII-redacted context + 3× SQL self-healing + numeric fact-checking, and recalculate pinned widgets under global cross-filters.
- [x] `GlobalFilterBar`, ECharts click-to-filter + `dataZoom` brush range select, `Y/Q/M/D` drill controls, `CopilotDrawer`, Command Palette entry, and "Ask AI about this Chart" handoff all implemented with 0 raw color literals, 0 `any`, 0 `@ts-ignore`, and 0 `dangerouslySetInnerHTML`.
- [x] All automated tests, linters, typechecks, production build, and live full-stack smoke check pass with clean port/temp teardown.

### Skipped / Deferred Checks
- Opt-in live LLM test (`@pytest.mark.live_llm`) skipped by default (requires `RUN_LIVE_LLM_TESTS=1` and live API credentials).
- Browser visual Playwright E2E suite is scheduled for **Phase 7**.

---

## 4. Defects Discovered & Fixed During Verification
1. **`sqlglot` 30.x DuckDB AST node (`apps/api/engine/cross_filter.py`):** `sqlglot` parses DuckDB `DATE_TRUNC('month', col)` as `exp.TimestampTrunc` rather than `exp.DateTrunc`, causing `rewrite_time_granularity_sql` to be a no-op. Updated to match `(exp.TimestampTrunc, exp.DateTrunc)` with `exp.Var(this=granularity)` (plus `exp.Anonymous` fallback). Quarterly drill-down now reduces 33 monthly buckets to 11 quarterly buckets.
2. **Comma-formatted decimals in numeric fact-checker (`apps/api/ai/fact_checker.py`):** `_CLAIM_RE` matched `\d{1,3}(?:,\d{3})+` without trailing `(?:\.\d+)?`, splitting values like `$1,537,197.12` into `$1,537,197` and an unverified `12`. Fixed the regex branch so formatted currency decimals verify accurately.
3. **Strict `SeriesEncoding` model (`apps/api/engine/root_cause.py`):** Replaced the plain dict inside `ChartSpec.series` with explicit `SeriesEncoding(...)` and cleaned up Ruff `E501`, `RUF001` (en-dash to hyphen), and `F541` findings.
4. **ECharts 6 `datazoom` event typing (`apps/web/src/components/charts/EChartsCanvas.tsx`):** Narrowed `handleZoom(rawParams: unknown)` cleanly to satisfy strict TypeScript `TS2345` without `any` or `@ts-ignore`.
5. **jsdom test environment guards (`CopilotDrawer.tsx`, `phase5Components.test.tsx`):** Guarded `scrollEndRef.current?.scrollIntoView` before calling it, and added a test-only `EChartsCanvas` stub inside `phase5Components.test.tsx` because jsdom lacks Canvas 2D context.
6. **Note (non-blocking):** ECharts 6 logs an info notice in jsdom/dev (`grid.containLabel` deprecated in favor of `grid.outerBounds`). Left Phase 4 `buildChartOption.ts` unchanged; can be migrated cleanly during Phase 6/7 polish.
