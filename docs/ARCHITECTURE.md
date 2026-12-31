# APEX BI — System Architecture Blueprint

## 1. Scope, Constraints & Architectural Goals

- **Product Goal:** Institutional-grade, autonomous AI Analytics & Business Intelligence platform operating 100% locally with zero mandatory paid SaaS dependencies.
- **Target Runtimes:** Windows 11 (PowerShell 5.1/7+), macOS, and Linux (POSIX shell & Docker).
- **Cost Ceiling:** Zero mandatory cloud cost (local DuckDB + Parquet + SQLite under `./data/workspaces/`; BYOK `GEMINI_API_KEY` or local OpenAI-compatible router).
- **Hard Invariants:**
  - Zero LLM arithmetic — deterministic DuckDB / Polars / Statsmodels / Scikit-Learn execution only.
  - Complete `LineageMeta` attached to every KPI, chart, forecast, anomaly, and chat insight.
  - Fail-closed SQL (`sqlglot` AST allowlist) and isolated Python subprocess sandboxing.
  - Dual native themes: **Obsidian OLED Dark** and **Porcelain Light** (3-tier OKLCH, zero-flash, print-ready).
- **Non-Goals (Phase 0):** Ingestion routes, DuckDB query execution, LLM orchestration, dashboard widgets, forecasting, and exports are intentionally scoped to Phases 1–7.

## 2. Tradeoff Matrix

| Decision | Chosen Option | Rejected Alternative | Justification |
| :--- | :--- | :--- | :--- |
| Analytical Engine | **DuckDB + Polars 2.x (Arrow zero-copy)** | Pandas + SQLite | Polars streaming handles 1M+ rows with bounded RAM; DuckDB executes vectorized columnar OLAP queries in <150ms. |
| Contract Authority | **Canonical Pydantic v2 + Draft 2020-12 JSON Schema + Zod v4 parity fixtures** | Hand-maintained disconnected TS/Py types | Shared JSON Schemas + cross-language valid/invalid fixture tests catch schema drift at CI time across both runtimes. |
| LLM SDK | **`google-genai` v3.x + OpenAI-compatible HTTP adapter** | Deprecated `google-generativeai` | Supports structured JSON schema outputs, async streaming, and zero-cost local fallback providers without changing business logic. |
| Visualization | **Apache ECharts 6 (Canvas + SVG export)** | Recharts / DOM-heavy SVG charts | Canvas rendering stays responsive at 100k+ points, provides native `dataZoom`, dual-axis combos, boxplots, waterfalls, and clean theme hot-swap. |
| Local Persistence | **Parquet (raw + cleaned) + DuckDB + SQLite metadata** | Postgres / Supabase / Redis | Zero external daemons, immutable `raw.parquet` provenance, atomic directory workspaces under `./data/workspaces/`. |
| Styling System | **Tailwind CSS v4 + 3-tier OKLCH CSS tokens** | Component CSS-in-JS / raw hex utilities | Zero runtime JS overhead, native `oled` / `light` / `print` parity, crisp `tabular-nums`, and WCAG AA/AAA contrast guarantees. |

## 3. End-to-End Dataflow Diagram

```mermaid
flowchart LR
    Upload["File Upload (CSV/TSV/XLSX/JSON/Parquet)"] --> Gate["Upload Gate (Magic Bytes, Size, Zip-Bomb, Sanitize)"]
    Gate --> Ingest["Polars 2.x Streaming Ingestion"]
    Ingest --> Raw["Immutable raw.parquet"]
    Raw --> Profile["Statistical Profiler + Health Score (0-100)"]
    Profile --> Clean["Non-Destructive CleaningRecipe"]
    Clean --> Cleaned["Materialized cleaned.parquet"]
    Cleaned --> Duck["Read-Only DuckDB Catalog Views"]

    Profile --> AI1["Agent 1: Domain & Schema Strategist (No Raw Rows)"]
    AI1 --> AI2["Agent 2: Dashboard Blueprint Architect"]
    AI2 --> AI3["Agent 3: SQL Generator + Self-Healing Loop (<=3)"]
    AI3 --> SQLGate["sqlglot AST Validator (SELECT/WITH Only)"]
    SQLGate --> Duck
    Duck --> Cache["SHA-256 Query Cache + LineageMeta"]
    Cache --> PyGate["Optional AST-Allowlisted Python Subprocess"]
    PyGate --> AI4["Agent 4: Narrator + Numeric Fact-Checker"]
    Cache --> AI4
    AI4 --> SSE["Agent 5: SSE Progress Stream"]
    SSE --> Web["Next.js 16 + ECharts Canvas + TanStack Virtual"]
```

## 4. DuckDB / Polars Zero-Copy Workspace Lifecycle

Each uploaded dataset gets an isolated workspace directory under `./data/workspaces/<workspace_id>/`:

```text
data/workspaces/<workspace_id>/
  meta.sqlite           # Workspace state, cleaning toggles, pinned charts, chat history, query lineage log
  raw.parquet           # Immutable raw snapshot (SHA-256 recorded as dataset_version_hash)
  cleaned.parquet       # Materialized output of active CleaningRecipe (re-materializable in <2s)
  workspace.duckdb      # Scoped DuckDB catalog exposing views dataset_raw and dataset_cleaned
  cache/                # Optional deterministic query result cache keyed by SHA-256(sql + params + hash)
```

- **Ingestion (Phase 1):** Polars `scan_csv` / `scan_parquet` / `read_excel` (fastexcel) normalizes schemas lazily and writes `raw.parquet` using Zstd compression without loading entire multi-million-row files into Python heap memory.
- **Zero-Copy Analytical Reads:** DuckDB registers `raw.parquet` and `cleaned.parquet` as read-only views (`dataset_raw`, `dataset_cleaned`) and shares Apache Arrow record batches directly with Polars/Python analytics workers when statistical post-processing is needed.
- **Reversible Cleaning:** Toggling any step inside `CleaningRecipe` recomputes `cleaned.parquet` from `raw.parquet` atomically via temp file + rename, bumps `dataset_version_hash`, and invalidates stale query caches.

## 5. Multi-Agent State Machine (Phase 3)

```mermaid
stateDiagram-v2
    [*] --> Profiling
    Profiling --> SchemaStrategy: DatasetProfile + 5 redacted samples
    SchemaStrategy --> BlueprintPlanning: Domain classification + metric/time roles
    BlueprintPlanning --> QueryGeneration: DashboardSpec (4-6 KPIs, 6-8 Charts)
    QueryGeneration --> SandboxExecution: sqlglot AST validated SQL
    SandboxExecution --> SelfHealRetry: DuckDB syntax/type error (retries < 3)
    SelfHealRetry --> SandboxExecution: Corrected SQL
    SandboxExecution --> QuarantineWidget: retries == 3 (explicit error state, never fake numbers)
    SandboxExecution --> FactCheckedNarration: VerifiedQueryResult JSON + LineageMeta
    FactCheckedNarration --> Ready: All cited digits verified within rounding tolerance
    QuarantineWidget --> FactCheckedNarration: Remaining verified widgets proceed
    Ready --> [*]
```

## 6. Threat Model & Security Boundaries

| Surface | Threat | Mitigation (Fail-Closed) |
| :--- | :--- | :--- |
| File Upload | Path traversal, zip bomb in `.xlsx`, XXE, spoofed extension, DoS size | Basename sanitization + UUID storage path, magic-byte inspection, max upload size limit, `.xlsx` uncompressed size ratio cap & disabled XML external entities. |
| SQL Execution | DDL/DML injection, `COPY TO`, `ATTACH`, `read_csv('/etc/passwd')`, `httpfs`, multi-statement chaining | `sqlglot` DuckDB-dialect AST validator accepting ONLY single `SELECT` / `WITH` statements against allowlisted views `dataset_raw` and `dataset_cleaned`; read-only DuckDB connection; enforced query timeout interrupt and preview row cap. |
| Python Worker | Arbitrary code execution (`os`, `subprocess`, `socket`, `__import__`, dunder escapes), infinite loop, OOM | Isolated subprocess receiving read-only Parquet/Arrow path, AST import allowlist (`polars`, `numpy`, `scipy`, `statsmodels`, `sklearn`, `math`, `statistics`), blocked builtins/dunders, 15s wall-clock timeout, bounded memory limit. |
| LLM Prompt & Output | Prompt injection via column/cell text, hallucinated math, PII exfiltration | Only schema, aggregate stats, and 5 redacted samples leave process boundaries; LLM output is strictly schema-validated and every narrative number is checked against executed JSON results by a deterministic fact-checker. |
| Cross-Filter & API | SQL injection via filter pills, invalid request payloads, XSS in labels/markdown | Parameterized DuckDB bindings only, strict Pydantic v2 + Zod v4 runtime validation, zero raw HTML injection in frontend, strict CSP headers. |
| Secrets & Logging | API key / token leakage in logs or git | `.env` excluded in `.gitignore`, structured JSON logs redact secrets/PII keys (`XXXX...YYYY`), BYOK keys never sent to browser. |

## 7. Canonical Contract Suite (`packages/contracts`)

All 12 shared contracts are authored in `apps/api/contracts/models.py`, exported to Draft 2020-12 JSON Schema in `packages/contracts/schemas/`, mirrored as strict Zod v4 schemas in `packages/contracts/ts/src/index.ts`, and verified against shared valid/invalid fixtures in `packages/contracts/fixtures/`:

1. `LineageMeta` — Query ID, executed code, rows scanned, nulls excluded, execution ms, dataset version hash, engine, cache flag.
2. `DatasetProfile` — Dataset metadata, row/column counts, column statistical profiles, semantic types, duplicate rate, time-series metadata, PII warnings.
3. `DataHealthReport` — Weighted 0–100 score broken down into Completeness, Consistency, Uniqueness, Validity, Timeliness, plus actionable findings.
4. `CleaningRecipe` — Ordered, reversible cleaning steps with enabled toggles, parameters, and optional Before/After diff summary.
5. `QueryRequest` — Workspace ID, target view (`dataset_cleaned` / `dataset_raw`), SQL text, parameterized bindings, limit cap, timeout ms.
6. `VerifiedQueryResult` — Column definitions, typed row records, truncation metadata, summary stats, and mandatory `LineageMeta`.
7. `KPISpec` — KPI ID, label, format, SQL query, value, comparison delta, sparkline series, and mandatory `LineageMeta`.
8. `ChartSpec` — Chart ID, type (12 supported ECharts types), encoding axes/series, SQL query, interactive options, grid layout, data, and `LineageMeta`.
9. `DashboardSpec` — Dashboard ID, workspace ID, domain classification, narrative summary, KPIs, charts, global filters, and dataset version hash.
10. `ForecastResult` — Metric column, horizon, chosen model, backtest accuracy (MAPE, RMSE), historical & forecasted points with ordered 80%/95% CI bands, and `LineageMeta`.
11. `AnomalyPoint` — Anomaly ID, period/row reference, metric, observed vs. expected value, score, detector method (`modified_zscore` / `isolation_forest`), severity, and `LineageMeta`.
12. `ChatTurn` — Turn ID, role, user/assistant message, active filter context, cited result keys, fact-check status, inline charts, root-cause decomposition, and `LineageMeta`.

## 8. API Surface (Phased Rollout)

- **Phase 0:** `GET /health` -> `200 { status, service, version, environment, llm_provider, workspace_root_writable, timestamp }`
- **Phase 1:** `POST /api/v1/workspaces/upload`, `GET /api/v1/workspaces/{id}/profile`, `GET /api/v1/workspaces/{id}/health`, `POST /api/v1/workspaces/{id}/cleaning/apply`, `GET /api/v1/workspaces/{id}/rows`
- **Phase 2:** `POST /api/v1/query/sql`, `POST /api/v1/query/python`
- **Phase 3:** `POST /api/v1/workspaces/{id}/dashboard/generate` (SSE stream)
- **Phase 5:** `POST /api/v1/workspaces/{id}/dashboard/filter`, `POST /api/v1/workspaces/{id}/chat` (SSE), `POST /api/v1/workspaces/{id}/widgets/pin`
- **Phase 6:** `POST /api/v1/workspaces/{id}/forecast`, `POST /api/v1/workspaces/{id}/anomalies`, `POST /api/v1/workspaces/{id}/simulate`
- **Phase 7:** `POST /api/v1/workspaces/{id}/export/{pdf|pptx|csv|xlsx|parquet}`, `GET/PATCH/DELETE /api/v1/workspaces/{id}`
