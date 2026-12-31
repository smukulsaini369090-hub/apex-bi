"use client";

import type { ChartSpec, SimulationGranularity } from "@apex-bi/contracts";
import { FileCode2, Loader2, ShieldCheck, TrendingUp } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { toast } from "sonner";
import { buildForecastOption } from "@/components/charts/buildChartOption";
import { EChartsCanvas } from "@/components/charts/EChartsCanvas";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from "@/components/ui/tooltip";
import { ApiClientError, runForecast } from "@/lib/api/client";
import { formatDurationMs, formatMetricValue } from "@/lib/format";
import { resolveChartThemeTokens } from "@/lib/theme/oklchTokens";
import { formatForecastAccuracy, UX_COPY } from "@/lib/uxCopy";
import { useWorkspaceStore } from "@/store/workspaceStore";

const HORIZONS = [7, 30, 90, 180] as const;
const GRANULARITIES: SimulationGranularity[] = ["day", "week", "month", "quarter"];

export function ForecastPanel() {
  const workspaceId = useWorkspaceStore((s) => s.activeWorkspaceId);
  const profile = useWorkspaceStore((s) => s.profileCleaned);
  const activeFilters = useWorkspaceStore((s) => s.activeFilters);
  const forecastResult = useWorkspaceStore((s) => s.forecastResult);
  const setForecastResult = useWorkspaceStore((s) => s.setForecastResult);
  const setLineageTarget = useWorkspaceStore((s) => s.setLineageTarget);

  const numericCols = useMemo(
    () =>
      (profile?.columns ?? [])
        .filter(
          (c) =>
            c.numeric_stats !== null &&
            !c.name.endsWith("__is_outlier") &&
            c.semantic_type !== "identifier",
        )
        .map((c) => c.name),
    [profile],
  );
  const timeCols = useMemo(
    () => (profile?.columns ?? []).filter((c) => c.semantic_type === "datetime").map((c) => c.name),
    [profile],
  );

  const [metricCol, setMetricCol] = useState("");
  const [timeCol, setTimeCol] = useState("");
  const [granularity, setGranularity] = useState<SimulationGranularity>("month");
  const [horizon, setHorizon] = useState<number>(30);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [themeTick, setThemeTick] = useState(0);

  useEffect(() => {
    const sync = () => setThemeTick((t) => t + 1);
    window.addEventListener("apex-bi-theme-change", sync);
    const observer = new MutationObserver(sync);
    observer.observe(document.documentElement, {
      attributes: true,
      attributeFilter: ["data-theme"],
    });
    return () => {
      window.removeEventListener("apex-bi-theme-change", sync);
      observer.disconnect();
    };
  }, []);

  const effectiveMetric =
    metricCol && numericCols.includes(metricCol)
      ? metricCol
      : (numericCols.find((c) => /rev|sales|mrr|amount|profit/i.test(c)) ?? numericCols[0] ?? "");
  const effectiveTime =
    timeCol && timeCols.includes(timeCol)
      ? timeCol
      : profile?.primary_time_column && timeCols.includes(profile.primary_time_column)
        ? profile.primary_time_column
        : (timeCols[0] ?? "");

  const handleRun = async () => {
    if (!workspaceId || !effectiveMetric || !effectiveTime) {
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const res = await runForecast(workspaceId, {
        metric_column: effectiveMetric,
        time_column: effectiveTime,
        granularity,
        horizon_periods: horizon,
        active_filters: activeFilters,
      });
      setForecastResult(res);
      toast.success("Forecast ready", {
        description: formatForecastAccuracy(res.backtest.mape),
      });
    } catch (err) {
      const msg = err instanceof ApiClientError ? err.message : "Failed to compute forecast.";
      setError(msg);
      toast.error(msg);
    } finally {
      setLoading(false);
    }
  };

  const chartOption = useMemo(() => {
    if (!forecastResult) {
      return undefined;
    }
    void themeTick;
    return buildForecastOption(forecastResult, resolveChartThemeTokens());
  }, [forecastResult, themeTick]);

  const shellSpec: ChartSpec | null = forecastResult
    ? {
        chart_id: forecastResult.forecast_id,
        title: `${forecastResult.metric_column} Forecast`,
        chart_type: "line",
        sql: forecastResult.lineage.code,
        x_axis: { field: "timestamp", label: forecastResult.time_column, type: "time" },
        y_axes: [{ field: "point", label: forecastResult.metric_column, type: "value" }],
        series: [{ field: "point", label: "Forecast" }],
        layout: { col_span: 12, row_span: 2, order: 0 },
        status: "verified",
        lineage: forecastResult.lineage,
      }
    : null;

  return (
    <section className="flex flex-col gap-5 rounded-[var(--c-card-radius)] border border-line bg-surface p-5 shadow-[var(--s-shadow-card)]">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 className="flex items-center gap-2 text-sm font-semibold text-ink">
            <TrendingUp className="size-4 text-accent-fg" aria-hidden="true" />
            <span>Forecast</span>
          </h2>
          <p className="mt-0.5 text-xs text-ink-muted">
            See where a metric is headed next with shaded 80% and 95% likely ranges.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {forecastResult && (
            <>
              <Tooltip>
                <TooltipTrigger asChild>
                  <Badge
                    variant="outline"
                    className="cursor-default gap-1 rounded-[var(--c-badge-radius)] border-transparent bg-success-subtle px-2.5 py-0.5 text-[11px] font-medium text-success-fg tabular-nums"
                  >
                    <ShieldCheck className="size-3" aria-hidden="true" />
                    <span>{formatForecastAccuracy(forecastResult.backtest.mape)}</span>
                  </Badge>
                </TooltipTrigger>
                <TooltipContent className="max-w-xs tabular-nums">
                  Model: {forecastResult.model_used} · MAPE{" "}
                  {forecastResult.backtest.mape.toFixed(2)}% · RMSE{" "}
                  {formatMetricValue(forecastResult.backtest.rmse, "compact_number")} · Tested on{" "}
                  {forecastResult.backtest.holdout_periods} held-out period(s).
                </TooltipContent>
              </Tooltip>

              <Tooltip>
                <TooltipTrigger asChild>
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    onClick={() =>
                      setLineageTarget({
                        title: `Forecast: ${forecastResult.metric_column}`,
                        lineage: forecastResult.lineage,
                        sql: forecastResult.lineage.code,
                      })
                    }
                    className="h-8 gap-1.5 border-line bg-raised text-xs text-accent-fg"
                  >
                    <FileCode2 className="size-3.5" aria-hidden="true" />
                    <span>{UX_COPY.badges.verifyMath.label}</span>
                  </Button>
                </TooltipTrigger>
                <TooltipContent>{UX_COPY.badges.verifyMath.tooltip}</TooltipContent>
              </Tooltip>
            </>
          )}
        </div>
      </div>

      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
        <label className="flex flex-col gap-1 text-[11px] font-medium text-ink-secondary">
          <span>Metric to predict</span>
          <select
            value={effectiveMetric}
            onChange={(e) => setMetricCol(e.target.value)}
            className="min-h-[34px] rounded-[var(--c-control-radius)] border border-line bg-raised px-2.5 text-xs text-ink focus:border-accent focus:outline-none"
          >
            {numericCols.map((c) => (
              <option key={c} value={c}>
                {c}
              </option>
            ))}
          </select>
        </label>

        <label className="flex flex-col gap-1 text-[11px] font-medium text-ink-secondary">
          <span>Date column</span>
          <select
            value={effectiveTime}
            onChange={(e) => setTimeCol(e.target.value)}
            className="min-h-[34px] rounded-[var(--c-control-radius)] border border-line bg-raised px-2.5 text-xs text-ink focus:border-accent focus:outline-none"
          >
            {timeCols.map((c) => (
              <option key={c} value={c}>
                {c}
              </option>
            ))}
          </select>
        </label>

        <label className="flex flex-col gap-1 text-[11px] font-medium text-ink-secondary">
          <span>Time step</span>
          <select
            value={granularity}
            onChange={(e) => setGranularity(e.target.value as SimulationGranularity)}
            className="min-h-[34px] rounded-[var(--c-control-radius)] border border-line bg-raised px-2.5 text-xs capitalize text-ink focus:border-accent focus:outline-none"
          >
            {GRANULARITIES.map((g) => (
              <option key={g} value={g}>
                {g}
              </option>
            ))}
          </select>
        </label>

        <div className="flex flex-col gap-1 text-[11px] font-medium text-ink-secondary">
          <span>How far ahead</span>
          <div className="grid grid-cols-4 gap-1 rounded-[var(--c-control-radius)] border border-line bg-raised p-0.5">
            {HORIZONS.map((h) => (
              <button
                key={h}
                type="button"
                onClick={() => setHorizon(h)}
                className={
                  horizon === h
                    ? "min-h-[28px] rounded-[4px] bg-surface font-mono text-[11px] font-medium text-accent-fg tabular-nums"
                    : "min-h-[28px] rounded-[4px] font-mono text-[11px] text-ink-muted hover:text-ink tabular-nums"
                }
              >
                {h}
              </button>
            ))}
          </div>
        </div>

        <div className="flex items-end">
          <Button
            type="button"
            disabled={loading || !effectiveMetric || !effectiveTime}
            onClick={() => void handleRun()}
            className="h-[34px] w-full gap-1.5 bg-accent text-xs font-medium text-on-accent hover:opacity-90"
          >
            {loading && <Loader2 className="size-3.5 animate-spin" aria-hidden="true" />}
            <span>Run Forecast</span>
          </Button>
        </div>
      </div>

      {error && (
        <div
          role="alert"
          className="rounded-[var(--c-badge-radius)] border border-danger bg-danger-subtle px-3 py-2 text-xs text-danger-fg"
        >
          {error}
        </div>
      )}

      {forecastResult && shellSpec && chartOption ? (
        <div className="flex flex-col gap-4">
          <EChartsCanvas spec={shellSpec} optionOverride={chartOption} height={340} />
          <p className="text-right font-mono text-[11px] text-ink-muted tabular-nums">
            Computed in {formatDurationMs(forecastResult.lineage.execution_ms)} · Tested on{" "}
            {forecastResult.backtest.holdout_periods} past period(s)
          </p>
        </div>
      ) : !timeCols.length ? (
        <p className="rounded-[var(--c-control-radius)] border border-dashed border-line-strong px-4 py-6 text-center text-xs text-ink-muted">
          No date column was found in this dataset. Forecasting needs a valid date or timestamp.
        </p>
      ) : (
        <p className="rounded-[var(--c-control-radius)] border border-dashed border-line-strong px-4 py-10 text-center text-xs text-ink-muted">
          Choose a metric and time horizon above, then click Run Forecast to project future values.
        </p>
      )}
    </section>
  );
}
