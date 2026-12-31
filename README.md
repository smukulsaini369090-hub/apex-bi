# APEX BI — Autonomous Local-First AI Analytics & BI Platform

[![CI](https://github.com/smukulsaini369090-hub/apex-bi/actions/workflows/ci.yml/badge.svg)](https://github.com/smukulsaini369090-hub/apex-bi/actions/workflows/ci.yml)
![Next.js 16](https://img.shields.io/badge/Next.js-16.5-black)
![FastAPI](https://img.shields.io/badge/FastAPI-Python%203.13-009688)
![DuckDB 2.0](https://img.shields.io/badge/DuckDB-2.0-FFF000)
![Polars 2.2](https://img.shields.io/badge/Polars-2.2-CD792C)
![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)

**Institutional-grade, local-first, zero-cost AI Analytics & Business Intelligence** built on **Next.js 16**, **React 19**, **FastAPI**, **DuckDB 2.0**, **Polars 2.2**, **Apache ECharts 6**, and the official **`google-genai` v3 SDK** (plus interchangeable OpenAI-compatible adapters).

- **Live Frontend Preview (Vercel):** [https://apex-bi.vercel.app](https://apex-bi.vercel.app)
- **Release:** [v1.0.0](https://github.com/smukulsaini369090-hub/apex-bi/releases/tag/v1.0.0)
- **Visual Spec:** [`DESIGN.md`](DESIGN.md) — 3-tier OKLCH **Obsidian OLED Dark** & **Porcelain Light** themes (`0` raw hex/rgb/hsl, WCAG 2.2 AA verified).

---

## Core Engineering Guarantees

1. **Zero LLM Arithmetic:** Every KPI, chart, variance decomposition, forecast, anomaly score, and What-If calculation executes deterministically in DuckDB, Polars, Statsmodels, or Scikit-Learn. Narratives pass through a strict numeric fact-checker (`<= 0.5%` rel / `<= 0.01` abs tolerance, strict sign parity, word/multiplier parsing) with Pass 3 deterministic DuckDB fallback summaries.
2. **Verifiable Data Lineage on Every Element:** Every KPI, chart, Copilot visual, forecast, anomaly, and export appendix carries `LineageMeta` (`query_id`, exact SQL/Python code, `rows_scanned`, `execution_ms`, `dataset_version_hash`, `cache_hit`).
3. **Fail-Closed Security & Sandboxing:**
   - Read-only DuckDB sandbox with `sqlglot` AST allowlisting (`SELECT`/`WITH` only), semantic BI math checks (`sql_guard.py`), `allowed_paths` lockdown, `enable_external_access = false`, and timeout interruption.
   - Isolated Python worker subprocess with AST import/builtin allowlisting and cross-platform `psutil` RSS memory containment.
   - Streaming upload size caps, magic-byte validation, XLSX zip-bomb / XXE protection, and formula-injection-neutralized CSV/XLSX exports.
4. **Zero Mandatory Paid SaaS:** Local-first storage under `./data/workspaces/` (DuckDB + Zstd Parquet + SQLite WAL). Configure Google Gemini, local routers (`Ollama`, `LM Studio`, `LiteLLM`), or **Offline Mode** directly in the UI with zero `.env` edits and zero restarts.
5. **18 Canonical Cross-Language Contracts:** Pydantic v2 (`apps/api/contracts/models.py`) -> Draft 2020-12 JSON Schema (`packages/contracts/schemas/`) -> Zod v4 (`packages/contracts/ts/`).

---

## Verified 1,000,000-Row Stress Benchmarks

Measured locally on Windows 11 with [`scripts/run_benchmark_1m.py`](scripts/run_benchmark_1m.py) (full methodology in [`docs/BENCHMARKS.md`](docs/BENCHMARKS.md)):

| Operation (1,000,000 Rows) | Result |
| :--- | :--- |
| Parquet Ingestion | `0.125s` |
| CSV Ingestion | `0.257s` |
| Full Vectorized Profiling & 0–100 Health Score | `0.754s` |
| Atomic Cleaning Re-Materialization | `1.063s` |
| Sandboxed DuckDB Cross-Filter SQL (P50 / P95) | `87.11ms` / `102.39ms` |

---

## Architecture Overview

```text
apps/
  api/         FastAPI backend (DuckDB 2.0, Polars 2.2, sqlglot, google-genai v3, ReportLab, python-pptx)
  web/         Next.js 16 (React 19, Tailwind v4, shadcn/ui, OKLCH OLED/Light, ECharts 6, TanStack Table/Virtual)
packages/
  contracts/   18 canonical JSON Schemas, Zod v4 mirrors & cross-language parity fixtures
data/
  benchmarks/  3 lightweight sample datasets (1M-row stress files excluded; regenerate via script)
scripts/
  dev.ps1 / dev.sh               Local launchers
  generate_benchmarks.py         Sample & 1M-row stress generator
  run_benchmark_1m.py            Reproducible benchmark suite
docs/
  ARCHITECTURE.md  TASKS.md  BENCHMARKS.md  PHASE_REPORTS/PHASE_0..10_REPORT.md
```

### Highlights
- **4-Tab Studio UX:** `Overview`, `Data & Health`, `Predict & What-If`, and `Exports`, plus `Ctrl+K` Command Palette, persistent `Ask AI` Copilot `Sheet`, and Workspace History sidebar.
- **Zero-Terminal AI Setup Hub:** Smart Setup Cards with `x-goog-api-key` live structured JSON probes, multi-key circuit breaker & `429` rotation, `reasoning -> fast` fallback, SSRF-guarded OpenAI-compat discovery, and hot-reload with zero restarts.
- **Root-Cause Waterfall Attribution:** Deterministic additive variance decomposition (`sum(drivers) == total_delta`) with wrapped SQL & 1-click **Copy SQL**.
- **Predictive & What-If Studio:** Holt-Winters / SARIMAX / OLS forecasting (zero-leakage backtests + 80%/95% fan bands), rolling MAD + `IsolationForest(random_state=42)` anomaly alerts, and algebraic/OLS What-If sliders.
- **Executive Export Suite:** Multi-page Porcelain Light **PDF**, 16:9 **PowerPoint (`.pptx`)**, and formula-safe **CSV / XLSX / Parquet** downloads.

---

## Quickstart

### 1. 1-Click Desktop Launch (Recommended)
- **Windows:** Double-click **`Start APEX BI.bat`** (auto-checks `uv` & `node`, runs first-time install if needed, invokes explicit `%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe`, starts FastAPI + Next.js, and opens `http://localhost:3000`).
- **macOS / Linux:** Run `chmod +x "Start APEX BI.command"` once, then double-click **`Start APEX BI.command`**.

Once open, click **`Connect AI`** in the header to paste a Google Gemini key, connect a local OpenAI-compatible router, or click **`Continue Offline`**.

### 2. Terminal or Docker Launch
```powershell
# Windows PowerShell (5.1 or 7+)
.\scripts\dev.ps1
```
```bash
# macOS / Linux
./scripts/dev.sh

# Docker Compose
docker compose up --build
```
- Web UI: `http://127.0.0.1:3000`
- FastAPI Swagger Docs: `http://127.0.0.1:8000/docs`

### 3. Deploy Backend to Cloud (Optional — `render.yaml`)
The repo includes [`render.yaml`](render.yaml) targeting `apps/api/Dockerfile` with a persistent `/app/data/workspaces` disk and `/health` check. After deploying `apps/api`, set `NEXT_PUBLIC_API_BASE_URL` in Vercel (or paste the URL directly into the Hosted Preview banner).

---

## Verification Commands
```powershell
uv run --directory apps/api ruff format --check .
uv run --directory apps/api ruff check .
uv run --directory apps/api pytest -v -m "not live_llm"
bandit -r apps/api -ll -x apps/api/tests,apps/api/.venv

npm run test:contracts
npm run test:web
npm run typecheck
npm run lint
npm run build
```

## License
Released under the [MIT License](LICENSE) — © 2026 Mukul Saini.
