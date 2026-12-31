import type { ChartSpec, ForecastResult } from "@apex-bi/contracts";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { TooltipProvider } from "@/components/ui/tooltip";
import { useWorkspaceStore } from "@/store/workspaceStore";

vi.mock("@/components/charts/EChartsCanvas", () => ({
  EChartsCanvas: ({ spec }: { spec: ChartSpec }) => (
    <div role="img" aria-label={`${spec.title} (${spec.chart_type} chart)`} />
  ),
}));

import { ChartCard } from "@/components/charts/ChartCard";
import { CopilotDrawer } from "@/components/copilot/CopilotDrawer";
import { ForecastPanel } from "@/components/predictive/ForecastPanel";
import { ExportStudio } from "@/components/workspace/ExportStudio";

const HASH = "9".repeat(64);
const BASE_LINEAGE = {
  query_id: "q_p8b",
  engine: "duckdb" as const,
  code: "SELECT 1",
  code_language: "sql" as const,
  rows_scanned: 500,
  rows_returned: 2,
  nulls_excluded: 0,
  execution_ms: 11.3,
  dataset_version_hash: HASH,
  cache_hit: false,
  executed_at: "2026-12-31T16:30:00Z",
};

const sampleChart: ChartSpec = {
  chart_id: "chart_p8b_1",
  title: "Sales by Region",
  chart_type: "bar",
  sql: "SELECT region, SUM(sales) AS sales FROM dataset_cleaned GROUP BY region",
  x_axis: { field: "region", label: "Region", type: "category" },
  y_axes: [{ field: "sales", label: "Sales", type: "value" }],
  series: [{ field: "sales", label: "Sales", value_format: "currency", color_slot: 1 }],
  layout: { col_span: 6, row_span: 2, order: 0 },
  data: [{ region: "North", sales: 5000 }],
  status: "verified",
  lineage: BASE_LINEAGE,
};

function wrap(node: React.ReactNode) {
  return <TooltipProvider delayDuration={0}>{node}</TooltipProvider>;
}

describe("Phase 8B studio-grade components", () => {
  beforeEach(() => {
    useWorkspaceStore.getState().clearWorkspace();
    vi.restoreAllMocks();
  });

  it("declutters ChartCard header to 3 quick icon actions plus overflow trigger", () => {
    render(
      wrap(
        <ChartCard
          spec={sampleChart}
          workspaceId="ws_p8b"
          allChartIds={["chart_p8b_1"]}
          colSpan={6}
          canMovePrev={false}
          canMoveNext={false}
        />,
      ),
    );
    expect(screen.getByRole("button", { name: "Verify math for Sales by Region" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Ask AI about Sales by Region" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Expand Sales by Region" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "More actions for Sales by Region" })).toBeInTheDocument();
    // Secondary actions live inside DropdownMenu, not cluttered inline.
    expect(screen.queryByRole("button", { name: "Export Sales by Region as PNG" })).not.toBeInTheDocument();
  });

  it("renders CopilotDrawer Sheet with live scope pill and 3 starter chips", () => {
    useWorkspaceStore.setState({
      activeWorkspaceId: "ws_p8b",
      copilotOpen: true,
      profileCleaned: {
        workspace_id: "ws_p8b",
        dataset_name: "sales.csv",
        source_format: "csv",
        dataset_version_hash: HASH,
        row_count: 24250,
        column_count: 2,
        file_size_bytes: 1024,
        duplicate_row_count: 0,
        duplicate_row_rate: 0,
        encoding: "utf-8",
        has_time_dimension: false,
        time_gap_count: 0,
        columns: [
          {
            name: "revenue",
            physical_dtype: "Float64",
            semantic_type: "currency",
            null_count: 0,
            null_rate: 0,
            distinct_count: 100,
            cardinality_ratio: 0.5,
            sample_values: [100],
          },
          {
            name: "region",
            physical_dtype: "String",
            semantic_type: "geo",
            null_count: 0,
            null_rate: 0,
            distinct_count: 4,
            cardinality_ratio: 0.01,
            sample_values: ["North"],
          },
        ],
        pii_warnings: [],
        profiled_at: "2026-12-31T16:30:00Z",
        profile_duration_ms: 8,
      },
    });

    render(wrap(<CopilotDrawer />));
    expect(screen.getByText("Analyzing all 24,250 rows")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Why did revenue change?" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Compare top & bottom region" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Show monthly trend" })).toBeInTheDocument();
  });

  it("displays plain-language Forecast Accuracy badge on ForecastPanel", () => {
    const fc: ForecastResult = {
      forecast_id: "fc_p8b",
      workspace_id: "ws_p8b",
      metric_column: "revenue",
      time_column: "order_date",
      horizon_periods: 3,
      model_used: "holt_winters",
      backtest: { holdout_periods: 3, mape: 11.65, rmse: 10, mae: 8 },
      historical: [{ timestamp: "2025-01-01", value: 100 }],
      forecast: [
        { timestamp: "2025-02-01", point: 110, lower_80: 100, upper_80: 120, lower_95: 95, upper_95: 125 },
      ],
      lineage: { ...BASE_LINEAGE, engine: "statsmodels", code_language: "python" },
    };
    useWorkspaceStore.setState({ activeWorkspaceId: "ws_p8b", forecastResult: fc });
    render(wrap(<ForecastPanel />));
    expect(screen.getByText("Forecast Accuracy: 88.3%")).toBeInTheDocument();
  });

  it("renders ExportStudio 4-card hub and triggers PDF download", async () => {
    useWorkspaceStore.setState({
      activeWorkspaceId: "ws_p8b",
      activeFilters: [{ column: "region", operator: "eq", values: ["North"] }],
      filterStats: { matchedRows: 4200, totalRows: 24250, executionMs: 12 },
    });

    const origCreate = URL.createObjectURL;
    const origRevoke = URL.revokeObjectURL;
    URL.createObjectURL = vi.fn(() => "blob:p8b");
    URL.revokeObjectURL = vi.fn();
    const clickSpy = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});

    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(new Blob(["%PDF-1.4"], { type: "application/pdf" }), {
        status: 200,
        headers: {
          "Content-Type": "application/pdf",
          "Content-Disposition": 'attachment; filename="exec.pdf"; filename*=UTF-8\'\'exec.pdf',
        },
      }),
    );

    render(wrap(<ExportStudio />));
    expect(screen.getByText("Executive PDF Report")).toBeInTheDocument();
    expect(screen.getByText("PowerPoint Deck (.pptx)")).toBeInTheDocument();
    expect(screen.getByText("Excel / CSV Spreadsheet")).toBeInTheDocument();
    expect(screen.getByText("Parquet Archive (.parquet)")).toBeInTheDocument();
    expect(screen.getByText(/4,200 filtered rows/)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Download PDF Report" }));
    await waitFor(() => {
      expect(clickSpy).toHaveBeenCalledTimes(1);
    });

    URL.createObjectURL = origCreate;
    URL.revokeObjectURL = origRevoke;
  });
});
