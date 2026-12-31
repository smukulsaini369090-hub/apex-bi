"use client";

import { Download, FileCode2, FileSpreadsheet } from "lucide-react";
import { useRef } from "react";
import { EChartsCanvas, type EChartsCanvasHandle } from "@/components/charts/EChartsCanvas";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { downloadCsvRows, sanitizeFilenameBase, triggerDownload } from "@/lib/format";
import { UX_COPY } from "@/lib/uxCopy";
import { useWorkspaceStore } from "@/store/workspaceStore";

export function ExpandedChartModal() {
  const chart = useWorkspaceStore((s) => s.expandedChart);
  const setExpandedChart = useWorkspaceStore((s) => s.setExpandedChart);
  const setLineageTarget = useWorkspaceStore((s) => s.setLineageTarget);
  const chartRef = useRef<EChartsCanvasHandle | null>(null);

  return (
    <Dialog open={chart !== null} onOpenChange={(next) => !next && setExpandedChart(null)}>
      <DialogContent className="flex w-full max-w-5xl flex-col gap-4 border-line-strong bg-surface p-6 text-ink sm:max-w-5xl">
        {chart && (
          <>
            <DialogHeader className="flex flex-row flex-wrap items-start justify-between gap-3 pe-8 text-left">
              <div className="min-w-0">
                <DialogTitle className="text-base font-semibold text-ink">
                  {chart.title}
                </DialogTitle>
                <DialogDescription className="text-xs text-ink-muted">
                  {chart.subtitle ?? "Interactive full-width chart view."}
                </DialogDescription>
              </div>

              <div className="flex items-center gap-1.5">
                {chart.lineage && (
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    onClick={() =>
                      chart.lineage &&
                      setLineageTarget({
                        title: chart.title,
                        lineage: chart.lineage,
                        sql: chart.sql,
                      })
                    }
                    className="h-8 gap-1.5 border-line bg-raised text-xs text-accent-fg"
                  >
                    <FileCode2 className="size-3.5" aria-hidden="true" />
                    <span>{UX_COPY.badges.verifyMath.label}</span>
                  </Button>
                )}
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  onClick={() => {
                    const url = chartRef.current?.getPngDataUrl();
                    if (url) {
                      triggerDownload(`${sanitizeFilenameBase(chart.title)}.png`, url);
                    }
                  }}
                  className="h-8 gap-1.5 border-line bg-raised text-xs text-ink-secondary hover:text-ink"
                >
                  <Download className="size-3.5" aria-hidden="true" />
                  <span>PNG</span>
                </Button>
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  disabled={(chart.data ?? []).length === 0}
                  onClick={() =>
                    downloadCsvRows(sanitizeFilenameBase(chart.title), chart.data ?? [])
                  }
                  className="h-8 gap-1.5 border-line bg-raised text-xs text-ink-secondary hover:text-ink"
                >
                  <FileSpreadsheet className="size-3.5" aria-hidden="true" />
                  <span>CSV</span>
                </Button>
              </div>
            </DialogHeader>

            <EChartsCanvas ref={chartRef} spec={chart} height={460} />
          </>
        )}
      </DialogContent>
    </Dialog>
  );
}
