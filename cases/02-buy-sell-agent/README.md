# Caso 2: Buy vs. Sell Side Agent

Agente de research de renta variable con dos perfiles sobre el mismo núcleo:

- **buy** (gestoras, fondos, mesas propias): ante cada comunicado de resultados extrae los KPIs con citas, calcula sorpresas contra consenso en código y evalúa la tesis registrada del emisor (confirma, debilita o invalida). Los pilares cuantitativos los decide el código, no el modelo.
- **sell** (bancos de inversión, casas y puestos de bolsa): redacta el borrador de la nota de resultados con disclaimers obligatorios, verifica la lista restringida y bloquea la publicación si falta algo. Siempre requiere aprobación del supervisor de research y de cumplimiento.

Ningún perfil ejecuta operaciones ni emite recomendaciones a clientes.

## Qué hay en esta carpeta

| Ruta | Contenido |
| --- | --- |
| `src/buysell_agent/schemas.py` | KPIs con citas, guía, sorpresas, tesis y pilares, thesis check, nota, cumplimiento |
| `src/buysell_agent/analytics.py` | Sorpresas contra consenso y evaluación de pilares cuantitativos (deterministas) |
| `src/buysell_agent/edgar.py` | Cliente SEC EDGAR: 8-K Item 2.02 y Exhibit 99.1 (con User-Agent y límite de tasa) |
| `src/buysell_agent/compliance.py` | Barrera de información (`BarrierStore`), lista restringida, disclaimers |
| `src/buysell_agent/pipeline.py` | Extracción, sorpresas, thesis check o nota, verificación |
| `src/buysell_agent/app.py` | Herramientas, acciones `analyze_release` y `scan_coverage`, instrucciones |
| `src/buysell_agent/jobs.py` | Entrada para trabajos programados |
| `scheduler/aws_lambda_scan.py` | Lambda que dispara el escaneo en AgentCore |
| `prompts/` | Extracción de KPIs, thesis check, nota de resultados, chat |
| `infra/terraform/*/scheduler.tf` | Programación: EventBridge Scheduler + Lambda, Cloud Scheduler, Container Apps Job |

## Datos que el agente espera en el almacenamiento

```
coverage/universe.csv               ticker,issuer,profile,source,next_period
consensus/<TICKER>/<Q3_FY2026>.json {"revenue": 1210, "eps_diluted": 1.35, "operating_income": 190}
theses/<TICKER>.json                tesis vigente (perfil buy); ver sample_data/theses/ACME.json
releases/<TICKER>/...               comunicados de emisores sin EDGAR (pdf o txt)
compliance/restricted_list.csv      ticker
```
El consenso se carga desde su proveedor licenciado (LSEG, FactSet, S&P Capital IQ, Bloomberg) con un proceso diario. Confirme que el contrato permite el uso por agentes de IA.

## Fase 0. Preparación

```bash
cd cases/02-buy-sell-agent
python -m venv .venv && source .venv/bin/activate
pip install -e "../../platform/agentkit[dev]" -e .
make test     # 7 pruebas sin credenciales
make eval     # golden set replay
```
1. Defina el perfil (`AGENT_PROFILE=buy` o `sell`) y un universo inicial de 10 a 20 emisores en `coverage/universe.csv`.
2. Revise con cumplimiento: reglas de research (FINRA 2241 en EE. UU., MiFID II en Europa, normativa del mercado de valores local), disclaimers obligatorios (`REQUIRED_DISCLAIMERS` en `compliance.py`) y prefijos prohibidos por perfil (`FORBIDDEN_PREFIXES`).
3. Perfil buy: registre la tesis de cada emisor en `theses/<TICKER>.json` con pilares medibles (métrica, operador y umbral) y criterios de salida.
4. Golden set: 2 trimestres de notas o thesis checks reales en `evals/golden_set.jsonl`.

## Fase 1. MVP por nube

Los pasos de consola para habilitar modelos, el despliegue base y la observabilidad son iguales al caso 1 (ver `cases/01-investment-memo/README.md`, Fase 1). Diferencias de este caso:

### AWS
```bash
cd infra/terraform/aws && cp terraform.tfvars.example terraform.tfvars   # modelos, extra_env con AGENT_PROFILE y SEC_USER_AGENT
terraform init && terraform apply -target=module.base
export ECR_URL=$(terraform output -raw ecr_repository_url)
cd ../../.. && make build-aws push-aws TAG=v1 package-scheduler-aws
cd infra/terraform/aws && terraform apply -var image_tag=v1
BUCKET=$(terraform output -raw bucket_name)
aws s3 cp ../../../sample_data s3://$BUCKET/ --recursive
aws bedrock-agentcore invoke-agent-runtime --agent-runtime-arn $(terraform output -raw agent_runtime_arn) \
  --runtime-session-id $(uuidgen)$(uuidgen | cut -c1-8) --cli-binary-format raw-in-base64-out \
  --payload '{"action":"analyze_release","ticker":"ACME","period":"Q3 FY2026"}' salida.json && cat salida.json
```
El escaneo queda programado cada 30 minutos en días hábiles (variable `scan_schedule`). Para pausarlo: consola de EventBridge > Scheduler > Schedules > Disable.

### Google Cloud
```bash
make package-gcp
cd infra/terraform/gcp && cp terraform.tfvars.example terraform.tfvars && terraform init && terraform apply
gcloud storage cp -r ../../../sample_data/* gs://$(terraform output -raw bucket_name)/
```
Pruebe en Agent Platform > Agent Engine > buy-sell-agent > Playground: "Analiza el comunicado de ACME del Q3 FY2026". Cloud Scheduler > `buy-sell-agent-dev-scan` permite forzar una ejecución con "Force run".

### Azure
```bash
cd infra/terraform/azure && cp terraform.tfvars.example terraform.tfvars && terraform init
terraform apply -target=module.base -target=azurerm_container_registry.acr
export ACR_NAME=$(terraform output -raw acr_login_server | cut -d. -f1)
cd ../../.. && make build-azure push-azure TAG=v1
cd infra/terraform/azure && terraform apply -var image_tag=v1
cd ../../.. && python scripts/register_hosted_agent.py --endpoint $(terraform -chdir=infra/terraform/azure output -raw foundry_project_endpoint) \
  --image $ACR_NAME.azurecr.io/buy-sell-agent:v1 --model principal --fast-model rapido \
  --storage-url $(terraform -chdir=infra/terraform/azure output -raw storage_account_url) \
  --extra-env AGENT_PROFILE=buy --extra-env "SEC_USER_AGENT=Empresa contacto@empresa.com"
```
El Container Apps Job `job-buysell-scan-dev` ejecuta el escaneo; en el portal: Container Apps Jobs > Run now para probar.

Alternativas nativas: `infra/cdk` (incluye Lambda y regla programada si existe `build/scheduler`) e `infra/bicep` (incluye entorno y job de Container Apps).

**Criterio de salida del MVP**: `make eval-live` con su golden set: KPIs y guía 100 %, veredicto o bloqueo 100 %, verificación de afirmaciones al menos 90 %.

## Fase 2. Piloto (una temporada de resultados)

1. Active el escaneo para toda la cobertura y deje que el agente produzca un análisis por cada comunicado.
2. Perfil buy: el PM califica cada thesis check como accionable o no; ajuste pilares y umbrales de las tesis.
3. Perfil sell: el flujo de aprobación pasa por analista, supervisor de research y cumplimiento. Integre `aprobacion.json` con su herramienta de workflow (Step Functions con tarea de espera, Workflows con callback, Power Automate).
4. Mida minutos de publicación a borrador, ediciones del analista y alertas accionables.

## Fase 3. Producción

- [ ] Barrera de información en dos capas: `BarrierStore` en código y políticas de almacenamiento por prefijo (bucket policy con `aws:PrincipalTag`, IAM Conditions en Cloud Storage, contenedores separados en Azure). Pruebe intentos de cruce con ambos perfiles.
- [ ] Un despliegue por perfil (`AGENT_PROFILE`) con identidades distintas; el perfil sell nunca comparte identidad con banca de inversión.
- [ ] Archivo WORM de borradores, versiones aprobadas y fuentes: S3 Object Lock, retención de buckets en Cloud Storage o almacenamiento inmutable en Azure.
- [ ] Alertas de latencia: el análisis debe estar listo minutos después de la publicación.
- [ ] Lista restringida actualizada automáticamente desde el sistema de cumplimiento.
- [ ] Compuerta de CI con el golden set y despliegue por ambientes (`docs/despliegue-ci.md`).

## Fase 4. Operación

| Señal | Acción |
| --- | --- |
| Pilares cuantitativos con `sin_datos` frecuentes | El comunicado no reporta la métrica: ajuste la tesis o agregue fuente |
| Notas bloqueadas por disclaimers | Revise el prompt `research_note.md` o los disclaimers vigentes |
| Errores 429 de EDGAR en `scan_coverage` | Aumente `min_interval` del cliente o reduzca la frecuencia |
| Nuevos emisores sin EDGAR | Cargue comunicados en `releases/<TICKER>/` y marque `source=storage` |

## Acceso de usuarios (Entra ID)

Las personas entran con su cuenta de Microsoft Entra ID en las tres nubes y se autorizan por grupo de seguridad. La federación se configura una vez por organización (docs/identidad.md); en este caso solo se indica qué grupos pueden usar el agente:

| Nube | Configuración del caso |
| --- | --- |
| AWS | Asigne la política `buy-sell-agent-<env>-invoke` (salida `invoke_policy_name`) al conjunto de permisos del grupo en `platform/infra/terraform/identity/aws-identity-center`. Para descargar salidas: `invoker_read_prefixes = ["<prefijo-de-salidas>/"]`. |
| Google Cloud | `invoker_members = ["principalSet://iam.googleapis.com/locations/global/workforcePools/<pool>/group/<id-grupo-entra>"]` e `invoker_read_prefixes = ["<prefijo-de-salidas>/"]`. |
| Azure | `invoker_group_object_ids = ["<id-grupo-entra>"]` e `invoker_read_prefixes = ["<prefijo-de-salidas>/"]` (Bicep: `invokerGroupObjectIds`, `invokerReadPrefixes`). |

En AWS use la ruta A: el escaneo periódico invoca el runtime con SigV4, y el autorizador JWT de AgentCore (ruta B) lo desactivaría. `access.tf` lo impide con una precondición.

## Runbook

| Síntoma | Causa | Solución |
| --- | --- | --- |
| `No hay tesis registrada` | Perfil buy sin `theses/<TICKER>.json` | Registrar la tesis |
| `Configure SEC_USER_AGENT` | Variable ausente | Definirla con empresa y correo |
| `InformationBarrierError` | Intento de leer un prefijo prohibido | Esperado: revise quién lo pidió |
| `Ticker no encontrado en EDGAR` | Emisor no registrado en la SEC | Usar `releases/` en el almacenamiento |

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
- **Bicep:** `az group delete -n <grupo>` (por ejemplo `rg-buy-sell-agent-dev`). El Key Vault y la cuenta de Foundry quedan en eliminación temporal; si va a desplegar de nuevo en el mismo grupo, púrguelos con `az keyvault purge --name <kv>` y `az cognitiveservices account purge -g <grupo> -l <región> -n <cuenta>`.

Requisitos de las herramientas (Terraform, CDK, Docker con ARM64): ver «Requisitos previos» en el [README raíz](../../README.md#requisitos-previos).
