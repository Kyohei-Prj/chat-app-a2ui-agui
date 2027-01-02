import json

from rdflib import XSD, Graph, OWL, RDFS, URIRef
from rdflib.namespace import RDF

BASE = "https://example.org/onto#"
NAMESPACES = {"ex": BASE, "owl": str(OWL), "rdf": str(RDF), "rdfs": str(RDFS), "xsd": str(XSD)}


def _strip_fences(text: str) -> str:
    lines = text.strip().splitlines()
    if lines and lines[0].startswith("```"):
        lines = [line for line in lines[1:] if not line.startswith("```")]
    return "\n".join(lines)


def _parse_ledger(text: str) -> dict:
    try:
        ledger = json.loads(_strip_fences(text))
    except json.JSONDecodeError as exc:
        raise ValueError(f"ledger JSON parse failed: {exc}") from exc
    if not isinstance(ledger, dict): raise ValueError("ledger must be a JSON object")
    return ledger


def _curie_uri(curie: str) -> str:
    if "://" in curie: return curie
    prefix, local = curie.split(":", 1)
    if prefix not in NAMESPACES:
        raise ValueError(f"unknown prefix in curie: {curie}")
    return f"{NAMESPACES[prefix]}{local}"


def _curie_of(value: str | dict) -> str:
    return value["iri"] if isinstance(value, dict) else value


def _triple_from(axiom: dict) -> tuple | None:
    if axiom.get("axiom_type") != "Triple":
        return None
    return tuple(URIRef(_curie_uri(axiom[key])) for key in ("subject", "predicate", "object"))


def _subclass_from(axiom: dict) -> tuple | None:
    if axiom.get("axiom_type") != "SubClassOf":
        return None
    expression = axiom.get("expression") or {}
    sub = axiom.get("subject") or expression.get("sub_class")
    sup = axiom.get("object") or expression.get("super_class")
    if not sub or not sup: return None
    return URIRef(_curie_uri(_curie_of(sub))), URIRef(_curie_uri(_curie_of(sup)))


def _assertion_triple(axiom: dict) -> tuple | None:
    if (triple := _triple_from(axiom)) is not None:
        return triple
    subclass = _subclass_from(axiom)
    return (subclass[0], RDFS.subClassOf, subclass[1]) if subclass else None


def _add_assertion(graph: Graph, axiom: dict) -> bool:
    try:
        triple = _assertion_triple(axiom)
    except (ValueError, KeyError, AttributeError):
        return False
    if triple is None:
        return False
    graph.add(triple)
    return True


def _build_graph(ledger: dict) -> tuple[Graph, int]:
    graph, skipped = Graph(), 0
    for axiom in ledger.get("assertions", []):
        skipped += not _add_assertion(graph, axiom)
    graph.bind("ex", BASE)
    return graph, skipped


def convert(ledger_json: str) -> tuple[str, int]:
    graph, skipped = _build_graph(_parse_ledger(ledger_json))
    return graph.serialize(format="turtle"), skipped


def ledger_to_turtle(ledger_json: str) -> str:
    return convert(ledger_json)[0]