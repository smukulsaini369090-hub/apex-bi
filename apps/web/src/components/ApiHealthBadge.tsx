"use client";

import { useCallback, useEffect, useState, useSyncExternalStore } from "react";
import { RefreshCw, Server } from "lucide-react";
import { HealthResponseSchema, type HealthResponse } from "@apex-bi/contracts";
import {
  buildApiHeaders,
  getApiBaseUrl,
  getRuntimeApiSnapshot,
  isHostedPreviewMode,
  setDetectedPublicMode,
  subscribeApiConfig,
} from "@/lib/api/runtimeConfig";
import { useWorkspaceStore } from "@/store/workspaceStore";

type FetchState =
  | { status: "idle_preview" }
  | { status: "loading" }
  | { status: "ready"; data: HealthResponse }
  | { status: "error"; message: string };

async function fetchHealthState(baseUrl: string, signal: AbortSignal): Promise<FetchState> {
  try {
    const response = await fetch(`${baseUrl}/health`, {
      method: "GET",
      headers: { Accept: "application/json", ...buildApiHeaders(false) },
      signal,
      cache: "no-store",
    });
    const publicHdr = response.headers.get("X-Apex-Public-Mode");
    if (publicHdr === "true" || publicHdr === "false") {
      setDetectedPublicMode(publicHdr === "true");
    }
    if (!response.ok) {
      return {
        status: "error",
        message: `API responded with HTTP ${response.status}.`,
      };
    }
    const rawJson: unknown = await response.json();
    const parsed = HealthResponseSchema.safeParse(rawJson);
    if (!parsed.success) {
      return {
        status: "error",
        message: "API health payload failed contract validation.",
      };
    }
    return { status: "ready", data: parsed.data };
  } catch {
    return {
      status: "error",
      message: "API unreachable on local endpoint. Start apps/api via scripts/dev.ps1.",
    };
  }
}

export function ApiHealthBadge() {
  const runtimeSnap = useSyncExternalStore(
    subscribeApiConfig,
    getRuntimeApiSnapshot,
    () => "http://127.0.0.1:8000|live",
  );
  const hostedPreview = runtimeSnap.endsWith("|preview");
  const apiBaseUrl = runtimeSnap.split("|")[0] ?? getApiBaseUrl();
  const [state, setState] = useState<FetchState>(() =>
    hostedPreview ? { status: "idle_preview" } : { status: "loading" },
  );
  const aiStatus = useWorkspaceStore((s) => s.aiStatus);

  const handleProbe = useCallback(async () => {
    if (isHostedPreviewMode()) {
      setState({ status: "idle_preview" });
      return;
    }
    setState({ status: "loading" });
    const controller = new AbortController();
    const timeoutId = window.setTimeout(() => controller.abort(), 5000);
    try {
      const nextState = await fetchHealthState(getApiBaseUrl(), controller.signal);
      setState(nextState);
    } finally {
      window.clearTimeout(timeoutId);
    }
  }, []);

  useEffect(() => {
    if (isHostedPreviewMode()) {
      return;
    }
    const controller = new AbortController();
    const timeoutId = window.setTimeout(() => controller.abort(), 5000);
    let active = true;

    fetchHealthState(getApiBaseUrl(), controller.signal)
      .then((nextState) => {
        if (active) {
          setState(nextState);
        }
      })
      .finally(() => {
        window.clearTimeout(timeoutId);
      });

    return () => {
      active = false;
      controller.abort();
      window.clearTimeout(timeoutId);
    };
  }, [runtimeSnap]);

  const effectiveState: FetchState = hostedPreview ? { status: "idle_preview" } : state;

  return (
    <div className="rounded-[var(--c-card-radius)] border border-line bg-surface p-4 shadow-[var(--s-shadow-card)]">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex min-w-0 items-center gap-2.5">
          <Server className="size-4 shrink-0 text-accent-fg" aria-hidden="true" />
          <div className="min-w-0">
            <h2 className="text-sm font-medium text-ink">
              {hostedPreview ? "Backend Connection" : "Local API Connectivity"}
            </h2>
            <p className="truncate font-mono text-xs text-ink-muted">
              {hostedPreview ? "No remote backend configured (hosted preview)" : `${apiBaseUrl}/health`}
            </p>
          </div>
        </div>

        <button
          type="button"
          onClick={() => void handleProbe()}
          className="no-print inline-flex min-h-[34px] items-center gap-1.5 rounded-[var(--c-control-radius)] border border-line bg-raised px-2.5 py-1 text-xs font-medium text-ink-secondary transition-colors duration-150 hover:bg-hover hover:text-ink"
        >
          <RefreshCw
            className={effectiveState.status === "loading" ? "size-3.5 animate-spin" : "size-3.5"}
            aria-hidden="true"
          />
          <span>Probe</span>
        </button>
      </div>

      <div className="mt-4 border-t border-line pt-3">
        {effectiveState.status === "idle_preview" && (
          <div className="flex items-center justify-between gap-3 rounded-[var(--c-badge-radius)] bg-accent-subtle px-3 py-2 text-xs text-ink">
            <span>
              Viewing hosted UI preview. Run locally with Start APEX BI or connect a cloud API URL above.
            </span>
            <span className="shrink-0 font-mono uppercase text-ink-secondary">Preview</span>
          </div>
        )}

        {effectiveState.status === "loading" && (
          <p className="font-mono text-xs text-ink-muted">Probing local FastAPI backend…</p>
        )}

        {effectiveState.status === "error" && (
          <div className="flex items-start justify-between gap-3 rounded-[var(--c-badge-radius)] bg-warning-subtle px-3 py-2 text-xs text-warning-fg">
            <span>{effectiveState.message}</span>
            <span className="shrink-0 font-mono uppercase">Offline</span>
          </div>
        )}

        {effectiveState.status === "ready" && (
          <dl className="grid grid-cols-2 gap-3 sm:grid-cols-4">
            <div>
              <dt className="text-[11px] uppercase tracking-wider text-ink-muted">Status</dt>
              <dd className="mt-0.5 inline-flex items-center gap-1.5 font-mono text-xs font-medium text-success-fg">
                <span className="size-1.5 rounded-full bg-success-fg" aria-hidden="true" />
                {effectiveState.data.status.toUpperCase()}
              </dd>
            </div>
            <div>
              <dt className="text-[11px] uppercase tracking-wider text-ink-muted">Version</dt>
              <dd className="mt-0.5 font-mono text-xs text-ink tabular-nums">
                {effectiveState.data.version}
              </dd>
            </div>
            <div>
              <dt className="text-[11px] uppercase tracking-wider text-ink-muted">LLM Provider</dt>
              <dd className="mt-0.5 font-mono text-xs text-ink">
                {aiStatus
                  ? aiStatus.provider === "none"
                    ? "offline"
                    : aiStatus.provider
                  : effectiveState.data.llm_provider}
              </dd>
            </div>
            <div>
              <dt className="text-[11px] uppercase tracking-wider text-ink-muted">Storage</dt>
              <dd className="mt-0.5 font-mono text-xs text-ink">
                {effectiveState.data.workspace_root_writable ? "Writable" : "Read-only"}
              </dd>
            </div>
          </dl>
        )}
      </div>
    </div>
  );
}
