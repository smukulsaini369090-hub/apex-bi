"use client";

import { useCallback, useSyncExternalStore } from "react";
import { Moon, Sun } from "lucide-react";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { UX_COPY } from "@/lib/uxCopy";

type ThemeMode = "oled" | "light";

const STORAGE_KEY = "apex-bi-theme";
const THEME_EVENT = "apex-bi-theme-change";

function getSystemTheme(): ThemeMode {
  if (typeof window === "undefined") {
    return "oled";
  }
  return window.matchMedia("(prefers-color-scheme: dark)").matches ? "oled" : "light";
}

function readThemeSnapshot(): ThemeMode {
  if (typeof document === "undefined") {
    return "oled";
  }
  const attr = document.documentElement.dataset.theme;
  if (attr === "light" || attr === "oled") {
    return attr;
  }
  return getSystemTheme();
}

function subscribeTheme(onStoreChange: () => void): () => void {
  if (typeof window === "undefined") {
    return () => undefined;
  }
  const mql = window.matchMedia("(prefers-color-scheme: dark)");
  const onStorage = (event: StorageEvent) => {
    if (event.key === STORAGE_KEY) {
      const next = event.newValue === "light" || event.newValue === "oled"
        ? event.newValue
        : getSystemTheme();
      document.documentElement.dataset.theme = next;
      onStoreChange();
    }
  };
  const onCustom = () => onStoreChange();
  const onMedia = () => {
    try {
      const saved = window.localStorage.getItem(STORAGE_KEY);
      if (saved !== "light" && saved !== "oled") {
        document.documentElement.dataset.theme = getSystemTheme();
        onStoreChange();
      }
    } catch {
      document.documentElement.dataset.theme = getSystemTheme();
      onStoreChange();
    }
  };

  window.addEventListener("storage", onStorage);
  window.addEventListener(THEME_EVENT, onCustom);
  mql.addEventListener("change", onMedia);
  return () => {
    window.removeEventListener("storage", onStorage);
    window.removeEventListener(THEME_EVENT, onCustom);
    mql.removeEventListener("change", onMedia);
  };
}

export function ThemeToggle() {
  const theme = useSyncExternalStore(
    subscribeTheme,
    readThemeSnapshot,
    (): ThemeMode => "oled",
  );

  const handleToggle = useCallback(() => {
    const next: ThemeMode = theme === "oled" ? "light" : "oled";
    document.documentElement.dataset.theme = next;
    try {
      window.localStorage.setItem(STORAGE_KEY, next);
    } catch {
      // Storage unavailable (private browsing); dataset still switches cleanly.
    }
    window.dispatchEvent(new Event(THEME_EVENT));
  }, [theme]);

  const isOled = theme === "oled";

  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <button
          type="button"
          onClick={handleToggle}
          aria-label={isOled ? UX_COPY.header.themeToLight.label : UX_COPY.header.themeToOled.label}
          className="no-print inline-flex min-h-[34px] shrink-0 whitespace-nowrap items-center gap-2 rounded-[var(--c-control-radius)] border border-line bg-surface px-2.5 py-1.5 text-xs font-medium text-ink transition-colors duration-150 hover:bg-hover active:bg-active"
        >
          {isOled ? (
            <>
              <Sun className="size-3.5 text-accent-fg" aria-hidden="true" />
              <span className="hidden min-[1360px]:inline">Porcelain Light</span>
            </>
          ) : (
            <>
              <Moon className="size-3.5 text-accent-fg" aria-hidden="true" />
              <span className="hidden min-[1360px]:inline">Obsidian OLED</span>
            </>
          )}
        </button>
      </TooltipTrigger>
      <TooltipContent>
        {isOled ? UX_COPY.header.themeToLight.tooltip : UX_COPY.header.themeToOled.tooltip}
      </TooltipContent>
    </Tooltip>
  );
}
