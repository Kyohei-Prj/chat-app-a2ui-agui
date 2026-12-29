import { useEffect, useReducer, useRef } from "react";
import { A2uiSurface } from "@a2ui/react";
import { MessageProcessor, type ProcessableMessage } from "@a2ui/web_core";
import { basicCatalog } from "@a2ui/web_core/catalogs/basic/v1";
import { useChatStore } from "../../stores/chatStore";
import type { SurfaceState } from "../../types/chat";

export function A2UIHost({ threadId }: { threadId: string }) {
  const surfaces = useChatStore((state) => state.surfaces);
  const [, forceRender] = useReducer((count: number) => count + 1, 0);
  const processorRef = useRef<MessageProcessor | null>(null);
  const fedCounts = useRef(new Map<string, number>());

  useEffect(() => {
    const processor = new MessageProcessor([basicCatalog], undefined, {
      outboundListener: handleOutboundMessage,
      unifiedOutbound: true,
    });
    processorRef.current = processor;
    fedCounts.current = new Map();
    feedSurfaces(processor, fedCounts.current);
    forceRender();
    return () => {
      processor.dispose();
      processorRef.current = null;
    };
  }, [threadId]);

  useEffect(() => {
    const processor = processorRef.current;
    if (processor === null) return;
    feedSurfaces(processor, fedCounts.current);
    forceRender();
  }, [surfaces]);

  const processor = processorRef.current;
  if (processor === null) return null;
  const models = Array.from(processor.model.surfacesMap.values());
  if (models.length === 0) return null;

  return (
    <div className="flex flex-col gap-3 px-4 pb-4">
      {models.map((model) => (
        <SurfaceCard
          key={model.id}
          surface={model as unknown as Parameters<typeof A2uiSurface>[0]["surface"]}
          status={statusOf(model.id)}
        />
      ))}
    </div>
  );
}

function statusOf(surfaceId: string): SurfaceState["status"] {
  return useChatStore.getState().surfaces.find((surface) => surface.id === surfaceId)?.status ?? "awaiting_input";
}

function feedSurfaces(processor: MessageProcessor, fedCounts: Map<string, number>) {
  for (const surface of useChatStore.getState().surfaces) {
    feedSurface(processor, fedCounts, surface);
  }
}

function feedSurface(
  processor: MessageProcessor,
  fedCounts: Map<string, number>,
  surface: SurfaceState,
) {
  const fed = fedCounts.get(surface.id) ?? 0;
  if (surface.messages.length <= fed) return;
  processor.processMessages(surface.messages.slice(fed) as readonly ProcessableMessage[]);
  fedCounts.set(surface.id, surface.messages.length);
}

function SurfaceCard({
  surface,
  status,
}: {
  surface: Parameters<typeof A2uiSurface>[0]["surface"];
  status: SurfaceState["status"];
}) {
  return (
    <section className="rounded-xl border border-zinc-300 bg-zinc-100 p-3 text-zinc-900">
      {status === "answered" && <div className="mb-2 text-xs text-zinc-500">回答済み</div>}
      <div className="a2ui-surface">
        <A2uiSurface surface={surface} />
      </div>
    </section>
  );
}

function handleOutboundMessage(message: unknown) {
  if (typeof message !== "object" || message === null || !("action" in message)) return;
  const action = (message as { action: { name?: string; surfaceId?: string; context?: Record<string, unknown> } })
    .action;
  if (action.name !== "submit_choice" || action.surfaceId === undefined) return;
  void useChatStore
    .getState()
    .submitSurfaceAction(action.surfaceId, { name: action.name, context: action.context ?? {} });
}
