"""API-level verification of the AG-UI x A2UI chat backend.

Runs the MVP predicate against a live server (default http://localhost:8000)
with a live llama-server behind it. Exits non-zero on the first failed step.

Usage: uv run python ../scripts/verify_backend.py [base_url]
"""

import asyncio
import json
import sys
import time
import uuid

import httpx

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8000"
TIMEOUT = httpx.Timeout(180.0, connect=10.0)

failures: list[str] = []


def check(ok: bool, label: str, detail: str = "") -> None:
    print(f"{'PASS' if ok else 'FAIL'}: {label}" + (f" ({detail})" if detail else ""))
    if not ok:
        failures.append(label)


def sse_events(client: httpx.Client, run_id: str, last_event_id: int = 0, limit_seconds: float = 150):
    url = f"{BASE}/api/runs/{run_id}/events"
    params = {"last_event_id": str(last_event_id)} if last_event_id else {}
    events = []
    deadline = time.time() + limit_seconds
    with client.stream("GET", url, params=params, timeout=None) as response:
        last_seq = last_event_id
        for line in response.iter_lines():
            if time.time() > deadline:
                break
            if not line.startswith("data:"):
                continue
            payload = json.loads(line[5:])
            events.append(payload)
            if payload["type"] in ("RUN_FINISHED", "RUN_ERROR"):
                break
    return events


def main() -> None:
    with httpx.Client(base_url=BASE, timeout=TIMEOUT) as client:
        check(client.get("/health").status_code == 200, "health endpoint")

        thread = client.post("/api/threads", json={"title": "verify"}).json()
        check("id" in thread, "create thread", thread.get("id", ""))
        tid = thread["id"]

        run = client.post(
            f"/api/threads/{tid}/runs",
            json={"message": "realtime方式を決めたい。ask_choiceツールでSSEとWebSocketの2択を尋ねてください。"},
        ).json()
        check("run_id" in run, "start run", run.get("run_id", ""))

        events = sse_events(client, run["run_id"])
        types = [e["type"] for e in events]
        check(types[0] == "RUN_STARTED", "stream starts with RUN_STARTED")
        check("RUN_FINISHED" in types, "stream ends with RUN_FINISHED")
        custom = next((e for e in events if e["type"] == "CUSTOM" and e.get("name") == "a2ui.message"), None)
        check(custom is not None, "a2ui.message CUSTOM event present")
        if custom is None:
            return
        surface_id = custom["value"]["surfaceId"]
        messages = custom["value"]["messages"]
        check(len(messages) == 3, "surface carries 3 A2UI v1.0 messages")
        check(
            bool(custom["value"].get("question")) and len(custom["value"].get("options", [])) >= 2,
            "a2ui.message event carries question and options",
        )
        components = messages[1]["updateComponents"]["components"]
        check(
            any(c["component"] == "ChoicePicker" for c in components),
            "ChoicePicker component compiled",
        )

        status = client.get(f"/api/threads/{tid}").json()
        runs_by_id = {r["id"]: r["status"] for r in status["runs"]}
        check(runs_by_id.get(run["run_id"]) == "waiting_input", "run paused as waiting_input")

        surfaces = client.get(f"/api/threads/{tid}/surfaces").json()
        surface_row = next(s for s in surfaces if s["id"] == surface_id)
        question_id = surface_row["question_id"]
        first_option = surface_row["options"][0]["value"]
        bad = client.post(
            f"/api/threads/{tid}/actions",
            json={
                "action_id": f"verify_bad_{uuid.uuid4().hex[:8]}",
                "surface_id": surface_id,
                "action": {
                    "name": "submit_choice",
                    "context": {"questionId": question_id, "selected": ["not-an-option-xyz"]},
                },
            },
        )
        check(bad.status_code == 422, "invalid option value rejected", str(bad.status_code))

        action_body = {
            "action_id": f"verify_ok_{uuid.uuid4().hex[:8]}",
            "surface_id": surface_id,
            "action": {"name": "submit_choice", "context": {"questionId": question_id, "selected": [first_option]}},
        }
        outcome = client.post(f"/api/threads/{tid}/actions", json=action_body).json()
        check(outcome.get("duplicate") is False and outcome.get("run_id"), "action accepted, resume run created")
        resume_run_id = outcome["run_id"]

        duplicate = client.post(f"/api/threads/{tid}/actions", json=action_body).json()
        check(duplicate.get("duplicate") is True and duplicate.get("run_id") == resume_run_id, "duplicate action is idempotent")

        resume_events = sse_events(client, resume_run_id)
        resume_types = [e["type"] for e in resume_events]
        text = "".join(
            e.get("delta", "") for e in resume_events if e["type"] == "TEXT_MESSAGE_CONTENT"
        )
        check("RUN_STARTED" in resume_types and "RUN_FINISHED" in resume_types, "resume run streamed")
        check(len(text.strip()) > 0, "resume run produced assistant text", text[:60])

        replayed = sse_events(client, resume_run_id, last_event_id=2, limit_seconds=20)
        check(len(replayed) > 0, "Last-Event-ID replay returns events after cursor")

        terminal_replay = sse_events(client, resume_run_id, last_event_id=999_999, limit_seconds=20)
        check(
            [e["type"] for e in terminal_replay] == ["RUN_FINISHED"],
            "reconnect at terminal seq receives terminal frame and closes",
        )

        artifact_run = client.post(
            f"/api/threads/{tid}/runs",
            json={"message": "今の決定をcreate_artifactツールでmarkdownの設計メモに保存してください。"},
        ).json()
        artifact_events = sse_events(client, artifact_run["run_id"])
        artifact_event = next(
            (e for e in artifact_events if e["type"] == "CUSTOM" and e.get("name") == "artifact.created"), None
        )
        check(artifact_event is not None, "artifact.created CUSTOM event present")

        restored = client.get(f"/api/threads/{tid}").json()
        roles = [m["role"] for m in restored["messages"]]
        check("user" in roles and "assistant" in roles, "thread detail restores messages", str(roles))
        check(len(restored["artifacts"]) >= 1, "thread detail restores artifacts")
        answered_surface = next((s for s in restored["surfaces"] if s["status"] == "answered"), None)
        check(answered_surface is not None, "thread detail restores answered surface")
        first_label = surface_row["options"][0]["label"]
        check(
            answered_surface is not None and answered_surface.get("answer_labels") == [first_label],
            "answered surface carries answer labels",
            str(answered_surface.get("answer_labels") if answered_surface else None),
        )
        check(
            any(m["role"] == "user" and m["content"] == first_label for m in restored["messages"]),
            "answer persisted as label-only user message",
        )
        check(
            answered_surface is not None and "created_at" in answered_surface,
            "surface row carries created_at for timeline ordering",
        )

        race_tid, race_surface, race_question, race_option = asyncio.run(
            fresh_awaiting_surface(BASE)
        )
        same_action_id = f"race_same_{uuid.uuid4().hex[:8]}"
        same_id = asyncio.run(
            race_posts(BASE, race_tid, race_surface, race_question, race_option, [same_action_id, same_action_id])
        )
        accepted = [r for r in same_id if r.status_code == 200 and not r.json()["duplicate"]]
        check(len(accepted) == 1, "concurrent duplicate action_id resumes exactly once")
        run_ids = {r.json()["run_id"] for r in same_id if r.status_code == 200 and r.json()["run_id"]}
        check(len(run_ids) == 1, "duplicate race shares a single resume run", str(run_ids))

        race2_tid, race2_surface, race2_question, race2_option = asyncio.run(
            fresh_awaiting_surface(BASE)
        )
        distinct = asyncio.run(
            race_posts(BASE, race2_tid, race2_surface, race2_question, race2_option, [f"race_a_{uuid.uuid4().hex[:8]}", f"race_b_{uuid.uuid4().hex[:8]}"])
        )
        statuses = sorted(r.status_code for r in distinct)
        check(statuses == [200, 409], "concurrent distinct actions: one accepted, one rejected", str(statuses))

        deleted = client.delete(f"/api/threads/{tid}")
        check(deleted.status_code == 204, "delete thread")

    print()
    if failures:
        print(f"{len(failures)} check(s) failed: {failures}")
        sys.exit(1)
    print("all checks passed")


async def fresh_awaiting_surface(base: str) -> tuple[str, str, str, str]:
    async with httpx.AsyncClient(base_url=base, timeout=TIMEOUT) as client:
        tid = (await client.post("/api/threads", json={"title": "race"})).json()["id"]
        run_id = (
            await client.post(
                f"/api/threads/{tid}/runs",
                json={"message": "quick decision needed. Use ask_choice with two options, first labeled Alpha."},
            )
        ).json()["run_id"]
        async with client.stream("GET", f"/api/runs/{run_id}/events", timeout=None) as response:
            async for line in response.aiter_lines():
                if not line.startswith("data:"):
                    continue
                payload = json.loads(line[5:])
                if payload["type"] == "CUSTOM" and payload.get("name") == "a2ui.message":
                    surfaces = (await client.get(f"/api/threads/{tid}/surfaces")).json()
                    surface = next(s for s in surfaces if s["id"] == payload["value"]["surfaceId"])
                    return tid, surface["id"], surface["question_id"], surface["options"][0]["value"]
                if payload["type"] in ("RUN_FINISHED", "RUN_ERROR"):
                    break
    raise RuntimeError("no awaiting surface emitted")


async def race_posts(
    base: str, thread_id: str, surface_id: str, question_id: str, option: str, action_ids: list[str]
) -> list[httpx.Response]:
    bodies = [
        {
            "action_id": action_id,
            "surface_id": surface_id,
            "action": {"name": "submit_choice", "context": {"questionId": question_id, "selected": [option]}},
        }
        for action_id in action_ids
    ]
    async with httpx.AsyncClient(base_url=base, timeout=TIMEOUT) as client:
        return await asyncio.gather(
            *[client.post(f"/api/threads/{thread_id}/actions", json=body) for body in bodies]
        )


if __name__ == "__main__":
    main()
