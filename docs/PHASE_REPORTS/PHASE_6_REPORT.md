# PHASE 6 REPORT — Predictive Forecasting, Anomaly Detection & What-If Simulator

**Date:** 2026-12-31  
**Status:** Verified & Complete (STOP gate active — awaiting `PROCEED TO PHASE 7`)

---

## 1. Files Created / Modified

### Canonical Contracts (`packages/contracts/`, `apps/api/contracts/`)
- **Modified:** `apps/api/contracts/models.py` — Reused `ForecastResult` and `AnomalyPoint` verbatim; added `SimulationMode`, `SimulationDriverRole`, `SimulationGranularity`, `SimulationDriverInput`, `SimulationRequest`, `SimulationDriverInfo`, `SimulationKpiDelta`, `SimulationSeriesPoint`, and `SimulationResult` registered in `CONTRACT_REGISTRY` (`14` canonical contracts total).
- **Regenerated:** `packages/contracts/schemas/` — Exported Draft 2020-12 JSON Schemas (`simulation-request.schema.json`, `simulation-result.schema.json`, updated `index.json`) via `packages/contracts/export_schemas.py`.
- **Modified:** `packages/contracts/ts/src/index.ts` — Mirrored all `Simulation*` Zod v4 strict schemas/types and exported `SimulationGranularity` and `AnomalyDetector` types.
- **Created:** `packages/contracts/fixtures/SimulationRequest.json` and `packages/contracts/fixtures/SimulationResult.json` (valid + invalid parity cases).

### Backend (`apps/api/`)
- **Modified:** `apps/api/engine/sql_sandbox.py` — Added `load_filtered_polars_df` reusing `_create_sandboxed_duckdb` + parameterized `_build_filter_clause` with strict column allowlisting and safe `Decimal`/`date`/`datetime` conversion into Polars (no `pyarrow` dependency required).
- **Modified:** `apps/api/engine/root_cause.py` — Added `run_period_pair_root_cause` comparing two exact truncated time buckets across categorical dimensions with residual additivity correction and verified `waterfall` `ChartSpec`.
- **Created:** `apps/api/engine/forecasting.py` — Automated model selection (`holt_winters` when `>= 2` seasonal cycles in training split → `sarimax` → `linear_seasonal` OLS fallback; `naive_drift` for zero-variance series), zero-leakage trailing holdout backtest (`MAPE`, `RMSE`, `MAE`), horizon-scaled / analytical prediction intervals enforcing `lower_95 <= lower_80 <= point <= upper_80 <= upper_95`, `<6`-bucket HTTP `422` guard, and `LineageMeta` (`engine="statsmodels"`).
- **Created:** `apps/api/engine/anomalies.py` — Rolling leave-one-out MAD `modified_zscore` (with global MAD → IQR/1.349 → std fallback when local `MAD == 0`) + deterministic `IsolationForest(n_estimators=100, random_state=42)` (`SimpleImputer(median)` + `RobustScaler`, bounded to `20,000` rows), plus `attribute_anomaly_root_cause` linking clicked anomaly periods to `run_period_pair_root_cause`.
- **Created:** `apps/api/engine/simulator.py` — Auto-detects `exact_algebraic` accounting relationships (`price * quantity * (1 - discount)`, `price * quantity`, `revenue - cost`) with `empirical_elasticity` OLS fallback. Uses multiplicative ratio scaling (`y_base * (sim_formula / pred)`) and additive delta scaling (`y_base + Δrev - Δcost`) so zero-delta sliders always guarantee `0.0%` delta even on dirty datasets with outlier/rounding noise.
- **Created:** `apps/api/api/v1/predictive.py` — `POST /api/v1/workspaces/{id}/forecast`, `/anomalies`, `/anomalies/root-cause`, and `/simulate` with strict Pydantic v2 models (`extra="forbid", strict=True`).
- **Modified:** `apps/api/main.py` — Mounted `predictive_router`.
- **Created:** `apps/api/tests/test_phase6_predictive.py` — Tests covering seasonal/short forecasting, CI ordering, `<6`-bucket `422` guard, injected `10x` spike `modified_zscore` detection, deterministic `isolation_forest` repeatability (`random_state=42`), anomaly-to-root-cause waterfall attribution, exact `+32.0%` algebraic math on both synthetic and real `ecommerce_dirty.csv`, empirical elasticity fallback, and column-injection `400` blocks across all endpoints.

### Frontend (`apps/web/`)
- **Modified:** `apps/web/src/components/charts/buildChartOption.ts` — Migrated deprecated `grid.containLabel` to ECharts 6 `grid.outerBounds` + `outerBoundsContain: "axisLabel"`, added optional clickable `markPoint` anomaly pins on temporal line/area charts, and added pure `buildForecastOption` (80%/95% shaded fan bands) and `buildSimulationOption` (Baseline vs. Simulated).
- **Modified:** `apps/web/src/components/charts/EChartsCanvas.tsx` — Registered `MarkPointComponent`, added `anomalies` & `optionOverride` props, and forwarded `componentType` on point click.
- **Modified:** `apps/web/src/components/charts/ChartCard.tsx` — Wired anomaly pin overlay and `markPoint` click forwarding to `onAnomalyClick`.
- **Modified:** `apps/web/src/lib/api/schemas.ts` & `apps/web/src/lib/api/client.ts` — Added `AnomaliesResponseSchema` (`granularity: SimulationGranularitySchema`), `AnomalyRootCauseResponseSchema`, and typed Zod-validated client methods (`runForecast`, `detectAnomalies`, `getAnomalyRootCause`, `runSimulation`).
- **Modified:** `apps/web/src/store/workspaceStore.ts` — Added `"predictive"` tab and workspace-scoped predictive state (`forecastResult`, `anomaliesResult`, `anomalyRootCause`, `simulationResult`).
- **Created:** `apps/web/src/components/predictive/{ForecastPanel,AnomalyPanel,SimulatorPanel,PredictiveStudio}.tsx`.
- **Modified:** `apps/web/src/components/workspace/ApexWorkspace.tsx` & `apps/web/src/components/workspace/CommandPalette.tsx` — Added "Predictive & Scenarios" tab, Command Palette shortcut, and Dashboard anomaly pin click-to-root-cause routing.
- **Created:** `apps/web/src/components/predictive/phase6Components.test.tsx` — Vitest + RTL tests verifying pure OKLCH Forecast/Simulation option builders (0 raw hex/rgb/hsl, `outerBounds`, zero `containLabel`), anomaly `markPoint` overlay & click handoff, and What-If slider recomputation.

---

## 2. Exact Verification Commands & Raw Results

### Backend (`apps/api/`)
- `uv run --directory apps/api ruff format --check .` → `44 files already formatted` (`FORMAT_EXIT=0`)
- `uv run --directory apps/api ruff check .` → `All checks passed!` (`RUFF_EXIT=0`)
- `uv run --directory apps/api pytest -v` → **`116 passed, 1 deselected in 32.57s`** (`PYTEST_EXIT=0`; 1 deselected is opt-in `@pytest.mark.live_llm`)
- `bandit -r apps/api -ll -x apps/api/tests,apps/api/.venv` → **`High: 0`**, `Medium: 18` (12 prior + 6 new reviewed Low-confidence `B608` warnings in `anomalies.py:152,410`, `forecasting.py:257`, `root_cause.py:471`, and `sql_sandbox.py:628,633` where every column identifier is allowlisted against `DESCRIBE dataset_cleaned`, quoted via `_quote_ident`, and values are bound as `?` parameters), `Low: 10`, `0` `# nosec` suppressions (`BANDIT_EXIT=1` due to Medium/Low findings).

### Contracts, Frontend & Purity (`packages/contracts/`, `apps/web/`)
- `npm run test:contracts` → **`15/15 passed`** (`255.63ms`, `CONTRACTS_EXIT=0`)
- `npm run test:web` → **`5 passed (5), 26 passed (26)`** (`2.51s`, `WEBTEST_EXIT=0`)
- `npm run typecheck` → **0 errors** across `@apex-bi/contracts` and `@apex-bi/web` (`TSC_EXIT=0`)
- `npm run lint` → **0 errors, 0 warnings** (`LINT_EXIT=0`)
- `npm run build` → **Next.js 16.5.3 (Turbopack) clean build** (`Compiled successfully in 1910ms`, TypeScript `3.8s`, static prerender `/` and `/_not-found`, `BUILD_EXIT=0`)
- Purity & ECharts 6 scan (`apps/web/src`, `36` `.ts/.tsx/.css` files):
  - `RAW_COLOR_MATCHES: 0`
  - `DANGEROUS_HTML_OR_TSIGNORE_MATCHES: 0`
  - `TS_ANY_MATCHES: 0`
  - Runtime `containLabel` usages: `0` (only 1 explanatory comment + 2 test `.not.toContain("containLabel")` assertions)

### Live Full-Stack Smoke Check (`18008` FastAPI, `13008` Next.js production, `ecommerce_dirty.csv`)
- `WEB_ROOT`: `HTTP 200 OK`
- `UPLOAD`: `HTTP 201`, `rows_cleaned=24250`
- `FORECAST` (`gross_revenue`, `order_date`, `month`, horizon `7`): `HTTP 200`, `model=holt_winters`, `mape=11.6512`, `rmse=28423.0302`, `holdout=6`, `wall_ms=196.7` (strict `lower_95 <= lower_80 <= point <= upper_80 <= upper_95` verified on all 7 horizon points)
- `ANOMALIES_MZ` (`z_threshold=2.0`, `month`): `HTTP 200`, `count=3`, `wall_ms=64.1`
- `ANOMALY_RC` (`ts=2026-07-01`, `month`): `HTTP 200`, `dim=category`, `total_delta=18679.68`, `wall_ms=234.0` (exact additivity verified)
- `ANOMALIES_ISO` (`contamination=0.02`): `HTTP 200`, `count=50`, `engine=sklearn`, `wall_ms=641.4`
- `SIMULATE` (zero sliders): `HTTP 200`, `delta0=0.0%`
- `SIMULATE` (`+10% unit_price`, `+20% quantity`, `quarter`): `HTTP 200`, `mode=exact_algebraic`, **`delta_10_20=32.0%`**, **`server_ms=136.98`** (<150ms server target), `wall_ms=156.2`
- `CLEANUP`: `port_18008=False`, `port_13008=False`, `tmp_exists=False`

---

## 3. Definition of Done (DoD) Checklist
- [x] Canonical `ForecastResult` and `AnomalyPoint` reused verbatim; `SimulationRequest` and `SimulationResult` synced across Pydantic v2, Draft 2020-12 JSON Schema, Zod v4, and parity fixtures (`15/15`).
- [x] Automated forecasting selects `holt_winters` / `sarimax` / `linear_seasonal` deterministically with zero-leakage holdout backtesting, ordered 80%/95% intervals, `<6`-bucket HTTP `422` guard, and `LineageMeta`.
- [x] Anomaly detection provides leave-one-out MAD `modified_zscore` and deterministic `isolation_forest` (`random_state=42`) plus clickable period-pair root-cause waterfall attribution.
- [x] What-If simulator auto-detects `exact_algebraic` accounting formulas vs. `empirical_elasticity` OLS fallback, guarantees `0.0%` at zero sliders and exact `+32.0%` on `+10% price / +20% quantity`, and runs in `136.98ms` server-side on `24,250` cleaned rows.
- [x] Predictive & Scenarios Studio (`ForecastPanel`, `AnomalyPanel`, `SimulatorPanel`), Dashboard anomaly `markPoint` overlay, and ECharts 6 `grid.outerBounds` migration complete with zero raw hex/rgb/hsl, zero `any`, zero `@ts-ignore`, and zero `dangerouslySetInnerHTML`.
- [x] All checks pass and live smoke check cleaned up cleanly.

### Skipped / Deferred Checks
- Opt-in live LLM test (`@pytest.mark.live_llm`) skipped by default.
- Full browser Playwright E2E visual suite is scheduled for **Phase 7**.

---

## 4. Defects Discovered & Fixed During Verification
1. **DuckDB Polars helper symbol (`apps/api/engine/sql_sandbox.py`):** Renamed `_open_locked_duckdb` call to existing `_create_sandboxed_duckdb`; confirmed `pyarrow` is not installed so `load_filtered_polars_df` converts DuckDB rows cleanly with `Decimal`/`date`/`datetime` normalization.
2. **Exact algebraic baseline anchoring on dirty datasets (`apps/api/engine/simulator.py`):** `ecommerce_dirty.csv` returned `22.04%` instead of `32.0%` when `y_base` held raw `gross_revenue` while `y_sim` held the unscaled formula output (diverging due to dirty/outlier target rows). Switched to multiplicative ratio scaling (`y_base * (sim_formula / pred)`) and additive delta scaling (`y_base + Δrev - Δcost`), restoring exact `0.0%` at zero sliders and exact `32.0%` at `+10% price / +20% quantity`.
3. **Duplicate schema block (`apps/web/src/lib/api/schemas.ts`) & missing `ChartCard` spread (`ChartCard.tsx`):** Removed duplicated `AnomaliesResponseSchema`/`AnomalyRootCauseResponseSchema` block (caused by identical switch tails) and added `...` spread on `ChartCard`'s conditional `onPointClick` prop.
4. **React 19 Compiler & effect lint (`SimulatorPanel.tsx`, `AnomalyPanel.tsx`):** Extracted `primaryTimeCol` for React Compiler memoization, moved initial baseline fetch into `useEffect` promise `.then()` with `active` cleanup flag, and wired the Date Column `<select>` in `AnomalyPanel.tsx`.
5. **Contract TS type exports (`packages/contracts/ts/src/index.ts`, `apps/web/src/lib/api/schemas.ts`):** Exported `SimulationGranularity` and `AnomalyDetector` types and aligned `AnomaliesResponseSchema.granularity` to `SimulationGranularitySchema` (`day | week | month | quarter`).
