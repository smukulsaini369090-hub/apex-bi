import type { ChartSpec } from "@apex-bi/contracts";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("@/components/charts/EChartsCanvas", () => ({
  EChartsCanvas: ({ spec }: { spec: ChartSpec }) => (
    <div role="img" aria-label={`${spec.title} (${spec.chart_type} chart)`} />
  ),
}));

import { ChartCard } from "@/components/charts/ChartCard";
import { CopilotDrawer } from "@/components/copilot/CopilotDrawer";
import { TooltipProvider } from "@/components/ui/tooltip";
import { GlobalFilterBar } from "@/components/workspace/GlobalFilterBar";
import { streamCopilotChat } from "@/lib/api/sse";
import { useWorkspaceStore } from "@/store/workspaceStore";

const HASH = "d".repeat(64);

const sampleChart: ChartSpec = {
  chart_id: "chart_cat_1",
  title: "Revenue by Category",
  chart_type: "bar",
  sql: "SELECT category, SUM(gross_revenue) AS revenue FROM dataset_cleaned GROUP BY category",
  x_axis: { field: "category", label: "Category", type: "category" },
  y_axes: [{ field: "revenue", label: "Revenue", type: "value" }],
  series: [{ field: "revenue", label: "Revenue", axis_index: 0, value_format: "currency", color_slot: 1 }],
  cross_filter_column: "category",
  layout: { col_span: 6, row_span: 2, order: 0 },
  data: [
    { category: "Beauty", revenue: 1500 },
    { category: "Home", revenue: 900 },
  ],
  status: "verified",
  lineage: {
    query_id: "q_1",
    engine: "duckdb",
    code: "SELECT category, SUM(gross_revenue) AS revenue FROM dataset_cleaned GROUP BY category",
    code_language: "sql",
    rows_scanned: 100,
    rows_returned: 2,
    nulls_excluded: 0,
    execution_ms: 8.4,
    dataset_version_hash: HASH,
    cache_hit: false,
    executed_at: "2026-12-31T15:00:00Z",
  },
};

describe("Phase 5 cross-filtering, Ask AI handoff, Copilot SSE & Pin-to-Dashboard", () => {
  beforeEach(() => {
    useWorkspaceStore.getState().clearWorkspace();
    vi.restoreAllMocks();
  });

  it("renders GlobalFilterBar pills, removes individual filters, and clears all", () => {
    const onRemove = vi.fn();
    const onClear = vi.fn();
    useWorkspaceStore.getState().setActiveFilters([
      { column: "category", operator: "eq", values: ["Beauty"] },
      { column: "order_date", operator: "between", values: ["2026-01-01", "2026-03-31"] },
    ]);

    render(
      <TooltipProvider delayDuration={0}>
        <GlobalFilterBar onRemoveFilter={onRemove} onClearAll={onClear} />
      </TooltipProvider>,
    );
    expect(screen.getByText(/category = "Beauty"/)).toBeInTheDocument();
    expect(screen.getByText(/order_date: 2026-01-01 → 2026-03-31/)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Remove filter category" }));
    expect(onRemove).toHaveBeenCalledWith("category");

    fireEvent.click(screen.getByRole("button", { name: "Clear all filters" }));
    expect(onClear).toHaveBeenCalledTimes(1);
  });

  it("supports upsert/toggle/remove transitions in workspaceStore", () => {
    const store = useWorkspaceStore.getState();
    const added = store.upsertGlobalFilter({ column: "region", operator: "eq", values: ["North"] });
    expect(added).toHaveLength(1);

    // Clicking the same eq value toggles the filter off cleanly.
    const toggledOff = store.upsertGlobalFilter({ column: "region", operator: "eq", values: ["North"] });
    expect(toggledOff).toHaveLength(0);
  });

  it("hands off focused chart context via 'Ask AI about this Chart'", () => {
    render(
      <TooltipProvider delayDuration={0}>
        <ChartCard
          spec={sampleChart}
          workspaceId="ws_p5test"
          allChartIds={["chart_cat_1"]}
          colSpan={6}
          canMovePrev={false}
          canMoveNext={false}
        />
      </TooltipProvider>,
    );

    fireEvent.click(screen.getByRole("button", { name: "Ask AI about Revenue by Category" }));
    const state = useWorkspaceStore.getState();
    expect(state.copilotOpen).toBe(true);
    expect(state.copilotChartContext?.chartId).toBe("chart_cat_1");
    expect(state.copilotChartContext?.title).toBe("Revenue by Category");
  });

  it("parses chunked Copilot POST SSE stream with root_cause and turn_complete", async () => {
    const enc = new TextEncoder();
    const payload =
      'event: thinking\ndata: {"stage":"planning","session_id":"s1"}\n\n' +
      'event: query_executing\ndata: {"mode":"root_cause","metric":"revenue","dimension":"category"}\n\n' +
      'event: root_cause_ready\ndata: {"metric_column":"revenue","dimension":"category","baseline_label":"A","current_label":"B","baseline_total":100,"current_total":150,"total_delta":50,"delta_pct":50,"drivers":[{"dimension":"category","segment":"Beauty","baseline_value":100,"current_value":150,"delta_abs":50,"contribution_pct":100}]}\n\n' +
      'event: token\ndata: {"delta":"Beauty drove "}\n\n' +
      `event: turn_complete\ndata: ${JSON.stringify({
        turn: {
          turn_id: "t1",
          session_id: "s1",
          workspace_id: "ws_p5test",
          role: "assistant",
          message: "Beauty drove the gain.",
          fact_check_status: "passed",
          inline_charts: [sampleChart],
          root_cause_drivers: [],
          lineage: [sampleChart.lineage],
          created_at: "2026-12-31T15:00:00Z",
        },
      })}\n\n`;

    const mid = Math.floor(payload.length / 2);
    const stream = new ReadableStream<Uint8Array>({
      start(c) {
        c.enqueue(enc.encode(payload.slice(0, mid)));
        c.enqueue(enc.encode(payload.slice(mid)));
        c.close();
      },
    });
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(stream, { status: 200, headers: { "Content-Type": "text/event-stream" } }),
    );

    const events: string[] = [];
    await streamCopilotChat({
      apiBaseUrl: "http://127.0.0.1:8000",
      workspaceId: "ws_p5test",
      message: "Why did revenue change?",
      activeFilters: [],
      onEvent: (e) => events.push(e.event),
    });
    expect(events).toEqual([
      "thinking",
      "query_executing",
      "root_cause_ready",
      "token",
      "turn_complete",
    ]);
  });

  it("pins inline Copilot chart to dashboard and updates button state", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(
        JSON.stringify({
          workspace_id: "ws_p5test",
          chart_id: "chart_cat_1",
          pinned: true,
          total_pinned: 1,
        }),
        { status: 201, headers: { "Content-Type": "application/json" } },
      ),
    );

    useWorkspaceStore.setState({
      activeWorkspaceId: "ws_p5test",
      copilotOpen: true,
      chatTurns: [
        {
          turn_id: "turn_a_1",
          session_id: "s1",
          workspace_id: "ws_p5test",
          role: "assistant",
          message: "Top category is Beauty.",
          fact_check_status: "passed",
          inline_charts: [sampleChart],
          root_cause_drivers: [],
          lineage: sampleChart.lineage ? [sampleChart.lineage] : [],
          created_at: "2026-12-31T15:00:00Z",
        },
      ],
    });

    render(
      <TooltipProvider delayDuration={0}>
        <CopilotDrawer />
      </TooltipProvider>,
    );
    expect(screen.getByText("Top category is Beauty.")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Pin to Overview" }));

    await waitFor(() => {
      expect(screen.getByRole("button", { name: "Pinned" })).toBeInTheDocument();
    });
    expect(useWorkspaceStore.getState().pinnedCharts).toHaveLength(1);
  });
});
