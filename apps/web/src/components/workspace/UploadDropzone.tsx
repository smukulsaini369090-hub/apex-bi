"use client";

import {
  AlertCircle,
  ArrowRight,
  BarChart3,
  FileSpreadsheet,
  Layers,
  Loader2,
  Sparkles,
  Upload,
} from "lucide-react";
import { useCallback, useEffect, useRef, useState, useSyncExternalStore } from "react";
import { toast } from "sonner";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import {
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from "@/components/ui/tooltip";
import {
  ApiClientError,
  listSampleDatasets,
  listWorkspaces,
  loadSampleDataset,
  uploadDatasetWithProgress,
} from "@/lib/api/client";
import {
  getRuntimeApiSnapshot,
  isHostedPreviewMode,
  subscribeApiConfig,
} from "@/lib/api/runtimeConfig";
import type { SampleDatasetInfo } from "@/lib/api/schemas";
import { formatBytes } from "@/lib/format";
import { UX_COPY } from "@/lib/uxCopy";
import { useWorkspaceStore } from "@/store/workspaceStore";

const ALLOWED_EXTENSIONS = [".csv", ".tsv", ".xlsx", ".json", ".ndjson", ".jsonl", ".parquet"];

function hasAllowedExtension(filename: string): boolean {
  const lower = filename.toLowerCase();
  return ALLOWED_EXTENSIONS.some((ext) => lower.endsWith(ext));
}

function sampleIcon(sampleId: SampleDatasetInfo["sample_id"]) {
  if (sampleId === "finance") {
    return <Layers className="size-4 text-accent-fg" aria-hidden="true" />;
  }
  if (sampleId === "saas") {
    return <BarChart3 className="size-4 text-accent-fg" aria-hidden="true" />;
  }
  return <FileSpreadsheet className="size-4 text-accent-fg" aria-hidden="true" />;
}

export function UploadDropzone({ compact = false }: { compact?: boolean }) {
  const inputRef = useRef<HTMLInputElement | null>(null);
  const [dragging, setDragging] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [progress, setProgress] = useState(0);
  const [activeFileName, setActiveFileName] = useState<string | null>(null);
  const [activeFileSize, setActiveFileSize] = useState<number>(0);
  const [error, setError] = useState<string | null>(null);

  const [samples, setSamples] = useState<SampleDatasetInfo[] | null>(null);
  const [loadingSampleId, setLoadingSampleId] = useState<SampleDatasetInfo["sample_id"] | null>(
    null,
  );

  const hydrateFromUpload = useWorkspaceStore((s) => s.hydrateFromUpload);
  const setWorkspaces = useWorkspaceStore((s) => s.setWorkspaces);

  const runtimeSnap = useSyncExternalStore(
    subscribeApiConfig,
    getRuntimeApiSnapshot,
    () => "http://127.0.0.1:8000|live",
  );
  const hostedPreview = runtimeSnap.endsWith("|preview");

  useEffect(() => {
    if (compact || isHostedPreviewMode()) {
      return;
    }
    let active = true;
    listSampleDatasets()
      .then((items) => {
        if (active) {
          setSamples(items.filter((item) => item.available));
        }
      })
      .catch(() => {
        if (active) {
          setSamples([]);
        }
      });
    return () => {
      active = false;
    };
  }, [compact, runtimeSnap]);

  const displayedSamples = hostedPreview ? [] : samples;

  const handleFile = useCallback(
    async (file: File) => {
      setError(null);
      if (!hasAllowedExtension(file.name)) {
        const msg = `Unsupported file type. Allowed formats: ${ALLOWED_EXTENSIONS.join(", ")}.`;
        setError(msg);
        toast.error(msg);
        return;
      }
      if (file.size === 0) {
        const msg = "Selected file is empty (0 bytes). Choose a file with data.";
        setError(msg);
        toast.error(msg);
        return;
      }

      setUploading(true);
      setProgress(2);
      setActiveFileName(file.name);
      setActiveFileSize(file.size);

      try {
        const result = await uploadDatasetWithProgress(file, {
          onProgress: (pct) => setProgress(pct),
        });
        hydrateFromUpload(result, result.available_sheets.length > 1);
        toast.success(`Loaded ${result.dataset_name}`, {
          description: `${result.profile_cleaned.row_count.toLocaleString()} rows profiled & cleaned locally.`,
        });
        try {
          const list = await listWorkspaces();
          setWorkspaces(list);
        } catch {
          // Non-fatal sidebar refresh failure.
        }
      } catch (err) {
        const msg =
          err instanceof ApiClientError
            ? err.message
            : "Dataset upload failed. Check that the local FastAPI server is running.";
        setError(msg);
        toast.error(msg);
      } finally {
        setUploading(false);
        setProgress(0);
        setActiveFileName(null);
        setActiveFileSize(0);
        if (inputRef.current) {
          inputRef.current.value = "";
        }
      }
    },
    [hydrateFromUpload, setWorkspaces],
  );

  const handleLoadSample = useCallback(
    async (sample: SampleDatasetInfo) => {
      if (uploading || loadingSampleId !== null) {
        return;
      }
      setError(null);
      setLoadingSampleId(sample.sample_id);
      try {
        const result = await loadSampleDataset(sample.sample_id);
        hydrateFromUpload(result, result.available_sheets.length > 1);
        toast.success(`Loaded ${sample.title}`, {
          description: `${result.profile_cleaned.row_count.toLocaleString()} real rows cleaned & ready to explore.`,
        });
        try {
          const list = await listWorkspaces();
          setWorkspaces(list);
        } catch {
          // Non-fatal sidebar refresh failure.
        }
      } catch (err) {
        const msg =
          err instanceof ApiClientError
            ? err.message
            : "Unable to load sample dataset. Ensure apps/api is running.";
        setError(msg);
        toast.error(msg);
      } finally {
        setLoadingSampleId(null);
      }
    },
    [hydrateFromUpload, loadingSampleId, setWorkspaces, uploading],
  );

  const onDrop = useCallback(
    (event: React.DragEvent<HTMLDivElement>) => {
      event.preventDefault();
      setDragging(false);
      const file = event.dataTransfer.files[0];
      if (file) {
        void handleFile(file);
      }
    },
    [handleFile],
  );

  if (compact) {
    return (
      <div className="flex items-center gap-2">
        <input
          ref={inputRef}
          type="file"
          accept={ALLOWED_EXTENSIONS.join(",")}
          className="hidden"
          onChange={(e) => {
            const f = e.target.files?.[0];
            if (f) {
              void handleFile(f);
            }
          }}
        />
        <Tooltip>
          <TooltipTrigger asChild>
            <Button
              type="button"
              variant="outline"
              size="sm"
              disabled={uploading}
              onClick={() => inputRef.current?.click()}
              aria-label={uploading ? `Uploading dataset ${progress}%` : UX_COPY.header.uploadAnother.label}
              className="h-8 gap-1.5 border-line bg-surface text-xs font-medium text-ink"
            >
              {uploading ? (
                <Loader2 className="size-3.5 animate-spin text-accent-fg" aria-hidden="true" />
              ) : (
                <Upload className="size-3.5 text-accent-fg" aria-hidden="true" />
              )}
              <span className="hidden sm:inline">
                {uploading ? `Uploading ${progress}%` : UX_COPY.header.uploadAnother.label}
              </span>
            </Button>
          </TooltipTrigger>
          <TooltipContent>{UX_COPY.header.uploadAnother.tooltip}</TooltipContent>
        </Tooltip>
      </div>
    );
  }

  return (
    <div className="flex flex-col gap-6">
      <div
        role="button"
        tabIndex={0}
        onDragOver={(e) => {
          e.preventDefault();
          setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={onDrop}
        onClick={() => !uploading && loadingSampleId === null && inputRef.current?.click()}
        onKeyDown={(e) => {
          if ((e.key === "Enter" || e.key === " ") && !uploading && loadingSampleId === null) {
            e.preventDefault();
            inputRef.current?.click();
          }
        }}
        aria-label="Upload dataset file via drag and drop or browse"
        className={
          dragging
            ? "flex cursor-pointer flex-col items-center justify-center gap-3 rounded-[var(--c-card-radius)] border border-accent bg-accent-subtle px-6 py-10 text-center transition-colors duration-150"
            : "flex cursor-pointer flex-col items-center justify-center gap-3 rounded-[var(--c-card-radius)] border border-dashed border-line-strong bg-surface px-6 py-10 text-center transition-colors duration-150 hover:border-accent hover:bg-hover"
        }
      >
        <input
          ref={inputRef}
          type="file"
          accept={ALLOWED_EXTENSIONS.join(",")}
          className="hidden"
          onChange={(e) => {
            const f = e.target.files?.[0];
            if (f) {
              void handleFile(f);
            }
          }}
        />

        <div className="flex size-11 items-center justify-center rounded-[var(--c-control-radius)] border border-line bg-raised">
          {uploading ? (
            <Loader2 className="size-5 animate-spin text-accent-fg" aria-hidden="true" />
          ) : (
            <Upload className="size-5 text-accent-fg" aria-hidden="true" />
          )}
        </div>

        <div className="flex flex-col gap-1">
          <p className="text-sm font-medium text-ink">
            {uploading
              ? `Ingesting & profiling ${activeFileName ?? "dataset"}…`
              : "Drop your spreadsheet or data file here"}
          </p>
          <p className="text-xs text-ink-muted tabular-nums">
            {uploading
              ? `${formatBytes(activeFileSize)} · ${progress}% uploaded`
              : "CSV, Excel (.xlsx), TSV, JSON, NDJSON, or Parquet — 100% local & private"}
          </p>
        </div>

        {uploading && (
          <div className="mt-1 h-1.5 w-full max-w-xs overflow-hidden rounded-full bg-raised">
            <div
              className="h-full bg-accent transition-transform duration-150"
              style={{ width: `${Math.max(4, progress)}%` }}
            />
          </div>
        )}
      </div>

      {/* 3-Step Plain-Language Guide */}
      <ol
        aria-label="How APEX BI works"
        className="grid grid-cols-1 gap-3 sm:grid-cols-3"
      >
        {UX_COPY.onboarding.steps.map((item) => (
          <li
            key={item.step}
            className="flex items-start gap-3 rounded-[var(--c-control-radius)] border border-line bg-surface px-4 py-3"
          >
            <span className="inline-flex size-6 shrink-0 items-center justify-center rounded-full bg-accent-subtle font-mono text-xs font-semibold text-accent-fg tabular-nums">
              {item.step}
            </span>
            <div className="min-w-0">
              <p className="text-xs font-medium text-ink">{item.label}</p>
              <p className="mt-0.5 text-[11px] text-ink-muted">{item.detail}</p>
            </div>
          </li>
        ))}
      </ol>

      {/* 1-Click Real Sample Dataset Cards */}
      <section aria-label="Sample datasets" className="flex flex-col gap-3">
        <div className="flex items-center gap-2">
          <Sparkles className="size-3.5 text-accent-fg" aria-hidden="true" />
          <h2 className="text-xs font-medium text-ink-secondary">
            {UX_COPY.onboarding.samplesHeading}
          </h2>
        </div>

        {displayedSamples === null ? (
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
            <Skeleton className="h-[104px] rounded-[var(--c-card-radius)] border border-line" />
            <Skeleton className="h-[104px] rounded-[var(--c-card-radius)] border border-line" />
            <Skeleton className="h-[104px] rounded-[var(--c-card-radius)] border border-line" />
          </div>
        ) : displayedSamples.length === 0 ? (
          <p className="rounded-[var(--c-control-radius)] border border-line bg-surface px-4 py-3 text-xs text-ink-muted">
            {hostedPreview
              ? "1-click sample datasets become available when running locally or connected to a FastAPI backend."
              : "Start the local API server to enable 1-click sample datasets, or upload a file above."}
          </p>
        ) : (
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
            {displayedSamples.map((sample) => {
              const isBusy = loadingSampleId === sample.sample_id;
              return (
                <button
                  key={sample.sample_id}
                  type="button"
                  disabled={uploading || loadingSampleId !== null}
                  onClick={() => void handleLoadSample(sample)}
                  className="group flex flex-col justify-between gap-3 rounded-[var(--c-card-radius)] border border-line bg-surface p-4 text-left transition-colors duration-150 hover:border-accent hover:bg-hover disabled:opacity-60"
                >
                  <div className="flex items-start justify-between gap-2">
                    <div className="flex size-8 shrink-0 items-center justify-center rounded-[var(--c-control-radius)] border border-line bg-raised">
                      {isBusy ? (
                        <Loader2
                          className="size-4 animate-spin text-accent-fg"
                          aria-hidden="true"
                        />
                      ) : (
                        sampleIcon(sample.sample_id)
                      )}
                    </div>
                    <Badge
                      variant="outline"
                      className="rounded-[var(--c-badge-radius)] border-line bg-raised font-mono text-[10px] uppercase text-ink-muted"
                    >
                      {sample.source_format}
                    </Badge>
                  </div>

                  <div className="min-w-0">
                    <p className="text-sm font-medium text-ink">{sample.title}</p>
                    <p className="mt-1 text-xs leading-snug text-ink-muted">{sample.subtitle}</p>
                  </div>

                  <div className="flex items-center justify-between text-[11px] font-medium text-accent-fg">
                    <span className="tabular-nums">
                      {isBusy ? "Loading & cleaning…" : formatBytes(sample.file_size_bytes)}
                    </span>
                    <ArrowRight
                      className="size-3.5 transition-transform duration-150 group-hover:translate-x-0.5"
                      aria-hidden="true"
                    />
                  </div>
                </button>
              );
            })}
          </div>
        )}
      </section>

      {error && (
        <div
          role="alert"
          className="flex items-center gap-2 rounded-[var(--c-badge-radius)] border border-line bg-danger-subtle px-3 py-2 text-xs text-danger-fg"
        >
          <AlertCircle className="size-4 shrink-0" aria-hidden="true" />
          <span>{error}</span>
        </div>
      )}
    </div>
  );
}
