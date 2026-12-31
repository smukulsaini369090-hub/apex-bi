"use client";

import { Database, Loader2, Pencil, Search, Trash2 } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from "@/components/ui/sheet";
import {
  ApiClientError,
  deleteWorkspace,
  renameWorkspace,
} from "@/lib/api/client";
import type { WorkspaceSummary } from "@/lib/api/schemas";
import { formatBytes } from "@/lib/format";
import { useWorkspaceStore } from "@/store/workspaceStore";

interface WorkspaceSidebarProps {
  open: boolean;
  onClose: () => void;
  onSelectWorkspace: (workspaceId: string) => void;
  onRefreshWorkspaces: () => void;
}

export function WorkspaceSidebar({
  open,
  onClose,
  onSelectWorkspace,
  onRefreshWorkspaces,
}: WorkspaceSidebarProps) {
  const workspaces = useWorkspaceStore((s) => s.workspaces);
  const activeWorkspaceId = useWorkspaceStore((s) => s.activeWorkspaceId);
  const setWorkspaces = useWorkspaceStore((s) => s.setWorkspaces);
  const clearWorkspace = useWorkspaceStore((s) => s.clearWorkspace);

  const [search, setSearch] = useState("");
  const [renameTarget, setRenameTarget] = useState<WorkspaceSummary | null>(null);
  const [draftName, setDraftName] = useState("");
  const [deleteTarget, setDeleteTarget] = useState<WorkspaceSummary | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const trimmed = search.trim().toLowerCase();
  const filtered = trimmed
    ? workspaces.filter(
        (w) =>
          w.dataset_name.toLowerCase().includes(trimmed) ||
          w.source_format.toLowerCase().includes(trimmed),
      )
    : workspaces;

  const commitRename = async () => {
    if (!renameTarget) {
      return;
    }
    const clean = draftName.trim();
    if (!clean) {
      setRenameTarget(null);
      return;
    }
    setBusyId(renameTarget.workspace_id);
    setError(null);
    try {
      const updated = await renameWorkspace(renameTarget.workspace_id, clean);
      setWorkspaces(
        workspaces.map((item) =>
          item.workspace_id === updated.workspace_id ? updated : item,
        ),
      );
      toast.success(`Renamed to "${updated.dataset_name}"`);
      setRenameTarget(null);
      onRefreshWorkspaces();
    } catch (err) {
      const msg = err instanceof ApiClientError ? err.message : "Failed to rename workspace.";
      setError(msg);
      toast.error(msg);
    } finally {
      setBusyId(null);
    }
  };

  const commitDelete = async () => {
    if (!deleteTarget) {
      return;
    }
    const targetId = deleteTarget.workspace_id;
    const targetName = deleteTarget.dataset_name;
    setBusyId(targetId);
    setError(null);
    try {
      await deleteWorkspace(targetId);
      setWorkspaces(workspaces.filter((w) => w.workspace_id !== targetId));
      setDeleteTarget(null);
      if (activeWorkspaceId === targetId) {
        clearWorkspace();
      }
      toast.success(`Deleted "${targetName}"`);
      onRefreshWorkspaces();
    } catch (err) {
      const msg = err instanceof ApiClientError ? err.message : "Failed to delete workspace.";
      setError(msg);
      toast.error(msg);
    } finally {
      setBusyId(null);
    }
  };

  return (
    <>
      <Sheet open={open} onOpenChange={(next) => !next && onClose()}>
        <SheetContent
          side="left"
          className="flex w-80 max-w-[90vw] flex-col gap-0 border-line-strong bg-overlay p-0 text-ink sm:max-w-sm"
        >
          <SheetHeader className="border-b border-line px-4 py-3.5 text-left">
            <SheetTitle className="flex items-center gap-2 text-sm font-semibold text-ink">
              <Database className="size-4 text-accent-fg" aria-hidden="true" />
              <span className="tabular-nums">Saved Datasets ({workspaces.length})</span>
            </SheetTitle>
            <SheetDescription className="text-xs text-ink-muted">
              Switch, rename, or remove local datasets stored on your computer.
            </SheetDescription>
          </SheetHeader>

          <div className="border-b border-line p-3">
            <div className="flex items-center gap-2 rounded-[var(--c-control-radius)] border border-line bg-surface px-2.5 py-1.5 focus-within:border-accent focus-within:ring-2 focus-within:ring-ring/40">
              <Search className="size-3.5 shrink-0 text-ink-muted" aria-hidden="true" />
              <input
                type="text"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Filter saved workspaces…"
                aria-label="Filter saved workspaces"
                className="w-full bg-transparent text-xs text-ink placeholder:text-ink-muted focus:outline-none"
              />
            </div>
          </div>

          {error && (
            <div
              role="alert"
              className="mx-3 mt-3 rounded-[var(--c-badge-radius)] border border-danger bg-danger-subtle px-2.5 py-1.5 text-[11px] text-danger-fg"
            >
              {error}
            </div>
          )}

          <div className="flex-1 overflow-y-auto overscroll-contain p-3">
            {filtered.length === 0 ? (
              <p className="py-10 text-center text-xs text-ink-muted">
                No matching local datasets.
              </p>
            ) : (
              <ul className="flex flex-col gap-2">
                {filtered.map((ws) => {
                  const isActive = ws.workspace_id === activeWorkspaceId;
                  return (
                    <li
                      key={ws.workspace_id}
                      className={
                        isActive
                          ? "rounded-[var(--c-control-radius)] border border-accent bg-accent-subtle/40 p-3"
                          : "rounded-[var(--c-control-radius)] border border-line bg-surface p-3"
                      }
                    >
                      <button
                        type="button"
                        onClick={() => {
                          onSelectWorkspace(ws.workspace_id);
                          onClose();
                        }}
                        className="w-full text-left"
                      >
                        <div className="flex items-start justify-between gap-2">
                          <span className="truncate text-xs font-medium text-ink">
                            {ws.dataset_name}
                          </span>
                          {ws.health_score !== null && ws.health_score !== undefined && (
                            <Badge
                              variant="outline"
                              className="shrink-0 rounded-[4px] border-line bg-success-subtle px-1.5 py-0 font-mono text-[10px] font-medium text-success-fg tabular-nums"
                            >
                              {ws.health_score.toFixed(0)}
                            </Badge>
                          )}
                        </div>
                        <p className="mt-1 font-mono text-[10px] text-ink-muted tabular-nums">
                          {ws.row_count !== null && ws.row_count !== undefined
                            ? `${ws.row_count.toLocaleString()} rows`
                            : ws.source_format.toUpperCase()}
                          {ws.column_count !== null && ws.column_count !== undefined
                            ? ` · ${ws.column_count} cols`
                            : ""}
                          {` · ${formatBytes(ws.file_size_bytes)}`}
                        </p>
                        <p className="mt-0.5 text-[10px] text-ink-muted tabular-nums">
                          {new Date(ws.updated_at).toLocaleDateString()}
                          {ws.pinned_count && ws.pinned_count > 0
                            ? ` · ${ws.pinned_count} pinned`
                            : ""}
                        </p>
                      </button>

                      <div className="mt-2 flex items-center justify-end gap-1 border-t border-line pt-1.5">
                        <Button
                          type="button"
                          variant="ghost"
                          size="icon-xs"
                          onClick={() => {
                            setDraftName(ws.dataset_name);
                            setRenameTarget(ws);
                          }}
                          aria-label={`Rename ${ws.dataset_name}`}
                          className="text-ink-muted hover:text-ink"
                        >
                          <Pencil className="size-3" aria-hidden="true" />
                        </Button>
                        <Button
                          type="button"
                          variant="ghost"
                          size="icon-xs"
                          onClick={() => setDeleteTarget(ws)}
                          aria-label={`Delete ${ws.dataset_name}`}
                          className="text-ink-muted hover:bg-danger-subtle hover:text-danger-fg"
                        >
                          <Trash2 className="size-3" aria-hidden="true" />
                        </Button>
                      </div>
                    </li>
                  );
                })}
              </ul>
            )}
          </div>
        </SheetContent>
      </Sheet>

      {/* Inline Rename Dialog */}
      <Dialog
        open={renameTarget !== null}
        onOpenChange={(next) => !next && setRenameTarget(null)}
      >
        <DialogContent className="border-line-strong bg-overlay text-ink sm:max-w-sm">
          <DialogHeader>
            <DialogTitle className="text-sm font-semibold text-ink">
              Rename Dataset
            </DialogTitle>
            <DialogDescription className="text-xs text-ink-muted">
              Update the display name shown in your sidebar and exports.
            </DialogDescription>
          </DialogHeader>
          <input
            autoFocus
            type="text"
            value={draftName}
            onChange={(e) => setDraftName(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter") {
                void commitRename();
              }
            }}
            aria-label="New workspace name"
            className="w-full rounded-[var(--c-control-radius)] border border-line-strong bg-surface px-3 py-2 text-xs text-ink focus:border-accent focus:outline-none"
          />
          <DialogFooter>
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => setRenameTarget(null)}
            >
              Cancel
            </Button>
            <Button
              type="button"
              size="sm"
              disabled={busyId !== null}
              onClick={() => void commitRename()}
              className="gap-1.5 bg-accent text-on-accent hover:opacity-90"
            >
              {busyId !== null && <Loader2 className="size-3.5 animate-spin" aria-hidden="true" />}
              <span>Save workspace name</span>
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      {/* Delete Confirmation Dialog */}
      <Dialog
        open={deleteTarget !== null}
        onOpenChange={(next) => !next && setDeleteTarget(null)}
      >
        <DialogContent className="border-line-strong bg-overlay text-ink sm:max-w-sm">
          <DialogHeader>
            <DialogTitle className="text-sm font-semibold text-ink">
              Delete Dataset?
            </DialogTitle>
            <DialogDescription className="text-xs text-ink-muted">
              This permanently removes{" "}
              <span className="font-medium text-ink">
                {deleteTarget?.dataset_name ?? "this dataset"}
              </span>{" "}
              and its local cleaned files from your computer.
            </DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => setDeleteTarget(null)}
            >
              Cancel
            </Button>
            <Button
              type="button"
              variant="destructive"
              size="sm"
              disabled={busyId !== null}
              onClick={() => void commitDelete()}
              className="gap-1.5"
            >
              {busyId !== null && <Loader2 className="size-3.5 animate-spin" aria-hidden="true" />}
              <span>Confirm</span>
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </>
  );
}
