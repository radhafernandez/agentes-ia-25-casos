---
inclusion: always
---

# Tecnología

- Python 3.11 o superior (CI usa 3.12), `ruff` (`ruff.toml` en la raíz), `pytest`.
- `platform/agentkit`: proveedores de modelo de las tres nubes y simulado (`agentkit.providers`), almacenamiento (`storage`), documentos, búsqueda, citas, guardrails, telemetría, evaluación (`evals`), HITL (`hitl`), tokens de Entra ID (`auth`), secretos (`secrets`), identidad de quien aprueba (`whoami`), estilo de marca (`style`), WordPress (`cms`), tareas (`jobs`) y runtimes (`runtimes`).
- Runtimes: Strands Agents en Amazon Bedrock AgentCore Runtime; ADK en Agent Engine; Microsoft Agent Framework en hosted agents de Foundry. Los gateways (casos 10, 11, 19, 24 y 25) corren en Lambda, Cloud Run o Container Apps.
- Infraestructura: Terraform por nube con módulos base en `platform/infra/terraform/modules`; alternativas CDK (Python) para AWS y Bicep para Azure. checkov con `.checkov.yaml`.
- Variables que reconoce el código: `AGENT_CLOUD` (`local`, `aws`, `gcp`, `azure`), `AGENT_BUCKET` o `AZURE_STORAGE_ACCOUNT_URL` y `AGENT_CONTAINER`, `AGENT_MODEL_LOCATION` en Google Cloud (Agent Engine reserva `GOOGLE_CLOUD_LOCATION` y `GOOGLE_CLOUD_PROJECT`).

Comandos por caso (desde `cases/<NN-nombre>`):

| Objetivo | Comando |
| --- | --- |
| Pruebas | `make test` |
| Golden set simulado | `make eval` (o `python evals/run_eval.py`) |
| Golden set contra el modelo real | `make eval-live` (requiere credenciales; lo ejecuta una persona) |
| Coherencia código, IaC y README | `python ../../tools/check_case.py .` |
| Imagen y paquete | `make build-aws`, `make build-azure`, `make package-gcp` |
| IaC | `make cdk-synth`, `make bicep-build`, `terraform -chdir=infra/terraform/<nube> validate` |

Despliegues, `terraform apply`, carga de secretos y `make eval-live` los ejecuta una persona (ver `AGENTS.md`).
