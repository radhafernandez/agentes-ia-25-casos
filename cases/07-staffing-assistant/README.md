# Caso 7: AI Staffing Assistant

Planificación de personal para operaciones con turnos: centros de contacto y soporte TI, hoteles, clínicas, retail, seguridad, logística y servicios de campo.

Reparto de responsabilidades:
- **El optimizador decide** (OR-Tools CP-SAT): asigna personas a turnos cumpliendo habilidades, certificaciones, sedes, disponibilidad, horas semanales (el menor entre el contrato y la ley), descanso mínimo entre turnos y descanso semanal. Minimiza puestos sin cubrir, luego costo y, al reoptimizar, cambios sobre el horario ya publicado.
- **Un verificador independiente** revisa cualquier horario, incluido uno editado a mano.
- **El modelo de lenguaje interpreta** solicitudes del supervisor ("Luis estará de licencia el miércoles y jueves", "necesito dos de soporte en Santiago el sábado de 9 a 1") contra el catálogo real de personas, habilidades y sedes. El código valida la interpretación antes de usarla y rechaza lo que no existe.
- **Las brechas se explican** con su motivo (sin elegibles por habilidad, sede o disponibilidad, o elegibles ocupados por límites de horas y descanso).
- Todo horario queda **pendiente de aprobación** del supervisor, que decide con `scripts/supervisor.py` y su propia identidad de la nube (el agente no puede aprobar). Al aprobar, el horario se congela con su hash y las notificaciones se calculan contra el último horario aprobado; si se reoptimiza después, hace falta una aprobación nueva.

## Qué hay en esta carpeta

| Ruta | Contenido |
| --- | --- |
| `src/staffing_agent/optimizer.py` | Modelo CP-SAT, elegibilidad, explicación de brechas y verificador independiente |
| `src/staffing_agent/data.py` | Lectura de personal, disponibilidad, demanda y reglas desde el almacenamiento |
| `src/staffing_agent/app.py` | Acciones `plan_week`, `absence`, `request`; herramientas del chat; notificaciones; decisión del supervisor (fuera del agente) |
| `scripts/supervisor.py` | Pendientes, detalle y decisión del supervisor (aprobar o rechazar el horario) con su identidad |
| `infra/terraform/*/supervisor.tf` | Permiso del supervisor: leer horarios y escribir solo la decisión, el horario aprobado y sus notificaciones |
| `src/staffing_agent/render.py` | Excel: cuadrícula persona x día, asignaciones con totales, brechas y controles |
| `prompts/` | `parse_request` (solicitud a datos) y `chat` |
| `sample_data/` | 14 colaboradores, 3 sedes, 51 turnos de una semana, reglas de referencia |
| `infra/terraform/*/jobs.tf` | Planificación automática cada jueves para la semana siguiente |

## Datos de entrada

```
staffing/employees.csv        id,name,skills,certifications,locations,max_hours_week,hourly_cost,contract   (listas separadas por ;)
staffing/availability.csv     employee_id,date,available(si|no),from,to                                   (sin fila = disponible todo el día)
staffing/demand/<lunes>.csv   id,date,start,end,location,skill,headcount,certification                    (end < start = cruza medianoche)
staffing/rules.yaml           max_hours_week, min_rest_hours, max_days_week, shortage_penalty, change_penalty
```
Salidas en `staffing/schedules/<lunes>/`: `schedule.json`, `horario.xlsx`, `aprobacion.json`, `notificaciones.json` (vista previa). Al aprobar: `aprobado.json` y `notificaciones_aprobadas.json`.

## Fase 0. Preparación (1 a 2 semanas)

```bash
cd cases/07-staffing-assistant
python -m venv .venv && source .venv/bin/activate
pip install -e "../../platform/agentkit[dev]" -e .
make test     # 10 pruebas: reglas, certificación, ausencias con pocos cambios, solicitudes, verificador, aprobación del supervisor con identidad
make eval     # plan semanal con brechas esperadas y 3 solicitudes
```

1. **Reglas laborales con RR. HH. y asesoría legal**. Los valores de `rules.yaml` son de referencia (en República Dominicana, jornada semanal de 44 horas y descanso semanal de 36 horas continuas según el Código de Trabajo). Agregue lo propio: convenios colectivos, horas extra permitidas, restricciones para menores o embarazadas, nocturnidad.
2. **Exportación de datos** desde el sistema de RR. HH. o WFM (SAP SuccessFactors, Workday, Odoo, Kronos/UKG o una hoja de cálculo): personal con habilidades y certificaciones vigentes, disponibilidad y vacaciones aprobadas.
3. **Demanda**: a partir del pronóstico de volumen (llamadas, ocupación hotelera, citas) convierta a turnos con `headcount`. Si ya tiene un modelo de Erlang C o similar, su salida alimenta directamente `demand/<lunes>.csv`.
4. **Golden set**: 4 a 8 semanas históricas con el horario aprobado y 30 a 50 solicitudes reales anonimizadas con su interpretación correcta.

## Fase 1. MVP por nube (2 semanas)

Los pasos de consola para habilitar modelos, credenciales y trazas son los del caso 1 (`cases/01-investment-memo/README.md`, Fase 1).

### AWS
```bash
cd infra/terraform/aws && cp terraform.tfvars.example terraform.tfvars && terraform init && terraform apply -target=module.base
export ECR_URL=$(terraform output -raw ecr_repository_url)
cd ../../.. && make build-aws push-aws TAG=v1 && make package-scheduler-aws
cd infra/terraform/aws && terraform apply -var image_tag=v1
BUCKET=$(terraform output -raw bucket_name); ARN=$(terraform output -raw agent_runtime_arn)
aws s3 cp ../../../sample_data/staffing s3://$BUCKET/staffing --recursive
aws bedrock-agentcore invoke-agent-runtime --agent-runtime-arn $ARN --runtime-session-id $(uuidgen)$(uuidgen | cut -c1-8) \
  --cli-binary-format raw-in-base64-out --payload '{"action":"plan_week","week_start":"2026-12-07"}' r.json && cat r.json
aws bedrock-agentcore invoke-agent-runtime --agent-runtime-arn $ARN --runtime-session-id $(uuidgen)$(uuidgen | cut -c1-8) \
  --cli-binary-format raw-in-base64-out --payload '{"action":"request","week_start":"2026-12-07","text":"Luis Gómez estará de licencia el miércoles y el jueves"}' r2.json && cat r2.json
```
EventBridge > Scheduler > `staffing-dev-plan` corre cada jueves a las 2:00 p. m. (hora de Santo Domingo).

### Google Cloud
```bash
make package-gcp
cd infra/terraform/gcp && cp terraform.tfvars.example terraform.tfvars && terraform init && terraform apply
gcloud storage cp -r ../../../sample_data/staffing gs://$(terraform output -raw bucket_name)/
```
Agent Engine > staffing-assistant-dev > Playground: "Planifica la semana del 2026-12-07 y explícame las brechas". Cloud Scheduler > `staffing-dev-plan`.

### Azure
```bash
cd infra/terraform/azure && cp terraform.tfvars.example terraform.tfvars && terraform init
terraform apply -target=module.base -target=azurerm_container_registry.acr
export ACR_NAME=$(terraform output -raw acr_login_server | cut -d. -f1)
cd ../../.. && make build-azure push-azure TAG=v1
cd infra/terraform/azure && terraform apply -var image_tag=v1
cd ../../.. && python scripts/register_hosted_agent.py --endpoint $(terraform -chdir=infra/terraform/azure output -raw foundry_project_endpoint) \
  --image $ACR_NAME.azurecr.io/staffing-assistant:v1 --model principal --fast-model rapido \
  --storage-url $(terraform -chdir=infra/terraform/azure output -raw storage_account_url)
```
Container Apps Jobs > `job-staffing-plan-dev` > Run now. Alternativa Bicep en `infra/bicep/main.bicep`.

**Criterio de salida del MVP**: cero violaciones de reglas, cobertura igual o superior a la del horario manual en las semanas históricas, costo igual o menor, interpretación de solicitudes al menos 95 %.

## Fase 2. Piloto (4 a 6 semanas, una sede)

1. El supervisor recibe cada jueves el horario propuesto, lo revisa en `horario.xlsx`, pide ajustes por chat si hace falta y lo aprueba con su propia sesión (`aws sso login`, `gcloud auth login` o `az login`) y el permiso `supervisor_*`:
    ```bash
    export AGENT_CLOUD=aws AGENT_BUCKET=$(terraform -chdir=infra/terraform/aws output -raw bucket_name)
    # Google Cloud: AGENT_CLOUD=gcp AGENT_BUCKET=... GOOGLE_CLOUD_PROJECT=...   Azure: AGENT_CLOUD=azure AZURE_STORAGE_ACCOUNT_URL=... AGENT_CONTAINER=agent-data
    python scripts/supervisor.py pending
    python scripts/supervisor.py show --week 2026-12-07
    python scripts/supervisor.py approve --week 2026-12-07
    python scripts/supervisor.py reject --week 2026-12-07 --comment "falta cubrir Santiago el sábado"
    ```
    La decisión queda en `aprobacion.json` con la identidad real (`decided_by`) y no se reescribe. El chat (`get_schedule`) muestra si el horario vigente es el aprobado. Mida cuántas asignaciones cambia a mano y por qué; esos motivos se convierten en reglas (preferencias, parejas que no deben coincidir, rotación de fines de semana).
2. Las ausencias del día se registran por chat (`submit_request`) y la reoptimización propone el mínimo de cambios.
3. Mida: horas de planificación ahorradas, cobertura, horas extra, cambios de última hora, satisfacción del personal (rotación justa de turnos nocturnos y fines de semana).

## Fase 3. Producción

- [ ] Integración con el sistema de RR. HH./WFM: lectura diaria de personal y ausencias aprobadas; escritura del horario aprobado.
- [ ] Notificaciones al personal tras la aprobación (correo, SMS o WhatsApp Business con su proveedor) a partir de `notificaciones_aprobadas.json` (solo existe tras la aprobación; verifique que `aprobado.json` coincide con el horario vigente).
- [ ] Equidad: agregue al objetivo la dispersión de turnos nocturnos y de fin de semana por persona y reporte el indicador mensual.
- [ ] Privacidad: los costos por hora y los motivos de ausencia solo para supervisores; el chat para colaboradores expone solo su propio horario.
- [ ] Varias semanas y sedes: ejecute por sede o región para mantener el tiempo de solución bajo 30 segundos.
- [ ] Compuerta de CI con el golden set.

## Fase 4. Operación

| Señal | Acción |
| --- | --- |
| Brechas "sin elegibles" recurrentes | Falta de habilidades o certificaciones: plan de capacitación o contratación |
| Brechas "elegibles ocupados" | Capacidad insuficiente: horas extra autorizadas, personal parcial o redistribución entre sedes |
| `solver: factible` en lugar de `optimo` | Aumente el tiempo límite o divida por sede |
| Solicitudes `rechazada` | El supervisor usó una sede o habilidad fuera del catálogo: actualice el catálogo o la solicitud |

## Acceso de usuarios (Entra ID)

Las personas entran con su cuenta de Microsoft Entra ID en las tres nubes y se autorizan por grupo de seguridad. La federación se configura una vez por organización (docs/identidad.md); en este caso solo se indica qué grupos pueden usar el agente:

| Nube | Configuración del caso |
| --- | --- |
| AWS | Asigne la política `staffing-assistant-<env>-invoke` (salida `invoke_policy_name`) al conjunto de permisos del grupo en `platform/infra/terraform/identity/aws-identity-center`. Para descargar salidas: `invoker_read_prefixes = ["<prefijo-de-salidas>/"]`. |
| Google Cloud | `invoker_members = ["principalSet://iam.googleapis.com/locations/global/workforcePools/<pool>/group/<id-grupo-entra>"]` e `invoker_read_prefixes = ["<prefijo-de-salidas>/"]`. |
| Azure | `invoker_group_object_ids = ["<id-grupo-entra>"]` e `invoker_read_prefixes = ["<prefijo-de-salidas>/"]` (Bicep: `invokerGroupObjectIds`, `invokerReadPrefixes`). |

Este caso tiene tareas programadas que invocan el runtime con SigV4, así que en AWS solo admite la ruta A (Terraform y CDK impiden activar el autorizador JWT).

Supervisores (aprueban o rechazan el horario con `scripts/supervisor.py`): AWS `supervisor_policy_name`; Google Cloud `supervisor_members`; Azure `supervisor_group_object_ids` (Bicep: `supervisorGroupObjectIds`). En Google Cloud no repita `staffing/schedules/` en `invoker_read_prefixes` de ese grupo (la carpeta administrada ya existe).

## Runbook

| Síntoma | Causa | Solución |
| --- | --- | --- |
| `week_start debe ser un lunes` | Fecha que no es lunes | Use el lunes de la semana o `next` |
| `employee_id inexistente` | Persona no está en `employees.csv` | Actualice la exportación de RR. HH. |
| Falta `staffing/demand/<lunes>.csv` | Demanda no cargada | Genere la demanda de la semana |
| `el modelo no encontró solución` | Datos inconsistentes (turnos de más de 24 h, horas negativas) | Revise la demanda y la disponibilidad |
| `La solicitud ya fue decidida` | Segunda decisión sobre la misma propuesta | Es intencional; una reoptimización genera una propuesta nueva |
| `approved_is_current: false` | Se reoptimizó después de aprobar | El supervisor aprueba la propuesta nueva antes de enviar notificaciones |
| `AccessDenied` en `supervisor.py` | Falta el permiso del supervisor | Asigne `supervisor_policy_name`, `supervisor_members` o `supervisor_group_object_ids` |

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
- **Bicep:** `az group delete -n <grupo>` (por ejemplo `rg-staffing-assistant-dev`). El Key Vault y la cuenta de Foundry quedan en eliminación temporal; si va a desplegar de nuevo en el mismo grupo, púrguelos con `az keyvault purge --name <kv>` y `az cognitiveservices account purge -g <grupo> -l <región> -n <cuenta>`.

Requisitos de las herramientas (Terraform, CDK, Docker con ARM64): ver «Requisitos previos» en el [README raíz](../../README.md#requisitos-previos).
