export type ThemeMode = "oled" | "light";

export interface ChartThemeTokens {
  mode: ThemeMode;
  canvasBg: string;
  surfaceBg: string;
  overlayBg: string;
  inkPrimary: string;
  inkSecondary: string;
  inkMuted: string;
  lineSubtle: string;
  lineStrong: string;
  accent: string;
  success: string;
  warning: string;
  danger: string;
  palette: [string, string, string, string, string];
  fontSans: string;
  fontMono: string;
}

export const DEFAULT_OLED_TOKENS: ChartThemeTokens = {
  mode: "oled",
  canvasBg: "oklch(0 0 0)",
  surfaceBg: "oklch(0.1462 0.0064 285.58)",
  overlayBg: "oklch(0.2122 0.0137 285.17)",
  inkPrimary: "oklch(0.9707 0.0027 286.35)",
  inkSecondary: "oklch(0.773 0.0141 286.07)",
  inkMuted: "oklch(0.65 0.0147 285.98)",
  lineSubtle: "oklch(0.2386 0.0152 285.19)",
  lineStrong: "oklch(0.3063 0.0215 285.06)",
  accent: "oklch(0.7148 0.1257 215.22)",
  success: "oklch(0.6959 0.1491 162.48)",
  warning: "oklch(0.7686 0.1647 70.08)",
  danger: "oklch(0.645 0.2154 16.44)",
  palette: [
    "oklch(0.7148 0.1257 215.22)",
    "oklch(0.6959 0.1491 162.48)",
    "oklch(0.7686 0.1647 70.08)",
    "oklch(0.645 0.2154 16.44)",
    "oklch(0.6056 0.2189 292.72)",
  ],
  fontSans: "Inter, ui-sans-serif, system-ui, sans-serif",
  fontMono: "JetBrains Mono, ui-monospace, SFMono-Regular, monospace",
};

export const DEFAULT_LIGHT_TOKENS: ChartThemeTokens = {
  mode: "light",
  canvasBg: "oklch(0.982 0.0041 91.45)",
  surfaceBg: "oklch(1 0 0)",
  overlayBg: "oklch(1 0 0)",
  inkPrimary: "oklch(0.1969 0.0101 276.49)",
  inkSecondary: "oklch(0.4184 0.0168 276.67)",
  inkMuted: "oklch(0.519 0.0159 276.82)",
  lineSubtle: "oklch(0.9185 0.0096 93.58)",
  lineStrong: "oklch(0.8422 0.0157 90.25)",
  accent: "oklch(0.52 0.118 218)",
  success: "oklch(0.47 0.13 162)",
  warning: "oklch(0.5 0.14 68)",
  danger: "oklch(0.5 0.195 18)",
  palette: [
    "oklch(0.52 0.118 218)",
    "oklch(0.47 0.13 162)",
    "oklch(0.5 0.14 68)",
    "oklch(0.5 0.195 18)",
    "oklch(0.47 0.195 292)",
  ],
  fontSans: "Inter, ui-sans-serif, system-ui, sans-serif",
  fontMono: "JetBrains Mono, ui-monospace, SFMono-Regular, monospace",
};

/**
 * Resolves a CSS custom property value through the browser's native color engine
 * (no raw hex/rgb/hsl literals in source) so ECharts Canvas always receives a valid color.
 */
function resolveCssVar(name: string, fallback: string): string {
  if (typeof window === "undefined" || typeof document === "undefined") {
    return fallback;
  }
  const raw = window.getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  if (!raw) {
    return fallback;
  }
  return raw;
}

export function resolveActiveThemeMode(): ThemeMode {
  if (typeof document === "undefined") {
    return "oled";
  }
  const attr = document.documentElement.dataset.theme;
  if (attr === "light" || attr === "oled") {
    return attr;
  }
  if (typeof window !== "undefined" && window.matchMedia("(prefers-color-scheme: dark)").matches) {
    return "oled";
  }
  return "light";
}

export function resolveChartThemeTokens(explicitMode?: ThemeMode): ChartThemeTokens {
  const mode = explicitMode ?? resolveActiveThemeMode();
  const base = mode === "light" ? DEFAULT_LIGHT_TOKENS : DEFAULT_OLED_TOKENS;
  if (typeof window === "undefined") {
    return base;
  }

  return {
    mode,
    canvasBg: resolveCssVar("--s-surface-canvas", base.canvasBg),
    surfaceBg: resolveCssVar("--s-surface-base", base.surfaceBg),
    overlayBg: resolveCssVar("--s-surface-overlay", base.overlayBg),
    inkPrimary: resolveCssVar("--s-fg-primary", base.inkPrimary),
    inkSecondary: resolveCssVar("--s-fg-secondary", base.inkSecondary),
    inkMuted: resolveCssVar("--s-fg-muted", base.inkMuted),
    lineSubtle: resolveCssVar("--s-border-subtle", base.lineSubtle),
    lineStrong: resolveCssVar("--s-border-strong", base.lineStrong),
    accent: resolveCssVar("--s-accent-solid", base.accent),
    success: resolveCssVar("--s-success-fg", base.success),
    warning: resolveCssVar("--s-warning-fg", base.warning),
    danger: resolveCssVar("--s-danger-fg", base.danger),
    palette: [
      resolveCssVar("--s-viz-1", base.palette[0]),
      resolveCssVar("--s-viz-2", base.palette[1]),
      resolveCssVar("--s-viz-3", base.palette[2]),
      resolveCssVar("--s-viz-4", base.palette[3]),
      resolveCssVar("--s-viz-5", base.palette[4]),
    ],
    fontSans: resolveCssVar("--font-inter", base.fontSans),
    fontMono: resolveCssVar("--font-jetbrains-mono", base.fontMono),
  };
}
