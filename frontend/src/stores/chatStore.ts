import { create } from "zustand";
import { subscribeToRun } from "../lib/agui-client";
import { api } from "../lib/api";
import { applyAguiEvent, type EventReducedState } from "../lib/event-reducer";
import type { AguiEvent } from "../types/agui";
import type { RunStatus, SurfaceState, Thread } from "../types/chat";
import { useLayoutStore } from "./layoutStore";

let unsubscribeRun: (() => void) | null = null;

interface ChatState extends EventReducedState {
  threads: Thread[];
  activeThreadId: string | null;
  activeArtifactId: string | null;
  activeRunId: string | null;
  actionIds: Record<string, string>;

  loadThreads: () => Promise<void>;
  createThread: () => Promise<void>;
  selectThread: (threadId: string) => Promise<void>;
  deleteThread: (threadId: string) => Promise<void>;
  sendMessage: (text: string) => Promise<void>;
  cancelRun: () => Promise<void>;
  subscribeToActiveRun: (runId: string) => void;
  applyEvent: (event: AguiEvent) => void;
  submitSurfaceAction: (
    surfaceId: string,
    action: { name: string; context: Record<string, unknown> },
  ) => Promise<void>;
  markSurfaceAnswered: (surfaceId: string) => void;
  setActiveArtifact: (artifactId: string | null) => void;
}

function stopCurrentSubscription() {
  unsubscribeRun?.();
  unsubscribeRun = null;
}

function surfaceStatusFromServer(status: string): SurfaceState["status"] {
  return status === "answered" ? "answered" : "awaiting_input";
}

export const useChatStore = create<ChatState>((set, get) => ({
  threads: [],
  activeThreadId: null,
  items: [],
  surfaces: [],
  artifacts: [],
  activeArtifactId: null,
  runStatus: "idle" as RunStatus,
  activeRunId: null,
  actionIds: {},
  errorMessage: null,

  loadThreads: async () => {
    const threads = await api.listThreads();
    set({ threads });
    if (get().activeThreadId === null && threads.length > 0) {
      await get().selectThread(threads[0].id);
    }
  },

  createThread: async () => {
    const thread = await api.createThread();
    set((state) => ({ threads: [thread, ...state.threads] }));
    await get().selectThread(thread.id);
  },

  selectThread: async (threadId) => {
    stopCurrentSubscription();
    const detail = await api.getThread(threadId);
    set({
      activeThreadId: threadId,
      items: detail.messages.map((message) => ({
        kind: "message" as const,
        id: message.id,
        role: message.role === "user" ? ("user" as const) : ("assistant" as const),
        content: message.content,
      })),
      surfaces: detail.surfaces.map((surface) => ({
        id: surface.id,
        status: surfaceStatusFromServer(surface.status),
        messages: surface.definition,
      })),
      artifacts: detail.artifacts,
      activeArtifactId: detail.artifacts.at(-1)?.id ?? null,
      runStatus: "idle",
      activeRunId: null,
      errorMessage: null,
      actionIds: {},
    });
    await resumeIfRunActive(detail.runs);
  },

  deleteThread: async (threadId) => {
    await api.deleteThread(threadId);
    set((state) => ({ threads: state.threads.filter((thread) => thread.id !== threadId) }));
    if (get().activeThreadId === threadId) {
      stopCurrentSubscription();
      set({
        activeThreadId: null,
        items: [],
        surfaces: [],
        artifacts: [],
        activeArtifactId: null,
        runStatus: "idle",
        activeRunId: null,
      });
    }
  },

  sendMessage: async (text) => {
    const threadId = get().activeThreadId;
    if (threadId === null) return;
    set((state) => ({
      items: [
        ...state.items,
        { kind: "message", id: `local_${crypto.randomUUID()}`, role: "user", content: text },
      ],
      runStatus: "running",
    }));
    const { run_id } = await api.startRun(threadId, text);
    get().subscribeToActiveRun(run_id);
  },

  cancelRun: async () => {
    const runId = get().activeRunId;
    if (runId === null) return;
    await api.cancelRun(runId);
  },

  subscribeToActiveRun: (runId) => {
    stopCurrentSubscription();
    set({ activeRunId: runId });
    unsubscribeRun = subscribeToRun(runId, {
      onEvent: (event) => get().applyEvent(event),
      onDone: () => {
        unsubscribeRun = null;
      },
      onError: (message) => {
        unsubscribeRun = null;
        set({ errorMessage: message, runStatus: "error" });
      },
    });
  },

  applyEvent: (event) => {
    set((state) => applyAguiEvent(state, event));
    if (event.type === "CUSTOM" && event.name === "artifact.created") {
      const value = event.value as { artifactId: string };
      set({ activeArtifactId: value.artifactId });
      useLayoutStore.getState().setArtifactOpen(true);
    }
    if (event.type === "RUN_FINISHED") void get().loadThreads();
  },

  submitSurfaceAction: async (surfaceId, action) => {
    const state = get();
    const threadId = state.activeThreadId;
    if (threadId === null) return;
    if (state.surfaces.find((surface) => surface.id === surfaceId)?.status === "answered") return;
    const actionId = state.actionIds[surfaceId] ?? crypto.randomUUID();
    set((current) => ({ actionIds: { ...current.actionIds, [surfaceId]: actionId } }));
    try {
      const outcome = await api.submitAction(threadId, {
        action_id: actionId,
        surface_id: surfaceId,
        action,
      });
      get().markSurfaceAnswered(surfaceId);
      if (!outcome.duplicate && outcome.run_id !== null) {
        get().subscribeToActiveRun(outcome.run_id);
      }
    } catch (error) {
      set({ errorMessage: error instanceof Error ? error.message : String(error) });
    }
  },

  markSurfaceAnswered: (surfaceId) => {
    set((state) => ({
      surfaces: state.surfaces.map((surface) =>
        surface.id === surfaceId ? { ...surface, status: "answered" as const } : surface,
      ),
      runStatus: "running",
    }));
  },

  setActiveArtifact: (artifactId) => set({ activeArtifactId: artifactId }),
}));

async function resumeIfRunActive(runs: { id: string; status: string }[]): Promise<void> {
  const latest = runs.at(-1);
  if (latest === undefined) return;
  if (latest.status === "running") {
    useChatStore.setState({ runStatus: "running" });
    useChatStore.getState().subscribeToActiveRun(latest.id);
  } else if (latest.status === "waiting_input") {
    useChatStore.setState({ runStatus: "waiting_input" });
  }
}
