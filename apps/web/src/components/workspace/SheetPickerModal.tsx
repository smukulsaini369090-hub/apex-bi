"use client";

import { AlertCircle, Check, Layers, Loader2 } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { ApiClientError, selectWorkspaceSheets } from "@/lib/api/client";
import { UX_COPY } from "@/lib/uxCopy";
import { useWorkspaceStore } from "@/store/workspaceStore";

export function SheetPickerModal() {
  const open = useWorkspaceStore((s) => s.sheetPickerOpen);
  const workspaceId = useWorkspaceStore((s) => s.activeWorkspaceId);
  const availableSheets = useWorkspaceStore((s) => s.availableSheets);
  const selectedSheet = useWorkspaceStore((s) => s.selectedSheet);
  const setSheetPickerOpen = useWorkspaceStore((s) => s.setSheetPickerOpen);
  const hydrateFromUpload = useWorkspaceStore((s) => s.hydrateFromUpload);

  if (!workspaceId || availableSheets.length <= 1) {
    return null;
  }

  return (
    <Dialog open={open} onOpenChange={(next) => setSheetPickerOpen(next)}>
      <SheetPickerBody
        key={`${workspaceId}-${open ? "open" : "closed"}`}
        workspaceId={workspaceId}
        availableSheets={availableSheets}
        selectedSheet={selectedSheet}
        setSheetPickerOpen={setSheetPickerOpen}
        hydrateFromUpload={hydrateFromUpload}
      />
    </Dialog>
  );
}

interface SheetPickerBodyProps {
  workspaceId: string;
  availableSheets: string[];
  selectedSheet: string | null;
  setSheetPickerOpen: (open: boolean) => void;
  hydrateFromUpload: ReturnType<typeof useWorkspaceStore.getState>["hydrateFromUpload"];
}

function SheetPickerBody({
  workspaceId,
  availableSheets,
  selectedSheet,
  setSheetPickerOpen,
  hydrateFromUpload,
}: SheetPickerBodyProps) {
  const [mode, setMode] = useState<"single" | "merge">("single");
  const [singleChoice, setSingleChoice] = useState<string>(
    selectedSheet ?? availableSheets[0] ?? "",
  );
  const [multiChoice, setMultiChoice] = useState<string[]>(availableSheets);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const effectiveSingle = availableSheets.includes(singleChoice)
    ? singleChoice
    : selectedSheet && availableSheets.includes(selectedSheet)
      ? selectedSheet
      : (availableSheets[0] ?? "");

  const toggleMulti = (sheet: string) => {
    setMultiChoice((prev) =>
      prev.includes(sheet) ? prev.filter((s) => s !== sheet) : [...prev, sheet],
    );
  };

  const handleApply = async () => {
    setError(null);
    if (mode === "merge" && multiChoice.length < 2) {
      setError("Select at least 2 sheets to combine.");
      return;
    }

    setSubmitting(true);
    try {
      const updated = await selectWorkspaceSheets(
        workspaceId,
        mode === "merge"
          ? { sheet_names: multiChoice, merge_sheets: true }
          : { sheet_name: effectiveSingle, merge_sheets: false },
      );
      hydrateFromUpload(updated, false);
      setSheetPickerOpen(false);
      toast.success(
        mode === "merge"
          ? `Combined ${multiChoice.length} sheets`
          : `Loaded sheet "${effectiveSingle}"`,
      );
    } catch (err) {
      setError(
        err instanceof ApiClientError
          ? err.message
          : "Unable to switch Excel sheets. Try again.",
      );
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <DialogContent className="border-line-strong bg-overlay text-ink sm:max-w-md">
      <DialogHeader>
        <DialogTitle className="flex items-center gap-2 text-base font-semibold text-ink">
          <Layers className="size-4 text-accent-fg" aria-hidden="true" />
          <span>{UX_COPY.sheetPicker.title}</span>
        </DialogTitle>
        <DialogDescription className="text-xs text-ink-muted">
          {UX_COPY.sheetPicker.subtitle}
        </DialogDescription>
      </DialogHeader>

      <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
        <button
          type="button"
          onClick={() => {
            setMode("single");
            setError(null);
          }}
          className={
            mode === "single"
              ? "flex flex-col items-start gap-1 rounded-[var(--c-control-radius)] border border-accent bg-accent-subtle px-3 py-2.5 text-left"
              : "flex flex-col items-start gap-1 rounded-[var(--c-control-radius)] border border-line bg-surface px-3 py-2.5 text-left hover:bg-hover"
          }
        >
          <span className="text-xs font-medium text-ink">
            {UX_COPY.sheetPicker.singleLabel}
          </span>
          <span
            className={
              mode === "single"
                ? "text-[11px] leading-snug text-ink-secondary"
                : "text-[11px] leading-snug text-ink-muted"
            }
          >
            {UX_COPY.sheetPicker.singleHint}
          </span>
        </button>
        <button
          type="button"
          onClick={() => {
            setMode("merge");
            setError(null);
            if (multiChoice.length === 0) {
              setMultiChoice(availableSheets);
            }
          }}
          className={
            mode === "merge"
              ? "flex flex-col items-start gap-1 rounded-[var(--c-control-radius)] border border-accent bg-accent-subtle px-3 py-2.5 text-left"
              : "flex flex-col items-start gap-1 rounded-[var(--c-control-radius)] border border-line bg-surface px-3 py-2.5 text-left hover:bg-hover"
          }
        >
          <span className="text-xs font-medium text-ink">
            {UX_COPY.sheetPicker.mergeLabel}
          </span>
          <span
            className={
              mode === "merge"
                ? "text-[11px] leading-snug text-ink-secondary"
                : "text-[11px] leading-snug text-ink-muted"
            }
          >
            {UX_COPY.sheetPicker.mergeHint}
          </span>
        </button>
      </div>

      <ul className="flex max-h-56 flex-col gap-1.5 overflow-y-auto overscroll-contain py-1">
        {availableSheets.map((sheet) => {
          const active =
            mode === "single" ? effectiveSingle === sheet : multiChoice.includes(sheet);
          return (
            <li key={sheet}>
              <button
                type="button"
                onClick={() =>
                  mode === "single" ? setSingleChoice(sheet) : toggleMulti(sheet)
                }
                className={
                  active
                    ? "flex w-full items-center justify-between rounded-[var(--c-badge-radius)] border border-accent bg-accent-subtle px-3 py-2 text-left text-xs font-medium text-ink"
                    : "flex w-full items-center justify-between rounded-[var(--c-badge-radius)] border border-line bg-surface px-3 py-2 text-left text-xs text-ink-secondary hover:bg-hover"
                }
              >
                <span className="truncate font-mono">{sheet}</span>
                {active && <Check className="size-3.5 shrink-0 text-accent-fg" aria-hidden="true" />}
              </button>
            </li>
          );
        })}
      </ul>

      {error && (
        <div
          role="alert"
          className="flex items-center gap-2 rounded-[var(--c-badge-radius)] bg-danger-subtle px-3 py-2 text-xs text-danger-fg"
        >
          <AlertCircle className="size-4 shrink-0" aria-hidden="true" />
          <span>{error}</span>
        </div>
      )}

      <DialogFooter className="border-t border-line pt-3">
        <Button
          type="button"
          variant="outline"
          size="sm"
          onClick={() => setSheetPickerOpen(false)}
        >
          Cancel
        </Button>
        <Button
          type="button"
          size="sm"
          disabled={submitting}
          onClick={() => void handleApply()}
          className="gap-1.5 bg-accent text-on-accent hover:opacity-90"
        >
          {submitting && <Loader2 className="size-3.5 animate-spin" aria-hidden="true" />}
          <span>{mode === "merge" ? "Combine & Analyze" : "Load Sheet"}</span>
        </Button>
      </DialogFooter>
    </DialogContent>
  );
}
