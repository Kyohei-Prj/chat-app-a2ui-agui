import json
from pathlib import Path

import rdflib
from pyshacl import validate
from rdflib import Graph
from rdflib.namespace import RDF

from app.agent.turtle_builder import convert

SH = rdflib.Namespace("http://www.w3.org/ns/shacl#")
SHAPES_PATH = Path(__file__).parent / "ontology_shapes.ttl"
MAX_ENTRIES = 20


def _parse_queries(queries_json: str) -> list:
    data = json.loads(queries_json)
    if not isinstance(data, list):
        raise ValueError("queries_json must be a JSON array")
    return data


def _query_text(entry) -> tuple:
    if isinstance(entry, str):
        return entry, None
    return entry["sparql"], entry.get("query_id")


def _rows(result) -> dict:
    rows = [{str(k): str(v) for k, v in row.items()} for row in result.bindings]
    entry = {"rows": rows[:MAX_ENTRIES]}
    if len(result) > MAX_ENTRIES:
        entry["truncated"] = True
    return entry


def _run_query(entry, graph: Graph) -> dict:
    query, query_id = _query_text(entry)
    result = graph.query(query)
    if (answer := getattr(result, "askAnswer", None)) is not None:
        return {"query_id": query_id, "boolean": bool(answer)}
    return {"query_id": query_id, **_rows(result)}


def _query_entry(entry, graph: Graph) -> dict:
    try:
        return _run_query(entry, graph)
    except Exception as exc:
        # one bad query surfaces as a result entry, not a tool failure
        return {"query_id": entry.get("query_id") if isinstance(entry, dict) else None, "error": str(exc)}


def _violation_text(report: Graph, node) -> str:
    message = str(report.value(node, SH.resultMessage) or "violation")
    return f"{report.value(node, SH.focusNode) or '?'}: {message}"


def _violations(report: Graph) -> list[str]:
    nodes = set(report.subjects(RDF.type, SH.Violation)) | set(report.subjects(RDF.type, SH.ValidationResult))
    return [_violation_text(report, n) for n in sorted(nodes, key=str)][:MAX_ENTRIES]


def _validate_shacl(graph: Graph) -> dict:
    shapes = Graph().parse(SHAPES_PATH, format="turtle")
    conforms, report, _ = validate(graph, shacl_graph=shapes, inference="none")
    return {"conforms": bool(conforms), "violations": _violations(report)}


def validate_ledger(ledger_json: str, queries_json: str) -> dict:
    graph = Graph().parse(data=convert(ledger_json)[0], format="turtle")
    return {"sparql": [_query_entry(entry, graph) for entry in _parse_queries(queries_json)],
            "shacl": _validate_shacl(graph)}