# APEX BI — Workspace Governance & Engineering Laws

This file governs all AI agents and human contributors working in the **APEX BI** monorepo (`apps/web`, `apps/api`, `packages/contracts`, `scripts`).

## 1. Non-Negotiable Engineering Laws

1. **Zero LLM Arithmetic (Deterministic Compute Only)**
   - The LLM MUST NEVER calculate sums, averages, growth rates, percentiles, correlations, anomalies, or forecasts directly in text.
   - Every numeric figure rendered in KPIs, charts, tables, or prose MUST originate from deterministic execution in **DuckDB** or **Polars / Statsmodels / Scikit-Learn**.
   - Every AI-generated narrative MUST cite exact JSON result keys returned by executed queries and pass post-generation numeric fact-checking.

2. **Verifiable Data Lineage on Every Element**
   - Every KPI card, chart, and chat insight MUST carry a `LineageMeta` payload: `query_id`, exact executed SQL/Python code, `rows_scanned`, `nulls_excluded`, `execution_ms`, and `dataset_version_hash`.
   - Every visualization exposes an **Inspect Query & Lineage** action showing the exact executed query and provenance hash.

3. **Fail-Closed Security & Sandboxing**
   - Analytical SQL executes solely on read-only DuckDB connections after `sqlglot` AST validation allowing ONLY read-only `SELECT` / `WITH` queries.
   - Explicitly block `COPY`, `ATTACH`, `DETACH`, `INSTALL`, `LOAD`, `EXPORT`, `IMPORT`, `PRAGMA`, `CALL`, DDL/DML, multi-statement queries, and external filesystem/HTTP table functions (`read_csv`, `read_parquet`, `httpfs`, etc. outside approved catalog views).
   - Generated Python executes in an isolated subprocess with strict AST import allowlisting (`polars`, `numpy`, `scipy`, `statsmodels`, `sklearn`, `math`, `statistics`), no dunder escapes, memory limits, CPU timeout (default 15s), and zero network/filesystem escape.
   - Uploads enforce magic-byte verification, max byte limits, filename sanitization, and XLSX zip-bomb / XML entity expansion limits.

4. **Zero-Cost, Local-First, Open-Source Core**
   - Persistence stays local under `./data/workspaces/` using DuckDB, Parquet, and SQLite. Zero mandatory paid SaaS dependencies.
   - AI orchestration uses the official **`google-genai` v3.x** SDK (NEVER deprecated `google-generativeai`), plus an interchangeable OpenAI-compatible adapter (`LLM_PROVIDER=openai_compat`, `OPENAI_COMPAT_BASE_URL`).

5. **Zero Mocks, Zero Placeholders, Zero Stubs**
   - No hardcoded fake dashboard numbers, sample-only responses, `// TODO`, `pass`, `...`, or truncated files. Every delivered phase works end-to-end against real data.

6. **Strict Phased Execution Gate**
   - Execute strictly **one phase at a time**.
   - Before writing code, publish a concise file-level plan.
   - After editing, run linters, type checks, unit/integration tests, and builds until 100% green.
   - Document results in `docs/PHASE_REPORTS/PHASE_<N>_REPORT.md` and wait for explicit `PROCEED TO PHASE <N+1>` approval before advancing.

## 2. Frontend UI/UX Architecture & Skill Routing Protocol

### Single Visual Truth & Component Stack
- **Single Visual Authority:** Root [`DESIGN.md`](DESIGN.md) governs spacing (8px rhythm), typography (`Inter` + `JetBrains Mono`, mandatory `tabular-nums`), elevation, accessibility, and restraint. Never introduce a competing `MASTER.md` or raw hex palette.
- **3-Tier OKLCH Dual Themes:** `--p-*` → `--s-*` → `--c-*` in `apps/web/src/app/globals.css` and `apps/web/src/lib/theme/oklchTokens.ts`, powering **Obsidian OLED Dark** and **Porcelain Light** (zero-flash sync, zero raw hex/rgb/hsl literals in source).
- **Component Layer:** `shadcn/ui` accessible primitives (`apps/web/src/components/ui/`) mapped strictly to OKLCH CSS tokens, paired with **Apache ECharts 6** (Canvas renderer, `grid.outerBounds`, zero `containLabel`) for visualizations and **TanStack Table v8 + Virtual** for 1M-row exploration.

### Mandatory 5-Step Frontend Skill Workflow
For every UI/UX design, redesign, feature, or visual fix, execute these 5 skills in order:

1. **Step A — Plan & Simplicity Check:** Consult `.agents/skills/apex-ux-clarity/SKILL.md` + `.agents/skills/ui-ux-pro-max/SKILL.md` + root `DESIGN.md` (3-second comprehension, 4-tab nav + persistent Copilot, progressive disclosure, plain-language tooltips).
2. **Step B — Build:** Build strictly with `shadcn/ui` primitives (`apps/web/src/components/ui/`), 3-tier OKLCH semantic tokens, Apache ECharts 6, and TanStack Table/Virtual.
3. **Step C — Slop & Craft Critique:** Apply `.agent/skills/impeccable/SKILL.md` (`critique`, `polish`, `clarify`, `distill` playbooks) to eliminate clutter, generic AI patterns, and awkward microcopy.
4. **Step D — Web Guidelines Audit:** Run `.agents/skills/web-design-guidelines/SKILL.md` (`references/command.md`) producing terse `file:line` accessibility, focus, contrast, typography, and keyboard checks.
5. **Step E — Browser & Accessibility Proof:** Verify in headless Playwright Chromium + `@axe-core/playwright` across `1440×900` and `390×844` in BOTH **Obsidian OLED Dark** and **Porcelain Light** modes (`0` console errors, `0` horizontal overflow, `0` WCAG AA violations).

## 3. Repository Layout & Contracts

- `apps/api/` — Python 3.12+, FastAPI, Pydantic v2, Polars 2.x, DuckDB 2.x, `sqlglot`, `google-genai` v3.x, ReportLab, Matplotlib (`Agg`), python-pptx.
- `apps/web/` — Next.js 16 (App Router, Turbopack, React 19, TypeScript `strict: true`), Tailwind CSS v4, `shadcn/ui`, Apache ECharts 6, TanStack Table v8 + Virtual, Zustand, Zod v4, Lucide Icons, Playwright + `@axe-core/playwright`.
- `packages/contracts/` — Canonical Draft 2020-12 JSON Schemas (`schemas/`), exporter (`export_schemas.py`), Zod v4 TypeScript package (`ts/`), and cross-language parity fixtures (`fixtures/`).
- `scripts/` — Windows PowerShell (`dev.ps1`, `setup-keys.ps1`), POSIX (`dev.sh`), synthetic benchmark generator (`generate_benchmarks.py`), and 1M-row benchmark runner (`run_benchmark_1m.py`).
- `docs/` — `ARCHITECTURE.md`, `TASKS.md`, `BENCHMARKS.md`, `UI_STACK_RESET_REPORT.md`, and `PHASE_REPORTS/PHASE_<N>_REPORT.md`.

## 4. Coding & Design Conventions

- **Contracts Single Source of Truth:** Update Pydantic models in `apps/api/contracts/models.py`, run `export_schemas.py` to regenerate `packages/contracts/schemas/*.schema.json`, mirror in `packages/contracts/ts/src/index.ts`, and update `packages/contracts/fixtures/*.json`. Parity tests enforce zero drift.
- **TypeScript:** `strict: true`, `noUncheckedIndexedAccess: true`, `exactOptionalPropertyTypes: true`, zero `any`, zero `@ts-ignore`, zero `dangerouslySetInnerHTML`.
- **Python:** Full type annotations, Pydantic v2 strict validation, `ConfigDict(strict=True, extra="forbid")` where JSON parity applies, structured JSON logs (no unredacted secrets, no PII dumps), Ruff clean with zero `# noqa` suppression hacks.
- **Cross-OS Hygiene:** Always use `pathlib.Path` (Python) and `node:path` (TS/JS); keep LF line endings via `.gitattributes`; never write UTF-8 BOM from PowerShell; never chain PS 5.1 commands with `&&`.

## 5. Verification Commands

### Backend (`apps/api`)
```powershell
uv run --directory apps/api ruff check .
uv run --directory apps/api ruff format --check .
uv run --directory apps/api pytest -v
```

### Contracts & Frontend (Repo Root)
```powershell
npm run test:contracts
npm run test:web
npm run typecheck
npm run lint
npm run build
```

### Benchmarks Generator
```powershell
uv run --directory apps/api python ../../scripts/generate_benchmarks.py --out-dir ../../data/benchmarks --stress-rows 1000000
```

## 6. Git & Security Hygiene

- Never commit `.env`, API keys, certificates, or local `./data/workspaces/` contents.
- Never execute `git push`, branch deletions, or destructive resets without explicit standalone human approval.
