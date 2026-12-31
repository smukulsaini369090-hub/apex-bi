"use client";

import { ExternalLink, Loader2, Server, Terminal } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";
import { HealthResponseSchema } from "@apex-bi/contracts";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  setRuntimeApiBaseUrl,
  validateBackendUrl,
} from "@/lib/api/runtimeConfig";

const GITHUB_REPO_URL = "https://github.com/smukulsaini369090-hub/apex-bi";
const GITHUB_RELEASE_URL = "https://github.com/smukulsaini369090-hub/apex-bi/releases/tag/v1.0.0";

export function HostedPreviewBanner({
  onConnected,
}: {
  onConnected: (url: string) => void;
}) {
  const [urlInput, setUrlInput] = useState("");
  const [connecting, setConnecting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleConnect = async (event: React.FormEvent) => {
    event.preventDefault();
    setError(null);
    const checked = validateBackendUrl(urlInput);
    if (!checked.ok) {
      setError(checked.error);
      return;
    }

    setConnecting(true);
    const controller = new AbortController();
    const timeoutId = window.setTimeout(() => controller.abort(), 7000);
    try {
      const resp = await fetch(`${checked.url}/health`, {
        method: "GET",
        headers: { Accept: "application/json" },
        cache: "no-store",
        signal: controller.signal,
      });
      if (!resp.ok) {
        setError(`Backend responded with HTTP ${resp.status}. Verify /health is reachable.`);
        return;
      }
      const parsed = HealthResponseSchema.safeParse(await resp.json());
      if (!parsed.success) {
        setError("Endpoint responded, but payload did not match APEX BI /health contract.");
        return;
      }
      setRuntimeApiBaseUrl(checked.url);
      toast.success("Connected to APEX BI backend", {
        description: `API ${parsed.data.version} · ${parsed.data.llm_provider}`,
      });
      onConnected(checked.url);
    } catch {
      setError("Could not reach /health on that URL. Check CORS origins and TLS.");
    } finally {
      window.clearTimeout(timeoutId);
      setConnecting(false);
    }
  };

  return (
    <section
      aria-label="Hosted preview local engine notice"
      className="flex flex-col gap-5 rounded-[var(--c-card-radius)] border border-line-strong bg-surface p-5 shadow-[var(--s-shadow-card)] sm:p-6"
    >
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="flex items-start gap-3">
          <div className="flex size-10 shrink-0 items-center justify-center rounded-[var(--c-control-radius)] border border-line bg-accent-subtle">
            <Server className="size-5 text-accent-fg" aria-hidden="true" />
          </div>
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <h2 className="text-sm font-semibold text-ink sm:text-base">
                Local Analytics Engine Required (or Connect Cloud API)
              </h2>
              <Badge
                variant="outline"
                className="rounded-[var(--c-badge-radius)] border-line bg-accent-subtle px-2 py-0.5 text-[10px] font-medium text-ink"
              >
                Hosted Preview
              </Badge>
            </div>
            <p className="mt-1 max-w-2xl text-xs leading-relaxed text-ink-secondary">
              This Vercel deployment hosts the Next.js 16 interface. All DuckDB queries, Polars
              profiling, and Python analytics run on the FastAPI engine so your data stays private
              and fast with zero server upload limits.
            </p>
          </div>
        </div>
      </div>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        {/* Option 1: 1-Click Local Quickstart */}
        <div className="flex flex-col justify-between gap-3 rounded-[var(--c-control-radius)] border border-line bg-canvas p-4">
          <div className="flex flex-col gap-2">
            <div className="flex items-center gap-2 text-xs font-medium text-ink">
              <Terminal className="size-3.5 text-accent-fg" aria-hidden="true" />
              <span>Run locally in 1 click (Recommended)</span>
            </div>
            <p className="text-xs leading-relaxed text-ink-muted">
              Clone the repository or download <span className="font-mono text-ink-secondary">v1.0.0</span>,
              then launch <span className="font-mono text-ink-secondary">Start APEX BI.bat</span> (Windows),{" "}
              <span className="font-mono text-ink-secondary">Start APEX BI.command</span> (macOS/Linux),
              or run <span className="font-mono text-ink-secondary">docker compose up</span>.
            </p>
          </div>
          <div className="flex flex-wrap gap-2">
            <Button
              asChild
              size="sm"
              className="h-8 gap-1.5 bg-accent px-3 text-xs font-medium text-on-accent hover:opacity-90"
            >
              <a href={GITHUB_RELEASE_URL} target="_blank" rel="noopener noreferrer">
                <span>Download v1.0.0</span>
                <ExternalLink className="size-3" aria-hidden="true" />
              </a>
            </Button>
            <Button
              asChild
              variant="outline"
              size="sm"
              className="h-8 gap-1.5 border-line bg-raised px-3 text-xs text-ink-secondary hover:bg-hover hover:text-ink"
            >
              <a href={GITHUB_REPO_URL} target="_blank" rel="noopener noreferrer">
                <span>GitHub Repository</span>
                <ExternalLink className="size-3" aria-hidden="true" />
              </a>
            </Button>
          </div>
        </div>

        {/* Option 2: Connect Remote Cloud Backend URL */}
        <form
          onSubmit={(e) => void handleConnect(e)}
          className="flex flex-col justify-between gap-3 rounded-[var(--c-control-radius)] border border-line bg-canvas p-4"
        >
          <div className="flex flex-col gap-2">
            <label
              htmlFor="hosted-api-url"
              className="text-xs font-medium text-ink"
            >
              Connect a deployed FastAPI backend (in-session)
            </label>
            <p className="text-xs leading-relaxed text-ink-muted">
              Already deployed <span className="font-mono text-ink-secondary">apps/api</span> on
              Render, Railway, Fly.io, or a VPS? Paste its URL below, or set{" "}
              <span className="font-mono text-ink-secondary">NEXT_PUBLIC_API_BASE_URL</span> in Vercel.
            </p>
            <div className="flex flex-col gap-2 sm:flex-row">
              <input
                id="hosted-api-url"
                type="url"
                inputMode="url"
                value={urlInput}
                onChange={(e) => setUrlInput(e.target.value)}
                placeholder="https://apex-bi-api.onrender.com"
                className="h-9 flex-1 rounded-[var(--c-control-radius)] border border-line bg-surface px-3 font-mono text-xs text-ink placeholder:text-ink-muted focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
              />
              <Button
                type="submit"
                disabled={connecting}
                className="h-9 shrink-0 gap-1.5 bg-raised px-3 text-xs font-medium text-ink border border-line-strong hover:bg-hover"
              >
                {connecting && <Loader2 className="size-3.5 animate-spin" aria-hidden="true" />}
                <span>{connecting ? "Checking…" : "Connect"}</span>
              </Button>
            </div>
            {error && (
              <p role="alert" className="text-[11px] text-danger-fg">
                {error}
              </p>
            )}
          </div>
        </form>
      </div>
    </section>
  );
}
