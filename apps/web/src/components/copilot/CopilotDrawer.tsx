"use client";

import type { ChartSpec, ChatTurn, DriverContribution } from "@apex-bi/contracts";
import {
  Check,
  ChevronDown,
  ChevronUp,
  Copy,
  Loader2,
  Pin,
  PinOff,
  Send,
  ShieldCheck,
  Sparkles,
  Wrench,
  X,
} from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { toast } from "sonner";
import { EChartsCanvas } from "@/components/charts/EChartsCanvas";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from "@/components/ui/sheet";
import {
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from "@/components/ui/tooltip";
import {
  ApiClientError,
  getAiSettingsStatus,
  getResolvedApiBaseUrl,
  pinChartWidget,
  unpinChartWidget,
} from "@/lib/api/client";
import { SSEStreamError, streamCopilotChat } from "@/lib/api/sse";
import { formatDurationMs } from "@/lib/format";
import { UX_COPY } from "@/lib/uxCopy";
import { useWorkspaceStore } from "@/store/workspaceStore";

function LineageAccordion({ turn }: { turn: ChatTurn }) {
  const [open, setOpen] = useState(false);
  const [copiedId, setCopiedId] = useState<string | null>(null);
  const lineages = turn.lineage ?? [];
  if (lineages.length === 0) {
    return null;
  }

  const handleCopy = async (queryId: string, code: string) => {
    try {
      await navigator.clipboard.writeText(code);
      setCopiedId(queryId);
      window.setTimeout(() => setCopiedId((prev) => (prev === queryId ? null : prev)), 1600);
    } catch {
      toast.error("Unable to copy SQL to clipboard.");
    }
  };

  return (
    <div className="mt-2.5 rounded-[var(--c-badge-radius)] border border-line bg-canvas">
      <button
        type="button"
        aria-expanded={open}
        onClick={() => setOpen((v) => !v)}
        className="flex w-full items-center justify-between gap-2 px-3 py-1.5 text-[11px] font-medium text-accent-fg hover:bg-hover"
      >
        <span>
          {UX_COPY.badges.verifyMath.label} ({lineages.length})
        </span>
        {open ? (
          <ChevronUp className="size-3.5" aria-hidden="true" />
        ) : (
          <ChevronDown className="size-3.5" aria-hidden="true" />
        )}
      </button>
      {open && (
        <div className="flex flex-col gap-2 border-t border-line p-2.5">
          {lineages.map((lin) => (
            <div key={lin.query_id} className="flex flex-col gap-1.5">
              <div className="flex flex-wrap items-center justify-between gap-2 font-mono text-[10px] text-ink-muted tabular-nums">
                <span>
                  {lin.engine.toUpperCase()} · {lin.rows_scanned.toLocaleString()} scanned ·{" "}
                  {formatDurationMs(lin.execution_ms)}
                </span>
                <button
                  type="button"
                  onClick={() => void handleCopy(lin.query_id, lin.code)}
                  aria-label="Copy SQL query"
                  className="inline-flex items-center gap-1 rounded-[4px] border border-line bg-surface px-2 py-0.5 font-sans text-[10px] text-ink-secondary transition-colors hover:bg-hover hover:text-ink"
                >
                  {copiedId === lin.query_id ? (
                    <>
                      <Check className="size-3 text-success-fg" aria-hidden="true" />
                      <span>Copied</span>
                    </>
                  ) : (
                    <>
                      <Copy className="size-3" aria-hidden="true" />
                      <span>Copy SQL</span>
                    </>
                  )}
                </button>
              </div>
              <pre
                tabIndex={0}
                aria-label="Executed query code"
                className="whitespace-pre-wrap break-words rounded-[4px] border border-line bg-surface p-2 font-mono text-[10px] leading-relaxed text-ink-secondary focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
              >
                <code>{lin.code}</code>
              </pre>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

function DriverTable({ drivers }: { drivers: DriverContribution[] }) {
  if (drivers.length === 0) {
    return null;
  }
  return (
    <div className="mt-2.5 overflow-x-auto rounded-[var(--c-badge-radius)] border border-line bg-canvas">
      <table className="w-full text-start font-mono text-[10px] tabular-nums">
        <thead className="border-b border-line bg-raised text-ink-muted">
          <tr>
            <th className="px-2.5 py-1.5 text-start font-medium">Segment</th>
            <th className="px-2.5 py-1.5 text-end font-medium">Change</th>
            <th className="px-2.5 py-1.5 text-end font-medium">Share</th>
          </tr>
        </thead>
        <tbody>
          {drivers.map((d) => (
            <tr key={`${d.dimension}-${d.segment}`} className="border-b border-line/60 last:border-0">
              <td className="px-2.5 py-1.5 text-ink">{d.segment}</td>
              <td
                className={
                  d.delta_abs >= 0
                    ? "px-2.5 py-1.5 text-end text-success-fg"
                    : "px-2.5 py-1.5 text-end text-danger-fg"
                }
              >
                {d.delta_abs >= 0
                  ? `+${d.delta_abs.toLocaleString()}`
                  : d.delta_abs.toLocaleString()}
              </td>
              <td className="px-2.5 py-1.5 text-end text-ink-secondary">
                {d.contribution_pct.toFixed(1)}%
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function CopilotDrawer() {
  const open = useWorkspaceStore((s) => s.copilotOpen);
  const workspaceId = useWorkspaceStore((s) => s.activeWorkspaceId);
  const aiStatus = useWorkspaceStore((s) => s.aiStatus);
  const setAiStatus = useWorkspaceStore((s) => s.setAiStatus);
  const openAiSetup = useWorkspaceStore((s) => s.openAiSetup);
  const profileCleaned = useWorkspaceStore((s) => s.profileCleaned);
  const activeFilters = useWorkspaceStore((s) => s.activeFilters);
  const filterStats = useWorkspaceStore((s) => s.filterStats);
  const chartContext = useWorkspaceStore((s) => s.copilotChartContext);
  const sessionId = useWorkspaceStore((s) => s.copilotSessionId);
  const chatTurns = useWorkspaceStore((s) => s.chatTurns);
  const pinnedCharts = useWorkspaceStore((s) => s.pinnedCharts);
  const isStreaming = useWorkspaceStore((s) => s.isCopilotStreaming);
  const status = useWorkspaceStore((s) => s.copilotStatus);
  const streamingText = useWorkspaceStore((s) => s.copilotStreamingText);
  const selfHeals = useWorkspaceStore((s) => s.copilotSelfHeals);
  const pendingCharts = useWorkspaceStore((s) => s.copilotPendingCharts);
  const pendingDrivers = useWorkspaceStore((s) => s.copilotPendingDrivers);
  const error = useWorkspaceStore((s) => s.copilotError);

  const setOpen = useWorkspaceStore((s) => s.setCopilotOpen);
  const clearChartContext = useWorkspaceStore((s) => s.clearCopilotChartContext);
  const startCopilotTurn = useWorkspaceStore((s) => s.startCopilotTurn);
  const setCopilotStatus = useWorkspaceStore((s) => s.setCopilotStatus);
  const appendCopilotToken = useWorkspaceStore((s) => s.appendCopilotToken);
  const pushCopilotSelfHeal = useWorkspaceStore((s) => s.pushCopilotSelfHeal);
  const pushCopilotPendingChart = useWorkspaceStore((s) => s.pushCopilotPendingChart);
  const setCopilotPendingDrivers = useWorkspaceStore((s) => s.setCopilotPendingDrivers);
  const completeCopilotTurn = useWorkspaceStore((s) => s.completeCopilotTurn);
  const failCopilotTurn = useWorkspaceStore((s) => s.failCopilotTurn);
  const addPinnedChart = useWorkspaceStore((s) => s.addPinnedChart);
  const removePinnedChart = useWorkspaceStore((s) => s.removePinnedChart);

  const [input, setInput] = useState("");
  const [pinBusyId, setPinBusyId] = useState<string | null>(null);
  const abortRef = useRef<AbortController | null>(null);
  const scrollEndRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (typeof scrollEndRef.current?.scrollIntoView === "function") {
      scrollEndRef.current.scrollIntoView({ behavior: "smooth" });
    }
  }, [chatTurns.length, streamingText, open]);

  const starterQuestions = useMemo(() => {
    const cols = profileCleaned?.columns ?? [];
    const primaryMetric =
      cols.find((c) => /gross_revenue|net_revenue|total_revenue|revenue|sales|profit|mrr|arr|amount/i.test(c.name) && c.numeric_stats !== null)?.name ??
      cols.find((c) => c.semantic_type === "currency")?.name ??
      cols.find((c) => c.numeric_stats !== null && !/unit_price|price|rate|pct|discount|id/i.test(c.name))?.name ??
      cols.find((c) => c.numeric_stats !== null)?.name ??
      "revenue";
    const dim =
      cols.find(
        (c) => c.semantic_type === "categorical" || c.semantic_type === "geo",
      )?.name ?? "categories";
    return [
      `Why did ${primaryMetric} change?`,
      `Compare top & bottom ${dim}`,
      `Show monthly trend`,
    ];
  }, [profileCleaned]);

  const handleSend = useCallback(
    async (question: string) => {
      const trimmed = question.trim();
      if (!trimmed || !workspaceId || isStreaming) {
        return;
      }
      if (aiStatus && !aiStatus.ai_features_ready) {
        setOpen(false);
        openAiSetup("ask_ai");
        return;
      }
      setInput("");
      abortRef.current?.abort();
      const controller = new AbortController();
      abortRef.current = controller;
      startCopilotTurn(trimmed);

      try {
        await streamCopilotChat({
          apiBaseUrl: getResolvedApiBaseUrl(),
          workspaceId,
          message: trimmed,
          sessionId,
          activeFilters,
          chartContext: chartContext
            ? {
                chart_id: chartContext.chartId,
                title: chartContext.title,
                sql: chartContext.sql,
              }
            : null,
          signal: controller.signal,
          onEvent: (evt) => {
            switch (evt.event) {
              case "thinking":
                setCopilotStatus("Understanding your question…");
                break;
              case "query_executing":
                setCopilotStatus(
                  evt.data.mode === "root_cause"
                    ? "Breaking down key drivers…"
                    : evt.data.mode === "python"
                      ? "Running statistical check…"
                      : "Running verified database query…",
                );
                break;
              case "self_heal_retry":
                pushCopilotSelfHeal({
                  widgetId: evt.data.widget_id,
                  widgetKind: evt.data.widget_kind,
                  attempt: evt.data.attempt,
                  maxRetries: evt.data.max_retries,
                  error: evt.data.error,
                });
                break;
              case "root_cause_ready":
                setCopilotPendingDrivers(evt.data.drivers);
                break;
              case "chart_ready":
                pushCopilotPendingChart(evt.data.chart);
                break;
              case "token":
                appendCopilotToken(evt.data.delta);
                break;
              case "turn_complete":
                completeCopilotTurn(evt.data.turn);
                break;
              case "error":
                failCopilotTurn(evt.data.message);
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
          failCopilotTurn("Connect an AI provider to continue with Ask AI.");
          void getAiSettingsStatus()
            .then((nextStatus) => setAiStatus(nextStatus))
            .catch(() => undefined);
          setOpen(false);
          openAiSetup("ask_ai");
          return;
        }
        const msg =
          err instanceof SSEStreamError ? err.message : "Failed reaching Copilot endpoint.";
        failCopilotTurn(msg);
        toast.error(msg);
      }
    },
    [
      activeFilters,
      aiStatus,
      appendCopilotToken,
      chartContext,
      completeCopilotTurn,
      failCopilotTurn,
      isStreaming,
      openAiSetup,
      pushCopilotPendingChart,
      pushCopilotSelfHeal,
      sessionId,
      setAiStatus,
      setCopilotPendingDrivers,
      setCopilotStatus,
      setOpen,
      startCopilotTurn,
      workspaceId,
    ],
  );

  const handleTogglePin = async (chart: ChartSpec) => {
    if (!workspaceId) {
      return;
    }
    const isPinned = pinnedCharts.some((c) => c.chart_id === chart.chart_id);
    setPinBusyId(chart.chart_id);
    try {
      if (isPinned) {
        await unpinChartWidget(workspaceId, chart.chart_id);
        removePinnedChart(chart.chart_id);
        toast.success(`Removed "${chart.title}" from Overview`);
      } else {
        await pinChartWidget(workspaceId, chart);
        addPinnedChart(chart);
        toast.success(`Pinned "${chart.title}" to Overview`);
      }
    } catch (err) {
      const msg = err instanceof ApiClientError ? err.message : "Pin update failed.";
      failCopilotTurn(msg);
      toast.error(msg);
    } finally {
      setPinBusyId(null);
    }
  };

  if (!workspaceId) {
    return null;
  }

  const totalRows = profileCleaned?.row_count ?? 0;
  const scopeLabel =
    activeFilters.length > 0
      ? `Filtered to ${activeFilters.map((f) => `${f.column} ${f.values[0] ?? ""}`).join(", ")}${
          filterStats ? ` · ${filterStats.matchedRows.toLocaleString()} rows` : ""
        }`
      : totalRows > 0
        ? `Analyzing all ${totalRows.toLocaleString()} rows`
        : "Analyzing active dataset";

  return (
    <Sheet open={open} onOpenChange={(next) => setOpen(next)}>
      <SheetContent
        side="right"
        className="flex w-full max-w-xl flex-col gap-0 border-line-strong bg-overlay p-0 text-ink sm:max-w-xl"
      >
        <SheetHeader className="border-b border-line px-5 py-4 text-left">
          <SheetTitle className="flex items-center gap-2 text-base font-semibold text-ink">
            <Sparkles className="size-4 text-accent-fg" aria-hidden="true" />
            <span>Ask AI</span>
          </SheetTitle>
          <SheetDescription className="text-xs text-ink-muted">
            Ask plain-English questions. Every answer checks real database queries.
          </SheetDescription>
        </SheetHeader>

        {/* Active Scope & Focused Chart Strip */}
        <div className="flex flex-wrap items-center gap-1.5 border-b border-line bg-surface px-5 py-2.5">
          <Badge
            variant="outline"
            className="rounded-[var(--c-badge-radius)] border-line bg-raised px-2 py-0.5 text-[11px] font-normal text-ink-secondary tabular-nums"
          >
            {scopeLabel}
          </Badge>

          {chartContext && (
            <span className="inline-flex items-center gap-1 rounded-[var(--c-badge-radius)] border border-line-strong bg-accent-subtle px-2 py-0.5 text-[11px] text-ink">
              <span>Chart: {chartContext.title}</span>
              <button
                type="button"
                onClick={clearChartContext}
                aria-label="Clear focused chart context"
                className="rounded-[2px] p-0.5 text-ink-muted hover:text-ink"
              >
                <X className="size-3" aria-hidden="true" />
              </button>
            </span>
          )}
        </div>

        <div className="flex flex-1 flex-col gap-3 overflow-y-auto overscroll-contain p-5">
          {chatTurns.length === 0 && !isStreaming && (
            <div className="flex flex-col gap-3 py-4">
              <p className="text-xs leading-relaxed text-ink-muted">
                Pick a starter question or type your own below. Every chart and number is verified
                before appearing.
              </p>
              <div className="flex flex-wrap gap-2">
                {starterQuestions.map((q) => (
                  <button
                    key={q}
                    type="button"
                    onClick={() => void handleSend(q)}
                    className="rounded-[var(--c-badge-radius)] border border-line bg-surface px-3 py-2 text-start text-xs text-ink-secondary transition-colors duration-150 hover:border-accent hover:bg-hover hover:text-ink"
                  >
                    {q}
                  </button>
                ))}
              </div>
            </div>
          )}

          {chatTurns.map((turn) => (
            <article
              key={turn.turn_id}
              className={
                turn.role === "user"
                  ? "ms-10 rounded-[var(--c-card-radius)] border border-line bg-raised px-4 py-3 text-xs text-ink"
                  : "me-4 rounded-[var(--c-card-radius)] border border-line bg-surface px-4 py-3 text-xs text-ink-secondary"
              }
            >
              <div className="mb-1.5 flex items-center justify-between gap-2">
                <span className="text-[11px] font-medium text-ink-muted">
                  {turn.role === "user" ? "You" : "Ask AI"}
                </span>
                {turn.role === "assistant" && turn.fact_check_status !== "not_applicable" && (
                  <Tooltip>
                    <TooltipTrigger asChild>
                      <Badge
                        variant="outline"
                        className={
                          turn.fact_check_status === "failed"
                            ? "cursor-default gap-1 rounded-[var(--c-badge-radius)] border-transparent bg-warning-subtle px-2 py-0.5 text-[10px] font-medium text-warning-fg"
                            : "cursor-default gap-1 rounded-[var(--c-badge-radius)] border-transparent bg-success-subtle px-2 py-0.5 text-[10px] font-medium text-success-fg"
                        }
                      >
                        <ShieldCheck className="size-3" aria-hidden="true" />
                        <span>
                          {turn.fact_check_status === "failed"
                            ? UX_COPY.badges.needsReview.label
                            : UX_COPY.badges.numbersVerified.label}
                        </span>
                      </Badge>
                    </TooltipTrigger>
                    <TooltipContent>
                      {turn.fact_check_status === "failed"
                        ? UX_COPY.badges.needsReview.tooltip
                        : UX_COPY.badges.numbersVerified.tooltip}
                    </TooltipContent>
                  </Tooltip>
                )}
              </div>

              <p className="whitespace-pre-wrap leading-relaxed text-ink">{turn.message}</p>

              {turn.root_cause_drivers && turn.root_cause_drivers.length > 0 && (
                <DriverTable drivers={turn.root_cause_drivers} />
              )}

              {(turn.inline_charts ?? []).map((chart) => {
                const isPinned = pinnedCharts.some((c) => c.chart_id === chart.chart_id);
                return (
                  <div
                    key={chart.chart_id}
                    className="mt-3 rounded-[var(--c-control-radius)] border border-line bg-canvas p-3"
                  >
                    <div className="mb-2 flex items-start justify-between gap-2">
                      <div className="min-w-0">
                        <div className="truncate text-xs font-medium text-ink">{chart.title}</div>
                        {chart.subtitle && (
                          <div className="truncate text-[11px] text-ink-muted tabular-nums">
                            {chart.subtitle}
                          </div>
                        )}
                      </div>
                      <Tooltip>
                        <TooltipTrigger asChild>
                          <Button
                            type="button"
                            variant={isPinned ? "secondary" : "outline"}
                            size="xs"
                            disabled={pinBusyId === chart.chart_id}
                            onClick={() => void handleTogglePin(chart)}
                            className={
                              isPinned
                                ? "gap-1 border border-accent bg-accent-subtle text-accent-fg"
                                : "gap-1 border-line bg-raised text-ink-secondary hover:text-ink"
                            }
                          >
                            {isPinned ? (
                              <>
                                <PinOff className="size-3" aria-hidden="true" />
                                <span>Pinned</span>
                              </>
                            ) : (
                              <>
                                <Pin className="size-3" aria-hidden="true" />
                                <span>{UX_COPY.badges.pinToOverview.label}</span>
                              </>
                            )}
                          </Button>
                        </TooltipTrigger>
                        <TooltipContent>{UX_COPY.badges.pinToOverview.tooltip}</TooltipContent>
                      </Tooltip>
                    </div>
                    <EChartsCanvas spec={chart} height={210} />
                  </div>
                );
              })}

              {turn.role === "assistant" && <LineageAccordion turn={turn} />}
            </article>
          ))}

          {isStreaming && (
            <div className="me-4 rounded-[var(--c-card-radius)] border border-accent bg-surface px-4 py-3 text-xs">
              <div className="flex items-center gap-2 text-[11px] font-medium text-accent-fg">
                <Loader2 className="size-3.5 animate-spin" aria-hidden="true" />
                <span>{status ?? "Analyzing your data…"}</span>
              </div>
              {selfHeals.length > 0 && (
                <div className="mt-1.5 flex items-center gap-1 text-[11px] text-warning-fg">
                  <Wrench className="size-3" aria-hidden="true" />
                  Auto-repaired query ({selfHeals.length})
                </div>
              )}
              {pendingDrivers.length > 0 && <DriverTable drivers={pendingDrivers} />}
              {pendingCharts.map((c) => (
                <div key={c.chart_id} className="mt-2">
                  <EChartsCanvas spec={c} height={190} />
                </div>
              ))}
              {streamingText && <p className="mt-2 leading-relaxed text-ink">{streamingText}</p>}
            </div>
          )}

          {error && (
            <p
              role="alert"
              className="rounded-[var(--c-badge-radius)] bg-danger-subtle px-3 py-2 text-xs text-danger-fg"
            >
              {error}
            </p>
          )}
          <div ref={scrollEndRef} />
        </div>

        <form
          onSubmit={(e) => {
            e.preventDefault();
            void handleSend(input);
          }}
          className="flex items-center gap-2 border-t border-line bg-surface p-3.5"
        >
          <input
            type="text"
            value={input}
            onChange={(e) => setInput(e.target.value)}
            aria-label="Ask a question about your data"
            placeholder="Ask why a metric moved, compare segments, or request a chart…"
            className="min-h-[38px] flex-1 rounded-[var(--c-control-radius)] border border-line bg-raised px-3 text-xs text-ink placeholder:text-ink-muted focus:border-accent focus:outline-none"
          />
          <Button
            type="submit"
            size="sm"
            disabled={isStreaming || !input.trim()}
            aria-label="Send question to Copilot"
            className="h-[38px] gap-1.5 bg-accent px-3.5 text-xs font-medium text-on-accent hover:opacity-90"
          >
            <Send className="size-3.5" aria-hidden="true" />
            <span>Ask</span>
          </Button>
        </form>
      </SheetContent>
    </Sheet>
  );
}
