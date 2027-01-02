"""Ambiguity gate verification (S-003): design-critical pause via ask_choice.

Live: demo business text -> root must pause before ontology_designer with a
CUSTOM a2ui.message (question + options), run status waiting_input; answering
submit_choice resumes a run that completes the pipeline.

Exits non-zero on the first failed step.

Usage (from backend/): uv run python ../scripts/verify_gate.py [base_url]
"""

import json
import sys
import time
import uuid

import httpx

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8000"
failures: list[str] = []

GATE_TEXT = (
    "出張申請の承認ルール：従業員は出張申請を出張システムに提出する。"
    "部門管理者は出張申請を承認または却下する。却下された出張申請は修正して再提出できる。"
    "同じ出張申請を同時に複数提出することは可能である。"
)


def check(ok: bool, label: str, detail: str = "") -> None:
    print(f"{'PASS' if ok else 'FAIL'}: {label}" + (f" ({detail})" if detail else ""))
    if not ok:
        failures.append(label)


def sse_events(client: httpx.Client, run_id: str, limit_seconds: float) -> list[dict]:
    deadline = time.time() + limit_seconds
    events: list[dict] = []
    with client.stream("GET", f"/api/runs/{run_id}/events", timeout=None) as response:
        for line in response.iter_lines():
            if _collect_line(line, events) or time.time() > deadline:
                break
    return events


def _collect_line(line: str, events: list[dict]) -> bool:
    if not line.startswith("data:"):
        return False
    payload = json.loads(line[5:])
    events.append(payload)
    return payload["type"] in ("RUN_FINISHED", "RUN_ERROR")


def start_run(client: httpx.Client) -> tuple[str, str]:
    thread_id = client.post("/api/threads", json={"title": "verify-gate"}).json()["id"]
    run = client.post(f"/api/threads/{thread_id}/runs", json={"message": GATE_TEXT}).json()
    return thread_id, run["run_id"]


def gate_event(events: list[dict]) -> dict | None:
    return next((e for e in events if e["type"] == "CUSTOM" and e.get("name") == "a2ui.message"), None)


def run_status(client: httpx.Client, thread_id: str, run_id: str) -> str:
    runs = client.get(f"/api/threads/{thread_id}").json()["runs"]
    return next(r["status"] for r in runs if r["id"] == run_id)


def check_pause(events: list[dict], status: str) -> dict | None:
    types = [e["type"] for e in events]
    check(types[0] == "RUN_STARTED", "pause run starts with RUN_STARTED")
    custom = gate_event(events)
    value = custom["value"] if custom else {}
    check(bool(value.get("question")) and len(value.get("options", [])) >= 2, "gate question with >=2 options")
    check("RUN_FINISHED" in types, "paused run finished", str(types[-3:]))
    check(status == "waiting_input", "run paused as waiting_input", status)
    return custom


def surface_row(client: httpx.Client, thread_id: str, surface_id: str) -> dict:
    surfaces = client.get(f"/api/threads/{thread_id}/surfaces").json()
    return next(s for s in surfaces if s["id"] == surface_id)


def submit_answer(client: httpx.Client, thread_id: str, surface_id: str) -> dict:
    row = surface_row(client, thread_id, surface_id)
    outcome = client.post(
        f"/api/threads/{thread_id}/actions",
        json={
            "action_id": str(uuid.uuid4()),
            "surface_id": surface_id,
            "action": {
                "name": "submit_choice",
                "context": {"questionId": row["question_id"], "selected": [row["options"][0]["value"]]},
            },
        },
    )
    check(outcome.status_code == 200, "submit_choice accepted", str(outcome.status_code))
    return outcome.json()


def check_resume(client: httpx.Client, thread_id: str, resume_run_id: str) -> None:
    events = sse_events(client, resume_run_id, 1500)
    types = [e["type"] for e in events]
    check("RUN_FINISHED" in types, "resume run finished", str(types[-3:]))
    check(run_status(client, thread_id, resume_run_id) == "completed", "resume run completed")
    tools = {e.get("toolCallName") for e in events if e["type"] == "TOOL_CALL_START"}
    check(bool(tools), "resume run invoked tools", str(sorted(tools)))


def main() -> None:
    with httpx.Client(base_url=BASE, timeout=httpx.Timeout(60.0, connect=10.0)) as client:
        thread_id, run_id = start_run(client)
        events = sse_events(client, run_id, 600)
        custom = check_pause(events, run_status(client, thread_id, run_id))
        if custom is None:
            print("no a2ui.message event: model did not gate; cannot resume")
            sys.exit(1)
        outcome = submit_answer(client, thread_id, custom["value"]["surfaceId"])
        check(outcome.get("duplicate") is False, "action not duplicate")
        check(bool(outcome.get("run_id")), "resume run id returned", str(outcome.get("run_id")))
        check_resume(client, thread_id, outcome["run_id"])
    print()
    if failures:
        print(f"{len(failures)} check(s) failed: {failures}")
        sys.exit(1)
    print("all gate checks passed")


if __name__ == "__main__":
    main()