# Caso 8: Staff Training Assistant

Capacitación del personal a partir de los procedimientos internos vigentes: centros de contacto, sucursales bancarias, hoteles, clínicas, plantas y equipos de campo.

- **Curso desde los documentos**: el modelo propone módulos, objetivos observables, puntos clave y preguntas de opción múltiple. Cada punto clave y cada pregunta lleva cita literal; el código descarta lo que no cita bien, las preguntas con opciones repetidas o "todas las anteriores" y los puntos con cifras sin respaldo.
- **Revisión humana obligatoria**: el curso nace como borrador con un manual Word que incluye el banco de preguntas y lo descartado. Solo el dueño del contenido lo publica (`publish_course`, que en el chat requiere aprobación).
- **Práctica con repetición espaciada (Leitner)**: cada colaborador recibe primero lo que tiene vencido; acertar sube de caja (1, 3, 7, 14, 30 días), fallar vuelve a la caja 1. La calificación es código, no modelo.
- **Certificación** con puntaje mínimo y dominio del 80 % del banco.
- **Tutor** que responde dudas solo con los procedimientos y escala al supervisor lo que no está documentado.
- **xAPI** por cada respuesta y resultado, para el LRS del LMS (Moodle, Cornerstone, Docebo, SuccessFactors Learning).

## Qué hay en esta carpeta

| Ruta | Contenido |
| --- | --- |
| `src/training_agent/pipeline.py` | `build_course` (esquema, módulos, control de calidad) y `tutor` |
| `src/training_agent/learning.py` | Validación de preguntas, Leitner, calificación, certificación, objetivos débiles, xAPI |
| `src/training_agent/render.py` | Manual para el revisor y reporte de avance con fórmulas |
| `src/training_agent/app.py` | Acciones `build_course`, `publish_course`, `start_quiz`, `submit_answers`, `report`; herramientas del chat |
| `prompts/` | `outline`, `module`, `tutor`, `chat` |
| `sample_data/` | Procedimiento de reclamos de tarjetas y política de seguridad para agentes (ficticios) |
| `infra/terraform/*/jobs.tf` | Reporte semanal de avance |

## Almacenamiento

```
training/sources/<curso>/                 procedimientos vigentes (pdf, txt, md)
training/courses/<curso>/                 course.json (borrador | publicado), manual.docx, aprobacion.json
training/learners/<colaborador>/<curso>   progreso
training/xapi/<fecha>/                    sentencias xAPI pendientes de enviar al LRS
training/reports/<curso>/<fecha>.xlsx     avance por colaborador y por objetivo
```

## Fase 0. Preparación (1 semana)

```bash
cd cases/08-training-assistant
python -m venv .venv && source .venv/bin/activate
pip install -e "../../platform/agentkit[dev]" -e .
make test     # 6 pruebas: control de calidad, borrador vs. publicado, Leitner, certificación, tutor
make eval
```

1. Elija un curso piloto con impacto medible (por ejemplo, reclamos o prevención de fraude) y reúna solo la versión vigente y aprobada de cada procedimiento.
2. Defina con el área dueña: audiencia, puntaje mínimo (`pass_score`, 80 % por defecto), quién aprueba y cada cuánto se revisa.
3. Golden set: 30 dudas frecuentes del personal con su respuesta correcta y 10 preguntas fuera de alcance.

## Fase 1. MVP por nube (2 semanas)

Los pasos de consola para habilitar modelos, credenciales y trazas son los del caso 1 (`cases/01-investment-memo/README.md`, Fase 1).

### AWS
```bash
cd infra/terraform/aws && cp terraform.tfvars.example terraform.tfvars && terraform init && terraform apply -target=module.base
export ECR_URL=$(terraform output -raw ecr_repository_url)
cd ../../.. && make build-aws push-aws TAG=v1 && make package-scheduler-aws
cd infra/terraform/aws && terraform apply -var image_tag=v1
BUCKET=$(terraform output -raw bucket_name); ARN=$(terraform output -raw agent_runtime_arn)
aws s3 cp ../../../sample_data/training s3://$BUCKET/training --recursive
inv() { aws bedrock-agentcore invoke-agent-runtime --agent-runtime-arn $ARN --runtime-session-id $(uuidgen)$(uuidgen | cut -c1-8) \
  --cli-binary-format raw-in-base64-out --payload "$1" out.json && cat out.json; }
inv '{"action":"build_course","course_id":"reclamos-tarjetas"}'
aws s3 cp s3://$BUCKET/training/courses/reclamos-tarjetas/manual.docx .     # revisión del dueño del contenido
inv '{"action":"publish_course","course_id":"reclamos-tarjetas","approver":"jefa.calidad"}'
inv '{"action":"chat","learner_id":"ag001","prompt":"Quiero practicar el curso reclamos-tarjetas"}'
```
Para que `learner_id` salga del usuario autenticado y no del payload, configure el autorizador JWT del runtime (`oidc_discovery_url` y `oidc_allowed_clients` en `terraform.tfvars`) y tome el identificador del token en `prepare_session`.

### Google Cloud
```bash
make package-gcp
cd infra/terraform/gcp && cp terraform.tfvars.example terraform.tfvars && terraform init && terraform apply
gcloud storage cp -r ../../../sample_data/training gs://$(terraform output -raw bucket_name)/
```
Agent Engine > training-assistant-dev > Playground. Cloud Scheduler > `training-dev-report` genera el reporte de cada lunes.

### Azure
```bash
cd infra/terraform/azure && cp terraform.tfvars.example terraform.tfvars && terraform init
terraform apply -target=module.base -target=azurerm_container_registry.acr
export ACR_NAME=$(terraform output -raw acr_login_server | cut -d. -f1)
cd ../../.. && make build-azure push-azure TAG=v1
cd infra/terraform/azure && terraform apply -var image_tag=v1
cd ../../.. && python scripts/register_hosted_agent.py --endpoint $(terraform -chdir=infra/terraform/azure output -raw foundry_project_endpoint) \
  --image $ACR_NAME.azurecr.io/training-assistant:v1 --model principal --fast-model rapido \
  --storage-url $(terraform -chdir=infra/terraform/azure output -raw storage_account_url) --extra-env LMS_HOMEPAGE=https://lms.miempresa.com
```
En Foundry, la herramienta `publish_course` queda marcada como que requiere aprobación. Container Apps Jobs > `job-training-report-dev` para el reporte.

**Criterio de salida del MVP**: cobertura de objetivos 100 %, preguntas aceptadas por el control de calidad al menos 70 %, el dueño del contenido acepta al menos el 90 % de las preguntas al revisar el manual, tutor con cita o escalamiento correcto 100 %.

## Fase 2. Piloto (6 semanas, un equipo)

1. Asigne el curso a un grupo de 20 a 50 personas; compare con un grupo de control que usa la capacitación actual.
2. Indicadores: tasa de certificación, tiempo hasta certificar, errores de procedimiento en monitoreo de calidad (caso 16), dudas escaladas al supervisor.
3. Las dudas escaladas por el tutor revelan vacíos del procedimiento: envíelas al dueño del contenido.

## Fase 3. Producción

- [ ] LMS: envíe `training/xapi/` al LRS con un trabajo programado (POST `/statements` con credenciales del LRS en el gestor de secretos) y asigne cursos desde el LMS.
- [ ] Identidad: SSO corporativo (autorizador JWT en AgentCore, IAP o Agent Engine con identidad del usuario, Entra ID en Foundry); `learner_id` desde el token.
- [ ] Ciclo de vida del contenido: al cambiar un procedimiento, regenere el curso (nueva versión), revise y publique; las preguntas antiguas se archivan.
- [ ] Canal: Teams o Slack (caso 10) para prácticas de 5 minutos diarias.
- [ ] Accesibilidad: lectura en voz alta y versión móvil en el canal elegido.

## Fase 4. Operación

| Señal | Acción |
| --- | --- |
| Muchas preguntas descartadas | Documentos poco estructurados o escaneados: mejore la fuente o active OCR |
| Objetivo con tasa de acierto baja en todos | Contenido confuso o procedimiento ambiguo: revise con el dueño |
| Dudas escaladas recurrentes | Vacío documental: actualice el procedimiento |
| Certificación muy rápida | Banco pequeño: aumente `questions_per_module` |

## Acceso de usuarios (Entra ID)

Las personas entran con su cuenta de Microsoft Entra ID en las tres nubes y se autorizan por grupo de seguridad. La federación se configura una vez por organización (docs/identidad.md); en este caso solo se indica qué grupos pueden usar el agente:

| Nube | Configuración del caso |
| --- | --- |
| AWS | Asigne la política `training-assistant-<env>-invoke` (salida `invoke_policy_name`) al conjunto de permisos del grupo en `platform/infra/terraform/identity/aws-identity-center`. Para descargar salidas: `invoker_read_prefixes = ["<prefijo-de-salidas>/"]`. |
| Google Cloud | `invoker_members = ["principalSet://iam.googleapis.com/locations/global/workforcePools/<pool>/group/<id-grupo-entra>"]` e `invoker_read_prefixes = ["<prefijo-de-salidas>/"]`. |
| Azure | `invoker_group_object_ids = ["<id-grupo-entra>"]` e `invoker_read_prefixes = ["<prefijo-de-salidas>/"]` (Bicep: `invokerGroupObjectIds`, `invokerReadPrefixes`). |

Este caso tiene tareas programadas que invocan el runtime con SigV4, así que en AWS solo admite la ruta A (Terraform y CDK impiden activar el autorizador JWT).

## Runbook

| Síntoma | Causa | Solución |
| --- | --- | --- |
| `El curso aún no está publicado` | Curso en borrador | Revisión y `publish_course` |
| `Sin documentos en training/sources/<curso>/` | Fuente no cargada | Cargue los procedimientos |
| `Sesión sin colaborador identificado` | Falta `learner_id` | Configure SSO o envíe el identificador en la sesión |
| Sentencias xAPI acumuladas | No hay envío al LRS | Active el trabajo de envío |
