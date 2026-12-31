"use client";

import {
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from "@/components/ui/tooltip";
import { UX_COPY } from "@/lib/uxCopy";
import { useWorkspaceStore } from "@/store/workspaceStore";

export function AiStatusBadge() {
  const aiStatus = useWorkspaceStore((s) => s.aiStatus);
  const openAiSetup = useWorkspaceStore((s) => s.openAiSetup);

  const isReady = Boolean(aiStatus?.ai_features_ready);
  const label = isReady ? UX_COPY.aiSetup.statusConnected : UX_COPY.aiSetup.statusOffline;
  const providerLabel =
    aiStatus?.provider === "gemini"
      ? "Google Gemini"
      : aiStatus?.provider === "openai_compat"
        ? "Local AI Router"
        : null;
  const tooltipText = isReady
    ? `${providerLabel ?? "AI"}${aiStatus?.fast_model ? ` (${aiStatus.fast_model})` : ""} connected. Click to manage keys or switch models.`
    : UX_COPY.aiSetup.statusOfflineTooltip;

  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <button
          type="button"
          onClick={() => openAiSetup(null)}
          aria-label={isReady ? "AI Ready — manage AI provider settings" : "Connect AI provider"}
          className={
            isReady
              ? "inline-flex min-h-[34px] shrink-0 items-center gap-1.5 rounded-[var(--c-control-radius)] border border-line bg-surface px-2.5 text-xs font-medium text-ink transition-colors duration-150 hover:border-line-strong hover:bg-hover"
              : "inline-flex min-h-[34px] shrink-0 items-center gap-1.5 rounded-[var(--c-control-radius)] border border-line-strong bg-raised px-2.5 text-xs font-medium text-ink-secondary transition-colors duration-150 hover:bg-hover hover:text-ink"
          }
        >
          <span
            aria-hidden="true"
            className={
              isReady
                ? "size-2 shrink-0 rounded-full bg-success-fg"
                : "size-2 shrink-0 rounded-full bg-ink-muted"
            }
          />
          <span>{label}</span>
        </button>
      </TooltipTrigger>
      <TooltipContent>{tooltipText}</TooltipContent>
    </Tooltip>
  );
}
