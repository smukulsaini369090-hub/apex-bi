"use client";

import type { GlobalFilter } from "@apex-bi/contracts";
import {
  Activity,
  BarChart3,
  Database,
  Download,
  Layers,
  Loader2,
  MessageSquare,
  PanelLeftOpen,
  Pin,
  Search,
  Sparkles,
  TrendingUp,
} from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState, useSyncExternalStore } from "react";
import { toast } from "sonner";
import { ApiHealthBadge } from "@/components/ApiHealthBadge";
import { ChartCard } from "@/components/charts/ChartCard";
import { KpiCardStrip } from "@/components/charts/KpiCardStrip";
import { CopilotDrawer } from "@/components/copilot/CopilotDrawer";
import { DataExplorer } from "@/components/explorer/DataExplorer";
import { HealthStudio } from "@/components/health/HealthStudio";
import { PredictiveStudio } from "@/components/predictive/PredictiveStudio";
import { AiSetupCards } from "@/components/settings/AiSetupCards";
import { AiSetupDialog } from "@/components/settings/AiSetupDialog";
import { AiStatusBadge } from "@/components/settings/AiStatusBadge";
import { ThemeToggle } from "@/components/ThemeToggle";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from "@/components/ui/tooltip";
import {
  ApiClientError,
  filterWorkspaceDashboard,
  getAiSettingsStatus,
  getAnomalyRootCause,
  getChatHistory,
  getResolvedApiBaseUrl,
  getWorkspaceDashboard,
  getWorkspaceHealth,
  getWorkspaceProfile,
  getWorkspaceRecipe,
  listWorkspaces,
  unpinChartWidget,
} from "@/lib/api/client";
import {
  getRuntimeApiSnapshot,
  isHostedPreviewMode,
  subscribeApiConfig,
} from "@/lib/api/runtimeConfig";
import type { TimeGranularityDrill } from "@/lib/api/schemas";
import { SSEStreamError, streamDashboardGenerate } from "@/lib/api/sse";
import { formatBytes } from "@/lib/format";
import { UX_COPY } from "@/lib/uxCopy";
import { useWorkspaceStore, type WorkspaceTab } from "@/store/workspaceStore";
import { CommandPalette } from "./CommandPalette";
import { ExpandedChartModal } from "./ExpandedChartModal";
import { ExportStudio } from "./ExportStudio";
import { GlobalFilterBar } from "./GlobalFilterBar";
import { HostedPreviewBanner } from "./HostedPreviewBanner";
import { LineageDrawer } from "./LineageDrawer";
import { PipelineStepper } from "./PipelineStepper";
import { SheetPickerModal } from "./SheetPickerModal";
import { UploadDropzone } from "./UploadDropzone";
import { WorkspaceSidebar } from "./WorkspaceSidebar";

const PRIMARY_TABS: Array<{
  id: WorkspaceTab;
  label: string;
  tooltip: string;
  icon: typeof BarChart3;
}> = [
  {
    id: "overview",
    label: UX_COPY.tabs.overview.label,
    tooltip: UX_COPY.tabs.overview.tooltip,
    icon: BarChart3,
  },
  {
    id: "data",
    label: UX_COPY.tabs.data.label,
    tooltip: UX_COPY.tabs.data.tooltip,
    icon: Activity,
  },
  {
    id: "predict",
    label: UX_COPY.tabs.predict.label,
    tooltip: UX_COPY.tabs.predict.tooltip,
    icon: TrendingUp,
  },
  {
    id: "exports",
    label: UX_COPY.tabs.exports.label,
    tooltip: UX_COPY.tabs.exports.tooltip,
    icon: Download,
  },
];

export function ApexWorkspace() {
  const activeTab = useWorkspaceStore((s) => s.activeTab);
  const workspaces = useWorkspaceStore((s) => s.workspaces);
  const activeWorkspaceId = useWorkspaceStore((s) => s.activeWorkspaceId);
  const datasetName = useWorkspaceStore((s) => s.datasetName);
  const availableSheets = useWorkspaceStore((s) => s.availableSheets);
  const selectedSheet = useWorkspaceStore((s) => s.selectedSheet);
  const dashboardEnvelope = useWorkspaceStore((s) => s.dashboardEnvelope);
  const liveKpis = useWorkspaceStore((s) => s.liveKpis);
  const liveCharts = useWorkspaceStore((s) => s.liveCharts);
  const pinnedCharts = useWorkspaceStore((s) => s.pinnedCharts);
  const isGenerating = useWorkspaceStore((s) => s.isGenerating);
  const layoutsByWorkspace = useWorkspaceStore((s) => s.layoutsByWorkspace);
  const activeFilters = useWorkspaceStore((s) => s.activeFilters);
  const timeGranularity = useWorkspaceStore((s) => s.timeGranularity);
  const anomaliesResult = useWorkspaceStore((s) => s.anomaliesResult);
  const profileCleaned = useWorkspaceStore((s) => s.profileCleaned);
  const setAnomalyRootCause = useWorkspaceStore((s) => s.setAnomalyRootCause);

  const setActiveTab = useWorkspaceStore((s) => s.setActiveTab);
  const setWorkspaces = useWorkspaceStore((s) => s.setWorkspaces);
  const setActiveWorkspaceData = useWorkspaceStore((s) => s.setActiveWorkspaceData);
  const setSheetPickerOpen = useWorkspaceStore((s) => s.setSheetPickerOpen);
  const setCommandPaletteOpen = useWorkspaceStore((s) => s.setCommandPaletteOpen);
  const setCopilotOpen = useWorkspaceStore((s) => s.setCopilotOpen);
  const aiStatus = useWorkspaceStore((s) => s.aiStatus);
  const offlineBannerDismissed = useWorkspaceStore((s) => s.offlineBannerDismissed);
  const setAiStatus = useWorkspaceStore((s) => s.setAiStatus);
  const openAiSetup = useWorkspaceStore((s) => s.openAiSetup);
  const dismissOfflineBanner = useWorkspaceStore((s) => s.dismissOfflineBanner);
  const setFiltering = useWorkspaceStore((s) => s.setFiltering);
  const upsertGlobalFilter = useWorkspaceStore((s) => s.upsertGlobalFilter);
  const removeGlobalFilter = useWorkspaceStore((s) => s.removeGlobalFilter);
  const clearAllFilters = useWorkspaceStore((s) => s.clearAllFilters);
  const setTimeGranularity = useWorkspaceStore((s) => s.setTimeGranularity);
  const applyFilterResponse = useWorkspaceStore((s) => s.applyFilterResponse);
  const removePinnedChart = useWorkspaceStore((s) => s.removePinnedChart);
  const startGeneration = useWorkspaceStore((s) => s.startGeneration);
  const markStageStarted = useWorkspaceStore((s) => s.markStageStarted);
  const markStageCompleted = useWorkspaceStore((s) => s.markStageCompleted);
  const pushLiveKpi = useWorkspaceStore((s) => s.pushLiveKpi);
  const pushLiveChart = useWorkspaceStore((s) => s.pushLiveChart);
  const pushSelfHeal = useWorkspaceStore((s) => s.pushSelfHeal);
  const setFactCheck = useWorkspaceStore((s) => s.setFactCheck);
  const completeGeneration = useWorkspaceStore((s) => s.completeGeneration);
  const failGeneration = useWorkspaceStore((s) => s.failGeneration);

  const streamAbortRef = useRef<AbortController | null>(null);
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [stepZeroExpanded, setStepZeroExpanded] = useState(false);

  const runtimeSnap = useSyncExternalStore(
    subscribeApiConfig,
    getRuntimeApiSnapshot,
    () => "http://127.0.0.1:8000|live",
  );
  const hostedPreview = runtimeSnap.endsWith("|preview");

  const refreshWorkspaces = useCallback(() => {
    if (isHostedPreviewMode()) {
      return;
    }
    listWorkspaces()
      .then((items) => setWorkspaces(items))
      .catch(() => {
        // Offline backend handled gracefully by ApiHealthBadge.
      });
  }, [setWorkspaces]);

  useEffect(() => {
    if (isHostedPreviewMode()) {
      return;
    }
    let active = true;
    listWorkspaces()
      .then((items) => {
        if (active) {
          setWorkspaces(items);
        }
      })
      .catch(() => {
        // Offline backend handled gracefully by ApiHealthBadge.
      });
    getAiSettingsStatus()
      .then((status) => {
        if (active) {
          setAiStatus(status);
        }
      })
      .catch(() => {
        // Offline backend handled gracefully by ApiHealthBadge.
      });
    return () => {
      active = false;
      streamAbortRef.current?.abort();
    };
  }, [runtimeSnap, setAiStatus, setWorkspaces]);

  const handleLoadWorkspace = useCallback(
    async (workspaceId: string) => {
      const wsMeta = workspaces.find((w) => w.workspace_id === workspaceId);
      try {
        const [profileRaw, profileCleanedData, healthRaw, healthCleaned, recipe] =
          await Promise.all([
            getWorkspaceProfile(workspaceId, "raw"),
            getWorkspaceProfile(workspaceId, "cleaned"),
            getWorkspaceHealth(workspaceId, "raw"),
            getWorkspaceHealth(workspaceId, "cleaned"),
            getWorkspaceRecipe(workspaceId),
          ]);
        let envelope = null;
        if (!wsMeta || wsMeta.has_dashboard) {
          try {
            envelope = await getWorkspaceDashboard(workspaceId);
          } catch (err) {
            if (!(err instanceof ApiClientError && err.status === 404)) {
              throw err;
            }
          }
        }
        let chatTurns = undefined;
        try {
          chatTurns = await getChatHistory(workspaceId);
        } catch {
          // Non-fatal history read failure.
        }
        setActiveWorkspaceData({
          workspaceId,
          datasetName: wsMeta?.dataset_name ?? profileCleanedData.dataset_name,
          availableSheets: wsMeta?.available_sheets ?? [],
          selectedSheet: wsMeta?.selected_sheet ?? profileCleanedData.sheet_name ?? null,
          profileRaw,
          profileCleaned: profileCleanedData,
          healthRaw,
          healthCleaned,
          recipe,
          dashboardEnvelope: envelope,
          ...(chatTurns ? { chatTurns } : {}),
        });
      } catch (err) {
        const msg = err instanceof ApiClientError ? err.message : "Failed to load workspace.";
        failGeneration(msg);
        toast.error(msg);
      }
    },
    [failGeneration, setActiveWorkspaceData, workspaces],
  );

  const handleGenerateDashboard = useCallback(async (skipAiPreflight = false) => {
    if (!activeWorkspaceId) {
      return;
    }
    if (!skipAiPreflight && aiStatus && !aiStatus.ai_features_ready) {
      openAiSetup("build_dashboard");
      return;
    }
    streamAbortRef.current?.abort();
    const controller = new AbortController();
    streamAbortRef.current = controller;
    startGeneration();

    try {
      await streamDashboardGenerate({
        apiBaseUrl: getResolvedApiBaseUrl(),
        workspaceId: activeWorkspaceId,
        signal: controller.signal,
        onEvent: (evt) => {
          switch (evt.event) {
            case "stage_started":
              markStageStarted(evt.data.stage, evt.data.model);
              break;
            case "stage_completed":
              markStageCompleted(evt.data.stage);
              break;
            case "kpi_ready":
              pushLiveKpi(evt.data.kpi);
              break;
            case "chart_ready":
              pushLiveChart(evt.data.chart);
              break;
            case "self_heal_retry":
              pushSelfHeal({
                widgetId: evt.data.widget_id,
                widgetKind: evt.data.widget_kind,
                attempt: evt.data.attempt,
                maxRetries: evt.data.max_retries,
                error: evt.data.error,
              });
              break;
            case "fact_check_result":
              setFactCheck(evt.data);
              break;
            case "dashboard_complete":
              completeGeneration(evt.data);
              toast.success("Dashboard ready", {
                description: `${evt.data.dashboard.kpis.length} KPIs and ${evt.data.dashboard.charts.length} verified charts generated.`,
              });
              break;
            case "error":
              failGeneration(evt.data.message);
              toast.error(evt.data.message);
              break;
          }
        },
      });
    } catch (err) {
      if (err instanceof DOMException && err.name === "AbortError") {
        return;
      }
      if (err instanceof SSEStreamError && err.status === 503) {
        failGeneration("Connect an AI provider to build your dashboard.");
        void getAiSettingsStatus()
          .then((status) => setAiStatus(status))
          .catch(() => undefined);
        openAiSetup("build_dashboard");
        return;
      }
      const msg =
        err instanceof SSEStreamError
          ? err.message
          : "Unable to stream dashboard generation. Check your AI provider settings.";
      failGeneration(msg);
      toast.error(msg);
    }
  }, [
    activeWorkspaceId,
    aiStatus,
    completeGeneration,
    failGeneration,
    markStageCompleted,
    markStageStarted,
    openAiSetup,
    pushLiveChart,
    pushLiveKpi,
    pushSelfHeal,
    setAiStatus,
    setFactCheck,
    startGeneration,
  ]);

  const executeFilterRequest = useCallback(
    async (filters: GlobalFilter[], granularity: TimeGranularityDrill | null) => {
      if (!activeWorkspaceId) {
        return;
      }
      setFiltering(true, null);
      try {
        const res = await filterWorkspaceDashboard(activeWorkspaceId, {
          active_filters: filters,
          time_granularity: granularity,
        });
        applyFilterResponse(res);
      } catch (err) {
        setFiltering(
          false,
          err instanceof ApiClientError ? err.message : "Failed to apply cross-filters.",
        );
      }
    },
    [activeWorkspaceId, applyFilterResponse, setFiltering],
  );

  const handleCrossFilter = useCallback(
    (flt: GlobalFilter) => {
      const next = upsertGlobalFilter(flt);
      void executeFilterRequest(next, timeGranularity);
    },
    [executeFilterRequest, timeGranularity, upsertGlobalFilter],
  );

  const handleRemoveFilter = useCallback(
    (column: string) => {
      const next = removeGlobalFilter(column);
      void executeFilterRequest(next, timeGranularity);
    },
    [executeFilterRequest, removeGlobalFilter, timeGranularity],
  );

  const handleClearAllFilters = useCallback(() => {
    clearAllFilters();
    void executeFilterRequest([], null);
  }, [clearAllFilters, executeFilterRequest]);

  const handleDrillGranularity = useCallback(
    (gran: TimeGranularityDrill) => {
      setTimeGranularity(gran);
      void executeFilterRequest(activeFilters, gran);
    },
    [activeFilters, executeFilterRequest, setTimeGranularity],
  );

  const handleUnpin = useCallback(
    async (chartId: string) => {
      if (!activeWorkspaceId) {
        return;
      }
      try {
        await unpinChartWidget(activeWorkspaceId, chartId);
        removePinnedChart(chartId);
        toast.success("Chart removed from Overview");
      } catch (err) {
        const msg = err instanceof ApiClientError ? err.message : "Failed to unpin chart.";
        setFiltering(false, msg);
        toast.error(msg);
      }
    },
    [activeWorkspaceId, removePinnedChart, setFiltering],
  );

  const orderedCharts = useMemo(() => {
    if (!activeWorkspaceId) {
      return liveCharts;
    }
    const overrides = layoutsByWorkspace[activeWorkspaceId] ?? {};
    return [...liveCharts].sort((a, b) => {
      const oa = overrides[a.chart_id]?.order ?? a.layout.order;
      const ob = overrides[b.chart_id]?.order ?? b.layout.order;
      return oa - ob;
    });
  }, [activeWorkspaceId, layoutsByWorkspace, liveCharts]);

  const chartIds = useMemo(() => orderedCharts.map((c) => c.chart_id), [orderedCharts]);

  const handleAnomalyPinClick = useCallback(
    async (timestamp: string) => {
      if (!activeWorkspaceId || !anomaliesResult) {
        return;
      }
      const timeCol = profileCleaned?.primary_time_column;
      if (!timeCol) {
        return;
      }
      setActiveTab("predict");
      try {
        const rc = await getAnomalyRootCause(activeWorkspaceId, {
          metric_column: anomaliesResult.metric_column,
          time_column: timeCol,
          granularity: anomaliesResult.granularity,
          anomaly_timestamp: timestamp,
          active_filters: activeFilters,
        });
        setAnomalyRootCause(rc);
      } catch {
        // Error surfaced in Predictive panel controls if retried.
      }
    },
    [
      activeFilters,
      activeWorkspaceId,
      anomaliesResult,
      profileCleaned?.primary_time_column,
      setActiveTab,
      setAnomalyRootCause,
    ],
  );

  return (
    <div className="min-h-dvh bg-canvas text-ink">
      <header className="no-print sticky top-0 z-40 border-b border-line bg-canvas/95 backdrop-blur-sm">
        <div className="mx-auto flex max-w-[1440px] flex-wrap items-center justify-between gap-2 px-4 py-2.5 sm:px-6 xl:flex-nowrap">
          {/* Left: History + Brand + Active Dataset Pill */}
          <div className="flex min-w-0 items-center gap-2.5">
            <Tooltip>
              <TooltipTrigger asChild>
                <Button
                  type="button"
                  variant="outline"
                  size="icon-sm"
                  onClick={() => {
                    refreshWorkspaces();
                    setSidebarOpen(true);
                  }}
                  aria-label={UX_COPY.header.historyToggle.label}
                  className="border-line bg-surface text-ink-secondary hover:text-ink"
                >
                  <PanelLeftOpen className="size-4" aria-hidden="true" />
                </Button>
              </TooltipTrigger>
              <TooltipContent>{UX_COPY.header.historyToggle.tooltip}</TooltipContent>
            </Tooltip>

            <div className="flex size-8 shrink-0 items-center justify-center rounded-[var(--c-control-radius)] border border-line-strong bg-surface">
              <Layers className="size-4 text-accent-fg" aria-hidden="true" />
            </div>

            <div className="flex min-w-0 items-center gap-2">
              <span className="shrink-0 text-sm font-semibold tracking-tight text-ink">
                APEX BI
              </span>
              {datasetName && (
                <Badge
                  variant="outline"
                  className="max-w-[160px] truncate rounded-[var(--c-badge-radius)] border-line bg-raised px-2 py-0.5 text-[11px] font-normal text-ink-secondary min-[1400px]:max-w-[220px]"
                >
                  <span className="truncate">
                    {datasetName}
                    {selectedSheet ? ` · ${selectedSheet}` : ""}
                  </span>
                  {profileCleaned && (
                    <span className="ms-1.5 hidden shrink-0 font-mono text-[10px] text-ink-muted tabular-nums min-[1400px]:inline">
                      {profileCleaned.row_count.toLocaleString()} rows
                    </span>
                  )}
                </Badge>
              )}
            </div>
          </div>

          {/* Center: 4 Crystal-Clear Primary Tabs */}
          {activeWorkspaceId && (
            <nav
              aria-label="Primary workspace navigation"
              className="order-3 flex w-full shrink-0 items-center gap-1 overflow-x-auto border-t border-line pt-2 xl:order-none xl:w-auto xl:overflow-visible xl:border-t-0 xl:pt-0"
            >
              {PRIMARY_TABS.map((tab) => {
                const Icon = tab.icon;
                const active = activeTab === tab.id;
                return (
                  <Tooltip key={tab.id}>
                    <TooltipTrigger asChild>
                      <button
                        type="button"
                        aria-current={active ? "page" : undefined}
                        onClick={() => setActiveTab(tab.id)}
                        className={
                          active
                            ? "inline-flex min-h-[34px] shrink-0 whitespace-nowrap items-center gap-1.5 rounded-[var(--c-control-radius)] border border-line-strong bg-surface px-2.5 py-1.5 text-xs font-medium text-ink xl:px-3"
                            : "inline-flex min-h-[34px] shrink-0 whitespace-nowrap items-center gap-1.5 rounded-[var(--c-control-radius)] border border-transparent px-2.5 py-1.5 text-xs text-ink-muted transition-colors duration-150 hover:bg-hover hover:text-ink xl:px-3"
                        }
                      >
                        <Icon
                          className={active ? "size-3.5 text-accent-fg" : "size-3.5"}
                          aria-hidden="true"
                        />
                        <span>{tab.label}</span>
                      </button>
                    </TooltipTrigger>
                    <TooltipContent>{tab.tooltip}</TooltipContent>
                  </Tooltip>
                );
              })}
            </nav>
          )}

          {/* Right: Ctrl+K, Theme Toggle, Prominent Ask AI */}
          <div className="flex shrink-0 items-center gap-2">
            <Tooltip>
              <TooltipTrigger asChild>
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  onClick={() => setCommandPaletteOpen(true)}
                  aria-label="Open command palette"
                  className="h-[34px] gap-2 border-line bg-surface px-2.5 text-xs text-ink-muted hover:text-ink"
                >
                  <Search className="size-3.5" aria-hidden="true" />
                  <span className="hidden 2xl:inline">{UX_COPY.header.commandPalette.label}</span>
                  <kbd className="hidden rounded-[4px] border border-line bg-raised px-1 py-0.5 font-mono text-[10px] sm:inline">
                    Ctrl+K
                  </kbd>
                </Button>
              </TooltipTrigger>
              <TooltipContent>{UX_COPY.header.commandPalette.tooltip}</TooltipContent>
            </Tooltip>

            <ThemeToggle />

            <AiStatusBadge />

            {activeWorkspaceId && (
              <Tooltip>
                <TooltipTrigger asChild>
                  <Button
                    type="button"
                    size="sm"
                    onClick={() => setCopilotOpen(true)}
                    className="h-[34px] gap-1.5 bg-accent px-3 text-xs font-medium text-on-accent hover:opacity-90"
                  >
                    <MessageSquare className="size-3.5" aria-hidden="true" />
                    <span>{UX_COPY.header.askAi.label}</span>
                  </Button>
                </TooltipTrigger>
                <TooltipContent>{UX_COPY.header.askAi.tooltip}</TooltipContent>
              </Tooltip>
            )}
          </div>
        </div>

        {/* Calm Workspace Utility Strip (only when a dataset is open) */}
        {activeWorkspaceId && (
          <div className="mx-auto flex max-w-[1440px] flex-wrap items-center justify-between gap-2 border-t border-line px-4 py-1.5 sm:px-6">
            <div className="flex flex-wrap items-center gap-2">
              {availableSheets.length > 1 && (
                <Tooltip>
                  <TooltipTrigger asChild>
                    <Button
                      type="button"
                      variant="outline"
                      size="sm"
                      onClick={() => setSheetPickerOpen(true)}
                      className="h-8 gap-1.5 border-line bg-surface text-xs text-ink-secondary hover:text-ink"
                    >
                      <Layers className="size-3.5 text-accent-fg" aria-hidden="true" />
                      <span>Sheets ({availableSheets.length})</span>
                    </Button>
                  </TooltipTrigger>
                  <TooltipContent>{UX_COPY.header.sheets.tooltip}</TooltipContent>
                </Tooltip>
              )}
              <UploadDropzone compact />
            </div>

            <Tooltip>
              <TooltipTrigger asChild>
                <Button
                  type="button"
                  size="sm"
                  disabled={isGenerating}
                  onClick={() => void handleGenerateDashboard()}
                  className="h-8 gap-1.5 bg-accent px-3 text-xs font-medium text-on-accent hover:opacity-90"
                >
                  {isGenerating ? (
                    <Loader2 className="size-3.5 animate-spin" aria-hidden="true" />
                  ) : (
                    <Sparkles className="size-3.5" aria-hidden="true" />
                  )}
                  <span>
                    {dashboardEnvelope
                      ? UX_COPY.header.regenerateDashboard.label
                      : UX_COPY.header.buildDashboard.label}
                  </span>
                </Button>
              </TooltipTrigger>
              <TooltipContent>
                {dashboardEnvelope
                  ? UX_COPY.header.regenerateDashboard.tooltip
                  : UX_COPY.header.buildDashboard.tooltip}
              </TooltipContent>
            </Tooltip>
          </div>
        )}
      </header>

      <main id="main-content" className="mx-auto flex max-w-[1440px] flex-col gap-6 px-4 py-6 sm:px-6">
        {!activeWorkspaceId ? (
          <div className="mx-auto flex w-full max-w-5xl flex-col gap-6 py-4">
            <section className="flex flex-col gap-2">
              <h1 className="text-balance text-2xl font-semibold tracking-tight text-ink sm:text-3xl">
                {UX_COPY.onboarding.headline}
              </h1>
              <p className="max-w-2xl text-sm leading-relaxed text-ink-secondary">
                {UX_COPY.onboarding.subtitle}
              </p>
            </section>

            {hostedPreview && (
              <HostedPreviewBanner
                onConnected={() => {
                  refreshWorkspaces();
                  void getAiSettingsStatus()
                    .then((status) => setAiStatus(status))
                    .catch(() => undefined);
                }}
              />
            )}

            <UploadDropzone />

            {aiStatus?.status === "offline_mode" && !offlineBannerDismissed && (
              <section
                aria-label="Optional AI provider setup"
                className="flex flex-col gap-4 rounded-[var(--c-card-radius)] border border-line bg-surface p-4 shadow-[var(--s-shadow-card)]"
              >
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <div className="min-w-0">
                    <h2 className="text-sm font-semibold text-ink">
                      {UX_COPY.aiSetup.optionalBannerTitle}
                    </h2>
                    <p className="mt-0.5 text-xs text-ink-muted">
                      {UX_COPY.aiSetup.optionalBannerSubtitle}
                    </p>
                  </div>
                  <div className="flex flex-wrap items-center gap-2">
                    <Button
                      type="button"
                      size="sm"
                      onClick={() => setStepZeroExpanded((v) => !v)}
                      aria-expanded={stepZeroExpanded}
                      className="h-8 bg-accent px-3 text-xs font-medium text-on-accent hover:opacity-90"
                    >
                      {stepZeroExpanded ? "Hide Setup Cards" : "Connect AI"}
                    </Button>
                    <Button
                      type="button"
                      variant="outline"
                      size="sm"
                      onClick={dismissOfflineBanner}
                      className="h-8 border-line bg-raised px-3 text-xs text-ink-secondary hover:bg-hover hover:text-ink"
                    >
                      Continue Offline
                    </Button>
                  </div>
                </div>
                {stepZeroExpanded && (
                  <AiSetupCards compact onConnected={() => setStepZeroExpanded(false)} />
                )}
              </section>
            )}

            <ApiHealthBadge />

            {workspaces.length > 0 && (
              <section className="flex flex-col gap-3 rounded-[var(--c-card-radius)] border border-line bg-surface p-4 shadow-[var(--s-shadow-card)]">
                <div className="flex items-center gap-2 text-xs font-medium text-ink-secondary">
                  <Database className="size-3.5 text-accent-fg" aria-hidden="true" />
                  <span>Recent Local Datasets</span>
                </div>
                <ul className="grid gap-2 sm:grid-cols-2">
                  {workspaces.slice(0, 6).map((ws) => (
                    <li key={ws.workspace_id}>
                      <button
                        type="button"
                        onClick={() => void handleLoadWorkspace(ws.workspace_id)}
                        className="flex w-full items-center justify-between gap-3 rounded-[var(--c-control-radius)] border border-line bg-raised px-3 py-2.5 text-left transition-colors duration-150 hover:border-accent hover:bg-hover"
                      >
                        <div className="min-w-0">
                          <p className="truncate text-xs font-medium text-ink">
                            {ws.dataset_name}
                          </p>
                          <p className="font-mono text-[10px] text-ink-muted tabular-nums">
                            {ws.source_format.toUpperCase()} · {formatBytes(ws.file_size_bytes)}
                          </p>
                        </div>
                        <span className="shrink-0 text-xs font-medium text-accent-fg">
                          Open →
                        </span>
                      </button>
                    </li>
                  ))}
                </ul>
              </section>
            )}
          </div>
        ) : activeTab === "data" ? (
          <div className="flex flex-col gap-8">
            <HealthStudio onGenerateDashboard={() => void handleGenerateDashboard()} />
            <section aria-label="Searchable data table" className="border-t border-line pt-6">
              <DataExplorer />
            </section>
          </div>
        ) : activeTab === "predict" ? (
          <PredictiveStudio />
        ) : activeTab === "exports" ? (
          <ExportStudio />
        ) : (
          <div className="flex flex-col gap-6">
            <GlobalFilterBar
              onRemoveFilter={handleRemoveFilter}
              onClearAll={handleClearAllFilters}
            />

            <PipelineStepper onRegenerate={() => void handleGenerateDashboard()} />

            {dashboardEnvelope?.dashboard ? (
              <section className="rounded-[var(--c-card-radius)] border border-line bg-surface p-5 shadow-[var(--s-shadow-card)]">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <h1 className="text-base font-semibold text-ink">
                    {dashboardEnvelope.dashboard.title}
                  </h1>
                  <div className="flex items-center gap-2">
                    <Badge
                      variant="outline"
                      className="rounded-[var(--c-badge-radius)] border-line bg-raised px-2 py-0.5 font-mono text-[10px] uppercase text-accent-fg"
                    >
                      {dashboardEnvelope.dashboard.domain}
                    </Badge>
                    <Tooltip>
                      <TooltipTrigger asChild>
                        <Badge
                          variant="outline"
                          className="cursor-default rounded-[var(--c-badge-radius)] border-transparent bg-success-subtle px-2 py-0.5 text-[10px] font-medium text-success-fg"
                        >
                          {dashboardEnvelope.dashboard.fact_checked
                            ? UX_COPY.badges.numbersVerified.label
                            : UX_COPY.badges.needsReview.label}
                        </Badge>
                      </TooltipTrigger>
                      <TooltipContent>
                        {dashboardEnvelope.dashboard.fact_checked
                          ? UX_COPY.badges.numbersVerified.tooltip
                          : UX_COPY.badges.needsReview.tooltip}
                      </TooltipContent>
                    </Tooltip>
                  </div>
                </div>
                <p className="mt-2 max-w-4xl text-sm leading-relaxed text-ink-secondary">
                  {dashboardEnvelope.dashboard.executive_summary}
                </p>
              </section>
            ) : (
              <h1 className="text-xl font-semibold tracking-tight text-ink">Overview</h1>
            )}

            <KpiCardStrip kpis={liveKpis} />

            {orderedCharts.length > 0 ? (
              <section
                aria-label="Verified analytics charts"
                className="grid grid-cols-1 gap-4 lg:grid-cols-12"
              >
                {orderedCharts.map((chart, idx) => {
                  const override = layoutsByWorkspace[activeWorkspaceId]?.[chart.chart_id];
                  const colSpan: 6 | 12 =
                    override?.colSpan ?? (chart.layout.col_span >= 9 ? 12 : 6);
                  return (
                    <ChartCard
                      key={chart.chart_id}
                      spec={chart}
                      workspaceId={activeWorkspaceId}
                      allChartIds={chartIds}
                      colSpan={colSpan}
                      canMovePrev={idx > 0}
                      canMoveNext={idx < orderedCharts.length - 1}
                      {...(chart.x_axis.type === "time" && anomaliesResult?.anomalies.length
                        ? {
                            anomalies: anomaliesResult.anomalies,
                            onAnomalyClick: (ts) => void handleAnomalyPinClick(ts),
                          }
                        : {})}
                      onCrossFilter={handleCrossFilter}
                      onDrillGranularity={handleDrillGranularity}
                    />
                  );
                })}
              </section>
            ) : !isGenerating ? (
              <section className="flex flex-col items-center justify-center gap-3 rounded-[var(--c-card-radius)] border border-dashed border-line-strong bg-surface px-6 py-12 text-center">
                <BarChart3 className="size-6 text-accent-fg" aria-hidden="true" />
                <p className="text-sm font-medium text-ink">
                  Your overview dashboard is ready to build
                </p>
                <p className="max-w-md text-xs text-ink-muted">
                  Inspect data quality in Data &amp; Health, or build an automatic dashboard with
                  verified KPIs and interactive charts.
                </p>
                <Button
                  type="button"
                  size="sm"
                  onClick={() => void handleGenerateDashboard()}
                  className="gap-1.5 bg-accent px-4 text-xs font-medium text-on-accent hover:opacity-90"
                >
                  <Sparkles className="size-3.5" aria-hidden="true" />
                  <span>{UX_COPY.header.buildDashboard.label}</span>
                </Button>
              </section>
            ) : null}

            {pinnedCharts.length > 0 && (
              <section aria-label="Pinned Copilot widgets" className="flex flex-col gap-3">
                <div className="flex items-center gap-2 text-xs font-medium text-ink-secondary">
                  <Pin className="size-3.5 text-accent-fg" aria-hidden="true" />
                  <span className="tabular-nums">
                    Pinned from Ask AI ({pinnedCharts.length})
                  </span>
                </div>
                <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
                  {pinnedCharts.map((chart, idx) => (
                    <ChartCard
                      key={chart.chart_id}
                      spec={chart}
                      workspaceId={activeWorkspaceId}
                      allChartIds={pinnedCharts.map((c) => c.chart_id)}
                      colSpan={chart.layout.col_span >= 9 ? 12 : 6}
                      canMovePrev={idx > 0}
                      canMoveNext={idx < pinnedCharts.length - 1}
                      isPinned
                      onCrossFilter={handleCrossFilter}
                      onDrillGranularity={handleDrillGranularity}
                      onUnpin={(id) => void handleUnpin(id)}
                    />
                  ))}
                </div>
              </section>
            )}
          </div>
        )}
      </main>

      <footer className="border-t border-line py-4">
        <div className="mx-auto flex max-w-[1440px] flex-wrap items-center justify-between gap-2 px-4 text-xs text-ink-muted sm:px-6">
          <span className="font-mono">APEX BI · Local-First Verified Analytics</span>
          <span className="tabular-nums">Zero LLM Arithmetic · Dual OKLCH Themes</span>
        </div>
      </footer>

      <WorkspaceSidebar
        open={sidebarOpen}
        onClose={() => setSidebarOpen(false)}
        onSelectWorkspace={(wsId) => void handleLoadWorkspace(wsId)}
        onRefreshWorkspaces={refreshWorkspaces}
      />
      <SheetPickerModal />
      <CommandPalette onSelectWorkspace={(wsId) => void handleLoadWorkspace(wsId)} />
      <CopilotDrawer />
      <LineageDrawer />
      <ExpandedChartModal />
      <AiSetupDialog
        onConnected={(_status, pendingContext) => {
          if (pendingContext === "build_dashboard") {
            void handleGenerateDashboard(true);
          } else if (pendingContext === "ask_ai") {
            setCopilotOpen(true);
          }
        }}
      />
    </div>
  );
}
