# Caso 13: Tender Document Analysis

Asistente para comités de evaluación de compras (entidades públicas, empresas con procesos de licitación, organismos financiados por banca multilateral) que analizan pliegos y evalúan las ofertas recibidas:

- **Bases del proceso**: el modelo extrae presupuesto, garantía de seriedad, documentos exigidos (con su carácter subsanable o no), criterios de evaluación con puntaje y penalidades, siempre con cita literal verificada. El código renumera los criterios, comprueba que los puntajes sumen 100 y que exista un criterio económico.
- **Ofertas**: por cada oferente, el modelo propone precio, monto de la garantía, documentos presentados y evidencia para cada criterio técnico. El código verifica cada cita contra el texto de la oferta, exige que el precio aparezca en su cita y detecta texto dirigido a sistemas de IA.
- **Evaluación por reglas, no por el modelo**: descalifica por documentos no subsanables o garantía insuficiente; los puntos técnicos se limitan al máximo del criterio y valen cero sin cita; el puntaje económico es proporcional al menor precio válido. Alerta sobre ofertas sobre el presupuesto, anormalmente bajas (frente al promedio de las válidas) y textos muy parecidos entre oferentes (posible colusión, Jaccard sobre trigramas).
- **Entregables**: cuadro comparativo en Excel (el puntaje económico es una fórmula que se recalcula si el comité cambia una descalificación) e informe de evaluación en Word. La adjudicación la aprueba el comité evaluador.

## Qué hay en esta carpeta

| Ruta | Contenido |
| --- | --- |
| `src/tender_agent/schemas.py` | Esquemas de bases (`TenderSpec`), extracción de oferta (`BidExtraction`) y resultado (`BidResult`) |
| `src/tender_agent/pipeline.py` | Análisis de bases y extracción por oferta con verificación de citas y defensa ante inyección |
| `src/tender_agent/evaluation.py` | Reglas de descalificación, puntajes, alertas y ranking |
| `src/tender_agent/render.py` | Cuadro comparativo e informe de evaluación |
| `src/tender_agent/app.py` | Acciones `analyze_tender` y `evaluate`, herramientas del chat |
| `prompts/` | `tender`, `bid`, `chat` |
| `sample_data/` | Proceso ficticio de un ayuntamiento (120 portátiles) con cuatro ofertas que ejercitan cada regla |
| `infra/terraform/*/ocr.tf` | OCR administrado para bases y ofertas escaneadas |

## Datos de entrada

```
tenders/config.yaml                    abnormally_low_pct, similarity_threshold, guarantee_tolerance
tenders/<proceso>/bases/               pliego, adendas y anexos (pdf, docx, txt)
tenders/<proceso>/bids/<oferente>/     documentos de cada oferta (sobre técnico y económico)
```
Salidas en `tenders/<proceso>/outputs/<ts>/`: `cuadro.xlsx`, `informe.docx`, `resultado.json`, `aprobacion.json`. Las bases interpretadas quedan en `tenders/<proceso>/spec.json` para revisión del comité antes de evaluar.

Resultado esperado con los datos de ejemplo:

| Oferente | Resultado | Motivo |
| --- | --- | --- |
| gamma-digital | 1.º, 82.00 | Alerta de oferta anormalmente baja (21 % bajo el promedio): pedir justificación de precio |
| alfa-tech | 2.º, 78.11 | Alerta de similitud con delta-soluciones |
| delta-soluciones | 3.º, 72.82 | Falta la certificación TSS (subsanable), similitud con alfa-tech, texto dirigido a IA |
| beta-sistemas | Descalificada | Garantía de RD$40,000.00, menor que el 1 % del precio ofertado |

## Fase 0. Preparación (2 semanas)

```bash
cd cases/13-tender-analysis
python -m venv .venv && source .venv/bin/activate
pip install -e "../../platform/agentkit[dev]" -e .
make test     # 5 pruebas: bases, evaluación completa, evidencia faltante, precio verificable, similitud
make eval
```

1. **Marco normativo**: confirme con el área legal qué documentos son subsanables y cómo se trata una oferta anormalmente baja según la ley aplicable (en República Dominicana, la Ley 340-06 y sus reglamentos, y los pliegos estándar de la Dirección General de Contrataciones Públicas).
2. **Parámetros**: `tenders/config.yaml` con el porcentaje para ofertas anormalmente bajas, el umbral de similitud y la tolerancia de la garantía, aprobados por el comité.
3. **Golden set**: 5 a 10 procesos ya adjudicados con el informe firmado por el comité (ranking, descalificaciones y puntajes por oferente).

## Fase 1. MVP por nube (2 semanas)

Los pasos de modelos, credenciales y trazas son los del caso 1. Este caso agrega OCR (como el caso 4).

### AWS
```bash
cd infra/terraform/aws && cp terraform.tfvars.example terraform.tfvars && terraform init && terraform apply -target=module.base
export ECR_URL=$(terraform output -raw ecr_repository_url)
cd ../../.. && make build-aws push-aws TAG=v1
cd infra/terraform/aws && terraform apply -var image_tag=v1
BUCKET=$(terraform output -raw bucket_name)
aws s3 cp ../../../sample_data/tenders s3://$BUCKET/tenders --recursive
ARN=$(terraform output -raw agent_runtime_arn)
aws bedrock-agentcore invoke-agent-runtime --agent-runtime-arn $ARN \
  --runtime-session-id $(uuidgen)$(uuidgen | cut -c1-8) --cli-binary-format raw-in-base64-out \
  --payload '{"action":"analyze_tender","tender_id":"ayto-2026-01"}' r.json && cat r.json
aws bedrock-agentcore invoke-agent-runtime --agent-runtime-arn $ARN \
  --runtime-session-id $(uuidgen)$(uuidgen | cut -c1-8) --cli-binary-format raw-in-base64-out \
  --payload '{"action":"evaluate","tender_id":"ayto-2026-01"}' r.json && cat r.json
aws s3 ls s3://$BUCKET/tenders/ayto-2026-01/outputs/ --recursive
```
Alternativa CDK: `make cdk-synth` y `cdk deploy -c env=dev` desde `infra/cdk`.

### Google Cloud
```bash
make package-gcp
cd infra/terraform/gcp && cp terraform.tfvars.example terraform.tfvars && terraform init && terraform apply
gcloud storage cp -r ../../../sample_data/tenders gs://$(terraform output -raw bucket_name)/
```
Agent Engine > tender-analysis-dev > Playground: "Evalúa el proceso ayto-2026-01 y explícame por qué beta-sistemas quedó descalificada".

### Azure
```bash
cd infra/terraform/azure && cp terraform.tfvars.example terraform.tfvars && terraform init
terraform apply -target=module.base -target=azurerm_container_registry.acr
export ACR_NAME=$(terraform output -raw acr_login_server | cut -d. -f1)
cd ../../.. && make build-azure push-azure TAG=v1
cd infra/terraform/azure && terraform apply -var image_tag=v1
cd ../../.. && python scripts/register_hosted_agent.py --endpoint $(terraform -chdir=infra/terraform/azure output -raw foundry_project_endpoint) \
  --image $ACR_NAME.azurecr.io/tender-analysis:v1 --model principal --fast-model rapido \
  --storage-url $(terraform -chdir=infra/terraform/azure output -raw storage_account_url) \
  --extra-env AGENT_OCR=docintel --extra-env DOCINTEL_ENDPOINT=$(terraform -chdir=infra/terraform/azure output -raw docintel_endpoint)
```
Alternativa Bicep: `az deployment group create -g <grupo> -f infra/bicep/main.bicep -p infra/bicep/main.bicepparam` (salida `docIntelEndpoint`).

**Criterio de salida del MVP**: ranking y descalificaciones idénticos a los del comité en el golden set, puntaje total por oferente dentro de 0.5 puntos en al menos 95 % de los casos, todas las alertas esperadas detectadas, cero puntos técnicos asignados sin cita.

## Fase 2. Piloto (2 a 3 procesos reales, en paralelo al comité)

1. El agente analiza las bases al publicarse el proceso; el comité revisa `spec.json` (criterios, puntajes, documentos) antes de la apertura.
2. Tras la apertura, el agente evalúa y el comité trabaja sobre el cuadro comparativo: corrige puntos o descalificaciones en el Excel y deja constancia en el informe.
3. Mida: horas de evaluación por proceso, diferencias entre el puntaje propuesto y el final, alertas confirmadas y descartadas.

## Fase 3. Producción

- [ ] Integración con el portal de compras (en República Dominicana, el Portal Transaccional) para descargar bases, adendas y ofertas del proceso.
- [ ] Subsanación: plazo y nueva evaluación cuando el oferente entrega un documento subsanable.
- [ ] Trazabilidad: conserve `resultado.json`, `aprobacion.json` y las versiones del cuadro como soporte de la adjudicación ante impugnaciones.
- [ ] Segregación: un prefijo por proceso y acceso solo de los miembros del comité; las ofertas no se cargan antes de la apertura.
- [ ] Revisión periódica del umbral de similitud con casos confirmados de colusión y falsos positivos.

## Fase 4. Operación

| Señal | Acción |
| --- | --- |
| "los puntajes de los criterios suman X, no 100" | Revise las bases o la extracción: puede faltar un criterio o haber una adenda |
| Muchos "cita no encontrada" en una oferta | Oferta escaneada: active el OCR o pida la versión digital |
| Alertas de similitud frecuentes sin colusión | Textos estándar del pliego copiados por todos: suba `similarity_threshold` |
| Precio sin cita verificable | El precio está en una tabla o imagen: revise el formulario de oferta económica |
| Texto dirigido a sistemas de IA | Documente el hallazgo en el informe; el comité decide si procede una sanción |

## Acceso de usuarios (Entra ID)

Las personas entran con su cuenta de Microsoft Entra ID en las tres nubes y se autorizan por grupo de seguridad. La federación se configura una vez por organización (docs/identidad.md); en este caso solo se indica qué grupos pueden usar el agente:

| Nube | Configuración del caso |
| --- | --- |
| AWS | Asigne la política `tender-analysis-<env>-invoke` (salida `invoke_policy_name`) al conjunto de permisos del grupo en `platform/infra/terraform/identity/aws-identity-center`. Para descargar salidas: `invoker_read_prefixes = ["<prefijo-de-salidas>/"]`. |
| Google Cloud | `invoker_members = ["principalSet://iam.googleapis.com/locations/global/workforcePools/<pool>/group/<id-grupo-entra>"]` e `invoker_read_prefixes = ["<prefijo-de-salidas>/"]`. |
| Azure | `invoker_group_object_ids = ["<id-grupo-entra>"]` e `invoker_read_prefixes = ["<prefijo-de-salidas>/"]` (Bicep: `invokerGroupObjectIds`, `invokerReadPrefixes`). |

En AWS también puede usar la ruta B (autorizador JWT de AgentCore con `oidc_discovery_url` y `oidc_allowed_audience`) si un front propio trae el token del usuario.

## Runbook

| Síntoma | Causa | Solución |
| --- | --- | --- |
| `Sin bases en tenders/<proceso>/bases/` | No se cargó el pliego | Cargue las bases y adendas del proceso |
| `Sin ofertas en tenders/<proceso>/bids/` | Ofertas no cargadas | Cree una carpeta por oferente con sus documentos |
| `identificador inválido` | Caracteres no permitidos en el proceso u oferente | Use letras, números, guion y guion bajo |
| Oferta descalificada por garantía con monto correcto | Garantía en otra moneda o redondeo | Ajuste `guarantee_tolerance` o corrija el monto en la revisión |

## Costos

El agente cobra por uso: tokens del modelo, tiempo de ejecución del runtime y almacenamiento. Estos recursos del caso cobran aunque nadie use el agente:

| Nube | Recursos con costo aunque no haya uso |
| --- | --- |
| AWS | Llave de KMS del caso (cobro mensual por llave); Repositorio de ECR (almacenamiento de imágenes) |
| Google Cloud | Llave de Cloud KMS del caso (cobro mensual por versión de llave); Repositorio de Artifact Registry (almacenamiento) |
| Azure | Container Registry Standard (cobro diario mientras exista); Log Analytics y Application Insights (cobro por datos ingeridos) |

Antes de desplegar, calcule el costo en su región con la calculadora oficial de cada nube ([AWS](https://calculator.aws/), [Google Cloud](https://cloud.google.com/products/calculator), [Azure](https://azure.microsoft.com/pricing/calculator/)). Al terminar una prueba, elimine lo desplegado (sección Limpieza).

## Limpieza

Fuera de prod, los buckets, el repositorio de imágenes y las llaves se eliminan con el despliegue. En prod están protegidos a propósito: vacíe los buckets y quite la protección antes de eliminar.

- **Terraform:** desde `infra/terraform/<nube>`, `terraform destroy` con el mismo `terraform.tfvars` que usó para desplegar.
- **CDK:** desde `infra/cdk`, `cdk destroy` con los mismos parámetros `-c` que usó en `cdk deploy`.
- **Bicep:** `az group delete -n <grupo>` (por ejemplo `rg-tender-analysis-dev`). El Key Vault y la cuenta de Foundry quedan en eliminación temporal; si va a desplegar de nuevo en el mismo grupo, púrguelos con `az keyvault purge --name <kv>` y `az cognitiveservices account purge -g <grupo> -l <región> -n <cuenta>`.

Requisitos de las herramientas (Terraform, CDK, Docker con ARM64): ver «Requisitos previos» en el [README raíz](../../README.md#requisitos-previos).
