import type { AnomalyPoint, ChartSpec, ForecastResult, JsonScalar, SimulationResult } from "@apex-bi/contracts";
import type { EChartsCoreOption } from "echarts/core";
import { formatMetricValue, type MetricFormat } from "@/lib/format";
import type { ChartThemeTokens } from "@/lib/theme/oklchTokens";

function toNumber(val: JsonScalar | undefined): number {
  if (typeof val === "number" && Number.isFinite(val)) {
    return val;
  }
  if (typeof val === "string") {
    const parsed = Number(val);
    if (Number.isFinite(parsed)) {
      return parsed;
    }
  }
  return 0;
}

function toLabel(val: JsonScalar | undefined): string {
  if (val === null || val === undefined) {
    return "—";
  }
  return String(val);
}

function colorForSlot(tokens: ChartThemeTokens, slot: number | undefined, fallbackIdx: number): string {
  const index = Math.max(0, (slot ?? fallbackIdx + 1) - 1) % tokens.palette.length;
  return tokens.palette[index] ?? tokens.accent;
}

function quantileSorted(sorted: number[], q: number): number {
  if (sorted.length === 0) {
    return 0;
  }
  const pos = (sorted.length - 1) * q;
  const base = Math.floor(pos);
  const rest = pos - base;
  const lo = sorted[base] ?? 0;
  const hi = sorted[base + 1] ?? lo;
  return lo + rest * (hi - lo);
}

function baseTooltip(tokens: ChartThemeTokens, trigger: "axis" | "item"): Record<string, unknown> {
  return {
    trigger,
    confine: true,
    backgroundColor: tokens.overlayBg,
    borderColor: tokens.lineStrong,
    borderWidth: 1,
    textStyle: {
      color: tokens.inkPrimary,
      fontFamily: tokens.fontMono,
      fontSize: 12,
    },
    extraCssText: "font-variant-numeric: tabular-nums; box-shadow: none;",
  };
}

function buildCategoryAxis(
  labels: string[],
  tokens: ChartThemeTokens,
  axisLabel?: string,
): Record<string, unknown> {
  return {
    type: "category",
    data: labels,
    name: axisLabel ?? "",
    nameGap: 24,
    nameLocation: "middle",
    nameTextStyle: { color: tokens.inkMuted, fontSize: 11, fontFamily: tokens.fontSans },
    axisLine: { lineStyle: { color: tokens.lineSubtle } },
    axisTick: { show: false },
    axisLabel: {
      color: tokens.inkMuted,
      fontFamily: tokens.fontMono,
      fontSize: 11,
      hideOverlap: true,
      formatter: (value: string) =>
        value.replace(/T00:00:00(?:\.\d+)?Z?$/, ""),
    },
  };
}

function buildValueAxis(
  tokens: ChartThemeTokens,
  format: MetricFormat,
  axisLabel?: string,
): Record<string, unknown> {
  return {
    type: "value",
    name: axisLabel ?? "",
    nameGap: 10,
    nameTextStyle: {
      color: tokens.inkMuted,
      fontSize: 11,
      fontFamily: tokens.fontSans,
      padding: [0, 0, 2, 0],
    },
    splitLine: { lineStyle: { color: tokens.lineSubtle, type: "dashed" } },
    axisLine: { show: false },
    axisLabel: {
      color: tokens.inkMuted,
      fontFamily: tokens.fontMono,
      fontSize: 11,
      formatter: (value: number) => formatMetricValue(value, format, { compact: true }),
    },
  };
}

/**
 * Pure, deterministic ECharts option builder covering all 12 canonical ChartType values.
 * Zero raw hex/rgb/hsl literals; every color comes strictly from OKLCH ChartThemeTokens.
 */
export function buildChartOption(
  spec: ChartSpec,
  tokens: ChartThemeTokens,
  anomalies?: AnomalyPoint[],
): EChartsCoreOption {
  const rows = spec.data ?? [];
  const xField = spec.x_axis.field;
  const xLabels = rows.map((r) => toLabel(r[xField]));
  const primarySeries = spec.series[0];
  const primaryFormat: MetricFormat = primarySeries?.value_format ?? "number";
  const showLegend = spec.series.length > 1;
  const needsZoom =
    (spec.x_axis.type === "time" || rows.length > 18) &&
    ["line", "area", "bar", "stacked_bar", "combo_dual_axis"].includes(spec.chart_type);

  const legend = showLegend
    ? {
        top: 0,
        right: 0,
        textStyle: { color: tokens.inkSecondary, fontFamily: tokens.fontSans, fontSize: 11 },
        itemWidth: 10,
        itemHeight: 10,
      }
    : undefined;

  const dataZoom = needsZoom
    ? [
        { type: "inside", xAxisIndex: 0 },
        {
          type: "slider",
          xAxisIndex: 0,
          height: 18,
          bottom: 6,
          borderColor: tokens.lineSubtle,
          fillerColor: tokens.lineStrong,
          handleStyle: { color: tokens.accent, borderColor: tokens.accent },
          textStyle: { color: tokens.inkMuted, fontFamily: tokens.fontMono, fontSize: 10 },
        },
      ]
    : undefined;

  const hasYLabel = Boolean(spec.y_axes[0]?.label);
  const baseGrid = {
    top: showLegend ? 36 : hasYLabel ? 32 : 24,
    right: spec.y_axes.length > 1 ? 56 : 16,
    bottom: needsZoom ? 66 : 46,
    left: 16,
    outerBounds: {
      top: showLegend ? 30 : hasYLabel ? 24 : 16,
      right: 12,
      bottom: needsZoom ? 44 : 22,
      left: 10,
    },
    outerBoundsContain: "axisLabel" as const,
  };

  switch (spec.chart_type) {
    case "kpi_sparkline": {
      const yField = primarySeries?.field ?? xField;
      const vals = rows.map((r) => toNumber(r[yField]));
      const color = colorForSlot(tokens, primarySeries?.color_slot, 0);
      return {
        animationDuration: 260,
        grid: { top: 4, right: 2, bottom: 4, left: 2 },
        xAxis: { type: "category", show: false, data: xLabels },
        yAxis: { type: "value", show: false, scale: true },
        tooltip: baseTooltip(tokens, "axis"),
        series: [
          {
            type: "line",
            data: vals,
            showSymbol: false,
            smooth: true,
            lineStyle: { color, width: 1.75 },
            areaStyle: { color, opacity: 0.14 },
          },
        ],
      };
    }

    case "line":
    case "area": {
      const isArea = spec.chart_type === "area";
      return {
        animationDuration: 280,
        color: tokens.palette,
        tooltip: {
          ...baseTooltip(tokens, "axis"),
          axisPointer: { type: "line", lineStyle: { color: tokens.lineStrong } },
        },
        ...(legend ? { legend } : {}),
        grid: baseGrid,
        xAxis: buildCategoryAxis(xLabels, tokens, spec.x_axis.label),
        yAxis: buildValueAxis(tokens, primaryFormat, spec.y_axes[0]?.label),
        ...(dataZoom ? { dataZoom } : {}),
        series: spec.series.map((s, idx) => {
          const color = colorForSlot(tokens, s.color_slot, idx);
          const seriesData = rows.map((r) => toNumber(r[s.field]));
          const markPoints =
            idx === 0 && spec.x_axis.type === "time" && anomalies && anomalies.length > 0
              ? anomalies.flatMap((a) => {
                  if (!a.timestamp) {
                    return [];
                  }
                  const target = a.timestamp.slice(0, 10);
                  const matchIdx = xLabels.findIndex((lbl) => lbl.slice(0, 10) === target);
                  if (matchIdx < 0) {
                    return [];
                  }
                  return [
                    {
                      name: a.timestamp,
                      coord: [matchIdx, seriesData[matchIdx] ?? 0],
                      value: a.deviation_score.toFixed(1),
                      itemStyle: {
                        color:
                          a.severity === "critical" || a.severity === "high"
                            ? tokens.danger
                            : tokens.warning,
                        borderColor: tokens.surfaceBg,
                        borderWidth: 1.5,
                      },
                    },
                  ];
                })
              : [];
          return {
            name: s.label,
            type: "line",
            smooth: 0.2,
            showSymbol: rows.length <= 24,
            symbolSize: 5,
            lineStyle: { color, width: 2 },
            itemStyle: { color },
            ...(isArea ? { areaStyle: { color, opacity: 0.18 } } : {}),
            ...(markPoints.length > 0
              ? {
                  markPoint: {
                    symbol: "pin",
                    symbolSize: 28,
                    label: {
                      show: true,
                      fontSize: 9,
                      fontFamily: tokens.fontMono,
                      color: tokens.inkPrimary,
                    },
                    data: markPoints,
                  },
                }
              : {}),
            data: seriesData,
          };
        }),
      };
    }

    case "bar":
    case "stacked_bar": {
      const isStacked = spec.chart_type === "stacked_bar";
      return {
        animationDuration: 280,
        color: tokens.palette,
        tooltip: {
          ...baseTooltip(tokens, "axis"),
          axisPointer: { type: "shadow", shadowStyle: { opacity: 0.08 } },
        },
        ...(legend ? { legend } : {}),
        grid: baseGrid,
        xAxis: buildCategoryAxis(xLabels, tokens, spec.x_axis.label),
        yAxis: buildValueAxis(tokens, primaryFormat, spec.y_axes[0]?.label),
        ...(dataZoom ? { dataZoom } : {}),
        series: spec.series.map((s, idx) => {
          const color = colorForSlot(tokens, s.color_slot, idx);
          return {
            name: s.label,
            type: "bar",
            ...(isStacked ? { stack: "apex-stack" } : {}),
            barMaxWidth: 38,
            itemStyle: {
              color,
              borderRadius: isStacked ? [0, 0, 0, 0] : [4, 4, 0, 0],
            },
            data: rows.map((r) => toNumber(r[s.field])),
          };
        }),
      };
    }

    case "combo_dual_axis": {
      const leftAxis = spec.y_axes[0];
      const rightAxis = spec.y_axes[1] ?? leftAxis;
      const rightSeries = spec.series.find((s) => s.axis_index === 1);
      return {
        animationDuration: 280,
        color: tokens.palette,
        tooltip: {
          ...baseTooltip(tokens, "axis"),
          axisPointer: { type: "cross", lineStyle: { color: tokens.lineStrong } },
        },
        ...(legend ? { legend } : {}),
        grid: baseGrid,
        xAxis: buildCategoryAxis(xLabels, tokens, spec.x_axis.label),
        yAxis: [
          buildValueAxis(tokens, primaryFormat, leftAxis?.label),
          {
            ...buildValueAxis(
              tokens,
              rightSeries?.value_format ?? "number",
              rightAxis?.label,
            ),
            splitLine: { show: false },
          },
        ],
        ...(dataZoom ? { dataZoom } : {}),
        series: spec.series.map((s, idx) => {
          const color = colorForSlot(tokens, s.color_slot, idx);
          const sType = s.chart_type ?? (idx === 0 ? "bar" : "line");
          return {
            name: s.label,
            type: sType === "area" ? "line" : sType,
            yAxisIndex: s.axis_index ?? (idx === 0 ? 0 : 1),
            ...(sType === "bar" ? { barMaxWidth: 32, itemStyle: { color, borderRadius: [4, 4, 0, 0] } } : {}),
            ...(sType === "line" || sType === "area"
              ? {
                  smooth: 0.2,
                  lineStyle: { color, width: 2 },
                  itemStyle: { color },
                  ...(sType === "area" ? { areaStyle: { color, opacity: 0.14 } } : {}),
                }
              : {}),
            data: rows.map((r) => toNumber(r[s.field])),
          };
        }),
      };
    }

    case "scatter": {
      const yField = primarySeries?.field ?? xField;
      return {
        animationDuration: 260,
        color: tokens.palette,
        tooltip: baseTooltip(tokens, "item"),
        ...(legend ? { legend } : {}),
        grid: baseGrid,
        xAxis: buildValueAxis(tokens, "number", spec.x_axis.label),
        yAxis: buildValueAxis(tokens, primaryFormat, spec.y_axes[0]?.label),
        series: spec.series.map((s, idx) => ({
          name: s.label,
          type: "scatter",
          symbolSize: 8,
          itemStyle: { color: colorForSlot(tokens, s.color_slot, idx), opacity: 0.85 },
          data: rows.map((r) => [toNumber(r[xField]), toNumber(r[s.field ?? yField])]),
        })),
      };
    }

    case "heatmap": {
      const yField = spec.y_axes[0]?.field ?? primarySeries?.field ?? xField;
      const valField = primarySeries?.field ?? yField;
      const xUnique = Array.from(new Set(rows.map((r) => toLabel(r[xField]))));
      const yUnique = Array.from(new Set(rows.map((r) => toLabel(r[yField]))));
      const points = rows.map((r) => [
        xUnique.indexOf(toLabel(r[xField])),
        yUnique.indexOf(toLabel(r[yField])),
        toNumber(r[valField]),
      ]);
      const values = points.map((p) => p[2] ?? 0);
      const minV = values.length ? Math.min(...values) : 0;
      const maxV = values.length ? Math.max(...values) : 1;

      return {
        animationDuration: 260,
        tooltip: baseTooltip(tokens, "item"),
        grid: {
          top: 16,
          right: 16,
          bottom: 52,
          left: 16,
          outerBounds: { top: 10, right: 12, bottom: 42, left: 10 },
          outerBoundsContain: "axisLabel",
        },
        xAxis: buildCategoryAxis(xUnique, tokens, spec.x_axis.label),
        yAxis: {
          type: "category",
          data: yUnique,
          axisLine: { lineStyle: { color: tokens.lineSubtle } },
          axisLabel: { color: tokens.inkMuted, fontFamily: tokens.fontMono, fontSize: 11 },
        },
        visualMap: {
          min: minV,
          max: maxV === minV ? minV + 1 : maxV,
          calculable: false,
          orient: "horizontal",
          left: "center",
          bottom: 4,
          inRange: { color: [tokens.surfaceBg, tokens.accent, tokens.palette[4]] },
          textStyle: { color: tokens.inkMuted, fontFamily: tokens.fontMono, fontSize: 10 },
        },
        series: [
          {
            name: primarySeries?.label ?? "Value",
            type: "heatmap",
            data: points,
            itemStyle: { borderColor: tokens.surfaceBg, borderWidth: 1 },
          },
        ],
      };
    }

    case "treemap": {
      const valField = primarySeries?.field ?? xField;
      return {
        animationDuration: 280,
        color: tokens.palette,
        tooltip: baseTooltip(tokens, "item"),
        series: [
          {
            name: spec.title,
            type: "treemap",
            roam: false,
            breadcrumb: { show: false },
            itemStyle: {
              borderColor: tokens.surfaceBg,
              borderWidth: 2,
              gapWidth: 2,
              borderRadius: 4,
            },
            label: {
              show: true,
              color: tokens.inkPrimary,
              fontFamily: tokens.fontSans,
              fontSize: 12,
            },
            data: rows.map((r, idx) => ({
              name: toLabel(r[xField]),
              value: Math.max(0, toNumber(r[valField])),
              itemStyle: { color: colorForSlot(tokens, undefined, idx) },
            })),
          },
        ],
      };
    }

    case "funnel": {
      const valField = primarySeries?.field ?? xField;
      const items = rows
        .map((r, idx) => ({
          name: toLabel(r[xField]),
          value: toNumber(r[valField]),
          itemStyle: { color: colorForSlot(tokens, undefined, idx) },
        }))
        .sort((a, b) => b.value - a.value);

      return {
        animationDuration: 280,
        tooltip: baseTooltip(tokens, "item"),
        series: [
          {
            name: primarySeries?.label ?? spec.title,
            type: "funnel",
            left: "8%",
            right: "8%",
            top: 16,
            bottom: 16,
            sort: "descending",
            gap: 3,
            label: {
              show: true,
              position: "inside",
              color: tokens.inkPrimary,
              fontFamily: tokens.fontSans,
              fontSize: 11,
            },
            itemStyle: { borderColor: tokens.surfaceBg, borderWidth: 1 },
            data: items,
          },
        ],
      };
    }

    case "waterfall": {
      const valField = primarySeries?.field ?? xField;
      const deltas = rows.map((r) => toNumber(r[valField]));
      const helpers: number[] = [];
      const posBars: Array<number | string> = [];
      const negBars: Array<number | string> = [];
      let running = 0;

      for (const delta of deltas) {
        if (delta >= 0) {
          helpers.push(running);
          posBars.push(delta);
          negBars.push("-");
        } else {
          helpers.push(running + delta);
          posBars.push("-");
          negBars.push(Math.abs(delta));
        }
        running += delta;
      }

      return {
        animationDuration: 280,
        tooltip: baseTooltip(tokens, "axis"),
        grid: baseGrid,
        xAxis: buildCategoryAxis(xLabels, tokens, spec.x_axis.label),
        yAxis: buildValueAxis(tokens, primaryFormat, spec.y_axes[0]?.label),
        series: [
          {
            name: "Base",
            type: "bar",
            stack: "wf",
            silent: true,
            itemStyle: { borderColor: "transparent", color: "transparent" },
            data: helpers,
          },
          {
            name: "Positive",
            type: "bar",
            stack: "wf",
            barMaxWidth: 38,
            itemStyle: { color: tokens.success, borderRadius: [3, 3, 0, 0] },
            data: posBars,
          },
          {
            name: "Negative",
            type: "bar",
            stack: "wf",
            barMaxWidth: 38,
            itemStyle: { color: tokens.danger, borderRadius: [3, 3, 0, 0] },
            data: negBars,
          },
        ],
      };
    }

    case "boxplot": {
      const valField = primarySeries?.field ?? xField;
      const groups = new Map<string, number[]>();
      const preAggregated =
        rows.length > 0 &&
        rows[0] !== undefined &&
        "min" in rows[0] &&
        "q1" in rows[0] &&
        "median" in rows[0] &&
        "q3" in rows[0] &&
        "max" in rows[0];

      const categories: string[] = [];
      const boxData: number[][] = [];

      if (preAggregated) {
        for (const r of rows) {
          categories.push(toLabel(r[xField]));
          boxData.push([
            toNumber(r.min),
            toNumber(r.q1),
            toNumber(r.median),
            toNumber(r.q3),
            toNumber(r.max),
          ]);
        }
      } else {
        for (const r of rows) {
          const k = toLabel(r[xField]);
          const bucket = groups.get(k) ?? [];
          bucket.push(toNumber(r[valField]));
          groups.set(k, bucket);
        }
        for (const [label, vals] of groups.entries()) {
          const sorted = [...vals].sort((a, b) => a - b);
          categories.push(label);
          boxData.push([
            sorted[0] ?? 0,
            quantileSorted(sorted, 0.25),
            quantileSorted(sorted, 0.5),
            quantileSorted(sorted, 0.75),
            sorted[sorted.length - 1] ?? 0,
          ]);
        }
      }

      return {
        animationDuration: 280,
        tooltip: baseTooltip(tokens, "item"),
        grid: baseGrid,
        xAxis: buildCategoryAxis(categories, tokens, spec.x_axis.label),
        yAxis: buildValueAxis(tokens, primaryFormat, spec.y_axes[0]?.label),
        series: [
          {
            name: primarySeries?.label ?? "Distribution",
            type: "boxplot",
            itemStyle: {
              color: tokens.surfaceBg,
              borderColor: tokens.accent,
              borderWidth: 1.5,
            },
            data: boxData,
          },
        ],
      };
    }
  }
}

/**
 * Pure ECharts 6 option builder for ForecastResult fan charts with shaded 80% / 95% bands.
 * Zero raw hex/rgb/hsl literals; uses ECharts 6 outerBounds instead of deprecated containLabel.
 */
export function buildForecastOption(
  result: ForecastResult,
  tokens: ChartThemeTokens,
): EChartsCoreOption {
  const histLen = result.historical.length;
  const labels = [
    ...result.historical.map((p) => p.timestamp),
    ...result.forecast.map((p) => p.timestamp),
  ];

  const histSeries: Array<number | null> = [
    ...result.historical.map((p) => p.value),
    ...result.forecast.map(() => null),
  ];
  const anchorVal = result.historical[histLen - 1]?.value ?? null;
  const fcPad = histLen > 1 ? Array<number | null>(histLen - 1).fill(null) : [];
  const fcPointSeries: Array<number | null> = [
    ...fcPad,
    ...(histLen > 0 ? [anchorVal] : []),
    ...result.forecast.map((p) => p.point),
  ];

  const bandPad = Array<number | null>(histLen).fill(null);
  const lo95Base: Array<number | null> = [...bandPad, ...result.forecast.map((p) => p.lower_95)];
  const span95: Array<number | null> = [
    ...bandPad,
    ...result.forecast.map((p) => Math.max(0, p.upper_95 - p.lower_95)),
  ];
  const lo80Base: Array<number | null> = [...bandPad, ...result.forecast.map((p) => p.lower_80)];
  const span80: Array<number | null> = [
    ...bandPad,
    ...result.forecast.map((p) => Math.max(0, p.upper_80 - p.lower_80)),
  ];

  return {
    animationDuration: 280,
    color: [tokens.palette[0] ?? tokens.accent, tokens.accent],
    tooltip: {
      ...baseTooltip(tokens, "axis"),
      axisPointer: { type: "line", lineStyle: { color: tokens.lineStrong } },
    },
    legend: {
      top: 0,
      right: 0,
      data: ["Historical", "Forecast", "80% Interval", "95% Interval"],
      textStyle: { color: tokens.inkSecondary, fontFamily: tokens.fontSans, fontSize: 11 },
      itemWidth: 10,
      itemHeight: 10,
    },
    grid: {
      top: 32,
      right: 16,
      bottom: 52,
      left: 16,
      outerBounds: { top: 28, right: 12, bottom: 34, left: 10 },
      outerBoundsContain: "axisLabel",
    },
    xAxis: buildCategoryAxis(labels, tokens),
    yAxis: buildValueAxis(tokens, "compact_number", result.metric_column),
    dataZoom: [
      { type: "inside", xAxisIndex: 0 },
      {
        type: "slider",
        xAxisIndex: 0,
        height: 18,
        bottom: 6,
        borderColor: tokens.lineSubtle,
        fillerColor: tokens.lineStrong,
        handleStyle: { color: tokens.accent, borderColor: tokens.accent },
        textStyle: { color: tokens.inkMuted, fontFamily: tokens.fontMono, fontSize: 10 },
      },
    ],
    series: [
      {
        name: "lo95-base",
        type: "line",
        stack: "ci95",
        symbol: "none",
        silent: true,
        lineStyle: { opacity: 0 },
        tooltip: { show: false },
        data: lo95Base,
      },
      {
        name: "95% Interval",
        type: "line",
        stack: "ci95",
        symbol: "none",
        lineStyle: { opacity: 0 },
        areaStyle: { color: tokens.accent, opacity: 0.12 },
        data: span95,
      },
      {
        name: "lo80-base",
        type: "line",
        stack: "ci80",
        symbol: "none",
        silent: true,
        lineStyle: { opacity: 0 },
        tooltip: { show: false },
        data: lo80Base,
      },
      {
        name: "80% Interval",
        type: "line",
        stack: "ci80",
        symbol: "none",
        lineStyle: { opacity: 0 },
        areaStyle: { color: tokens.accent, opacity: 0.24 },
        data: span80,
      },
      {
        name: "Historical",
        type: "line",
        smooth: 0.18,
        showSymbol: histLen <= 24,
        symbolSize: 4,
        lineStyle: { color: tokens.palette[0] ?? tokens.accent, width: 2 },
        itemStyle: { color: tokens.palette[0] ?? tokens.accent },
        data: histSeries,
      },
      {
        name: "Forecast",
        type: "line",
        smooth: 0.18,
        showSymbol: result.forecast.length <= 24,
        symbolSize: 4,
        lineStyle: { color: tokens.accent, width: 2, type: "dashed" },
        itemStyle: { color: tokens.accent },
        data: fcPointSeries,
      },
    ],
  };
}

/**
 * Pure ECharts 6 option builder comparing Baseline vs. Simulated scenario series.
 */
export function buildSimulationOption(
  result: SimulationResult,
  tokens: ChartThemeTokens,
): EChartsCoreOption {
  const labels = result.series.map((p) => p.timestamp);
  return {
    animationDuration: 240,
    tooltip: {
      ...baseTooltip(tokens, "axis"),
      axisPointer: { type: "line", lineStyle: { color: tokens.lineStrong } },
    },
    legend: {
      top: 0,
      right: 0,
      textStyle: { color: tokens.inkSecondary, fontFamily: tokens.fontSans, fontSize: 11 },
      itemWidth: 10,
      itemHeight: 10,
    },
    grid: {
      top: 32,
      right: 16,
      bottom: 34,
      left: 16,
      outerBounds: { top: 28, right: 12, bottom: 8, left: 10 },
      outerBoundsContain: "axisLabel",
    },
    xAxis: buildCategoryAxis(labels, tokens, "Period"),
    yAxis: buildValueAxis(tokens, "compact_number", result.target_metric),
    series: [
      {
        name: "Baseline",
        type: "line",
        smooth: 0.18,
        showSymbol: labels.length <= 24,
        symbolSize: 4,
        lineStyle: { color: tokens.inkMuted, width: 2, type: "dashed" },
        itemStyle: { color: tokens.inkMuted },
        data: result.series.map((p) => p.baseline),
      },
      {
        name: "Simulated",
        type: "line",
        smooth: 0.18,
        showSymbol: labels.length <= 24,
        symbolSize: 5,
        lineStyle: { color: tokens.accent, width: 2.2 },
        itemStyle: { color: tokens.accent },
        areaStyle: { color: tokens.accent, opacity: 0.12 },
        data: result.series.map((p) => p.simulated),
      },
    ],
  };
}
