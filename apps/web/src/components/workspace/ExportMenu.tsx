"use client";

import {
  ChevronDown,
  Download,
  FileSpreadsheet,
  FileText,
  Loader2,
  Presentation,
} from "lucide-react";
import { useEffect, useRef, useState } from "react";
import {
  ApiClientError,
  downloadWorkspaceExport,
  type ExportFormat,
} from "@/lib/api/client";
import { useWorkspaceStore } from "@/store/workspaceStore";

const EXPORT_ITEMS: Array<{
  format: ExportFormat;
  label: string;
  desc: string;
  icon: typeof FileText;
}> = [
  { format: "pdf", label: "Executive PDF Report", desc: "Charts, KPIs & SQL lineage", icon: FileText },
  { format: "pptx", label: "PowerPoint Deck (.pptx)", desc: "16:9 boardroom slides", icon: Presentation },
  { format: "csv", label: "Cleaned Data (.csv)", desc: "Filtered, formula-safe", icon: FileSpreadsheet },
  { format: "xlsx", label: "Cleaned Excel (.xlsx)", desc: "Formula-injection guarded", icon: FileSpreadsheet },
  { format: "parquet", label: "Cleaned Parquet (.parquet)", desc: "Zstd columnar snapshot", icon: Download },
];

export function ExportMenu() {
  const workspaceId = useWorkspaceStore((s) => s.activeWorkspaceId);
  const activeFilters = useWorkspaceStore((s) => s.activeFilters);
  const anomaliesResult = useWorkspaceStore((s) => s.anomaliesResult);

  const [open, setOpen] = useState(false);
  const [busyFmt, setBusyFmt] = useState<ExportFormat | null>(null);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const menuRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (!open) {
      return;
    }
    const onOutside = (e: MouseEvent) => {
      if (menuRef.current && !menuRef.current.contains(e.target as Node)) {
        setOpen(false);
      }
    };
    window.addEventListener("mousedown", onOutside);
    return () => window.removeEventListener("mousedown", onOutside);
  }, [open]);

  if (!workspaceId) {
    return null;
  }

  const handleExport = async (fmt: ExportFormat) => {
    setBusyFmt(fmt);
    setError(null);
    setStatusMsg(null);
    try {
      const res = await downloadWorkspaceExport(workspaceId, fmt, {
        targetView: "dataset_cleaned",
        activeFilters,
        anomalies: anomaliesResult?.anomalies ?? [],
      });
      setStatusMsg(`Downloaded ${res.filename}`);
      setOpen(false);
      window.setTimeout(() => setStatusMsg(null), 4000);
    } catch (err) {
      setError(err instanceof ApiClientError ? err.message : "Export failed.");
    } finally {
      setBusyFmt(null);
    }
  };

  return (
    <div ref={menuRef} className="relative">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        disabled={busyFmt !== null}
        aria-expanded={open}
        aria-haspopup="menu"
        className="inline-flex min-h-[34px] items-center gap-1.5 rounded-[var(--c-control-radius)] border border-line bg-surface px-2.5 py-1.5 text-xs font-medium text-ink-secondary hover:bg-hover hover:text-ink disabled:opacity-50"
      >
        {busyFmt ? (
          <Loader2 className="size-3.5 animate-spin text-accent-fg" aria-hidden="true" />
        ) : (
          <Download className="size-3.5 text-accent-fg" aria-hidden="true" />
        )}
        <span>Export</span>
        <ChevronDown className="size-3" aria-hidden="true" />
      </button>

      {open && (
        <div
          role="menu"
          className="absolute end-0 top-full z-[650] mt-1.5 w-64 overflow-hidden rounded-[var(--c-card-radius)] border border-line-strong bg-overlay p-1.5 shadow-[var(--s-shadow-card)]"
        >
          {EXPORT_ITEMS.map((item) => {
            const Icon = item.icon;
            return (
              <button
                key={item.format}
                type="button"
                role="menuitem"
                disabled={busyFmt !== null}
                onClick={() => void handleExport(item.format)}
                className="flex w-full items-start gap-2.5 rounded-[var(--c-badge-radius)] px-2.5 py-2 text-left hover:bg-hover disabled:opacity-50"
              >
                <Icon className="mt-0.5 size-3.5 shrink-0 text-accent-fg" aria-hidden="true" />
                <div className="min-w-0">
                  <p className="text-xs font-medium text-ink">{item.label}</p>
                  <p className="text-[10px] text-ink-muted">{item.desc}</p>
                </div>
              </button>
            );
          })}
        </div>
      )}

      {(statusMsg || error) && (
        <div
          role={error ? "alert" : "status"}
          className={
            error
              ? "fixed bottom-4 end-4 z-[700] rounded-[var(--c-badge-radius)] border border-danger bg-danger-subtle px-3 py-2 text-xs text-danger-fg shadow-[var(--s-shadow-card)]"
              : "fixed bottom-4 end-4 z-[700] rounded-[var(--c-badge-radius)] border border-success bg-success-subtle px-3 py-2 text-xs text-success-fg shadow-[var(--s-shadow-card)]"
          }
        >
          {error ?? statusMsg}
        </div>
      )}
    </div>
  );
}
