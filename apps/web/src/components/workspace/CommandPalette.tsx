"use client";

import {
  Activity,
  BarChart3,
  Database,
  Download,
  FileCode2,
  KeyRound,
  Layers,
  MessageSquare,
  Moon,
  TrendingUp,
} from "lucide-react";
import { useEffect } from "react";
import {
  CommandDialog,
  CommandEmpty,
  CommandGroup,
  CommandInput,
  CommandItem,
  CommandList,
  CommandSeparator,
} from "@/components/ui/command";
import { UX_COPY } from "@/lib/uxCopy";
import { useWorkspaceStore } from "@/store/workspaceStore";

interface CommandPaletteProps {
  onSelectWorkspace?: (workspaceId: string) => void;
}

export function CommandPalette({ onSelectWorkspace }: CommandPaletteProps) {
  const open = useWorkspaceStore((s) => s.commandPaletteOpen);
  const setOpen = useWorkspaceStore((s) => s.setCommandPaletteOpen);
  const setActiveTab = useWorkspaceStore((s) => s.setActiveTab);
  const setLineageTarget = useWorkspaceStore((s) => s.setLineageTarget);
  const setExpandedChart = useWorkspaceStore((s) => s.setExpandedChart);
  const setSheetPickerOpen = useWorkspaceStore((s) => s.setSheetPickerOpen);
  const setCopilotOpen = useWorkspaceStore((s) => s.setCopilotOpen);
  const openAiSetup = useWorkspaceStore((s) => s.openAiSetup);
  const availableSheets = useWorkspaceStore((s) => s.availableSheets);
  const workspaces = useWorkspaceStore((s) => s.workspaces);
  const activeWorkspaceId = useWorkspaceStore((s) => s.activeWorkspaceId);
  const kpis = useWorkspaceStore((s) => s.liveKpis);
  const charts = useWorkspaceStore((s) => s.liveCharts);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setOpen(!useWorkspaceStore.getState().commandPaletteOpen);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [setOpen]);

  const runAndClose = (action: () => void) => {
    action();
    setOpen(false);
  };

  const toggleTheme = () => {
    const current = document.documentElement.dataset.theme;
    const next = current === "light" ? "oled" : "light";
    document.documentElement.dataset.theme = next;
    try {
      window.localStorage.setItem("apex-bi-theme", next);
    } catch {
      // Ignore private mode.
    }
    window.dispatchEvent(new Event("apex-bi-theme-change"));
  };

  return (
    <CommandDialog
      open={open}
      onOpenChange={setOpen}
      title="Quick Search"
      description="Jump to any view, chart, export, dataset, or theme action."
      className="border-line-strong bg-overlay text-ink sm:max-w-lg"
    >
      <CommandInput placeholder="Search tabs, charts, Ask AI, exports, or datasets…" />
      <CommandList className="max-h-80">
        <CommandEmpty className="py-8 text-center text-xs text-ink-muted">
          No matching commands found.
        </CommandEmpty>

        <CommandGroup heading="Navigate">
          <CommandItem onSelect={() => runAndClose(() => setActiveTab("overview"))}>
            <BarChart3 className="text-accent-fg" aria-hidden="true" />
            <span>{UX_COPY.tabs.overview.label}</span>
          </CommandItem>
          <CommandItem onSelect={() => runAndClose(() => setActiveTab("data"))}>
            <Activity className="text-accent-fg" aria-hidden="true" />
            <span>{UX_COPY.tabs.data.label}</span>
          </CommandItem>
          <CommandItem onSelect={() => runAndClose(() => setActiveTab("predict"))}>
            <TrendingUp className="text-accent-fg" aria-hidden="true" />
            <span>{UX_COPY.tabs.predict.label}</span>
          </CommandItem>
          <CommandItem onSelect={() => runAndClose(() => setActiveTab("exports"))}>
            <Download className="text-accent-fg" aria-hidden="true" />
            <span>{UX_COPY.tabs.exports.label}</span>
          </CommandItem>
        </CommandGroup>

        <CommandSeparator />

        <CommandGroup heading="Ask AI">
          <CommandItem onSelect={() => runAndClose(() => setCopilotOpen(true))}>
            <MessageSquare className="text-accent-fg" aria-hidden="true" />
            <span>Open Ask AI Copilot</span>
          </CommandItem>
          {charts.map((chart) => (
            <CommandItem
              key={`chart-${chart.chart_id}`}
              onSelect={() =>
                runAndClose(() => {
                  setActiveTab("overview");
                  setExpandedChart(chart);
                })
              }
            >
              <BarChart3 className="text-ink-muted" aria-hidden="true" />
              <span className="truncate">Expand chart: {chart.title}</span>
            </CommandItem>
          ))}
        </CommandGroup>

        <CommandSeparator />

        <CommandGroup heading="Export">
          <CommandItem onSelect={() => runAndClose(() => setActiveTab("exports"))}>
            <Download className="text-accent-fg" aria-hidden="true" />
            <span>Open Exports Hub (PDF, PowerPoint, CSV, Parquet)</span>
          </CommandItem>
        </CommandGroup>

        {(workspaces.length > 0 || availableSheets.length > 1) && (
          <>
            <CommandSeparator />
            <CommandGroup heading="Switch Dataset">
              {availableSheets.length > 1 && (
                <CommandItem onSelect={() => runAndClose(() => setSheetPickerOpen(true))}>
                  <Layers className="text-accent-fg" aria-hidden="true" />
                  <span>Switch or combine Excel sheets ({availableSheets.length})</span>
                </CommandItem>
              )}
              {workspaces.slice(0, 6).map((ws) => (
                <CommandItem
                  key={ws.workspace_id}
                  onSelect={() =>
                    runAndClose(() => {
                      if (onSelectWorkspace) {
                        onSelectWorkspace(ws.workspace_id);
                      }
                    })
                  }
                >
                  <Database
                    className={
                      ws.workspace_id === activeWorkspaceId ? "text-accent-fg" : "text-ink-muted"
                    }
                    aria-hidden="true"
                  />
                  <span className="truncate">{ws.dataset_name}</span>
                </CommandItem>
              ))}
            </CommandGroup>
          </>
        )}

        {(kpis.some((k) => k.lineage) || charts.some((c) => c.lineage)) && (
          <>
            <CommandSeparator />
            <CommandGroup heading="Verify Math & SQL">
              {kpis
                .filter((k) => k.lineage)
                .map((kpi) => (
                  <CommandItem
                    key={`kpi-lin-${kpi.kpi_id}`}
                    onSelect={() =>
                      runAndClose(() => {
                        if (kpi.lineage) {
                          setLineageTarget({
                            title: kpi.title,
                            lineage: kpi.lineage,
                            sql: kpi.sql,
                          });
                        }
                      })
                    }
                  >
                    <FileCode2 className="text-ink-muted" aria-hidden="true" />
                    <span className="truncate">Inspect math: {kpi.title}</span>
                  </CommandItem>
                ))}
            </CommandGroup>
          </>
        )}

        <CommandSeparator />

        <CommandGroup heading="Appearance">
          <CommandItem onSelect={() => runAndClose(() => openAiSetup(null))}>
            <KeyRound className="text-accent-fg" aria-hidden="true" />
            <span>AI Settings &amp; API Keys</span>
          </CommandItem>
          <CommandItem onSelect={() => runAndClose(toggleTheme)}>
            <Moon className="text-accent-fg" aria-hidden="true" />
            <span>Toggle Obsidian OLED / Porcelain Light theme</span>
          </CommandItem>
        </CommandGroup>
      </CommandList>
    </CommandDialog>
  );
}
