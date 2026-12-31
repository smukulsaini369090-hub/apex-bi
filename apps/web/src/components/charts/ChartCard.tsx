"use client";

import type { AnomalyPoint, ChartSpec, GlobalFilter } from "@apex-bi/contracts";
import {
  ArrowLeft,
  ArrowRight,
  Columns2,
  Download,
  FileCode2,
  FileSpreadsheet,
  Maximize2,
  MessageSquare,
  MoreHorizontal,
  PinOff,
} from "lucide-react";
import { useRef } from "react";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import {
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from "@/components/ui/tooltip";
import type { TimeGranularityDrill } from "@/lib/api/schemas";
import {
  downloadCsvRows,
  formatDurationMs,
  sanitizeFilenameBase,
  triggerDownload,
} from "@/lib/format";
import { UX_COPY } from "@/lib/uxCopy";
import { useWorkspaceStore } from "@/store/workspaceStore";
import { EChartsCanvas, type EChartsCanvasHandle } from "./EChartsCanvas";

const DRILL_LEVELS: Array<{ id: TimeGranularityDrill; label: string }> = [
  { id: "year", label: "Y" },
  { id: "quarter", label: "Q" },
  { id: "month", label: "M" },
  { id: "day", label: "D" },
];

interface ChartCardProps {
  spec: ChartSpec;
  workspaceId: string;
  allChartIds: string[];
  colSpan: 6 | 12;
  canMovePrev: boolean;
  canMoveNext: boolean;
  isPinned?: boolean;
  anomalies?: AnomalyPoint[];
  onAnomalyClick?: (timestamp: string) => void;
  onCrossFilter?: (filter: GlobalFilter) => void;
  onDrillGranularity?: (granularity: TimeGranularityDrill) => void;
  onUnpin?: (chartId: string) => void;
}

export function ChartCard({
  spec,
  workspaceId,
  allChartIds,
  colSpan,
  canMovePrev,
  canMoveNext,
  isPinned = false,
  anomalies,
  onAnomalyClick,
  onCrossFilter,
  onDrillGranularity,
  onUnpin,
}: ChartCardProps) {
  const chartRef = useRef<EChartsCanvasHandle | null>(null);
  const setLineageTarget = useWorkspaceStore((s) => s.setLineageTarget);
  const setExpandedChart = useWorkspaceStore((s) => s.setExpandedChart);
  const openCopilotForChart = useWorkspaceStore((s) => s.openCopilotForChart);
  const activeGranularity = useWorkspaceStore((s) => s.timeGranularity);
  const moveChart = useWorkspaceStore((s) => s.moveChart);
  const toggleChartWidth = useWorkspaceStore((s) => s.toggleChartWidth);

  const filterCol =
    spec.cross_filter_column ?? (spec.x_axis.type === "category" ? spec.x_axis.field : null);
  const isTemporal = spec.x_axis.type === "time";

  const handleExportPng = () => {
    const dataUrl = chartRef.current?.getPngDataUrl();
    if (dataUrl) {
      triggerDownload(`${sanitizeFilenameBase(spec.title)}.png`, dataUrl);
    }
  };

  const handleExportCsv = () => {
    const rows = spec.data ?? [];
    if (rows.length === 0) {
      return;
    }
    downloadCsvRows(sanitizeFilenameBase(spec.title), rows);
  };

  const handleInspect = () => {
    if (!spec.lineage) {
      return;
    }
    setLineageTarget({
      title: spec.title,
      lineage: spec.lineage,
      sql: spec.sql,
    });
  };

  return (
    <article
      className={
        colSpan === 12
          ? "group flex flex-col rounded-[var(--c-card-radius)] border border-line bg-surface p-5 shadow-[var(--s-shadow-card)] lg:col-span-12"
          : "group flex flex-col rounded-[var(--c-card-radius)] border border-line bg-surface p-5 shadow-[var(--s-shadow-card)] lg:col-span-6"
      }
    >
      <div className="mb-4 flex items-start justify-between gap-3">
        <div className="min-w-0">
          <h3 className="truncate text-sm font-semibold text-ink">{spec.title}</h3>
          <p className="mt-0.5 truncate text-xs text-ink-muted">
            {spec.subtitle ??
              (filterCol
                ? `Click a bar or slice to filter by ${filterCol}.`
                : isTemporal
                  ? "Drag the slider below to zoom into a date range."
                  : `${spec.chart_type.replaceAll("_", " ")} visualization`)}
          </p>
        </div>

        {/* Max 3 quick icon actions + Overflow DropdownMenu */}
        <div className="no-print flex shrink-0 items-center gap-1">
          {spec.lineage && (
            <Tooltip>
              <TooltipTrigger asChild>
                <button
                  type="button"
                  onClick={handleInspect}
                  aria-label={`Verify math for ${spec.title}`}
                  className="inline-flex size-7 items-center justify-center rounded-[var(--c-badge-radius)] text-ink-muted transition-colors duration-150 hover:bg-hover hover:text-accent-fg"
                >
                  <FileCode2 className="size-3.5" aria-hidden="true" />
                </button>
              </TooltipTrigger>
              <TooltipContent>{UX_COPY.badges.verifyMath.label}</TooltipContent>
            </Tooltip>
          )}

          <Tooltip>
            <TooltipTrigger asChild>
              <button
                type="button"
                onClick={() =>
                  openCopilotForChart({
                    chartId: spec.chart_id,
                    title: spec.title,
                    sql: spec.sql,
                  })
                }
                aria-label={`Ask AI about ${spec.title}`}
                className="inline-flex size-7 items-center justify-center rounded-[var(--c-badge-radius)] text-ink-muted transition-colors duration-150 hover:bg-hover hover:text-accent-fg"
              >
                <MessageSquare className="size-3.5" aria-hidden="true" />
              </button>
            </TooltipTrigger>
            <TooltipContent>Ask AI about this chart</TooltipContent>
          </Tooltip>

          <Tooltip>
            <TooltipTrigger asChild>
              <button
                type="button"
                onClick={() => setExpandedChart(spec)}
                aria-label={`Expand ${spec.title}`}
                className="inline-flex size-7 items-center justify-center rounded-[var(--c-badge-radius)] text-ink-muted transition-colors duration-150 hover:bg-hover hover:text-ink"
              >
                <Maximize2 className="size-3.5" aria-hidden="true" />
              </button>
            </TooltipTrigger>
            <TooltipContent>Expand full view</TooltipContent>
          </Tooltip>

          <DropdownMenu>
            <DropdownMenuTrigger asChild>
              <button
                type="button"
                aria-label={`More actions for ${spec.title}`}
                className="inline-flex size-7 items-center justify-center rounded-[var(--c-badge-radius)] text-ink-muted transition-colors duration-150 hover:bg-hover hover:text-ink"
              >
                <MoreHorizontal className="size-4" aria-hidden="true" />
              </button>
            </DropdownMenuTrigger>
            <DropdownMenuContent
              align="end"
              className="w-48 border-line-strong bg-overlay text-ink"
            >
              <DropdownMenuItem onSelect={handleExportPng}>
                <Download className="size-3.5" aria-hidden="true" />
                <span>Download PNG</span>
              </DropdownMenuItem>
              <DropdownMenuItem
                disabled={(spec.data ?? []).length === 0}
                onSelect={handleExportCsv}
              >
                <FileSpreadsheet className="size-3.5" aria-hidden="true" />
                <span>Download CSV</span>
              </DropdownMenuItem>
              <DropdownMenuSeparator />
              <DropdownMenuItem
                onSelect={() => toggleChartWidth(workspaceId, spec.chart_id, colSpan, allChartIds)}
              >
                <Columns2 className="size-3.5" aria-hidden="true" />
                <span>{colSpan === 12 ? "Half Width" : "Wide Width"}</span>
              </DropdownMenuItem>
              <DropdownMenuItem
                disabled={!canMovePrev}
                onSelect={() => moveChart(workspaceId, spec.chart_id, "prev", allChartIds)}
              >
                <ArrowLeft className="size-3.5" aria-hidden="true" />
                <span>Move Earlier</span>
              </DropdownMenuItem>
              <DropdownMenuItem
                disabled={!canMoveNext}
                onSelect={() => moveChart(workspaceId, spec.chart_id, "next", allChartIds)}
              >
                <ArrowRight className="size-3.5" aria-hidden="true" />
                <span>Move Later</span>
              </DropdownMenuItem>
              {isPinned && onUnpin && (
                <>
                  <DropdownMenuSeparator />
                  <DropdownMenuItem
                    variant="destructive"
                    onSelect={() => onUnpin(spec.chart_id)}
                  >
                    <PinOff className="size-3.5" aria-hidden="true" />
                    <span>Remove from Overview</span>
                  </DropdownMenuItem>
                </>
              )}
            </DropdownMenuContent>
          </DropdownMenu>
        </div>
      </div>

      {isTemporal && onDrillGranularity && (
        <div className="no-print mb-2 flex items-center justify-end">
          <div className="inline-flex rounded-[var(--c-badge-radius)] border border-line bg-raised p-0.5">
            {DRILL_LEVELS.map((lvl) => (
              <Tooltip key={lvl.id}>
                <TooltipTrigger asChild>
                  <button
                    type="button"
                    onClick={() => onDrillGranularity(lvl.id)}
                    className={
                      activeGranularity === lvl.id
                        ? "rounded-[4px] bg-surface px-2 py-0.5 font-mono text-[10px] font-medium text-accent-fg"
                        : "rounded-[4px] px-2 py-0.5 font-mono text-[10px] text-ink-muted hover:text-ink"
                    }
                  >
                    {lvl.label}
                  </button>
                </TooltipTrigger>
                <TooltipContent>Group dates by {lvl.id}.</TooltipContent>
              </Tooltip>
            ))}
          </div>
        </div>
      )}

      <EChartsCanvas
        ref={chartRef}
        spec={spec}
        height={colSpan === 12 ? 320 : 270}
        {...(anomalies && anomalies.length > 0 ? { anomalies } : {})}
        {...((onCrossFilter && filterCol) || onAnomalyClick
          ? {
              onPointClick: (pt) => {
                if (pt.componentType === "markPoint" && onAnomalyClick) {
                  onAnomalyClick(pt.label);
                  return;
                }
                if (onCrossFilter && filterCol) {
                  onCrossFilter({
                    column: filterCol,
                    operator: "eq",
                    values: [pt.label],
                  });
                }
              },
            }
          : {})}
        {...(onCrossFilter && isTemporal
          ? {
              onRangeSelect: (rng) => {
                onCrossFilter({
                  column: spec.x_axis.field,
                  operator: "between",
                  values: [rng.startLabel, rng.endLabel],
                });
              },
            }
          : {})}
      />

      {spec.lineage && (
        <div className="mt-3 flex flex-wrap items-center justify-between gap-2 border-t border-line pt-2.5 text-[11px] text-ink-muted tabular-nums">
          <span>
            {spec.lineage.rows_returned.toLocaleString()} points ·{" "}
            {formatDurationMs(spec.lineage.execution_ms)}
          </span>
          <button
            type="button"
            onClick={handleInspect}
            className="font-medium text-accent-fg hover:underline"
          >
            {UX_COPY.badges.verifyMath.label}
          </button>
        </div>
      )}
    </article>
  );
}
