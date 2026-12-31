"use client";

const DEFAULT_LOOPBACK_API = "http://127.0.0.1:8000";
const ENV_API_BASE_URL = (process.env.NEXT_PUBLIC_API_BASE_URL ?? "")
  .trim()
  .replace(/\/$/, "");

let runtimeApiOverride: string | null = null;
const listeners = new Set<() => void>();

function notifyListeners(): void {
  for (const fn of listeners) {
    fn();
  }
}

export function subscribeApiConfig(listener: () => void): () => void {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

export function isLoopbackUrl(url: string): boolean {
  try {
    const parsed = new URL(url);
    return (
      parsed.hostname === "localhost" ||
      parsed.hostname === "127.0.0.1" ||
      parsed.hostname === "[::1]"
    );
  } catch {
    return false;
  }
}

export function isHostedBrowserOrigin(): boolean {
  if (typeof window === "undefined") {
    return false;
  }
  const host = window.location.hostname;
  return host !== "localhost" && host !== "127.0.0.1" && host !== "[::1]";
}

export function getApiBaseUrl(): string {
  if (runtimeApiOverride) {
    return runtimeApiOverride;
  }
  if (ENV_API_BASE_URL && ENV_API_BASE_URL !== "https://example.invalid") {
    return ENV_API_BASE_URL;
  }
  return DEFAULT_LOOPBACK_API;
}

export function hasConfiguredRemoteBackend(): boolean {
  if (runtimeApiOverride) {
    return true;
  }
  if (!ENV_API_BASE_URL || ENV_API_BASE_URL === "https://example.invalid") {
    return false;
  }
  return !isLoopbackUrl(ENV_API_BASE_URL);
}

/**
 * True when running on a non-localhost hosted origin (e.g., Vercel) without a
 * remote FastAPI backend configured — prevents mixed-content/refused console spam.
 */
export function isHostedPreviewMode(): boolean {
  return isHostedBrowserOrigin() && !hasConfiguredRemoteBackend();
}

export function getRuntimeApiSnapshot(): string {
  return `${getApiBaseUrl()}|${isHostedPreviewMode() ? "preview" : "live"}`;
}

export function validateBackendUrl(rawInput: string): { ok: true; url: string } | { ok: false; error: string } {
  const trimmed = rawInput.trim().replace(/\/$/, "");
  if (!trimmed) {
    return { ok: false, error: "Enter a backend URL (for example https://your-api.onrender.com)." };
  }
  let parsed: URL;
  try {
    parsed = new URL(trimmed);
  } catch {
    return { ok: false, error: "That does not look like a valid URL." };
  }
  if (parsed.protocol !== "https:" && parsed.protocol !== "http:") {
    return { ok: false, error: "Only http:// and https:// URLs are supported." };
  }
  if (parsed.username || parsed.password) {
    return { ok: false, error: "Do not embed credentials inside the backend URL." };
  }
  if (parsed.protocol === "http:" && !isLoopbackUrl(trimmed)) {
    return { ok: false, error: "Remote backend URLs must use https://." };
  }
  return { ok: true, url: `${parsed.origin}${parsed.pathname}`.replace(/\/$/, "") };
}

export function setRuntimeApiBaseUrl(nextUrl: string | null): void {
  runtimeApiOverride = nextUrl ? nextUrl.trim().replace(/\/$/, "") : null;
  notifyListeners();
}
