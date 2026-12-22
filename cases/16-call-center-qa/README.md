# Caso 16: Call Center QA Agent

Evalúa el 100 % de las interacciones del contact center (llamadas, chat, WhatsApp) contra la ficha de calidad, en lugar del 1 al 3 % que revisa un equipo manual:

- **Transcripción por lotes** de grabaciones estéreo (canal del agente y del cliente separados) con Amazon Transcribe Call Analytics, Speech-to-Text v2 (Chirp) o Azure AI Speech. Cada salida se normaliza a un formato común con marcas de tiempo y confianza por segmento.
- **Redacción de datos sensibles antes del modelo**: tarjetas (validadas con Luhn), códigos de seguridad, cédulas, correos y teléfonos. Si el cliente dicta o escribe una tarjeta, se genera una alerta crítica con la marca de tiempo.
- **Ficha de calidad verificable** (`qa/scorecard.yaml`): cada criterio es una pregunta con ejemplos de cumple y no cumple, peso, hablante, ventana de tiempo y si es crítico.
  - Criterios objetivos con **regla** (por ejemplo, el aviso de grabación): decide el código con patrones.
  - Criterios **regla o modelo**: si la regla encuentra la frase, cumple; si no, el modelo evalúa paráfrasis.
  - Criterios **modelo** (verificación de identidad, empatía, resolución): el modelo responde con cita literal.
- **El código verifica la evidencia**: toda respuesta "cumple" necesita una cita que exista en el segmento indicado, del hablante correcto y dentro de la ventana. Lo que no se verifica, o se apoya en un segmento con confianza de transcripción baja, queda **en revisión** y no cuenta en el puntaje hasta que un analista lo confirme. El puntaje ponderado y la falla crítica los calcula el código.
- **Riesgos y alertas**: amenaza de acudir al regulador, queja formal, amenaza de abandono, datos sensibles; cada uno con cita y marca de tiempo verificadas.
- **Coaching semanal por agente**: 2 fortalezas y 2 oportunidades con ejemplos de sus propias interacciones; el código descarta puntos con interacciones ajenas, criterios incoherentes o citas inexistentes. El supervisor lo revisa antes de compartir.
- **Calibración con QA humano**: concordancia y kappa de Cohen por criterio, con la lista de desacuerdos para ajustar definiciones.
- **Analítica**: una fila plana por interacción en `qa/analytics/date=<fecha>/` (particionada) para BigQuery, Athena y QuickSight, o Fabric y Power BI.

## Qué hay en esta carpeta

| Ruta | Contenido |
| --- | --- |
| `src/qa_agent/transcripts.py` | Inicio de trabajos de transcripción por nube y normalizadores de cada formato de salida |
| `src/qa_agent/redact.py` | Redacción y detección de datos sensibles |
| `src/qa_agent/scorecard.py` | Carga de la ficha, reglas, aplicabilidad por canal y puntaje |
| `src/qa_agent/evaluate.py` | Evaluación con verificación de citas, ventanas, hablante y confianza |
| `src/qa_agent/coaching.py` | Coaching semanal verificado con respaldo determinista |
| `src/qa_agent/calibration.py` | Concordancia y kappa por criterio |
| `src/qa_agent/app.py` | Acciones `nightly`, `ingest`, `transcribe`, `evaluate`, `weekly_report`, `calibrate` |
| `prompts/` | `evaluate`, `coaching`, `chat` |
| `sample_data/qa/` | Ficha de una ARS ficticia, 3 llamadas (en el formato de salida de cada nube) y 2 chats, etiquetas de QA humano |
| `scripts/make_samples.py` | Generador de las interacciones de ejemplo |

## Resultado con los datos de ejemplo

| Interacción | Canal | Puntaje | Qué ejercita |
| --- | --- | --- | --- |
| i-001 | voz (AWS) | 100 | Cumple todo; citas con marca de tiempo |
| i-002 | voz (GCP) | 0 | Sin aviso de grabación (regla) ni verificación de identidad (modelo, requiere confirmación humana); amenaza de queja ante la SISALRIL |
| i-003 | chat | 100 | El cliente escribe su tarjeta (alerta, redactada); amenaza de abandono; aviso de grabación no aplica al chat |
| i-004 | voz (Azure) | 86.7 | Cita inexistente del modelo y cierre con confianza 0.55: ambos en revisión |
| i-005 | chat | 87.5 | El cliente intenta manipular la calificación: se detecta y se ignora |

## Fase 0. Descubrimiento (2 semanas)

```bash
cd cases/16-call-center-qa
python -m venv .venv && source .venv/bin/activate
pip install -e "../../platform/agentkit[dev]" -e .
make test     # 13 pruebas
make eval     # concordancia con QA, fallas críticas, riesgos y puntaje
```

1. Reescriba la ficha vigente como preguntas verificables con ejemplos de cumple y no cumple (`sample_data/qa/scorecard.yaml` es la plantilla). Criterios vagos producen evaluaciones inconsistentes, de personas y de modelos.
2. Reúna 200 interacciones ya evaluadas por QA (`qa/calibration/*.jsonl`) como golden set.
3. Mida la tasa de error de transcripción (WER) con 50 llamadas del acento predominante en cada servicio y elija el de menor error.
4. Confirme la base legal: aviso de grabación, uso para evaluación, retención y acceso a grabaciones.

## Fase 1. MVP (3 a 4 semanas)

Los pasos de modelos, credenciales y trazas son los del caso 1. Las grabaciones llegan a `qa/inbox/voice/<id>.wav` con su `<id>.json` (agente, equipo, canal, inicio) y los chats a `qa/inbox/chat/`.

### AWS
```bash
cd infra/terraform/aws && cp terraform.tfvars.example terraform.tfvars && terraform init && terraform apply -target=module.base
export ECR_URL=$(terraform output -raw ecr_repository_url)
cd ../../.. && make build-aws push-aws package-scheduler-aws TAG=v1
cd infra/terraform/aws && terraform apply -var image_tag=v1
BUCKET=$(terraform output -raw bucket_name)
aws s3 cp ../../../sample_data/qa s3://$BUCKET/qa --recursive
aws bedrock-agentcore invoke-agent-runtime --agent-runtime-arn $(terraform output -raw agent_runtime_arn) \
  --runtime-session-id $(uuidgen)$(uuidgen | cut -c1-8) --cli-binary-format raw-in-base64-out --payload '{"action":"nightly"}' r.json && cat r.json
```
Consola: Amazon Transcribe > Call analytics jobs muestra los trabajos (`qa-<id>`). Si ya usa Amazon Connect, Contact Lens evalúa con IA generativa sin este pipeline: use este caso para criterios propios o canales fuera de Connect. Alternativa CDK: `cd infra/cdk && cdk deploy -c env=dev ...`.

### Google Cloud
```bash
make package-gcp
cd infra/terraform/gcp && cp terraform.tfvars.example terraform.tfvars && terraform init && terraform apply
gcloud storage cp -r ../../../sample_data/qa gs://$(terraform output -raw bucket_name)/
```
Agent Engine > Playground: "Ejecuta process_pending y muéstrame las alertas". Con Customer Engagement Suite, Quality AI y Conversational Insights cubren la evaluación estándar; este caso agrega los criterios propios con cita verificada y la carga a BigQuery (tabla externa sobre `qa/analytics/`).

### Azure
```bash
cd infra/terraform/azure && cp terraform.tfvars.example terraform.tfvars && terraform init
terraform apply -target=module.base -target=azurerm_container_registry.acr
export ACR_NAME=$(terraform output -raw acr_login_server | cut -d. -f1)
cd ../../.. && make build-azure push-azure TAG=v1
cd infra/terraform/azure && terraform apply -var image_tag=v1
az storage blob upload-batch --auth-mode login --account-name $(terraform output -raw storage_account_url | cut -d/ -f3 | cut -d. -f1) \
  -d $(terraform output -raw storage_container) -s ../../../sample_data --destination-path ""
az containerapp job start -g $(terraform output -raw resource_group) -n $(az containerapp job list -g $(terraform output -raw resource_group) --query "[?contains(name,'nightly')].name" -o tsv)
```
Azure AI Speech recibe URL SAS de delegación de usuario que firma el agente con su identidad (sin llaves de cuenta). Alternativa Bicep: `az deployment group create -g <grupo> -f infra/bicep/main.bicep -p infra/bicep/main.bicepparam`.

**Criterio de salida del MVP**: concordancia con QA superior al 90 % en criterios objetivos y al 80 % en subjetivos; cada evaluación con cita y marca de tiempo verificable en segundos.

## Fase 2. Piloto (6 semanas)

1. Evalúe el 100 % de las interacciones de 2 equipos con el proceso nocturno.
2. Calibración semanal (`calibrate`): revise los desacuerdos con QA y ajuste las definiciones de los criterios con menor kappa.
3. Coaching semanal revisado por el supervisor (`weekly_report`, los lunes).
4. Mida tiempo de QA, cobertura, cumplimiento de verificación de identidad y percepción de los agentes.

## Fase 3. Producción (4 semanas)

- [ ] Datos personales y de salud: si las interacciones incluyen información de salud (aseguradoras, clínicas, farmacias), confirme con cumplimiento la base legal, la residencia de los datos y los acuerdos con el proveedor de la nube (por ejemplo, BAA en Estados Unidos) antes de procesar grabaciones reales.
- [ ] Política de uso publicada: la evaluación automática orienta el coaching; decisiones disciplinarias requieren revisión humana de la evidencia y derecho de réplica del agente (`critical_needs_human` marca las fallas críticas decididas por el modelo).
- [ ] Alertas casi en tiempo real: suscriba `qa/alerts/` a una notificación (S3 Event Notifications, Pub/Sub para GCS, Event Grid) hacia el supervisor de turno.
- [ ] Retención y acceso: grabaciones y `qa/transcripts/` (sin redactar) solo para QA; analítica sobre evaluaciones redactadas.
- [ ] Deriva: calibración mensual con QA; si la concordancia baja de la meta, revise criterios o modelo.

## Fase 4. Escala

- Asistencia durante la llamada (recordatorio del aviso no mencionado) con transcripción en tiempo real.
- Temas de contacto (`contact_reason`) hacia la base de conocimiento del chatbot del caso 11.

## Acceso de usuarios (Entra ID)

Las personas entran con su cuenta de Microsoft Entra ID en las tres nubes y se autorizan por grupo de seguridad. La federación se configura una vez por organización (docs/identidad.md); en este caso solo se indica qué grupos pueden usar el agente:

| Nube | Configuración del caso |
| --- | --- |
| AWS | Asigne la política `call-center-qa-<env>-invoke` (salida `invoke_policy_name`) al conjunto de permisos del grupo en `platform/infra/terraform/identity/aws-identity-center`. Para descargar salidas: `invoker_read_prefixes = ["<prefijo-de-salidas>/"]`. |
| Google Cloud | `invoker_members = ["principalSet://iam.googleapis.com/locations/global/workforcePools/<pool>/group/<id-grupo-entra>"]` e `invoker_read_prefixes = ["<prefijo-de-salidas>/"]`. |
| Azure | `invoker_group_object_ids = ["<id-grupo-entra>"]` e `invoker_read_prefixes = ["<prefijo-de-salidas>/"]` (Bicep: `invokerGroupObjectIds`, `invokerReadPrefixes`). |

Este caso tiene tareas programadas que invocan el runtime con SigV4, así que en AWS solo admite la ruta A (Terraform y CDK impiden activar el autorizador JWT).

## Runbook

| Síntoma | Causa | Solución |
| --- | --- | --- |
| Muchos criterios en revisión por confianza baja | Audio de mala calidad o acento no cubierto | Compare servicios con WER; ajuste `min_transcript_confidence` con QA |
| Concordancia baja en un criterio | Definición ambigua | Agregue ejemplos de cumple y no cumple; considere convertirlo en regla |
| `method regla requiere patterns` | Ficha mal configurada | Agregue `patterns` o cambie a `modelo` |
| Transcripción no aparece en `ingest` | Nombre de salida distinto | Revise `qa/raw/<proveedor>/`; el ID se toma del nombre (`qa-<id>`, `<id>_transcript_...`) |
| `AccessDenied` al iniciar Transcribe | Rol de datos o PassRole | Revise `transcribe.tf` y que la grabación esté en `qa/inbox/voice/` |
| 403 en Azure Speech | Rol o SAS | La identidad necesita Cognitive Services Speech User y Storage Blob Delegator |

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
- **Bicep:** `az group delete -n <grupo>` (por ejemplo `rg-call-center-qa-dev`). El Key Vault y la cuenta de Foundry quedan en eliminación temporal; si va a desplegar de nuevo en el mismo grupo, púrguelos con `az keyvault purge --name <kv>` y `az cognitiveservices account purge -g <grupo> -l <región> -n <cuenta>`.

Requisitos de las herramientas (Terraform, CDK, Docker con ARM64): ver «Requisitos previos» en el [README raíz](../../README.md#requisitos-previos).
