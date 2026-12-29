import type { AguiEvent } from "../types/agui";

const TERMINAL_TYPES = new Set(["RUN_FINISHED", "RUN_ERROR"]);
const RECONNECT_DELAY_MS = 1000;

export function subscribeToRun(
  runId: string,
  handlers: { onEvent: (event: AguiEvent) => void; onDone: () => void },
): () => void {
  const controller = new AbortController();
  let stopped = false;
  let closedByTerminal = false;
  let lastSeq = 0;

  void runLoop();

  return () => {
    stopped = true;
    closedByTerminal = true;
    controller.abort();
  };

  async function runLoop() {
    while (!stopped && !closedByTerminal) {
      try {
        await connectAndRead();
      } catch {
        if (stopped || closedByTerminal) break;
      }
      if (stopped || closedByTerminal) break;
      await new Promise((resolve) => setTimeout(resolve, RECONNECT_DELAY_MS));
    }
    if (!stopped) handlers.onDone();
  }

  async function connectAndRead() {
    const query = lastSeq > 0 ? `?last_event_id=${lastSeq}` : "";
    const response = await fetch(`/api/runs/${runId}/events${query}`, {
      signal: controller.signal,
      headers: { Accept: "text/event-stream" },
    });
    if (!response.ok || !response.body) throw new Error(`SSE connect failed: ${response.status}`);

    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";
    while (!stopped && !closedByTerminal) {
      const { done, value } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      let frameEnd = buffer.indexOf("\n\n");
      while (frameEnd >= 0 && !stopped && !closedByTerminal) {
        const frame = buffer.slice(0, frameEnd);
        buffer = buffer.slice(frameEnd + 2);
        consumeFrame(frame);
        frameEnd = buffer.indexOf("\n\n");
      }
    }
  }

  function consumeFrame(frame: string) {
    if (frame.startsWith(":")) return;
    let seq = lastSeq;
    let data: string | null = null;
    for (const line of frame.split("\n")) {
      if (line.startsWith("id: ")) seq = Number(line.slice(4));
      if (line.startsWith("data: ")) data = line.slice(6);
    }
    if (data === null || !Number.isFinite(seq)) return;
    if (seq <= lastSeq) return;
    lastSeq = seq;
    const event = JSON.parse(data) as AguiEvent;
    if (TERMINAL_TYPES.has(event.type)) closedByTerminal = true;
    handlers.onEvent(event);
  }
}
