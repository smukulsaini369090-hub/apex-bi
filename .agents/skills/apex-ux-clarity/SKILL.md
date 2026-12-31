---
name: apex-ux-clarity
description: "Use when designing, building, simplifying, or reviewing any APEX BI frontend screen, tab, modal, chart card, onboarding state, tooltip, or microcopy. Enforces 3-second comprehension, 4-tab navigation with persistent Copilot, progressive disclosure, plain-language labels with hover tooltips, 5-second zero-friction onboarding, and 100% OKLCH visual restraint."
---

# APEX BI — Zero-Confusion UX Clarity Skill

Enforces **A-to-Z self-explanatory simplicity** across every screen in **APEX BI**. Every decision optimizes for instant clarity by both executive non-technical users and quantitative analysts—without sacrificing deterministic rigor or verifiable lineage.

## 1. The 3-Second Comprehension Rule

- Every user must understand **what a screen shows**, **why it matters**, and **what to click next** within 3 seconds—without reading documentation.
- State the outcome, not the plumbing:
  - Prefer `"Verify Math & SQL"` over `"LineageMeta Payload"`.
  - Prefer `"Forecast Accuracy: 88.3%"` over `"MAPE: 11.65%"` (put raw `MAPE`/`RMSE` inside the diagnostic tooltip or drawer).
  - Prefer `"Exact Formula Mode"` / `"Estimated Impact Mode"` over `"exact_algebraic"` / `"empirical_elasticity"`.
- Write active, concrete labels (`"Upload Dataset"`, `"Apply Cleaning"`, `"Build Dashboard"`). Never use vague AI clichés (`"Elevate"`, `"Seamless"`, `"Empower"`, `"Unlock"`, `"Cutting-edge"`, `"Next-gen"`).

## 2. Locked Navigation Architecture

Keep top-level navigation calm, predictable, and capped at **4 primary tabs** plus persistent utilities:

1. **`Overview`** — Executive KPIs, active global filters, verified narrative summary, and interactive charts (including pinned Copilot charts).
2. **`Data & Health`** — Overall 0–100 Data Health Score, 5-dimension quality breakdown, reversible cleaning toggles, Before/After diff, and 1M-row virtualized Data Explorer.
3. **`Predict & What-If`** — Time-series forecasting with 80%/95% confidence bands, anomaly markers with root-cause attribution, and interactive What-If driver sliders.
4. **`Exports`** — 1-click Executive PDF report, 16:9 PowerPoint deck, and cleaned/raw CSV, XLSX, or Parquet downloads.

**Persistent Utilities (header):**
- Left: Collapsible **Workspace History** drawer.
- Right: **`Ctrl+K` Command Palette**, **`Ask AI` Copilot** drawer toggle, and instant **Obsidian OLED / Porcelain Light** theme toggle.

## 3. Progressive Disclosure

Keep the primary canvas uncluttered—show only the core decision, trend, and next action upfront:

- **Visible by default:** Human title, primary numeric value (`tabular-nums`), directional delta badge, chart visual, and concise 1-line takeaway.
- **Tucked inside `Sheet` / `Popover` drawers:** Raw SQL queries, `query_id`, `dataset_version_hash`, `rows_scanned`, `execution_ms`, `MAPE`/`RMSE` holdout splits, and advanced filter/model knobs.
- Never show walls of raw JSON, stack traces, or developer-only flags on the main workspace canvas.

## 4. Plain-Language Labels + Instant Hover Tooltips

- Every icon-only button, technical badge, and analytical control MUST include:
  1. An accessible `aria-label`.
  2. A 1-line `shadcn/ui` `Tooltip` explaining what clicking it does in plain English (e.g., `"Verify Math & SQL — Inspect exact DuckDB query and row count"`, `"Pin to Overview — Keep this chart synced with global filters"`).
- Never rely on placeholder text alone for form inputs; always pair inputs with visible `<label>` text or explicit accessible naming.
- Error states MUST explain both **what happened** and **how to fix it** (e.g., `"Model returned 404 — update GEMINI_FAST_MODEL in .env and restart scripts/dev.ps1."`).

## 5. 5-Second Zero-Friction Onboarding

- Empty state (no dataset loaded) MUST fit cleanly above the fold on `1440×900` with:
  1. Single clean drag-and-drop uploader listing supported formats (`.csv`, `.tsv`, `.xlsx`, `.json`, `.parquet`).
  2. **1-click sample dataset buttons** wired directly to real local benchmark files (zero mock data, zero fake numbers) so first-time users experience the full pipeline in one click.
  3. Subtle local API health indicator (never dominating the page when healthy).

## 6. Visual Restraint & Code Purity Gates

- Follow root `DESIGN.md` as the **single visual authority**.
- Strict **8px spacing rhythm**, generous whitespace, and zero nested cards-inside-cards.
- **Chart Card Action Limit:** At most **3 visible quick actions** per chart card (e.g., `Expand`, `Verify Math`, `Ask AI`); move secondary exports/toggles (`Export PNG`, `Export CSV`, `Half/Full Width`) into a `...` `DropdownMenu`.
- Enforce `tabular-nums` on every KPI, delta, cell, axis tick, pagination count, and slider readout.
- Render missing/null values as a muted em-dash (`—`), never alarming red unless indicating an actual error.
- **Hard Bans:** `0` raw hex/rgb/hsl color literals in `apps/web/src`, `0` `dangerouslySetInnerHTML`, `0` `any`, `0` `@ts-ignore`, `0` AI-slop gradients or glow halos.
