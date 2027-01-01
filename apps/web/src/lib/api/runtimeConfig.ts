"use client";

const DEFAULT_LOOPBACK_API = "http://127.0.0.1:8000";
const SESSION_STORAGE_ID_KEY = "apex_bi_session_id";
const BYOK_TAB_GEMINI_KEY = "apex_bi_byok_gemini_key";
const ENV_API_BASE_URL = (process.env.NEXT_PUBLIC_API_BASE_URL ?? "")
  .trim()
  .replace(/\/$/, "");

let runtimeApiOverride: string | null = null;
let detectedPublicMode = false;
const listeners = new Set<() => void>();

export function getOrCreateSessionId(): string | null {
  if (typeof window === "undefined") {
    return null;
  }
  try {
    const existing = window.localStorage.getItem(SESSION_STORAGE_ID_KEY);
    if (existing && /^[A-Za-z0-9_-]{16,64}$/.test(existing)) {
      return existing;
    }
    const bytes = new Uint8Array(16);
    window.crypto.getRandomValues(bytes);
    const hex = Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("");
    const id = `sess_${hex}`;
    window.localStorage.setItem(SESSION_STORAGE_ID_KEY, id);
    return id;
  } catch {
    return null;
  }
}

export function getSessionGeminiKey(): string | null {
  if (typeof window === "undefined") {
    return null;
  }
  try {
    const val = window.sessionStorage.getItem(BYOK_TAB_GEMINI_KEY);
    return val && val.trim().length >= 16 ? val.trim() : null;
  } catch {
    return null;
  }
}

export function setSessionGeminiKey(key: string | null): void {
  if (typeof window === "undefined") {
    return;
  }
  try {
    if (key && key.trim()) {
      window.sessionStorage.setItem(BYOK_TAB_GEMINI_KEY, key.trim());
    } else {
      window.sessionStorage.removeItem(BYOK_TAB_GEMINI_KEY);
    }
  } catch {
    // Ignore storage quota / privacy mode failures.
  }
  notifyListeners();
}

export function setDetectedPublicMode(flag: boolean): void {
  if (detectedPublicMode !== flag) {
    detectedPublicMode = flag;
    notifyListeners();
  }
}

export function isPublicMode(): boolean {
  return detectedPublicMode;
}

export function buildApiHeaders(includeByok = false): Record<string, string> {
  const headers: Record<string, string> = {};
  const sessionId = getOrCreateSessionId();
  if (sessionId) {
    headers["X-Apex-Session"] = sessionId;
  }
  if (includeByok && detectedPublicMode) {
    const byok = getSessionGeminiKey();
    if (byok) {
      headers["X-Apex-Gemini-Key"] = byok;
    }
  }
  return headers;
}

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
