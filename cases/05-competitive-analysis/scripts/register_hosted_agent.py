"""Registra (o versiona) el hosted agent del caso 05-competitive-analysis en Microsoft Foundry Agent Service.

Requisitos: imagen publicada en ACR (make push-azure), salidas de Terraform o Bicep y
permiso de Azure AI Project Manager (o superior) en el proyecto.

Uso:
  python scripts/register_hosted_agent.py \
    --endpoint $FOUNDRY_PROJECT_ENDPOINT --image <acr>.azurecr.io/competitive-analysis:<tag> \
    --model principal --fast-model rapido \
    --storage-url $AZURE_STORAGE_ACCOUNT_URL --container agent-data --env dev
"""

from __future__ import annotations

import argparse
import os

from azure.ai.projects import AIProjectClient
from azure.ai.projects.models import ContainerConfiguration, HostedAgentDefinition, ProtocolVersionRecord
from azure.identity import DefaultAzureCredential


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--endpoint", required=True)
    ap.add_argument("--image", required=True)
    ap.add_argument("--model", required=True)
    ap.add_argument("--fast-model", required=True)
    ap.add_argument("--storage-url", required=True)
    ap.add_argument("--container", default="agent-data")
    ap.add_argument("--env", default="dev")
    ap.add_argument("--name", default="competitive-analysis")
    ap.add_argument("--cpu", default="1")
    ap.add_argument("--memory", default="2Gi")
    ap.add_argument("--extra-env", action="append", default=[], help="KEY=VALOR adicionales del caso")
    ap.add_argument("--responses-protocol-version", default=os.getenv("RESPONSES_PROTOCOL_VERSION", "v1"))
    args = ap.parse_args()

    client = AIProjectClient(endpoint=args.endpoint, credential=DefaultAzureCredential())
    definition = HostedAgentDefinition(
        cpu=args.cpu,
        memory=args.memory,
        container_configuration=ContainerConfiguration(image=args.image),
        protocol_versions=[ProtocolVersionRecord(protocol="responses", version=args.responses_protocol_version)],
        environment_variables={
            "AGENT_CLOUD": "azure",
            "AGENT_ENV": args.env,
            "FOUNDRY_PROJECT_ENDPOINT": args.endpoint,
            "AGENT_MODEL_ID": args.model,
            "AGENT_FAST_MODEL_ID": args.fast_model,
            "AZURE_STORAGE_ACCOUNT_URL": args.storage_url,
            "AGENT_CONTAINER": args.container,
            **dict(kv.split("=", 1) for kv in args.extra_env),
        },
    )
    version = client.agents.create_version(
        args.name,
        definition=definition,
        description="Competitive Analysis Assistant: Competitive Analysis Assistant",
        metadata={"case": "05-competitive-analysis", "env": args.env},
    )
    print(f"Agente {version.name} versión {version.version} registrado.")


if __name__ == "__main__":
    main()
