"""API-level verification of the AG-UI x A2UI chat backend.

Runs the MVP predicate against a live server (default http://localhost:8000)
with a live llama-server behind it. Exits non-zero on the first failed step.

Usage: uv run python ../scripts/verify_backend.py [base_url]
"""

import json
import sys
import time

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
        components = messages[1]["updateComponents"]["components"]
        check(
            any(c["component"] == "ChoicePicker" for c in components),
            "ChoicePicker component compiled",
        )

        status = client.get(f"/api/threads/{tid}").json()
        runs_by_id = {r["id"]: r["status"] for r in status["runs"]}
        check(runs_by_id.get(run["run_id"]) == "waiting_input", "run paused as waiting_input")

        surfaces = client.get(f"/api/threads/{tid}/surfaces").json()
        question_id = next(s["question_id"] for s in surfaces if s["id"] == surface_id)
        bad = client.post(
            f"/api/threads/{tid}/actions",
            json={
                "action_id": "verify_bad",
                "surface_id": surface_id,
                "action": {"name": "submit_choice", "context": {"questionId": question_id, "selected": ["gRPC"]}},
            },
        )
        check(bad.status_code == 422, "invalid option value rejected", str(bad.status_code))

        action_body = {
            "action_id": "verify_ok",
            "surface_id": surface_id,
            "action": {"name": "submit_choice", "context": {"questionId": question_id, "selected": ["SSE"]}},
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
        check(
            any(s["status"] == "answered" for s in restored["surfaces"]),
            "thread detail restores answered surface",
        )

        deleted = client.delete(f"/api/threads/{tid}")
        check(deleted.status_code == 204, "delete thread")

    print()
    if failures:
        print(f"{len(failures)} check(s) failed: {failures}")
        sys.exit(1)
    print("all checks passed")


if __name__ == "__main__":
    main()
