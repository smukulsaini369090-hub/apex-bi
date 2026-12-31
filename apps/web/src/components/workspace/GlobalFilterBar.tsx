"use client";

import type { GlobalFilter } from "@apex-bi/contracts";
import { Filter, Loader2, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import {
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from "@/components/ui/tooltip";
import { formatDurationMs } from "@/lib/format";
import { useWorkspaceStore } from "@/store/workspaceStore";

function formatFilterLabel(flt: GlobalFilter): string {
  const vals = flt.values.map((v) => String(v ?? "null"));
  switch (flt.operator) {
    case "eq":
      return `${flt.column} = "${vals[0] ?? ""}"`;
    case "neq":
      return `${flt.column} ≠ "${vals[0] ?? ""}"`;
    case "between":
      return `${flt.column}: ${vals[0] ?? ""} → ${vals[1] ?? ""}`;
    case "in":
      return `${flt.column} ∈ (${vals.join(", ")})`;
    case "not_in":
      return `${flt.column} ∉ (${vals.join(", ")})`;
    case "gte":
      return `${flt.column} ≥ ${vals[0] ?? ""}`;
    case "lte":
      return `${flt.column} ≤ ${vals[0] ?? ""}`;
    case "gt":
      return `${flt.column} > ${vals[0] ?? ""}`;
    case "lt":
      return `${flt.column} < ${vals[0] ?? ""}`;
    case "contains":
      return `${flt.column} ~ "${vals[0] ?? ""}"`;
  }
}

interface GlobalFilterBarProps {
  onRemoveFilter: (column: string) => void;
  onClearAll: () => void;
}

export function GlobalFilterBar({ onRemoveFilter, onClearAll }: GlobalFilterBarProps) {
  const activeFilters = useWorkspaceStore((s) => s.activeFilters);
  const timeGranularity = useWorkspaceStore((s) => s.timeGranularity);
  const isFiltering = useWorkspaceStore((s) => s.isFiltering);
  const filterError = useWorkspaceStore((s) => s.filterError);
  const filterStats = useWorkspaceStore((s) => s.filterStats);

  if (activeFilters.length === 0 && !timeGranularity && !isFiltering && !filterError) {
    return null;
  }

  return (
    <section
      aria-label="Global cross-filters"
      className="flex flex-wrap items-center justify-between gap-2 rounded-[var(--c-card-radius)] border border-line bg-surface px-4 py-2.5 shadow-[var(--s-shadow-card)]"
    >
      <div className="flex flex-wrap items-center gap-2">
        <span className="inline-flex items-center gap-1.5 text-xs font-medium text-ink-secondary">
          {isFiltering ? (
            <Loader2 className="size-3.5 animate-spin text-accent-fg" aria-hidden="true" />
          ) : (
            <Filter className="size-3.5 text-accent-fg" aria-hidden="true" />
          )}
          Active filters
        </span>

        {activeFilters.map((flt) => (
          <span
            key={flt.column}
            className="inline-flex items-center gap-1.5 rounded-[var(--c-badge-radius)] border border-accent bg-accent-subtle px-2.5 py-0.5 font-mono text-[11px] text-ink"
          >
            <span>{formatFilterLabel(flt)}</span>
            <Tooltip>
              <TooltipTrigger asChild>
                <button
                  type="button"
                  onClick={() => onRemoveFilter(flt.column)}
                  aria-label={`Remove filter ${flt.column}`}
                  className="rounded-[2px] p-0.5 text-ink-muted hover:bg-hover hover:text-ink"
                >
                  <X className="size-3" aria-hidden="true" />
                </button>
              </TooltipTrigger>
              <TooltipContent>Remove this filter and recalculate all charts.</TooltipContent>
            </Tooltip>
          </span>
        ))}

        {timeGranularity && (
          <span className="rounded-[var(--c-badge-radius)] border border-line bg-raised px-2 py-0.5 text-[11px] capitalize text-ink-secondary">
            Grouped by {timeGranularity}
          </span>
        )}

        {filterError && (
          <span role="alert" className="text-xs text-danger-fg">
            {filterError}
          </span>
        )}
      </div>

      <div className="flex items-center gap-3">
        {filterStats && (
          <Tooltip>
            <TooltipTrigger asChild>
              <span className="cursor-default text-xs text-ink-muted tabular-nums">
                Showing {filterStats.matchedRows.toLocaleString()} of{" "}
                {filterStats.totalRows.toLocaleString()} rows
              </span>
            </TooltipTrigger>
            <TooltipContent>
              Recalculated in DuckDB in {formatDurationMs(filterStats.executionMs)}.
            </TooltipContent>
          </Tooltip>
        )}
        <Button
          type="button"
          variant="outline"
          size="sm"
          onClick={onClearAll}
          className="h-7 border-line bg-raised px-2.5 text-xs font-medium text-ink-secondary hover:text-ink"
        >
          Clear all filters
        </Button>
      </div>
    </section>
  );
}
