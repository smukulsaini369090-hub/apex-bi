# APEX BI — Real-User End-to-End Live QA Report

**Date:** 2026-12-31  
**Workspace:** `C:\Users\mukul\.gemini\antigravity\scratch\apex-bi`  
**OS / Runtime:** Windows 11 · Python `3.13.16` · Next.js `16.5.3` (Turbopack, production build) · Chromium (Playwright headless)  
**Test Mode Disclosure:** `AI_TEST_MODE: LOCAL_HTTP_STUB`  
- Checked local live AI routers prior to boot: `http://localhost:4000/v1/models` (DOWN), `http://localhost:11434/v1/models` (DOWN), `http://localhost:1234/v1/models` (DOWN); `data/workspaces/_system/ai_settings.json` absent; `GEMINI_API_KEY` env var unset.
- All non-AI flows (sample ingestion, multi-sheet Excel upload/merge, cleaning, Data Explorer, cross-filtering, forecasting, anomalies, What-If simulator, exports, workspace CRUD, theme/responsive/Axe audits, and real outbound Gemini `401` probe on bogus key) ran **100% live** against real FastAPI + DuckDB + Polars + Next.js production servers on isolated ports.
- Isolated URLs: Web `http://127.0.0.1:13020` · API `http://127.0.0.1:18020` · Local OpenAI-compat stub `http://127.0.0.1:18021/v1` (temporary workspace root under `%TEMP%\apex_qa_live_*`, leaving `./data/workspaces/` untouched with `0` QA workspaces).
- Note on `/browser` subagent: An additional interactive `browser` subagent run (`0f95ec80-621a-47a8-a083-c7c44e4a6958`) was canceled externally before finishing. All 12 journeys below were executed and visually inspected via live headless Chromium Playwright runs, full-resolution screenshots across `1440×900`, `1280×720`, and `390×844` in both **Obsidian OLED Dark** and **Porcelain Light**, `@axe-core/playwright` (`wcag2a`, `wcag2aa`), and direct binary inspection of all 8 downloaded files.

---

## 1. 12-Journey Live Scorecard (Post-Fix Re-Verification)

| # | Journey | Status | Latency | Console Errors | Page Errors | Unexpected HTTP ≥400 | Axe Critical/Serious | Overflow |
| :---: | :--- | :---: | ---: | :---: | :---: | :---: | :---: | :---: |
| 1 | Cold Start & Smart AI Setup Cards (incl. real Gemini `401` bogus-key probe + hot-reload to `AI Ready`) | **PASS** | `660 ms` load / `4,754 ms` total | 0 | 0 | 0 | 0 | 0 |
| 2 | 1-Click Sample (`E-commerce`), `finance_multisheet.xlsx` (merge + single), `saas_metrics_dirty.csv`, 3 bad-file probes (`.exe`, `.txt`, `0-byte .csv`) | **PASS** | `4,083 ms` | 0 | 0 | 0 | 0 | 0 |
| 3 | Data & Health Studio (score, 5 dims, PII alerts, Switch + `Apply Changes`, Raw vs Cleaned Data Explorer, empty search) | **PASS** | `59 ms` clean / `4,621 ms` total | 0 | 0 | 0 | 0 | 0 |
| 4 | Autonomous Dashboard Gen (SSE), 4 ECharts canvases, `Verify Math & SQL` Sheet, Expand Dialog, PNG + CSV toolbar downloads | **PASS** | `444 ms` gen / `5,424 ms` total | 0 | 0 | 0 | 0 | 0 |
| 5 | Interactive Cross-Filtering (bar click → `category = "Beauty"` / `5,107 of 25,000 rows`), Q→Y time drill-down | **PASS** | `997 ms` | 0 | 0 | 0 | 0 | 0 |
| 6 | Ask AI Copilot (Chart handoff, starter chip, inline `459×210` waterfall chart, `Pin to Overview`, `F5` reload persistence) | **PASS** | `2,370 ms` | 0 | 0 | 0 | 0 | 0 |
| 7 | Predict & What-If Studio (Forecast `87.4%` accuracy + fan chart, Anomalies + root-cause explain, Simulator `Upside` + `Reset`) | **PASS** | `250 ms` forecast / `5,175 ms` total | 0 | 0 | 0 | 0 | 0 |
| 8 | Real Export Binaries (PDF, PPTX, CSV, XLSX, Parquet + filtered CSV matching exact `5,107` `Beauty` rows) | **PASS** | `5,923 ms` | 0 | 0 | 0 | 0 | 0 |
| 9 | Workspace History Sidebar, `Ctrl+K` keyboard nav, Rename (`QA Renamed SaaS`), Delete Confirmation | **PASS** | `1,247 ms` | 0 | 0 | 0 | 0 | 0 |
| 10 | Dual-Theme Visual Screenshot & Axe Audit (`1440×900`, `1280×720`, `390×844` × `oled` + `light`) | **PASS** | `4,012 ms` | 0 | 0 | 0 | 0 | 0 |
| 11 | Disconnect → Offline Analytics, Zero-503 `AiSetupDialog` Intercept, Double-Click `Apply Changes`, Stale Banner | **PASS** | `1,572 ms` | 0 | 0 | 0 | 0 | 0 |
| 12 | Root-Cause Fixes, Live Re-Verify & Full-Stack Regression Gates (see §4) | **PASS** | — | 0 | 0 | 0 | 0 | 0 |

**Raw Telemetry Summary:** `passed: 11, failed: 0, consoleErrors: 0, consoleWarnings: 0, pageErrors: 0, requestFailures: 0, unexpectedHttpErrors: 0, expectedNegativeHttp: 0, axeViolations: 0, overflowFailures: 0, downloads: 8`.

---

## 2. Export Binary Audit (All 8 Real Downloaded Files)

| File | Suggested Filename | Bytes | Binary / Content Verification |
| :--- | :--- | ---: | :--- |
| PDF Report | `E-commerce_Sales_Orders_executive_report.pdf` | `200,366` | `%PDF-1.4` header, **5 pages**, `11` decoded `ASCII85Decode+FlateDecode` streams (`8,438,169` decoded bytes); confirmed text contains `E-commerce`, `Total Revenue`, `7.63M`, `25,000`, `Data Health`, `Lineage`, `SELECT`, `dataset_cleaned` |
| PowerPoint Deck | `E-commerce_Sales_Orders_executive_deck.pptx` | `218,173` | Valid `PK` Zip archive, **10 slides** (`slide1.xml`..`slide10.xml`), **5 embedded media PNG charts** |
| CSV (Unfiltered) | `E-commerce_Sales_Orders_cleaned.csv` | `2,913,563` | **25,000 rows × 13 cols**, categories `['Apparel', 'Beauty', 'Electronics', 'Home', 'Sports']`, **`0` formula-injection risk cells** |
| CSV (Filtered) | `E-commerce_Sales_Orders_cleaned.csv` | `590,722` | **5,107 rows × 13 cols**, unique category **`['Beauty']`** — matches live Global Filter Bar (`5,107 of 25,000 rows`) |
| Excel (`.xlsx`) | `E-commerce_Sales_Orders_cleaned.xlsx` | `1,770,353` | Valid `PK` Office Zip, **25,000 data rows** readable via `openpyxl` |
| Parquet | `E-commerce_Sales_Orders_cleaned.parquet` | `344,537` | `PAR1` header **and** footer magic bytes, readable via Polars with shape **`(25000, 13)`** |
| Chart PNG | `revenue-by-category.png` | `45,593` | Valid PNG header (`89504e470d0a1a0a`) |
| Chart CSV | `revenue-by-category.csv` | `148` | Valid CSV header `['category', 'revenue']`, **5 rows** |

---

## 3. Bugs & UX Friction Discovered Live & Fixed

| # | Severity | Issue Discovered During Live QA | Exact Fix Applied | Verified After Fix |
| :---: | :---: | :--- | :--- | :--- |
| 1 | **High (Functional)** | `SheetPickerModal` initialized `multiChoice` to `[]` while mounted before a multi-sheet file was uploaded; clicking **Combine all sheets together** on `finance_multisheet.xlsx` showed `"Select at least 2 sheets to combine."` | Split `SheetPickerBody` with `key={${workspaceId}-${open}}` so all sheets pre-select automatically on merge mode, and clear error on mode switch (`apps/web/src/components/workspace/SheetPickerModal.tsx`) | `J2` PASS — `Ledger`, `CostCenters`, `Budgets` pre-selected & merged cleanly |
| 2 | **High (Axe Critical)** | Mobile (`390×844`) compact `Upload Dataset` button hid its visible text via `hidden sm:inline` with no `aria-label` → Axe `[critical] button-name` | Added explicit `aria-label` (`"Upload Dataset"` / `"Uploading dataset X%"`) (`apps/web/src/components/workspace/UploadDropzone.tsx`) | `0` Axe critical violations on `390×844` OLED & Light |
| 3 | **Medium (Axe Serious)** | `SheetPickerModal` active-mode subtitle used `text-ink-muted` over `bg-accent-subtle` → contrast `4.37:1` (below `4.5:1`) | Upgraded active description text to `text-ink-secondary` (`apps/web/src/components/workspace/SheetPickerModal.tsx`) | `0` Axe serious violations across dialog |
| 4 | **Medium (Visual)** | `1280×720` laptop header squeezed `APEX BI` + dataset pill + 4 nav tabs + `Ctrl+K` + `Obsidian OLED` + `AI Ready` + `Ask AI` into ~`1,288px`, clipping `Exports` against `Ctrl+K` | Moved `nav` wrap breakpoint to `xl` with `shrink-0 xl:overflow-visible`, narrowed dataset pill below `1400px` (`max-w-[160px]`, row count `min-[1400px]:inline`), and collapsed `ThemeToggle` text label below `1360px` (`apps/web/src/components/workspace/ApexWorkspace.tsx`, `apps/web/src/components/ThemeToggle.tsx`) | Visually confirmed crisp single-row header with generous spacing in `j10_overview_1280_light.png` & `j10_overview_1280_oled.png` |
| 5 | **Medium (Visual)** | On Forecast fan chart (`j7_forecast_1440_oled.png`), `order_date` x-axis title collided vertically with the `dataZoom` slider; compact `210px` inline Copilot chart clipped y-axis title (`gross_revenue`) | Increased `dataZoom` bottom clearance (`bottom: 66`, `outerBounds.bottom: 44`), bumped non-legend grid `top` to `24` (`outerBounds.top: 16`), and removed redundant `order_date` title on Forecast chart (`apps/web/src/components/charts/buildChartOption.ts`, `apps/web/src/components/predictive/ForecastPanel.tsx`) | Visually confirmed clean spacing in re-captured `j7_forecast_1440_oled.png` & `j6_copilot_waterfall_oled.png` |
| 6 | **Low (UX Consistency)** | `ApiHealthBadge` kept displaying static `LLM PROVIDER: disabled` after hot-reloading a local AI router from the frontend UI | Synced `LLM Provider` readout directly with live Zustand `aiStatus` (`apps/web/src/components/ApiHealthBadge.tsx`) | Visually confirmed `openai_compat` immediately in `j1_ai_connected_state_oled.png` |
| 7 | **Low (Console Noise)** | Opening an unbuilt workspace called `GET /api/v1/workspaces/{id}/dashboard`, logging a browser `404` console error even though React handled it gracefully | Checked `!wsMeta || wsMeta.has_dashboard` before fetching persisted dashboard (`apps/web/src/components/workspace/ApexWorkspace.tsx`) | `consoleErrors: 0`, `expectedNegativeHttp: 0` |

---

## 4. Final Full-Stack Regression Gates (Executed After Final Edits)

| Gate | Command | Result |
| :--- | :--- | :--- |
| **Contracts Parity** | `npm run test:contracts` | **19/19 passed** (`18` schemas) |
| **Frontend Unit Tests** | `npm run test:web` | **9/9 files, 41/41 passed** |
| **TypeScript Strict** | `npm run typecheck` | **0 errors** |
| **ESLint** | `npm run lint` | **0 errors, 0 warnings** |
| **Default Production Build** | `npm run build` (`NEXT_PUBLIC_API_BASE_URL=http://127.0.0.1:8000`) | **Clean** (Next.js 16.5.3 Turbopack) |
| **Frontend Purity Scan** | `apps/web/src` (`63` files) | `0` raw colors, `0` `any`, `0` `@ts-ignore`/`dangerouslySetInnerHTML`, `0` runtime `containLabel`, `0` unmapped TW colors |
| **Backend Format & Lint** | `ruff format --check .` & `ruff check .` | **51 files formatted**, **All checks passed** |
| **Backend Security** | `bandit -r apps/api -ll -x apps/api/tests,apps/api/.venv` | **0 High** (`19` pre-existing Medium Low-conf `B608`, `11` Low, `0` `#nosec`) |
| **Backend Tests (Solo)** | `uv run --directory apps/api pytest -v` | **150 passed, 1 deselected (`33.82s`)** |

---

## 5. Honest First-Time User Verdict: **9.2 / 10**

- **What shines immediately:**
  - **5-second onboarding clarity:** Dropzone, 3-step micro-guide, and 3 real 1-click sample cards communicate value immediately with zero jargon or cluttered chrome.
  - **Zero-terminal AI setup:** The 3 Smart Setup Cards (`Google Gemini`, `Local AI / Custom Router`, `Offline Analytics Mode`) handle invalid keys calmly (`HTTP 401` with exact masked badge + fix advice), hot-reload instantly with zero restarts, and gracefully intercept offline `Build Dashboard` / `Ask AI` clicks without ever exposing raw `503` errors.
  - **Institutional visual discipline:** Both **Obsidian OLED Dark** and **Porcelain Light** look cohesive, crisp, and calm across `1440×900`, `1280×720`, and `390×844` with `tabular-nums`, accessible contrast (`0` Axe violations), and fast local DuckDB compute (`40–59 ms` cleaning, `250 ms` forecasting, `444 ms` dashboard generation).
- **Optional post-launch polish ideas (non-blocking):**
  1. When several actions fire rapidly in sequence (e.g., rename + delete + bulk exports), `expand visibleToasts={3}` keeps all 3 readable for accessibility but can briefly stack high over the right edge of `390px` mobile screens; dismissing prior duplicate toasts or using `top-center` on `<640px` would keep mobile charts unobstructed during rapid clicks.
  2. In `Ask AI` Copilot starter chips, consider excluding raw numeric price columns like `unit_price` when a primary revenue column (`gross_revenue`) exists so the default chip reads *"Why did gross_revenue change?"* instead of *"Why did unit_price change?"*.
