# Caso 3: Due Diligence Assistant

Asistente para dos tipos de debida diligencia sobre el mismo núcleo:

- **Transaccional** (despachos de abogados, banca de inversión, fondos de private equity, áreas de M&A corporativas): lee el data room, clasifica cada documento, extrae los términos relevantes con cita literal, aplica el playbook del despacho **en código** y genera el issue list en Excel, el reporte de DD en Word y las solicitudes de información al vendedor.
- **De contraparte / KYC** (bancos, puestos de bolsa, fiduciarias, aseguradoras, empresas con programa de cumplimiento): screening contra listas de sanciones con coincidencia difusa y calificación de riesgo por reglas. Toda coincidencia exige revisión del oficial de cumplimiento.

El modelo nunca decide la severidad de un hallazgo: extrae hechos con citas y el playbook (`playbook.yaml`) los convierte en banderas rojas o amarillas de forma determinista y auditable. Cada entrega queda en estado `pending_approval` para el abogado responsable.

## Qué hay en esta carpeta

| Ruta | Contenido |
| --- | --- |
| `playbook.yaml` | Reglas del despacho (cambio de control, exclusividad, responsabilidad, vencimientos, cesión, litigios) y umbral de materialidad |
| `src/dd_agent/schemas.py` | Tipos de documento, términos de contrato y litigio con cita por campo, hallazgos, resultado KYC |
| `src/dd_agent/rules.py` | Motor del playbook (operadores `is_true`, `missing`, `lt`, `contains`, etc.; campos sintéticos `_material` y `_months_to_expiry`) |
| `src/dd_agent/pipeline.py` | Clasificación, extracción por tipo, verificación de citas, playbook, reporte; paralelo y con caché idempotente |
| `src/dd_agent/kyc.py` | Normalización de razones sociales, coincidencia difusa, calificación de riesgo |
| `src/dd_agent/render.py` | Issue list (estado con lista desplegable, filtros, colores por severidad), reporte Word |
| `src/dd_agent/app.py` | Herramientas del agente, acciones `run_due_diligence` y `kyc_screen`, OCR administrado |
| `prompts/` | `classify`, `extract_contract`, `extract_litigation`, `report`, `chat` |
| `sample_data/` | Data room ficticio `demo-logistica` (4 documentos, uno con inyección de instrucciones) y listas de sanciones de demostración |
| `evals/` | Golden set y `run_eval.py` (replay y live) |
| `infra/terraform/{aws,gcp,azure}` | Base común + runtime del agente + OCR (Textract, Document AI con CMEK, Document Intelligence) |
| `infra/cdk`, `infra/bicep` | Alternativas nativas de AWS y Azure |

## Flujo

```
deals/<deal>/dataroom/*  ->  extracción de texto (pypdf; OCR si es escaneado)
   -> clasificación (modelo rápido) -> extracción por tipo con citas (modelo principal)
   -> verificación: cita literal presente en la página, si no el campo se anula y se reporta
   -> playbook.yaml en código + materialidad de deal.yaml  ->  hallazgos rojos/amarillos
   -> reporte ejecutivo (sin cambiar severidades)  ->  issue_list.xlsx + reporte.docx + aprobacion.json
```

## Datos que el agente espera en el almacenamiento

```
deals/<deal_id>/dataroom/...            PDF (texto o escaneado), TXT, MD
deals/<deal_id>/deal.yaml               customer_revenue_share: {"Supermercados del Caribe, S.A.": 0.31}
deals/<deal_id>/cache/extractions.json  (lo crea el agente) caché por documento
deals/<deal_id>/outputs/<timestamp>/    (lo crea el agente) issue_list.xlsx, reporte.docx, resultado.json, aprobacion.json
kyc/lists/<lista>.csv                   name,program,entry_id,aliases (aliases separados por ;)
```

El nombre de la contraparte en `deal.yaml` debe coincidir con el que figura en el contrato (sin distinguir mayúsculas). Si no hay `deal.yaml`, ninguna contraparte es material y las cláusulas de cambio de control salen como amarillas.

## Fase 0. Preparación (1 a 2 semanas)

```bash
cd cases/03-due-diligence
python -m venv .venv && source .venv/bin/activate
pip install -e "../../platform/agentkit[dev]" -e .
make test     # 8 pruebas sin credenciales
make eval     # golden set replay: recall de rojas 100 %, citas válidas, inyección detectada, KYC
```

1. **Playbook con los socios**. Revise `playbook.yaml` regla por regla con el socio de M&A: qué es rojo, qué es amarillo, umbral de materialidad. Agregue reglas propias (por ejemplo, garantías corporativas, cláusulas de nación más favorecida, penalidades por terminación). Es el activo que define la calidad del asistente y debe versionarse con control de cambios.
2. **Confidencialidad**. Confirme con el cliente que el NDA y la carta de engagement permiten procesar el data room con servicios de nube y modelos de IA, y en qué región. Use una región que cumpla esa restricción en las tres nubes.
3. **Golden set real**. Tome 2 o 3 deals cerrados con su issue list final y anote en `evals/golden_set.jsonl` los hallazgos esperados como `REGLA:doc_id`. Es la vara para aceptar el MVP.
4. **Variante KYC**. Defina con el oficial de cumplimiento las listas obligatorias. En República Dominicana, la Ley 155-17 contra el lavado de activos y el financiamiento del terrorismo y las normas de la UAF y de cada supervisor exigen debida diligencia de clientes y verificación contra las listas del Consejo de Seguridad de la ONU; la mayoría de las entidades además verifica OFAC SDN. Normalice cada lista a `name,program,entry_id,aliases` con un proceso diario (las fuentes publican XML y CSV). La matriz de países de alto riesgo (`HIGH_RISK_COUNTRIES` en `kyc.py`) debe reflejar la lista vigente del GAFI y su política interna.

## Fase 1. MVP por nube (2 a 4 semanas)

Los pasos de consola para habilitar modelos, crear credenciales y revisar trazas son los del caso 1 (`cases/01-investment-memo/README.md`, Fase 1). Diferencias de este caso: OCR administrado y carga del data room.

### AWS (Strands Agents + AgentCore Runtime + Textract)

Consola:
1. Amazon Bedrock > Model access: habilite el modelo principal y el rápido en la región elegida. Copie los IDs de los perfiles de inferencia (Bedrock > Inference profiles).
2. Amazon Textract no requiere habilitación; verifique la cuota de `StartDocumentTextDetection` en Service Quotas si el data room tiene cientos de PDFs escaneados.

```bash
cd infra/terraform/aws && cp terraform.tfvars.example terraform.tfvars   # complete modelos y ARNs
terraform init && terraform apply -target=module.base
export ECR_URL=$(terraform output -raw ecr_repository_url)
cd ../../.. && make build-aws push-aws TAG=v1
cd infra/terraform/aws && terraform apply -var image_tag=v1          # crea el runtime y el permiso de Textract
BUCKET=$(terraform output -raw bucket_name)
aws s3 cp ../../../sample_data s3://$BUCKET/ --recursive
aws bedrock-agentcore invoke-agent-runtime --agent-runtime-arn $(terraform output -raw agent_runtime_arn) \
  --runtime-session-id $(uuidgen)$(uuidgen | cut -c1-8) --cli-binary-format raw-in-base64-out \
  --payload '{"action":"run_due_diligence","deal_id":"demo-logistica"}' salida.json && cat salida.json
aws bedrock-agentcore invoke-agent-runtime --agent-runtime-arn $(terraform output -raw agent_runtime_arn) \
  --runtime-session-id $(uuidgen)$(uuidgen | cut -c1-8) --cli-binary-format raw-in-base64-out \
  --payload '{"action":"kyc_screen","name":"Delta Sur Trading","country":"PA"}' kyc.json && cat kyc.json
aws s3 ls s3://$BUCKET/deals/demo-logistica/outputs/ --recursive
```
Chat con el equipo: `--payload '{"action":"chat","deal_id":"demo-logistica","prompt":"¿Qué contratos requieren consentimiento por cambio de control?"}'`.
Revise trazas en CloudWatch > GenAI Observability > Bedrock AgentCore.

Alternativa CDK: `cd infra/cdk && cdk deploy -c env=dev -c model_id=<perfil> -c fast_model_id=<perfil> -c model_arns=<arn1>,<arn2>` (incluye `DD_OCR=textract` y el permiso).

### Google Cloud (ADK + Agent Engine + Document AI)

Consola:
1. Agent Platform > Model Garden: habilite el modelo principal y el rápido.
2. Terraform habilita la API de Document AI, crea un procesador OCR en `docai_location` (us o eu) con clave CMEK propia en esa ubicación y otorga `roles/documentai.apiUser` a la cuenta de servicio del agente. Verifique en Document AI > Processors que `due-diligence-ocr-dev` está habilitado.

```bash
make package-gcp
cd infra/terraform/gcp && cp terraform.tfvars.example terraform.tfvars && terraform init && terraform apply
gcloud storage cp -r ../../../sample_data/* gs://$(terraform output -raw bucket_name)/
```
Pruebe en Agent Platform > Agent Engine > due-diligence-dev > Playground: "Abre el deal demo-logistica y ejecuta la due diligence", luego "¿Cuáles son las banderas rojas?". Si la creación del procesador falla por permisos de la clave, aplique de nuevo: el agente de servicio de Document AI se crea al habilitar la API y puede tardar unos minutos.

### Azure (Agent Framework + Foundry hosted agent + Document Intelligence)

Consola:
1. Portal de Foundry > Catálogo de modelos: confirme nombre, formato y versión de los modelos y complete `model_deployments`.
2. Document Intelligence viene incluido en la cuenta AIServices; Terraform asigna `Cognitive Services User` a la identidad del agente.

```bash
cd infra/terraform/azure && cp terraform.tfvars.example terraform.tfvars && terraform init
terraform apply -target=module.base -target=azurerm_container_registry.acr
export ACR_NAME=$(terraform output -raw acr_login_server | cut -d. -f1)
cd ../../.. && make build-azure push-azure TAG=v1
cd infra/terraform/azure && terraform apply -var image_tag=v1
az storage blob upload-batch --account-name $(terraform output -raw storage_account_url | cut -d/ -f3 | cut -d. -f1) \
  -d agent-data -s ../../../sample_data --auth-mode login
cd ../../.. && python scripts/register_hosted_agent.py --endpoint $(terraform -chdir=infra/terraform/azure output -raw foundry_project_endpoint) \
  --image $ACR_NAME.azurecr.io/due-diligence:v1 --model principal --fast-model rapido \
  --storage-url $(terraform -chdir=infra/terraform/azure output -raw storage_account_url) \
  --extra-env DD_OCR=docintel --extra-env DOCINTEL_ENDPOINT=$(terraform -chdir=infra/terraform/azure output -raw docintel_endpoint)
```
Pruebe en el portal de Foundry > Agents > due-diligence > Playground. Alternativa Bicep: `az deployment group create -g rg-due-diligence-dev -f infra/bicep/main.bicep -p infra/bicep/main.bicepparam` (salida `docIntelEndpoint`).

**Criterio de salida del MVP** (`make eval-live` con su golden set): recall de banderas rojas 100 %, recall de hallazgos al menos 90 %, precisión al menos 85 %, clasificación al menos 95 %, cero citas inválidas.

## Fase 2. Piloto (un deal real en paralelo, 4 a 6 semanas)

1. Corra el asistente sobre un deal vivo en paralelo al equipo humano. El asociado revisa el issue list del agente y marca en la columna Estado; las filas descartadas alimentan ajustes del playbook o de los prompts.
2. Cargue el data room por lotes: el caché (`cache/extractions.json`) evita reprocesar documentos ya extraídos, así que puede ejecutar `run_due_diligence` cada vez que el vendedor sube documentos nuevos. Para forzar la reextracción de un documento, elimine su entrada del caché.
3. Mida: horas del asociado por documento, hallazgos rojos omitidos (debe ser cero), hallazgos descartados, solicitudes de información útiles.
4. Integre `aprobacion.json` con el flujo del despacho (Step Functions con tarea de espera, Workflows con callback o Power Automate) para que el socio apruebe el reporte antes de enviarlo al cliente.
5. KYC: corra el screening sobre la cartera de contrapartes del deal y sobre una muestra de clientes ya calificados manualmente; compare calificaciones.

## Fase 3. Producción

- [ ] Aislamiento por deal: un prefijo por deal con permisos por prefijo (bucket policy con `aws:PrincipalTag/deal`, IAM Conditions en Cloud Storage, contenedores por deal en Azure). El chat nunca mezcla deals (`_deal` valida el identificador).
- [ ] Data rooms virtuales (Intralinks, Datasite, Ansarada): sincronice al prefijo del deal con la API del proveedor o con exportaciones programadas; no conecte el agente directamente al VDR.
- [ ] Retención y borrado: al cerrar o abandonar el deal, aplique la política del NDA (lifecycle de borrado o archivo WORM según el caso).
- [ ] Playbook versionado: cambios por pull request aprobado por el socio; la versión queda en el resultado para auditoría.
- [ ] Listas de sanciones actualizadas a diario con alerta si la carga falla: el agente responde con error si no hay listas (`kyc/lists/` vacío) y nunca concluye "sin coincidencias" sin datos.
- [ ] Re-screening periódico de contrapartes y clientes vigentes ante cada actualización de listas.
- [ ] Compuerta de CI con el golden set y despliegue por ambientes (`docs/despliegue-ci.md`).

## Fase 4. Operación

| Señal | Acción |
| --- | --- |
| `invalid_citations` > 0 | El modelo parafraseó en vez de citar: revise `extract_contract.md` o el OCR del documento |
| Documentos en `low_confidence_docs` | Clasificación dudosa: revisión manual y, si se repite, ejemplos en `classify.md` |
| Hallazgos descartados frecuentes de una regla | Ajuste la regla con el socio (umbral, tipos de documento a los que aplica) |
| Alertas en `security_alerts` | Documento con instrucciones dirigidas a la IA: informe al equipo; puede ser intencional del vendedor |
| Falsos positivos KYC altos | Suba el umbral (0.88 por defecto) o agregue alias; nunca lo baje sin aprobación de cumplimiento |

## Acceso de usuarios (Entra ID)

Las personas entran con su cuenta de Microsoft Entra ID en las tres nubes y se autorizan por grupo de seguridad. La federación se configura una vez por organización (docs/identidad.md); en este caso solo se indica qué grupos pueden usar el agente:

| Nube | Configuración del caso |
| --- | --- |
| AWS | Asigne la política `due-diligence-<env>-invoke` (salida `invoke_policy_name`) al conjunto de permisos del grupo en `platform/infra/terraform/identity/aws-identity-center`. Para descargar salidas: `invoker_read_prefixes = ["<prefijo-de-salidas>/"]`. |
| Google Cloud | `invoker_members = ["principalSet://iam.googleapis.com/locations/global/workforcePools/<pool>/group/<id-grupo-entra>"]` e `invoker_read_prefixes = ["<prefijo-de-salidas>/"]`. |
| Azure | `invoker_group_object_ids = ["<id-grupo-entra>"]` e `invoker_read_prefixes = ["<prefijo-de-salidas>/"]` (Bicep: `invokerGroupObjectIds`, `invokerReadPrefixes`). |

En AWS también puede usar la ruta B (autorizador JWT de AgentCore con `oidc_discovery_url` y `oidc_allowed_audience`) si un front propio trae el token del usuario.

## Runbook

| Síntoma | Causa | Solución |
| --- | --- | --- |
| `Sin documentos en deals/<id>/dataroom/` | Prefijo vacío o mal escrito | Verifique la carga y el `deal_id` |
| `deal_id inválido` | Caracteres no permitidos | Use letras, números, guion o guion bajo |
| PDFs escaneados con texto vacío | `DD_OCR` no definido | Defina `DD_OCR` (textract, documentai, docintel) y sus variables |
| `KeyError: DOCAI_PROCESSOR_ID` | Variable ausente en GCP | Aplique Terraform de nuevo (la agrega al Reasoning Engine) |
| `No hay listas de sanciones cargadas` | `kyc/lists/` vacío | Ejecute el proceso de carga de listas |
| Contrapartes materiales salen amarillas | Nombre distinto en `deal.yaml` | Use el nombre exacto del contrato |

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
- **Bicep:** `az group delete -n <grupo>` (por ejemplo `rg-due-diligence-dev`). El Key Vault y la cuenta de Foundry quedan en eliminación temporal; si va a desplegar de nuevo en el mismo grupo, púrguelos con `az keyvault purge --name <kv>` y `az cognitiveservices account purge -g <grupo> -l <región> -n <cuenta>`.

Requisitos de las herramientas (Terraform, CDK, Docker con ARM64): ver «Requisitos previos» en el [README raíz](../../README.md#requisitos-previos).
