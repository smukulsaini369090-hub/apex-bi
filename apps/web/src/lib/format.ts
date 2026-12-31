import type { JsonScalar } from "@apex-bi/contracts";

export type MetricFormat =
  | "number"
  | "compact_number"
  | "currency"
  | "percentage"
  | "duration"
  | "ratio";

const COMPACT_FMT = new Intl.NumberFormat("en-US", {
  notation: "compact",
  maximumFractionDigits: 2,
});

const NUMBER_FMT = new Intl.NumberFormat("en-US", {
  maximumFractionDigits: 2,
});

const INT_FMT = new Intl.NumberFormat("en-US", {
  maximumFractionDigits: 0,
});

export function formatCurrency(
  value: number,
  currencyCode?: string | null,
  compact = false,
): string {
  const code = currencyCode && /^[A-Z]{3}$/.test(currencyCode) ? currencyCode : "USD";
  try {
    return new Intl.NumberFormat("en-US", {
      style: "currency",
      currency: code,
      notation: compact && Math.abs(value) >= 1_000 ? "compact" : "standard",
      maximumFractionDigits: compact && Math.abs(value) >= 1_000 ? 2 : Math.abs(value) >= 1000 ? 0 : 2,
    }).format(value);
  } catch {
    return COMPACT_FMT.format(value);
  }
}

export function formatMetricValue(
  value: number | string | null | undefined,
  format: MetricFormat,
  options?: { currencyCode?: string | null; compact?: boolean },
): string {
  if (value === null || value === undefined) {
    return "—";
  }
  if (typeof value === "string") {
    return value;
  }
  if (!Number.isFinite(value)) {
    return "—";
  }

  switch (format) {
    case "currency":
      return formatCurrency(value, options?.currencyCode, options?.compact ?? false);
    case "compact_number":
      return COMPACT_FMT.format(value);
    case "percentage": {
      const scaled = Math.abs(value) <= 1 && value !== 0 ? value * 100 : value;
      return `${NUMBER_FMT.format(scaled)}%`;
    }
    case "ratio":
      return `${NUMBER_FMT.format(value)}x`;
    case "duration":
      if (Math.abs(value) >= 1000) {
        return `${NUMBER_FMT.format(value / 1000)}s`;
      }
      return `${NUMBER_FMT.format(value)}ms`;
    case "number":
    default:
      if (options?.compact && Math.abs(value) >= 10_000) {
        return COMPACT_FMT.format(value);
      }
      return Number.isInteger(value) ? INT_FMT.format(value) : NUMBER_FMT.format(value);
  }
}

export function formatBytes(bytes: number): string {
  if (bytes < 1024) {
    return `${bytes} B`;
  }
  if (bytes < 1024 * 1024) {
    return `${(bytes / 1024).toFixed(1)} KB`;
  }
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

export function formatDurationMs(ms: number): string {
  if (!Number.isFinite(ms)) {
    return "—";
  }
  if (ms >= 1000) {
    return `${(ms / 1000).toFixed(2)}s`;
  }
  return `${ms.toFixed(1)}ms`;
}

function escapeCsvCell(value: JsonScalar | undefined): string {
  if (value === null || value === undefined) {
    return "";
  }
  const str = String(value);
  if (/[",\r\n]/.test(str)) {
    return `"${str.replaceAll('"', '""')}"`;
  }
  return str;
}

export function buildCsvFromRows(
  rows: ReadonlyArray<Record<string, JsonScalar>>,
  preferredColumns?: ReadonlyArray<string>,
): string {
  if (rows.length === 0) {
    return "";
  }
  const firstRow = rows[0];
  const columns =
    preferredColumns && preferredColumns.length > 0
      ? [...preferredColumns]
      : firstRow
        ? Object.keys(firstRow)
        : [];
  const lines = [columns.map((c) => escapeCsvCell(c)).join(",")];
  for (const row of rows) {
    lines.push(columns.map((col) => escapeCsvCell(row[col])).join(","));
  }
  return lines.join("\n");
}

export function triggerDownload(filename: string, href: string): void {
  const anchor = document.createElement("a");
  anchor.href = href;
  anchor.download = filename;
  anchor.rel = "noopener";
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
}

export function downloadCsvRows(
  filename: string,
  rows: ReadonlyArray<Record<string, JsonScalar>>,
  preferredColumns?: ReadonlyArray<string>,
): void {
  const csv = buildCsvFromRows(rows, preferredColumns);
  const blob = new Blob([csv], { type: "text/csv;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  try {
    triggerDownload(filename.endsWith(".csv") ? filename : `${filename}.csv`, url);
  } finally {
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
}

export function sanitizeFilenameBase(name: string): string {
  return name.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "") || "chart";
}
