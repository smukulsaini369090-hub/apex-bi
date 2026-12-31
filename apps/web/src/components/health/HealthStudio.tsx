"use client";

import type { CleaningStep, ColumnProfile, DataHealthReport } from "@apex-bi/contracts";
import {
  AlertCircle,
  CheckCircle2,
  Loader2,
  RotateCcw,
  ShieldCheck,
  SlidersHorizontal,
  Sparkles,
} from "lucide-react";
import { useMemo, useState } from "react";
import { toast } from "sonner";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Switch } from "@/components/ui/switch";
import {
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from "@/components/ui/tooltip";
import { ApiClientError, applyWorkspaceCleaning } from "@/lib/api/client";
import { formatDurationMs, formatMetricValue } from "@/lib/format";
import { UX_COPY } from "@/lib/uxCopy";
import { useWorkspaceStore } from "@/store/workspaceStore";

const DIMENSION_HELP: Record<string, { label: string; tip: string }> = {
  completeness: {
    label: "Completeness",
    tip: "Share of cells filled in without blank or missing values.",
  },
  consistency: {
    label: "Consistency",
    tip: "How uniform text casing, currency formats, and data types are.",
  },
  uniqueness: {
    label: "Uniqueness",
    tip: "Absence of repeated duplicate rows across the dataset.",
  },
  validity: {
    label: "Validity",
    tip: "Values that parse cleanly as numbers, dates, or valid categories.",
  },
  timeliness: {
    label: "Date Coverage",
    tip: "Continuity of dates and timestamps with minimal unexpected gaps.",
  },
};

const FRIENDLY_OP_LABELS: Record<string, string> = {
  drop_duplicates: "Remove exact duplicate rows",
  trim_whitespace: "Trim extra spaces",
  parse_currency: "Convert currency text to numbers",
  normalize_dates: "Standardize mixed dates",
  coerce_type: "Fix mismatched column types",
  impute_nulls: "Fill missing values safely",
  standardize_casing: "Unify text capitalization",
  flag_outliers: "Flag extreme outliers (keep rows)",
  drop_outliers: "Remove extreme outlier rows",
};

function HealthGauge({ health }: { health: DataHealthReport }) {
  const radius = 48;
  const circumference = 2 * Math.PI * radius;
  const clamped = Math.max(0, Math.min(100, health.overall_score));
  const offset = circumference - (clamped / 100) * circumference;
  const strokeVar =
    clamped >= 85
      ? "var(--s-success-fg)"
      : clamped >= 65
        ? "var(--s-warning-fg)"
        : "var(--s-danger-fg)";

  return (
    <div className="flex flex-col gap-5 sm:flex-row sm:items-center">
      <Tooltip>
        <TooltipTrigger asChild>
          <div className="relative size-28 shrink-0 cursor-default">
            <svg viewBox="0 0 120 120" className="size-full -rotate-90" aria-hidden="true">
              <circle
                cx="60"
                cy="60"
                r={radius}
                fill="none"
                stroke="var(--s-border-subtle)"
                strokeWidth="10"
              />
              <circle
                cx="60"
                cy="60"
                r={radius}
                fill="none"
                stroke={strokeVar}
                strokeWidth="10"
                strokeLinecap="round"
                strokeDasharray={circumference}
                strokeDashoffset={offset}
                className="transition-[stroke-dashoffset] duration-300"
              />
            </svg>
            <div className="absolute inset-0 flex flex-col items-center justify-center">
              <span className="text-2xl font-semibold text-ink tabular-nums">
                {clamped.toFixed(0)}
              </span>
              <span className="text-[10px] font-medium uppercase text-ink-muted">
                Grade {health.grade}
              </span>
            </div>
          </div>
        </TooltipTrigger>
        <TooltipContent>{UX_COPY.badges.dataQualityScore.tooltip}</TooltipContent>
      </Tooltip>

      <div className="flex min-w-0 flex-1 flex-col gap-2.5">
        {health.dimensions.map((dim) => {
          const info = DIMENSION_HELP[dim.name] ?? {
            label: dim.name,
            tip: dim.summary,
          };
          return (
            <Tooltip key={dim.name}>
              <TooltipTrigger asChild>
                <div className="flex cursor-default flex-col gap-1">
                  <div className="flex items-center justify-between text-xs">
                    <span className="text-ink-secondary">
                      {info.label}{" "}
                      <span className="font-mono text-[10px] text-ink-muted tabular-nums">
                        ({Math.round(dim.weight * 100)}%)
                      </span>
                    </span>
                    <span className="font-mono text-xs font-medium text-ink tabular-nums">
                      {dim.score.toFixed(1)}
                    </span>
                  </div>
                  <div className="h-1.5 w-full overflow-hidden rounded-full bg-raised">
                    <div
                      className="h-full rounded-full transition-[width] duration-300"
                      style={{
                        width: `${Math.max(2, Math.min(100, dim.score))}%`,
                        backgroundColor:
                          dim.score >= 85
                            ? "var(--s-success-fg)"
                            : dim.score >= 65
                              ? "var(--s-warning-fg)"
                              : "var(--s-danger-fg)",
                      }}
                    />
                  </div>
                </div>
              </TooltipTrigger>
              <TooltipContent className="max-w-xs">{info.tip}</TooltipContent>
            </Tooltip>
          );
        })}
      </div>
    </div>
  );
}

function ColumnCard({ col }: { col: ColumnProfile }) {
  const maxTopCount = col.top_values?.reduce((m, item) => Math.max(m, item.count), 0) ?? 0;

  return (
    <article className="flex flex-col gap-3 rounded-[var(--c-card-radius)] border border-line bg-surface p-4 shadow-[var(--s-shadow-card)]">
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <h3 className="truncate font-mono text-xs font-medium text-ink">{col.name}</h3>
          <p className="text-[10px] text-ink-muted">{col.physical_dtype}</p>
        </div>
        <Badge
          variant="outline"
          className="shrink-0 rounded-[var(--c-badge-radius)] border-line bg-raised px-1.5 py-0.5 text-[10px] font-normal capitalize text-accent-fg"
        >
          {col.semantic_type.replaceAll("_", " ")}
        </Badge>
      </div>

      <dl className="grid grid-cols-3 gap-2 border-y border-line py-2 text-[11px]">
        <div>
          <dt className="text-[10px] text-ink-muted">Blank</dt>
          <dd className="font-mono text-ink tabular-nums">{(col.null_rate * 100).toFixed(1)}%</dd>
        </div>
        <div>
          <dt className="text-[10px] text-ink-muted">Unique</dt>
          <dd className="font-mono text-ink tabular-nums">
            {col.distinct_count.toLocaleString()}
          </dd>
        </div>
        <div>
          <dt className="text-[10px] text-ink-muted">Variety</dt>
          <dd className="font-mono text-ink tabular-nums">
            {(col.cardinality_ratio * 100).toFixed(0)}%
          </dd>
        </div>
      </dl>

      {col.numeric_stats ? (
        <dl className="grid grid-cols-2 gap-x-3 gap-y-1 font-mono text-[11px] text-ink-secondary tabular-nums">
          <div className="flex justify-between">
            <dt className="text-ink-muted">Min</dt>
            <dd>{formatMetricValue(col.numeric_stats.min, "number", { compact: true })}</dd>
          </div>
          <div className="flex justify-between">
            <dt className="text-ink-muted">Max</dt>
            <dd>{formatMetricValue(col.numeric_stats.max, "number", { compact: true })}</dd>
          </div>
          <div className="flex justify-between">
            <dt className="text-ink-muted">Avg</dt>
            <dd>{formatMetricValue(col.numeric_stats.mean, "number", { compact: true })}</dd>
          </div>
          <div className="flex justify-between">
            <dt className="text-ink-muted">Med</dt>
            <dd>{formatMetricValue(col.numeric_stats.median, "number", { compact: true })}</dd>
          </div>
          <div className="flex justify-between">
            <dt className="text-ink-muted">P95</dt>
            <dd>{formatMetricValue(col.numeric_stats.p95, "number", { compact: true })}</dd>
          </div>
          <div className="flex justify-between">
            <dt className="text-ink-muted">Outliers</dt>
            <dd className={col.numeric_stats.outlier_count > 0 ? "text-warning-fg" : ""}>
              {col.numeric_stats.outlier_count.toLocaleString()}
            </dd>
          </div>
        </dl>
      ) : col.top_values && col.top_values.length > 0 ? (
        <ul className="flex flex-col gap-1.5">
          {col.top_values.slice(0, 4).map((tv, idx) => (
            <li key={`${tv.value ?? "null"}-${idx}`} className="flex flex-col gap-0.5 text-[11px]">
              <div className="flex justify-between gap-2">
                <span className="truncate text-ink-secondary">{tv.value ?? "—"}</span>
                <span className="shrink-0 font-mono text-ink-muted tabular-nums">
                  {tv.count.toLocaleString()}
                </span>
              </div>
              <div className="h-1 w-full overflow-hidden rounded-full bg-raised">
                <div
                  className="h-full rounded-full bg-accent"
                  style={{
                    width: `${maxTopCount > 0 ? Math.max(3, (tv.count / maxTopCount) * 100) : 0}%`,
                  }}
                />
              </div>
            </li>
          ))}
        </ul>
      ) : (
        <p className="text-[11px] text-ink-muted">
          {col.min_date && col.max_date
            ? `Dates: ${col.min_date} → ${col.max_date}`
            : `Examples: ${col.sample_values.slice(0, 2).map(String).join(", ") || "—"}`}
        </p>
      )}
    </article>
  );
}

export function HealthStudio({ onGenerateDashboard }: { onGenerateDashboard: () => void }) {
  const workspaceId = useWorkspaceStore((s) => s.activeWorkspaceId);
  const profileCleaned = useWorkspaceStore((s) => s.profileCleaned);
  const healthRaw = useWorkspaceStore((s) => s.healthRaw);
  const healthCleaned = useWorkspaceStore((s) => s.healthCleaned);
  const recipe = useWorkspaceStore((s) => s.recipe);
  const setCleaningResult = useWorkspaceStore((s) => s.setCleaningResult);

  const [draftToggles, setDraftToggles] = useState<Record<string, boolean>>({});
  const [applying, setApplying] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const steps: CleaningStep[] = useMemo(() => recipe?.steps ?? [], [recipe]);

  const effectiveEnabled = (step: CleaningStep) =>
    step.step_id in draftToggles ? (draftToggles[step.step_id] ?? step.enabled) : step.enabled;

  const hasPendingChanges = steps.some(
    (s) => s.step_id in draftToggles && draftToggles[s.step_id] !== s.enabled,
  );

  if (!workspaceId || !profileCleaned || !healthCleaned || !recipe) {
    return null;
  }

  const handleToggle = (step: CleaningStep, checked: boolean) => {
    setDraftToggles((prev) => ({
      ...prev,
      [step.step_id]: checked,
    }));
  };

  const handleApply = async () => {
    setError(null);
    setApplying(true);
    try {
      const payloadToggles: Record<string, boolean> = {};
      for (const s of steps) {
        payloadToggles[s.step_id] = effectiveEnabled(s);
      }
      const res = await applyWorkspaceCleaning(workspaceId, { toggles: payloadToggles });
      setCleaningResult({
        recipe: res.recipe,
        profileCleaned: res.profile_cleaned,
        healthCleaned: res.health_cleaned,
      });
      setDraftToggles({});
      toast.success("Cleaning settings applied", {
        description: `Quality score updated to ${res.health_cleaned.overall_score.toFixed(0)}/100.`,
      });
    } catch (err) {
      const msg =
        err instanceof ApiClientError ? err.message : "Failed to apply cleaning changes.";
      setError(msg);
      toast.error(msg);
    } finally {
      setApplying(false);
    }
  };

  const diff = recipe.diff_summary;
  const healthDelta =
    healthRaw && healthCleaned ? healthCleaned.overall_score - healthRaw.overall_score : 0;

  return (
    <div className="flex flex-col gap-8">
      <div className="grid gap-5 lg:grid-cols-12">
        {/* Left: Data Quality Score + Privacy Notice */}
        <section className="flex flex-col justify-between gap-5 rounded-[var(--c-card-radius)] border border-line bg-surface p-6 shadow-[var(--s-shadow-card)] lg:col-span-6">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div>
              <h1 className="text-base font-semibold text-ink">
                {UX_COPY.badges.dataQualityScore.label}
              </h1>
              <p className="mt-0.5 text-xs text-ink-muted tabular-nums">
                {profileCleaned.row_count.toLocaleString()} rows × {profileCleaned.column_count}{" "}
                columns
                {healthRaw && (
                  <span className="ms-2 font-mono font-medium text-success-fg">
                    ({healthDelta >= 0 ? `+${healthDelta.toFixed(1)}` : healthDelta.toFixed(1)} vs.
                    original)
                  </span>
                )}
              </p>
            </div>
            <Button
              type="button"
              size="sm"
              onClick={onGenerateDashboard}
              className="h-8 gap-1.5 bg-accent px-3 text-xs font-medium text-on-accent hover:opacity-90"
            >
              <Sparkles className="size-3.5" aria-hidden="true" />
              <span>{UX_COPY.header.buildDashboard.label}</span>
            </Button>
          </div>

          <HealthGauge health={healthCleaned} />

          {profileCleaned.pii_warnings && profileCleaned.pii_warnings.length > 0 && (
            <div className="flex flex-wrap items-center gap-2 border-t border-line pt-4">
              <Tooltip>
                <TooltipTrigger asChild>
                  <span className="inline-flex cursor-default items-center gap-1.5 text-xs font-medium text-success-fg">
                    <ShieldCheck className="size-4" aria-hidden="true" />
                    Privacy protection active:
                  </span>
                </TooltipTrigger>
                <TooltipContent>
                  Personal fields are automatically masked before any AI summary prompt is sent.
                </TooltipContent>
              </Tooltip>
              {profileCleaned.pii_warnings.map((w) => (
                <Badge
                  key={`${w.column_name}-${w.pii_type}`}
                  variant="outline"
                  className="rounded-[var(--c-badge-radius)] border-line bg-warning-subtle px-2 py-0.5 text-[11px] font-normal text-warning-fg"
                >
                  {w.column_name} ({w.pii_type})
                </Badge>
              ))}
            </div>
          )}
        </section>

        {/* Right: Auto-Cleaning Switches */}
        <section className="flex flex-col gap-4 rounded-[var(--c-card-radius)] border border-line bg-surface p-6 shadow-[var(--s-shadow-card)] lg:col-span-6">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <SlidersHorizontal className="size-4 text-accent-fg" aria-hidden="true" />
              <h2 className="text-base font-semibold text-ink">Auto-Cleaning Switches</h2>
            </div>

            <div className="flex items-center gap-2">
              {hasPendingChanges && (
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  onClick={() => setDraftToggles({})}
                  className="h-8 gap-1 border-line bg-raised px-2.5 text-xs text-ink-secondary hover:text-ink"
                >
                  <RotateCcw className="size-3" aria-hidden="true" />
                  <span>Undo changes</span>
                </Button>
              )}
              <Button
                type="button"
                size="sm"
                disabled={applying || !hasPendingChanges}
                onClick={() => void handleApply()}
                className="h-8 gap-1.5 bg-accent px-3 text-xs font-medium text-on-accent hover:opacity-90 disabled:opacity-40"
              >
                {applying && <Loader2 className="size-3 animate-spin" aria-hidden="true" />}
                <span>Apply Changes</span>
              </Button>
            </div>
          </div>

          {diff && (
            <div className="flex flex-wrap items-center gap-2 border-y border-line py-3 text-xs tabular-nums">
              <Badge
                variant="outline"
                className="rounded-[var(--c-badge-radius)] border-line bg-success-subtle px-2.5 py-0.5 font-mono text-[11px] font-medium text-success-fg"
              >
                Quality: {diff.health_score_before.toFixed(0)} →{" "}
                {diff.health_score_after.toFixed(0)}
              </Badge>
              <span className="font-mono text-ink-secondary">
                Rows: {diff.rows_before.toLocaleString()} → {diff.rows_after.toLocaleString()}
              </span>
              <span className="text-ink-muted">·</span>
              <span className="text-ink-muted">
                {diff.duplicates_removed.toLocaleString()} duplicates removed
              </span>
              <span className="text-ink-muted">·</span>
              <span className="text-warning-fg">
                {diff.outliers_flagged.toLocaleString()} outliers flagged
              </span>
              <span className="ms-auto font-mono text-[10px] text-ink-muted">
                {formatDurationMs(diff.materialization_ms)}
              </span>
            </div>
          )}

          {error && (
            <div
              role="alert"
              className="flex items-center gap-2 rounded-[var(--c-badge-radius)] bg-danger-subtle px-3 py-2 text-xs text-danger-fg"
            >
              <AlertCircle className="size-4 shrink-0" aria-hidden="true" />
              <span>{error}</span>
            </div>
          )}

          <ul className="flex max-h-64 flex-col divide-y divide-line overflow-y-auto pe-1">
            {steps.length === 0 ? (
              <li className="flex items-center gap-2 py-6 text-xs text-ink-muted">
                <CheckCircle2 className="size-4 text-success-fg" aria-hidden="true" />
                Your dataset already looks clean — no automatic fixes needed.
              </li>
            ) : (
              steps.map((step) => {
                const enabled = effectiveEnabled(step);
                const label = FRIENDLY_OP_LABELS[step.operation] ?? step.operation;
                return (
                  <li key={step.step_id} className="flex items-start justify-between gap-4 py-3">
                    <div className="flex min-w-0 flex-1 items-start gap-3">
                      <Switch
                        checked={enabled}
                        onCheckedChange={(checked) => handleToggle(step, checked)}
                        aria-label={`${label}${step.column_name ? ` for ${step.column_name}` : ""}`}
                        className="mt-0.5"
                      />
                      <div className="min-w-0">
                        <div className="flex flex-wrap items-center gap-1.5">
                          <span className="text-xs font-medium text-ink">{label}</span>
                          {step.column_name && (
                            <span className="rounded-[4px] bg-raised px-1.5 py-0.5 font-mono text-[10px] text-accent-fg">
                              {step.column_name}
                            </span>
                          )}
                        </div>
                        <p className="mt-0.5 text-[11px] leading-snug text-ink-muted">
                          {step.rationale}
                        </p>
                      </div>
                    </div>
                    <span className="shrink-0 font-mono text-[10px] text-ink-muted tabular-nums">
                      ~{step.estimated_affected_rows.toLocaleString()} rows
                    </span>
                  </li>
                );
              })
            )}
          </ul>
        </section>
      </div>

      <section className="flex flex-col gap-3">
        <div className="flex items-center justify-between">
          <h2 className="text-xs font-medium text-ink-secondary">
            Column Summary ({profileCleaned.columns.length})
          </h2>
          <span className="font-mono text-[11px] text-ink-muted tabular-nums">
            Profiled in {formatDurationMs(profileCleaned.profile_duration_ms)}
          </span>
        </div>
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
          {profileCleaned.columns.map((col) => (
            <ColumnCard key={col.name} col={col} />
          ))}
        </div>
      </section>
    </div>
  );
}
