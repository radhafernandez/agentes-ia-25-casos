# Caso 9: Infosec Agent

Asistente para el centro de operaciones de seguridad (SOC) de bancos, aseguradoras, telcos, gobierno y empresas con presencia en varias nubes:

- **Ingesta nativa de las tres nubes y del firewall**: GuardDuty (EventBridge, Firehose y S3), Security Command Center (notificación, Pub/Sub y suscripción a Cloud Storage), Defender for Cloud (exportación continua a Log Analytics, tabla `SecurityAlert`) y FortiGate (JSON). Un adaptador por fuente lleva todo a un formato común.
- **Correlación y puntaje en código**: agrupa por entidad (instancia, VM, usuario, IP) en ventanas de 24 horas, mapea tácticas MITRE ATT&CK por reglas configurables, cruza con la lista de IOC y con el inventario de activos (criticidad y exposición). Severidad y puntaje con motivos explícitos.
- **Análisis con runbooks**: para incidentes media o superior, el modelo resume, plantea hipótesis y propone pasos tomados de los runbooks del SOC, con cita verificada. Las acciones de contención (aislar, deshabilitar, bloquear, rotar) solo pueden apuntar a entidades del incidente y **nunca se ejecutan**: quedan para aprobación del líder del SOC.
- **Defensa ante inyección**: los campos de las alertas (títulos, dominios, nombres) pueden venir del atacante; se envían como datos no confiables y se marcan si contienen instrucciones.
- **Vulnerabilidades por explotación real**: prioridad P1 a P4 con KEV de CISA, EPSS de FIRST, exposición a internet y criticidad del activo, no solo CVSS; SLA por prioridad.

## Qué hay en esta carpeta

| Ruta | Contenido |
| --- | --- |
| `src/infosec_agent/normalize.py` | Adaptadores GuardDuty, SCC, Defender y FortiGate |
| `src/infosec_agent/correlate.py` | Correlación, IOC, ATT&CK, puntaje y prioridad de vulnerabilidades |
| `src/infosec_agent/pipeline.py` | Lectura de registros (JSONL, arreglos y JSON concatenado de Firehose) y análisis con validación de citas y acciones |
| `src/infosec_agent/app.py` | Acciones `triage`, `vulns`, `refresh_feeds`; lectura de Log Analytics en Azure; herramientas del chat |
| `src/infosec_agent/render.py` | Reporte de incidente (Word) y tablero de triage y vulnerabilidades (Excel) |
| `scripts/soc_lead.py` | Pendientes, detalle y decisión del líder del SOC (aprobar o rechazar la contención) con su identidad |
| `infra/terraform/*/soc_lead.tf` | Permiso del líder del SOC: leer incidentes y escribir solo la decisión |
| `prompts/` | `incident`, `chat` |
| `sample_data/` | Un día de hallazgos de las cuatro fuentes, inventario, IOC, reglas ATT&CK, tres runbooks, escaneo y fuentes KEV/EPSS |
| `infra/terraform/*/ingest.tf` | Canalización de hallazgos nativos de cada nube hacia el almacenamiento del caso |
| `infra/terraform/*/jobs.tf` | Triage cada hora y vulnerabilidades diarias |

## Almacenamiento y configuración

```
security/alerts/raw/<fuente>/      hallazgos crudos (los escribe la infraestructura de ingesta)
security/config/assets.csv         entity,owner,criticality,internet_facing
security/config/iocs.csv           indicator,type,source,confidence
security/config/mitre.yaml         reglas: patrón (regex) -> táctica
security/runbooks/*.md             procedimientos del SOC
security/vulns/inbox/*.csv         cve,asset,cvss (exportación de Tenable, Qualys, Rapid7, Inspector, Defender)
security/incidents/<id>/           incident.json, analisis.json, reporte.docx, aprobacion.json
security/reports/<fecha>/          triage.xlsx, vulnerabilidades.xlsx
```

## Fase 0. Preparación (1 a 2 semanas)

```bash
cd cases/09-infosec-agent
python -m venv .venv && source .venv/bin/activate
pip install -e "../../platform/agentkit[dev]" -e .
make test     # 8 pruebas: correlación, acciones válidas, inyección, adaptadores, prioridad, decisión del líder con identidad
make eval
```

1. **Inventario de activos** con dueño, criticidad y exposición (desde el CMDB o etiquetas de nube). Sin inventario, el puntaje pierde su señal más importante.
2. **Runbooks** del SOC en Markdown, uno por tipo de incidente, con pasos numerados. Son la única fuente de los pasos recomendados.
3. **IOC**: lista propia o de su proveedor de inteligencia (ISAC del sector, CSIRT nacional, MISP), actualizada a diario.
4. **Reglas ATT&CK**: amplíe `mitre.yaml` con los tipos de hallazgo que más ve.
5. **Golden set**: 2 a 4 semanas de alertas anonimizadas con la clasificación final del SOC.
6. **Gobierno**: defina quién aprueba cada tipo de acción y el tiempo de respuesta esperado por severidad.

## Fase 1. MVP por nube (2 a 3 semanas)

Los pasos de consola para habilitar modelos, credenciales y trazas son los del caso 1 (`cases/01-investment-memo/README.md`, Fase 1).

### AWS
1. Consola de GuardDuty: confirme que está habilitado en la cuenta y región (o use `enable_guardduty = true`). En organizaciones, use la cuenta de seguridad delegada y despliegue el caso allí.
2. Despliegue:
```bash
cd infra/terraform/aws && cp terraform.tfvars.example terraform.tfvars && terraform init && terraform apply -target=module.base
export ECR_URL=$(terraform output -raw ecr_repository_url)
cd ../../.. && make build-aws push-aws TAG=v1 && make package-scheduler-aws
cd infra/terraform/aws && terraform apply -var image_tag=v1      # Firehose, regla de EventBridge, runtime, trabajos
BUCKET=$(terraform output -raw bucket_name)
aws s3 cp ../../../sample_data/security s3://$BUCKET/security --recursive --exclude "alerts/*"   # configuración y runbooks
aws guardduty create-sample-findings --detector-id $(aws guardduty list-detectors --query 'DetectorIds[0]' --output text) \
  --finding-types "Backdoor:EC2/C&CActivity.B" "CryptoCurrency:EC2/BitcoinTool.B!DNS"
```
3. Tras 5 minutos (búfer de Firehose) verá archivos en `security/alerts/raw/guardduty/`. Ejecute el triage:
```bash
aws bedrock-agentcore invoke-agent-runtime --agent-runtime-arn $(terraform output -raw agent_runtime_arn) \
  --runtime-session-id $(uuidgen)$(uuidgen | cut -c1-8) --cli-binary-format raw-in-base64-out --payload '{"action":"triage"}' t.json && cat t.json
```
Para alertas de Security Hub en lugar de GuardDuty, cambie el patrón de la regla a `source = ["aws.securityhub"]` y agregue un adaptador ASFF.

### Google Cloud
1. Consola de Security Command Center: active el nivel Standard o Premium a nivel de organización.
2. Quien despliega necesita `roles/securitycenter.notificationConfigEditor` en la organización.
```bash
make package-gcp
cd infra/terraform/gcp && cp terraform.tfvars.example terraform.tfvars    # agregue organization_id = "123456789"
terraform init && terraform apply
gcloud storage cp -r ../../../sample_data/security/config ../../../sample_data/security/runbooks gs://$(terraform output -raw bucket_name)/security/
```
Los hallazgos activos llegan a `security/alerts/raw/scc/` cada 5 minutos. Agent Engine > infosec-agent-dev > Playground: "Ejecuta triage y muéstrame los incidentes críticos".

### Azure
1. Portal > Microsoft Defender for Cloud > Environment settings: habilite los planes de Defender que correspondan (Servers, Storage, Key Vault, etc.).
2. Despliegue (crea la exportación continua de alertas al espacio de Log Analytics del caso y el rol de lectura):
```bash
cd infra/terraform/azure && cp terraform.tfvars.example terraform.tfvars && terraform init
terraform apply -target=module.base -target=azurerm_container_registry.acr
export ACR_NAME=$(terraform output -raw acr_login_server | cut -d. -f1)
cd ../../.. && make build-azure push-azure TAG=v1
cd infra/terraform/azure && terraform apply -var image_tag=v1
cd ../../.. && python scripts/register_hosted_agent.py --endpoint $(terraform -chdir=infra/terraform/azure output -raw foundry_project_endpoint) \
  --image $ACR_NAME.azurecr.io/infosec-agent:v1 --model principal --fast-model rapido \
  --storage-url $(terraform -chdir=infra/terraform/azure output -raw storage_account_url) \
  --extra-env LOG_ANALYTICS_WORKSPACE_ID=$(terraform -chdir=infra/terraform/azure output -raw log_analytics_workspace_guid)
```
3. Defender for Cloud > Security alerts > Sample alerts genera alertas de prueba. Si usa Microsoft Sentinel en otro espacio, apunte `LOG_ANALYTICS_WORKSPACE_ID` a ese espacio y asigne el rol Log Analytics Reader allí.

### FortiGate u otros firewalls
Envíe los registros de amenazas por syslog a su colector (Fluent Bit, Vector o el agente de su SIEM) en formato JSON y escríbalos en `security/alerts/raw/fortigate/`. Para otras marcas, agregue un adaptador en `normalize.py`.

### Decisión del líder del SOC (las tres nubes)

El agente propone la contención y nunca la ejecuta. El líder la aprueba o rechaza con su propia sesión (`aws sso login`, `gcloud auth login` o `az login`) y la política o el rol `soc_lead_*`:
```bash
export AGENT_CLOUD=aws AGENT_BUCKET=$(terraform -chdir=infra/terraform/aws output -raw bucket_name)
# Google Cloud: AGENT_CLOUD=gcp AGENT_BUCKET=... GOOGLE_CLOUD_PROJECT=...   Azure: AGENT_CLOUD=azure AZURE_STORAGE_ACCOUNT_URL=... AGENT_CONTAINER=agent-data
python scripts/soc_lead.py pending
python scripts/soc_lead.py show --incident INC-0123456789
python scripts/soc_lead.py approve --incident INC-0123456789 --comment "aislar solo WS-FIN-07"
python scripts/soc_lead.py reject --incident INC-0123456789 --comment "falso positivo: escaneo autorizado"
```
La decisión queda en `security/incidents/<id>/aprobacion.json` con la identidad real (`decided_by`) y no se puede reescribir. Si llegan alertas nuevas al incidente, el triage genera una solicitud nueva que se vuelve a decidir.

**Criterio de salida del MVP**: severidad igual a la del SOC en al menos 90 % de los incidentes del golden set, cero acciones fuera de las entidades del incidente, pasos citados al runbook en al menos 90 % de incidentes altos y críticos, tiempo de triage por incidente menor a 2 minutos.

## Fase 2. Piloto (4 a 6 semanas, en paralelo al SOC)

1. El agente corre cada hora; los analistas trabajan su flujo normal y comparan con el tablero del agente.
2. Registre falsos positivos y negativos: los ajustes van a `mitre.yaml`, al inventario y a los pesos de `correlate.py`.
3. Mida: MTTA (tiempo hasta reconocer), MTTR, alertas por analista, incidentes que el agente agrupó correctamente.
4. Vulnerabilidades: compare la lista P1 del agente con la del equipo de gestión de vulnerabilidades.

## Fase 3. Producción

- [ ] Ejecución de acciones aprobadas con SOAR (Step Functions, Workflows o Logic Apps): un evento de escritura en `security/incidents/*/aprobacion.json` con `decision = approved` dispara el playbook, que ejecuta solo las acciones listadas y registra el resultado; el agente nunca tiene permisos para ejecutar contención.
- [ ] Tickets en ServiceNow o Jira desde `open_ticket` aprobado.
- [ ] Notificación inmediata de incidentes críticos al canal de guardia.
- [ ] Retención: alertas y reportes según la política de evidencia (12 meses o lo que exija el regulador; en banca, revise los requisitos de ciberseguridad de la Superintendencia de Bancos).
- [ ] Separación de funciones: el despliegue del caso en la cuenta, proyecto o suscripción de seguridad, con acceso solo del SOC.
- [ ] Compuerta de CI con el golden set.

## Fase 4. Operación

| Señal | Acción |
| --- | --- |
| Muchos incidentes "media" sin acción | Ajuste reglas o eleve el umbral de análisis |
| Activo crítico sin dueño en motivos | Actualice el inventario |
| Pasos descartados por citas | Runbook desactualizado o el modelo parafrasea: revise el runbook |
| Acciones descartadas por objetivo | El modelo propone acciones fuera de la evidencia: revise `incident.md` |
| `vulns` sin EPSS | Sin salida a internet o API de FIRST caída: se usa la última copia |

## Acceso de usuarios (Entra ID)

Las personas entran con su cuenta de Microsoft Entra ID en las tres nubes y se autorizan por grupo de seguridad. La federación se configura una vez por organización (docs/identidad.md); en este caso solo se indica qué grupos pueden usar el agente:

| Nube | Configuración del caso |
| --- | --- |
| AWS | Asigne la política `infosec-agent-<env>-invoke` (salida `invoke_policy_name`) al conjunto de permisos del grupo en `platform/infra/terraform/identity/aws-identity-center`. Para descargar salidas: `invoker_read_prefixes = ["<prefijo-de-salidas>/"]`. |
| Google Cloud | `invoker_members = ["principalSet://iam.googleapis.com/locations/global/workforcePools/<pool>/group/<id-grupo-entra>"]` e `invoker_read_prefixes = ["<prefijo-de-salidas>/"]`. |
| Azure | `invoker_group_object_ids = ["<id-grupo-entra>"]` e `invoker_read_prefixes = ["<prefijo-de-salidas>/"]` (Bicep: `invokerGroupObjectIds`, `invokerReadPrefixes`). |

Este caso tiene tareas programadas que invocan el runtime con SigV4, así que en AWS solo admite la ruta A (Terraform y CDK impiden activar el autorizador JWT).

Líderes del SOC (deciden la contención con `scripts/soc_lead.py`): AWS `soc_lead_policy_name`; Google Cloud `soc_lead_members`; Azure `soc_lead_group_object_ids` (Bicep: `socLeadGroupObjectIds`).

## Runbook del agente

| Síntoma | Causa | Solución |
| --- | --- | --- |
| `new_alerts: 0` siempre | La ingesta no escribe | AWS: métricas de Firehose y regla de EventBridge; GCP: suscripción de Pub/Sub; Azure: exportación continua |
| Error de permisos en Pub/Sub a Cloud Storage | Falta rol o acceso a la clave CMEK | Revise `pubsub_writer` y `pubsub` en `ingest.tf` |
| `LogsQueryError` en Azure | Falta rol de lectura en el espacio | Asigne Log Analytics Reader a la identidad del agente |
| Incidentes duplicados tras redeploy | Se borró `security/state/processed.json` | Restaure el archivo o limpie incidentes del día |
| `La solicitud ya fue decidida` | Segunda decisión sobre la misma solicitud | Es intencional; espere la solicitud nueva del próximo triage |
| `AccessDenied` en `soc_lead.py` | Falta el permiso del líder | Asigne `soc_lead_policy_name`, `soc_lead_members` o `soc_lead_group_object_ids` |

## Costos

El agente cobra por uso: tokens del modelo, tiempo de ejecución del runtime y almacenamiento. Estos recursos del caso cobran aunque nadie use el agente:

| Nube | Recursos con costo aunque no haya uso |
| --- | --- |
| AWS | Llave de KMS del caso (cobro mensual por llave); Repositorio de ECR (almacenamiento de imágenes); GuardDuty, si activa `enable_guardduty` (cobra por eventos analizados mientras esté activo) |
| Google Cloud | Llave de Cloud KMS del caso (cobro mensual por versión de llave); Repositorio de Artifact Registry (almacenamiento) |
| Azure | Container Registry Standard (cobro diario mientras exista); Log Analytics y Application Insights (cobro por datos ingeridos) |

Antes de desplegar, calcule el costo en su región con la calculadora oficial de cada nube ([AWS](https://calculator.aws/), [Google Cloud](https://cloud.google.com/products/calculator), [Azure](https://azure.microsoft.com/pricing/calculator/)). Al terminar una prueba, elimine lo desplegado (sección Limpieza).

## Limpieza

Fuera de prod, los buckets, el repositorio de imágenes y las llaves se eliminan con el despliegue. En prod están protegidos a propósito: vacíe los buckets y quite la protección antes de eliminar.

- **Terraform:** desde `infra/terraform/<nube>`, `terraform destroy` con el mismo `terraform.tfvars` que usó para desplegar.
- **CDK:** desde `infra/cdk`, `cdk destroy` con los mismos parámetros `-c` que usó en `cdk deploy`.
- **Bicep:** `az group delete -n <grupo>` (por ejemplo `rg-infosec-agent-dev`). El Key Vault y la cuenta de Foundry quedan en eliminación temporal; si va a desplegar de nuevo en el mismo grupo, púrguelos con `az keyvault purge --name <kv>` y `az cognitiveservices account purge -g <grupo> -l <región> -n <cuenta>`.

Requisitos de las herramientas (Terraform, CDK, Docker con ARM64): ver «Requisitos previos» en el [README raíz](../../README.md#requisitos-previos).
