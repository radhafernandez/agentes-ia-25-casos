# Caso 10: AI Slackbot

Asistente interno en Slack para cualquier empresa que use Slack como canal de trabajo:

- **Responde preguntas con la documentación aprobada** (políticas, guías, FAQ). Cada respuesta lleva fuentes verificadas; si la documentación no tiene la respuesta, lo dice y sugiere el canal del equipo dueño. No completa con conocimiento general.
- **Resume hilos**: decisiones, tareas con responsable y preguntas abiertas; cada decisión y tarea debe tener respaldo literal en un mensaje del hilo o se descarta.
- **Registra solicitudes** para TI, RR. HH., finanzas, compras o legal, con datos personales enmascarados en la descripción y envío opcional al ITSM por webhook.
- **Seguridad**: verificación de firma de Slack en cada solicitud, lista de canales permitidos, mensajes y documentos tratados como contenido no confiable (defensa ante inyección), auditoría con usuario seudonimizado, token del bot solo en el gateway.

## Arquitectura

```
Slack (Events API, comando /asistente, atajo "Resumir hilo")
   -> HTTPS -> Gateway Bolt (verifica firma, responde ack en < 3 s)
        -> listener diferido: descarga el hilo con el token del bot (si aplica)
        -> núcleo slackbot_agent.app.handle(): intención (modelo rápido) -> KB con fuentes / resumen / ticket
        -> chat.postMessage en el hilo
AWS: Lambda (imagen de contenedor) + URL de función + Secrets Manager
GCP: Cloud Run (CPU siempre asignada, mínimo 1 instancia) + Secret Manager con CMEK
Azure: Container Apps (mínimo 1 réplica) + Key Vault con identidad administrada
```
El runtime administrado del agente (AgentCore, Agent Engine, Foundry) que también despliega el caso expone las mismas capacidades como herramientas para otros canales (por ejemplo, el caso 11 o Microsoft Teams).

## Qué hay en esta carpeta

| Ruta | Contenido |
| --- | --- |
| `src/slackbot_agent/core.py` | Intención, respuesta con fuentes verificadas, resumen de hilos, tickets, bloques de Slack |
| `src/slackbot_agent/app.py` | Orquestación, configuración, auditoría y contrato para runtimes y evaluación |
| `src/slackbot_agent/slack_app.py` | App de Bolt: menciones, mensajes directos, comando, atajo, descarga de hilos |
| `src/slackbot_agent/serve.py` | Entradas HTTP: `lambda_handler` y aplicación Flask para gunicorn |
| `slack-manifest.yaml` | Manifiesto de la app de Slack (permisos, eventos, comando y atajo) |
| `Dockerfile.gateway-lambda`, `Dockerfile.gateway` | Imágenes del gateway (Lambda ARM64; Cloud Run y Container Apps) |
| `infra/terraform/*/gateway.tf` | Gateway, secretos e identidad en cada nube |
| `prompts/` | `classify`, `answer`, `thread`, `ticket`, `chat` |
| `sample_data/` | Tres documentos internos de ejemplo y la configuración |

## Fase 0. Preparación (1 semana)

```bash
cd cases/10-ai-slackbot
python -m venv .venv && source .venv/bin/activate
pip install -e "../../platform/agentkit[dev]" -e .
make test     # 6 pruebas, incluida la verificación de firma de Slack
make eval
```

1. **Documentación aprobada**: elija 20 a 50 documentos vigentes con dueño (RR. HH., finanzas, TI). Lo que no esté aquí, el asistente no lo responde.
2. **Canales**: defina dónde opera (canales de ayuda) y los canales dueños por tema en `slackbot/config.yaml`.
3. **Política de uso**: qué se puede preguntar, retención de la auditoría y aviso a los colaboradores de que es un asistente automático.
4. **Golden set**: 50 a 100 mensajes reales anonimizados de los canales de ayuda, 10 hilos con su resumen humano y 20 preguntas fuera de la documentación.

## Fase 1. MVP por nube (1 a 2 semanas)

Los valores secretos se cargan desde archivos que usted crea con un editor (no con `echo` ni en la línea de comandos, para que no queden en el historial ni en la lista de procesos) y que borra al terminar (`shred -u <archivo>`).

### Paso común: crear la app de Slack
1. https://api.slack.com/apps > Create New App > From a manifest > elija el espacio de trabajo > pegue `slack-manifest.yaml` (con una URL provisional; se actualiza después del despliegue).
2. OAuth & Permissions > Install to Workspace. Copie el **Bot User OAuth Token** (`xoxb-...`).
3. Basic Information > App Credentials: copie el **Signing Secret**.
4. Invite al bot a los canales: `/invite @asistente`.

### AWS
```bash
cd infra/terraform/aws && cp terraform.tfvars.example terraform.tfvars && terraform init && terraform apply -target=module.base
export ECR_URL=$(terraform output -raw ecr_repository_url)
cd ../../.. && make build-aws push-aws TAG=v1 && make build-gateway-aws push-gateway-aws TAG=v1
cd infra/terraform/aws && terraform apply -var image_tag=v1
aws secretsmanager put-secret-value --secret-id $(terraform output -raw slack_secret_arn) \
  --secret-string file://slack.json     # {"bot_token":"xoxb-...","signing_secret":"..."}; luego shred -u slack.json
aws s3 cp ../../../sample_data/slackbot s3://$(terraform output -raw bucket_name)/slackbot --recursive
terraform output -raw slack_events_url
```
En la app de Slack: Event Subscriptions > Request URL, Interactivity > Request URL y Slash Commands > /asistente con esa URL (Slack valida la URL con un desafío que Bolt responde). Logs en CloudWatch: `/aws/lambda/ai-slackbot-dev-gateway`.
Alternativa CDK: `cd infra/cdk && cdk deploy -c env=dev -c model_id=<perfil> -c fast_model_id=<perfil> -c model_arns=<arn>` (construye ambas imágenes; salidas `SlackEventsUrl` y `SlackSecretArn`).

### Google Cloud
```bash
cd infra/terraform/gcp && cp terraform.tfvars.example terraform.tfvars && terraform init
terraform apply -target=module.base -target=google_secret_manager_secret.slack
gcloud secrets versions add ai-slackbot-dev-slack-bot-token --data-file=slack-bot-token.txt
gcloud secrets versions add ai-slackbot-dev-slack-signing-secret --data-file=slack-signing-secret.txt && shred -u slack-*.txt
export AR_REPO=$(terraform output -raw artifact_registry 2>/dev/null || terraform state show module.base.google_artifact_registry_repository.agent | grep -m1 name)
gcloud auth configure-docker ${AR_REPO%%/*}
cd ../../.. && make package-gcp && make build-gateway-gcp TAG=v1
cd infra/terraform/gcp && terraform apply -var gateway_image_tag=v1
gcloud storage cp -r ../../../sample_data/slackbot gs://$(terraform output -raw bucket_name)/
terraform output -raw slack_events_url
```
Configure la URL en la app de Slack como en AWS. Logs en Cloud Run > ai-slackbot-dev-gateway > Logs. Si su organización aplica la restricción `iam.allowedPolicyMemberDomains`, permita `allUsers` para este servicio o ponga delante un balanceador con Cloud Armor.

### Azure
```bash
cd infra/terraform/azure && cp terraform.tfvars.example terraform.tfvars && terraform init
terraform apply -target=module.base -target=azurerm_container_registry.acr
KV=$(terraform output -raw key_vault_uri | cut -d/ -f3 | cut -d. -f1)
az keyvault secret set --vault-name $KV -n slack-bot-token --file slack-bot-token.txt
az keyvault secret set --vault-name $KV -n slack-signing-secret --file slack-signing-secret.txt && shred -u slack-*.txt
export ACR_NAME=$(terraform output -raw acr_login_server | cut -d. -f1)
cd ../../.. && make build-azure push-azure TAG=v1 && make build-gateway-azure TAG=v1
cd infra/terraform/azure && terraform apply -var gateway_image_tag=v1
terraform output -raw slack_events_url
```
Para crear los secretos necesita el rol Key Vault Secrets Officer en el Key Vault del caso. Alternativa Bicep: `az deployment group create -g rg-ai-slackbot-dev -f infra/bicep/main.bicep -p infra/bicep/main.bicepparam` (salida `slackEventsUrl`).

**Criterio de salida del MVP**: intención correcta al menos 95 %, respuestas con fuente correcta o "no encontré" correcto 100 %, resúmenes sin puntos inventados 100 %, latencia percibida (primer mensaje del bot) menor a 10 segundos.

## Fase 2. Piloto (4 semanas, 1 o 2 canales de ayuda)

1. Active el bot en los canales de ayuda de RR. HH. y TI. Los dueños de cada canal revisan las respuestas una vez al día.
2. Agregue un botón de valoración (útil / no útil) con un bloque de acciones y registre el resultado en la auditoría.
3. Mida: preguntas resueltas sin intervención humana, tiempo de primera respuesta, "no encontré" por tema (vacíos de documentación), tickets creados correctamente.

## Fase 3. Producción

- [ ] Rotación de secretos: regenere el signing secret y el token desde la app de Slack (o active la rotación de tokens de Slack) y actualice el secreto; el gateway lo lee al iniciar.
- [ ] Búsqueda administrada para documentaciones grandes (Bedrock Knowledge Bases, Vertex AI Search, Azure AI Search) en lugar de BM25 en memoria; agentkit ya incluye los adaptadores.
- [ ] Sincronización de la documentación desde Confluence, SharePoint o Google Drive hacia `slackbot/kb/` con un trabajo programado.
- [ ] Permisos por documento: si hay documentos restringidos, filtre por los grupos del usuario (consulte el perfil de Slack o el IdP) antes de responder.
- [ ] Microsoft Teams: misma lógica con Azure Bot Service y el SDK de Microsoft 365 Agents; el núcleo `app.handle()` no cambia.
- [ ] Retención de la auditoría y del historial según la política de la empresa.

## Fase 4. Operación

| Señal | Acción |
| --- | --- |
| Muchos "no encontré" en un tema | Falta documentación: pídala al dueño |
| Reintentos de Slack (`X-Slack-Retry-Num`) | El ack tarda más de 3 s: revise arranque en frío o mínimo de instancias |
| `posible_inyeccion` en auditoría | Alguien intenta manipular al bot: revise el mensaje con seguridad |
| Puntos descartados en resúmenes | El modelo parafrasea: refuerce `thread.md` |

## Acceso de usuarios (Entra ID)

Las personas entran con su cuenta de Microsoft Entra ID en las tres nubes y se autorizan por grupo de seguridad. La federación se configura una vez por organización (docs/identidad.md); en este caso solo se indica qué grupos pueden usar el agente:

| Nube | Configuración del caso |
| --- | --- |
| AWS | Asigne la política `ai-slackbot-<env>-invoke` (salida `invoke_policy_name`) al conjunto de permisos del grupo en `platform/infra/terraform/identity/aws-identity-center`. Para descargar salidas: `invoker_read_prefixes = ["<prefijo-de-salidas>/"]`. |
| Google Cloud | `invoker_members = ["principalSet://iam.googleapis.com/locations/global/workforcePools/<pool>/group/<id-grupo-entra>"]` e `invoker_read_prefixes = ["<prefijo-de-salidas>/"]`. |
| Azure | `invoker_group_object_ids = ["<id-grupo-entra>"]` e `invoker_read_prefixes = ["<prefijo-de-salidas>/"]` (Bicep: `invokerGroupObjectIds`, `invokerReadPrefixes`). |

En AWS también puede usar la ruta B (autorizador JWT de AgentCore con `oidc_discovery_url` y `oidc_allowed_audience`) si un front propio trae el token del usuario. Además, el bot verifica la firma de cada solicitud con el secreto de firma de Slack. Para que las personas entren a Slack con su cuenta de Entra ID, configure el SSO de Slack con la aplicación de la galería de Entra ID.

## Runbook

| Síntoma | Causa | Solución |
| --- | --- | --- |
| Slack muestra "URL didn't respond" | Gateway caído o URL mal escrita | Revise logs y la salida `slack_events_url` |
| HTTP 401 en logs | Signing secret incorrecto | Actualice el secreto y reinicie |
| `not_in_channel` | El bot no está en el canal | `/invite @asistente` |
| `missing_scope` | Falta un permiso del manifiesto | Agregue el permiso y reinstale la app |
| El bot responde dos veces | Reintentos de Slack por ack lento | Mantenga mínimo de 1 instancia; Bolt descarta reintentos en el listener diferido |

## Costos

El agente cobra por uso: tokens del modelo, tiempo de ejecución del runtime y almacenamiento. Estos recursos del caso cobran aunque nadie use el agente:

| Nube | Recursos con costo aunque no haya uso |
| --- | --- |
| AWS | Llave de KMS del caso (cobro mensual por llave); Repositorio de ECR (almacenamiento de imágenes); Secretos de Secrets Manager (cobro mensual por secreto) |
| Google Cloud | Llave de Cloud KMS del caso (cobro mensual por versión de llave); Repositorio de Artifact Registry (almacenamiento); Secretos de Secret Manager (cobro mensual por versión activa); Gateway de Cloud Run con una instancia siempre activa |
| Azure | Container Registry Standard (cobro diario mientras exista); Log Analytics y Application Insights (cobro por datos ingeridos); Gateway de Container Apps con una réplica siempre activa |

Antes de desplegar, calcule el costo en su región con la calculadora oficial de cada nube ([AWS](https://calculator.aws/), [Google Cloud](https://cloud.google.com/products/calculator), [Azure](https://azure.microsoft.com/pricing/calculator/)). Al terminar una prueba, elimine lo desplegado (sección Limpieza).

## Limpieza

Fuera de prod, los buckets, el repositorio de imágenes y las llaves se eliminan con el despliegue. En prod están protegidos a propósito: vacíe los buckets y quite la protección antes de eliminar.

- **Terraform:** desde `infra/terraform/<nube>`, `terraform destroy` con el mismo `terraform.tfvars` que usó para desplegar.
- **CDK:** desde `infra/cdk`, `cdk destroy` con los mismos parámetros `-c` que usó en `cdk deploy`.
- **Bicep:** `az group delete -n <grupo>` (por ejemplo `rg-ai-slackbot-dev`). El Key Vault y la cuenta de Foundry quedan en eliminación temporal; si va a desplegar de nuevo en el mismo grupo, púrguelos con `az keyvault purge --name <kv>` y `az cognitiveservices account purge -g <grupo> -l <región> -n <cuenta>`.
- **Secretos de AWS:** quedan 7 días en recuperación. Para desplegar de nuevo con el mismo nombre antes de ese plazo, restáurelos o bórrelos con `aws secretsmanager delete-secret --force-delete-without-recovery --secret-id <arn>`.

Requisitos de las herramientas (Terraform, CDK, Docker con ARM64): ver «Requisitos previos» en el [README raíz](../../README.md#requisitos-previos).
