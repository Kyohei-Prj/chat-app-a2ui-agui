import httpx
from google.adk.agents import Agent
from google.adk.tools import AgentTool
from google.adk.models.lite_llm import LiteLlm

from app.agent.prompts import SYSTEM_PROMPT
from app.agent.subagents import SUBAGENT_SPECS, make_subagent
from app.agent.tools import make_ask_choice, make_build_turtle, make_create_artifact, validate_ontology
from app.core.config import settings
from app.protocols.agui.converter import RunState

AGENT_NAME = "chat_agent"
_resolved_model_id: str | None = None


async def resolve_model_id() -> str:
    global _resolved_model_id
    if settings.llm_model:
        return settings.llm_model
    if _resolved_model_id is None:
        async with httpx.AsyncClient(timeout=10) as client:
            response = await client.get(f"{settings.llm_base_url}/models")
            response.raise_for_status()
            _resolved_model_id = response.json()["data"][0]["id"]
    return _resolved_model_id


def _subagent_tools(model_id: str) -> list:
    return [AgentTool(make_subagent(name, prompt, model_id)) for name, prompt in SUBAGENT_SPECS]


async def build_agent(state: RunState) -> Agent:
    model_id = await resolve_model_id()
    model = LiteLlm(model=f"openai/{model_id}", api_base=settings.llm_base_url, api_key=settings.llm_api_key)
    tools = [make_ask_choice(state), make_create_artifact(state), make_build_turtle(state), validate_ontology,
             *_subagent_tools(model_id)]
    return Agent(name=AGENT_NAME, model=model, instruction=SYSTEM_PROMPT, tools=tools)