import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { TooltipProvider } from "@/components/ui/tooltip";
import { CommandPalette } from "@/components/workspace/CommandPalette";
import { SheetPickerModal } from "@/components/workspace/SheetPickerModal";
import { UploadDropzone } from "@/components/workspace/UploadDropzone";
import { formatForecastAccuracy, UX_COPY } from "@/lib/uxCopy";
import { useWorkspaceStore } from "@/store/workspaceStore";

function wrap(node: React.ReactNode) {
  return <TooltipProvider delayDuration={0}>{node}</TooltipProvider>;
}

describe("Phase 8A shell, onboarding, uxCopy & shadcn dialogs", () => {
  beforeEach(() => {
    useWorkspaceStore.getState().clearWorkspace();
    useWorkspaceStore.getState().setCommandPaletteOpen(false);
    vi.restoreAllMocks();
  });

  it("renders 3-step onboarding and loads real sample dataset on 1 click", async () => {
    const HASH = "f".repeat(64);
    const sampleList = [
      {
        sample_id: "ecommerce",
        title: "E-commerce Sales & Orders",
        subtitle: "25K rows · Orders, revenue & regions",
        filename: "ecommerce_dirty.csv",
        source_format: "csv",
        file_size_bytes: 2_695_603,
        available: true,
      },
      {
        sample_id: "finance",
        title: "Company Finance Ledger",
        subtitle: "Multi-sheet Excel workbook",
        filename: "finance_multisheet.xlsx",
        source_format: "xlsx",
        file_size_bytes: 203_862,
        available: true,
      },
      {
        sample_id: "saas",
        title: "SaaS Subscriptions & Churn",
        subtitle: "10K rows · MRR & churn",
        filename: "saas_metrics_dirty.csv",
        source_format: "csv",
        file_size_bytes: 621_194,
        available: true,
      },
    ];

    const uploadPayload = {
      workspace_id: "ws_sample_ecom",
      dataset_name: "E-commerce Sales & Orders",
      source_format: "csv",
      available_sheets: [],
      selected_sheet: null,
      profile_raw: {
        workspace_id: "ws_sample_ecom",
        dataset_name: "E-commerce Sales & Orders",
        source_format: "csv",
        dataset_version_hash: HASH,
        row_count: 100,
        column_count: 1,
        file_size_bytes: 1000,
        duplicate_row_count: 0,
        duplicate_row_rate: 0,
        encoding: "utf-8",
        has_time_dimension: false,
        time_gap_count: 0,
        columns: [],
        pii_warnings: [],
        profiled_at: "2026-12-31T16:00:00Z",
        profile_duration_ms: 10,
      },
      profile_cleaned: {
        workspace_id: "ws_sample_ecom",
        dataset_name: "E-commerce Sales & Orders",
        source_format: "csv",
        dataset_version_hash: HASH,
        row_count: 100,
        column_count: 1,
        file_size_bytes: 1000,
        duplicate_row_count: 0,
        duplicate_row_rate: 0,
        encoding: "utf-8",
        has_time_dimension: false,
        time_gap_count: 0,
        columns: [],
        pii_warnings: [],
        profiled_at: "2026-12-31T16:00:00Z",
        profile_duration_ms: 10,
      },
      health_raw: {
        workspace_id: "ws_sample_ecom",
        dataset_version_hash: HASH,
        overall_score: 90,
        grade: "A",
        dimensions: [
          { name: "completeness", score: 92, weight: 0.25, summary: "Minimal nulls" },
          { name: "consistency", score: 90, weight: 0.2, summary: "Consistent" },
          { name: "uniqueness", score: 88, weight: 0.2, summary: "Low dupes" },
          { name: "validity", score: 90, weight: 0.2, summary: "Valid formats" },
          { name: "timeliness", score: 90, weight: 0.15, summary: "Valid dates" },
        ],
        findings: [],
        evaluated_at: "2026-12-31T16:00:00Z",
      },
      health_cleaned: {
        workspace_id: "ws_sample_ecom",
        dataset_version_hash: HASH,
        overall_score: 95,
        grade: "A",
        dimensions: [
          { name: "completeness", score: 96, weight: 0.25, summary: "Cleaned" },
          { name: "consistency", score: 95, weight: 0.2, summary: "Normalized" },
          { name: "uniqueness", score: 95, weight: 0.2, summary: "Deduplicated" },
          { name: "validity", score: 95, weight: 0.2, summary: "Valid" },
          { name: "timeliness", score: 94, weight: 0.15, summary: "Continuous" },
        ],
        findings: [],
        evaluated_at: "2026-12-31T16:00:00Z",
      },
      recipe: {
        recipe_id: "rcp_sample",
        workspace_id: "ws_sample_ecom",
        source_version_hash: HASH,
        target_version_hash: HASH,
        steps: [],
        updated_at: "2026-12-31T16:00:00Z",
      },
    };

    const fetchMock = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(
        new Response(JSON.stringify(sampleList), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        }),
      )
      .mockResolvedValueOnce(
        new Response(JSON.stringify(uploadPayload), {
          status: 201,
          headers: { "Content-Type": "application/json" },
        }),
      )
      .mockResolvedValueOnce(
        new Response(JSON.stringify([]), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        }),
      );

    render(wrap(<UploadDropzone />));

    expect(screen.getByText("Upload or pick a sample")).toBeInTheDocument();
    await waitFor(() => {
      expect(screen.getByText("E-commerce Sales & Orders")).toBeInTheDocument();
    });
    expect(screen.getByText("Company Finance Ledger")).toBeInTheDocument();
    expect(screen.getByText("SaaS Subscriptions & Churn")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /E-commerce Sales & Orders/i }));
    await waitFor(() => {
      expect(useWorkspaceStore.getState().activeWorkspaceId).toBe("ws_sample_ecom");
    });
    expect(useWorkspaceStore.getState().activeTab).toBe("data");
    expect(fetchMock).toHaveBeenCalledTimes(3);
  });

  it("opens SheetPickerModal as accessible Dialog with plain-language modes", () => {
    useWorkspaceStore.setState({
      activeWorkspaceId: "ws_xlsx",
      availableSheets: ["Sheet1", "Sales_Data_2025"],
      selectedSheet: "Sheet1",
      sheetPickerOpen: true,
    });

    render(wrap(<SheetPickerModal />));
    expect(screen.getByRole("dialog")).toBeInTheDocument();
    expect(screen.getByText(UX_COPY.sheetPicker.singleLabel)).toBeInTheDocument();
    expect(screen.getByText(UX_COPY.sheetPicker.mergeLabel)).toBeInTheDocument();
    expect(screen.getByText("Sales_Data_2025")).toBeInTheDocument();
  });

  it("opens CommandPalette CommandDialog with grouped plain-language actions", () => {
    useWorkspaceStore.getState().setCommandPaletteOpen(true);
    render(wrap(<CommandPalette />));

    expect(screen.getByRole("dialog")).toBeInTheDocument();
    expect(screen.getByText("Navigate")).toBeInTheDocument();
    expect(screen.getByText("Ask AI")).toBeInTheDocument();
    expect(screen.getByText("Export")).toBeInTheDocument();
    expect(screen.getByText("Appearance")).toBeInTheDocument();
    expect(screen.getByText("Overview")).toBeInTheDocument();
    expect(screen.getByText("Data & Health")).toBeInTheDocument();
    expect(screen.getByText("Predict & What-If")).toBeInTheDocument();
    expect(screen.getByText("Exports")).toBeInTheDocument();
  });

  it("formats plain-language forecast accuracy safely", () => {
    expect(formatForecastAccuracy(11.65)).toBe("Forecast Accuracy: 88.3%");
    expect(formatForecastAccuracy(null)).toBe("Accuracy: —");
  });
});
