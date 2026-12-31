"use client";

import type { KPISpec } from "@apex-bi/contracts";
import { ArrowDownRight, ArrowUpRight, FileCode2, Minus } from "lucide-react";
import {
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from "@/components/ui/tooltip";
import { formatDurationMs, formatMetricValue } from "@/lib/format";
import { UX_COPY } from "@/lib/uxCopy";
import { useWorkspaceStore } from "@/store/workspaceStore";

function MiniSparkline({ values }: { values: number[] }) {
  if (values.length < 2) {
    return null;
  }
  const min = Math.min(...values);
  const max = Math.max(...values);
  const span = max - min || 1;
  const width = 80;
  const height = 26;
  const points = values
    .map((v, idx) => {
      const x = (idx / (values.length - 1)) * width;
      const y = height - ((v - min) / span) * (height - 4) - 2;
      return `${x.toFixed(1)},${y.toFixed(1)}`;
    })
    .join(" ");

  return (
    <svg
      width={width}
      height={height}
      viewBox={`0 0 ${width} ${height}`}
      className="shrink-0 overflow-visible"
      aria-hidden="true"
    >
      <polyline
        fill="none"
        stroke="var(--s-viz-1)"
        strokeWidth="1.75"
        strokeLinecap="round"
        strokeLinejoin="round"
        points={points}
      />
    </svg>
  );
}

export function KpiCardStrip({ kpis }: { kpis: KPISpec[] }) {
  const setLineageTarget = useWorkspaceStore((s) => s.setLineageTarget);

  if (kpis.length === 0) {
    return null;
  }

  const gridCols =
    kpis.length === 1
      ? "grid-cols-1"
      : kpis.length === 2
        ? "sm:grid-cols-2"
        : kpis.length === 3
          ? "sm:grid-cols-2 lg:grid-cols-3"
          : "sm:grid-cols-2 lg:grid-cols-4";

  return (
    <section aria-label="Executive KPIs" className={`grid gap-4 ${gridCols}`}>
      {kpis.map((kpi) => {
        const direction = kpi.delta_direction ?? null;
        const isGood =
          direction === "flat" || direction === null
            ? null
            : kpi.positive_is_good
              ? direction === "up"
              : direction === "down";

        return (
          <article
            key={kpi.kpi_id}
            className="group flex h-full min-h-[144px] flex-col justify-between gap-3 rounded-[var(--c-card-radius)] border border-line bg-surface p-5 shadow-[var(--s-shadow-card)]"
          >
            <div className="flex items-start justify-between gap-2">
              <h3 className="text-xs font-medium text-ink-secondary">{kpi.title}</h3>
              {kpi.lineage && (
                <Tooltip>
                  <TooltipTrigger asChild>
                    <button
                      type="button"
                      onClick={() =>
                        kpi.lineage &&
                        setLineageTarget({
                          title: kpi.title,
                          lineage: kpi.lineage,
                          sql: kpi.sql,
                        })
                      }
                      aria-label={`Verify math for ${kpi.title}`}
                      className="no-print inline-flex size-6 shrink-0 items-center justify-center rounded-[var(--c-badge-radius)] text-ink-muted opacity-70 transition-[opacity,background-color,color] duration-150 hover:bg-hover hover:text-accent-fg group-hover:opacity-100"
                    >
                      <FileCode2 className="size-3.5" aria-hidden="true" />
                    </button>
                  </TooltipTrigger>
                  <TooltipContent>{UX_COPY.badges.verifyMath.tooltip}</TooltipContent>
                </Tooltip>
              )}
            </div>

            <div className="flex items-end justify-between gap-2">
              <p className="text-2xl font-semibold tracking-tight text-ink tabular-nums sm:text-[26px]">
                {formatMetricValue(kpi.value ?? null, kpi.value_format, {
                  currencyCode: kpi.currency_code ?? null,
                  compact:
                    kpi.value_format === "currency" || kpi.value_format === "compact_number",
                })}
              </p>
              <MiniSparkline values={kpi.sparkline ?? []} />
            </div>

            <div className="flex items-center justify-between gap-2 border-t border-line pt-2.5 text-[11px]">
              {kpi.delta_pct !== null && kpi.delta_pct !== undefined ? (
                <span
                  className={
                    isGood === true
                      ? "inline-flex items-center gap-0.5 rounded-[var(--c-badge-radius)] bg-success-subtle px-1.5 py-0.5 font-mono font-medium text-success-fg tabular-nums"
                      : isGood === false
                        ? "inline-flex items-center gap-0.5 rounded-[var(--c-badge-radius)] bg-danger-subtle px-1.5 py-0.5 font-mono font-medium text-danger-fg tabular-nums"
                        : "inline-flex items-center gap-0.5 rounded-[var(--c-badge-radius)] bg-raised px-1.5 py-0.5 font-mono text-ink-secondary tabular-nums"
                  }
                >
                  {direction === "up" && <ArrowUpRight className="size-3" aria-hidden="true" />}
                  {direction === "down" && (
                    <ArrowDownRight className="size-3" aria-hidden="true" />
                  )}
                  {direction === "flat" && <Minus className="size-3" aria-hidden="true" />}
                  {kpi.delta_pct > 0
                    ? `+${kpi.delta_pct.toFixed(2)}%`
                    : `${kpi.delta_pct.toFixed(2)}%`}
                </span>
              ) : (
                <span className="text-ink-muted">Verified</span>
              )}

              {kpi.lineage && (
                <span className="font-mono text-[10px] text-ink-muted tabular-nums">
                  {formatDurationMs(kpi.lineage.execution_ms)}
                </span>
              )}
            </div>
          </article>
        );
      })}
    </section>
  );
}
