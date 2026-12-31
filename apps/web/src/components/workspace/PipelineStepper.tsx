"use client";

import {
  AlertTriangle,
  CheckCircle2,
  Loader2,
  RefreshCw,
  ShieldCheck,
  Sparkles,
  Wrench,
} from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from "@/components/ui/tooltip";
import { useWorkspaceStore } from "@/store/workspaceStore";

const FRIENDLY_STAGE_LABELS: Record<string, string> = {
  domain_strategy: "Understanding your data",
  blueprint_planning: "Designing charts",
  verified_execution: "Running verified queries",
  executive_narration: "Checking every number",
  persistence: "Saving verified results",
};

export function PipelineStepper({ onRegenerate }: { onRegenerate: () => void }) {
  const stages = useWorkspaceStore((s) => s.pipelineStages);
  const isGenerating = useWorkspaceStore((s) => s.isGenerating);
  const generateError = useWorkspaceStore((s) => s.generateError);
  const selfHealLog = useWorkspaceStore((s) => s.selfHealLog);
  const factCheck = useWorkspaceStore((s) => s.factCheck);
  const envelope = useWorkspaceStore((s) => s.dashboardEnvelope);
  const openAiSetup = useWorkspaceStore((s) => s.openAiSetup);

  const showStepper = isGenerating || generateError !== null || selfHealLog.length > 0;
  const doneCount = stages.filter((s) => s.status === "done").length;
  const progressPct = Math.round((doneCount / Math.max(1, stages.length)) * 100);

  return (
    <div className="flex flex-col gap-3">
      {envelope?.is_stale && !isGenerating && (
        <div
          role="status"
          className="flex flex-wrap items-center justify-between gap-3 rounded-[var(--c-card-radius)] border border-line bg-warning-subtle px-4 py-3 text-xs text-warning-fg"
        >
          <div className="flex items-center gap-2">
            <AlertTriangle className="size-4 shrink-0" aria-hidden="true" />
            <span>
              Your cleaning settings changed. Rebuild to update these charts with your latest data.
            </span>
          </div>
          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={onRegenerate}
            className="no-print h-8 gap-1.5 border-line-strong bg-surface text-xs font-medium text-ink"
          >
            <RefreshCw className="size-3.5" aria-hidden="true" />
            <span>Rebuild Dashboard</span>
          </Button>
        </div>
      )}

      {showStepper && (
        <section
          aria-label="Dashboard generation progress"
          className="rounded-[var(--c-card-radius)] border border-line bg-surface p-4 shadow-[var(--s-shadow-card)]"
        >
          <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2 text-xs font-medium text-ink">
              <Sparkles className="size-3.5 text-accent-fg" aria-hidden="true" />
              <span>Building your verified dashboard…</span>
              <span className="font-mono text-[11px] text-ink-muted tabular-nums">
                {progressPct}%
              </span>
            </div>

            {factCheck && (
              <Tooltip>
                <TooltipTrigger asChild>
                  <Badge
                    variant="outline"
                    className={
                      factCheck.status === "flagged"
                        ? "gap-1 rounded-[var(--c-badge-radius)] border-transparent bg-warning-subtle px-2 py-0.5 text-[10px] font-medium text-warning-fg"
                        : "gap-1 rounded-[var(--c-badge-radius)] border-transparent bg-success-subtle px-2 py-0.5 text-[10px] font-medium text-success-fg"
                    }
                  >
                    <ShieldCheck className="size-3" aria-hidden="true" />
                    <span className="tabular-nums">
                      {factCheck.status === "flagged" ? "Review Recommended" : "Numbers Verified"} (
                      {factCheck.total_claims_checked})
                    </span>
                  </Badge>
                </TooltipTrigger>
                <TooltipContent>
                  Every figure in the written summary was checked against real DuckDB query results.
                </TooltipContent>
              </Tooltip>
            )}
          </div>

          <div className="mb-3 h-1.5 w-full overflow-hidden rounded-full bg-raised">
            <div
              className="h-full rounded-full bg-accent transition-[width] duration-300"
              style={{ width: `${Math.max(isGenerating ? 8 : 0, progressPct)}%` }}
            />
          </div>

          <ol className="grid gap-2 sm:grid-cols-5">
            {stages.map((st, idx) => {
              const label = FRIENDLY_STAGE_LABELS[st.stage] ?? st.label;
              return (
                <li
                  key={st.stage}
                  className={
                    st.status === "running"
                      ? "flex items-center gap-2 rounded-[var(--c-badge-radius)] border border-accent bg-accent-subtle px-2.5 py-2 text-xs font-medium text-ink"
                      : st.status === "done"
                        ? "flex items-center gap-2 rounded-[var(--c-badge-radius)] border border-line bg-raised px-2.5 py-2 text-xs text-ink-secondary"
                        : st.status === "error"
                          ? "flex items-center gap-2 rounded-[var(--c-badge-radius)] border border-danger bg-danger-subtle px-2.5 py-2 text-xs text-danger-fg"
                          : "flex items-center gap-2 rounded-[var(--c-badge-radius)] border border-line px-2.5 py-2 text-xs text-ink-muted"
                  }
                >
                  {st.status === "running" && (
                    <Loader2
                      className="size-3.5 shrink-0 animate-spin text-accent-fg"
                      aria-hidden="true"
                    />
                  )}
                  {st.status === "done" && (
                    <CheckCircle2
                      className="size-3.5 shrink-0 text-success-fg"
                      aria-hidden="true"
                    />
                  )}
                  {st.status === "error" && (
                    <AlertTriangle
                      className="size-3.5 shrink-0 text-danger-fg"
                      aria-hidden="true"
                    />
                  )}
                  {st.status === "pending" && (
                    <span className="font-mono text-[10px] tabular-nums">{idx + 1}</span>
                  )}
                  <span className="truncate">{label}</span>
                </li>
              );
            })}
          </ol>

          {selfHealLog.length > 0 && (
            <div className="mt-3 flex flex-wrap items-center gap-1.5 border-t border-line pt-2.5">
              <span className="inline-flex items-center gap-1 text-[11px] text-ink-muted">
                <Wrench className="size-3" aria-hidden="true" />
                Auto-repaired queries:
              </span>
              {selfHealLog.map((entry, i) => (
                <Tooltip key={`${entry.widgetId}-${entry.attempt}-${i}`}>
                  <TooltipTrigger asChild>
                    <Badge
                      variant="outline"
                      className="cursor-default rounded-[var(--c-badge-radius)] border-line bg-raised font-mono text-[10px] text-warning-fg tabular-nums"
                    >
                      {entry.widgetId} ({entry.attempt}/{entry.maxRetries})
                    </Badge>
                  </TooltipTrigger>
                  <TooltipContent className="max-w-xs">{entry.error}</TooltipContent>
                </Tooltip>
              ))}
            </div>
          )}

          {generateError && (
            <div
              role="alert"
              className="mt-3 flex flex-wrap items-center justify-between gap-2 rounded-[var(--c-badge-radius)] border border-danger bg-danger-subtle px-3 py-2 text-xs text-danger-fg"
            >
              <span className="min-w-0 flex-1 break-words">{generateError}</span>
              <div className="flex shrink-0 items-center gap-1.5">
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  onClick={onRegenerate}
                  className="h-7 gap-1 border-line-strong bg-surface px-2.5 text-[11px] text-ink hover:bg-hover"
                >
                  <RefreshCw className="size-3" aria-hidden="true" />
                  <span>Retry Build</span>
                </Button>
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  onClick={() => openAiSetup("build_dashboard")}
                  className="h-7 border-line-strong bg-surface px-2.5 text-[11px] text-ink-secondary hover:bg-hover hover:text-ink"
                >
                  Check AI Settings
                </Button>
              </div>
            </div>
          )}
        </section>
      )}
    </div>
  );
}
