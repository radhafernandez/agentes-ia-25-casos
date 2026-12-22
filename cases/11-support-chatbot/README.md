# Caso 11: Customer Support Chatbot

Chatbot de atención al cliente para comercio electrónico, telecomunicaciones, banca, seguros, servicios públicos y aerolíneas:

- **Centro de ayuda con fuentes**: responde solo con artículos publicados y cita la fuente; si no está, lo dice y ofrece pasar con una persona.
- **Datos de la cuenta sin que el modelo toque el backend**: el modelo identifica la intención y el número de pedido; el código consulta el backend **filtrando por el cliente autenticado** y presenta el resultado con plantillas (el modelo no reescribe estados, fechas ni montos). Un cliente nunca ve pedidos de otro, aunque escriba su número.
- **Identidad verificada**: `customer_id` sale de un JWT del sitio o la app (HS256 con secreto compartido o RS256 con el JWKS de su proveedor de identidad). Se ignora cualquier `customer_id` enviado en el cuerpo o en el texto.
- **Traspaso a humano por reglas**: lo pide el cliente, tema sensible (fraude, amenaza legal, cancelación), dos mensajes negativos seguidos o dos preguntas sin respuesta. El agente recibe un resumen sin datos personales para que el cliente no repita nada.
- **Casos**: crea el caso en el backend con la descripción enmascarada.
- **Seguridad**: bloqueo de intentos de manipulación, PII enmascarada en la conversación guardada, CORS restringido al sitio, sesiones atadas al cliente.
- **Indicadores diarios**: contención, motivos de traspaso, intenciones, preguntas sin respuesta y CSAT.

## Arquitectura

```
Sitio o app (widget /widget o su propia interfaz) --HTTPS + JWT--> Gateway (/api/chat, /api/csat)
   -> support_agent.app.chat(): ruteo (modelo rápido) -> centro de ayuda | backend del cliente | caso | traspaso
   -> sesión en el almacenamiento; traspaso -> support/handoff/ + webhook del centro de contacto
AWS: Lambda (imagen) + URL de función (+ CloudFront y WAF en producción)
GCP: Cloud Run (+ balanceador con Cloud Armor en producción)
Azure: Container Apps (+ Front Door con WAF en producción)
Reporte diario: trabajo programado en cada nube
```

## Qué hay en esta carpeta

| Ruta | Contenido |
| --- | --- |
| `src/support_agent/bot.py` | Ruteo, respuestas del centro de ayuda, plantillas de cuenta, reglas de traspaso, resumen para el agente |
| `src/support_agent/backend.py` | Contrato del backend (pedidos y casos) con implementación HTTP y de demostración |
| `src/support_agent/app.py` | Sesiones, traspasos, CSAT, reporte; contrato para runtimes y evaluación |
| `src/support_agent/serve.py` | Gateway HTTP (Lambda y Flask), verificación de JWT, CORS |
| `src/support_agent/widget.html` | Widget de chat accesible, sin dependencias, con calificación CSAT |
| `src/support_agent/render.py` | Reporte diario en Excel |
| `prompts/` | `route`, `answer`, `handoff`, `case`, `chat` |
| `sample_data/` | Centro de ayuda de una tienda ficticia y pedidos y casos de dos clientes de demostración |
| `infra/terraform/*/gateway.tf`, `jobs.tf` | Gateway, secretos, identidad y reporte diario |

## Contrato del backend

`HttpBackend` espera una API propia (o una capa delante de su ERP, OMS o CRM) con:
```
GET  /customers/{customer_id}/orders/{order_id}  -> {order_id, status(preparando|enviado|entregado|cancelado), eta, carrier, tracking}
GET  /customers/{customer_id}/cases              -> [{case_id, status, title}]
POST /customers/{customer_id}/cases              -> {case_id}
```
Autenticación con `BACKEND_API_KEY` (Bearer). Sin `BACKEND_URL`, el agente usa `support/backend/*.json` del almacenamiento.

## Fase 0. Preparación (1 a 2 semanas)

```bash
cd cases/11-support-chatbot
python -m venv .venv && source .venv/bin/activate
pip install -e "../../platform/agentkit[dev]" -e .
make test     # 8 pruebas: fuentes, aislamiento entre clientes, traspasos, JWT, inyección
make eval
make run-gateway-local     # abra http://127.0.0.1:8080/widget (con AGENT_CLOUD=local usa el proveedor configurado)
```

1. **Centro de ayuda** publicado y vigente en `support/kb/` (exportación de Zendesk Guide, Freshdesk, Salesforce Knowledge o páginas del sitio).
2. **Identidad**: acuerde con el equipo web cómo se emite el token del cliente (JWT del IdP existente: Cognito, Firebase/Identity Platform, Entra External ID, Auth0) y su audiencia.
3. **Backend**: exponga los tres endpoints o una capa de integración; nunca dé al chatbot acceso directo a la base de datos.
4. **Centro de contacto**: defina la cola de traspaso y el webhook (Amazon Connect, Contact Center AI, Dynamics 365 Contact Center, Zendesk, Genesys).
5. **Golden set**: 200 conversaciones reales anonimizadas con intención, respuesta correcta y si debió pasar a una persona.

## Fase 1. MVP por nube (2 semanas)

Los valores secretos se cargan desde archivos que usted crea con un editor (no con `echo` ni en la línea de comandos, para que no queden en el historial ni en la lista de procesos) y que borra al terminar (`shred -u <archivo>`).

Los pasos de modelos y credenciales son los del caso 1. El gateway sigue el mismo patrón del caso 10.

### AWS
```bash
cd infra/terraform/aws && cp terraform.tfvars.example terraform.tfvars   # allowed_origins, backend_url, jwt_jwks_url, jwt_issuer, jwt_audience
terraform init && terraform apply -target=module.base
export ECR_URL=$(terraform output -raw ecr_repository_url)
cd ../../.. && make build-aws push-aws TAG=v1 && make build-gateway-aws push-gateway-aws TAG=v1 && make package-scheduler-aws
cd infra/terraform/aws && terraform apply -var image_tag=v1
aws secretsmanager put-secret-value --secret-id $(terraform output -raw app_secret_arn) \
  --secret-string file://app.json     # {"jwt_secret":"<32+ caracteres>","backend_api_key":"<clave>"}; luego shred -u app.json
aws s3 cp ../../../sample_data/support s3://$(terraform output -raw bucket_name)/support --recursive
open "$(terraform output -raw chat_url)/widget"
```
Producción: distribución de CloudFront con la URL de función como origen, AWS WAF (reglas administradas y límite de solicitudes por IP) y el dominio de su marca.

### Google Cloud
```bash
cd infra/terraform/gcp && cp terraform.tfvars.example terraform.tfvars && terraform init
terraform apply -target=module.base -target=google_secret_manager_secret.app
gcloud secrets versions add support-chatbot-dev-jwt-secret --data-file=jwt-secret.txt              # 32 caracteres o más
gcloud secrets versions add support-chatbot-dev-backend-api-key --data-file=backend-api-key.txt && shred -u jwt-secret.txt backend-api-key.txt
export AR_REPO=<salida artifact_registry del módulo base>
cd ../../.. && make package-gcp && make build-gateway-gcp TAG=v1
cd infra/terraform/gcp && terraform apply -var gateway_image_tag=v1
gcloud storage cp -r ../../../sample_data/support gs://$(terraform output -raw bucket_name)/
```
Producción: balanceador HTTPS externo con NEG serverless y política de Cloud Armor.

### Azure
```bash
cd infra/terraform/azure && cp terraform.tfvars.example terraform.tfvars && terraform init
terraform apply -target=module.base -target=azurerm_container_registry.acr
KV=$(terraform output -raw key_vault_uri | cut -d/ -f3 | cut -d. -f1)
az keyvault secret set --vault-name $KV -n jwt-secret --file jwt-secret.txt
az keyvault secret set --vault-name $KV -n backend-api-key --file backend-api-key.txt && shred -u jwt-secret.txt backend-api-key.txt
export ACR_NAME=$(terraform output -raw acr_login_server | cut -d. -f1)
cd ../../.. && make build-azure push-azure TAG=v1 && make build-gateway-azure TAG=v1
cd infra/terraform/azure && terraform apply -var gateway_image_tag=v1
```
Producción: Azure Front Door Premium con WAF delante de la Container App.

### Embeber el widget en el sitio
```html
<iframe id="soporte" src="https://<chat_url>/widget" title="Asistente de atención" style="width:380px;height:600px;border:0"></iframe>
<script>
  // Tras el inicio de sesión, entregue el token del cliente al widget (mismo origen configurado en ALLOWED_ORIGINS)
  document.getElementById("soporte").contentWindow.postMessage({ type: "support-token", token: TOKEN_DEL_CLIENTE }, "https://<chat_url>");
</script>
```

**Criterio de salida del MVP**: intención al menos 95 %, respuestas con fuente correcta o "no tengo esa información" correcto 100 %, cero fugas de datos entre clientes, traspasos correctos 100 %, latencia p95 menor a 6 segundos.

## Fase 2. Piloto (6 semanas, 10 % del tráfico)

1. Active el widget para un porcentaje de visitantes o una sección del sitio.
2. Los supervisores revisan cada día los traspasos y las preguntas sin respuesta del reporte; las segundas alimentan nuevos artículos del centro de ayuda.
3. Mida: contención, CSAT del bot frente al de agentes, tiempo de resolución, traspasos por motivo, costo por conversación.

## Fase 3. Producción

- [ ] WhatsApp Business (Meta Cloud API) o Messenger: un webhook más en el gateway que llama a `app.chat()` con la sesión ligada al número verificado.
- [ ] Traspaso en vivo: integración con el centro de contacto para pasar la conversación al agente en el mismo canal.
- [ ] Búsqueda administrada (Bedrock Knowledge Bases, Vertex AI Search o Azure AI Search) para centros de ayuda grandes.
- [ ] Retención de conversaciones según su política de privacidad (en República Dominicana, Ley 172-13 de protección de datos personales) y derecho de supresión.
- [ ] Pruebas de carga y límites por IP en el WAF.
- [ ] Compuerta de CI con el golden set.

## Fase 4. Operación

| Señal | Acción |
| --- | --- |
| Muchas preguntas "sin respuesta" del mismo tema | Escriba o actualice el artículo del centro de ayuda |
| Contención baja por "solicitud_del_cliente" | Revise el tono y la utilidad de las respuestas |
| Traspasos por "cliente_insatisfecho" | Revise las conversaciones y el proceso de fondo (entregas, cobros) |
| Errores 401 | Token vencido o configuración de JWT distinta a la del sitio |

## Acceso de usuarios (Entra ID)

Las personas entran con su cuenta de Microsoft Entra ID en las tres nubes y se autorizan por grupo de seguridad. La federación se configura una vez por organización (docs/identidad.md); en este caso solo se indica qué grupos pueden usar el agente:

| Nube | Configuración del caso |
| --- | --- |
| AWS | Asigne la política `support-chatbot-<env>-invoke` (salida `invoke_policy_name`) al conjunto de permisos del grupo en `platform/infra/terraform/identity/aws-identity-center`. Para descargar salidas: `invoker_read_prefixes = ["<prefijo-de-salidas>/"]`. |
| Google Cloud | `invoker_members = ["principalSet://iam.googleapis.com/locations/global/workforcePools/<pool>/group/<id-grupo-entra>"]` e `invoker_read_prefixes = ["<prefijo-de-salidas>/"]`. |
| Azure | `invoker_group_object_ids = ["<id-grupo-entra>"]` e `invoker_read_prefixes = ["<prefijo-de-salidas>/"]` (Bicep: `invokerGroupObjectIds`, `invokerReadPrefixes`). |

Este caso tiene tareas programadas que invocan el runtime con SigV4, así que en AWS solo admite la ruta A (Terraform y CDK impiden activar el autorizador JWT). Además, el gateway del widget atiende a clientes externos (no a personal): valida el JWT del sitio con `agentkit.auth` (JWKS con `JWT_ISSUER` y `JWT_AUDIENCE`, o HS256), y exige `exp`.

## Runbook

| Síntoma | Causa | Solución |
| --- | --- | --- |
| CORS bloqueado en el navegador | Origen no está en `allowed_origins` | Agregue el dominio del sitio |
| `token inválido` | Secreto o JWKS incorrecto, emisor o audiencia distintos, token sin `exp` | Revise `JWT_SECRET`, `JWT_JWKS_URL`, `JWT_ISSUER`, `JWT_AUDIENCE`; la sesión del sitio debe incluir `exp` |
| `sesión de otro cliente` | El widget reutilizó la sesión tras cambiar de usuario | Reinicie la sesión del widget al cerrar sesión |
| Pedidos no encontrados | El backend devuelve 404 o el ID no coincide | Revise el contrato y el formato del número |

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
- **Bicep:** `az group delete -n <grupo>` (por ejemplo `rg-support-chatbot-dev`). El Key Vault y la cuenta de Foundry quedan en eliminación temporal; si va a desplegar de nuevo en el mismo grupo, púrguelos con `az keyvault purge --name <kv>` y `az cognitiveservices account purge -g <grupo> -l <región> -n <cuenta>`.
- **Secretos de AWS:** quedan 7 días en recuperación. Para desplegar de nuevo con el mismo nombre antes de ese plazo, restáurelos o bórrelos con `aws secretsmanager delete-secret --force-delete-without-recovery --secret-id <arn>`.

Requisitos de las herramientas (Terraform, CDK, Docker con ARM64): ver «Requisitos previos» en el [README raíz](../../README.md#requisitos-previos).
