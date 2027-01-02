from google.adk.agents import Agent
from google.adk.models.lite_llm import LiteLlm

from app.agent.prompts import (
    CQ_GENERATOR_PROMPT,
    FIDELITY_AUDITOR_PROMPT,
    ONTOLOGY_DESIGNER_PROMPT,
    RULE_EXTRACTOR_PROMPT,
    SPARQL_GENERATOR_PROMPT,
    TERM_DEFINITION_PROMPT,
)
from app.core.config import settings

SUBAGENT_SPECS = [
    ("rule_extractor", RULE_EXTRACTOR_PROMPT),
    ("cq_generator", CQ_GENERATOR_PROMPT),
    ("term_definition", TERM_DEFINITION_PROMPT),
    ("ontology_designer", ONTOLOGY_DESIGNER_PROMPT),
    ("fidelity_auditor", FIDELITY_AUDITOR_PROMPT),
    ("sparql_generator", SPARQL_GENERATOR_PROMPT),
]


def make_subagent(name: str, prompt: str, model_id: str) -> Agent:
    model = LiteLlm(model=f"openai/{model_id}", api_base=settings.llm_base_url, api_key=settings.llm_api_key)
    return Agent(name=name, model=model, instruction=prompt)