"""Fábricas de agentes y runtimes por nube, compartidas por los 25 casos.

Cada caso define:
  - tools: lista de funciones Python con tipos y docstrings (sin dependencia de framework)
  - actions: dict nombre -> función(payload) para operaciones por lotes (ej. generate_memo)
  - instructions: prompt del sistema del agente conversacional

Y obtiene en cada nube:
  AWS:   build_strands_agent() y make_agentcore_app()   -> Strands sobre Bedrock AgentCore Runtime
  GCP:   build_adk_agent()                               -> ADK para Agent Engine
  Azure: build_foundry_agent() y serve_foundry()         -> Agent Framework como hosted agent de Foundry
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from .config import get_settings

Action = Callable[[dict], Any]


# ---------------------------------------------------------------- AWS
def build_strands_agent(instructions: str, tools: list[Callable], trace: dict | None = None, model_id: str | None = None):
    from strands import Agent, tool
    from strands.models import BedrockModel

    s = get_settings()
    cfg: dict = {"model_id": model_id or s.model_id, "temperature": 0.2, "max_tokens": 4096}
    if s.guardrail_id:
        cfg.update(guardrail_id=s.guardrail_id, guardrail_version=s.guardrail_version or "DRAFT")
    wrapped = [t if hasattr(t, "tool_spec") else tool(t) for t in tools]
    return Agent(model=BedrockModel(region_name=s.aws_region, **cfg), system_prompt=instructions, tools=wrapped, trace_attributes=trace or {})


def make_agentcore_app(actions: dict[str, Action], chat_factory: Callable[[dict], Any] | None = None):
    """Crea la app de AgentCore. Payload: {"action": "<nombre>", ...} o {"action": "chat", "prompt": "..."}."""
    from bedrock_agentcore.runtime import BedrockAgentCoreApp

    app = BedrockAgentCoreApp()

    @app.entrypoint
    def invoke(payload: dict) -> dict:
        action = payload.get("action", "chat")
        if action == "chat":
            if chat_factory is None:
                return {"error": "chat no habilitado en este caso"}
            agent = chat_factory(payload)
            return {"answer": str(agent(payload["prompt"]))}
        if action not in actions:
            return {"error": f"acción desconocida: {action}", "acciones": sorted(actions)}
        return actions[action](payload)

    return app


# ---------------------------------------------------------------- Google Cloud
def build_adk_agent(name: str, instructions: str, tools: list[Callable], description: str = "", model_id: str | None = None):
    from google.adk.agents import LlmAgent

    s = get_settings()
    return LlmAgent(
        name=name,
        model=model_id or s.model_id or "modelo-no-configurado",
        description=description or name,
        instruction=instructions,
        tools=list(tools),
    )


def deploy_agent_engine(agent, display_name: str, source_dir: str = "dist/gcp-source", packages: list[str] | None = None, env_vars: dict | None = None):
    """Despliega un agente ADK en Agent Engine con el SDK (alternativa al recurso Terraform)."""
    import os

    import vertexai
    from vertexai import agent_engines

    s = get_settings()
    s.require("gcp_project", "gcp_location", "bucket")
    client = vertexai.Client(project=s.gcp_project, location=s.gcp_location)
    base_env = {
        "AGENT_CLOUD": "gcp", "AGENT_ENV": s.env, "AGENT_MODEL_ID": s.model_id or "",
        "AGENT_FAST_MODEL_ID": s.fast_model_id or s.model_id or "", "AGENT_BUCKET": s.bucket,
        "GOOGLE_CLOUD_LOCATION": s.gcp_location,
    }
    base_env.update(env_vars or {})
    remote = client.agent_engines.create(
        agent=agent_engines.AdkApp(agent=agent, enable_tracing=True),
        config={
            "display_name": display_name,
            "staging_bucket": f"gs://{s.bucket}",
            "requirements": f"{source_dir}/requirements.txt",
            "extra_packages": [f"{source_dir}/{p}" for p in (packages or [])],
            "service_account": os.environ["AGENT_SERVICE_ACCOUNT"],
            "env_vars": base_env,
        },
    )
    return remote.api_resource.name


# ---------------------------------------------------------------- Azure
def build_foundry_agent(name: str, instructions: str, tools: list[Callable], approval_required: set[str] | None = None, model_id: str | None = None):
    """Agente de Agent Framework sobre Foundry. Las herramientas listadas en approval_required
    piden aprobación humana antes de ejecutarse (approval_mode='always_require')."""
    from agent_framework import Agent, tool
    from agent_framework.foundry import FoundryChatClient
    from azure.identity import DefaultAzureCredential

    s = get_settings()
    s.require("foundry_endpoint", "model_id")
    approval_required = approval_required or set()
    wrapped = []
    for t in tools:
        if hasattr(t, "approval_mode"):
            wrapped.append(t)
        else:
            mode = "always_require" if t.__name__ in approval_required else "never_require"
            wrapped.append(tool(t, approval_mode=mode))
    client = FoundryChatClient(project_endpoint=s.foundry_endpoint, model=model_id or s.model_id, credential=DefaultAzureCredential())
    return Agent(client=client, name=name, instructions=instructions, tools=wrapped)


def serve_foundry(agent, port: int = 8088) -> None:
    from agent_framework.foundry import ResponsesHostServer

    ResponsesHostServer(agent=agent).run(port=port)
