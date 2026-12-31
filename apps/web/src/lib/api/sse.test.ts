import { afterEach, describe, expect, it, vi } from "vitest";
import { parseSSEBuffer, SSEStreamError, streamDashboardGenerate } from "./sse";

describe("POST SSE ReadableStream parser", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("handles split chunks and CRLF frame boundaries", () => {
    const first = parseSSEBuffer("event: stage_started\r\ndata: {\"stage\":\"dom");
    expect(first.frames).toEqual([]);
    expect(first.remainder).toContain("stage_started");

    const second = parseSSEBuffer(
      `${first.remainder}ain_strategy\",\"stage_index\":1}\r\n\r\nevent: stage_completed\ndata: {"stage":"domain_strategy","stage_index":1}\n\n`,
    );
    expect(second.frames).toHaveLength(2);
    expect(second.frames[0]?.event).toBe("stage_started");
    expect(second.frames[1]?.event).toBe("stage_completed");
    expect(second.remainder).toBe("");
  });

  it("streams chunked POST events and parses valid Zod contracts", async () => {
    const encoder = new TextEncoder();
    const rawFrames =
      'event: stage_started\ndata: {"stage":"domain_strategy","stage_index":1,"model":"gemini-2.5-flash"}\n\n' +
      'event: self_heal_retry\ndata: {"widget_id":"kpi_1","widget_kind":"kpi","attempt":1,"max_retries":3,"error":"bad col"}\n\n' +
      'event: fact_check_result\ndata: {"status":"passed","correction_attempts":0,"total_claims_checked":2,"verified_claims":[],"unverified_claims":[],"cited_keys_valid":["kpi_1.value"],"cited_keys_missing":[]}\n\n';

    const midpoint = Math.floor(rawFrames.length / 2);
    const stream = new ReadableStream<Uint8Array>({
      start(controller) {
        controller.enqueue(encoder.encode(rawFrames.slice(0, midpoint)));
        controller.enqueue(encoder.encode(rawFrames.slice(midpoint)));
        controller.close();
      },
    });

    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(stream, {
        status: 200,
        headers: { "Content-Type": "text/event-stream" },
      }),
    );

    const seen: string[] = [];
    await streamDashboardGenerate({
      apiBaseUrl: "http://127.0.0.1:8000",
      workspaceId: "ws_12345678",
      onEvent: (evt) => seen.push(evt.event),
    });
    expect(seen).toEqual(["stage_started", "self_heal_retry", "fact_check_result"]);
  });

  it("throws typed SSEStreamError on HTTP 503 JSON envelope", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(
        JSON.stringify({
          error: { code: "llm_disabled", message: "AI orchestration is disabled." },
        }),
        { status: 503, headers: { "Content-Type": "application/json" } },
      ),
    );

    await expect(
      streamDashboardGenerate({
        apiBaseUrl: "http://127.0.0.1:8000",
        workspaceId: "ws_12345678",
        onEvent: () => undefined,
      }),
    ).rejects.toMatchObject<Partial<SSEStreamError>>({
      status: 503,
      code: "llm_disabled",
    });
  });
});
