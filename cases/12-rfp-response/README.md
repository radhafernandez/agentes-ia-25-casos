# Caso 12: RFP Response Assistant

Asistente para equipos de preventa y licitaciones (integradores TI, telcos, consultoras, constructoras, proveedores del Estado) que responden RFP, RFI, licitaciones públicas y cuestionarios de seguridad:

- **Requisitos del pliego**: de documentos (PDF, DOCX, TXT, con OCR si están escaneados) los extrae el modelo con cita literal verificada; de cuestionarios en Excel, el código lee las filas directamente. Cada requisito queda clasificado (técnico, seguridad, servicio, comercial, legal, experiencia) y marcado como obligatorio o valorable.
- **Respuestas solo con contenido aprobado**: la biblioteca de respuestas tiene dueño y fecha de vencimiento; las vencidas no se usan. El modelo propone la respuesta y el estado (cumple, parcial, no cumple, requiere especialista); el código verifica que las fuentes existan y estén vigentes y que toda cifra de la respuesta esté en las fuentes. Si algo no cuadra, pasa a "requiere especialista" con el motivo.
- **Asignación a especialistas** por categoría y **decisión de participar** por reglas: un obligatorio que no se cumple excluye; el puntaje combina cobertura, obligatorios cumplidos, tiempo disponible y ajuste estratégico con pesos configurables. La aprueba el gerente de licitaciones.
- **Entregables**: matriz de cumplimiento en Excel (estado editable, filtros, resumen con fórmulas) y borrador de propuesta técnica en Word con los pendientes marcados.

## Qué hay en esta carpeta

| Ruta | Contenido |
| --- | --- |
| `src/rfp_agent/pipeline.py` | Lectura de pliegos y cuestionarios, extracción de requisitos y metadatos, respuestas, revisión y decisión |
| `src/rfp_agent/render.py` | Matriz de cumplimiento y propuesta técnica |
| `src/rfp_agent/app.py` | Acción `analyze_rfp`, biblioteca, configuración y herramientas del chat |
| `prompts/` | `requirements`, `meta`, `draft`, `chat` |
| `sample_data/` | Pliego ficticio de una entidad pública, cuestionario de seguridad, biblioteca (con una respuesta vencida) y ficha técnica |
| `infra/terraform/*/ocr.tf` | OCR administrado para pliegos escaneados |

## Datos de entrada

```
rfp/library/answers.jsonl     {"id","question","answer","tags","approved_by","expires"} por línea
rfp/library/docs/             fichas técnicas, certificaciones y políticas publicables
rfp/config.yaml               company, owners (categoría -> especialista), decision (pesos, umbral_si, umbral_no)
rfp/inbox/<proceso>/          pliego y anexos (pdf, docx, txt) y cuestionarios (xlsx con columna Pregunta o Requisito)
```
Salidas en `rfp/outputs/<proceso>/<ts>/`: `matriz.xlsx`, `propuesta.docx`, `resultado.json`, `aprobacion.json`.

## Fase 0. Preparación (2 semanas)

```bash
cd cases/12-rfp-response
python -m venv .venv && source .venv/bin/activate
pip install -e "../../platform/agentkit[dev]" -e .
make test     # 5 pruebas: análisis completo, salidas, reglas de decisión, biblioteca vencida
make eval
```

1. **Biblioteca de respuestas**: es el activo principal. Reúna las respuestas de las últimas 10 a 20 propuestas ganadas, depúrelas con cada área, asigne dueño (`approved_by`) y vencimiento (`expires`, por ejemplo la fecha de renovación de una certificación).
2. **Fichas y evidencias**: fichas técnicas, certificados ISO, informes SOC (resumen publicable), políticas de seguridad.
3. **Especialistas y pesos**: `rfp/config.yaml` con el responsable por categoría y los pesos de la decisión acordados con dirección comercial.
4. **Golden set**: 5 a 10 licitaciones pasadas con la matriz final presentada y la decisión tomada.

## Fase 1. MVP por nube (2 semanas)

Los pasos de modelos, credenciales y trazas son los del caso 1. Este caso agrega OCR (como el caso 4).

### AWS
```bash
cd infra/terraform/aws && cp terraform.tfvars.example terraform.tfvars && terraform init && terraform apply -target=module.base
export ECR_URL=$(terraform output -raw ecr_repository_url)
cd ../../.. && make build-aws push-aws TAG=v1
cd infra/terraform/aws && terraform apply -var image_tag=v1
BUCKET=$(terraform output -raw bucket_name)
aws s3 cp ../../../sample_data/rfp s3://$BUCKET/rfp --recursive
aws bedrock-agentcore invoke-agent-runtime --agent-runtime-arn $(terraform output -raw agent_runtime_arn) \
  --runtime-session-id $(uuidgen)$(uuidgen | cut -c1-8) --cli-binary-format raw-in-base64-out \
  --payload '{"action":"analyze_rfp","rfp_id":"ind-2026-001","strategic_fit":0.8}' r.json && cat r.json
aws s3 ls s3://$BUCKET/rfp/outputs/ --recursive
```

### Google Cloud
```bash
make package-gcp
cd infra/terraform/gcp && cp terraform.tfvars.example terraform.tfvars && terraform init && terraform apply
gcloud storage cp -r ../../../sample_data/rfp gs://$(terraform output -raw bucket_name)/
```
Agent Engine > rfp-response-dev > Playground: "Analiza el proceso ind-2026-001 con ajuste estratégico 0.8 y dime qué obligatorios no cumplimos".

### Azure
```bash
cd infra/terraform/azure && cp terraform.tfvars.example terraform.tfvars && terraform init
terraform apply -target=module.base -target=azurerm_container_registry.acr
export ACR_NAME=$(terraform output -raw acr_login_server | cut -d. -f1)
cd ../../.. && make build-azure push-azure TAG=v1
cd infra/terraform/azure && terraform apply -var image_tag=v1
cd ../../.. && python scripts/register_hosted_agent.py --endpoint $(terraform -chdir=infra/terraform/azure output -raw foundry_project_endpoint) \
  --image $ACR_NAME.azurecr.io/rfp-response:v1 --model principal --fast-model rapido \
  --storage-url $(terraform -chdir=infra/terraform/azure output -raw storage_account_url) \
  --extra-env AGENT_OCR=docintel --extra-env DOCINTEL_ENDPOINT=$(terraform -chdir=infra/terraform/azure output -raw docintel_endpoint)
```

**Criterio de salida del MVP**: recall de requisitos al menos 95 % frente a las matrices históricas, estado de cumplimiento correcto al menos 90 %, decisión de participar igual a la del comité, cero respuestas "cumple" sin fuente aprobada.

## Fase 2. Piloto (2 a 3 licitaciones reales)

1. El agente genera la matriz el primer día del proceso; el gerente de licitaciones decide participar con el puntaje y los motivos.
2. Los especialistas trabajan sobre la matriz (columna Estado) y las respuestas nuevas aprobadas se agregan a la biblioteca con dueño y vencimiento.
3. Mida: horas por propuesta, porcentaje de requisitos respondidos con la biblioteca, tiempo hasta la primera versión, tasa de éxito.

## Fase 3. Producción

- [ ] Ciclo de vida de la biblioteca: alerta mensual de respuestas por vencer (trabajo programado) y revisión trimestral por área.
- [ ] Portales de compras: descarga de pliegos y enmiendas desde el portal (en República Dominicana, el Portal Transaccional de Compras y Contrataciones Públicas) y nuevo análisis ante cada enmienda.
- [ ] Integración con el CRM (oportunidad, valor, fechas) para alimentar el ajuste estratégico.
- [ ] Control de versiones de la propuesta en SharePoint o Google Drive.
- [ ] Confidencialidad: un prefijo por proceso y acceso solo del equipo asignado.

## Fase 4. Operación

| Señal | Acción |
| --- | --- |
| Muchos "requiere especialista" por fuentes vencidas | Renueve las respuestas de la biblioteca |
| "cifras sin respaldo" frecuentes | La biblioteca está desactualizada o el modelo agrega datos: revise `draft.md` |
| Requisitos descartados por cita | Pliego escaneado: active el OCR o pida la versión digital |
| Decisiones distintas a las del comité | Ajuste pesos y umbrales en `rfp/config.yaml` |

## Acceso de usuarios (Entra ID)

Las personas entran con su cuenta de Microsoft Entra ID en las tres nubes y se autorizan por grupo de seguridad. La federación se configura una vez por organización (docs/identidad.md); en este caso solo se indica qué grupos pueden usar el agente:

| Nube | Configuración del caso |
| --- | --- |
| AWS | Asigne la política `rfp-response-<env>-invoke` (salida `invoke_policy_name`) al conjunto de permisos del grupo en `platform/infra/terraform/identity/aws-identity-center`. Para descargar salidas: `invoker_read_prefixes = ["<prefijo-de-salidas>/"]`. |
| Google Cloud | `invoker_members = ["principalSet://iam.googleapis.com/locations/global/workforcePools/<pool>/group/<id-grupo-entra>"]` e `invoker_read_prefixes = ["<prefijo-de-salidas>/"]`. |
| Azure | `invoker_group_object_ids = ["<id-grupo-entra>"]` e `invoker_read_prefixes = ["<prefijo-de-salidas>/"]` (Bicep: `invokerGroupObjectIds`, `invokerReadPrefixes`). |

En AWS también puede usar la ruta B (autorizador JWT de AgentCore con `oidc_discovery_url` y `oidc_allowed_audience`) si un front propio trae el token del usuario.

## Runbook

| Síntoma | Causa | Solución |
| --- | --- | --- |
| `Sin documentos en rfp/inbox/<proceso>/` | No se cargó el pliego | Cargue los archivos del proceso |
| `El cuestionario no tiene una columna de pregunta` | Encabezados distintos | Renombre la columna a "Pregunta" o "Requisito" |
| `rfp_id inválido` | Caracteres no permitidos | Use letras, números, guion y guion bajo |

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
- **Bicep:** `az group delete -n <grupo>` (por ejemplo `rg-rfp-response-dev`). El Key Vault y la cuenta de Foundry quedan en eliminación temporal; si va a desplegar de nuevo en el mismo grupo, púrguelos con `az keyvault purge --name <kv>` y `az cognitiveservices account purge -g <grupo> -l <región> -n <cuenta>`.

Requisitos de las herramientas (Terraform, CDK, Docker con ARM64): ver «Requisitos previos» en el [README raíz](../../README.md#requisitos-previos).
