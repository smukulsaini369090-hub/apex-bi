"use client";

import type { JsonScalar, VerifiedQueryResult } from "@apex-bi/contracts";
import {
  flexRender,
  getCoreRowModel,
  useReactTable,
  type ColumnDef,
} from "@tanstack/react-table";
import { useVirtualizer } from "@tanstack/react-virtual";
import {
  ArrowDown,
  ArrowUp,
  ChevronLeft,
  ChevronRight,
  FileCode2,
  Loader2,
  Search,
} from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import {
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from "@/components/ui/tooltip";
import { ApiClientError, getWorkspaceRows } from "@/lib/api/client";
import { formatDurationMs } from "@/lib/format";
import { UX_COPY } from "@/lib/uxCopy";
import { useWorkspaceStore } from "@/store/workspaceStore";

export function DataExplorer() {
  const workspaceId = useWorkspaceStore((s) => s.activeWorkspaceId);
  const profileCleaned = useWorkspaceStore((s) => s.profileCleaned);
  const profileRaw = useWorkspaceStore((s) => s.profileRaw);
  const setLineageTarget = useWorkspaceStore((s) => s.setLineageTarget);

  const [view, setView] = useState<"cleaned" | "raw">("cleaned");
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(100);
  const [sortBy, setSortBy] = useState<string | null>(null);
  const [sortDir, setSortDir] = useState<"asc" | "desc">("asc");
  const [searchInput, setSearchInput] = useState("");
  const [debouncedSearch, setDebouncedSearch] = useState("");

  const [result, setResult] = useState<VerifiedQueryResult | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const scrollParentRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    const t = window.setTimeout(() => {
      setDebouncedSearch(searchInput);
      setPage(1);
    }, 280);
    return () => window.clearTimeout(t);
  }, [searchInput]);

  useEffect(() => {
    if (!workspaceId) {
      return;
    }
    let active = true;
    Promise.resolve()
      .then(() => {
        if (active) {
          setLoading(true);
          setError(null);
        }
        return getWorkspaceRows(workspaceId, {
          view,
          page,
          pageSize,
          sortBy,
          sortDir,
          search: debouncedSearch,
        });
      })
      .then((res) => {
        if (active) {
          setResult(res);
        }
      })
      .catch((err: unknown) => {
        if (active) {
          setError(err instanceof ApiClientError ? err.message : "Failed to load rows.");
        }
      })
      .finally(() => {
        if (active) {
          setLoading(false);
        }
      });

    return () => {
      active = false;
    };
  }, [workspaceId, view, page, pageSize, sortBy, sortDir, debouncedSearch]);

  const semanticMap = useMemo(() => {
    const map = new Map<string, string>();
    const activeProfile = view === "cleaned" ? profileCleaned : profileRaw;
    for (const col of activeProfile?.columns ?? []) {
      map.set(col.name, col.semantic_type);
    }
    return map;
  }, [profileCleaned, profileRaw, view]);

  const columns = useMemo<Array<ColumnDef<Record<string, JsonScalar>>>>(() => {
    return (result?.columns ?? []).map((col) => ({
      id: col.name,
      accessorFn: (row) => row[col.name],
      header: col.name,
      cell: (ctx) => {
        const val = ctx.getValue<JsonScalar>();
        if (val === null || val === undefined) {
          return <span className="text-ink-muted">—</span>;
        }
        if (typeof val === "boolean") {
          return (
            <span className={val ? "text-warning-fg" : "text-ink-muted"}>{String(val)}</span>
          );
        }
        return String(val);
      },
    }));
  }, [result?.columns]);

  const data = useMemo(() => result?.rows ?? [], [result?.rows]);

  // eslint-disable-next-line react-hooks/incompatible-library
  const table = useReactTable({
    data,
    columns,
    getCoreRowModel: getCoreRowModel(),
  });

  const tableRows = table.getRowModel().rows;
  const rowVirtualizer = useVirtualizer({
    count: tableRows.length,
    getScrollElement: () => scrollParentRef.current,
    estimateSize: () => 34,
    overscan: 12,
  });

  const totalMatched = Number(result?.summary_stats?.matched_rows ?? result?.row_count ?? 0);
  const totalPages = Math.max(1, Math.ceil(totalMatched / pageSize));

  if (!workspaceId) {
    return null;
  }

  return (
    <Tabs
      value={view}
      onValueChange={(next) => {
        setView(next === "raw" ? "raw" : "cleaned");
        setSortBy(null);
        setPage(1);
      }}
      className="flex flex-col gap-4 rounded-[var(--c-card-radius)] border border-line bg-surface p-5 shadow-[var(--s-shadow-card)]"
    >
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-3">
          <TabsList className="bg-raised">
            <TabsTrigger value="cleaned" className="text-xs">
              Cleaned Data
            </TabsTrigger>
            <TabsTrigger value="raw" className="text-xs">
              Original Raw Data
            </TabsTrigger>
          </TabsList>

          <div className="relative">
            <Search
              className="pointer-events-none absolute start-2.5 top-1/2 size-3.5 -translate-y-1/2 text-ink-muted"
              aria-hidden="true"
            />
            <input
              type="search"
              value={searchInput}
              onChange={(e) => setSearchInput(e.target.value)}
              aria-label="Search rows"
              placeholder="Search any column…"
              className="min-h-[36px] w-60 rounded-[var(--c-control-radius)] border border-line bg-raised pe-3 ps-8 text-xs text-ink placeholder:text-ink-muted focus:border-accent focus:outline-none"
            />
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {result?.lineage && (
            <Tooltip>
              <TooltipTrigger asChild>
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  onClick={() =>
                    setLineageTarget({
                      title: `Data Table (${view === "cleaned" ? "Cleaned" : "Original Raw"})`,
                      lineage: result.lineage,
                    })
                  }
                  className="h-8 gap-1.5 border-line bg-raised font-mono text-[11px] text-accent-fg tabular-nums"
                >
                  <FileCode2 className="size-3.5" aria-hidden="true" />
                  <span>{formatDurationMs(result.lineage.execution_ms)} · Verify SQL</span>
                </Button>
              </TooltipTrigger>
              <TooltipContent>{UX_COPY.badges.verifyMath.tooltip}</TooltipContent>
            </Tooltip>
          )}
          <select
            aria-label="Rows per page"
            value={pageSize}
            onChange={(e) => {
              setPageSize(Number(e.target.value));
              setPage(1);
            }}
            className="min-h-[32px] rounded-[var(--c-badge-radius)] border border-line bg-raised px-2 font-mono text-xs text-ink tabular-nums"
          >
            <option value={50}>50 / page</option>
            <option value={100}>100 / page</option>
            <option value={250}>250 / page</option>
            <option value={500}>500 / page</option>
          </select>
        </div>
      </div>

      <TabsContent value={view} className="mt-0 flex flex-col gap-4">
      {error && (
        <p
          role="alert"
          className="rounded-[var(--c-badge-radius)] bg-danger-subtle px-3 py-2 text-xs text-danger-fg"
        >
          {error}
        </p>
      )}

      <div
        ref={scrollParentRef}
        className="relative h-[460px] overflow-auto rounded-[var(--c-control-radius)] border border-line bg-canvas"
      >
        {loading && (
          <div className="sticky start-0 top-0 z-20 flex items-center gap-2 border-b border-line bg-surface/95 px-3 py-1.5 text-xs text-ink-muted">
            <Loader2 className="size-3.5 animate-spin text-accent-fg" aria-hidden="true" />
            <span>Loading rows…</span>
          </div>
        )}

        <table className="w-full min-w-max border-collapse text-start text-xs">
          <thead className="sticky top-0 z-10 border-b border-line bg-raised">
            {table.getHeaderGroups().map((hg) => (
              <tr key={hg.id}>
                {hg.headers.map((header) => {
                  const colId = header.column.id;
                  const sem = semanticMap.get(colId);
                  const isSorted = sortBy === colId;
                  return (
                    <th key={header.id} scope="col" className="whitespace-nowrap px-3 py-2.5 text-start">
                      <button
                        type="button"
                        onClick={() => {
                          if (sortBy === colId) {
                            setSortDir((d) => (d === "asc" ? "desc" : "asc"));
                          } else {
                            setSortBy(colId);
                            setSortDir("asc");
                          }
                          setPage(1);
                        }}
                        className="inline-flex items-center gap-1.5 font-mono text-[11px] font-medium text-ink hover:text-accent-fg"
                      >
                        <span>{colId}</span>
                        {sem && (
                          <span className="rounded-[4px] border border-line bg-surface px-1 py-0.5 text-[9px] font-normal uppercase text-ink-muted">
                            {sem.slice(0, 4)}
                          </span>
                        )}
                        {isSorted && sortDir === "asc" && (
                          <ArrowUp className="size-3 text-accent-fg" aria-hidden="true" />
                        )}
                        {isSorted && sortDir === "desc" && (
                          <ArrowDown className="size-3 text-accent-fg" aria-hidden="true" />
                        )}
                      </button>
                    </th>
                  );
                })}
              </tr>
            ))}
          </thead>
          <tbody
            style={{
              height: `${rowVirtualizer.getTotalSize()}px`,
              position: "relative",
              display: "block",
            }}
          >
            {rowVirtualizer.getVirtualItems().map((vRow) => {
              const row = tableRows[vRow.index];
              if (!row) {
                return null;
              }
              return (
                <tr
                  key={row.id}
                  style={{
                    position: "absolute",
                    top: 0,
                    left: 0,
                    transform: `translateY(${vRow.start}px)`,
                    width: "100%",
                    display: "table",
                    tableLayout: "auto",
                  }}
                  className="border-b border-line/60 hover:bg-hover"
                >
                  {row.getVisibleCells().map((cell) => (
                    <td
                      key={cell.id}
                      className="max-w-[260px] truncate whitespace-nowrap px-3 py-2 font-mono text-[11px] text-ink-secondary tabular-nums"
                    >
                      {flexRender(cell.column.columnDef.cell, cell.getContext())}
                    </td>
                  ))}
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>

      <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-ink-muted tabular-nums">
        <span>
          Showing {totalMatched.toLocaleString()} matching row(s) · Page {page} of {totalPages}
        </span>
        <div className="flex items-center gap-1.5">
          <Button
            type="button"
            variant="outline"
            size="sm"
            disabled={page <= 1 || loading}
            onClick={() => setPage((p) => Math.max(1, p - 1))}
            className="h-8 gap-1 border-line bg-raised px-2.5 text-xs text-ink-secondary hover:text-ink"
          >
            <ChevronLeft className="size-3.5" aria-hidden="true" />
            <span>Prev</span>
          </Button>
          <Button
            type="button"
            variant="outline"
            size="sm"
            disabled={page >= totalPages || loading}
            onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
            className="h-8 gap-1 border-line bg-raised px-2.5 text-xs text-ink-secondary hover:text-ink"
          >
            <span>Next</span>
            <ChevronRight className="size-3.5" aria-hidden="true" />
          </Button>
        </div>
      </div>
      </TabsContent>
    </Tabs>
  );
}
