# Caso 1: Investment Memo Generator

Genera el borrador del memo para el comité de inversión a partir del data room de un deal, con cada cifra y afirmación citada a su documento y página, cálculos financieros hechos en código y un verificador que marca lo que no se puede respaldar. El analista recibe un Word en borrador, un anexo Excel con fórmulas vivas y una solicitud de aprobación.

## Qué hay en esta carpeta

| Ruta | Contenido |
| --- | --- |
| `src/memo_agent/schemas.py` | Esquemas Pydantic (estados financieros, riesgos, mercado, memo) |
| `src/memo_agent/metrics.py` | Cálculos deterministas: crecimiento, márgenes, conversión de caja, apalancamiento |
| `src/memo_agent/pipeline.py` | Flujo: extracción, métricas, riesgos, mercado, redacción, verificación |
| `src/memo_agent/tools.py` | Herramientas del agente (búsqueda en data room, métricas, datos de mercado vía MCP) |
| `src/memo_agent/service.py` | Servicio común: lee el data room del almacenamiento, ejecuta y guarda salidas |
| `src/memo_agent/render.py` | Word con fuentes numeradas y Excel con fórmulas |
| `src/memo_agent/runtimes/` | `aws_agentcore.py` (Strands), `gcp_agent_engine.py` (ADK), `azure_foundry.py` (Agent Framework) |
| `prompts/` | Prompts listos: extracción, riesgos, mercado, redacción, chat del analista |
| `evals/` | Golden set de ejemplo y evaluador con umbrales (compuerta de CI) |
| `tests/` | Pruebas unitarias e integración con proveedor falso (sin credenciales) |
| `sample_data/` | Data room sintético de una empresa ficticia para pruebas |
| `infra/terraform/{aws,gcp,azure}` | Terraform por nube |
| `infra/cdk` | Alternativa nativa AWS (CDK Python) |
| `infra/bicep` | Alternativa nativa Azure (Bicep) |
| `scripts/register_hosted_agent.py` | Registro del hosted agent en Foundry Agent Service |
| `Dockerfile.aws`, `Dockerfile.azure` | Imágenes para AgentCore Runtime y hosted agents de Foundry |

## Arquitectura

```
Data room (S3 | Cloud Storage | Blob)  ->  ingesta y extracción por página
        |                                         |
        v                                         v
  Índice del deal (BM25 o KB gestionada)   Extracción financiera con citas (modelo rápido)
        |                                         |
        |                                  Métricas en código (metrics.py)
        v                                         |
  Riesgos con citas  ->  Mercado (MCP)  ->  Redacción del memo (modelo principal)
                                                  |
                                       Verificador de citas y cifras
                                                  |
                         memo.docx + anexo.xlsx + resultado.json + aprobacion.json
                                                  |
                                     Analista revisa y aprueba (HITL)
```

El mismo núcleo corre en las tres nubes. Solo cambian el proveedor de modelo (`agentkit.providers`), el almacenamiento (`agentkit.storage`) y el runtime.

## Fase 0. Preparación (todas las nubes)

1. Clone el repositorio e instale dependencias de desarrollo:
   ```bash
   git clone https://github.com/radhafernandez/agentes-ia-25-casos && cd agentes-ia-25-casos/cases/01-investment-memo
   python -m venv .venv && source .venv/bin/activate
   make install
   make test    # 7 pruebas, sin credenciales
   make eval    # golden set en modo replay
   ```
2. Reúna 10 a 20 memos aprobados con su data room. Por cada uno agregue una línea a `evals/golden_set.jsonl` con las cifras correctas del último periodo y las palabras clave de los riesgos que el comité identificó (vea el formato en `golden_set.sample.jsonl`).
3. Defina la plantilla de secciones de la firma en `TEMPLATE_SECTIONS` (`schemas.py`) y ajuste `prompts/writer.md` al estilo de la casa.
4. Clasifique los datos con cumplimiento: qué es MNPI, quién ve cada deal, dónde deben residir los datos. Esto define la región y el modelo de permisos por prefijo `deals/<deal_id>/`.

## Fase 1. MVP

### Opción A: AWS (Bedrock AgentCore + Strands)

**Consola**
1. Bedrock > Model catalog: confirme que los modelos elegidos están disponibles en su región. Si su cuenta lo requiere, solicite acceso al modelo (los modelos de Anthropic piden completar un formulario de caso de uso una vez por cuenta).
2. Bedrock > Inference profiles: copie el ID del perfil del modelo principal y del rápido (use perfiles entre regiones si su política de datos lo permite).
3. IAM Identity Center o IAM: cree un rol de despliegue para GitHub Actions con OIDC (vea `docs/despliegue-ci.md`).

**Terminal**
```bash
cd infra/terraform/aws
cp terraform.tfvars.example terraform.tfvars        # complete model_id, fast_model_id, model_resource_arns
terraform init
terraform apply -target=module.base                 # bucket, KMS, ECR, guardrail, rol
export ECR_URL=$(terraform output -raw ecr_repository_url)
cd ../../.. && make build-aws push-aws TAG=v1        # requiere Docker con buildx
cd infra/terraform/aws && terraform apply -var image_tag=v1
```

**Cargar un data room y probar**
```bash
BUCKET=$(terraform output -raw bucket_name)
aws s3 cp ../../../sample_data/deals/demo-dca/dataroom s3://$BUCKET/deals/demo-dca/dataroom/ --recursive
ARN=$(terraform output -raw agent_runtime_arn)
aws bedrock-agentcore invoke-agent-runtime --agent-runtime-arn $ARN \
  --runtime-session-id $(uuidgen)$(uuidgen | cut -c1-8) \
  --payload '{"action":"generate_memo","deal_id":"demo-dca","company":"Distribuidora Caribe Alimentos","thesis":"Consolidación regional"}' \
  --cli-binary-format raw-in-base64-out salida.json && cat salida.json
aws s3 ls s3://$BUCKET/deals/demo-dca/outputs/ --recursive
```
Alternativa CDK: `cd infra/cdk && pip install aws-cdk-lib constructs && cdk deploy -c env=dev -c model_id=... -c fast_model_id=... -c model_arns=...` (construye y publica la imagen automáticamente).

**Observabilidad**: CloudWatch > GenAI Observability > Bedrock AgentCore muestra sesiones, trazas por paso, tokens y latencia.

### Opción B: Google Cloud (Agent Engine + ADK)

**Consola**
1. Agent Platform > Model Garden: elija el modelo principal y el rápido; anote los IDs. Para modelos de terceros (por ejemplo Claude), habilítelos en Model Garden aceptando los términos.
2. IAM > Workload Identity Federation: configure el pool para GitHub Actions (vea `docs/despliegue-ci.md`).

**Terminal**
```bash
gcloud auth login && gcloud auth application-default login
gcloud config set project <proyecto>
make package-gcp
cd infra/terraform/gcp
cp terraform.tfvars.example terraform.tfvars        # complete project_id y modelos
terraform init && terraform apply
```
**Probar**
```bash
BUCKET=$(terraform output -raw bucket_name)
gcloud storage cp -r ../../../sample_data/deals/demo-dca/dataroom gs://$BUCKET/deals/demo-dca/
export PROJECT_ID=$(gcloud config get-value project) REGION=<region>   # la variable region de terraform.tfvars
python - <<'PY'
import vertexai, os
client = vertexai.Client(project=os.environ["PROJECT_ID"], location=os.environ["REGION"])
agent = client.agent_engines.get(name="<salida reasoning_engine>")
for event in agent.stream_query(user_id="analista-1", message="Abre el deal demo-dca y genera el memo para Distribuidora Caribe Alimentos con tesis de consolidación regional"):
    print(event)
PY
```
Alternativa SDK: `python -m memo_agent.runtimes.gcp_agent_engine deploy` (tras `make package-gcp`). En Google Cloud la herramienta de infraestructura nativa recomendada es Terraform (Infrastructure Manager la ejecuta), por eso no hay una segunda plantilla.

**Observabilidad**: Agent Platform > Agent Engine > su agente > Traces, y Cloud Trace.

### Opción C: Azure (Foundry Agent Service + Agent Framework)

**Consola**
1. Portal de Foundry > Catálogo de modelos: elija modelo principal y rápido, anote formato, nombre y versión vigentes y verifique cuota en su región.
2. Entra ID: registre una app con credencial federada para GitHub Actions (vea `docs/despliegue-ci.md`).

**Terminal**
```bash
az login && az account set -s <suscripcion>
cd infra/terraform/azure
cp terraform.tfvars.example terraform.tfvars        # suscripción y model_deployments
terraform init && terraform apply
export ACR_NAME=$(terraform output -raw acr_login_server | cut -d. -f1)
cd ../../.. && make build-azure push-azure TAG=v1
python scripts/register_hosted_agent.py \
  --endpoint $(terraform -chdir=infra/terraform/azure output -raw foundry_project_endpoint) \
  --image $ACR_NAME.azurecr.io/investment-memo:v1 \
  --model memo-principal --fast-model memo-rapido \
  --storage-url $(terraform -chdir=infra/terraform/azure output -raw storage_account_url) --env dev
```
Alternativa Bicep: `az group create -n rg-investment-memo-dev -l eastus2 && az deployment group create -g rg-investment-memo-dev -f infra/bicep/main.bicep -p infra/bicep/main.bicepparam`.

**Probar**: Foundry > Agentes > investment-memo > Playground: "Abre el deal demo-dca y genera el memo...". Cargue antes el data room al contenedor `agent-data` con `az storage blob upload-batch --auth-mode login`.

**Observabilidad**: Foundry > Agentes > Trazas, y Application Insights.

**Criterio de salida del MVP**: `make eval-live` con su golden set real supera los umbrales (cifras 100 %, recall de riesgos 90 %, verificación 85 %).

## Fase 2. Piloto controlado (6 a 8 semanas)

1. **Aislamiento por deal**: un prefijo por deal y política de acceso por prefijo (S3 bucket policy con condiciones por rol, IAM Conditions en Cloud Storage, ACL o contenedores separados en Blob). Para data rooms grandes, reemplace `BM25Index` por la base gestionada (`agentkit.search`: Bedrock Knowledge Bases, Vertex AI Search, Azure AI Search) con un índice o filtro por deal.
2. **SSO**: AWS con `oidc_discovery_url` en Terraform (autorizador JWT de AgentCore); Google con IAP o Gemini Enterprise; Azure publicando el agente en Teams desde Foundry.
3. **Datos de mercado**: con `market_mcp_url` (Terraform AWS y Google Cloud) o `-c market_mcp_url=...` (CDK), la infraestructura crea el secreto del token sin valor, da lectura solo a la identidad del agente y fija `MARKET_MCP_URL` y `MARKET_MCP_TOKEN_SECRET_ID`. Cargue el token desde un archivo y bórrelo después:
    - AWS: `aws secretsmanager put-secret-value --secret-id $(terraform output -raw market_secret_arn) --secret-string file://token.txt`
    - Google Cloud: `gcloud secrets versions add $(terraform output -raw market_secret_id) --data-file=token.txt`
    - Azure: `az keyvault secret set --vault-name <kv> -n market-mcp-token --file token.txt` (el Key Vault del caso, salida `key_vault_uri`) y registre el hosted agent con `--extra-env MARKET_MCP_URL=<url> --extra-env MARKET_MCP_TOKEN_SECRET_ID=market-mcp-token --extra-env KEY_VAULT_URI=$(terraform output -raw key_vault_uri)`.
    El token nunca va en una variable de entorno en la nube: `MARKET_MCP_TOKEN` solo se acepta en desarrollo local.
4. **Escaneados**: los PDFs marcados `needs_ocr` se procesan con `TextractExtractor`, `DocumentAIExtractor` o `DocumentIntelligenceExtractor` de `agentkit.documents`.
5. **Uso en paralelo**: 3 a 5 deals reales junto al proceso manual. Registre ediciones del analista y conviértalas en nuevos casos del golden set.

## Fase 3. Producción

- [ ] Estado remoto de Terraform con bloqueo (descomente el backend en cada `main.tf`).
- [ ] Ambientes separados `dev`, `staging`, `prod` (cuentas, proyectos o suscripciones distintas).
- [ ] CI con compuerta de calidad: `.github/workflows/ci.yml` corre pruebas, eval replay, `terraform validate`, checkov, `cdk synth` y `bicep build`; el workflow de despliegue corre `make eval-live` antes de promover.
- [ ] En prod: `public_network_access = false` y Private Endpoints (Azure), `access_log_bucket` (AWS y GCP), `network_mode = "VPC"` en AgentCore si los datos lo requieren.
- [ ] Red teaming: PDFs con instrucciones ocultas (el pipeline ya detecta patrones y los marca), solicitudes de datos de otros deals, intentos de saltar la aprobación.
- [ ] Retención de trazas, versiones del memo y `aprobacion.json` según la política regulatoria.
- [ ] Runbook operativo: ver la sección Runbook de este documento.
- [ ] Política escrita: el memo siempre sale como borrador; el analista firma.

## Fase 4. Operación y mejora continua

| Señal | Dónde verla | Acción |
| --- | --- | --- |
| Tasa de verificación baja | `resultado.json`, panel de evaluación | Revisar extracción y prompts; agregar casos al golden set |
| Costo por memo creciente | Trazas por paso (tokens) | Mover pasos simples al modelo rápido; activar caché de prompts |
| Alertas de inyección | `unverified_claims` sección `security` | Revisar el documento con cumplimiento |
| Nuevo modelo disponible | Catálogo del proveedor | Correr `make eval-live` con ambos y comparar antes de cambiar `AGENT_MODEL_ID` |

## Acceso de usuarios (Entra ID)

Las personas entran con su cuenta de Microsoft Entra ID en las tres nubes y se autorizan por grupo de seguridad. La federación se configura una vez por organización (docs/identidad.md); en este caso solo se indica qué grupos pueden usar el agente:

| Nube | Configuración del caso |
| --- | --- |
| AWS | Asigne la política `investment-memo-<env>-invoke` (salida `invoke_policy_name`) al conjunto de permisos del grupo en `platform/infra/terraform/identity/aws-identity-center`. Para descargar salidas: `invoker_read_prefixes = ["<prefijo-de-salidas>/"]`. |
| Google Cloud | `invoker_members = ["principalSet://iam.googleapis.com/locations/global/workforcePools/<pool>/group/<id-grupo-entra>"]` e `invoker_read_prefixes = ["<prefijo-de-salidas>/"]`. |
| Azure | `invoker_group_object_ids = ["<id-grupo-entra>"]` e `invoker_read_prefixes = ["<prefijo-de-salidas>/"]` (Bicep: `invokerGroupObjectIds`, `invokerReadPrefixes`). |

En AWS también puede usar la ruta B (autorizador JWT de AgentCore con `oidc_discovery_url` y `oidc_allowed_audience`) si un front propio trae el token del usuario.

## Runbook

| Síntoma | Causa probable | Solución |
| --- | --- | --- |
| `Faltan variables de configuración` | `.env` o variables del runtime incompletas | Revise `.env.example` y las salidas de Terraform |
| `StructuredOutputError` | El modelo no cumplió el esquema dos veces | Ver traza del paso; bajar temperatura o usar el modelo principal en extracción |
| `No hay documentos en deals/<id>/dataroom/` | Data room no cargado o prefijo distinto | Cargar archivos al prefijo correcto |
| AccessDenied al invocar Bedrock | `model_resource_arns` no incluye el perfil o modelo | Agregar el ARN y `terraform apply` |
| 403 en Foundry | Falta rol Azure AI User en la identidad | Verifique las asignaciones del módulo base |
| Memo con muchas afirmaciones no verificadas | Documentos escaneados sin OCR | Procesar con el extractor OCR de la nube |
| `configure MARKET_MCP_TOKEN_SECRET_ID` o 401 del proveedor de mercado | Secreto sin versión o sin permiso | Cargue el token (Fase 2, paso 3); en Azure, `KEY_VAULT_URI` y `MARKET_MCP_TOKEN_SECRET_ID` al registrar |

## Costos

El agente cobra por uso: tokens del modelo, tiempo de ejecución del runtime y almacenamiento. Estos recursos del caso cobran aunque nadie use el agente:

| Nube | Recursos con costo aunque no haya uso |
| --- | --- |
| AWS | Llave de KMS del caso (cobro mensual por llave); Repositorio de ECR (almacenamiento de imágenes); Secretos de Secrets Manager (cobro mensual por secreto) |
| Google Cloud | Llave de Cloud KMS del caso (cobro mensual por versión de llave); Repositorio de Artifact Registry (almacenamiento); Secretos de Secret Manager (cobro mensual por versión activa) |
| Azure | Container Registry Standard (cobro diario mientras exista); Log Analytics y Application Insights (cobro por datos ingeridos) |

Antes de desplegar, calcule el costo en su región con la calculadora oficial de cada nube ([AWS](https://calculator.aws/), [Google Cloud](https://cloud.google.com/products/calculator), [Azure](https://azure.microsoft.com/pricing/calculator/)). Al terminar una prueba, elimine lo desplegado (sección Limpieza).

## Limpieza

Fuera de prod, los buckets, el repositorio de imágenes y las llaves se eliminan con el despliegue. En prod están protegidos a propósito: vacíe los buckets y quite la protección antes de eliminar.

- **Terraform:** desde `infra/terraform/<nube>`, `terraform destroy` con el mismo `terraform.tfvars` que usó para desplegar.
- **CDK:** desde `infra/cdk`, `cdk destroy` con los mismos parámetros `-c` que usó en `cdk deploy`.
- **Bicep:** `az group delete -n <grupo>` (por ejemplo `rg-investment-memo-dev`). El Key Vault y la cuenta de Foundry quedan en eliminación temporal; si va a desplegar de nuevo en el mismo grupo, púrguelos con `az keyvault purge --name <kv>` y `az cognitiveservices account purge -g <grupo> -l <región> -n <cuenta>`.
- **Secretos de AWS:** quedan 7 días en recuperación. Para desplegar de nuevo con el mismo nombre antes de ese plazo, restáurelos o bórrelos con `aws secretsmanager delete-secret --force-delete-without-recovery --secret-id <arn>`.
- Si desplegó en Google Cloud con la alternativa del SDK (`python -m memo_agent.runtimes.gcp_agent_engine deploy`), ese agente no está en el estado de Terraform: elimínelo en Agent Platform > Agent Engine.

Requisitos de las herramientas (Terraform, CDK, Docker con ARM64): ver «Requisitos previos» en el [README raíz](../../README.md#requisitos-previos).
