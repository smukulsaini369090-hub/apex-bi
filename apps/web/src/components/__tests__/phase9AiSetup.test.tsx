import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { AiSetupCards } from "@/components/settings/AiSetupCards";
import { AiStatusBadge } from "@/components/settings/AiStatusBadge";
import { TooltipProvider } from "@/components/ui/tooltip";
import { useWorkspaceStore } from "@/store/workspaceStore";

const testAiMock = vi.fn();
const saveAiMock = vi.fn();
const disconnectAiMock = vi.fn();

vi.mock("@/lib/api/client", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/api/client")>();
  return {
    ...actual,
    testAiSettings: (...args: unknown[]) => testAiMock(...args),
    saveAiSettings: (...args: unknown[]) => saveAiMock(...args),
    disconnectAiSettings: (...args: unknown[]) => disconnectAiMock(...args),
  };
});

describe("Phase 9 Frontend AI Setup Hub", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    useWorkspaceStore.setState({
      aiStatus: {
        status: "offline_mode",
        source: "none",
        provider: "none",
        masked_keys: [],
        key_count: 0,
        offline_features_ready: true,
        ai_features_ready: false,
      },
      aiSetupOpen: false,
      aiSetupContext: null,
      offlineBannerDismissed: false,
    });
  });

  it("renders 3 Smart Setup Cards with safe external link and password masking toggle", () => {
    render(
      <TooltipProvider>
        <AiSetupCards />
      </TooltipProvider>,
    );

    expect(screen.getByRole("heading", { name: "Google Gemini" })).toBeTruthy();
    expect(screen.getByRole("heading", { name: "Local AI / Custom Router" })).toBeTruthy();
    expect(screen.getByRole("heading", { name: "Offline Analytics Mode" })).toBeTruthy();

    const keyLink = screen.getByRole("link", { name: /Get Free Gemini API Key/i });
    expect(keyLink.getAttribute("href")).toBe("https://aistudio.google.com/apikey");
    expect(keyLink.getAttribute("target")).toBe("_blank");
    expect(keyLink.getAttribute("rel")).toContain("noopener");
    expect(keyLink.getAttribute("rel")).toContain("noreferrer");

    const keyInput = screen.getByLabelText("API Key") as HTMLInputElement;
    expect(keyInput.type).toBe("password");
    fireEvent.click(screen.getByRole("button", { name: "Show Gemini API key" }));
    expect(keyInput.type).toBe("text");
    fireEvent.click(screen.getByRole("button", { name: "Hide Gemini API key" }));
    expect(keyInput.type).toBe("password");
  });

  it("shows plain-English guidance on failed Gemini key probe", async () => {
    testAiMock.mockResolvedValue({
      ok: false,
      provider: "gemini",
      http_status: 401,
      headline: "API key was rejected (HTTP 401).",
      guidance: "Check that you copied the full key from Google AI Studio without extra spaces.",
      verified_key_count: 0,
      per_key_results: [
        {
          masked_preview: "AIza...9999",
          status: "invalid",
          http_status: 401,
          reason: "API key was rejected (HTTP 401).",
        },
      ],
    });

    render(
      <TooltipProvider>
        <AiSetupCards />
      </TooltipProvider>,
    );

    fireEvent.change(screen.getByLabelText("API Key"), {
      target: { value: "AIzaFAKE_TEST_KEY_9999" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Test & Connect" }));

    await waitFor(() => {
      expect(screen.getByText("API key was rejected (HTTP 401).")).toBeTruthy();
      expect(screen.getByText(/copied the full key/i)).toBeTruthy();
      expect(screen.getByText("AIza...9999")).toBeTruthy();
    });
    expect(saveAiMock).not.toHaveBeenCalled();
  });

  it("selects Local AI presets and auto-connects after model detection", async () => {
    testAiMock.mockResolvedValue({
      ok: true,
      provider: "openai_compat",
      http_status: 200,
      headline: "Connected — detected 2 models.",
      detected_models: ["qwen2.5-coder:14b", "llama3.2:latest"],
      recommended_fast_model: "qwen2.5-coder:14b",
      recommended_reasoning_model: "qwen2.5-coder:14b",
      verified_key_count: 1,
    });
    saveAiMock.mockResolvedValue({
      status: "connected",
      source: "frontend",
      provider: "openai_compat",
      masked_keys: [],
      key_count: 0,
      base_url: "http://localhost:4000/v1",
      fast_model: "qwen2.5-coder:14b",
      reasoning_model: "qwen2.5-coder:14b",
      available_models: ["qwen2.5-coder:14b", "llama3.2:latest"],
      offline_features_ready: true,
      ai_features_ready: true,
    });

    const onConnected = vi.fn();
    render(
      <TooltipProvider>
        <AiSetupCards onConnected={onConnected} />
      </TooltipProvider>,
    );

    fireEvent.click(screen.getByRole("button", { name: "LiteLLM" }));
    const urlInput = screen.getByLabelText("Base URL") as HTMLInputElement;
    expect(urlInput.value).toBe("http://localhost:4000/v1");

    fireEvent.click(screen.getByRole("button", { name: "Detect Models & Connect" }));
    await waitFor(() => {
      expect(saveAiMock).toHaveBeenCalledWith(
        expect.objectContaining({
          provider: "openai_compat",
          base_url: "http://localhost:4000/v1",
          fast_model: "qwen2.5-coder:14b",
        }),
      );
      expect(onConnected).toHaveBeenCalledTimes(1);
    });
  });

  it("displays masked keys in Connected state and supports Disconnect", async () => {
    useWorkspaceStore.setState({
      aiStatus: {
        status: "connected",
        source: "frontend",
        provider: "gemini",
        masked_keys: ["AQ.A...oFcg", "AIza...Ub6Q"],
        key_count: 2,
        fast_model: "gemini-3.5-flash-lite",
        reasoning_model: "gemini-3.5-pro",
        available_models: ["gemini-3.5-flash-lite", "gemini-3.5-pro"],
        offline_features_ready: true,
        ai_features_ready: true,
      },
    });
    disconnectAiMock.mockResolvedValue({
      status: "offline_mode",
      source: "none",
      provider: "none",
      masked_keys: [],
      key_count: 0,
      offline_features_ready: true,
      ai_features_ready: false,
    });

    render(
      <TooltipProvider>
        <AiStatusBadge />
        <AiSetupCards />
      </TooltipProvider>,
    );

    expect(screen.getByRole("button", { name: /AI Ready/i })).toBeTruthy();
    expect(screen.getByText("AQ.A...oFcg")).toBeTruthy();
    expect(screen.getByText("AIza...Ub6Q")).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "Disconnect" }));
    await waitFor(() => {
      expect(disconnectAiMock).toHaveBeenCalledTimes(1);
      expect(screen.getByRole("button", { name: /Connect AI/i })).toBeTruthy();
    });
  });

  it("dismisses offline setup banner cleanly via Continue Offline", () => {
    const onContinueOffline = vi.fn();
    render(
      <TooltipProvider>
        <AiSetupCards onContinueOffline={onContinueOffline} />
      </TooltipProvider>,
    );

    fireEvent.click(screen.getByRole("button", { name: "Continue Offline" }));
    expect(useWorkspaceStore.getState().offlineBannerDismissed).toBe(true);
    expect(onContinueOffline).toHaveBeenCalledTimes(1);
  });

  it("saves only verified Gemini keys and skips invalid keys on partial success", async () => {
    testAiMock.mockResolvedValue({
      ok: true,
      provider: "gemini",
      http_status: 200,
      headline: "Connected to Google Gemini (1 of 2 keys verified).",
      detected_models: ["gemini-3.5-flash-lite"],
      recommended_fast_model: "gemini-3.5-flash-lite",
      recommended_reasoning_model: "gemini-3.5-flash-lite",
      verified_key_count: 1,
      per_key_results: [
        {
          masked_preview: "3186...5593",
          status: "invalid",
          http_status: 400,
          reason: "API key was rejected (HTTP 400).",
        },
        {
          masked_preview: "AQ.A...oFcg",
          status: "valid",
          http_status: 200,
          reason: "Verified live (gemini-3.5-flash-lite)",
        },
      ],
    });
    saveAiMock.mockResolvedValue({
      status: "connected",
      source: "frontend",
      provider: "gemini",
      masked_keys: ["AQ.A...oFcg"],
      key_count: 1,
      fast_model: "gemini-3.5-flash-lite",
      reasoning_model: "gemini-3.5-flash-lite",
      available_models: ["gemini-3.5-flash-lite"],
      offline_features_ready: true,
      ai_features_ready: true,
    });

    render(
      <TooltipProvider>
        <AiSetupCards />
      </TooltipProvider>,
    );

    fireEvent.change(screen.getByLabelText("API Key"), {
      target: { value: "3186_BAD_VALUE_5593" },
    });
    fireEvent.click(screen.getByRole("button", { name: /\+ Add backup keys/i }));
    fireEvent.click(screen.getByRole("button", { name: /^Add backup key$/i }));
    fireEvent.change(screen.getByLabelText("Backup Gemini API key 1"), {
      target: { value: "AQ.FAKE_VALID_KEY_oFcg" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Test & Connect" }));

    await waitFor(() => {
      expect(saveAiMock).toHaveBeenCalledWith(
        expect.objectContaining({
          provider: "gemini",
          api_keys: ["AQ.FAKE_VALID_KEY_oFcg"],
          fast_model: "gemini-3.5-flash-lite",
          reasoning_model: "gemini-3.5-flash-lite",
        }),
      );
    });
  });
});
