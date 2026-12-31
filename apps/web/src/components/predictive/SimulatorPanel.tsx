"use client";

import type { ChartSpec, SimulationGranularity } from "@apex-bi/contracts";
import { FileCode2, Loader2, RotateCcw, SlidersHorizontal } from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { toast } from "sonner";
import { buildSimulationOption } from "@/components/charts/buildChartOption";
import { EChartsCanvas } from "@/components/charts/EChartsCanvas";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Slider } from "@/components/ui/slider";
import {
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from "@/components/ui/tooltip";
import { ApiClientError, runSimulation } from "@/lib/api/client";
import { formatDurationMs, formatMetricValue } from "@/lib/format";
import { resolveChartThemeTokens } from "@/lib/theme/oklchTokens";
import { UX_COPY } from "@/lib/uxCopy";
import { useWorkspaceStore } from "@/store/workspaceStore";

function cleanDuplicateLabel(raw: string): string {
  return raw.replace(/\b(Total|Mean|Avg|Average)\s+\1\b/gi, "$1");
}

export function SimulatorPanel() {
  const workspaceId = useWorkspaceStore((s) => s.activeWorkspaceId);
  const profile = useWorkspaceStore((s) => s.profileCleaned);
  const activeFilters = useWorkspaceStore((s) => s.activeFilters);
  const simulationResult = useWorkspaceStore((s) => s.simulationResult);
  const setSimulationResult = useWorkspaceStore((s) => s.setSimulationResult);
  const setLineageTarget = useWorkspaceStore((s) => s.setLineageTarget);

  const [deltas, setDeltas] = useState<Record<string, number>>({});
  const [granularity, setGranularity] = useState<SimulationGranularity>("month");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [themeTick, setThemeTick] = useState(0);
  const debounceRef = useRef<number | null>(null);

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

  const primaryTimeCol = profile?.primary_time_column ?? null;

  const executeSim = useCallback(
    async (driverMap: Record<string, number>, gran: SimulationGranularity) => {
      if (!workspaceId) {
        return;
      }
      setLoading(true);
      setError(null);
      try {
        const drivers = Object.entries(driverMap).map(([column, delta_pct]) => ({
          column,
          delta_pct,
        }));
        const res = await runSimulation(workspaceId, {
          workspace_id: workspaceId,
          time_column: primaryTimeCol,
          granularity: gran,
          drivers,
          active_filters: activeFilters,
        });
        setSimulationResult(res);
      } catch (err) {
        const msg = err instanceof ApiClientError ? err.message : "Simulation failed.";
        setError(msg);
        toast.error(msg);
      } finally {
        setLoading(false);
      }
    },
    [activeFilters, primaryTimeCol, setSimulationResult, workspaceId],
  );

  useEffect(() => {
    if (!workspaceId || simulationResult) {
      return () => {
        if (debounceRef.current !== null) {
          window.clearTimeout(debounceRef.current);
        }
      };
    }
    let active = true;
    runSimulation(workspaceId, {
      workspace_id: workspaceId,
      time_column: primaryTimeCol,
      granularity,
      drivers: [],
      active_filters: activeFilters,
    })
      .then((res) => {
        if (active) {
          setSimulationResult(res);
        }
      })
      .catch((err: unknown) => {
        if (active) {
          setError(err instanceof ApiClientError ? err.message : "Simulation failed.");
        }
      });
    return () => {
      active = false;
      if (debounceRef.current !== null) {
        window.clearTimeout(debounceRef.current);
      }
    };
  }, [activeFilters, granularity, primaryTimeCol, setSimulationResult, simulationResult, workspaceId]);

  const scheduleRun = (nextDeltas: Record<string, number>, gran = granularity) => {
    setDeltas(nextDeltas);
    if (debounceRef.current !== null) {
      window.clearTimeout(debounceRef.current);
    }
    debounceRef.current = window.setTimeout(() => {
      void executeSim(nextDeltas, gran);
    }, 180);
  };

  const applyPreset = (preset: "conservative" | "base" | "upside") => {
    const drivers = simulationResult?.drivers ?? [];
    const next: Record<string, number> = {};
    for (const d of drivers) {
      if (preset === "base") {
        next[d.column] = 0;
      } else if (preset === "conservative") {
        next[d.column] = d.role === "discount" || d.role === "additive_cost" ? 10 : -10;
      } else {
        next[d.column] = d.role === "discount" || d.role === "additive_cost" ? -10 : 15;
      }
    }
    scheduleRun(next);
  };

  const chartOption = useMemo(() => {
    if (!simulationResult || simulationResult.series.length === 0) {
      return undefined;
    }
    void themeTick;
    return buildSimulationOption(simulationResult, resolveChartThemeTokens());
  }, [simulationResult, themeTick]);

  const shellSpec: ChartSpec | null = simulationResult
    ? {
        chart_id: simulationResult.simulation_id,
        title: `What-If Scenario: ${simulationResult.target_metric}`,
        chart_type: "line",
        sql: simulationResult.lineage.code,
        x_axis: { field: "timestamp", label: "Period", type: "time" },
        y_axes: [{ field: "simulated", label: simulationResult.target_metric, type: "value" }],
        series: [{ field: "simulated", label: "Simulated" }],
        layout: { col_span: 12, row_span: 2, order: 0 },
        status: "verified",
        lineage: simulationResult.lineage,
      }
    : null;

  const isExact = simulationResult?.simulation_mode === "exact_algebraic";

  return (
    <section className="flex flex-col gap-5 rounded-[var(--c-card-radius)] border border-line bg-surface p-5 shadow-[var(--s-shadow-card)]">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <h2 className="flex items-center gap-2 text-sm font-semibold text-ink">
              <SlidersHorizontal className="size-4 text-accent-fg" aria-hidden="true" />
              <span>What-If Simulator</span>
            </h2>
            {simulationResult && (
              <Tooltip>
                <TooltipTrigger asChild>
                  <Badge
                    variant="outline"
                    className={
                      isExact
                        ? "cursor-default rounded-[var(--c-badge-radius)] border-transparent bg-success-subtle px-2 py-0.5 text-[10px] font-medium text-success-fg"
                        : "cursor-default rounded-[var(--c-badge-radius)] border-transparent bg-warning-subtle px-2 py-0.5 text-[10px] font-medium text-warning-fg"
                    }
                  >
                    {isExact
                      ? UX_COPY.badges.exactFormulaMode.label
                      : UX_COPY.badges.trendEstimateMode.label}
                  </Badge>
                </TooltipTrigger>
                <TooltipContent className="max-w-xs">
                  {isExact
                    ? UX_COPY.badges.exactFormulaMode.tooltip
                    : UX_COPY.badges.trendEstimateMode.tooltip}
                </TooltipContent>
              </Tooltip>
            )}
          </div>
          <p className="mt-0.5 text-xs text-ink-muted">
            Drag sliders to compare baseline performance against a new pricing, cost, or volume
            plan.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-1.5">
          <Button
            type="button"
            variant="outline"
            size="xs"
            onClick={() => applyPreset("conservative")}
            className="border-line bg-raised text-ink-secondary hover:text-ink"
          >
            Conservative
          </Button>
          <Button
            type="button"
            variant="outline"
            size="xs"
            onClick={() => applyPreset("base")}
            className="border-line bg-raised text-ink-secondary hover:text-ink"
          >
            Base
          </Button>
          <Button
            type="button"
            variant="outline"
            size="xs"
            onClick={() => applyPreset("upside")}
            className="border-line bg-raised text-accent-fg"
          >
            Upside
          </Button>
          <Button
            type="button"
            variant="ghost"
            size="xs"
            onClick={() => applyPreset("base")}
            className="gap-1 text-ink-muted hover:text-ink"
          >
            <RotateCcw className="size-3" aria-hidden="true" />
            <span>Reset</span>
          </Button>
          {simulationResult && (
            <Tooltip>
              <TooltipTrigger asChild>
                <Button
                  type="button"
                  variant="outline"
                  size="xs"
                  onClick={() =>
                    setLineageTarget({
                      title: `Simulation: ${simulationResult.target_metric}`,
                      lineage: simulationResult.lineage,
                      sql: simulationResult.lineage.code,
                    })
                  }
                  className="gap-1 border-line bg-raised text-accent-fg"
                >
                  <FileCode2 className="size-3" aria-hidden="true" />
                  <span>{UX_COPY.badges.verifyMath.label}</span>
                </Button>
              </TooltipTrigger>
              <TooltipContent>{UX_COPY.badges.verifyMath.tooltip}</TooltipContent>
            </Tooltip>
          )}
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

      {simulationResult && (
        <>
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
            {simulationResult.drivers.map((drv) => {
              const current = deltas[drv.column] ?? drv.current_delta_pct;
              return (
                <div
                  key={drv.column}
                  className="flex flex-col gap-3 rounded-[var(--c-control-radius)] border border-line bg-raised p-4"
                >
                  <div className="flex items-center justify-between gap-2 text-xs">
                    <span className="font-medium text-ink">{drv.label}</span>
                    <span
                      className={
                        current > 0
                          ? "font-mono font-semibold text-success-fg tabular-nums"
                          : current < 0
                            ? "font-mono font-semibold text-danger-fg tabular-nums"
                            : "font-mono text-ink-muted tabular-nums"
                      }
                    >
                      {current > 0 ? "+" : ""}
                      {current.toFixed(0)}%
                    </span>
                  </div>
                  <Slider
                    aria-label={`${drv.label} change percentage`}
                    min={-50}
                    max={100}
                    step={1}
                    value={[current]}
                    onValueChange={(vals) => {
                      if (vals[0] !== undefined) {
                        scheduleRun({
                          ...deltas,
                          [drv.column]: vals[0],
                        });
                      }
                    }}
                  />
                  <div className="flex items-center justify-between font-mono text-[10px] text-ink-muted tabular-nums">
                    <span>Avg {formatMetricValue(drv.baseline_mean, "compact_number")}</span>
                    <span>Impact weight {drv.elasticity.toFixed(2)}</span>
                  </div>
                </div>
              );
            })}
          </div>

          <div className="grid gap-3 sm:grid-cols-2">
            {simulationResult.kpis.map((kpi) => (
              <div
                key={kpi.metric}
                className="flex items-center justify-between gap-3 rounded-[var(--c-control-radius)] border border-line bg-raised px-4 py-3.5"
              >
                <div>
                  <p className="text-xs font-medium text-ink-secondary">
                    {cleanDuplicateLabel(kpi.label)}
                  </p>
                  <p className="mt-1 text-xl font-semibold text-ink tabular-nums">
                    {formatMetricValue(kpi.simulated, "compact_number")}
                  </p>
                  <p className="font-mono text-[10px] text-ink-muted tabular-nums">
                    Baseline {formatMetricValue(kpi.baseline, "compact_number")}
                  </p>
                </div>
                <div className="text-end font-mono tabular-nums">
                  <span
                    className={
                      kpi.delta_abs >= 0
                        ? "inline-block rounded-[var(--c-badge-radius)] bg-success-subtle px-2 py-0.5 text-xs font-semibold text-success-fg"
                        : "inline-block rounded-[var(--c-badge-radius)] bg-danger-subtle px-2 py-0.5 text-xs font-semibold text-danger-fg"
                    }
                  >
                    {kpi.delta_abs >= 0 ? "+" : ""}
                    {kpi.delta_pct !== null && kpi.delta_pct !== undefined
                      ? `${kpi.delta_pct.toFixed(2)}%`
                      : formatMetricValue(kpi.delta_abs, "compact_number")}
                  </span>
                  <p className="mt-1 text-[10px] text-ink-muted">
                    Δ {kpi.delta_abs >= 0 ? "+" : ""}
                    {formatMetricValue(kpi.delta_abs, "compact_number")}
                  </p>
                </div>
              </div>
            ))}
          </div>

          <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-ink-muted">
            <span className="font-mono tabular-nums">
              {loading && <Loader2 className="me-1 inline size-3 animate-spin" aria-hidden="true" />}
              {simulationResult.row_count.toLocaleString()} rows evaluated ·{" "}
              {formatDurationMs(simulationResult.execution_ms)}
            </span>
            <select
              aria-label="Simulation chart granularity"
              value={granularity}
              onChange={(e) => {
                const nextG = e.target.value as SimulationGranularity;
                setGranularity(nextG);
                void executeSim(deltas, nextG);
              }}
              className="rounded-[4px] border border-line bg-raised px-2 py-0.5 font-mono text-[10px] capitalize text-ink"
            >
              <option value="day">day</option>
              <option value="week">week</option>
              <option value="month">month</option>
              <option value="quarter">quarter</option>
            </select>
          </div>

          {shellSpec && chartOption && (
            <EChartsCanvas spec={shellSpec} optionOverride={chartOption} height={300} />
          )}
        </>
      )}
    </section>
  );
}
