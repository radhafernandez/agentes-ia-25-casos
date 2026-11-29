"""Runtime Google Cloud: Agent Development Kit (ADK) desplegado en Agent Engine.

`root_agent` es el agente conversacional del analista; tiene las herramientas de búsqueda,
métricas, mercado y la herramienta generate_memo que ejecuta el pipeline completo.

Prueba local:  adk web src   (o adk run src/memo_agent/runtimes)
Despliegue:    python -m memo_agent.runtimes.gcp_agent_engine deploy
"""

from __future__ import annotations

import os
import sys

from google.adk.agents import LlmAgent

from agentkit.config import get_settings

from .. import service
from ..pipeline import load_prompt
from ..tools import compute_metrics, market_data, search_data_room

_settings = get_settings()


def open_deal(deal_id: str) -> str:
    """Carga el data room del deal indicado para que search_data_room lo consulte.

    Args:
        deal_id: identificador del deal (carpeta deals/<deal_id>/dataroom en el bucket).
    """
    docs = service.open_deal(deal_id)
    return f"Data room cargado: {len(docs)} documentos."


def generate_memo(deal_id: str, company: str, thesis: str) -> dict:
    """Genera el borrador del memo de inversión con citas y lo deja pendiente de aprobación.

    Args:
        deal_id: identificador del deal.
        company: razón social de la empresa objetivo.
        thesis: tesis inicial de inversión en una o dos oraciones.
    """
    return service.generate_memo(deal_id, company, thesis)


root_agent = LlmAgent(
    name="investment_memo_agent",
    model=_settings.model_id or "gemini-model-id-no-configurado",
    description="Asistente del equipo de inversión: consulta el data room y genera el borrador del memo.",
    instruction=load_prompt("analyst_chat").replace("{deal_id}", "indicado por el usuario (llame primero a open_deal)"),
    tools=[open_deal, search_data_room, compute_metrics, market_data, generate_memo],
)


def deploy() -> None:
    """Despliega en Agent Engine usando el SDK de Vertex AI (Agent Platform)."""
    import vertexai
    from vertexai import agent_engines

    _settings.require("gcp_project", "gcp_location", "bucket")
    client = vertexai.Client(project=_settings.gcp_project, location=_settings.gcp_location)
    app = agent_engines.AdkApp(agent=root_agent, enable_tracing=True)
    remote = client.agent_engines.create(
        agent=app,
        config={
            "display_name": f"investment-memo-{_settings.env}",
            "staging_bucket": f"gs://{_settings.bucket}",
            # Ejecute antes `make package-gcp`: deja memo_agent (con prompts) y agentkit en dist/gcp-source
            "requirements": "dist/gcp-source/requirements.txt",
            "extra_packages": ["dist/gcp-source/memo_agent", "dist/gcp-source/agentkit"],
            "service_account": os.environ["AGENT_SERVICE_ACCOUNT"],
            "env_vars": {
                "AGENT_CLOUD": "gcp",
                "AGENT_ENV": _settings.env,
                "AGENT_MODEL_ID": _settings.model_id,
                "AGENT_FAST_MODEL_ID": _settings.fast_model_id or _settings.model_id,
                "AGENT_BUCKET": _settings.bucket,
                "GOOGLE_CLOUD_LOCATION": _settings.gcp_location,
            },
        },
    )
    print(remote.api_resource.name)


if __name__ == "__main__" and len(sys.argv) > 1 and sys.argv[1] == "deploy":
    deploy()
