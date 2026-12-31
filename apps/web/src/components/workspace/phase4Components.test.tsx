import type { CleaningRecipe, DataHealthReport, DatasetProfile } from "@apex-bi/contracts";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { HealthStudio } from "@/components/health/HealthStudio";
import { ThemeToggle } from "@/components/ThemeToggle";
import { TooltipProvider } from "@/components/ui/tooltip";
import { resolveChartThemeTokens } from "@/lib/theme/oklchTokens";
import { useWorkspaceStore } from "@/store/workspaceStore";
import { LineageDrawer } from "./LineageDrawer";

const HASH_RAW = "a".repeat(64);
const HASH_CLEAN_1 = "b".repeat(64);
const HASH_CLEAN_2 = "c".repeat(64);

const mockProfile = (hash: string, rows: number): DatasetProfile => ({
  workspace_id: "ws_test1234",
  dataset_name: "sales.csv",
  source_format: "csv",
  dataset_version_hash: hash,
  row_count: rows,
  column_count: 2,
  file_size_bytes: 2048,
  duplicate_row_count: 2,
  duplicate_row_rate: 0.02,
  encoding: "utf-8",
  has_time_dimension: false,
  time_gap_count: 0,
  columns: [
    {
      name: "revenue",
      physical_dtype: "Float64",
      semantic_type: "currency",
      null_count: 0,
      null_rate: 0,
      distinct_count: 90,
      cardinality_ratio: 0.9,
      sample_values: [100, 200],
      numeric_stats: {
        min: 10,
        max: 500,
        mean: 120,
        median: 100,
        std: 40,
        p5: 15,
        p25: 80,
        p75: 150,
        p95: 300,
        outlier_count: 2,
      },
    },
  ],
  pii_warnings: [
    {
      column_name: "email",
      pii_type: "email",
      match_count: 50,
      sample_redacted: "a***@x.test",
      severity: "high",
    },
  ],
  profiled_at: "2026-12-31T15:00:00Z",
  profile_duration_ms: 12.4,
});

const mockHealth = (hash: string, score: number): DataHealthReport => ({
  workspace_id: "ws_test1234",
  dataset_version_hash: hash,
  overall_score: score,
  grade: score >= 90 ? "A" : "B",
  dimensions: [
    { name: "completeness", score: 100, weight: 0.25, summary: "No nulls" },
    { name: "consistency", score: 90, weight: 0.2, summary: "Consistent" },
    { name: "uniqueness", score: score, weight: 0.2, summary: "Dupes" },
    { name: "validity", score: 92, weight: 0.2, summary: "Valid" },
    { name: "timeliness", score: 90, weight: 0.15, summary: "Baseline" },
  ],
  findings: [],
  evaluated_at: "2026-12-31T15:00:00Z",
});

const mockRecipe: CleaningRecipe = {
  recipe_id: "rcp_1",
  workspace_id: "ws_test1234",
  source_version_hash: HASH_RAW,
  target_version_hash: HASH_CLEAN_1,
  steps: [
    {
      step_id: "step-dedup",
      operation: "drop_duplicates",
      enabled: true,
      reversible: true,
      rationale: "Remove 2 exact duplicates.",
      estimated_affected_rows: 2,
    },
  ],
  diff_summary: {
    rows_before: 100,
    rows_after: 98,
    nulls_before: 0,
    nulls_after: 0,
    duplicates_removed: 2,
    outliers_flagged: 1,
    columns_modified: ["revenue"],
    health_score_before: 84,
    health_score_after: 93,
    materialization_ms: 18.2,
  },
  updated_at: "2026-12-31T15:00:00Z",
};

describe("Phase 4 UI components", () => {
  beforeEach(() => {
    useWorkspaceStore.getState().clearWorkspace();
    document.documentElement.dataset.theme = "oled";
  });

  it("toggles CleaningRecipe step, calls API, updates diff, and marks dashboard stale", async () => {
    const nextRecipe: CleaningRecipe = {
      ...mockRecipe,
      target_version_hash: HASH_CLEAN_2,
      steps: [{ ...mockRecipe.steps[0]!, enabled: false }],
      diff_summary: {
        ...mockRecipe.diff_summary!,
        rows_after: 100,
        duplicates_removed: 0,
        health_score_after: 84,
      },
    };

    const fetchMock = vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(
        JSON.stringify({
          workspace_id: "ws_test1234",
          recipe: nextRecipe,
          profile_cleaned: mockProfile(HASH_CLEAN_2, 100),
          health_cleaned: mockHealth(HASH_CLEAN_2, 84),
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      ),
    );

    useWorkspaceStore.getState().setActiveWorkspaceData({
      workspaceId: "ws_test1234",
      datasetName: "sales.csv",
      availableSheets: [],
      selectedSheet: null,
      profileRaw: mockProfile(HASH_RAW, 100),
      profileCleaned: mockProfile(HASH_CLEAN_1, 98),
      healthRaw: mockHealth(HASH_RAW, 84),
      healthCleaned: mockHealth(HASH_CLEAN_1, 93),
      recipe: mockRecipe,
      dashboardEnvelope: {
        workspace_id: "ws_test1234",
        dashboard: {
          dashboard_id: "dash_1",
          workspace_id: "ws_test1234",
          dataset_version_hash: HASH_CLEAN_1,
          title: "Sales",
          domain: "sales",
          executive_summary: "Verified sales summary.",
          kpis: [],
          charts: [],
          generated_at: "2026-12-31T15:00:00Z",
          fact_checked: true,
        },
        current_dataset_version_hash: HASH_CLEAN_1,
        is_stale: false,
        updated_at: "2026-12-31T15:00:00Z",
      },
    });

    render(
      <TooltipProvider delayDuration={0}>
        <HealthStudio onGenerateDashboard={() => undefined} />
      </TooltipProvider>,
    );
    expect(screen.getByText(/100 → 98/)).toBeInTheDocument();

    const toggle = screen.getByRole("switch");
    fireEvent.click(toggle);
    fireEvent.click(screen.getByRole("button", { name: "Apply Changes" }));

    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledTimes(1);
    });
    await waitFor(() => {
      expect(screen.getByText(/100 → 100/)).toBeInTheDocument();
    });
    expect(useWorkspaceStore.getState().dashboardEnvelope?.is_stale).toBe(true);
    fetchMock.mockRestore();
  });

  it("renders LineageDrawer with exact query metadata and SQL", () => {
    useWorkspaceStore.getState().setLineageTarget({
      title: "Total Revenue",
      lineage: {
        query_id: "q_sql_verify_42",
        engine: "duckdb",
        code: "SELECT SUM(revenue) AS value FROM dataset_cleaned",
        code_language: "sql",
        rows_scanned: 24250,
        rows_returned: 1,
        nulls_excluded: 10,
        execution_ms: 14.5,
        dataset_version_hash: HASH_CLEAN_1,
        cache_hit: true,
        executed_at: "2026-12-31T15:00:00Z",
      },
    });

    render(
      <TooltipProvider delayDuration={0}>
        <LineageDrawer />
      </TooltipProvider>,
    );
    expect(screen.getByText(/Scanned 24,250 rows/i)).toBeInTheDocument();
    expect(screen.getByText(/SELECT SUM\(revenue\) AS value/)).toBeInTheDocument();

    // Expand progressive-disclosure technical metadata block.
    fireEvent.click(screen.getByRole("button", { name: "Technical verification details" }));
    expect(screen.getByText("q_sql_verify_42")).toBeInTheDocument();
    expect(screen.getByText("Yes (SHA-256)")).toBeInTheDocument();
    expect(screen.getByText(HASH_CLEAN_1)).toBeInTheDocument();
  });

  it("switches Obsidian OLED and Porcelain Light themes cleanly", () => {
    render(
      <TooltipProvider delayDuration={0}>
        <ThemeToggle />
      </TooltipProvider>,
    );
    expect(document.documentElement.dataset.theme).toBe("oled");
    expect(resolveChartThemeTokens("oled").mode).toBe("oled");

    fireEvent.click(screen.getByRole("button", { name: /Porcelain Light/i }));
    expect(document.documentElement.dataset.theme).toBe("light");
    expect(resolveChartThemeTokens("light").mode).toBe("light");
  });
});
