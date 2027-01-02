from google.adk.agents import Agent
from google.adk.models.lite_llm import LiteLlm

from app.agent.prompts import (
    FIDELITY_AUDITOR_PROMPT,
    RULE_EXTRACTOR_PROMPT,
    CQ_GENERETOR_PROMPT,
    SPARQL_GENERETOR_PROMPT,
    TERM_DEFINITION_PROMPT,
    ONTOLOGY_DESIGNER_PROMPT,
)
from app.core.config import settings
from app.agent.tools import make_ask_choice, make_create_artifact

rule_extractor = Agent(
    name="rule_extractor",
    model=LiteLlm(
        model=f"openai/{settings.llm_model}",
        api_base=settings.llm_base_url,
        api_key=settings.llm_api_key,
    ),
    instruction=RULE_EXTRACTOR_PROMPT,
    tools=[make_ask_choice, make_create_artifact],
)

cq_generator = Agent(
    name="cq_generator",
    model=LiteLlm(
        model=f"openai/{settings.llm_model}",
        api_base=settings.llm_base_url,
        api_key=settings.llm_api_key,
    ),
    instruction=CQ_GENERETOR_PROMPT,
    tools=[make_create_artifact],
)

term_definition = Agent(
    name="term_definition",
    model=LiteLlm(
        model=f"openai/{settings.llm_model}",
        api_base=settings.llm_base_url,
        api_key=settings.llm_api_key,
    ),
    instruction=TERM_DEFINITION_PROMPT,
    tools=[make_create_artifact],
)

ontology_designer = Agent(
    name="ontology_designer",
    model=LiteLlm(
        model=f"openai/{settings.llm_model}",
        api_base=settings.llm_base_url,
        api_key=settings.llm_api_key,
    ),
    instruction=ONTOLOGY_DESIGNER_PROMPT,
    tools=[make_create_artifact],
)


fidelity_auditor = Agent(
    name="fidelity_auditor",
    model=LiteLlm(
        model=f"openai/{settings.llm_model}",
        api_base=settings.llm_base_url,
        api_key=settings.llm_api_key,
    ),
    instruction=FIDELITY_AUDITOR_PROMPT,
    tools=[make_create_artifact],
)

sparql_generator = Agent(
    name="sparql_generator",
    model=LiteLlm(
        model=f"openai/{settings.llm_model}",
        api_base=settings.llm_base_url,
        api_key=settings.llm_api_key,
    ),
    instruction=SPARQL_GENERETOR_PROMPT,
)
