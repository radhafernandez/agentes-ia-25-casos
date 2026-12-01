# Agentes de IA: 25 casos de uso de cero a producción

Repositorio de implementación que acompaña la *Guía técnica de implementación: 25 casos de uso de agentes de IA* de Radha Fernández. Cada caso incluye código, prompts listos, esquemas de datos, pruebas, golden set de evaluación, infraestructura como código para **AWS, Google Cloud y Microsoft Azure** y los pasos de consola desde el MVP hasta producción.

## Estructura

```
platform/
  agentkit/                 Librería común (Python): proveedores de modelo multinube, almacenamiento,
                            extracción de documentos, búsqueda, citas, guardrails, telemetría, evaluación, HITL,
                            validación de tokens de usuario (auth), secretos, identidad de quien aprueba (whoami),
                            revisor de estilo de marca (style) y publicación en WordPress (cms)
  infra/terraform/modules/  Módulos base por nube (aws-agent-base, gcp-agent-base, azure-agent-base), tareas
                            programadas y Key Vault editorial (azure-editorial-vault)
  infra/terraform/identity/ Federación con Entra ID, una vez por organización: aws-identity-center, gcp-workforce-entra
  infra/cdk/                Construct AWS CDK común (AgentBase con AgentCore Runtime)
  infra/bicep/              Módulos Bicep comunes (agent-base, agent-access, agent-job, editorial-vault, storage-role,
                            blob-conditional-role)
cases/
  NN-nombre/                Un caso por carpeta, misma estructura (ver cases/README.md)
docs/                       Despliegue con CI/CD, seguridad de infraestructura, identidad con Entra ID, desarrollo con Kiro
tools/                      check_case.py (coherencia entre código, IaC y README), kiro_specs.py, hooks de Kiro
.kiro/                      Steering, specs por caso y hooks para Kiro (no se despliega)
AGENTS.md                   Reglas del repositorio para cualquier asistente de desarrollo
.github/workflows/          CI (pruebas, evals, validación de IaC, seguridad) y despliegue por nube
```

## Principios de diseño

1. **Núcleo único, adaptadores por nube.** La lógica del agente, los prompts, los esquemas y las pruebas se escriben una vez. Solo cambian el proveedor de modelo, el almacenamiento, la búsqueda y el runtime.
2. **El LLM no calcula ni decide solo.** Los cálculos se hacen en código; las acciones de impacto requieren aprobación humana.
3. **Todo es verificable.** Las salidas llevan citas a documento y página, y un verificador determinista marca lo que no tiene respaldo.
4. **Evaluación como compuerta.** Ningún cambio de prompt, modelo o código se despliega si el golden set baja de umbral.
5. **Mínimo privilegio y cifrado por defecto.** KMS o CMEK, almacenamiento privado, identidad propia del agente, guardrails gestionados.
6. **Una sola identidad para las personas.** Microsoft Entra ID en las tres nubes (IAM Identity Center, Workforce Identity Federation y Entra nativo), autorización por grupo en cada caso. Ver `docs/identidad.md`.

## Runtimes por nube

| Nube | Framework | Runtime | Modelos | IaC |
| --- | --- | --- | --- | --- |
| AWS | Strands Agents | Amazon Bedrock AgentCore Runtime | Bedrock (perfiles de inferencia) | Terraform y CDK (Python) |
| Google Cloud | Agent Development Kit (ADK) | Agent Engine (Agent Platform) | Gemini y modelos de Model Garden | Terraform (nativa recomendada) |
| Azure | Microsoft Agent Framework | Foundry Agent Service (hosted agents) | Implementaciones de Foundry | Terraform y Bicep |

En Google Cloud, la región de los modelos va en `AGENT_MODEL_LOCATION` (variable `model_location` de Terraform; `global` si el modelo solo se ofrece en el endpoint global). Agent Engine reserva `GOOGLE_CLOUD_LOCATION` y `GOOGLE_CLOUD_PROJECT`, así que el código no los define en el despliegue.

Credenciales de integraciones (CRM, proveedores de datos): solo en Secrets Manager, Secret Manager o Key Vault, leídas por el agente con su identidad mediante `agentkit.secrets`; nunca como valores en Terraform ni en variables de entorno.

Cuando un SaaS acepta identidades de nube o tokens de Entra ID, no hay credencial que guardar:
- el caso 25 entra a Snowflake con la identidad del runtime (federación de identidades de la carga de trabajo) y reenvía el token de Entra ID de cada persona (External OAuth);
- el caso 24 guarda refresh tokens de Salesforce por persona, cifrados con una llave que solo el gateway puede usar.

En Azure, los nombres globales (Key Vault, Storage, Foundry, Container Registry) llevan un sufijo determinista por grupo de recursos (`docs/seguridad-iac.md`).

## Inicio rápido (sin credenciales)

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e "platform/agentkit[dev]"
cd cases/01-investment-memo && pip install -e . && make test && make eval
```

## Validación incluida en este repositorio

| Verificación | Herramienta | Dónde corre |
| --- | --- | --- |
| Pruebas unitarias e integración con proveedor falso | pytest | Local y CI |
| Golden set (replay sin credenciales, live con la nube) | `evals/run_eval.py` | CI (replay), despliegue (live) |
| Sintaxis y validación de Terraform | `terraform validate`, `terraform fmt` | CI |
| Seguridad de infraestructura | checkov con `.checkov.yaml` | CI |
| Plantillas nativas | `cdk synth`, `az bicep build` | CI |
| Coherencia entre código, infraestructura y README | `tools/check_case.py` | CI (por caso) |
| Specs de Kiro al día con el código | `tools/kiro_specs.py --check` | CI |
| Secretos en el repositorio | gitleaks | CI |
| Imágenes de contenedor | Escaneo del registro: ECR con escaneo al publicar (Terraform de AWS; con CDK, active el escaneo en el repositorio de assets del bootstrap); en Google Cloud y Azure, active Artifact Analysis o Defender for Containers | Registro de cada nube |

## Desarrollo asistido

`AGENTS.md` reúne las reglas que cualquier asistente debe seguir en este repositorio. Para Kiro, `.kiro/` trae steering, un spec por caso y hooks que validan cada cambio y niegan despliegues desde el asistente; el flujo y los prompts por caso están en `docs/kiro.md`. Nada de esto cambia cómo se prueban o despliegan los casos.

## Modelos

Los identificadores de modelo no están fijados en el código porque cambian con cada lanzamiento y por región. Cada caso los recibe por variables (`AGENT_MODEL_ID`, `AGENT_FAST_MODEL_ID`) y el README del caso indica dónde consultarlos. Antes de cambiar de modelo, ejecute `make eval-live` con ambos y compare.

## Estado

Ver `cases/README.md` para el avance por caso.
