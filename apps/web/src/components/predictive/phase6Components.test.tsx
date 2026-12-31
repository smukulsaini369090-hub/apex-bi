import type { AnomalyPoint, ChartSpec, ForecastResult, SimulationResult } from "@apex-bi/contracts";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import {
  buildChartOption,
  buildForecastOption,
  buildSimulationOption,
} from "@/components/charts/buildChartOption";
import { DEFAULT_LIGHT_TOKENS, DEFAULT_OLED_TOKENS } from "@/lib/theme/oklchTokens";
import { useWorkspaceStore } from "@/store/workspaceStore";

vi.mock("@/components/charts/EChartsCanvas", () => ({
  EChartsCanvas: ({
    spec,
    onPointClick,
  }: {
    spec: ChartSpec;
    onPointClick?: (p: { label: string; componentType?: string }) => void;
  }) => (
    <div>
      <div role="img" aria-label={`${spec.title} (${spec.chart_type} chart)`} />
      {onPointClick && (
        <button
          type="button"
          onClick={() => onPointClick({ label: "2025-01-15", componentType: "markPoint" })}
        >
          Trigger Anomaly Pin
        </button>
      )}
    </div>
  ),
}));

import { ChartCard } from "@/components/charts/ChartCard";
import { SimulatorPanel } from "@/components/predictive/SimulatorPanel";
import { TooltipProvider } from "@/components/ui/tooltip";

const HASH = "f".repeat(64);
const BASE_LINEAGE = {
  query_id: "q_p6",
  engine: "statsmodels" as const,
  code: "SELECT 1",
  code_language: "python" as const,
  rows_scanned: 240,
  rows_returned: 3,
  nulls_excluded: 0,
  execution_ms: 14.2,
  dataset_version_hash: HASH,
  cache_hit: false,
  executed_at: "2026-12-31T15:00:00Z",
};

const sampleForecast: ForecastResult = {
  forecast_id: "fc_1",
  workspace_id: "ws_p6",
  metric_column: "revenue",
  time_column: "order_date",
  horizon_periods: 3,
  model_used: "holt_winters",
  backtest: { holdout_periods: 3, mape: 4.2, rmse: 18.5, mae: 12.1 },
  historical: [
    { timestamp: "2025-01-01", value: 100 },
    { timestamp: "2025-02-01", value: 120 },
  ],
  forecast: [
    { timestamp: "2025-03-01", point: 130, lower_80: 118, upper_80: 142, lower_95: 110, upper_95: 150 },
    { timestamp: "2025-04-01", point: 140, lower_80: 122, upper_80: 158, lower_95: 112, upper_95: 168 },
  ],
  lineage: BASE_LINEAGE,
};

const sampleSim: SimulationResult = {
  simulation_id: "sim_1",
  workspace_id: "ws_p6",
  target_metric: "gross_revenue",
  simulation_mode: "exact_algebraic",
  formula_description: "gross_revenue = unit_price * quantity * (1 - discount_rate)",
  drivers: [
    {
      column: "unit_price",
      label: "Unit Price",
      baseline_mean: 100,
      elasticity: 1,
      role: "multiplicative",
      current_delta_pct: 10,
    },
    {
      column: "quantity",
      label: "Quantity",
      baseline_mean: 2,
      elasticity: 1,
      role: "multiplicative",
      current_delta_pct: 20,
    },
  ],
  kpis: [
    {
      metric: "gross_revenue_total",
      label: "Total Gross Revenue",
      baseline: 1000,
      simulated: 1320,
      delta_abs: 320,
      delta_pct: 32,
    },
  ],
  series: [
    { timestamp: "2025-01-01", baseline: 500, simulated: 660 },
    { timestamp: "2025-02-01", baseline: 500, simulated: 660 },
  ],
  row_count: 100,
  execution_ms: 9.4,
  lineage: { ...BASE_LINEAGE, engine: "polars" },
};

const sampleAnomaly: AnomalyPoint = {
  anomaly_id: "anom_mz_1",
  workspace_id: "ws_p6",
  metric_column: "revenue",
  timestamp: "2025-01-15",
  observed_value: 1000,
  expected_value: 100,
  deviation_score: 9.5,
  detector: "modified_zscore",
  direction: "spike",
  severity: "critical",
  lineage: { ...BASE_LINEAGE, engine: "composite" },
};

describe("Phase 6 Predictive Studio & ECharts 6 polish", () => {
  beforeEach(() => {
    useWorkspaceStore.getState().clearWorkspace();
    vi.restoreAllMocks();
  });

  it("builds Forecast fan chart and Simulation chart using ECharts 6 outerBounds and pure OKLCH", () => {
    for (const tokens of [DEFAULT_OLED_TOKENS, DEFAULT_LIGHT_TOKENS]) {
      const fcOpt = buildForecastOption(sampleForecast, tokens);
      const fcJson = JSON.stringify(fcOpt);
      expect(fcJson).not.toMatch(/#[0-9a-fA-F]{3,8}\b|\brgba?\(|\bhsla?\(/);
      expect(fcJson).toContain("outerBounds");
      expect(fcJson).not.toContain("containLabel");
      expect(Array.isArray(fcOpt.series)).toBe(true);
      expect((fcOpt.series as unknown[]).length).toBe(6);

      const simOpt = buildSimulationOption(sampleSim, tokens);
      const simJson = JSON.stringify(simOpt);
      expect(simJson).not.toMatch(/#[0-9a-fA-F]{3,8}\b|\brgba?\(|\bhsla?\(/);
      expect(simJson).toContain("outerBounds");
      expect(simJson).not.toContain("containLabel");
    }
  });

  it("attaches markPoint anomaly pins to time-series charts and routes click to root-cause", () => {
    const chartSpec: ChartSpec = {
      chart_id: "chart_ts_1",
      title: "Daily Revenue",
      chart_type: "line",
      sql: "SELECT order_date, revenue FROM dataset_cleaned",
      x_axis: { field: "order_date", label: "Date", type: "time" },
      y_axes: [{ field: "revenue", label: "Revenue", type: "value" }],
      series: [{ field: "revenue", label: "Revenue", value_format: "currency", color_slot: 1 }],
      layout: { col_span: 12, row_span: 2, order: 0 },
      data: [
        { order_date: "2025-01-14", revenue: 100 },
        { order_date: "2025-01-15", revenue: 1000 },
      ],
      status: "verified",
      lineage: { ...BASE_LINEAGE, engine: "duckdb", code_language: "sql" },
    };

    const opt = buildChartOption(chartSpec, DEFAULT_OLED_TOKENS, [sampleAnomaly]);
    const series0 = (opt.series as Array<Record<string, unknown>>)[0];
    expect(series0?.markPoint).toBeDefined();

    const onAnomalyClick = vi.fn();
    render(
      <TooltipProvider delayDuration={0}>
        <ChartCard
          spec={chartSpec}
          workspaceId="ws_p6"
          allChartIds={["chart_ts_1"]}
          colSpan={12}
          canMovePrev={false}
          canMoveNext={false}
          anomalies={[sampleAnomaly]}
          onAnomalyClick={onAnomalyClick}
        />
      </TooltipProvider>,
    );

    fireEvent.click(screen.getByRole("button", { name: "Trigger Anomaly Pin" }));
    expect(onAnomalyClick).toHaveBeenCalledWith("2025-01-15");
  });

  it("renders What-If simulator KPI deltas and recomputes on slider change", async () => {
    useWorkspaceStore.setState({
      activeWorkspaceId: "ws_p6",
      simulationResult: sampleSim,
    });

    const fetchSpy = vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(JSON.stringify({ ...sampleSim, kpis: [{ ...sampleSim.kpis[0]!, simulated: 1500, delta_abs: 500, delta_pct: 50 }] }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      }),
    );

    render(
      <TooltipProvider delayDuration={0}>
        <SimulatorPanel />
      </TooltipProvider>,
    );
    expect(screen.getByText("Exact Formula Mode")).toBeInTheDocument();
    expect(screen.getByText("+32.00%")).toBeInTheDocument();

    const sliders = screen.getAllByRole("slider");
    expect(sliders.length).toBeGreaterThan(0);
    fireEvent.keyDown(sliders[0]!, { key: "ArrowRight" });

    await waitFor(() => {
      expect(fetchSpy).toHaveBeenCalledTimes(1);
    });
    await waitFor(() => {
      expect(screen.getByText("+50.00%")).toBeInTheDocument();
    });
  });
});
