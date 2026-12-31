# APEX BI — Phase 8C Report: `impeccable` Critique, `web-design-guidelines` Audit & Playwright + `@axe-core/playwright` WCAG AA Proof

**Date:** 2026-12-31  
**Workspace:** `C:\Users\mukul\.gemini\antigravity\scratch\apex-bi`  
**Status:** Complete & 100% Verified (Phase 8 Final Gate Passed)

---

## 1. `file:line` Audit Fixes (`impeccable` + `web-design-guidelines` + Axe + Visual QA)

| File & Location | Category | Fix Applied |
|---|---|---|
| `apps/web/src/components/health/HealthStudio.tsx:168` | Heading Hierarchy | Fixed skipped `<h2>` → `<h4>` by changing `ColumnCard` title to `<h3>`. |
| `apps/web/src/components/workspace/ApexWorkspace.tsx:660` | Heading Hierarchy | Added fallback `<h1>Overview</h1>` when no dashboard has been generated yet so every tab always starts with `<h1>`. |
| `apps/web/src/components/ui/slider.tsx:7` | ARIA / A11y | Forwarded `aria-label` directly onto `SliderPrimitive.Thumb` (`role="slider"`), fixing screen-reader & Axe naming on Radix sliders. |
| `apps/web/src/components/ui/command.tsx:34` | Typography / Copy | Replaced ASCII `...` with typographic ellipsis `…` (`"Search for a command to run…"`). |
| `apps/web/src/components/ui/tabs.tsx:84` | Keyboard Focus | Added `focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2` to `TabsContent`. |
| `apps/web/src/components/ui/dialog.tsx:64` | Keyboard Focus | Added `focus-visible:ring-2 focus-visible:ring-ring/50` to `DialogContent`. |
| `apps/web/src/components/copilot/CopilotDrawer.tsx:362`, `LineageDrawer.tsx:71`, `SheetPickerModal.tsx:132`, `WorkspaceSidebar.tsx:162` | Scroll Containment | Added `overscroll-contain` to scrollable drawers, sheets, and modals. |
| `apps/web/src/components/workspace/WorkspaceSidebar.tsx:148` | Keyboard Focus | Upgraded search wrapper to `focus-within:ring-2 focus-within:ring-ring/40`. |
| `apps/web/src/app/globals.css:294` | Touch & Dark Selects | Added `touch-action: manipulation` on interactive controls and explicit `select, option` OKLCH background/foreground colors for Windows dark mode. |
| `apps/web/src/components/explorer/DataExplorer.tsx` | **Axe Critical Catch** | Wrapped the explorer table inside `<TabsContent value={view}>` so Radix `TabsTrigger` `aria-controls` always references a valid DOM `id` (`aria-valid-attr-value` eliminated). |
| `apps/web/src/components/ui/sonner.tsx:47` | **Axe Serious Catch** | Styled Sonner toast `description` with `!text-ink-secondary` + semantic overlay surface/border classes, eliminating low-contrast toast descriptions (`color-contrast`). |
| `apps/web/src/components/workspace/LineageDrawer.tsx:112`, `CopilotDrawer.tsx:78` | **Axe Serious Catch** | Added `tabIndex={0}`, `aria-label="Executed query code"`, and `focus-visible:ring-2` to scrollable SQL `<pre>` blocks (`scrollable-region-focusable`). |
| `apps/web/src/components/charts/buildChartOption.ts` | Visual Polish | Increased bottom clearance (`bottom: 54/46`, `outerBounds.bottom: 34/22`) so x-axis names (`"Category"`) never clip, and stripped `T00:00:00` in axis display formatters without mutating click/filter payloads. |
| `apps/web/src/components/charts/KpiCardStrip.tsx:58` | Visual Polish | Matched KPI grid column count symmetrically (`1→1`, `2→2`, `3→3`, `4+→4`) to eliminate empty trailing columns. |
| `ApexWorkspace.tsx:408`, `sheet.tsx`, `dialog.tsx`, `tooltip.tsx`, `dropdown-menu.tsx` | **Visual Z-Index Catch** | Established strict stacking hierarchy: sticky `<header>` (`z-40`) < `Sheet`/`Dialog` (`z-[400]`) < `Tooltip`/`DropdownMenu` (`z-[500]`) so drawers never clip behind the top bar. |

---

## 2. Playwright + `@axe-core/playwright` Dual-Theme WCAG AA Proof

Ran headless Chromium (`apps/web/e2e/apex-e2e.spec.ts`) against isolated live FastAPI (`:18011`), Next.js 16 production server (`:13010`), and deterministic OpenAI-compatible stub (`:18010`).

- **Result:** **`1 passed (20.8s)`**
- **Viewports Checked:** Desktop (`1440×900`) and Mobile (`390×844`)
- **Axe `wcag2a` + `wcag2aa` Views Verified (0 critical, 0 serious violations):**
  - Onboarding (`oled` & `light`)
  - Data & Health (`oled` & `light`)
  - Overview Dashboard (`oled` & `light`)
  - Verify Math & SQL `Sheet` (`oled` & `light`)
  - Ask AI Copilot `Sheet` (`oled` & `light`)
  - Predict & What-If: Forecast (`oled` & `light`), Anomaly Alerts (`light`), What-If Simulator (`oled` & `light`)
  - Exports Hub (`oled` & `light`)
- **End-to-End Flows Verified:**
  - 1-click Sample Dataset (`E-commerce Sales & Orders`) real ingestion + cleaning switch toggle + `Apply Changes`
  - `DataExplorer` `Cleaned Data` / `Original Raw Data` tabs + `Ctrl+K` `CommandDialog`
  - Non-zero ECharts Canvas bounding boxes (`width > 100 && height > 100`) on Overview, Expanded Chart `Dialog`, Ask AI Copilot `Sheet`, Forecast tab, and What-If Simulator tab
  - Cross-filter `Q` drill-down + `"Clear all filters"`, **Ask AI** starter chip + inline chart + **`Pin to Overview`** + Sonner toast
  - Real binary export signature checks from **Exports** tab (`%PDF-` and `PK` `.pptx`)
  - Reload persistence, inline rename (`Dialog`), and safe delete (`Dialog`) in Workspace History `Sheet`
- **Health & Cleanup:** `0` console errors · `0` uncaught page errors · `0` horizontal overflow · all temp ports (`18010`, `18011`, `13010`) confirmed free · `apps/web/test-results/` deleted · default production bundle rebuilt (`NEXT_PUBLIC_API_BASE_URL=http://127.0.0.1:8000`).

---

## 3. Final Full-Stack Release Gate (100% Green)

| Check | Exact Command | Result |
|---|---|---|
| Ruff Format | `uv run --directory apps/api ruff format --check .` | **`48 files already formatted`** |
| Ruff Lint | `uv run --directory apps/api ruff check .` | **`All checks passed!`** |
| Backend Pytest (solo) | `uv run --directory apps/api pytest -v` | **`124 passed, 1 deselected`** (`39.18s`; opt-in `live_llm` deselected) |
| Bandit SAST | `bandit -r apps/api -ll -x apps/api/tests,apps/api/.venv` | **`0 High`** (`19` reviewed Medium Low-conf `B608`, `11` Low, `0` `# nosec`, `10,585 LOC`) |
| Contracts Parity | `npm run test:contracts` | **`15/15 passed`** (`277.16ms`) |
| Frontend Vitest | `npm run test:web` | **`8/8 files, 36/36 passed`** (`4.01s`) |
| TypeScript | `npm run typecheck` | **`0 errors`** (`strict`, `noUncheckedIndexedAccess`, `exactOptionalPropertyTypes`) |
| ESLint | `npm run lint` | **`0 errors, 0 warnings`** |
| Default Prod Build | `NEXT_PUBLIC_API_BASE_URL=http://127.0.0.1:8000 npm run build` | **Passed** — Next.js 16.5.3 (Turbopack), `3/3` static pages |
| Purity Scan (`59` files) | Python regex scan of `apps/web/src` | `RAW_COLOR_MATCHES: 0` · `DANGEROUS_HTML_OR_TSIGNORE_MATCHES: 0` · `TS_ANY_MATCHES: 0` · `RUNTIME_CONTAIN_LABEL_MATCHES: 0` · `UNMAPPED_TW_COLOR_MATCHES: 0` |
| Playwright + Axe E2E | `npx playwright test` (isolated temp ports) | **`1 passed (20.8s)`** · `0` critical/serious Axe violations |

---

## 4. Phase 8 Summary

Phase 8 (8A + 8B + 8C) is verified and complete. APEX BI now ships with a unified Top-5 UI/UX governance stack (`DESIGN.md`, `ui-ux-pro-max`, `impeccable`, `web-design-guidelines`, `apex-ux-clarity`), 15 OKLCH-hardened `shadcn/ui` primitives, 1-click real sample onboarding, a 4-tab zero-confusion layout (`Overview`, `Data & Health`, `Predict & What-If`, `Exports`) + persistent `Ask AI` Copilot, and automated Playwright + `@axe-core/playwright` dual-theme WCAG AA proof.
