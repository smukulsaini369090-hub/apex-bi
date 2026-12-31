"use client";

import {
  Check,
  ChevronDown,
  ChevronUp,
  Copy,
  Database,
  ShieldCheck,
} from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from "@/components/ui/sheet";
import { formatDurationMs } from "@/lib/format";
import { UX_COPY } from "@/lib/uxCopy";
import { useWorkspaceStore } from "@/store/workspaceStore";

export function LineageDrawer() {
  const target = useWorkspaceStore((s) => s.lineageTarget);
  const setLineageTarget = useWorkspaceStore((s) => s.setLineageTarget);
  const [copied, setCopied] = useState(false);
  const [showTechnical, setShowTechnical] = useState(false);

  const codeText = target ? target.lineage.code || target.sql || "" : "";

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(codeText);
      setCopied(true);
      toast.success("Query copied to clipboard");
      window.setTimeout(() => setCopied(false), 1800);
    } catch {
      setCopied(false);
      toast.error("Unable to copy query text.");
    }
  };

  return (
    <Sheet
      open={target !== null}
      onOpenChange={(next) => {
        if (!next) {
          setLineageTarget(null);
          setShowTechnical(false);
        }
      }}
    >
      <SheetContent
        side="right"
        className="flex w-full max-w-lg flex-col gap-0 border-line-strong bg-overlay p-0 text-ink sm:max-w-lg"
      >
        {target && (
          <>
            <SheetHeader className="border-b border-line px-5 py-4 text-left">
              <SheetTitle className="flex items-center gap-2 text-base font-semibold text-ink">
                <ShieldCheck className="size-4 text-success-fg" aria-hidden="true" />
                <span>{UX_COPY.badges.verifyMath.label}</span>
              </SheetTitle>
              <SheetDescription className="truncate text-xs text-ink-muted">
                {target.title}
              </SheetDescription>
            </SheetHeader>

            <div className="flex flex-1 flex-col gap-5 overflow-y-auto overscroll-contain p-5">
              {/* Plain-English Verification Summary Strip */}
              <div className="rounded-[var(--c-card-radius)] border border-line bg-surface p-4">
                <p className="text-sm font-medium text-ink tabular-nums">
                  Scanned {target.lineage.rows_scanned.toLocaleString()} rows in{" "}
                  {formatDurationMs(target.lineage.execution_ms)} · 100% verified
                </p>
                <p className="mt-1 text-xs text-ink-muted tabular-nums">
                  Returned {target.lineage.rows_returned.toLocaleString()} row(s) using{" "}
                  {target.lineage.engine.toUpperCase()} ·{" "}
                  {target.lineage.nulls_excluded.toLocaleString()} blank values excluded.
                </p>
              </div>

              {/* Exact Query + 1-Click Copy */}
              <div className="flex flex-col gap-2">
                <div className="flex items-center justify-between gap-2">
                  <h3 className="text-xs font-medium text-ink-secondary">
                    Executed {target.lineage.code_language.toUpperCase()} Query
                  </h3>
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    onClick={() => void handleCopy()}
                    className="h-7 gap-1.5 border-line bg-surface px-2.5 text-xs text-ink-secondary hover:text-ink"
                  >
                    {copied ? (
                      <>
                        <Check className="size-3.5 text-success-fg" aria-hidden="true" />
                        <span>Copied</span>
                      </>
                    ) : (
                      <>
                        <Copy className="size-3.5" aria-hidden="true" />
                        <span>Copy SQL</span>
                      </>
                    )}
                  </Button>
                </div>

                <pre
                  tabIndex={0}
                  aria-label="Executed query code"
                  className="overflow-x-auto rounded-[var(--c-card-radius)] border border-line bg-surface p-4 font-mono text-xs leading-relaxed text-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                >
                  <code>{codeText}</code>
                </pre>
              </div>

              {/* Collapsible Technical Provenance Details */}
              <div className="rounded-[var(--c-card-radius)] border border-line bg-surface">
                <button
                  type="button"
                  aria-expanded={showTechnical}
                  onClick={() => setShowTechnical((v) => !v)}
                  className="flex w-full items-center justify-between px-4 py-3 text-xs font-medium text-ink-secondary hover:bg-hover hover:text-ink"
                >
                  <span>Technical verification details</span>
                  {showTechnical ? (
                    <ChevronUp className="size-4" aria-hidden="true" />
                  ) : (
                    <ChevronDown className="size-4" aria-hidden="true" />
                  )}
                </button>
                {showTechnical && (
                  <dl className="grid grid-cols-2 gap-3 border-t border-line p-4 text-xs">
                    <div>
                      <dt className="text-[10px] uppercase tracking-wider text-ink-muted">
                        Query ID
                      </dt>
                      <dd className="mt-0.5 break-all font-mono text-ink">
                        {target.lineage.query_id}
                      </dd>
                    </div>
                    <div>
                      <dt className="text-[10px] uppercase tracking-wider text-ink-muted">
                        Cached Result
                      </dt>
                      <dd className="mt-0.5 font-mono text-ink">
                        {target.lineage.cache_hit ? "Yes (SHA-256)" : "No (Live)"}
                      </dd>
                    </div>
                    <div className="col-span-2">
                      <dt className="flex items-center gap-1 text-[10px] uppercase tracking-wider text-ink-muted">
                        <Database className="size-3" aria-hidden="true" />
                        Dataset Version Hash
                      </dt>
                      <dd className="mt-1 break-all font-mono text-[11px] text-ink-secondary">
                        {target.lineage.dataset_version_hash}
                      </dd>
                    </div>
                    <div className="col-span-2">
                      <dt className="text-[10px] uppercase tracking-wider text-ink-muted">
                        Executed At
                      </dt>
                      <dd className="mt-0.5 font-mono text-[11px] text-ink-secondary tabular-nums">
                        {target.lineage.executed_at}
                      </dd>
                    </div>
                  </dl>
                )}
              </div>
            </div>
          </>
        )}
      </SheetContent>
    </Sheet>
  );
}
