"use client";

import type { AnomalyPoint, ChartSpec } from "@apex-bi/contracts";
import * as echarts from "echarts/core";
import {
  BarChart,
  BoxplotChart,
  FunnelChart,
  HeatmapChart,
  LineChart,
  ScatterChart,
  TreemapChart,
} from "echarts/charts";
import {
  DataZoomComponent,
  GridComponent,
  LegendComponent,
  MarkPointComponent,
  TooltipComponent,
  VisualMapComponent,
} from "echarts/components";
import { CanvasRenderer } from "echarts/renderers";
import { forwardRef, useEffect, useImperativeHandle, useRef, useState } from "react";
import { resolveChartThemeTokens, type ChartThemeTokens } from "@/lib/theme/oklchTokens";
import { buildChartOption } from "./buildChartOption";

echarts.use([
  LineChart,
  BarChart,
  ScatterChart,
  HeatmapChart,
  TreemapChart,
  FunnelChart,
  BoxplotChart,
  GridComponent,
  TooltipComponent,
  LegendComponent,
  MarkPointComponent,
  DataZoomComponent,
  VisualMapComponent,
  CanvasRenderer,
]);

export interface EChartsCanvasHandle {
  getPngDataUrl: () => string | null;
}

export interface EChartsClickPayload {
  label: string;
  seriesName?: string;
  componentType?: string;
}

export interface EChartsRangePayload {
  startLabel: string;
  endLabel: string;
}

interface EChartsCanvasProps {
  spec: ChartSpec;
  height?: number;
  className?: string;
  anomalies?: AnomalyPoint[];
  optionOverride?: echarts.EChartsCoreOption;
  onPointClick?: (payload: EChartsClickPayload) => void;
  onRangeSelect?: (payload: EChartsRangePayload) => void;
}

function useLiveChartTheme(): ChartThemeTokens {
  const [tokens, setTokens] = useState<ChartThemeTokens>(() => resolveChartThemeTokens());

  useEffect(() => {
    const sync = () => setTokens(resolveChartThemeTokens());
    sync();

    const mql = window.matchMedia("(prefers-color-scheme: dark)");
    window.addEventListener("apex-bi-theme-change", sync);
    window.addEventListener("storage", sync);
    mql.addEventListener("change", sync);
    const observer = new MutationObserver(sync);
    observer.observe(document.documentElement, {
      attributes: true,
      attributeFilter: ["data-theme"],
    });

    return () => {
      window.removeEventListener("apex-bi-theme-change", sync);
      window.removeEventListener("storage", sync);
      mql.removeEventListener("change", sync);
      observer.disconnect();
    };
  }, []);

  return tokens;
}

export const EChartsCanvas = forwardRef<EChartsCanvasHandle, EChartsCanvasProps>(
  function EChartsCanvas(
    { spec, height = 270, className, anomalies, optionOverride, onPointClick, onRangeSelect },
    ref,
  ) {
    const containerRef = useRef<HTMLDivElement | null>(null);
    const instanceRef = useRef<echarts.ECharts | null>(null);
    const themeTokens = useLiveChartTheme();
    const clickCbRef = useRef(onPointClick);
    const rangeCbRef = useRef(onRangeSelect);
    const specRef = useRef(spec);

    useEffect(() => {
      clickCbRef.current = onPointClick;
      rangeCbRef.current = onRangeSelect;
      specRef.current = spec;
    });

    useImperativeHandle(
      ref,
      () => ({
        getPngDataUrl: () => {
          const chart = instanceRef.current;
          if (!chart) {
            return null;
          }
          return chart.getDataURL({
            type: "png",
            pixelRatio: 2,
            backgroundColor: themeTokens.surfaceBg,
          });
        },
      }),
      [themeTokens.surfaceBg],
    );

    useEffect(() => {
      const el = containerRef.current;
      if (!el) {
        return;
      }
      const chart = echarts.init(el, undefined, { renderer: "canvas" });
      instanceRef.current = chart;

      const handleClick = (params: {
        name?: unknown;
        seriesName?: unknown;
        componentType?: unknown;
      }) => {
        const cb = clickCbRef.current;
        if (!cb || params.name === undefined || params.name === null) {
          return;
        }
        const label = String(params.name).trim();
        if (!label || label === "—") {
          return;
        }
        cb({
          label,
          ...(typeof params.seriesName === "string" ? { seriesName: params.seriesName } : {}),
          ...(typeof params.componentType === "string"
            ? { componentType: params.componentType }
            : {}),
        });
      };

      let zoomTimer: number | null = null;
      const handleZoom = (rawParams: unknown) => {
        const cb = rangeCbRef.current;
        if (!cb || typeof rawParams !== "object" || rawParams === null) {
          return;
        }
        const params = rawParams as {
          start?: unknown;
          end?: unknown;
          batch?: Array<{ start?: unknown; end?: unknown }>;
        };
        const source =
          Array.isArray(params.batch) && params.batch.length > 0 ? params.batch[0] : params;
        const startPct = typeof source?.start === "number" ? source.start : 0;
        const endPct = typeof source?.end === "number" ? source.end : 100;
        if (startPct <= 0.5 && endPct >= 99.5) {
          return;
        }
        if (zoomTimer !== null) {
          window.clearTimeout(zoomTimer);
        }
        zoomTimer = window.setTimeout(() => {
          const rows = specRef.current.data ?? [];
          if (rows.length < 2) {
            return;
          }
          const xField = specRef.current.x_axis.field;
          const startIdx = Math.max(0, Math.min(rows.length - 1, Math.floor((startPct / 100) * rows.length)));
          const endIdx = Math.max(startIdx, Math.min(rows.length - 1, Math.ceil((endPct / 100) * rows.length) - 1));
          const startVal = rows[startIdx]?.[xField];
          const endVal = rows[endIdx]?.[xField];
          if (startVal !== undefined && startVal !== null && endVal !== undefined && endVal !== null) {
            cb({ startLabel: String(startVal), endLabel: String(endVal) });
          }
        }, 350);
      };

      chart.on("click", handleClick);
      chart.on("datazoom", handleZoom);

      const resizeObserver = new ResizeObserver(() => {
        if (!chart.isDisposed()) {
          chart.resize();
        }
      });
      resizeObserver.observe(el);

      // Ensure charts mounted inside Radix Dialog/Sheet portals never stay at 0px.
      const rafId = window.requestAnimationFrame(() => {
        if (!chart.isDisposed()) {
          chart.resize();
        }
      });
      const portalTimerId = window.setTimeout(() => {
        if (!chart.isDisposed()) {
          chart.resize();
        }
      }, 220);

      return () => {
        if (zoomTimer !== null) {
          window.clearTimeout(zoomTimer);
        }
        window.cancelAnimationFrame(rafId);
        window.clearTimeout(portalTimerId);
        chart.off("click", handleClick);
        chart.off("datazoom", handleZoom);
        resizeObserver.disconnect();
        if (!chart.isDisposed()) {
          chart.dispose();
        }
        instanceRef.current = null;
      };
    }, []);

    useEffect(() => {
      const chart = instanceRef.current;
      if (!chart || chart.isDisposed()) {
        return;
      }
      const option = optionOverride ?? buildChartOption(spec, themeTokens, anomalies);
      chart.setOption(option, { notMerge: true, lazyUpdate: false });
    }, [anomalies, optionOverride, spec, themeTokens]);

    return (
      <div
        ref={containerRef}
        className={className ?? "w-full"}
        style={{ height: `${height}px` }}
        role="img"
        aria-label={`${spec.title} (${spec.chart_type} chart)`}
      />
    );
  },
);
