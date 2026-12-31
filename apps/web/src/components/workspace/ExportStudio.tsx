"use client";

import {
  Download,
  FileArchive,
  FileSpreadsheet,
  FileText,
  Loader2,
  Presentation,
} from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Switch } from "@/components/ui/switch";
import {
  ApiClientError,
  downloadWorkspaceExport,
  type ExportFormat,
} from "@/lib/api/client";
import { formatBytes } from "@/lib/format";
import { useWorkspaceStore } from "@/store/workspaceStore";

export function ExportStudio() {
  const workspaceId = useWorkspaceStore((s) => s.activeWorkspaceId);
  const activeFilters = useWorkspaceStore((s) => s.activeFilters);
  const filterStats = useWorkspaceStore((s) => s.filterStats);
  const profileCleaned = useWorkspaceStore((s) => s.profileCleaned);
  const anomaliesResult = useWorkspaceStore((s) => s.anomaliesResult);

  const [filteredOnly, setFilteredOnly] = useState(true);
  const [busyFormat, setBusyFormat] = useState<ExportFormat | null>(null);

  if (!workspaceId) {
    return null;
  }

  const hasFilters = activeFilters.length > 0;
  const effectiveFilters = hasFilters && filteredOnly ? activeFilters : [];
  const rowScope =
    hasFilters && filteredOnly && filterStats
      ? `${filterStats.matchedRows.toLocaleString()} filtered rows`
      : profileCleaned
        ? `${profileCleaned.row_count.toLocaleString()} cleaned rows`
        : "Full cleaned dataset";

  const triggerExport = async (format: ExportFormat) => {
    setBusyFormat(format);
    try {
      const res = await downloadWorkspaceExport(workspaceId, format, {
        targetView: "dataset_cleaned",
        activeFilters: effectiveFilters,
        anomalies: anomaliesResult?.anomalies ?? [],
      });
      toast.success(`Downloaded ${res.filename}`, {
        description: `${formatBytes(res.bytes)} saved to your downloads folder.`,
      });
    } catch (err) {
      const msg = err instanceof ApiClientError ? err.message : "Export failed. Try again.";
      toast.error(msg);
    } finally {
      setBusyFormat(null);
    }
  };

  return (
    <section aria-label="Export reports and datasets" className="flex flex-col gap-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-xl font-semibold tracking-tight text-ink">Exports</h1>
          <p className="mt-1 text-xs text-ink-secondary">
            Share executive-ready reports or download cleaned data files directly from your local
            workspace.
          </p>
        </div>

        <div className="flex items-center gap-3 rounded-[var(--c-control-radius)] border border-line bg-surface px-4 py-2.5">
          <Switch
            id="export-filter-scope"
            checked={hasFilters ? filteredOnly : false}
            disabled={!hasFilters}
            onCheckedChange={setFilteredOnly}
          />
          <div className="flex flex-col">
            <label
              htmlFor="export-filter-scope"
              className="cursor-pointer text-xs font-medium text-ink"
            >
              {hasFilters && filteredOnly ? "Include active filters only" : "Full cleaned dataset"}
            </label>
            <span className="text-[11px] text-ink-muted tabular-nums">
              {hasFilters
                ? `Scope: ${rowScope}`
                : "No filters active — exporting all cleaned rows."}
            </span>
          </div>
        </div>
      </div>

      {/* Clean 4-Card Export Grid */}
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
        <article className="flex flex-col justify-between gap-5 rounded-[var(--c-card-radius)] border border-line bg-surface p-6 shadow-[var(--s-shadow-card)]">
          <div className="flex flex-col gap-2">
            <div className="flex items-center justify-between gap-2">
              <div className="flex size-10 items-center justify-center rounded-[var(--c-control-radius)] border border-line bg-raised">
                <FileText className="size-4 text-accent-fg" aria-hidden="true" />
              </div>
              <Badge
                variant="outline"
                className="rounded-[var(--c-badge-radius)] border-line bg-raised font-mono text-[10px] text-ink-muted"
              >
                PDF
              </Badge>
            </div>
            <h2 className="mt-1 text-sm font-semibold text-ink">Executive PDF Report</h2>
            <p className="text-xs leading-relaxed text-ink-muted">
              Board-ready summary, KPIs, charts, and verified SQL appendix.
            </p>
          </div>
          <Button
            type="button"
            disabled={busyFormat !== null}
            onClick={() => void triggerExport("pdf")}
            className="w-full gap-2 bg-accent text-xs font-medium text-on-accent hover:opacity-90"
          >
            {busyFormat === "pdf" ? (
              <Loader2 className="size-3.5 animate-spin" aria-hidden="true" />
            ) : (
              <Download className="size-3.5" aria-hidden="true" />
            )}
            <span>{busyFormat === "pdf" ? "Generating PDF…" : "Download PDF Report"}</span>
          </Button>
        </article>

        <article className="flex flex-col justify-between gap-5 rounded-[var(--c-card-radius)] border border-line bg-surface p-6 shadow-[var(--s-shadow-card)]">
          <div className="flex flex-col gap-2">
            <div className="flex items-center justify-between gap-2">
              <div className="flex size-10 items-center justify-center rounded-[var(--c-control-radius)] border border-line bg-raised">
                <Presentation className="size-4 text-accent-fg" aria-hidden="true" />
              </div>
              <Badge
                variant="outline"
                className="rounded-[var(--c-badge-radius)] border-line bg-raised font-mono text-[10px] text-ink-muted"
              >
                PPTX
              </Badge>
            </div>
            <h2 className="mt-1 text-sm font-semibold text-ink">PowerPoint Deck (.pptx)</h2>
            <p className="text-xs leading-relaxed text-ink-muted">
              16:9 presentation slides ready to share in team or leadership reviews.
            </p>
          </div>
          <Button
            type="button"
            variant="outline"
            disabled={busyFormat !== null}
            onClick={() => void triggerExport("pptx")}
            className="w-full gap-2 border-line bg-raised text-xs font-medium text-ink"
          >
            {busyFormat === "pptx" ? (
              <Loader2 className="size-3.5 animate-spin" aria-hidden="true" />
            ) : (
              <Download className="size-3.5 text-accent-fg" aria-hidden="true" />
            )}
            <span>{busyFormat === "pptx" ? "Generating deck…" : "Download PowerPoint Deck"}</span>
          </Button>
        </article>

        <article className="flex flex-col justify-between gap-5 rounded-[var(--c-card-radius)] border border-line bg-surface p-6 shadow-[var(--s-shadow-card)]">
          <div className="flex flex-col gap-2">
            <div className="flex items-center justify-between gap-2">
              <div className="flex size-10 items-center justify-center rounded-[var(--c-control-radius)] border border-line bg-raised">
                <FileSpreadsheet className="size-4 text-accent-fg" aria-hidden="true" />
              </div>
              <Badge
                variant="outline"
                className="rounded-[var(--c-badge-radius)] border-line bg-raised font-mono text-[10px] text-ink-muted"
              >
                XLSX / CSV
              </Badge>
            </div>
            <h2 className="mt-1 text-sm font-semibold text-ink">Excel / CSV Spreadsheet</h2>
            <p className="text-xs leading-relaxed text-ink-muted">
              Cleaned or filtered rows with spreadsheet formula-injection protection.
            </p>
          </div>
          <div className="grid grid-cols-2 gap-2">
            <Button
              type="button"
              variant="outline"
              disabled={busyFormat !== null}
              onClick={() => void triggerExport("xlsx")}
              className="gap-1.5 border-line bg-raised text-xs font-medium text-ink"
            >
              {busyFormat === "xlsx" ? (
                <Loader2 className="size-3.5 animate-spin" aria-hidden="true" />
              ) : (
                <Download className="size-3.5 text-accent-fg" aria-hidden="true" />
              )}
              <span>Excel (.xlsx)</span>
            </Button>
            <Button
              type="button"
              variant="outline"
              disabled={busyFormat !== null}
              onClick={() => void triggerExport("csv")}
              className="gap-1.5 border-line bg-raised text-xs font-medium text-ink"
            >
              {busyFormat === "csv" ? (
                <Loader2 className="size-3.5 animate-spin" aria-hidden="true" />
              ) : (
                <Download className="size-3.5 text-accent-fg" aria-hidden="true" />
              )}
              <span>CSV (.csv)</span>
            </Button>
          </div>
        </article>

        <article className="flex flex-col justify-between gap-5 rounded-[var(--c-card-radius)] border border-line bg-surface p-6 shadow-[var(--s-shadow-card)]">
          <div className="flex flex-col gap-2">
            <div className="flex items-center justify-between gap-2">
              <div className="flex size-10 items-center justify-center rounded-[var(--c-control-radius)] border border-line bg-raised">
                <FileArchive className="size-4 text-accent-fg" aria-hidden="true" />
              </div>
              <Badge
                variant="outline"
                className="rounded-[var(--c-badge-radius)] border-line bg-raised font-mono text-[10px] text-ink-muted"
              >
                PARQUET
              </Badge>
            </div>
            <h2 className="mt-1 text-sm font-semibold text-ink">Parquet Archive (.parquet)</h2>
            <p className="text-xs leading-relaxed text-ink-muted">
              Fast compressed columnar file for DuckDB, Polars, or Spark pipelines.
            </p>
          </div>
          <Button
            type="button"
            variant="outline"
            disabled={busyFormat !== null}
            onClick={() => void triggerExport("parquet")}
            className="w-full gap-2 border-line bg-raised text-xs font-medium text-ink"
          >
            {busyFormat === "parquet" ? (
              <Loader2 className="size-3.5 animate-spin" aria-hidden="true" />
            ) : (
              <Download className="size-3.5 text-accent-fg" aria-hidden="true" />
            )}
            <span>{busyFormat === "parquet" ? "Packaging…" : "Download Parquet"}</span>
          </Button>
        </article>
      </div>
    </section>
  );
}
