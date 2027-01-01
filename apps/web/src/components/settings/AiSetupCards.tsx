"use client";

import type { AISettingsStatus, AISettingsTestResult } from "@apex-bi/contracts";
import {
  AlertCircle,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  ClipboardPaste,
  ExternalLink,
  Eye,
  EyeOff,
  KeyRound,
  Loader2,
  Plus,
  RefreshCw,
  Server,
  ShieldCheck,
  Sparkles,
  Trash2,
  Unplug,
  WifiOff,
} from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  ApiClientError,
  disconnectAiSettings,
  saveAiSettings,
  testAiSettings,
} from "@/lib/api/client";
import { isPublicMode, setSessionGeminiKey } from "@/lib/api/runtimeConfig";
import { useWorkspaceStore } from "@/store/workspaceStore";

const LOCAL_PRESETS = [
  { id: "litellm", label: "LiteLLM", url: "http://localhost:4000/v1" },
  { id: "ollama", label: "Ollama", url: "http://localhost:11434/v1" },
  { id: "lmstudio", label: "LM Studio", url: "http://localhost:1234/v1" },
  { id: "custom", label: "Custom HTTPS", url: "https://" },
] as const;

const OFFLINE_FEATURES = [
  "Upload & Auto-Clean",
  "Data Quality Score",
  "1M-Row Data Explorer",
  "Forecasting & Anomalies",
  "What-If Simulator",
  "CSV / Excel / Parquet Exports",
] as const;

function providerDisplayName(provider: AISettingsStatus["provider"]): string {
  if (provider === "gemini") {
    return "Google Gemini";
  }
  if (provider === "openai_compat") {
    return "Local AI / Custom Router";
  }
  return "Offline Analytics Mode";
}

interface AiSetupCardsProps {
  onConnected?: (status: AISettingsStatus) => void;
  onContinueOffline?: () => void;
  compact?: boolean;
}

export function AiSetupCards({ onConnected, onContinueOffline, compact = false }: AiSetupCardsProps) {
  const aiStatus = useWorkspaceStore((s) => s.aiStatus);
  const setAiStatus = useWorkspaceStore((s) => s.setAiStatus);
  const dismissOfflineBanner = useWorkspaceStore((s) => s.dismissOfflineBanner);

  const [showPicker, setShowPicker] = useState(false);

  // Connected state management controls
  const [editFastModel, setEditFastModel] = useState(aiStatus?.fast_model ?? "");
  const [editReasoningModel, setEditReasoningModel] = useState(aiStatus?.reasoning_model ?? "");
  const [manageBusy, setManageBusy] = useState(false);
  const [manageTestResult, setManageTestResult] = useState<AISettingsTestResult | null>(null);

  // Card 1: Google Gemini state
  const [primaryKey, setPrimaryKey] = useState("");
  const [showPrimaryKey, setShowPrimaryKey] = useState(false);
  const [backupKeys, setBackupKeys] = useState<string[]>([]);
  const [showBackups, setShowBackups] = useState(false);
  const [showGeminiModels, setShowGeminiModels] = useState(false);
  const [geminiFast, setGeminiFast] = useState("");
  const [geminiReasoning, setGeminiReasoning] = useState("");
  const [geminiBusy, setGeminiBusy] = useState(false);
  const [geminiResult, setGeminiResult] = useState<AISettingsTestResult | null>(null);
  const [geminiError, setGeminiError] = useState<string | null>(null);

  // Card 2: OpenAI-compatible router state
  const [routerUrl, setRouterUrl] = useState("http://localhost:11434/v1");
  const [routerKey, setRouterKey] = useState("");
  const [showRouterKey, setShowRouterKey] = useState(false);
  const [routerFast, setRouterFast] = useState("");
  const [routerReasoning, setRouterReasoning] = useState("");
  const [routerModels, setRouterModels] = useState<string[]>([]);
  const [routerBusy, setRouterBusy] = useState(false);
  const [routerResult, setRouterResult] = useState<AISettingsTestResult | null>(null);
  const [routerError, setRouterError] = useState<string | null>(null);

  const isConnected = Boolean(aiStatus?.ai_features_ready);

  const handlePaste = async (setter: (value: string) => void) => {
    try {
      if (!navigator.clipboard?.readText) {
        toast.info("Press Ctrl+V to paste directly into the field.");
        return;
      }
      const clipText = await navigator.clipboard.readText();
      const trimmed = clipText.trim();
      if (!trimmed) {
        toast.info("Clipboard is empty. Copy your key first, then click Paste.");
        return;
      }
      setter(trimmed);
      toast.success("Pasted from clipboard");
    } catch {
      toast.info("Browser blocked clipboard access — press Ctrl+V inside the field.");
    }
  };

  const clearGeminiInputs = () => {
    setPrimaryKey("");
    setBackupKeys([]);
    setShowPrimaryKey(false);
  };

  const handleConnectGemini = async () => {
    const keys = [primaryKey, ...backupKeys].map((k) => k.trim()).filter(Boolean);
    if (keys.length === 0) {
      setGeminiError("Paste your Google Gemini API key first.");
      return;
    }
    setGeminiError(null);
    setGeminiResult(null);
    setGeminiBusy(true);
    try {
      const testRes = await testAiSettings({
        provider: "gemini",
        api_keys: keys,
        ...(geminiFast.trim() ? { fast_model: geminiFast.trim() } : {}),
        ...(geminiReasoning.trim() ? { reasoning_model: geminiReasoning.trim() } : {}),
      });
      setGeminiResult(testRes);
      if (!testRes.ok) {
        return;
      }
      const perKey = testRes.per_key_results;
      const validKeys =
        perKey && perKey.length === keys.length
          ? keys.filter((_, idx) => perKey[idx]?.status === "valid")
          : keys;
      const keysToSave = validKeys.length > 0 ? validKeys : keys;
      const skippedCount = keys.length - keysToSave.length;
      const chosenFast = geminiFast.trim() || testRes.recommended_fast_model || undefined;
      const chosenReasoning =
        geminiReasoning.trim() || testRes.recommended_reasoning_model || chosenFast;
      if (isPublicMode()) {
        const primaryKey = keysToSave[0] ?? "";
        setSessionGeminiKey(primaryKey);
        const masked =
          primaryKey.length > 8
            ? `${primaryKey.slice(0, 4)}...${primaryKey.slice(-4)}`
            : "****";
        const tabStatus: AISettingsStatus = {
          status: "connected",
          source: "frontend",
          provider: "gemini",
          masked_keys: [masked],
          key_count: 1,
          base_url: null,
          fast_model: chosenFast ?? null,
          reasoning_model: chosenReasoning ?? null,
          available_models: testRes.detected_models ?? [],
          offline_features_ready: true,
          ai_features_ready: true,
        };
        clearGeminiInputs();
        setAiStatus(tabStatus);
        setEditFastModel(tabStatus.fast_model ?? "");
        setEditReasoningModel(tabStatus.reasoning_model ?? "");
        setShowPicker(false);
        toast.success("Google Gemini connected for this tab", {
          description: "Key is stored only in browser session memory and never saved on the server.",
        });
        onConnected?.(tabStatus);
        return;
      }
      const saved = await saveAiSettings({
        provider: "gemini",
        api_keys: keysToSave,
        ...(chosenFast ? { fast_model: chosenFast } : {}),
        ...(chosenReasoning ? { reasoning_model: chosenReasoning } : {}),
        keep_existing_keys: false,
      });
      clearGeminiInputs();
      setAiStatus(saved);
      setEditFastModel(saved.fast_model ?? "");
      setEditReasoningModel(saved.reasoning_model ?? "");
      setShowPicker(false);
      toast.success("Google Gemini connected", {
        description:
          skippedCount > 0
            ? `Saved ${saved.key_count ?? 1} valid key(s) and skipped ${skippedCount} invalid key(s).`
            : `${saved.key_count ?? 1} key(s) saved locally and active immediately.`,
      });
      onConnected?.(saved);
    } catch (err) {
      setGeminiError(
        err instanceof ApiClientError ? err.message : "Could not test Gemini key. Check local API.",
      );
    } finally {
      setGeminiBusy(false);
    }
  };

  const handleConnectRouter = async () => {
    const cleanUrl = routerUrl.trim();
    if (!cleanUrl) {
      setRouterError("Enter a router Base URL or choose a preset.");
      return;
    }
    setRouterError(null);
    setRouterResult(null);
    setRouterBusy(true);
    try {
      const keys = routerKey.trim() ? [routerKey.trim()] : [];
      const testRes = await testAiSettings({
        provider: "openai_compat",
        base_url: cleanUrl,
        api_keys: keys,
        ...(routerFast.trim() ? { fast_model: routerFast.trim() } : {}),
        ...(routerReasoning.trim() ? { reasoning_model: routerReasoning.trim() } : {}),
      });
      setRouterResult(testRes);
      if (testRes.detected_models && testRes.detected_models.length > 0) {
        setRouterModels(testRes.detected_models);
      }
      if (!testRes.ok) {
        return;
      }
      const chosenFast = routerFast.trim() || testRes.recommended_fast_model || undefined;
      const chosenReasoning =
        routerReasoning.trim() || testRes.recommended_reasoning_model || chosenFast;
      const saved = await saveAiSettings({
        provider: "openai_compat",
        base_url: cleanUrl,
        api_keys: keys,
        ...(chosenFast ? { fast_model: chosenFast } : {}),
        ...(chosenReasoning ? { reasoning_model: chosenReasoning } : {}),
        keep_existing_keys: false,
      });
      setRouterKey("");
      setShowRouterKey(false);
      setAiStatus(saved);
      setEditFastModel(saved.fast_model ?? "");
      setEditReasoningModel(saved.reasoning_model ?? "");
      setShowPicker(false);
      toast.success("Router connected", {
        description: `Active model: ${saved.fast_model ?? "detected"}. Zero restart required.`,
      });
      onConnected?.(saved);
    } catch (err) {
      setRouterError(
        err instanceof ApiClientError ? err.message : "Could not connect to router endpoint.",
      );
    } finally {
      setRouterBusy(false);
    }
  };

  const handleSaveModelUpdates = async () => {
    if (!aiStatus || aiStatus.provider === "none") {
      return;
    }
    setManageBusy(true);
    try {
      const saved = await saveAiSettings({
        provider: aiStatus.provider,
        ...(aiStatus.base_url ? { base_url: aiStatus.base_url } : {}),
        ...(editFastModel.trim() ? { fast_model: editFastModel.trim() } : {}),
        ...(editReasoningModel.trim() ? { reasoning_model: editReasoningModel.trim() } : {}),
        keep_existing_keys: true,
      });
      setAiStatus(saved);
      toast.success("Models updated", {
        description: "Changes took effect immediately.",
      });
    } catch (err) {
      toast.error(err instanceof ApiClientError ? err.message : "Failed to update models.");
    } finally {
      setManageBusy(false);
    }
  };

  const handleRetestActive = async () => {
    if (!aiStatus || aiStatus.provider === "none") {
      return;
    }
    setManageBusy(true);
    setManageTestResult(null);
    try {
      const res = await testAiSettings({
        provider: aiStatus.provider,
        ...(aiStatus.base_url ? { base_url: aiStatus.base_url } : {}),
        ...(aiStatus.fast_model ? { fast_model: aiStatus.fast_model } : {}),
        ...(aiStatus.reasoning_model ? { reasoning_model: aiStatus.reasoning_model } : {}),
      });
      setManageTestResult(res);
      if (res.ok) {
        toast.success(res.headline);
      } else {
        toast.error(res.headline);
      }
    } catch (err) {
      toast.error(err instanceof ApiClientError ? err.message : "Re-test failed.");
    } finally {
      setManageBusy(false);
    }
  };

  const handleDisconnect = async () => {
    setManageBusy(true);
    try {
      if (isPublicMode()) {
        setSessionGeminiKey(null);
        const offlineStatus: AISettingsStatus = {
          status: "offline_mode",
          source: "none",
          provider: "none",
          masked_keys: [],
          key_count: 0,
          base_url: null,
          fast_model: null,
          reasoning_model: null,
          available_models: [],
          offline_features_ready: true,
          ai_features_ready: false,
        };
        setAiStatus(offlineStatus);
        setManageTestResult(null);
        setShowPicker(false);
        toast.success("Cleared browser-tab Gemini key.");
        return;
      }
      const next = await disconnectAiSettings();
      setAiStatus(next);
      setManageTestResult(null);
      setShowPicker(false);
      toast.success(
        next.ai_features_ready
          ? "Removed saved UI keys (reverted to .env configuration)"
          : "Disconnected — running in Offline Analytics Mode",
      );
    } catch (err) {
      toast.error(err instanceof ApiClientError ? err.message : "Failed to disconnect provider.");
    } finally {
      setManageBusy(false);
    }
  };

  const handleContinueOffline = () => {
    dismissOfflineBanner();
    onContinueOffline?.();
    toast.info("Continuing in Offline Analytics Mode");
  };

  if (isConnected && aiStatus && !showPicker) {
    const modelOptions = Array.from(
      new Set([
        ...(aiStatus.available_models ?? []),
        ...(aiStatus.fast_model ? [aiStatus.fast_model] : []),
        ...(aiStatus.reasoning_model ? [aiStatus.reasoning_model] : []),
      ]),
    );
    return (
      <div className="flex flex-col gap-5 rounded-[var(--c-card-radius)] border border-line bg-surface p-5">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="flex items-start gap-3">
            <div className="flex size-10 shrink-0 items-center justify-center rounded-[var(--c-control-radius)] border border-line bg-raised">
              <ShieldCheck className="size-5 text-success-fg" aria-hidden="true" />
            </div>
            <div>
              <div className="flex flex-wrap items-center gap-2">
                <h2 className="text-base font-semibold text-ink">
                  {providerDisplayName(aiStatus.provider)}
                </h2>
                <Badge
                  variant="outline"
                  className="rounded-[var(--c-badge-radius)] border-transparent bg-success-subtle px-2 py-0.5 text-[10px] font-medium text-success-fg"
                >
                  {aiStatus.source === "env" ? "Configured via .env" : "Connected"}
                </Badge>
              </div>
              <p className="mt-1 text-xs text-ink-muted">
                All secrets stay masked on this machine. Changes take effect immediately with zero
                restart.
              </p>
            </div>
          </div>

          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={() => {
              setEditFastModel(aiStatus.fast_model ?? "");
              setEditReasoningModel(aiStatus.reasoning_model ?? "");
              setShowPicker(true);
            }}
            className="border-line bg-raised text-xs text-ink-secondary hover:bg-hover hover:text-ink"
          >
            Update Keys / Switch Provider
          </Button>
        </div>

        <div className="grid gap-4 border-t border-line pt-4 sm:grid-cols-2">
          <div className="flex flex-col gap-2">
            <span className="text-[11px] font-medium uppercase tracking-wider text-ink-muted">
              Saved Keys (Masked)
            </span>
            {aiStatus.masked_keys && aiStatus.masked_keys.length > 0 ? (
              <div className="flex flex-wrap gap-1.5">
                {aiStatus.masked_keys.map((masked, idx) => (
                  <Badge
                    key={`${masked}-${idx}`}
                    variant="outline"
                    className="rounded-[var(--c-badge-radius)] border-line bg-raised font-mono text-[11px] text-ink tabular-nums"
                    translate="no"
                  >
                    {masked}
                  </Badge>
                ))}
              </div>
            ) : (
              <p className="text-xs text-ink-muted">No API key required (local router).</p>
            )}
            {aiStatus.base_url && (
              <p className="font-mono text-[11px] text-ink-secondary">{aiStatus.base_url}</p>
            )}
          </div>

          <div className="grid gap-3">
            <label className="flex flex-col gap-1 text-xs">
              <span className="text-[11px] font-medium text-ink-muted">Fast Model</span>
              {modelOptions.length > 1 ? (
                <select
                  aria-label="Fast model"
                  value={editFastModel || aiStatus.fast_model || ""}
                  onChange={(e) => setEditFastModel(e.target.value)}
                  className="h-9 rounded-[var(--c-control-radius)] border border-line bg-raised px-2.5 text-xs text-ink focus-visible:border-accent focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                >
                  {modelOptions.map((m) => (
                    <option key={m} value={m} className="bg-surface text-ink">
                      {m}
                    </option>
                  ))}
                </select>
              ) : (
                <input
                  type="text"
                  aria-label="Fast model"
                  value={editFastModel || aiStatus.fast_model || ""}
                  onChange={(e) => setEditFastModel(e.target.value)}
                  className="h-9 rounded-[var(--c-control-radius)] border border-line bg-raised px-2.5 font-mono text-xs text-ink focus-visible:border-accent focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                />
              )}
            </label>

            <label className="flex flex-col gap-1 text-xs">
              <span className="text-[11px] font-medium text-ink-muted">Reasoning Model</span>
              {modelOptions.length > 1 ? (
                <select
                  aria-label="Reasoning model"
                  value={editReasoningModel || aiStatus.reasoning_model || ""}
                  onChange={(e) => setEditReasoningModel(e.target.value)}
                  className="h-9 rounded-[var(--c-control-radius)] border border-line bg-raised px-2.5 text-xs text-ink focus-visible:border-accent focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                >
                  {modelOptions.map((m) => (
                    <option key={m} value={m} className="bg-surface text-ink">
                      {m}
                    </option>
                  ))}
                </select>
              ) : (
                <input
                  type="text"
                  aria-label="Reasoning model"
                  value={editReasoningModel || aiStatus.reasoning_model || ""}
                  onChange={(e) => setEditReasoningModel(e.target.value)}
                  className="h-9 rounded-[var(--c-control-radius)] border border-line bg-raised px-2.5 font-mono text-xs text-ink focus-visible:border-accent focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                />
              )}
            </label>
          </div>
        </div>

        {manageTestResult && (
          <div
            role="status"
            className={
              manageTestResult.ok
                ? "rounded-[var(--c-badge-radius)] border border-line bg-success-subtle px-3 py-2 text-xs text-success-fg"
                : "rounded-[var(--c-badge-radius)] border border-line bg-danger-subtle px-3 py-2 text-xs text-danger-fg"
            }
          >
            <p className="font-medium">{manageTestResult.headline}</p>
            {manageTestResult.guidance && (
              <p className="mt-0.5 text-ink-secondary">{manageTestResult.guidance}</p>
            )}
          </div>
        )}

        <div className="flex flex-wrap items-center justify-between gap-2 border-t border-line pt-4">
          <div className="flex flex-wrap gap-2">
            <Button
              type="button"
              size="sm"
              disabled={manageBusy}
              onClick={() => void handleSaveModelUpdates()}
              className="gap-1.5 bg-accent text-xs font-medium text-on-accent hover:opacity-90"
            >
              {manageBusy && <Loader2 className="size-3.5 animate-spin" aria-hidden="true" />}
              <span>Save Models</span>
            </Button>
            <Button
              type="button"
              variant="outline"
              size="sm"
              disabled={manageBusy}
              onClick={() => void handleRetestActive()}
              className="gap-1.5 border-line bg-raised text-xs text-ink-secondary hover:bg-hover hover:text-ink"
            >
              <RefreshCw className="size-3.5" aria-hidden="true" />
              <span>Re-test</span>
            </Button>
          </div>

          <Button
            type="button"
            variant="outline"
            size="sm"
            disabled={manageBusy}
            onClick={() => void handleDisconnect()}
            className="gap-1.5 border-line bg-surface text-xs text-danger-fg hover:bg-danger-subtle"
          >
            <Unplug className="size-3.5" aria-hidden="true" />
            <span>
              {aiStatus.source === "env" ? "Reset UI Override" : "Disconnect"}
            </span>
          </Button>
        </div>
      </div>
    );
  }

  return (
    <div className="flex flex-col gap-4">
      {showPicker && isConnected && (
        <div className="flex items-center justify-between">
          <p className="text-xs text-ink-muted">
            Switch provider or replace stored keys below.
          </p>
          <Button
            type="button"
            variant="ghost"
            size="sm"
            onClick={() => setShowPicker(false)}
            className="h-8 text-xs text-ink-secondary hover:bg-hover hover:text-ink"
          >
            Back to Connected View
          </Button>
        </div>
      )}

      <div
        className={
          compact
            ? "grid grid-cols-1 gap-4 lg:grid-cols-3"
            : "grid grid-cols-1 gap-4 xl:grid-cols-3"
        }
      >
        {/* Card 1: Google Gemini */}
        <section
          aria-labelledby="ai-card-gemini-title"
          className="flex flex-col gap-4 rounded-[var(--c-card-radius)] border border-line bg-surface p-5"
        >
          <div className="flex flex-wrap items-start justify-between gap-2">
            <div className="flex min-w-0 items-center gap-2.5">
              <div className="flex size-8 shrink-0 items-center justify-center rounded-[var(--c-control-radius)] border border-line bg-raised">
                <Sparkles className="size-4 text-accent-fg" aria-hidden="true" />
              </div>
              <div className="min-w-0">
                <h2
                  id="ai-card-gemini-title"
                  className="whitespace-nowrap text-sm font-semibold text-ink"
                >
                  Google Gemini
                </h2>
                <p className="whitespace-nowrap text-[11px] text-ink-muted">Free tier · Fast setup</p>
              </div>
            </div>
            <Badge
              variant="outline"
              className="shrink-0 whitespace-nowrap rounded-[var(--c-badge-radius)] border-line bg-accent-subtle px-2 py-0.5 text-[10px] font-medium text-ink"
            >
              Recommended
            </Badge>
          </div>

          <a
            href="https://aistudio.google.com/apikey"
            target="_blank"
            rel="noopener noreferrer"
            className="inline-flex min-h-[34px] items-center justify-center gap-1.5 rounded-[var(--c-control-radius)] border border-line-strong bg-raised px-3 text-xs font-medium text-ink transition-colors duration-150 hover:bg-hover"
          >
            <span>Get Free Gemini API Key</span>
            <ExternalLink className="size-3.5" aria-hidden="true" />
          </a>

          <ol className="flex flex-col gap-1 text-[11px] text-ink-muted">
            <li className="tabular-nums">1. Open Google AI Studio and create a free key.</li>
            <li className="tabular-nums">2. Copy the key and paste it below.</li>
            <li className="tabular-nums">3. Click Test &amp; Connect — zero restart needed.</li>
          </ol>

          <div className="flex flex-col gap-1.5">
            <label htmlFor="gemini-primary-key" className="text-[11px] font-medium text-ink-secondary">
              API Key
            </label>
            <div className="flex items-center gap-1.5">
              <input
                id="gemini-primary-key"
                name="gemini_api_key"
                type={showPrimaryKey ? "text" : "password"}
                autoComplete="off"
                spellCheck={false}
                value={primaryKey}
                onChange={(e) => setPrimaryKey(e.target.value)}
                placeholder="Paste AIza… or AQ.… key"
                className="min-w-0 flex-1 rounded-[var(--c-control-radius)] border border-line bg-raised px-2.5 py-2 font-mono text-xs text-ink placeholder:text-ink-muted focus-visible:border-accent focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
              />
              <Button
                type="button"
                variant="outline"
                size="icon-sm"
                aria-label={showPrimaryKey ? "Hide Gemini API key" : "Show Gemini API key"}
                onClick={() => setShowPrimaryKey((v) => !v)}
                className="border-line bg-raised text-ink-muted hover:bg-hover hover:text-ink"
              >
                {showPrimaryKey ? (
                  <EyeOff className="size-3.5" aria-hidden="true" />
                ) : (
                  <Eye className="size-3.5" aria-hidden="true" />
                )}
              </Button>
              <Button
                type="button"
                variant="outline"
                size="icon-sm"
                aria-label="Paste Gemini API key from clipboard"
                onClick={() => void handlePaste(setPrimaryKey)}
                className="border-line bg-raised text-ink-muted hover:bg-hover hover:text-ink"
              >
                <ClipboardPaste className="size-3.5" aria-hidden="true" />
              </Button>
            </div>
          </div>

          <div className="flex flex-col gap-2">
            <button
              type="button"
              aria-expanded={showBackups}
              onClick={() => setShowBackups((v) => !v)}
              className="flex items-center justify-between text-[11px] font-medium text-ink-secondary hover:text-ink"
            >
              <span>+ Add backup keys (auto-rotates on 429)</span>
              {showBackups ? (
                <ChevronUp className="size-3.5" aria-hidden="true" />
              ) : (
                <ChevronDown className="size-3.5" aria-hidden="true" />
              )}
            </button>
            {showBackups && (
              <div className="flex flex-col gap-2 pt-1">
                {backupKeys.map((val, idx) => (
                  <div key={idx} className="flex items-center gap-1.5">
                    <input
                      type={showPrimaryKey ? "text" : "password"}
                      spellCheck={false}
                      autoComplete="off"
                      aria-label={`Backup Gemini API key ${idx + 1}`}
                      value={val}
                      onChange={(e) =>
                        setBackupKeys((prev) =>
                          prev.map((item, i) => (i === idx ? e.target.value : item)),
                        )
                      }
                      placeholder={`Backup key ${idx + 1}…`}
                      className="min-w-0 flex-1 rounded-[var(--c-control-radius)] border border-line bg-raised px-2.5 py-1.5 font-mono text-xs text-ink placeholder:text-ink-muted focus-visible:border-accent focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                    />
                    <Button
                      type="button"
                      variant="outline"
                      size="icon-sm"
                      aria-label={`Remove backup key ${idx + 1}`}
                      onClick={() =>
                        setBackupKeys((prev) => prev.filter((_, i) => i !== idx))
                      }
                      className="border-line bg-raised text-ink-muted hover:bg-hover hover:text-danger-fg"
                    >
                      <Trash2 className="size-3.5" aria-hidden="true" />
                    </Button>
                  </div>
                ))}
                {backupKeys.length < 4 && (
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    onClick={() => setBackupKeys((prev) => [...prev, ""])}
                    className="h-8 gap-1 border-line bg-raised text-xs text-ink-secondary hover:bg-hover hover:text-ink"
                  >
                    <Plus className="size-3.5" aria-hidden="true" />
                    <span>Add backup key</span>
                  </Button>
                )}
              </div>
            )}
          </div>

          <div className="flex flex-col gap-2">
            <button
              type="button"
              aria-expanded={showGeminiModels}
              onClick={() => setShowGeminiModels((v) => !v)}
              className="flex items-center justify-between text-[11px] font-medium text-ink-secondary hover:text-ink"
            >
              <span>Advanced: Choose Models</span>
              {showGeminiModels ? (
                <ChevronUp className="size-3.5" aria-hidden="true" />
              ) : (
                <ChevronDown className="size-3.5" aria-hidden="true" />
              )}
            </button>
            {showGeminiModels && (
              <div className="grid gap-2 pt-1">
                <label className="flex flex-col gap-1 text-[11px] text-ink-muted">
                  <span>Fast model (auto-picked if blank)</span>
                  <input
                    type="text"
                    value={geminiFast}
                    onChange={(e) => setGeminiFast(e.target.value)}
                    placeholder="gemini-3.5-flash-lite"
                    className="h-8 rounded-[var(--c-control-radius)] border border-line bg-raised px-2.5 font-mono text-xs text-ink placeholder:text-ink-muted focus-visible:border-accent focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                  />
                </label>
                <label className="flex flex-col gap-1 text-[11px] text-ink-muted">
                  <span>Reasoning model (auto-picked if blank)</span>
                  <input
                    type="text"
                    value={geminiReasoning}
                    onChange={(e) => setGeminiReasoning(e.target.value)}
                    placeholder="Auto-best available"
                    className="h-8 rounded-[var(--c-control-radius)] border border-line bg-raised px-2.5 font-mono text-xs text-ink placeholder:text-ink-muted focus-visible:border-accent focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                  />
                </label>
              </div>
            )}
          </div>

          {geminiError && (
            <div
              role="alert"
              className="flex items-start gap-2 rounded-[var(--c-badge-radius)] bg-danger-subtle px-2.5 py-2 text-xs text-danger-fg"
            >
              <AlertCircle className="mt-0.5 size-3.5 shrink-0" aria-hidden="true" />
              <span>{geminiError}</span>
            </div>
          )}

          {geminiResult && (
            <div
              role="status"
              className={
                geminiResult.ok
                  ? "flex flex-col gap-2 rounded-[var(--c-badge-radius)] border border-line bg-success-subtle px-3 py-2 text-xs text-success-fg"
                  : "flex flex-col gap-2 rounded-[var(--c-badge-radius)] border border-line bg-danger-subtle px-3 py-2 text-xs text-danger-fg"
              }
            >
              <p className="font-medium">{geminiResult.headline}</p>
              {geminiResult.guidance && (
                <p className="text-[11px] text-ink-secondary">{geminiResult.guidance}</p>
              )}
              {geminiResult.per_key_results && geminiResult.per_key_results.length > 0 && (
                <ul className="flex flex-col gap-1">
                  {geminiResult.per_key_results.map((item, idx) => (
                    <li
                      key={`${item.masked_preview}-${idx}`}
                      className="flex items-center justify-between gap-2 font-mono text-[10px] tabular-nums"
                    >
                      <span className="text-ink">{item.masked_preview}</span>
                      <span
                        className={
                          item.status === "valid"
                            ? "text-success-fg"
                            : item.status === "rate_limited"
                              ? "text-warning-fg"
                              : "text-danger-fg"
                        }
                      >
                        {item.status === "valid" ? "Verified" : item.status.replace("_", " ")}
                      </span>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          )}

          <Button
            type="button"
            disabled={geminiBusy}
            onClick={() => void handleConnectGemini()}
            className="mt-auto gap-1.5 bg-accent text-xs font-medium text-on-accent hover:opacity-90"
          >
            {geminiBusy ? (
              <Loader2 className="size-3.5 animate-spin" aria-hidden="true" />
            ) : (
              <KeyRound className="size-3.5" aria-hidden="true" />
            )}
            <span>{geminiBusy ? "Testing key…" : "Test & Connect"}</span>
          </Button>
        </section>

        {/* Card 2: Local AI / Custom Router */}
        <section
          aria-labelledby="ai-card-router-title"
          className="flex flex-col gap-4 rounded-[var(--c-card-radius)] border border-line bg-surface p-5"
        >
          <div className="flex items-center gap-2.5">
            <div className="flex size-8 shrink-0 items-center justify-center rounded-[var(--c-control-radius)] border border-line bg-raised">
              <Server className="size-4 text-accent-fg" aria-hidden="true" />
            </div>
            <div>
              <h2 id="ai-card-router-title" className="text-sm font-semibold text-ink">
                Local AI / Custom Router
              </h2>
              <p className="text-[11px] text-ink-muted">Ollama, LM Studio, LiteLLM, HTTPS</p>
            </div>
          </div>

          <div className="flex flex-wrap gap-1.5" role="group" aria-label="Router presets">
            {LOCAL_PRESETS.map((preset) => {
              const active = routerUrl === preset.url;
              return (
                <button
                  key={preset.id}
                  type="button"
                  onClick={() => setRouterUrl(preset.url)}
                  className={
                    active
                      ? "rounded-[var(--c-badge-radius)] border border-accent bg-accent-subtle px-2.5 py-1 text-[11px] font-medium text-ink"
                      : "rounded-[var(--c-badge-radius)] border border-line bg-raised px-2.5 py-1 text-[11px] text-ink-secondary transition-colors duration-150 hover:bg-hover hover:text-ink"
                  }
                >
                  {preset.label}
                </button>
              );
            })}
          </div>

          <label className="flex flex-col gap-1.5 text-[11px] font-medium text-ink-secondary">
            <span>Base URL</span>
            <input
              type="url"
              name="router_base_url"
              autoComplete="url"
              spellCheck={false}
              value={routerUrl}
              onChange={(e) => setRouterUrl(e.target.value)}
              placeholder="http://localhost:11434/v1"
              className="rounded-[var(--c-control-radius)] border border-line bg-raised px-2.5 py-2 font-mono text-xs text-ink placeholder:text-ink-muted focus-visible:border-accent focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
            />
          </label>

          <div className="flex flex-col gap-1.5">
            <label htmlFor="router-api-key" className="text-[11px] font-medium text-ink-secondary">
              API Key (optional for local)
            </label>
            <div className="flex items-center gap-1.5">
              <input
                id="router-api-key"
                name="router_api_key"
                type={showRouterKey ? "text" : "password"}
                autoComplete="off"
                spellCheck={false}
                value={routerKey}
                onChange={(e) => setRouterKey(e.target.value)}
                placeholder="Optional Bearer token"
                className="min-w-0 flex-1 rounded-[var(--c-control-radius)] border border-line bg-raised px-2.5 py-2 font-mono text-xs text-ink placeholder:text-ink-muted focus-visible:border-accent focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
              />
              <Button
                type="button"
                variant="outline"
                size="icon-sm"
                aria-label={showRouterKey ? "Hide router API key" : "Show router API key"}
                onClick={() => setShowRouterKey((v) => !v)}
                className="border-line bg-raised text-ink-muted hover:bg-hover hover:text-ink"
              >
                {showRouterKey ? (
                  <EyeOff className="size-3.5" aria-hidden="true" />
                ) : (
                  <Eye className="size-3.5" aria-hidden="true" />
                )}
              </Button>
              <Button
                type="button"
                variant="outline"
                size="icon-sm"
                aria-label="Paste router API key from clipboard"
                onClick={() => void handlePaste(setRouterKey)}
                className="border-line bg-raised text-ink-muted hover:bg-hover hover:text-ink"
              >
                <ClipboardPaste className="size-3.5" aria-hidden="true" />
              </Button>
            </div>
          </div>

          {routerModels.length > 0 && (
            <div className="grid gap-2">
              <label className="flex flex-col gap-1 text-[11px] text-ink-muted">
                <span>Fast Model</span>
                <select
                  aria-label="Detected fast model"
                  value={routerFast || routerModels[0] || ""}
                  onChange={(e) => setRouterFast(e.target.value)}
                  className="h-8 rounded-[var(--c-control-radius)] border border-line bg-raised px-2 text-xs text-ink focus-visible:border-accent focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                >
                  {routerModels.map((m) => (
                    <option key={m} value={m} className="bg-surface text-ink">
                      {m}
                    </option>
                  ))}
                </select>
              </label>
              <label className="flex flex-col gap-1 text-[11px] text-ink-muted">
                <span>Reasoning Model</span>
                <select
                  aria-label="Detected reasoning model"
                  value={routerReasoning || routerFast || routerModels[0] || ""}
                  onChange={(e) => setRouterReasoning(e.target.value)}
                  className="h-8 rounded-[var(--c-control-radius)] border border-line bg-raised px-2 text-xs text-ink focus-visible:border-accent focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                >
                  {routerModels.map((m) => (
                    <option key={m} value={m} className="bg-surface text-ink">
                      {m}
                    </option>
                  ))}
                </select>
              </label>
            </div>
          )}

          {routerError && (
            <div
              role="alert"
              className="flex items-start gap-2 rounded-[var(--c-badge-radius)] bg-danger-subtle px-2.5 py-2 text-xs text-danger-fg"
            >
              <AlertCircle className="mt-0.5 size-3.5 shrink-0" aria-hidden="true" />
              <span>{routerError}</span>
            </div>
          )}

          {routerResult && (
            <div
              role="status"
              className={
                routerResult.ok
                  ? "rounded-[var(--c-badge-radius)] border border-line bg-success-subtle px-3 py-2 text-xs text-success-fg"
                  : "rounded-[var(--c-badge-radius)] border border-line bg-danger-subtle px-3 py-2 text-xs text-danger-fg"
              }
            >
              <p className="font-medium">{routerResult.headline}</p>
              {routerResult.guidance && (
                <p className="mt-0.5 text-[11px] text-ink-secondary">{routerResult.guidance}</p>
              )}
            </div>
          )}

          <Button
            type="button"
            variant="outline"
            disabled={routerBusy}
            onClick={() => void handleConnectRouter()}
            className="mt-auto gap-1.5 border-line-strong bg-raised text-xs font-medium text-ink hover:bg-hover"
          >
            {routerBusy ? (
              <Loader2 className="size-3.5 animate-spin" aria-hidden="true" />
            ) : (
              <Server className="size-3.5 text-accent-fg" aria-hidden="true" />
            )}
            <span>{routerBusy ? "Detecting models…" : "Detect Models & Connect"}</span>
          </Button>
        </section>

        {/* Card 3: Offline Analytics Mode */}
        <section
          aria-labelledby="ai-card-offline-title"
          className="flex flex-col gap-4 rounded-[var(--c-card-radius)] border border-line bg-surface p-5"
        >
          <div className="flex items-center gap-2.5">
            <div className="flex size-8 shrink-0 items-center justify-center rounded-[var(--c-control-radius)] border border-line bg-raised">
              <WifiOff className="size-4 text-ink-secondary" aria-hidden="true" />
            </div>
            <div>
              <h2 id="ai-card-offline-title" className="text-sm font-semibold text-ink">
                Offline Analytics Mode
              </h2>
              <p className="text-[11px] text-ink-muted">Zero keys · 100% local</p>
            </div>
          </div>

          <p className="text-xs leading-relaxed text-ink-secondary">
            Explore, clean, forecast, and export immediately without any account or API key. Connect
            AI anytime from the header.
          </p>

          <ul className="flex flex-col gap-1.5">
            {OFFLINE_FEATURES.map((feat) => (
              <li key={feat} className="flex items-center gap-2 text-xs text-ink-secondary">
                <CheckCircle2 className="size-3.5 shrink-0 text-success-fg" aria-hidden="true" />
                <span>{feat}</span>
              </li>
            ))}
          </ul>

          <Button
            type="button"
            variant="outline"
            onClick={handleContinueOffline}
            className="mt-auto border-line bg-raised text-xs font-medium text-ink hover:bg-hover"
          >
            Continue Offline
          </Button>
        </section>
      </div>
    </div>
  );
}
