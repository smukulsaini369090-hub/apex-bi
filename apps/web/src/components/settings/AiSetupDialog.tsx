"use client";

import type { AISettingsStatus } from "@apex-bi/contracts";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { UX_COPY } from "@/lib/uxCopy";
import { useWorkspaceStore } from "@/store/workspaceStore";
import { AiSetupCards } from "./AiSetupCards";

interface AiSetupDialogProps {
  onConnected?: (status: AISettingsStatus, context: "build_dashboard" | "ask_ai" | null) => void;
}

export function AiSetupDialog({ onConnected }: AiSetupDialogProps) {
  const open = useWorkspaceStore((s) => s.aiSetupOpen);
  const context = useWorkspaceStore((s) => s.aiSetupContext);
  const closeAiSetup = useWorkspaceStore((s) => s.closeAiSetup);

  const description =
    context === "build_dashboard"
      ? UX_COPY.aiSetup.resumeBuildHint
      : context === "ask_ai"
        ? UX_COPY.aiSetup.resumeAskHint
        : UX_COPY.aiSetup.dialogDescription;

  return (
    <Dialog open={open} onOpenChange={(next) => !next && closeAiSetup()}>
      <DialogContent className="max-h-[90dvh] w-[calc(100%-2rem)] max-w-5xl overflow-y-auto overscroll-contain border-line-strong bg-overlay p-6 text-ink sm:max-w-5xl">
        <DialogHeader className="text-left">
          <DialogTitle className="text-lg font-semibold text-ink">
            {UX_COPY.aiSetup.dialogTitle}
          </DialogTitle>
          <DialogDescription className="text-xs text-ink-muted">
            {description}
          </DialogDescription>
        </DialogHeader>

        <AiSetupCards
          compact
          onConnected={(status) => {
            const pending = context;
            closeAiSetup();
            onConnected?.(status, pending);
          }}
          onContinueOffline={() => closeAiSetup()}
        />
      </DialogContent>
    </Dialog>
  );
}
