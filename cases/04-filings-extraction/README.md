# Caso 4: 10-Q/10-K Documents Extraction

Extracción estructurada de reportes periódicos para analistas de crédito, renta variable, riesgo y data teams:

- **Emisores SEC (10-K, 10-Q, 20-F)**: las cifras salen de **XBRL** (`companyfacts` de la SEC) en código, sin modelo, con el concepto us-gaap de cada valor. El modelo se usa solo para lo que XBRL no estructura: factores de riesgo (con cita), causas explicadas en el MD&A, perspectivas, liquidez y litigios. La comparación de factores de riesgo con el año anterior (nuevos y eliminados) también es código.
- **Emisores sin XBRL** (bonos y acciones locales, por ejemplo reportes a la SIMV o a la Bolsa de Valores de la República Dominicana, estados auditados de prestatarios): el modelo extrae las partidas con cita, el código exige que la cita contenga la cifra y verifica las identidades contables (activos = pasivos + patrimonio, utilidad neta en resultados = flujo de efectivo, etc.).

Salidas: Excel con cifras, métricas derivadas como **fórmulas de Excel**, factores de riesgo marcados como nuevos/persisten/eliminados, MD&A con citas y hoja de controles; JSONL listo para el data warehouse.

## Qué hay en esta carpeta

| Ruta | Contenido |
| --- | --- |
| `src/filings_agent/xbrl.py` | Mapa de métricas a conceptos us-gaap, selección por accession y período (trimestre o año), comparativo del año anterior, derivadas y controles |
| `src/filings_agent/sections.py` | Separación de Items del 10-K/10-Q (ignora el índice; maneja Partes I y II del 10-Q) y paginación citable |
| `src/filings_agent/analysis.py` | Comparación de factores de riesgo entre años; validación de citas y controles de estados en PDF |
| `src/filings_agent/pipeline.py` | `extract_filing` y `extract_statements` |
| `src/filings_agent/render.py` | Excel (fórmulas, filtros) y JSONL |
| `src/filings_agent/app.py` | Herramientas del agente y acciones `extract_filing`, `extract_statements`, `batch_extract` |
| `prompts/` | `risk_factors`, `mdna`, `statements`, `chat` |
| `../../platform/agentkit/src/agentkit/sec.py` | Cliente EDGAR (sec.gov / data.sec.gov) y espejo en almacenamiento con la misma interfaz |
| `sample_data/` | Espejo EDGAR ficticio (ACME: 10-K 2025 y 2024, 10-Q 3T 2025, companyfacts) y estados de un emisor local ficticio |
| `infra/terraform/*/jobs.tf` | OCR (Textract, Document AI con CMEK, Document Intelligence) y lote programado (módulos `*-agent-schedule` / `azure-agent-job`) |

## Flujo

```
EDGAR submissions -> filing pedido (form + año o fecha de cierre)
  documento principal (HTML/iXBRL) -> texto -> Items (código) -> páginas citables
  companyfacts -> hechos del mismo accession y período (código) -> derivadas y controles (código)
  Item 1A -> factores de riesgo con cita (modelo) -> cita literal verificada
  filing comparable anterior -> sus factores (caché o modelo) -> nuevos / eliminados (código)
  Item 7 + Item 3 -> MD&A con citas (modelo) -> cifras del texto presentes en la cita, si no se descarta
  -> extraction.json, filing.xlsx, facts.jsonl
```

## Almacenamiento

```
coverage/universe.csv                      ticker,forms  (ACME,10-K;10-Q)
filings/<TICKER>/<FORM>/<cierre>/          extraction.json, filing.xlsx, facts.jsonl
filings/<TICKER>/risk_cache/<accession>    factores ya extraídos (no se vuelve a llamar al modelo)
statements/inbox/<archivo>.pdf|txt         estados de emisores sin XBRL
statements/outputs/<doc_id>/               statements.json, statements.xlsx, aprobacion.json
edgar/...                                  espejo de EDGAR (solo si EDGAR_SOURCE=store)
```

## Fase 0. Preparación (1 semana)

```bash
cd cases/04-filings-extraction
python -m venv .venv && source .venv/bin/activate
pip install -e "../../platform/agentkit[dev]" -e .
make test     # 10 pruebas sin credenciales ni internet
make eval     # cifras XBRL, riesgos nuevos/eliminados, MD&A verificado, estados en PDF
EDGAR_SOURCE=store PYTHONPATH=src python -m agentkit.jobs filings_agent extract_filing '{"ticker":"ACME","form":"10-K","fiscal_year":2025}'
```

1. **Acceso a EDGAR**. La SEC exige un `User-Agent` con nombre de la empresa y correo y un máximo de 10 solicitudes por segundo (el cliente espacia las llamadas y reintenta ante 429/503). Defina `SEC_USER_AGENT`. Si la red corporativa no permite salida a internet desde el runtime, use `EDGAR_SOURCE=store` y sincronice un espejo (ver Fase 3).
2. **Universo**. Liste los emisores en `coverage/universe.csv`.
3. **Mapa de métricas**. Revise `METRICS` en `xbrl.py`: cada métrica prueba conceptos us-gaap en orden. Agregue los propios de su industria (por ejemplo `InterestExpense`, `DepreciationDepletionAndAmortization`, `RevenueFromContractWithCustomerExcludingAssessedTax` por segmento). Para bancos y aseguradoras el mapa es distinto (ingresos por intereses, provisiones, primas).
4. **Golden set**. 10 a 20 filings de su cobertura con los factores de riesgo marcados por un analista y 3 a 5 estados financieros locales con las partidas verificadas. Guárdelo en `evals/golden_set.jsonl`.

## Fase 1. MVP por nube (2 a 3 semanas)

Los pasos de consola para habilitar modelos, credenciales y trazas son los del caso 1 (`cases/01-investment-memo/README.md`, Fase 1). Diferencias de este caso: salida a internet hacia sec.gov, OCR y el lote programado.

### AWS (Strands Agents + AgentCore Runtime)

1. Consola de Bedrock > Model access: habilite los modelos y copie los perfiles de inferencia.
2. El runtime usa `network_mode = PUBLIC`, que permite salida a sec.gov. Si usa modo VPC, agregue NAT Gateway o use `EDGAR_SOURCE=store`.

```bash
cd infra/terraform/aws && cp terraform.tfvars.example terraform.tfvars   # modelos, ARNs y sec_user_agent
terraform init && terraform apply -target=module.base
export ECR_URL=$(terraform output -raw ecr_repository_url)
cd ../../.. && make build-aws push-aws TAG=v1 && make package-scheduler-aws
cd infra/terraform/aws && terraform apply -var image_tag=v1      # runtime, Textract, Lambda y EventBridge Scheduler
BUCKET=$(terraform output -raw bucket_name)
aws s3 cp ../../../sample_data/coverage s3://$BUCKET/coverage --recursive
aws s3 cp ../../../sample_data/statements s3://$BUCKET/statements --recursive
aws bedrock-agentcore invoke-agent-runtime --agent-runtime-arn $(terraform output -raw agent_runtime_arn) \
  --runtime-session-id $(uuidgen)$(uuidgen | cut -c1-8) --cli-binary-format raw-in-base64-out \
  --payload '{"action":"extract_filing","ticker":"MSFT","form":"10-K"}' salida.json && cat salida.json
aws s3 ls s3://$BUCKET/filings/ --recursive
```
Para probar con el espejo ficticio sin internet: `terraform apply -var image_tag=v1 -var edgar_source=store`, copie `sample_data/edgar` al bucket y use `"ticker":"ACME"`.
El lote corre en días hábiles a las 7:00 p. m. de Nueva York; consola de EventBridge > Scheduler > Schedules > `filings-dev-batch` para pausarlo o ejecutarlo. Errores del lote: Lambda > `filings-dev-batch` > Monitor, y la cola `filings-dev-batch-dlq`.

Alternativa CDK: `make package-scheduler-aws && cd infra/cdk && cdk deploy -c env=dev -c model_id=<perfil> -c fast_model_id=<perfil> -c model_arns=<arn> -c sec_user_agent="Mi Empresa datos@miempresa.com"`.

### Google Cloud (ADK + Agent Engine)

1. Agent Platform > Model Garden: habilite los modelos.
2. Terraform habilita Document AI, crea el procesador OCR con CMEK (módulo `gcp-docai-ocr`) y el trabajo de Cloud Scheduler.

```bash
make package-gcp
cd infra/terraform/gcp && cp terraform.tfvars.example terraform.tfvars && terraform init && terraform apply
gcloud storage cp -r ../../../sample_data/coverage ../../../sample_data/statements gs://$(terraform output -raw bucket_name)/
```
Pruebe en Agent Platform > Agent Engine > filings-extraction-dev > Playground: "Extrae el 10-K más reciente de MSFT y dime qué factores de riesgo son nuevos". Cloud Scheduler > `filings-dev-batch` > Force run ejecuta el lote.

### Azure (Agent Framework + Foundry hosted agent)

```bash
cd infra/terraform/azure && cp terraform.tfvars.example terraform.tfvars && terraform init
terraform apply -target=module.base -target=azurerm_container_registry.acr
export ACR_NAME=$(terraform output -raw acr_login_server | cut -d. -f1)
cd ../../.. && make build-azure push-azure TAG=v1
cd infra/terraform/azure && terraform apply -var image_tag=v1      # Document Intelligence y Container Apps Job
cd ../../.. && python scripts/register_hosted_agent.py --endpoint $(terraform -chdir=infra/terraform/azure output -raw foundry_project_endpoint) \
  --image $ACR_NAME.azurecr.io/filings-extraction:v1 --model principal --fast-model rapido \
  --storage-url $(terraform -chdir=infra/terraform/azure output -raw storage_account_url) \
  --extra-env "SEC_USER_AGENT=Mi Empresa datos@miempresa.com" --extra-env EDGAR_SOURCE=sec \
  --extra-env AGENT_OCR=docintel --extra-env DOCINTEL_ENDPOINT=$(terraform -chdir=infra/terraform/azure output -raw docintel_endpoint)
```
Portal: Foundry > Agents > filings-extraction > Playground. Container Apps Jobs > `job-filings-batch-dev` > Run now para probar el lote; Execution history para los resultados. Alternativa Bicep: `az deployment group create -g rg-filings-extraction-dev -f infra/bicep/main.bicep -p infra/bicep/main.bicepparam`.

**Criterio de salida del MVP** (`make eval-live` con su golden set): cifras XBRL y de estados 100 %, controles contables 100 %, recall de factores de riesgo al menos 95 %, nuevos y eliminados 100 %, afirmaciones del MD&A verificadas al menos 95 %.

## Fase 2. Piloto (una temporada de reportes, 6 a 8 semanas)

1. Active el lote para todo el universo. Cada mañana los analistas reciben los filings nuevos con riesgos nuevos y eliminados marcados.
2. Carga al data warehouse: `facts.jsonl` con una tabla externa (Athena/Glue o Redshift Spectrum, BigQuery external table sobre Cloud Storage, OneLake/Fabric shortcut sobre Blob Storage). Clave natural: `cik + accession + metric`.
3. Estados locales: el analista de crédito aprueba cada `statements.xlsx` (`aprobacion.json`) antes de cargarlo al sistema de riesgo.
4. Mida: minutos ahorrados por filing, correcciones del analista a factores de riesgo, cobertura de métricas por emisor (hechos encontrados / métricas del mapa).

## Fase 3. Producción

- [ ] Espejo EDGAR propio si hay restricciones de salida o necesidad de auditoría: sincronice `submissions`, `companyfacts` y los documentos del universo al prefijo `edgar/` (la SEC publica archivos masivos diarios `submissions.zip` y `companyfacts.zip`) y use `EDGAR_SOURCE=store`.
- [ ] Enmiendas (10-K/A, 10-Q/A): procese también esos formularios y marque la versión vigente en el warehouse.
- [ ] Años fiscales no calendario: `fiscal_year` es el año de la fecha de cierre; documente la convención para emisores con cierre en junio o septiembre.
- [ ] Retención: los filings son públicos, pero los estados de prestatarios locales son confidenciales; aplique retención y acceso por prefijo.
- [ ] Alertas: fallas del lote (DLQ en AWS, historial de ejecuciones en GCP y Azure), controles contables en REVISAR y `security_alerts`.
- [ ] Compuerta de CI con el golden set (`docs/despliegue-ci.md`).

## Fase 4. Operación

| Señal | Acción |
| --- | --- |
| `metricas_basicas` en REVISAR | El emisor usa conceptos no mapeados: agréguelos a `METRICS` |
| `seccion_mdna` o `seccion_risk_factors` en REVISAR | Encabezados atípicos: revise el documento y ajuste `_HEAD` en `sections.py` |
| Muchas afirmaciones de MD&A descartadas | El modelo parafrasea cifras: refuerce `mdna.md` o use un modelo más capaz |
| Riesgos "nuevos" que solo cambiaron de redacción | Baje el umbral de `diff_risks` (0.72) o normalice títulos |
| Campos anulados en estados locales | OCR deficiente: active `AGENT_OCR` o pida el PDF original |

## Acceso de usuarios (Entra ID)

Las personas entran con su cuenta de Microsoft Entra ID en las tres nubes y se autorizan por grupo de seguridad. La federación se configura una vez por organización (docs/identidad.md); en este caso solo se indica qué grupos pueden usar el agente:

| Nube | Configuración del caso |
| --- | --- |
| AWS | Asigne la política `filings-extraction-<env>-invoke` (salida `invoke_policy_name`) al conjunto de permisos del grupo en `platform/infra/terraform/identity/aws-identity-center`. Para descargar salidas: `invoker_read_prefixes = ["<prefijo-de-salidas>/"]`. |
| Google Cloud | `invoker_members = ["principalSet://iam.googleapis.com/locations/global/workforcePools/<pool>/group/<id-grupo-entra>"]` e `invoker_read_prefixes = ["<prefijo-de-salidas>/"]`. |
| Azure | `invoker_group_object_ids = ["<id-grupo-entra>"]` e `invoker_read_prefixes = ["<prefijo-de-salidas>/"]` (Bicep: `invokerGroupObjectIds`, `invokerReadPrefixes`). |

Este caso tiene tareas programadas que invocan el runtime con SigV4, así que en AWS solo admite la ruta A (Terraform y CDK impiden activar el autorizador JWT).

## Runbook

| Síntoma | Causa | Solución |
| --- | --- | --- |
| `Configure SEC_USER_AGENT` | Variable ausente | Defina empresa y correo |
| HTTP 403 desde sec.gov | User-Agent genérico o exceso de solicitudes | Use un User-Agent real; reduzca la frecuencia |
| `No se encontró 10-K ... año` | El año pedido no existe o el emisor reporta 20-F | Revise `form` y la fecha de cierre |
| `Ticker no encontrado en EDGAR` | Emisor no registrado en la SEC | Use `extract_statements` con su PDF |
| Lote con `errors` | Un emisor falló; el resto continúa | Revise el mensaje en la salida del trabajo |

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
- **Bicep:** `az group delete -n <grupo>` (por ejemplo `rg-filings-extraction-dev`). El Key Vault y la cuenta de Foundry quedan en eliminación temporal; si va a desplegar de nuevo en el mismo grupo, púrguelos con `az keyvault purge --name <kv>` y `az cognitiveservices account purge -g <grupo> -l <región> -n <cuenta>`.

Requisitos de las herramientas (Terraform, CDK, Docker con ARM64): ver «Requisitos previos» en el [README raíz](../../README.md#requisitos-previos).
