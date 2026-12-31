"use client";

import { useSyncExternalStore } from "react";
import {
  CircleCheckIcon,
  InfoIcon,
  Loader2Icon,
  OctagonXIcon,
  TriangleAlertIcon,
} from "lucide-react";
import { Toaster as Sonner, type ToasterProps } from "sonner";

type SonnerTheme = "light" | "dark";

const THEME_EVENT = "apex-bi-theme-change";

function readSonnerTheme(): SonnerTheme {
  if (typeof document === "undefined") {
    return "dark";
  }
  return document.documentElement.dataset.theme === "light" ? "light" : "dark";
}

function subscribeSonnerTheme(onStoreChange: () => void): () => void {
  if (typeof window === "undefined") {
    return () => undefined;
  }
  window.addEventListener(THEME_EVENT, onStoreChange);
  window.addEventListener("storage", onStoreChange);
  return () => {
    window.removeEventListener(THEME_EVENT, onStoreChange);
    window.removeEventListener("storage", onStoreChange);
  };
}

function readIsMobileViewport(): boolean {
  if (typeof window === "undefined") {
    return false;
  }
  return window.innerWidth < 640;
}

function subscribeViewport(onStoreChange: () => void): () => void {
  if (typeof window === "undefined") {
    return () => undefined;
  }
  window.addEventListener("resize", onStoreChange);
  return () => window.removeEventListener("resize", onStoreChange);
}

const Toaster = ({ theme: themeProp, ...props }: ToasterProps) => {
  const activeTheme = useSyncExternalStore(
    subscribeSonnerTheme,
    readSonnerTheme,
    (): SonnerTheme => "dark",
  );
  const isMobile = useSyncExternalStore(
    subscribeViewport,
    readIsMobileViewport,
    () => false,
  );
  const resolvedTheme: NonNullable<ToasterProps["theme"]> = themeProp ?? activeTheme;

  return (
    <Sonner
      theme={resolvedTheme}
      position={isMobile ? "top-center" : "bottom-right"}
      expand={!isMobile}
      visibleToasts={isMobile ? 1 : 3}
      className="toaster group"
      toastOptions={{
        classNames: {
          toast: "border border-line-strong bg-overlay text-ink shadow-[var(--s-shadow-card)]",
          title: "text-ink font-medium",
          description: "!text-ink-secondary",
          actionButton: "bg-accent text-on-accent",
          cancelButton: "bg-raised text-ink-secondary",
        },
      }}
      icons={{
        success: <CircleCheckIcon className="size-4" aria-hidden="true" />,
        info: <InfoIcon className="size-4" aria-hidden="true" />,
        warning: <TriangleAlertIcon className="size-4" aria-hidden="true" />,
        error: <OctagonXIcon className="size-4" aria-hidden="true" />,
        loading: <Loader2Icon className="size-4 animate-spin" aria-hidden="true" />,
      }}
      style={
        {
          "--normal-bg": "var(--s-surface-overlay)",
          "--normal-text": "var(--s-fg-primary)",
          "--normal-border": "var(--s-border-subtle)",
          "--border-radius": "var(--c-control-radius)",
        } as React.CSSProperties
      }
      {...props}
    />
  );
};

export { Toaster };
