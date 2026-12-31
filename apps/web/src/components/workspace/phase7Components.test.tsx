import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ExportMenu } from "@/components/workspace/ExportMenu";
import { WorkspaceSidebar } from "@/components/workspace/WorkspaceSidebar";
import type { WorkspaceSummary } from "@/lib/api/schemas";
import { useWorkspaceStore } from "@/store/workspaceStore";

const HASH = "e".repeat(64);
const sampleWorkspaces: WorkspaceSummary[] = [
  {
    workspace_id: "ws_alpha",
    dataset_name: "ecommerce_dirty.csv",
    source_format: "csv",
    file_size_bytes: 2_690_000,
    raw_version_hash: HASH,
    cleaned_version_hash: HASH,
    selected_sheet: null,
    available_sheets: [],
    created_at: "2026-12-31T12:00:00Z",
    updated_at: "2026-12-31T15:00:00Z",
    row_count: 24250,
    column_count: 11,
    health_score: 91.4,
    health_grade: "A",
    has_dashboard: true,
    pinned_count: 1,
  },
  {
    workspace_id: "ws_beta",
    dataset_name: "finance_multisheet.xlsx",
    source_format: "xlsx",
    file_size_bytes: 195_000,
    raw_version_hash: HASH,
    cleaned_version_hash: HASH,
    selected_sheet: "Ledger",
    available_sheets: ["Ledger", "Budgets"],
    created_at: "2026-12-31T11:00:00Z",
    updated_at: "2026-12-31T14:00:00Z",
    row_count: 4200,
    column_count: 9,
    health_score: 86.2,
    health_grade: "B",
    has_dashboard: false,
    pinned_count: 0,
  },
];

describe("Phase 7 WorkspaceSidebar & ExportMenu", () => {
  beforeEach(() => {
    useWorkspaceStore.getState().clearWorkspace();
    useWorkspaceStore.getState().setWorkspaces(sampleWorkspaces);
    vi.restoreAllMocks();
  });

  it("filters workspaces, renames inline, and confirms deletion", async () => {
    const fetchMock = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({ ...sampleWorkspaces[0], dataset_name: "Q4 E-Commerce" }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        ),
      )
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ workspace_id: "ws_beta", deleted: true }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        }),
      );

    const onSelect = vi.fn();
    const onRefresh = vi.fn();
    const onClose = vi.fn();

    render(
      <WorkspaceSidebar
        open
        onClose={onClose}
        onSelectWorkspace={onSelect}
        onRefreshWorkspaces={onRefresh}
      />,
    );

    expect(screen.getByText("ecommerce_dirty.csv")).toBeInTheDocument();
    expect(screen.getByText("finance_multisheet.xlsx")).toBeInTheDocument();

    // Filter
    fireEvent.change(screen.getByLabelText("Filter saved workspaces"), {
      target: { value: "ecommerce" },
    });
    expect(screen.queryByText("finance_multisheet.xlsx")).not.toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Filter saved workspaces"), {
      target: { value: "" },
    });

    // Rename
    fireEvent.click(screen.getByRole("button", { name: "Rename ecommerce_dirty.csv" }));
    fireEvent.change(screen.getByLabelText("New workspace name"), {
      target: { value: "Q4 E-Commerce" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save workspace name" }));
    await waitFor(() => {
      expect(screen.getByText("Q4 E-Commerce")).toBeInTheDocument();
    });

    // Delete with confirmation
    fireEvent.click(screen.getByRole("button", { name: "Delete finance_multisheet.xlsx" }));
    fireEvent.click(screen.getByRole("button", { name: "Confirm" }));
    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledTimes(2);
    });
    await waitFor(() => {
      expect(screen.queryByText("finance_multisheet.xlsx")).not.toBeInTheDocument();
    });
  });

  it("opens ExportMenu and triggers PDF blob download with status feedback", async () => {
    useWorkspaceStore.setState({ activeWorkspaceId: "ws_alpha" });

    const origCreate = URL.createObjectURL;
    const origRevoke = URL.revokeObjectURL;
    URL.createObjectURL = vi.fn(() => "blob:apex-test");
    URL.revokeObjectURL = vi.fn();
    const clickSpy = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});

    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(new Blob(["%PDF-1.4 test"], { type: "application/pdf" }), {
        status: 200,
        headers: {
          "Content-Type": "application/pdf",
          "Content-Disposition": 'attachment; filename="report.pdf"; filename*=UTF-8\'\'report.pdf',
        },
      }),
    );

    render(<ExportMenu />);
    fireEvent.click(screen.getByRole("button", { name: /Export/i }));
    fireEvent.click(screen.getByRole("menuitem", { name: /Executive PDF Report/i }));

    await waitFor(() => {
      expect(clickSpy).toHaveBeenCalledTimes(1);
    });
    await waitFor(() => {
      expect(screen.getByText(/Downloaded report\.pdf/)).toBeInTheDocument();
    });

    URL.createObjectURL = origCreate;
    URL.revokeObjectURL = origRevoke;
  });
});
