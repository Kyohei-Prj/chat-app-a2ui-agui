# Agent Chat: AG-UI × A2UI

A chat application where **AG-UI** carries agent execution events between backend and
browser, and **A2UI** describes the interactive UI the agent generates. FastAPI runs the
Google ADK agent against a local llama-server. React renders A2UI surfaces with the
official `@a2ui/react` renderer.

## Responsibilities

| Layer | Owns |
| --- | --- |
| AG-UI | Run lifecycle, streamed messages, tool-call events, SSE delivery |
| A2UI | Declarative UI structure (question surfaces today) |
| FastAPI | Event conversion, persistence, action validation, run resume |
| React | Event reduction into state, A2UI rendering, action submission |
| Google ADK + LiteLLM | LLM interaction and tool execution against llama-server |
| SQLite | Threads, messages, runs, events, surfaces, actions, artifacts |

## Architecture

```
React (Vite + Zustand)
  EventSource/fetch SSE  POST /runs, POST /actions
        │                     │
        ▼                     ▼
FastAPI ── RunEventLog (agent_events, seq) ── SSE replay via Last-Event-ID
  │
  ├─ AdkToAguiConverter ── ADK events → AG-UI events (single writer per run)
  ├─ ask_choice tool ────► A2UI v1.0 compiler ──► CUSTOM a2ui.message
  ├─ create_artifact tool ─────────────────────► CUSTOM artifact.created
  └─ Runner (Google ADK)
        │ LiteLlm (openai/…)
        ▼
     llama-server (OpenAI-compatible, localhost:9931)
```

A question pauses the run. The agent calls `ask_choice`, the backend compiles and stores an
A2UI surface, and the run ends as `waiting_input`. The user's answer posts to
`/api/threads/{id}/actions`, is validated against the stored option allowlist, and resumes
the conversation as a new run in the same ADK session. Actions are idempotent by
client-generated id.

## Run it

Prerequisites: a running OpenAI-compatible llama-server (default `http://localhost:9931/v1`),
[uv](https://docs.astral.sh/uv/), [bun](https://bun.sh/).

```bash
# backend
cd backend
uv sync
uv run uvicorn app.main:app --port 8000

# frontend
cd frontend
bun install
bun run dev   # http://localhost:5173, proxies /api to :8000
```

Configuration lives in `backend/.env` (defaults in `backend/app/core/config.py`):
`LLM_BASE_URL`, `LLM_MODEL`, `DB_PATH`. Leave `LLM_MODEL` empty to auto-detect the model
from the server's `/v1/models`.

The question-surface change added `a2ui_surfaces.question` and `answer_labels` columns.
`create_all` does not alter existing tables, so delete `data/chat.db*` once when upgrading.

## Verify

Both harnesses drive the real stack (live llama-server behind them).

```bash
cd backend && uv run python ../scripts/verify_backend.py   # API-level checks
cd scripts && bun install && node verify_ui.mjs            # browser checks (Playwright)
```

`verify_backend.py` covers thread CRUD, SSE streaming, the question/resume loop, option
validation, action idempotency including concurrent duplicates, Last-Event-ID replay,
terminal reconnect, artifacts, and reload restore.
`verify_ui.mjs` walks the full scenario in a browser, including a mid-stream page reload,
and saves screenshots to `/tmp/opencode/ui-evidence/`.

## Question surfaces in the transcript

An `ask_choice` question renders inline in the chat as an interactive A2UI card. After
the answer posts, the card collapses to a static summary (question, options, the chosen
one marked) and the chosen label is appended as a user message bubble. The summary and
the bubble are persisted, so a reload shows the same transcript: the answer survives as
`a2ui_surfaces.answer_labels` plus a label-only user message.

## Known limitations

- ADK sessions live in memory. After a server restart the conversation is rebuilt from
  persisted text messages, so past tool-call structure is not restored.
- The SSE client retries a dropped connection up to five times, then surfaces the error in
  the chat pane. Reloading a thread with a running agent resubscribes to the live stream.

## Layout

```
backend/app/
  api/          threads, runs (SSE), actions, artifacts routers
  agent/        ADK agent factory, prompts, ask_choice/create_artifact tools
  protocols/    agui/ (converter, event log), a2ui/ (compiler, validator)
  services/     run lifecycle, action validation + resume
  db/           SQLAlchemy models (7 tables), async engine
frontend/src/
  components/   layout panes, chat, a2ui question cards, artifact viewer
  lib/          api client, SSE client, event reducer
  stores/       zustand chat + layout stores
scripts/        verification harnesses
```
