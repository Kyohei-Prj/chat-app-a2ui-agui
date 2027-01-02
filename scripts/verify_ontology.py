"""Ontology pipeline verification: converter/validator unit checks + live E2E.

Unit: fenced ledger JSON -> rdflib-parseable Turtle with ex: prefix; validator
runs SPARQL + SHACL offline; non-dict ledger entries are skipped (NB-2).
Live: one Japanese business-text run -> six subagent ToolCalls + build_turtle
+ validate_ontology -> artifact.created turtle artifact parseable with ex bound,
no individuals.

Exits non-zero on the first failed step.

Usage (from backend/): uv run python ../scripts/verify_ontology.py [base_url]
"""

import json
import sys
import time
import uuid
from pathlib import Path

import httpx
from rdflib import Graph, OWL, RDFS, RDF, URIRef

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))

from app.agent.turtle_builder import convert, ledger_to_turtle
from app.agent.validator import validate_ledger

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8000"
EX = "https://example.org/onto#"
failures: list[str] = []

FENCED_LEDGER = """```json
{"assertions": [
  {"axiom_id": "AX-0001", "axiom_type": "Triple", "subject": "ex:Application", "predicate": "ex:approves", "object": "ex:Application", "evidence": {"kind": "BUSINESS_EVIDENCE", "citation": "..."}, "derived_from": ["BR-001"]},
  {"axiom_id": "AX-0002", "axiom_type": "SubClassOf", "expression": {"sub_class": "ex:Manager", "super_class": "ex:Person"}, "evidence": {"kind": "ONTOLOGY_DESIGN", "citation": "..."}, "derived_from": []}
]}
```"""

BUSINESS_TEXT = (
    "出張申請の承認ルール：従業員は出張申請を出張システムに提出する。"
    "申請は部門管理者が承認する。10万円を超える申請は財務部の承認も必要である。"
    "承認された申請は5営業日以内に従業員指定の口座へ支払われる。"
    "却下された申請は内容を修正して再提出できる。"
)

EXPECTED_TOOLS = [
    "rule_extractor",
    "cq_generator",
    "term_definition",
    "ontology_designer",
    "fidelity_auditor",
    "sparql_generator",
    "build_turtle",
    "validate_ontology",
]


def check(ok: bool, label: str, detail: str = "") -> None:
    print(f"{'PASS' if ok else 'FAIL'}: {label}" + (f" ({detail})" if detail else ""))
    if not ok:
        failures.append(label)


def _has(graph: Graph, s: str, p: str, o: str) -> bool:
    return any(True for _ in graph.triples((URIRef(s), URIRef(p), URIRef(o))))


def _prefix_is(graph: Graph, prefix: str, uri: str) -> bool:
    return str(dict(graph.namespaces()).get(prefix)) == uri


def check_nb2() -> None:
    ledger = json.dumps({"assertions": ["oops", 42, {"axiom_id": "AX-1", "axiom_type": "Triple",
                                                      "subject": "ex:A", "predicate": "ex:p", "object": "ex:B"}]})
    _, skipped = convert(ledger)
    check(skipped >= 1, "unit NB-2: non-dict assertion entry skipped", f"skipped={skipped}")


def _cyclic_ledger() -> str:
    return json.dumps({"assertions": [
        {"axiom_id": "AX-1", "axiom_type": "SubClassOf", "expression": {"sub_class": "ex:A", "super_class": "ex:B"}},
        {"axiom_id": "AX-2", "axiom_type": "SubClassOf", "expression": {"sub_class": "ex:B", "super_class": "ex:A"}}]})


def check_validator() -> None:
    queries = json.dumps([{"query_id": "SQ-001", "sparql":
        "PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#> SELECT ?s WHERE { ?s rdfs:subClassOf <" + EX + "Person> }"}])
    result = validate_ledger(FENCED_LEDGER, queries)
    check(bool(result["sparql"][0].get("rows")), "unit: validator SELECT rows present")
    check(result["shacl"]["conforms"] is True, "unit: validator conforms on well-formed graph")
    check(not validate_ledger(_cyclic_ledger(), "[]")["shacl"]["conforms"], "unit: cyclic subClassOf violates shape")


def unit_check() -> None:
    graph = Graph().parse(data=ledger_to_turtle(FENCED_LEDGER), format="turtle")
    check(_has(graph, EX + "Manager", RDFS.subClassOf, EX + "Person"), "unit: SubClassOf converted")
    check(_has(graph, EX + "Application", EX + "approves", EX + "Application"), "unit: Triple converted")
    check(_prefix_is(graph, "ex", EX), "unit: ex bound to onto#")
    check_nb2()
    check_validator()
    print()


def sse_events(client: httpx.Client, run_id: str, limit_seconds: float = 1500) -> list[dict]:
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


def gate_event(events: list[dict]) -> dict | None:
    return next((e for e in events if e["type"] == "CUSTOM" and e.get("name") == "a2ui.message"), None)


def answer_gate(client: httpx.Client, thread_id: str, custom: dict) -> str:
    surfaces = client.get(f"/api/threads/{thread_id}/surfaces").json()
    row = next(s for s in surfaces if s["id"] == custom["value"]["surfaceId"])
    context = {"questionId": row["question_id"], "selected": [row["options"][0]["value"]]}
    action = {"action_id": uuid.uuid4().hex, "surface_id": row["id"], "action": {"name": "submit_choice", "context": context}}
    return client.post(f"/api/threads/{thread_id}/actions", json=action).json()["run_id"]


def resume_events(client: httpx.Client, thread_id: str, custom: dict) -> list[dict]:
    resume = sse_events(client, answer_gate(client, thread_id, custom))
    check(any(e["type"] == "RUN_FINISHED" for e in resume), "resume run finished", str([e["type"] for e in resume[-3:]]))
    return resume


def pipeline_events(client: httpx.Client, thread_id: str, run_id: str) -> list[dict]:
    events = sse_events(client, run_id)
    check(any(e["type"] == "RUN_FINISHED" for e in events), "run finished", str([e["type"] for e in events[-3:]]))
    gate = gate_event(events)
    return events + resume_events(client, thread_id, gate) if gate else events


def start_run(client: httpx.Client) -> tuple[str, str]:
    thread_id = client.post("/api/threads", json={"title": "verify-ontology"}).json()["id"]
    run = client.post(f"/api/threads/{thread_id}/runs", json={"message": BUSINESS_TEXT}).json()
    return thread_id, run["run_id"]


def check_pipeline(events: list[dict]) -> None:
    started = {e.get("toolCallName") for e in events if e["type"] == "TOOL_CALL_START"}
    for name in EXPECTED_TOOLS:
        check(name in started, f"ToolCallStart {name}", str(sorted(started)))
    artifact = next((e for e in events if e["type"] == "CUSTOM" and e.get("name") == "artifact.created"), None)
    check(artifact is not None, "artifact.created CUSTOM present")
    if artifact:
        value = artifact["value"]
        check(value["type"] == "code" and value["language"] == "turtle", "artifact typed code/turtle")


def check_validate_result(events: list[dict]) -> None:
    call_id = next((e["toolCallId"] for e in events if e["type"] == "TOOL_CALL_START"
                    and e.get("toolCallName") == "validate_ontology"), None)
    result = next((e for e in events if e["type"] == "TOOL_CALL_RESULT" and e.get("toolCallId") == call_id), None)
    check(result is not None, "validate_ontology ToolCallResult present")
    if not result:
        return
    data = json.loads(result["content"]) if isinstance(result["content"], str) else {}
    check(isinstance(data.get("sparql"), list), "validate_ontology result: sparql list")
    check(isinstance(data.get("shacl", {}).get("conforms"), bool), "validate_ontology result: shacl.conforms boolean")


def check_thread_turtle(client: httpx.Client, thread_id: str) -> None:
    artifacts = client.get(f"/api/threads/{thread_id}").json()["artifacts"]
    turtle = next(a["content"] for a in artifacts if a.get("language") == "turtle")
    graph = Graph().parse(data=turtle, format="turtle")
    check(_prefix_is(graph, "ex", EX), "thread artifact: ex bound to onto#")
    check(not list(graph.triples((None, RDF.type, OWL.NamedIndividual))), "thread artifact: no owl:NamedIndividual")


def main() -> None:
    unit_check()
    with httpx.Client(base_url=BASE, timeout=httpx.Timeout(60.0, connect=10.0)) as client:
        thread_id, run_id = start_run(client)
        events = pipeline_events(client, thread_id, run_id)
        check_pipeline(events)
        check_validate_result(events)
        check_thread_turtle(client, thread_id)
    print()
    if failures:
        print(f"{len(failures)} check(s) failed: {failures}")
        sys.exit(1)
    print("all ontology checks passed")


if __name__ == "__main__":
    main()