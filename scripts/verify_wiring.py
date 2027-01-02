"""Offline wiring smoke: root agent builds with six tool-less AgentTool children and 10 root tools.

Requires a running llama-server (default http://localhost:9931). Exits non-zero on failure.

Usage (from backend/): uv run python ../scripts/verify_wiring.py
"""

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))

from google.adk.tools.agent_tool import AgentTool

from app.agent.factory import build_agent
from app.agent.prompts import (
    CQ_GENERATOR_PROMPT,
    FIDELITY_AUDITOR_PROMPT,
    ONTOLOGY_DESIGNER_PROMPT,
    RULE_EXTRACTOR_PROMPT,
    SPARQL_GENERATOR_PROMPT,
    TERM_DEFINITION_PROMPT,
)
from app.protocols.agui.converter import RunState

CHILD_NAMES = [
    "rule_extractor",
    "cq_generator",
    "term_definition",
    "ontology_designer",
    "fidelity_auditor",
    "sparql_generator",
]

STAGE_PROMPTS = {
    "rule_extractor": RULE_EXTRACTOR_PROMPT,
    "cq_generator": CQ_GENERATOR_PROMPT,
    "term_definition": TERM_DEFINITION_PROMPT,
    "ontology_designer": ONTOLOGY_DESIGNER_PROMPT,
    "fidelity_auditor": FIDELITY_AUDITOR_PROMPT,
    "sparql_generator": SPARQL_GENERATOR_PROMPT,
}


def check_prompts() -> None:
    prompts = [
        RULE_EXTRACTOR_PROMPT,
        CQ_GENERATOR_PROMPT,
        TERM_DEFINITION_PROMPT,
        ONTOLOGY_DESIGNER_PROMPT,
        FIDELITY_AUDITOR_PROMPT,
        SPARQL_GENERATOR_PROMPT,
    ]
    assert all(prompt.strip() for prompt in prompts), "a stage prompt is empty"
    print("PASS: six stage prompts are non-empty")


def check_root(root) -> None:
    names = [getattr(tool, "__name__", None) or tool.name for tool in root.tools]
    assert root.name == "chat_agent", root.name
    assert len(root.tools) == 10, names
    expected = {"ask_choice", "create_artifact", "build_turtle", "validate_ontology"}
    assert expected <= set(names), names
    print("PASS: root has 10 tools including ask_choice, create_artifact, build_turtle, validate_ontology")


def check_child(child) -> None:
    assert child.instruction == STAGE_PROMPTS[child.name], f"{child.name}: instruction != stage prompt"
    assert not child.tools, f"{child.name}: child has tools"
    model = child.model.model
    assert model.startswith("openai/") and len(model) > len("openai/"), f"{child.name}: {model}"


def check_children(root) -> None:
    children = [tool.agent for tool in root.tools if isinstance(tool, AgentTool)]
    assert [child.name for child in children] == CHILD_NAMES, [c.name for c in children]
    for child in children:
        check_child(child)
    print(f"PASS: six children named in order, tool-less, model {children[0].model.model}")


async def build_root() -> object:
    return await build_agent(RunState(run_id="verify_wiring", thread_id="verify_wiring"))


async def main() -> None:
    check_prompts()
    root = await build_root()
    check_root(root)
    check_children(root)
    print("wiring OK")


if __name__ == "__main__":
    asyncio.run(main())