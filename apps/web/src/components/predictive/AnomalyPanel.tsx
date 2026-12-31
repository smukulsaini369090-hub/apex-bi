"use client";

import type { AnomalyDetector, SimulationGranularity } from "@apex-bi/contracts";
import { AlertTriangle, FileCode2, Loader2, ShieldAlert } from "lucide-react";
import { useMemo, useState } from "react";
import { toast } from "sonner";
import { EChartsCanvas } from "@/components/charts/EChartsCanvas";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Slider } from "@/components/ui/slider";
import {
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from "@/components/ui/tooltip";
import { ApiClientError, detectAnomalies, getAnomalyRootCause } from "@/lib/api/client";
import { formatDurationMs, formatMetricValue } from "@/lib/format";
import { UX_COPY } from "@/lib/uxCopy";
import { useWorkspaceStore } from "@/store/workspaceStore";

function severityClass(sev: string): string {
  if (sev === "critical" || sev === "high") {
    return "border-transparent bg-danger-subtle text-danger-fg";
  }
  if (sev === "medium") {
    return "border-transparent bg-warning-subtle text-warning-fg";
  }
  return "border-line bg-raised text-ink-secondary";
}

export function AnomalyPanel() {
  const workspaceId = useWorkspaceStore((s) => s.activeWorkspaceId);
  const profile = useWorkspaceStore((s) => s.profileCleaned);
  const activeFilters = useWorkspaceStore((s) => s.activeFilters);
  const anomaliesResult = useWorkspaceStore((s) => s.anomaliesResult);
  const anomalyRootCause = useWorkspaceStore((s) => s.anomalyRootCause);
  const setAnomaliesResult = useWorkspaceStore((s) => s.setAnomaliesResult);
  const setAnomalyRootCause = useWorkspaceStore((s) => s.setAnomalyRootCause);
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
  const [detector, setDetector] = useState<AnomalyDetector>("modified_zscore");
  const [granularity, setGranularity] = useState<SimulationGranularity>("month");
  const [zThreshold, setZThreshold] = useState(3.5);
  const [contamination, setContamination] = useState(0.02);
  const [loading, setLoading] = useState(false);
  const [rcLoadingTs, setRcLoadingTs] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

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

  const handleDetect = async () => {
    if (!workspaceId || !effectiveMetric) {
      return;
    }
    setLoading(true);
    setError(null);
    setAnomalyRootCause(null);
    try {
      const res = await detectAnomalies(workspaceId, {
        metric_column: effectiveMetric,
        detector,
        time_column: effectiveTime || null,
        granularity,
        z_threshold: zThreshold,
        contamination,
        active_filters: activeFilters,
      });
      setAnomaliesResult(res);
    } catch (err) {
      const msg = err instanceof ApiClientError ? err.message : "Anomaly scan failed.";
      setError(msg);
      toast.error(msg);
    } finally {
      setLoading(false);
    }
  };

  const handleAttribute = async (ts: string) => {
    if (!workspaceId || !effectiveMetric || !effectiveTime) {
      return;
    }
    setRcLoadingTs(ts);
    setError(null);
    try {
      const rc = await getAnomalyRootCause(workspaceId, {
        metric_column: effectiveMetric,
        time_column: effectiveTime,
        granularity,
        anomaly_timestamp: ts,
        active_filters: activeFilters,
      });
      setAnomalyRootCause(rc);
    } catch (err) {
      const msg = err instanceof ApiClientError ? err.message : "Root-cause breakdown failed.";
      setError(msg);
      toast.error(msg);
    } finally {
      setRcLoadingTs(null);
    }
  };

  return (
    <section className="flex flex-col gap-5 rounded-[var(--c-card-radius)] border border-line bg-surface p-5 shadow-[var(--s-shadow-card)]">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 className="flex items-center gap-2 text-sm font-semibold text-ink">
            <AlertTriangle className="size-4 text-warning-fg" aria-hidden="true" />
            <span>Anomaly Alerts</span>
          </h2>
          <p className="mt-0.5 text-xs text-ink-muted">
            Find unusual spikes or drops automatically and click any alert to see what caused it.
          </p>
        </div>

        {anomaliesResult && (
          <Tooltip>
            <TooltipTrigger asChild>
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() =>
                  setLineageTarget({
                    title: `Anomalies: ${anomaliesResult.metric_column}`,
                    lineage: anomaliesResult.lineage,
                    sql: anomaliesResult.lineage.code,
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
        )}
      </div>

      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
        <label className="flex flex-col gap-1 text-[11px] font-medium text-ink-secondary">
          <span>Detection method</span>
          <select
            value={detector}
            onChange={(e) => setDetector(e.target.value as AnomalyDetector)}
            className="min-h-[34px] rounded-[var(--c-control-radius)] border border-line bg-raised px-2.5 text-xs text-ink focus:border-accent focus:outline-none"
          >
            <option value="modified_zscore">Spikes over time (MAD)</option>
            <option value="isolation_forest">Unusual rows (Isolation Forest)</option>
          </select>
        </label>

        <label className="flex flex-col gap-1 text-[11px] font-medium text-ink-secondary">
          <span>Metric</span>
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
            disabled={detector === "isolation_forest"}
            onChange={(e) => setTimeCol(e.target.value)}
            className="min-h-[34px] rounded-[var(--c-control-radius)] border border-line bg-raised px-2.5 text-xs text-ink disabled:opacity-45 focus:border-accent focus:outline-none"
          >
            {timeCols.length === 0 ? <option value="">None</option> : null}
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
            disabled={detector === "isolation_forest"}
            onChange={(e) => setGranularity(e.target.value as SimulationGranularity)}
            className="min-h-[34px] rounded-[var(--c-control-radius)] border border-line bg-raised px-2.5 text-xs capitalize text-ink disabled:opacity-45 focus:border-accent focus:outline-none"
          >
            <option value="day">day</option>
            <option value="week">week</option>
            <option value="month">month</option>
            <option value="quarter">quarter</option>
          </select>
        </label>

        {detector === "modified_zscore" ? (
          <div className="flex flex-col justify-between gap-2 text-[11px] font-medium text-ink-secondary">
            <div className="flex items-center justify-between">
              <span>Sensitivity</span>
              <span className="font-mono text-ink tabular-nums">{zThreshold.toFixed(1)}</span>
            </div>
            <Slider
              aria-label="Anomaly sensitivity threshold"
              min={2}
              max={6}
              step={0.1}
              value={[zThreshold]}
              onValueChange={(vals) => {
                if (vals[0] !== undefined) {
                  setZThreshold(vals[0]);
                }
              }}
              className="py-1.5"
            />
          </div>
        ) : (
          <div className="flex flex-col justify-between gap-2 text-[11px] font-medium text-ink-secondary">
            <div className="flex items-center justify-between">
              <span>Expected share</span>
              <span className="font-mono text-ink tabular-nums">
                {(contamination * 100).toFixed(1)}%
              </span>
            </div>
            <Slider
              aria-label="Expected anomaly share percentage"
              min={0.01}
              max={0.1}
              step={0.01}
              value={[contamination]}
              onValueChange={(vals) => {
                if (vals[0] !== undefined) {
                  setContamination(vals[0]);
                }
              }}
              className="py-1.5"
            />
          </div>
        )}
      </div>

      <div className="flex justify-end">
        <Button
          type="button"
          size="sm"
          disabled={loading || !effectiveMetric || (detector === "modified_zscore" && !effectiveTime)}
          onClick={() => void handleDetect()}
          className="h-8 gap-1.5 bg-accent px-4 text-xs font-medium text-on-accent hover:opacity-90"
        >
          {loading && <Loader2 className="size-3.5 animate-spin" aria-hidden="true" />}
          <span>Scan Anomalies</span>
        </Button>
      </div>

      {error && (
        <div
          role="alert"
          className="rounded-[var(--c-badge-radius)] border border-danger bg-danger-subtle px-3 py-2 text-xs text-danger-fg"
        >
          {error}
        </div>
      )}

      {anomaliesResult && (
        <div className="flex flex-col gap-3">
          <p className="text-xs text-ink-muted tabular-nums">
            {anomaliesResult.anomalies.length} alert(s) found ·{" "}
            {anomaliesResult.lineage.rows_scanned.toLocaleString()} rows checked ·{" "}
            {formatDurationMs(anomaliesResult.lineage.execution_ms)}
          </p>

          {anomaliesResult.anomalies.length === 0 ? (
            <p className="rounded-[var(--c-control-radius)] border border-dashed border-line-strong px-4 py-6 text-center text-xs text-ink-muted">
              No unusual spikes or drops exceeded sensitivity {anomaliesResult.threshold}. Try
              lowering the slider or switching to daily steps.
            </p>
          ) : (
            <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
              {anomaliesResult.anomalies.slice(0, 9).map((a) => (
                <article
                  key={a.anomaly_id}
                  className="flex flex-col justify-between gap-3 rounded-[var(--c-control-radius)] border border-line bg-raised p-4"
                >
                  <div className="flex items-start justify-between gap-2">
                    <div className="min-w-0">
                      <p className="truncate font-mono text-xs font-medium text-ink">
                        {a.timestamp ?? a.dimension_label ?? a.anomaly_id}
                      </p>
                      <p className="text-[11px] capitalize text-ink-muted">
                        {a.direction.replaceAll("_", " ")}
                      </p>
                    </div>
                    <Badge
                      variant="outline"
                      className={`shrink-0 rounded-[var(--c-badge-radius)] px-1.5 py-0.5 text-[10px] font-medium capitalize ${severityClass(a.severity)}`}
                    >
                      {a.severity}
                    </Badge>
                  </div>

                  <div className="grid grid-cols-2 gap-3 border-t border-line pt-2.5 text-[11px] tabular-nums">
                    <div>
                      <span className="block text-[10px] text-ink-muted">Actual value</span>
                      <span className="font-mono font-semibold text-ink">
                        {formatMetricValue(a.observed_value, "compact_number")}
                      </span>
                    </div>
                    <div>
                      <span className="block text-[10px] text-ink-muted">Typical value</span>
                      <span className="font-mono text-ink-secondary">
                        {formatMetricValue(a.expected_value, "compact_number")}
                      </span>
                    </div>
                  </div>

                  {a.timestamp && effectiveTime && (
                    <Button
                      type="button"
                      variant="outline"
                      size="sm"
                      disabled={rcLoadingTs === a.timestamp}
                      onClick={() => void handleAttribute(a.timestamp!)}
                      className="h-8 gap-1.5 border-line bg-surface text-[11px] font-medium text-accent-fg"
                    >
                      {rcLoadingTs === a.timestamp ? (
                        <Loader2 className="size-3 animate-spin" aria-hidden="true" />
                      ) : (
                        <ShieldAlert className="size-3" aria-hidden="true" />
                      )}
                      <span>Explain why this happened</span>
                    </Button>
                  )}
                </article>
              ))}
            </div>
          )}
        </div>
      )}

      {anomalyRootCause && (
        <div className="mt-2 flex flex-col gap-3 rounded-[var(--c-control-radius)] border border-line-strong bg-raised p-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h3 className="text-xs font-semibold text-ink">
                Why it changed: {anomalyRootCause.baseline_label} →{" "}
                {anomalyRootCause.current_label}
              </h3>
              <p className="font-mono text-[11px] text-ink-muted tabular-nums">
                Total change {anomalyRootCause.total_delta >= 0 ? "+" : ""}
                {formatMetricValue(anomalyRootCause.total_delta, "compact_number")} by{" "}
                {anomalyRootCause.dimension}
              </p>
            </div>
            <button
              type="button"
              onClick={() =>
                setLineageTarget({
                  title: anomalyRootCause.waterfall_chart.title,
                  lineage: anomalyRootCause.lineage,
                  sql: anomalyRootCause.lineage.code,
                })
              }
              className="text-xs font-medium text-accent-fg hover:underline"
            >
              {UX_COPY.badges.verifyMath.label}
            </button>
          </div>
          <EChartsCanvas spec={anomalyRootCause.waterfall_chart} height={240} />
          <div className="overflow-x-auto">
            <table className="w-full text-left font-mono text-[11px] tabular-nums">
              <thead>
                <tr className="border-b border-line text-[10px] uppercase text-ink-muted">
                  <th className="py-1.5 pe-3">Segment</th>
                  <th className="py-1.5 pe-3 text-end">Previous</th>
                  <th className="py-1.5 pe-3 text-end">Alert Period</th>
                  <th className="py-1.5 pe-3 text-end">Change</th>
                  <th className="py-1.5 text-end">Share</th>
                </tr>
              </thead>
              <tbody>
                {anomalyRootCause.drivers.map((d) => (
                  <tr key={d.segment} className="border-b border-line/60 last:border-0">
                    <td className="py-1.5 pe-3 text-ink">{d.segment}</td>
                    <td className="py-1.5 pe-3 text-end text-ink-secondary">
                      {formatMetricValue(d.baseline_value, "compact_number")}
                    </td>
                    <td className="py-1.5 pe-3 text-end text-ink">
                      {formatMetricValue(d.current_value, "compact_number")}
                    </td>
                    <td
                      className={
                        d.delta_abs >= 0
                          ? "py-1.5 pe-3 text-end text-success-fg"
                          : "py-1.5 pe-3 text-end text-danger-fg"
                      }
                    >
                      {d.delta_abs >= 0 ? "+" : ""}
                      {formatMetricValue(d.delta_abs, "compact_number")}
                    </td>
                    <td className="py-1.5 text-end text-ink-muted">
                      {d.contribution_pct.toFixed(1)}%
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </section>
  );
}
