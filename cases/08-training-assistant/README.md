# Caso 8: Staff Training Assistant

Capacitación del personal a partir de los procedimientos internos vigentes: centros de contacto, sucursales bancarias, hoteles, clínicas, plantas y equipos de campo.

- **Curso desde los documentos**: el modelo propone módulos, objetivos observables, puntos clave y preguntas de opción múltiple. Cada punto clave y cada pregunta lleva cita literal; el código descarta lo que no cita bien, las preguntas con opciones repetidas o "todas las anteriores" y los puntos con cifras sin respaldo.
- **Revisión humana obligatoria**: el curso nace como borrador con un manual Word que incluye el banco de preguntas y lo descartado. Solo el dueño del contenido lo publica, con `scripts/owner.py` y su propia identidad de la nube: publicar no es herramienta del modelo ni acción del runtime, y el aprobador queda registrado sin ser un dato declarado.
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
| `src/training_agent/app.py` | Acciones `build_course`, `start_quiz`, `submit_answers`, `report`; herramientas del chat |
| `scripts/owner.py` | Estado y publicación del curso por el dueño del contenido, con su identidad (`agentkit.whoami`) |
| `infra/terraform/*/owner.tf` | Permiso del dueño del contenido: leer y escribir en `training/courses/` |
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
make test     # 8 pruebas: control de calidad, borrador vs. publicado, Leitner, certificación, tutor, publicación solo por el dueño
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
# El dueño publica con su sesión de IAM Identity Center (política owner_policy_name):
cd ../../.. && AGENT_CLOUD=aws AGENT_BUCKET=$BUCKET python scripts/owner.py publish --course reclamos-tarjetas && cd infra/terraform/aws
inv '{"action":"chat","learner_id":"ag001","prompt":"Quiero practicar el curso reclamos-tarjetas"}'
```
`learner_id` lo envía la integración que atiende al colaborador (LMS, Teams o portal), que lo toma de su propio inicio de sesión con Entra ID (por ejemplo, el `oid`). AgentCore no verifica ese dato: dé la política de invocación solo al rol de esa integración y al equipo de contenido, no a los colaboradores (ver Acceso de usuarios).

### Google Cloud
```bash
make package-gcp
cd infra/terraform/gcp && cp terraform.tfvars.example terraform.tfvars && terraform init && terraform apply
gcloud storage cp -r ../../../sample_data/training gs://$(terraform output -raw bucket_name)/
# build_course: Agent Engine > Playground no ejecuta acciones; córralo una vez con la cuenta de servicio del agente:
#   python -m agentkit.jobs training_agent build_course '{"course_id":"reclamos-tarjetas"}'  (AGENT_CLOUD=gcp, AGENT_BUCKET, GOOGLE_CLOUD_PROJECT)
# El dueño (owner_members) publica con su identidad federada:
cd ../../.. && AGENT_CLOUD=gcp AGENT_BUCKET=$(terraform -chdir=infra/terraform/gcp output -raw bucket_name) GOOGLE_CLOUD_PROJECT=<proyecto> \
  python scripts/owner.py publish --course reclamos-tarjetas
```
Agent Engine > training-assistant-dev > Playground ofrece el tutor con citas. La práctica personal (preguntas, calificación y progreso) la llama la integración del LMS con las acciones `start_quiz` y `submit_answers`, porque Agent Engine no entrega a las herramientas una identidad del colaborador verificada. Cloud Scheduler > `training-dev-report` genera el reporte de cada lunes.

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
El dueño (`owner_group_object_ids`) publica con `AGENT_CLOUD=azure AZURE_STORAGE_ACCOUNT_URL=... AGENT_CONTAINER=agent-data python scripts/owner.py publish --course reclamos-tarjetas` y su sesión de `az login`. En Foundry el chat ofrece el tutor; la práctica personal va por las acciones que llama la integración del LMS, como en Google Cloud. Container Apps Jobs > `job-training-report-dev` para el reporte.

**Criterio de salida del MVP**: cobertura de objetivos 100 %, preguntas aceptadas por el control de calidad al menos 70 %, el dueño del contenido acepta al menos el 90 % de las preguntas al revisar el manual, tutor con cita o escalamiento correcto 100 %.

## Fase 2. Piloto (6 semanas, un equipo)

1. Asigne el curso a un grupo de 20 a 50 personas; compare con un grupo de control que usa la capacitación actual.
2. Indicadores: tasa de certificación, tiempo hasta certificar, errores de procedimiento en monitoreo de calidad (caso 16), dudas escaladas al supervisor.
3. Las dudas escaladas por el tutor revelan vacíos del procedimiento: envíelas al dueño del contenido.

## Fase 3. Producción

- [ ] LMS: envíe `training/xapi/` al LRS con un trabajo programado (POST `/statements` con credenciales del LRS en el gestor de secretos) y asigne cursos desde el LMS.
- [ ] Identidad: la integración del LMS o de Teams autentica al colaborador con Entra ID y envía su `oid` como `learner_id`; solo esa integración y el equipo de contenido tienen permiso de invocar el runtime.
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

Quién recibe cada permiso:

| Audiencia | AWS | Google Cloud | Azure |
| --- | --- | --- | --- |
| Equipo de contenido (genera cursos y reportes) e integración del LMS | `invoke_policy_name` | `invoker_members` | `invoker_group_object_ids` |
| Dueño del contenido (publica) | `owner_policy_name` | `owner_members` | `owner_group_object_ids` (Bicep: `ownerGroupObjectIds`) |
| Colaboradores | Ninguno directo: practican desde el LMS o Teams | Igual | Igual |

El `learner_id` que llega en la invocación no se verifica en el runtime: lo garantiza la integración, que es el único llamador con permiso de invocar en nombre de los colaboradores.

## Runbook

| Síntoma | Causa | Solución |
| --- | --- | --- |
| `El curso aún no está publicado` | Curso en borrador | El dueño revisa el manual y ejecuta `scripts/owner.py publish` |
| `publicar requiere la identidad del dueño` | Llamada sin identidad | Use `scripts/owner.py` con su sesión de la nube |
| `AccessDenied` al publicar | Falta el permiso del dueño | Asigne `owner_policy_name`, `owner_members` u `owner_group_object_ids` |
| `Sin documentos en training/sources/<curso>/` | Fuente no cargada | Cargue los procedimientos |
| `Sesión sin colaborador identificado` | Falta `learner_id` | La integración debe enviar el `oid` del colaborador en la invocación |
| Sentencias xAPI acumuladas | No hay envío al LRS | Active el trabajo de envío |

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
- **Bicep:** `az group delete -n <grupo>` (por ejemplo `rg-training-assistant-dev`). El Key Vault y la cuenta de Foundry quedan en eliminación temporal; si va a desplegar de nuevo en el mismo grupo, púrguelos con `az keyvault purge --name <kv>` y `az cognitiveservices account purge -g <grupo> -l <región> -n <cuenta>`.

Requisitos de las herramientas (Terraform, CDK, Docker con ARM64): ver «Requisitos previos» en el [README raíz](../../README.md#requisitos-previos).
