"""Runtime AWS: Strands Agents sobre Amazon Bedrock AgentCore Runtime.

Contrato de invocación (payload JSON):
  {"action": "generate_memo", "deal_id": "acme-2026", "company": "ACME S.A.", "thesis": "..."}
  {"action": "chat", "deal_id": "acme-2026", "prompt": "¿Qué contratos tienen cambio de control?"}

Ejecución local:   python -m memo_agent.runtimes.aws_agentcore   (escucha en :8080)
Despliegue:        imagen ARM64 en ECR + aws_bedrockagentcore_agent_runtime (Terraform) o CDK.
"""

from __future__ import annotations

from bedrock_agentcore.runtime import BedrockAgentCoreApp
from strands import Agent, tool
from strands.models import BedrockModel

from agentkit.config import get_settings
from agentkit.telemetry import setup

from .. import service
from ..pipeline import load_prompt
from ..tools import compute_metrics, market_data, search_data_room

setup("investment-memo-aws")
app = BedrockAgentCoreApp()
_settings = get_settings()


def _model() -> BedrockModel:
    cfg = {"model_id": _settings.model_id, "temperature": 0.2, "max_tokens": 4096}
    if _settings.guardrail_id:
        cfg.update(guardrail_id=_settings.guardrail_id, guardrail_version=_settings.guardrail_version or "DRAFT")
    return BedrockModel(region_name=_settings.aws_region, **cfg)


def build_chat_agent(deal_id: str) -> Agent:
    return Agent(
        model=_model(),
        system_prompt=load_prompt("analyst_chat").replace("{deal_id}", deal_id),
        tools=[tool(search_data_room), tool(compute_metrics), tool(market_data)],
        trace_attributes={"deal_id": deal_id, "case": "01-investment-memo"},
    )


@app.entrypoint
def invoke(payload: dict) -> dict:
    action = payload.get("action", "chat")
    deal_id = payload["deal_id"]
    if action == "generate_memo":
        return service.generate_memo(deal_id, payload["company"], payload.get("thesis", ""))
    if action == "chat":
        service.open_deal(deal_id)
        result = build_chat_agent(deal_id)(payload["prompt"])
        return {"answer": str(result)}
    return {"error": f"acción desconocida: {action}"}


if __name__ == "__main__":
    app.run()
