import type { GlobalFilter } from "@apex-bi/contracts";
import { buildApiHeaders } from "./runtimeConfig";
import {
  ApiErrorEnvelopeSchema,
  parseCopilotSSEEvent,
  parsePipelineSSEEvent,
  type CopilotSSEEvent,
  type PipelineSSEEvent,
} from "./schemas";

export interface RawSSEFrame {
  event: string;
  data: string;
}

/**
 * Pure incremental SSE frame parser handling CRLF/LF, multi-line data fields,
 * and frames split arbitrarily across network ReadableStream chunks.
 */
export function parseSSEBuffer(buffer: string): {
  frames: RawSSEFrame[];
  remainder: string;
} {
  const normalized = buffer.replaceAll("\r\n", "\n");
  const blocks = normalized.split("\n\n");
  const remainder = blocks.pop() ?? "";
  const frames: RawSSEFrame[] = [];

  for (const block of blocks) {
    if (!block.trim()) {
      continue;
    }
    let event = "message";
    const dataLines: string[] = [];

    for (const line of block.split("\n")) {
      if (line.startsWith(":")) {
        continue;
      }
      if (line.startsWith("event:")) {
        event = line.slice(6).trim();
      } else if (line.startsWith("data:")) {
        const piece = line.slice(5);
        dataLines.push(piece.startsWith(" ") ? piece.slice(1) : piece);
      }
    }

    if (dataLines.length > 0) {
      frames.push({ event, data: dataLines.join("\n") });
    }
  }

  return { frames, remainder };
}

export class SSEStreamError extends Error {
  readonly status: number;
  readonly code: string;

  constructor(message: string, status: number, code = "sse_stream_error") {
    super(message);
    this.name = "SSEStreamError";
    this.status = status;
    this.code = code;
  }
}

export interface StreamDashboardOptions {
  apiBaseUrl: string;
  workspaceId: string;
  signal?: AbortSignal;
  onEvent: (evt: PipelineSSEEvent) => void;
}

export async function streamDashboardGenerate(
  options: StreamDashboardOptions,
): Promise<void> {
  const url = `${options.apiBaseUrl}/api/v1/workspaces/${encodeURIComponent(
    options.workspaceId,
  )}/dashboard/generate`;

  const response = await fetch(url, {
    method: "POST",
    headers: { Accept: "text/event-stream", ...buildApiHeaders(true) },
    cache: "no-store",
    ...(options.signal ? { signal: options.signal } : {}),
  });

  if (!response.ok) {
    let message = `Dashboard generation failed (HTTP ${response.status}).`;
    let code = "http_error";
    try {
      const json: unknown = await response.json();
      const parsed = ApiErrorEnvelopeSchema.safeParse(json);
      if (parsed.success) {
        message = parsed.data.error.message;
        code = parsed.data.error.code;
      }
    } catch {
      // Preserve generic HTTP error text when body is non-JSON.
    }
    throw new SSEStreamError(message, response.status, code);
  }

  if (!response.body) {
    throw new SSEStreamError("Server did not return a readable SSE stream.", 502);
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder("utf-8");
  let pending = "";

  try {
    while (true) {
      const { value, done } = await reader.read();
      if (done) {
        break;
      }
      pending += decoder.decode(value, { stream: true });
      const { frames, remainder } = parseSSEBuffer(pending);
      pending = remainder;

      for (const frame of frames) {
        const parsed = parsePipelineSSEEvent(frame.event, frame.data);
        if (parsed) {
          options.onEvent(parsed);
        }
      }
    }

    pending += decoder.decode();
    if (pending.trim()) {
      const { frames } = parseSSEBuffer(`${pending}\n\n`);
      for (const frame of frames) {
        const parsed = parsePipelineSSEEvent(frame.event, frame.data);
        if (parsed) {
          options.onEvent(parsed);
        }
      }
    }
  } finally {
    reader.releaseLock();
  }
}

export interface StreamCopilotOptions {
  apiBaseUrl: string;
  workspaceId: string;
  message: string;
  sessionId?: string | null;
  activeFilters: GlobalFilter[];
  chartContext?: { chart_id?: string | null; title: string; sql?: string | null } | null;
  signal?: AbortSignal;
  onEvent: (evt: CopilotSSEEvent) => void;
}

export async function streamCopilotChat(options: StreamCopilotOptions): Promise<void> {
  const url = `${options.apiBaseUrl}/api/v1/workspaces/${encodeURIComponent(
    options.workspaceId,
  )}/chat`;

  const response = await fetch(url, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Accept: "text/event-stream",
      ...buildApiHeaders(true),
    },
    body: JSON.stringify({
      message: options.message,
      session_id: options.sessionId ?? null,
      active_filters: options.activeFilters,
      chart_context: options.chartContext ?? null,
    }),
    cache: "no-store",
    ...(options.signal ? { signal: options.signal } : {}),
  });

  if (!response.ok) {
    let message = `Copilot request failed (HTTP ${response.status}).`;
    let code = "http_error";
    try {
      const json: unknown = await response.json();
      const parsed = ApiErrorEnvelopeSchema.safeParse(json);
      if (parsed.success) {
        message = parsed.data.error.message;
        code = parsed.data.error.code;
      }
    } catch {
      // Preserve generic HTTP message.
    }
    throw new SSEStreamError(message, response.status, code);
  }

  if (!response.body) {
    throw new SSEStreamError("Server did not return a readable Copilot SSE stream.", 502);
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder("utf-8");
  let pending = "";

  try {
    while (true) {
      const { value, done } = await reader.read();
      if (done) {
        break;
      }
      pending += decoder.decode(value, { stream: true });
      const { frames, remainder } = parseSSEBuffer(pending);
      pending = remainder;

      for (const frame of frames) {
        const parsed = parseCopilotSSEEvent(frame.event, frame.data);
        if (parsed) {
          options.onEvent(parsed);
        }
      }
    }

    pending += decoder.decode();
    if (pending.trim()) {
      const { frames } = parseSSEBuffer(`${pending}\n\n`);
      for (const frame of frames) {
        const parsed = parseCopilotSSEEvent(frame.event, frame.data);
        if (parsed) {
          options.onEvent(parsed);
        }
      }
    }
  } finally {
    reader.releaseLock();
  }
}
