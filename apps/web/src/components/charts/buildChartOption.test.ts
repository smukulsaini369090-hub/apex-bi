import type { ChartSpec } from "@apex-bi/contracts";
import { describe, expect, it } from "vitest";
import { DEFAULT_LIGHT_TOKENS, DEFAULT_OLED_TOKENS } from "@/lib/theme/oklchTokens";
import { buildChartOption } from "./buildChartOption";

type ChartType = ChartSpec["chart_type"];

const ALL_CHART_TYPES: ChartType[] = [
  "line",
  "area",
  "bar",
  "stacked_bar",
  "combo_dual_axis",
  "scatter",
  "heatmap",
  "treemap",
  "funnel",
  "waterfall",
  "boxplot",
  "kpi_sparkline",
];

function makeSpec(chartType: ChartType): ChartSpec {
  const rows =
    chartType === "heatmap"
      ? [
          { x: "Mon", y: "North", val: 120 },
          { x: "Tue", y: "South", val: 240 },
        ]
      : chartType === "boxplot"
        ? [
            { x: "A", min: 10, q1: 20, median: 30, q3: 45, max: 60 },
            { x: "B", min: 5, q1: 15, median: 25, q3: 35, max: 50 },
          ]
        : [
            { x: "2026-01", val: 100, val2: 40 },
            { x: "2026-02", val: -25, val2: 55 },
            { x: "2026-03", val: 180, val2: 72 },
          ];

  return {
    chart_id: `chart_${chartType}`,
    title: `Chart ${chartType}`,
    chart_type: chartType,
    sql: "SELECT x, val FROM dataset_cleaned",
    x_axis: { field: "x", label: "Period", type: chartType === "line" ? "time" : "category" },
    y_axes:
      chartType === "combo_dual_axis"
        ? [
            { field: "val", label: "Revenue", type: "value" },
            { field: "val2", label: "Orders", type: "value" },
          ]
        : [{ field: chartType === "heatmap" ? "y" : "val", label: "Value", type: "value" }],
    series:
      chartType === "stacked_bar" || chartType === "combo_dual_axis"
        ? [
            { field: "val", label: "Primary", axis_index: 0, value_format: "currency", color_slot: 1 },
            { field: "val2", label: "Secondary", axis_index: chartType === "combo_dual_axis" ? 1 : 0, value_format: "number", color_slot: 2 },
          ]
        : [{ field: "val", label: "Primary", value_format: "number", color_slot: 1 }],
    layout: { col_span: 6, row_span: 2, order: 0 },
    data: rows,
    status: "verified",
    lineage: {
      query_id: "q-1",
      engine: "duckdb",
      code: "SELECT x, val FROM dataset_cleaned",
      code_language: "sql",
      rows_scanned: 100,
      rows_returned: rows.length,
      nulls_excluded: 0,
      execution_ms: 5.2,
      dataset_version_hash: "a".repeat(64),
      cache_hit: false,
      executed_at: "2026-12-31T15:00:00Z",
    },
  };
}

describe("buildChartOption (12 canonical ChartTypes + OKLCH parity)", () => {
  for (const chartType of ALL_CHART_TYPES) {
    it(`builds valid ECharts option for ${chartType} in OLED and Light themes`, () => {
      const spec = makeSpec(chartType);
      for (const tokens of [DEFAULT_OLED_TOKENS, DEFAULT_LIGHT_TOKENS]) {
        const option = buildChartOption(spec, tokens);
        expect(option).toBeDefined();
        expect(Array.isArray(option.series)).toBe(true);
        const series = option.series as Array<Record<string, unknown>>;
        expect(series.length).toBeGreaterThanOrEqual(1);

        // Verify zero raw hex/rgb/hsl color strings anywhere in serialized option.
        const serialized = JSON.stringify(option);
        expect(serialized).not.toMatch(/#[0-9a-fA-F]{3,8}\b|\brgba?\(|\bhsla?\(/);

        if (chartType === "combo_dual_axis") {
          expect(Array.isArray(option.yAxis)).toBe(true);
          expect((option.yAxis as unknown[]).length).toBe(2);
        }
        if (chartType === "stacked_bar") {
          expect(series[0]?.stack).toBe("apex-stack");
          expect(series[1]?.stack).toBe("apex-stack");
        }
        if (chartType === "line") {
          expect(Array.isArray(option.dataZoom)).toBe(true);
        }
        if (chartType === "waterfall") {
          expect(series.length).toBe(3);
        }
      }
    });
  }
});
