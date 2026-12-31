"use client";

import type {
  AISettingsStatus,
  ChartSpec,
  ChatTurn,
  CleaningRecipe,
  DataHealthReport,
  DatasetProfile,
  DriverContribution,
  ForecastResult,
  GlobalFilter,
  KPISpec,
  LineageMeta,
  SimulationResult,
} from "@apex-bi/contracts";
import { create } from "zustand";
import type {
  AnomaliesResponse,
  AnomalyRootCauseResponse,
  DashboardEnvelope,
  DashboardFilterResponse,
  FactCheckReport,
  TimeGranularityDrill,
  WorkspaceSummary,
  WorkspaceUploadResponse,
} from "@/lib/api/schemas";

export type WorkspaceTab = "overview" | "data" | "predict" | "exports";

export interface PipelineStageState {
  stage: string;
  label: string;
  status: "pending" | "running" | "done" | "error";
  detail?: string;
}

export interface SelfHealEntry {
  widgetId: string;
  widgetKind: string;
  attempt: number;
  maxRetries: number;
  error: string;
}

export interface LineageInspectionTarget {
  title: string;
  lineage: LineageMeta;
  sql?: string;
}

export interface WidgetLayoutOverride {
  order: number;
  colSpan: 6 | 12;
}

const LAYOUT_STORAGE_KEY = "apex-bi-chart-layouts-v1";

function loadLayoutsFromStorage(): Record<string, Record<string, WidgetLayoutOverride>> {
  if (typeof window === "undefined") {
    return {};
  }
  try {
    const raw = window.localStorage.getItem(LAYOUT_STORAGE_KEY);
    if (!raw) {
      return {};
    }
    const parsed: unknown = JSON.parse(raw);
    if (typeof parsed === "object" && parsed !== null) {
      return parsed as Record<string, Record<string, WidgetLayoutOverride>>;
    }
  } catch {
    // Ignore storage read errors.
  }
  return {};
}

function persistLayouts(layouts: Record<string, Record<string, WidgetLayoutOverride>>): void {
  if (typeof window === "undefined") {
    return;
  }
  try {
    window.localStorage.setItem(LAYOUT_STORAGE_KEY, JSON.stringify(layouts));
  } catch {
    // Ignore quota/private-mode storage errors.
  }
}

export function createInitialPipelineStages(): PipelineStageState[] {
  return [
    { stage: "domain_strategy", label: "Domain Strategy", status: "pending" },
    { stage: "blueprint_planning", label: "Blueprint Planning", status: "pending" },
    { stage: "verified_execution", label: "Verified SQL Execution", status: "pending" },
    { stage: "executive_narration", label: "Narration & Fact-Check", status: "pending" },
    { stage: "persistence", label: "Persist Lineage", status: "pending" },
  ];
}

export interface CopilotChartFocus {
  chartId: string;
  title: string;
  sql: string;
}

export interface FilterStats {
  matchedRows: number;
  totalRows: number;
  executionMs: number;
}

interface WorkspaceState {
  activeTab: WorkspaceTab;
  workspaces: WorkspaceSummary[];
  activeWorkspaceId: string | null;
  datasetName: string | null;
  availableSheets: string[];
  selectedSheet: string | null;
  sheetPickerOpen: boolean;

  profileRaw: DatasetProfile | null;
  profileCleaned: DatasetProfile | null;
  healthRaw: DataHealthReport | null;
  healthCleaned: DataHealthReport | null;
  recipe: CleaningRecipe | null;

  dashboardEnvelope: DashboardEnvelope | null;
  liveKpis: KPISpec[];
  liveCharts: ChartSpec[];
  pinnedCharts: ChartSpec[];
  pipelineStages: PipelineStageState[];
  selfHealLog: SelfHealEntry[];
  factCheck: FactCheckReport | null;
  isGenerating: boolean;
  generateError: string | null;

  activeFilters: GlobalFilter[];
  timeGranularity: TimeGranularityDrill | null;
  isFiltering: boolean;
  filterError: string | null;
  filterStats: FilterStats | null;

  copilotOpen: boolean;
  copilotSessionId: string | null;
  copilotChartContext: CopilotChartFocus | null;
  chatTurns: ChatTurn[];
  isCopilotStreaming: boolean;
  copilotStatus: string | null;
  copilotStreamingText: string;
  copilotSelfHeals: SelfHealEntry[];
  copilotPendingCharts: ChartSpec[];
  copilotPendingDrivers: DriverContribution[];
  copilotError: string | null;

  commandPaletteOpen: boolean;
  lineageTarget: LineageInspectionTarget | null;
  expandedChart: ChartSpec | null;
  layoutsByWorkspace: Record<string, Record<string, WidgetLayoutOverride>>;

  aiStatus: AISettingsStatus | null;
  aiSetupOpen: boolean;
  aiSetupContext: "build_dashboard" | "ask_ai" | null;
  offlineBannerDismissed: boolean;

  forecastResult: ForecastResult | null;
  anomaliesResult: AnomaliesResponse | null;
  anomalyRootCause: AnomalyRootCauseResponse | null;
  simulationResult: SimulationResult | null;

  setActiveTab: (tab: WorkspaceTab) => void;
  setWorkspaces: (items: WorkspaceSummary[]) => void;
  hydrateFromUpload: (payload: WorkspaceUploadResponse, openSheetPicker?: boolean) => void;
  setActiveWorkspaceData: (data: {
    workspaceId: string;
    datasetName: string;
    availableSheets: string[];
    selectedSheet: string | null;
    profileRaw: DatasetProfile;
    profileCleaned: DatasetProfile;
    healthRaw: DataHealthReport;
    healthCleaned: DataHealthReport;
    recipe: CleaningRecipe;
    dashboardEnvelope: DashboardEnvelope | null;
    chatTurns?: ChatTurn[];
  }) => void;
  setCleaningResult: (payload: {
    recipe: CleaningRecipe;
    profileCleaned: DatasetProfile;
    healthCleaned: DataHealthReport;
  }) => void;
  setSheetPickerOpen: (open: boolean) => void;
  setCommandPaletteOpen: (open: boolean) => void;
  setLineageTarget: (target: LineageInspectionTarget | null) => void;
  setExpandedChart: (chart: ChartSpec | null) => void;
  setAiStatus: (status: AISettingsStatus | null) => void;
  openAiSetup: (context?: "build_dashboard" | "ask_ai" | null) => void;
  closeAiSetup: () => void;
  dismissOfflineBanner: () => void;

  setFiltering: (loading: boolean, error?: string | null) => void;
  setActiveFilters: (filters: GlobalFilter[]) => void;
  upsertGlobalFilter: (filter: GlobalFilter) => GlobalFilter[];
  removeGlobalFilter: (column: string) => GlobalFilter[];
  clearAllFilters: () => void;
  setTimeGranularity: (granularity: TimeGranularityDrill | null) => void;
  applyFilterResponse: (res: DashboardFilterResponse) => void;

  setCopilotOpen: (open: boolean) => void;
  openCopilotForChart: (focus: CopilotChartFocus) => void;
  clearCopilotChartContext: () => void;
  setChatTurns: (turns: ChatTurn[]) => void;
  startCopilotTurn: (userText: string) => void;
  setCopilotStatus: (status: string | null) => void;
  appendCopilotToken: (delta: string) => void;
  pushCopilotSelfHeal: (entry: SelfHealEntry) => void;
  pushCopilotPendingChart: (chart: ChartSpec) => void;
  setCopilotPendingDrivers: (drivers: DriverContribution[]) => void;
  completeCopilotTurn: (turn: ChatTurn) => void;
  failCopilotTurn: (message: string) => void;
  addPinnedChart: (chart: ChartSpec) => void;
  removePinnedChart: (chartId: string) => void;

  setForecastResult: (result: ForecastResult | null) => void;
  setAnomaliesResult: (result: AnomaliesResponse | null) => void;
  setAnomalyRootCause: (result: AnomalyRootCauseResponse | null) => void;
  setSimulationResult: (result: SimulationResult | null) => void;

  startGeneration: () => void;
  markStageStarted: (stage: string, detail?: string) => void;
  markStageCompleted: (stage: string, detail?: string) => void;
  pushLiveKpi: (kpi: KPISpec) => void;
  pushLiveChart: (chart: ChartSpec) => void;
  pushSelfHeal: (entry: SelfHealEntry) => void;
  setFactCheck: (report: FactCheckReport) => void;
  completeGeneration: (envelope: DashboardEnvelope) => void;
  failGeneration: (message: string) => void;

  moveChart: (workspaceId: string, chartId: string, direction: "prev" | "next", allIds: string[]) => void;
  toggleChartWidth: (workspaceId: string, chartId: string, currentSpan: 6 | 12, allIds: string[]) => void;
  clearWorkspace: () => void;
}

export const useWorkspaceStore = create<WorkspaceState>((set) => ({
  activeTab: "overview",
  workspaces: [],
  activeWorkspaceId: null,
  datasetName: null,
  availableSheets: [],
  selectedSheet: null,
  sheetPickerOpen: false,

  profileRaw: null,
  profileCleaned: null,
  healthRaw: null,
  healthCleaned: null,
  recipe: null,

  dashboardEnvelope: null,
  liveKpis: [],
  liveCharts: [],
  pinnedCharts: [],
  pipelineStages: createInitialPipelineStages(),
  selfHealLog: [],
  factCheck: null,
  isGenerating: false,
  generateError: null,

  activeFilters: [],
  timeGranularity: null,
  isFiltering: false,
  filterError: null,
  filterStats: null,

  copilotOpen: false,
  copilotSessionId: null,
  copilotChartContext: null,
  chatTurns: [],
  isCopilotStreaming: false,
  copilotStatus: null,
  copilotStreamingText: "",
  copilotSelfHeals: [],
  copilotPendingCharts: [],
  copilotPendingDrivers: [],
  copilotError: null,

  commandPaletteOpen: false,
  lineageTarget: null,
  expandedChart: null,
  layoutsByWorkspace: loadLayoutsFromStorage(),

  aiStatus: null,
  aiSetupOpen: false,
  aiSetupContext: null,
  offlineBannerDismissed: false,

  forecastResult: null,
  anomaliesResult: null,
  anomalyRootCause: null,
  simulationResult: null,

  setActiveTab: (tab) => set({ activeTab: tab }),
  setWorkspaces: (items) => set({ workspaces: items }),

  hydrateFromUpload: (payload, openSheetPicker = false) =>
    set({
      activeWorkspaceId: payload.workspace_id,
      datasetName: payload.dataset_name,
      availableSheets: payload.available_sheets,
      selectedSheet: payload.selected_sheet ?? null,
      sheetPickerOpen: openSheetPicker && payload.available_sheets.length > 1,
      profileRaw: payload.profile_raw,
      profileCleaned: payload.profile_cleaned,
      healthRaw: payload.health_raw,
      healthCleaned: payload.health_cleaned,
      recipe: payload.recipe,
      dashboardEnvelope: null,
      liveKpis: [],
      liveCharts: [],
      pinnedCharts: [],
      activeFilters: [],
      timeGranularity: null,
      filterStats: null,
      filterError: null,
      chatTurns: [],
      copilotSessionId: null,
      copilotChartContext: null,
      forecastResult: null,
      anomaliesResult: null,
      anomalyRootCause: null,
      simulationResult: null,
      selfHealLog: [],
      factCheck: null,
      generateError: null,
      pipelineStages: createInitialPipelineStages(),
      activeTab: "data",
    }),

  setActiveWorkspaceData: (data) =>
    set({
      activeWorkspaceId: data.workspaceId,
      datasetName: data.datasetName,
      availableSheets: data.availableSheets,
      selectedSheet: data.selectedSheet,
      profileRaw: data.profileRaw,
      profileCleaned: data.profileCleaned,
      healthRaw: data.healthRaw,
      healthCleaned: data.healthCleaned,
      recipe: data.recipe,
      dashboardEnvelope: data.dashboardEnvelope,
      liveKpis: data.dashboardEnvelope?.dashboard.kpis ?? [],
      liveCharts: data.dashboardEnvelope?.dashboard.charts ?? [],
      pinnedCharts: data.dashboardEnvelope?.pinned_charts ?? [],
      factCheck: data.dashboardEnvelope?.fact_check ?? null,
      activeFilters: [],
      timeGranularity: null,
      filterStats: null,
      filterError: null,
      chatTurns: data.chatTurns ?? [],
      copilotSessionId: data.chatTurns?.[0]?.session_id ?? null,
      forecastResult: null,
      anomaliesResult: null,
      anomalyRootCause: null,
      simulationResult: null,
      selfHealLog: [],
      generateError: null,
      pipelineStages: createInitialPipelineStages(),
      activeTab: data.dashboardEnvelope ? "overview" : "data",
    }),

  setCleaningResult: ({ recipe, profileCleaned, healthCleaned }) =>
    set((state) => {
      const nextHash = profileCleaned.dataset_version_hash;
      const nextEnvelope = state.dashboardEnvelope
        ? {
            ...state.dashboardEnvelope,
            current_dataset_version_hash: nextHash,
            is_stale: state.dashboardEnvelope.dashboard.dataset_version_hash !== nextHash,
          }
        : null;
      return {
        recipe,
        profileCleaned,
        healthCleaned,
        dashboardEnvelope: nextEnvelope,
      };
    }),

  setSheetPickerOpen: (open) => set({ sheetPickerOpen: open }),
  setCommandPaletteOpen: (open) => set({ commandPaletteOpen: open }),
  setLineageTarget: (target) => set({ lineageTarget: target }),
  setExpandedChart: (chart) => set({ expandedChart: chart }),
  setAiStatus: (status) => set({ aiStatus: status }),
  openAiSetup: (context = null) => set({ aiSetupOpen: true, aiSetupContext: context }),
  closeAiSetup: () => set({ aiSetupOpen: false, aiSetupContext: null }),
  dismissOfflineBanner: () => set({ offlineBannerDismissed: true }),

  setFiltering: (loading, error = null) => set({ isFiltering: loading, filterError: error }),
  setActiveFilters: (filters) => set({ activeFilters: filters }),
  upsertGlobalFilter: (filter) => {
    let next: GlobalFilter[] = [];
    set((state) => {
      const existsIdx = state.activeFilters.findIndex((f) => f.column === filter.column);
      if (existsIdx >= 0) {
        const existing = state.activeFilters[existsIdx];
        const sameEq =
          existing &&
          existing.operator === "eq" &&
          filter.operator === "eq" &&
          existing.values[0] === filter.values[0];
        next = sameEq
          ? state.activeFilters.filter((_, i) => i !== existsIdx)
          : state.activeFilters.map((f, i) => (i === existsIdx ? filter : f));
      } else {
        next = [...state.activeFilters, filter];
      }
      return { activeFilters: next };
    });
    return next;
  },
  removeGlobalFilter: (column) => {
    let next: GlobalFilter[] = [];
    set((state) => {
      next = state.activeFilters.filter((f) => f.column !== column);
      return { activeFilters: next };
    });
    return next;
  },
  clearAllFilters: () => set({ activeFilters: [], timeGranularity: null, filterError: null }),
  setTimeGranularity: (granularity) => set({ timeGranularity: granularity }),
  applyFilterResponse: (res) =>
    set({
      isFiltering: false,
      filterError: null,
      liveKpis: res.kpis,
      liveCharts: res.charts,
      pinnedCharts: res.pinned_charts,
      activeFilters: res.active_filters,
      timeGranularity: res.time_granularity ?? null,
      filterStats: {
        matchedRows: res.matched_rows,
        totalRows: res.total_rows,
        executionMs: res.execution_ms,
      },
    }),

  setCopilotOpen: (open) => set({ copilotOpen: open }),
  openCopilotForChart: (focus) => set({ copilotOpen: true, copilotChartContext: focus }),
  clearCopilotChartContext: () => set({ copilotChartContext: null }),
  setChatTurns: (turns) =>
    set({ chatTurns: turns, copilotSessionId: turns[0]?.session_id ?? null }),
  startCopilotTurn: (userText) =>
    set((state) => ({
      isCopilotStreaming: true,
      copilotStatus: "Planning query…",
      copilotStreamingText: "",
      copilotSelfHeals: [],
      copilotPendingCharts: [],
      copilotPendingDrivers: [],
      copilotError: null,
      chatTurns: [
        ...state.chatTurns,
        {
          turn_id: `local_u_${Date.now()}`,
          session_id: state.copilotSessionId ?? "pending",
          workspace_id: state.activeWorkspaceId ?? "ws",
          role: "user",
          message: userText,
          active_filters: state.activeFilters,
          fact_check_status: "not_applicable",
          created_at: new Date().toISOString(),
        },
      ],
    })),
  setCopilotStatus: (status) => set({ copilotStatus: status }),
  appendCopilotToken: (delta) =>
    set((state) => ({ copilotStreamingText: state.copilotStreamingText + delta })),
  pushCopilotSelfHeal: (entry) =>
    set((state) => ({ copilotSelfHeals: [...state.copilotSelfHeals, entry] })),
  pushCopilotPendingChart: (chart) =>
    set((state) => ({ copilotPendingCharts: [...state.copilotPendingCharts, chart] })),
  setCopilotPendingDrivers: (drivers) => set({ copilotPendingDrivers: drivers }),
  completeCopilotTurn: (turn) =>
    set((state) => ({
      isCopilotStreaming: false,
      copilotStatus: null,
      copilotStreamingText: "",
      copilotSessionId: turn.session_id,
      copilotPendingCharts: [],
      copilotPendingDrivers: [],
      chatTurns: [...state.chatTurns, turn],
    })),
  failCopilotTurn: (message) =>
    set({
      isCopilotStreaming: false,
      copilotStatus: null,
      copilotError: message,
    }),
  addPinnedChart: (chart) =>
    set((state) => ({
      pinnedCharts: state.pinnedCharts.some((c) => c.chart_id === chart.chart_id)
        ? state.pinnedCharts.map((c) => (c.chart_id === chart.chart_id ? chart : c))
        : [...state.pinnedCharts, chart],
    })),
  removePinnedChart: (chartId) =>
    set((state) => ({
      pinnedCharts: state.pinnedCharts.filter((c) => c.chart_id !== chartId),
    })),

  setForecastResult: (result) => set({ forecastResult: result }),
  setAnomaliesResult: (result) => set({ anomaliesResult: result }),
  setAnomalyRootCause: (result) => set({ anomalyRootCause: result }),
  setSimulationResult: (result) => set({ simulationResult: result }),

  startGeneration: () =>
    set({
      isGenerating: true,
      generateError: null,
      liveKpis: [],
      liveCharts: [],
      selfHealLog: [],
      factCheck: null,
      pipelineStages: createInitialPipelineStages(),
      activeTab: "overview",
    }),

  markStageStarted: (stage, detail) =>
    set((state) => ({
      pipelineStages: state.pipelineStages.map((item) =>
        item.stage === stage
          ? { ...item, status: "running", ...(detail ? { detail } : {}) }
          : item,
      ),
    })),

  markStageCompleted: (stage, detail) =>
    set((state) => ({
      pipelineStages: state.pipelineStages.map((item) =>
        item.stage === stage
          ? { ...item, status: "done", ...(detail ? { detail } : {}) }
          : item,
      ),
    })),

  pushLiveKpi: (kpi) =>
    set((state) => ({
      liveKpis: state.liveKpis.some((x) => x.kpi_id === kpi.kpi_id)
        ? state.liveKpis.map((x) => (x.kpi_id === kpi.kpi_id ? kpi : x))
        : [...state.liveKpis, kpi],
    })),

  pushLiveChart: (chart) =>
    set((state) => ({
      liveCharts: state.liveCharts.some((x) => x.chart_id === chart.chart_id)
        ? state.liveCharts.map((x) => (x.chart_id === chart.chart_id ? chart : x))
        : [...state.liveCharts, chart],
    })),

  pushSelfHeal: (entry) =>
    set((state) => ({
      selfHealLog: [...state.selfHealLog, entry],
    })),

  setFactCheck: (report) => set({ factCheck: report }),

  completeGeneration: (envelope) =>
    set({
      isGenerating: false,
      generateError: null,
      dashboardEnvelope: envelope,
      liveKpis: envelope.dashboard.kpis,
      liveCharts: envelope.dashboard.charts,
      factCheck: envelope.fact_check ?? null,
    }),

  failGeneration: (message) =>
    set((state) => ({
      isGenerating: false,
      generateError: message,
      pipelineStages: state.pipelineStages.map((item) =>
        item.status === "running" ? { ...item, status: "error", detail: message } : item,
      ),
    })),

  moveChart: (workspaceId, chartId, direction, allIds) =>
    set((state) => {
      const existing = state.layoutsByWorkspace[workspaceId] ?? {};
      const ordered = [...allIds].sort(
        (a, b) => (existing[a]?.order ?? allIds.indexOf(a)) - (existing[b]?.order ?? allIds.indexOf(b)),
      );
      const idx = ordered.indexOf(chartId);
      const targetIdx = direction === "prev" ? idx - 1 : idx + 1;
      if (idx === -1 || targetIdx < 0 || targetIdx >= ordered.length) {
        return state;
      }
      const nextOrdered = [...ordered];
      const moved = nextOrdered[idx];
      const swapped = nextOrdered[targetIdx];
      if (!moved || !swapped) {
        return state;
      }
      nextOrdered[idx] = swapped;
      nextOrdered[targetIdx] = moved;

      const nextWsLayout: Record<string, WidgetLayoutOverride> = {};
      nextOrdered.forEach((id, orderIdx) => {
        nextWsLayout[id] = {
          order: orderIdx,
          colSpan: existing[id]?.colSpan ?? 6,
        };
      });
      const updated = { ...state.layoutsByWorkspace, [workspaceId]: nextWsLayout };
      persistLayouts(updated);
      return { layoutsByWorkspace: updated };
    }),

  toggleChartWidth: (workspaceId, chartId, currentSpan, allIds) =>
    set((state) => {
      const existing = state.layoutsByWorkspace[workspaceId] ?? {};
      const nextWsLayout: Record<string, WidgetLayoutOverride> = {};
      allIds.forEach((id, idx) => {
        nextWsLayout[id] = {
          order: existing[id]?.order ?? idx,
          colSpan: id === chartId ? (currentSpan === 12 ? 6 : 12) : existing[id]?.colSpan ?? 6,
        };
      });
      const updated = { ...state.layoutsByWorkspace, [workspaceId]: nextWsLayout };
      persistLayouts(updated);
      return { layoutsByWorkspace: updated };
    }),

  clearWorkspace: () =>
    set({
      activeWorkspaceId: null,
      datasetName: null,
      availableSheets: [],
      selectedSheet: null,
      sheetPickerOpen: false,
      profileRaw: null,
      profileCleaned: null,
      healthRaw: null,
      healthCleaned: null,
      recipe: null,
      dashboardEnvelope: null,
      liveKpis: [],
      liveCharts: [],
      pinnedCharts: [],
      activeFilters: [],
      timeGranularity: null,
      filterStats: null,
      filterError: null,
      copilotOpen: false,
      copilotSessionId: null,
      copilotChartContext: null,
      chatTurns: [],
      forecastResult: null,
      anomaliesResult: null,
      anomalyRootCause: null,
      simulationResult: null,
      selfHealLog: [],
      factCheck: null,
      generateError: null,
      pipelineStages: createInitialPipelineStages(),
      lineageTarget: null,
      expandedChart: null,
    }),
}));
