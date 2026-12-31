# APEX BI — Unified Design System (`DESIGN.md`)

**Status:** Single Visual Authority (Zero competing `MASTER.md` files)  
**Benchmark Synthesis:** Synthesized from structural discipline studied in **Linear** (4-step dark surface ladder + hairline borders + negative display tracking), **Stripe** (8px spacing rhythm + tabular numeric precision), **Vercel** (sentence-case hierarchy + monospace telemetry eyebrows + stacked hairline elevation on light), and **Retool** (calm dense tables + muted dashes for missing values instead of alarming red) — adapted 100% to APEX BI's locked **3-tier OKLCH Dual-Theme System**.  
**Product Mode:** `Operate` (analytical command center — precision, scanability, restraint, and zero gimmicks).

---

## 1. Non-Negotiable Visual Rules

1. **Zero Raw Color Literals in Source Code:** NEVER write `#hex`, `rgb()`, `rgba()`, `hsl()`, or `hsla()` inside `apps/web/src/**/*.ts`, `.tsx`, or `.css`. Consume Tailwind semantic utilities (`bg-canvas`, `bg-surface`, `text-ink`, `border-line`, `text-accent-fg`) or `var(--s-*)` / `var(--c-*)` tokens exclusively.
2. **Dual Native Themes (Zero-Flash Sync):**
   - **Obsidian OLED Dark (`data-theme="oled"`):** True OLED black canvas (`oklch(0 0 0)`), 4-step surface ladder, hairline borders, inset 1px top highlight — no muddy drop shadows.
   - **Porcelain Light (`data-theme="light"`):** Warm porcelain canvas (`oklch(0.9820 0.0041 91.45)`), pure white cards, crisp stone hairlines, subtle stacked lift — print-ready contrast.
   - Switching themes hot-swaps DOM tokens AND Apache ECharts 6 Canvas colors instantaneously via `resolveChartThemeTokens()` without page reload.
3. **Tabular Numerals Everywhere:** Apply `tabular-nums` (`font-variant-numeric: tabular-nums`) on EVERY KPI figure, delta pill, axis tick, table numeric cell, pagination indicator, latency badge, and slider value.
4. **Zero AI-Slop Aesthetics:** No purple/indigo default gradients, no neon glow halos, no glassmorphism blur cards over busy meshes, no nested cards-inside-cards, no generic 3-column icon-marketing grids.
5. **Accessibility Floor (WCAG 2.2 AA):**
   - Minimum `4.5:1` contrast for body copy and `3:1` for large text/UI boundaries in BOTH themes.
   - Visible `:focus-visible` ring (`2px solid var(--s-focus-ring)`, `offset 2px`) on every interactive control — never strip outlines without replacement.
   - Honor `prefers-reduced-motion: reduce` and `prefers-contrast: more`.
   - Zero horizontal overflow at `1440×900` (desktop) and `390×844` (mobile).

---

## 2. 3-Tier OKLCH Token Architecture

Defined exclusively in `apps/web/src/app/globals.css` and mirrored for ECharts 6 Canvas in `apps/web/src/lib/theme/oklchTokens.ts`:

```text
Tier 1: Primitives (--p-*)  ──►  Tier 2: Semantics (--s-*)  ──►  Tier 3: Components (--c-*) & @theme inline
```

### Surface & Border Ladder (Linear-inspired elevation without heavy dark shadows)

| Level | Semantic Token | Obsidian OLED (`oled`) | Porcelain Light (`light`) | Usage |
|---|---|---|---|---|
| 0 — Canvas | `--s-surface-canvas` | `oklch(0 0 0)` | `oklch(0.9820 0.0041 91.45)` | App backdrop; dark canvas acts as whitespace |
| 0 — Sunken | `--s-surface-sunken` | `oklch(0 0 0)` | `oklch(0.9550 0.0083 91.48)` | Table headers, code wells, input tracks |
| 1 — Base | `--s-surface-base` | `oklch(0.1462 0.0064 285.58)` | `oklch(1 0 0)` | Default cards, panels, chart frames |
| 2 — Raised | `--s-surface-raised` | `oklch(0.1800 0.0102 285.33)` | `oklch(1 0 0)` | Controls, hoverable sub-surfaces, active pills |
| 3 — Overlay | `--s-surface-overlay` | `oklch(0.2122 0.0137 285.17)` | `oklch(1 0 0)` | Dialogs, sheets, popovers, command palette, tooltips |
| Hairline | `--s-border-subtle` | `oklch(0.2386 0.0152 285.19)` | `oklch(0.9185 0.0096 93.58)` | 1px card borders, table dividers |
| Strong Border | `--s-border-strong` | `oklch(0.3063 0.0215 285.06)` | `oklch(0.8422 0.0157 90.25)` | Focused controls, hovered card borders |

### Ink & Semantic Feedback Tokens

| Role | Token | Obsidian OLED | Porcelain Light | Rule |
|---|---|---|---|---|
| Primary Ink | `--s-fg-primary` | `oklch(0.9707 0.0027 286.35)` | `oklch(0.1969 0.0101 276.49)` | Headlines, KPI figures, active labels |
| Secondary Ink | `--s-fg-secondary` | `oklch(0.7730 0.0141 286.07)` | `oklch(0.4184 0.0168 276.67)` | Body descriptions, table text |
| Muted Ink | `--s-fg-muted` | `oklch(0.6500 0.0147 285.98)` | `oklch(0.5190 0.0159 276.82)` | Metadata, axis ticks, missing-value dashes (`—`) |
| Accent | `--s-accent-solid` | `oklch(0.7148 0.1257 215.22)` | `oklch(0.5200 0.1180 218.00)` | Primary CTA, focus ring, active tab indicator only |
| Success | `--s-success-fg` | `oklch(0.6959 0.1491 162.48)` | `oklch(0.4700 0.1300 162.00)` | Positive deltas, verified fact-checks, Grade A/B |
| Warning | `--s-warning-fg` | `oklch(0.7686 0.1647 70.08)` | `oklch(0.5000 0.1400 68.00)` | Stale dashboard, PII cautions, medium anomalies |
| Danger | `--s-danger-fg` | `oklch(0.6450 0.2154 16.44)` | `oklch(0.5000 0.1950 18.00)` | Errors, destructive actions, negative variance |

### Colorblind-Safe Data Visualization Ramp (ECharts 6 Canvas)

| Slot | Token | Hue Role |
|---|---|---|
| `viz-1` | `--s-viz-1` | Primary metric / Electric Cyan (light-dark lightness tuned) |
| `viz-2` | `--s-viz-2` | Secondary / Positive / Emerald |
| `viz-3` | `--s-viz-3` | Benchmark / Warning / Amber |
| `viz-4` | `--s-viz-4` | Negative / Anomaly / Coral |
| `viz-5` | `--s-viz-5` | Comparison / Cohort / Violet |

Never rely on color alone — pair series colors with distinct labels, markers, icons, or dashed vs. solid strokes.

---

## 3. Typography System

- **UI Sans:** `Inter` (`--font-inter`, via `next/font/google`, `display: swap`)
- **Technical Mono:** `JetBrains Mono` (`--font-jetbrains-mono`) — reserved for SQL, `query_id`, `dataset_version_hash`, timestamps, keyboard shortcuts, and code cells.

| Role | Size / Line-Height | Weight | Tracking | Notes |
|---|---|---|---|---|
| Page Title (`h1`) | `28–32px` / `1.15` | `600` (ceiling) | `-0.025em` | Sentence-case, `text-wrap: balance` |
| Section Title (`h2`) | `18–20px` / `1.25` | `600` | `-0.015em` | Sentence-case, scannable |
| Card Title (`h3`) | `14–15px` / `1.35` | `500–600` | `-0.01em` | Concise 2–5 words |
| KPI Hero Value | `28–34px` / `1.1` | `600` | `-0.02em` | `tabular-nums`, compact format (`$1.54M`) |
| Body / Control | `13–14px` / `1.5` | `400–500` | `0` | Primary interactive copy |
| Label / Eyebrow | `11–12px` / `1.3` | `500` | `+0.04em` | Metadata labels, badges (never `<11px`) |
| Code / SQL | `12px` / `1.6` | `400` | `0` | `JetBrains Mono`, `translate="no"` |

---

## 4. Layout, Spacing Rhythm & Geometry

- **Base Grid:** Strict **8px spacing rhythm** (`4px` micro gaps, `8px` tight control gaps, `12px` inline padding, `16px` compact card padding, `24px` panel padding / section gaps, `32px` major vertical separation).
- **Concentric Radii:**
  - Card container: `--c-card-radius` (`12px`, `--p-radius-lg`)
  - Inner buttons / inputs / controls: `--c-control-radius` (`8px`, `--p-radius-md`)
  - Badges / chips / table status pills: `--c-badge-radius` (`6px`, `--p-radius-sm`)
- **Elevation:**
  - **OLED Dark:** Surface ladder + `1px` `--s-border-subtle` + subtle `inset 0 1px 0 oklch(1 0 0 / 0.04)` top edge highlight (no drop shadow).
  - **Porcelain Light:** `1px` `--s-border-subtle` + subtle `0 1px 2px` shadow on cards; soft stacked lift reserved exclusively for floating overlays (`Dialog`, `Sheet`, `Popover`, `Command`).
- **Motion:** Compositor-only (`transform`, `opacity`), `150ms–220ms` using `--p-ease-enter` (`cubic-bezier(0.16, 1, 0.3, 1)`) and `--p-ease-exit` (`cubic-bezier(0.4, 0, 1, 1)`). Never `transition: all`.

---

## 5. Component Layer Contract

| Layer | Library | Rule |
|---|---|---|
| Accessible UI Primitives | `shadcn/ui` (`apps/web/src/components/ui/`) | `Button`, `Tooltip`, `Dialog`, `Sheet`, `Tabs`, `Popover`, `DropdownMenu`, `Command`, `Badge`, `Separator`, `Skeleton`, `Switch`, `Slider`, `ScrollArea`, `Sonner` — 100% wired to OKLCH CSS tokens |
| Charts & Forecasting | Apache ECharts 6 (`Canvas` renderer) | `grid.outerBounds` (zero `containLabel`), dynamic OKLCH theme tokens, `ResizeObserver`, strict `dispose()` on unmount — never swap for Recharts |
| 1M-Row Data Explorer | TanStack Table v8 + TanStack Virtual | Server-side DuckDB pagination, `tabular-nums`, sticky headers, explicit native `<select>` colors in dark mode |
| Icons | `lucide-react` | Stroke `1.5–1.75`, `aria-hidden="true"` when decorative, always paired with text or `aria-label` + Tooltip |

### Primary Navigation & Chrome Restraint

- **4-Tab Primary Navigation:** `Overview` · `Data & Health` · `Predict & What-If` · `Exports`
- **Persistent Utilities:** Workspace History drawer (left), `Ctrl+K` Command Palette, `Ask AI` Copilot drawer toggle, and instant Dual-Theme toggle.
- **Chart Card Action Limit:** Show at most **3 visible quick actions** on each chart card; tuck secondary exports/options inside a `...` `DropdownMenu`.
- **Missing / Null Values:** Render muted em-dash (`—`) in `--s-fg-muted`, never scary red unless flagging an actual data defect or error.

---

## 6. Do's & Don'ts

### Do
- Keep primary accent (`--s-accent-solid`) rare: brand mark, active tab indicator, primary CTA, focus ring.
- Put technical details (raw SQL, `query_id`, `dataset_version_hash`, `MAPE/RMSE` diagnostics) inside progressive-disclosure `Sheet`/`Popover` drawers.
- Pair every technical control or icon button with a concise plain-language label and 1-line `Tooltip`.
- Verify every screen with Playwright + `@axe-core/playwright` at `1440×900` and `390×844` in BOTH `oled` and `light` themes.

### Don't
- Don't introduce a second competing design spec (`MASTER.md`) or raw hex palette.
- Don't wrap cards inside cards inside cards — separate sections with whitespace or single `1px` hairlines.
- Don't use straight quotes (`"`) or ASCII `...` in rendered UI copy — use `…` for loading/placeholders and concrete, active labels.
- Don't use `dangerouslySetInnerHTML`, `any`, `@ts-ignore`, or unlabelled icon-only buttons.
