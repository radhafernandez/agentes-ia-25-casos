# Caso 25: AI Sales Assistant for Snowflake

Asistente de análisis comercial sobre los datos que viven en Snowflake: ventas por canal, cliente, producto y territorio, cumplimiento de cuota y sell-out de distribuidores, combinados con documentos comerciales (política de descuentos, catálogo, crédito).

Cada respuesta trae la consulta SQL usada, la tabla de resultados, las fuentes y una marca de verificación de cifras. Además:
- cada lunes, cada supervisor recibe las cuentas de su zona con caída de volumen;
- cada mes, operaciones comerciales recibe el uso, la exactitud reportada y el costo.

La pieza central es nativa de Snowflake (la guía recomienda comprar): un **Cortex Agent** que orquesta **Cortex Analyst** sobre una **vista semántica** con las métricas oficiales y **Cortex Search** sobre los documentos. Este caso agrega lo que hace falta para llevarlo a producción con gobierno:

- **Cada persona consulta con su identidad.**
  - El cliente (Teams, Copilot Studio o web) pide a Entra ID un token para el recurso de Snowflake.
  - El gateway valida firma, emisor, audiencia, alcance y `upn`, y lo reenvía a Cortex Agents (External OAuth).
  - Snowflake encuentra al usuario por `LOGIN_NAME` = UPN y aplica su rol, la política de acceso por fila (cada vendedor ve su territorio, cada supervisor su zona) y el enmascaramiento (costo y margen solo para supervisores; teléfonos solo para BI).
  - El gateway no guarda el token ni secretos de Snowflake.
- **Cifras verificadas.** Cada número del texto debe estar en los resultados de Cortex Analyst, en los documentos citados o en la pregunta, con la precisión con que aparece. Lo que no aparece se marca. La persona ve la advertencia y la tabla, y esa respuesta no se puede compartir.
- **Mejora continua con BI.** Las respuestas marcadas como incorrectas se convierten en candidatas a consulta verificada (`make feedback-candidates`). BI corrige la SQL y la agrega a la vista semántica. Nada se agrega solo.
- **Acciones solo con confirmación.** Compartir una respuesta en un canal de Teams requiere tres condiciones: que esté verificada, que el canal esté en la lista permitida y que la misma persona confirme antes de 24 horas.
- **Usuario de servicio sin secretos.** El resumen semanal y el reporte de uso corren en el runtime del agente, que entra a Snowflake con su identidad de nube por federación de identidades (WIF): rol de IAM, cuenta de servicio o identidad administrada. Las cifras del resumen las calcula SQL; el modelo solo redacta, y el código verifica que no invente números ni clientes.
- **Costo bajo control.** Warehouse XSMALL con suspensión a los 60 s, monitor de créditos mensual que suspende al 100 % y uso por usuario y por pregunta en el reporte mensual.

## Qué hay en esta carpeta

| Ruta | Contenido |
| --- | --- |
| `snowflake/` | SQL en orden (roles, warehouse y monitor, tablas, acceso por fila y enmascaramiento, documentos, Cortex Search, agente, External OAuth, usuario de servicio, monitoreo), `semantica/ventas.yaml` y `README.md` con la configuración de Snowflake y Entra ID |
| `scripts/deploy_snowflake.py` | Despliegue idempotente de los objetos de Snowflake (`--dry-run` para revisar el SQL) |
| `src/snow_agent/snowflake.py` | Cliente REST de Cortex Agents con el token de la persona, sesión de servicio con WIF y una cuenta simulada que emula acceso por fila, enmascaramiento y respuestas del agente |
| `src/snow_agent/answers.py` | Lectura de la respuesta (texto, SQL, tablas, citas, gráfico) y verificación de cifras |
| `src/snow_agent/app.py` | `ask`, `feedback`, compartir con confirmación (gateway); `weekly` y `usage` (runtime); herramientas del agente de BI |
| `src/snow_agent/serve.py` | Gateway: Lambda, Cloud Run o Container Apps |
| `src/snow_agent/cards.py` | Tarjetas adaptativas: respuesta con SQL, comentarios y compartir; resumen semanal |
| `integrations/openapi.yaml` | Contrato del gateway para el conector de Copilot Studio |
| `scripts/feedback_to_verified.py` | Respuestas incorrectas a candidatas a consulta verificada |
| `scripts/make_samples.py` | Empresa de bebidas ficticia: 5 territorios, 40 clientes, 6 productos, 26 semanas de ventas, cuotas, sell-out, acceso y documentos |
| `scripts/local_cycle.py` | Ciclo completo en local |
| `evals/` | Exactitud, verificación, acceso por rol y resumen semanal |
| `infra/terraform/{aws,gcp,azure}` | Agente, `snowflake.tf` (secreto de Teams, tareas, salida para WIF), `gateway.tf` y `access.tf` |
| `infra/cdk`, `infra/bicep` | Alternativas equivalentes para AWS y Azure |

## Arquitectura

```
Teams / Copilot Studio / web --(token de Entra ID para el recurso de Snowflake)--> GATEWAY (identidad propia, sin modelos)
   |  valida firma, emisor, audiencia, alcance session:role-any y upn
   |  POST agent:run con el mismo token (X-Snowflake-Authorization-Token-Type: OAUTH)
   v
SNOWFLAKE: usuario por LOGIN_NAME = upn -> rol predeterminado -> Cortex Agent ASISTENTE_VENTAS
   |  Cortex Analyst (vista semántica VENTAS)  |  Cortex Search (políticas, catálogo, crédito)
   |  acceso por fila por territorio y enmascaramiento en las tablas
   v
GATEWAY: SQL, tablas, citas -> verificación de cifras -> tarjeta -> snow/requests y snow/audit
   comentarios -> snow/feedback -> candidatas a consulta verificada (BI)
   compartir (verificada, canal permitido, confirmación) -> flujo de Teams (URL en el secreto del gateway)

RUNTIME DEL AGENTE (programado; WIF como SVC_ASISTENTE_VENTAS, sin secretos)
   lunes: SQL de caída de volumen por cliente -> nota por supervisor (modelo, cifras verificadas) -> snow/weekly/
   día 1: uso, verificación, exactitud reportada, créditos -> snow/reports/<mes cerrado>.json
   chat de BI: bi_query (todos los territorios), weekly_summary, usage_report, semantic_guide
```

| Componente | AWS | Google Cloud | Azure |
| --- | --- | --- | --- |
| Agente de BI y tareas | AgentCore Runtime | Agent Engine | Foundry hosted agent y Container Apps Jobs |
| Identidad hacia Snowflake (WIF) | Rol del runtime (ARN) | Cuenta de servicio del agente (uniqueId) | Identidad administrada del agente (object id) |
| Gateway | Lambda con URL de función, rol propio | Cloud Run, cuenta de servicio propia | Container Apps, identidad administrada propia |
| URL de los flujos de Teams | Secrets Manager (solo el gateway) | Secret Manager con CMEK (solo el gateway) | Key Vault propio del gateway (el agente no tiene rol) |
| Tareas | EventBridge Scheduler + Lambda | Cloud Scheduler (mensaje al agente) | Container Apps Jobs |

**Por qué un gateway y no solo el canal nativo de Teams:**
- Snowflake publica Cortex Agents en Teams y Microsoft 365 Copilot, y es un buen primer piloto (`snowflake/README.md`, sección 7).
- El gateway agrega verificación de cifras, el ciclo de comentarios hacia consultas verificadas, compartir con confirmación y auditoría en su nube.
- Ambos usan el mismo agente y las mismas políticas.

## Resultado con los datos de ejemplo

`make local-cycle` recorre el flujo con la cuenta simulada (fecha de referencia lunes 30 de noviembre de 2026):

- **"¿Cómo va el cumplimiento de cuota de este mes por territorio?"** según quién pregunta:
  - José, vendedor de Santo Domingo Norte, ve solo su territorio (103.2 %).
  - Ana, supervisora de Metro, ve Santo Domingo Este (76.9 %) y Norte.
  - El gerente nacional ve los cinco.
- **Margen por zona:** a José le sale nulo por el enmascaramiento, y la respuesta lo dice.
- **"¿Cuál fue la venta neta total el mes pasado?":** el agente simulado agrega "un 12.3 % más que el mes anterior", que no está en los resultados. La respuesta queda marcada y no se puede compartir. José la reporta como incorrecta, y queda como candidata a consulta verificada para BI.
- **Compartir:** José comparte en `ventas-metro` la lista de clientes con caída, que sí está verificada, tras confirmar.
- **Resumen semanal**, últimas 4 semanas contra las 4 anteriores, umbral 20 %:
  - Metro: Colmado La Esquina, 296 a 159 cajas (-46.3 %).
  - Norte: Supermercado El Cibao, 1154 a 743 (-35.6 %).
  - Este: Hotel Bahía, 482 a 228 (-52.7 %).
  - Colmado Pontón (-12 %) no entra.
  - El modelo grabado inventa un total en el primer intento; el código pide corregir.

`make test` (17 pruebas) y `make eval` (exactitud, verificación, acceso y resumen en 1.0) lo verifican en CI.

## Seguridad

| Riesgo | Control |
| --- | --- |
| Un vendedor ve otros territorios | Política de acceso por fila en las tablas (falla cerrada, también para administradores); la vista semántica y el agente la heredan. El gateway no amplía nada: usa el token de la persona. |
| Datos sensibles | Enmascaramiento: teléfono solo para BI; costo y margen para supervisores, BI y servicio. |
| Robo o abuso de tokens | El gateway no guarda el token, no lo registra y lo envía solo a `SNOWFLAKE_ACCOUNT_URL` (https). Exige audiencia del recurso de Snowflake, alcance `session:role-any`, inquilino y `upn`. Snowflake lo vuelve a validar. Los roles administrativos están bloqueados para estos tokens. |
| Respuestas plausibles pero incorrectas | Vista semántica con métricas oficiales y consultas verificadas; verificación de cifras en cada respuesta; comentarios hacia BI; evaluación con 100 preguntas tras cada cambio. |
| Acciones no deseadas | Compartir exige respuesta verificada, canal permitido y confirmación de la misma persona antes de 24 horas. Ninguna acción es herramienta del modelo. |
| Credenciales de servicio | No existen: WIF con la identidad de la nube. Las URL de Teams las lee solo el gateway; en Azure, en un Key Vault donde el agente no tiene rol. |
| La cuenta simulada en producción | Sin `SNOWFLAKE_ACCOUNT_URL` ni `SNOWFLAKE_ACCOUNT`, el código usa la cuenta simulada solo con `AGENT_CLOUD=local`; en una nube falla cerrado. |
| Costos crecientes | Warehouse XSMALL con suspensión, monitor de créditos, presupuesto de tiempo y tokens del agente, concurrencia limitada del gateway y créditos por pregunta en el reporte. |
| Exposición pública del gateway | JWT obligatorio en `/api/*`. En producción, ponga un WAF delante: CloudFront + AWS WAF, balanceador con Cloud Armor o Front Door con WAF. |
| Trazabilidad | `snow/audit/` y `snow/requests/` (usuario, pregunta, SQL, verificación), `USO_AGENTE` y `QUERY_HISTORY` en Snowflake. |

## Fase 0. Descubrimiento (2 semanas)

### 0.1 Prueba local
```bash
cd cases/25-snowflake-sales
python -m venv .venv && source .venv/bin/activate
pip install -e "../../platform/agentkit[dev]" -e ".[dev]"
make test          # 17 pruebas: acceso por territorio, enmascaramiento, verificación, gateway, tokens, compartir, resumen, uso, despliegue
make eval          # exactitud, verificación, acceso y resumen
make local-cycle   # revise .data/snow/requests/, audit/, weekly/ y snowflake/semantica/candidatas.yaml
make snowflake-plan SNOW_ARGS="--datos-ejemplo"   # SQL que se ejecutará en Snowflake
```
Para probar un runtime en local, instale las dependencias de una sola nube (`pip install -r requirements-aws.txt`, por ejemplo); las tres juntas hacen que pip tarde mucho en resolver versiones.

### 0.2 Preguntas, métricas y acceso
1. Recoja 100 preguntas reales de gerentes y vendedores con la respuesta correcta validada por BI. Ese es el golden set de `make eval-live` (formato de `evals/golden_set.sample.jsonl`).
2. Acuerde con finanzas las definiciones de `snowflake/semantica/ventas.yaml` (venta neta, volumen, margen, cumplimiento, clientes con compra).
3. Mapee las tablas fuente a las columnas de `02_tablas.sql` (o cree vistas con esos nombres) y documente quién ve qué territorio.
4. Ajuste `sample_data/snow/config/asistente.yaml`:
   - umbral de caída y semanas del resumen;
   - canales de Teams permitidos;
   - nombres del agente y de la vista semántica si los cambió.

## Fase 1. MVP (3 a 4 semanas)

Los valores secretos se cargan desde archivos que usted crea con un editor (no con `echo` ni en la línea de comandos, para que no queden en el historial ni en la lista de procesos) y que borra al terminar (`shred -u <archivo>`).

### 1.1 Snowflake y Entra ID
Siga `snowflake/README.md`, secciones 1 a 4:
1. Objetos de Snowflake.
2. Recurso de Snowflake en Entra ID, con el ámbito `session:role-any` y asignación requerida al grupo del piloto.
3. External OAuth.
4. Usuarios del piloto y territorios.

Luego evalúe en Snowsight (AI & ML > Agents > ASISTENTE_VENTAS) con las 100 preguntas. El objetivo es más del 90 % de exactitud de resultado. Cada error se corrige en la vista semántica (sinónimos, instrucciones o una consulta verificada) y se vuelve a desplegar con `--solo semantica,agente`.

### 1.2 AWS
```bash
make package-scheduler-aws
cd infra/terraform/aws && cp terraform.tfvars.example terraform.tfvars   # modelos, snowflake_account, entra_tenant_id, snowflake_app_id_uri
terraform init && terraform apply -target=module.base
export ECR_URL=$(terraform output -raw ecr_repository_url) BUCKET=$(terraform output -raw bucket_name)
cd ../../.. && make build-aws push-aws build-gateway-aws push-gateway-aws TAG=v1 && make upload-aws
cd infra/terraform/aws && terraform apply -var image_tag=v1
aws secretsmanager put-secret-value --secret-id $(terraform output -raw teams_webhooks_secret_arn) \
  --secret-string file://teams-webhooks.json     # {"ventas-metro":"https://...", ...}; luego shred -u teams-webhooks.json
cd ../../.. && python scripts/deploy_snowflake.py --account <org>-<cuenta> --user <admin> --solo servicio \
  --wif aws --wif-valor $(cd infra/terraform/aws && terraform output -raw runtime_role_arn)
```
- **Consola:**
  - Lambda > `snowflake-sales-dev-gateway` > Configuración > Variables de entorno: `SNOWFLAKE_ACCOUNT_URL` y `ENTRA_AUDIENCE` = URI del recurso de Snowflake.
  - EventBridge > Scheduler: `snow-dev-weekly` y `snow-dev-usage`.
  - Bedrock AgentCore > Runtimes > `snowflake_sales_dev` > Variables: `SNOWFLAKE_WIF_PROVIDER=AWS`.
- **Prueba de WIF:** `aws bedrock-agentcore invoke-agent-runtime ... --payload '{"action":"weekly"}'`. Debe crear `snow/weekly/<fecha>/resumen.json`. Si falla con "workload identity", revise que el ARN del usuario de servicio sea el del rol, no el de la sesión.
- **Alternativa CDK:**
  ```bash
  cdk deploy -c env=dev -c model_id=... -c fast_model_id=... -c model_arns=... -c snowflake_account=<org>-<cuenta> \
    -c entra_tenant_id=<inquilino> -c snowflake_app_id_uri=api://snowflake-ventas
  ```
  Use la salida `RuntimeRoleArn` para el usuario de servicio y `TeamsWebhooksSecretArn` para el secreto.

### 1.3 Google Cloud
```bash
make package-gcp
cd infra/terraform/gcp && cp terraform.tfvars.example terraform.tfvars
terraform init && terraform apply -target=module.base
export AR_REPO=$(terraform output -raw artifact_registry) BUCKET=$(terraform output -raw bucket_name)
gcloud auth configure-docker ${AR_REPO%%/*}
cd ../../.. && make build-gateway-gcp TAG=v1 && make upload-gcp
cd infra/terraform/gcp && terraform apply -var gateway_image_tag=v1
gcloud secrets versions add $(terraform output -raw teams_webhooks_secret) --data-file=teams-webhooks.json && shred -u teams-webhooks.json
cd ../../.. && python scripts/deploy_snowflake.py --account <org>-<cuenta> --user <admin> --solo servicio \
  --wif gcp --wif-valor $(cd infra/terraform/gcp && terraform output -raw agent_service_account_unique_id)
```
- **Consola:**
  - Cloud Run > `snowflake-sales-dev-gateway` > Variables y secretos.
  - Cloud Scheduler: `snow-dev-weekly` y `snow-dev-usage`.
  - Agent Platform > Agent Engine > `snowflake-sales-dev` > Playground: "Ejecuta weekly_run".
- El `uniqueId` es numérico. El correo de la cuenta de servicio no sirve para WIF.

### 1.4 Azure
```bash
cd infra/terraform/azure && cp terraform.tfvars.example terraform.tfvars && terraform init
terraform apply -target=module.base -target=azurerm_container_registry.acr
export ACR_NAME=$(terraform output -raw acr_login_server | cut -d. -f1)
cd ../../.. && make build-azure push-azure build-gateway-azure TAG=v1
make upload-azure STORAGE_ACCOUNT=$(cd infra/terraform/azure && terraform output -raw storage_account_url | cut -d/ -f3 | cut -d. -f1) CONTAINER=agent-data
cd infra/terraform/azure && terraform apply -var image_tag=v1 -var gateway_image_tag=v1 -var 'secret_officer_object_ids=["<su object id>"]'
az keyvault secret set --vault-name $(terraform output -raw gateway_vault_name) -n teams-webhooks --file teams-webhooks.json && shred -u teams-webhooks.json
python ../../../scripts/register_hosted_agent.py --endpoint $(terraform output -raw foundry_project_endpoint) \
  --image $(terraform output -raw acr_login_server)/snowflake-sales:v1 --model principal --fast-model rapido \
  --storage-url $(terraform output -raw storage_account_url) --env dev \
  $(terraform output -json hosted_agent_extra_env | python -c "import json,sys; print(' '.join(f'--extra-env {k}={v}' for k,v in json.load(sys.stdin).items()))")
cd ../../.. && python scripts/deploy_snowflake.py --account <org>-<cuenta> --user <admin> --solo servicio --wif azure --entra-tenant <inquilino> \
  --wif-valor $(cd infra/terraform/azure && terraform output -raw agent_identity_principal_id) \
  --wif-adicional foundry=$(cd infra/terraform/azure && terraform output -raw foundry_principal_id)
```
- **Antes de WIF en Azure:** el administrador de Entra ID da consentimiento a la aplicación multiinquilino de Snowflake (`snowflake/README.md`, sección 5).
- **Consola:**
  - Container Apps > `ca-snowflake-sales-dev` > Contenedores > Variables de entorno.
  - Trabajos `job-snow-weekly-dev` y `job-snow-usage-dev` > Historial de ejecuciones.
  - Key Vault del gateway > Control de acceso: solo la identidad `id-snowflake-sales-dev-gateway` (lectura) y quien carga las URL.
- **Alternativa Bicep:**
  ```bash
  az deployment group create -g rg-snowflake-sales-dev -f infra/bicep/main.bicep -p infra/bicep/main.bicepparam
  ```
  Use las salidas `agentIdentityPrincipalId`, `foundryPrincipalId` y `gatewayVaultName`.

### 1.5 Prueba de humo
```bash
G=<gateway_url>
TOKEN=$(az account get-access-token --scope api://snowflake-ventas/session:role-any --query accessToken -o tsv)
curl -s $G/healthz                                                          # 200
curl -s -o /dev/null -w '%{http_code}\n' -X POST $G/api/ask                 # 401 sin token
curl -s -X POST -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
  -d '{"question":"¿Cómo va el cumplimiento de cuota de este mes?"}' $G/api/ask | python -m json.tool
```
- Para que la CLI de Azure pida el token, agregue `04b07795-8ddb-461a-bbee-02f9e1bf7b46` como aplicación cliente autorizada del recurso de Snowflake, solo en el piloto.
- Revise que la respuesta traiga `sql`, `tables` y `verified`, y que un vendedor vea solo su territorio.
- Gateway local con la cuenta simulada: `make run-gateway-local` con `ENTRA_TENANT_ID` y `ENTRA_AUDIENCE` del recurso. El `upn` de su token debe estar en `sample_data/snow/usuarios.csv` o en su copia.

**Criterios de salida del MVP:**
- más del 90 % de exactitud en las 100 preguntas;
- 100 % en las pruebas por rol (`snowflake/README.md`, sección 6);
- cero respuestas compartidas sin verificar.

## Fase 2. Piloto (4 a 6 semanas)

1. **Copilot Studio** > Crear agente `Asistente de ventas` > Herramientas > Agregar > Conector personalizado > Importar `integrations/openapi.yaml`.
   - Autenticación: OAuth 2.0 con Entra ID, con la aplicación cliente de `snowflake/README.md`, sección 2.5, y el ámbito `api://snowflake-ventas/session:role-any`.
2. **Temas:**
   - Preguntas libres: `AskSales`, mostrando la tarjeta.
   - Al enviar la tarjeta: `AnswerFeedback`, `ProposeShare` y `ConfirmShare`.
   - Para supervisores: "Resumen de mi zona", con `MyWeeklySummary`.
3. **Publicación:** canal Teams y Microsoft 365 Copilot para 20 a 40 usuarios del grupo piloto.
4. **Acceso:** active las políticas por territorio con usuarios reales y repita las pruebas por rol con personas de cada función.
5. **Cada semana:** `make feedback-candidates DATA_ROOT=<copia de snow/feedback>`. BI corrige la SQL, la prueba con su rol, la mueve a `verified_queries`, despliega `--solo semantica,agente` y corre `make eval-live`.
6. **Medición** (`usage_report` y `snow/reports/`):
   - preguntas por usuario y usuarios activos semanales;
   - porcentaje de respuestas verificadas y exactitud reportada;
   - créditos por pregunta;
   - solicitudes a BI evitadas, que mide BI con su sistema de tickets.

## Fase 3. Producción (3 a 4 semanas)

- [ ] WAF delante del gateway y `env=prod` (instancias mínimas en 1, protección contra borrado, estado remoto de Terraform).
- [ ] Monitor de créditos con la cuota real y alertas a finanzas; warehouse dedicado (no compartido con otros procesos).
- [ ] Evaluación continua: `make eval-live` en CI tras cada cambio de la vista semántica o del agente, con PAT de usuarios de prueba (`snowflake/README.md`, sección 6).
- [ ] SCIM de Entra ID a Snowflake y carga automática de `ACCESO_TERRITORIO` desde el sistema de territorios.
- [ ] Retención de `snow/requests/` y `snow/audit/` según su política (contienen preguntas y respuestas, no el token).
- [ ] Revisión trimestral de usuarios con `ACCESO_TOTAL` y de quién puede invocar el runtime de BI.

## Fase 4. Escala

- Nuevos dominios (inventario, finanzas) con su propia vista semántica y una herramienta más en el agente.
- Análisis de fondo con la API asíncrona de Cortex Agents (`background: true`, hasta 6 horas), por ejemplo la revisión mensual de todas las cuentas en riesgo.
- Exponer el agente a otros agentes corporativos por MCP o A2A, con el mismo patrón de token por persona.

## Acceso de usuarios (Entra ID)

| Quién | Cómo |
| --- | --- |
| Vendedores, supervisores y gerencia | Gateway con su token de Entra ID para el recurso de Snowflake (asignación requerida al grupo del piloto). Snowflake decide qué ven. |
| BI y operaciones comerciales | Además, el runtime del agente: `bi_query` ve todos los territorios, así que se asigna solo a ellos. |

| Nube | Configuración del runtime |
| --- | --- |
| AWS | Asigne `snowflake-sales-<env>-invoke` (salida `invoke_policy_name`) al grupo de BI en `platform/infra/terraform/identity/aws-identity-center`. Para leer resúmenes y reportes: `invoker_read_prefixes = ["snow/weekly/", "snow/reports/"]`. |
| Google Cloud | `invoker_members` con `principalSet://iam.googleapis.com/locations/global/workforcePools/<pool>/group/<id-grupo-entra>`. |
| Azure | `invoker_group_object_ids` e `invoker_read_prefixes`; en Bicep, `invokerGroupObjectIds` e `invokerReadPrefixes`. |

Este caso tiene tareas programadas: en AWS use la ruta A (IAM Identity Center). El autorizador JWT (ruta B) desactiva SigV4 y las tareas no podrían invocar el runtime; `access.tf` lo impide con una precondición.

## Runbook

| Síntoma | Causa | Solución |
| --- | --- | --- |
| 401 "el token no trae el alcance de Snowflake" | El cliente pidió un token para otra API | Pida el ámbito `api://<recurso>/session:role-any`. |
| 401 "pida que su usuario esté mapeado" | No existe un usuario de Snowflake con `LOGIN_NAME` = su UPN | Créelo (`snowflake/README.md`, sección 4) o provisione por SCIM. |
| 403 "su rol no puede usar el asistente" | El rol predeterminado no tiene `USAGE` en el agente o en sus herramientas | Asigne `VENTAS_VENDEDOR` o `VENTAS_SUPERVISOR` como rol predeterminado. |
| "No hay datos para su acceso" | El usuario no tiene filas en `ACCESO_TERRITORIO` | Agregue sus territorios; la política falla cerrada a propósito. |
| 503 "warehouse suspendido" | El monitor de créditos llegó al 100 % | Revise el consumo (`CREDITOS_WAREHOUSE`) y suba la cuota o espere al mes siguiente. |
| Respuestas con cifras sin respaldo frecuentes | Métrica ambigua o falta una consulta verificada | Revise las candidatas de `make feedback-candidates` y agregue la consulta verificada. |
| El resumen semanal falla con "workload identity" | El usuario de servicio no coincide con la identidad del runtime | AWS: ARN del rol; GCP: uniqueId; Azure: object id y consentimiento de la app de Snowflake. Vuelva a crear el usuario. |
| El resumen semanal sale vacío para un supervisor | `TERRITORIOS.supervisor_login` no coincide con su UPN | Corrija la columna; el gateway busca el resumen por el UPN del token. |
| Compartir falla con "Teams respondió 4xx" | El flujo de Workflows se borró o la URL cambió | Regenere el flujo y actualice el secreto con la misma clave del canal. |
| El reporte mensual viene sin créditos | Las vistas de `ACCOUNT_USAGE` tardan hasta una hora o faltan permisos | Verifique `09_monitoreo.sql` y los permisos de `VENTAS_SERVICIO` sobre `MONITOREO`. |

## Costos

El agente cobra por uso: tokens del modelo, tiempo de ejecución del runtime y almacenamiento. Estos recursos del caso cobran aunque nadie use el agente:

| Nube | Recursos con costo aunque no haya uso |
| --- | --- |
| AWS | Llave de KMS del caso (cobro mensual por llave); Repositorio de ECR (almacenamiento de imágenes); Secretos de Secrets Manager (cobro mensual por secreto) |
| Google Cloud | Llave de Cloud KMS del caso (cobro mensual por versión de llave); Repositorio de Artifact Registry (almacenamiento); Secretos de Secret Manager (cobro mensual por versión activa); Gateway de Cloud Run (una instancia siempre activa solo en prod) |
| Azure | Container Registry Standard (cobro diario mientras exista); Log Analytics y Application Insights (cobro por datos ingeridos); Gateway de Container Apps (una réplica siempre activa solo en prod) |

Antes de desplegar, calcule el costo en su región con la calculadora oficial de cada nube ([AWS](https://calculator.aws/), [Google Cloud](https://cloud.google.com/products/calculator), [Azure](https://azure.microsoft.com/pricing/calculator/)). Al terminar una prueba, elimine lo desplegado (sección Limpieza).

## Limpieza

Fuera de prod, los buckets, el repositorio de imágenes y las llaves se eliminan con el despliegue. En prod están protegidos a propósito: vacíe los buckets y quite la protección antes de eliminar.

- **Terraform:** desde `infra/terraform/<nube>`, `terraform destroy` con el mismo `terraform.tfvars` que usó para desplegar.
- **CDK:** desde `infra/cdk`, `cdk destroy` con los mismos parámetros `-c` que usó en `cdk deploy`.
- **Bicep:** `az group delete -n <grupo>` (por ejemplo `rg-snowflake-sales-dev`). El Key Vault y la cuenta de Foundry quedan en eliminación temporal; si va a desplegar de nuevo en el mismo grupo, púrguelos con `az keyvault purge --name <kv>` y `az cognitiveservices account purge -g <grupo> -l <región> -n <cuenta>`.
- **Secretos de AWS:** quedan 7 días en recuperación. Para desplegar de nuevo con el mismo nombre antes de ese plazo, restáurelos o bórrelos con `aws secretsmanager delete-secret --force-delete-without-recovery --secret-id <arn>`.

Requisitos de las herramientas (Terraform, CDK, Docker con ARM64): ver «Requisitos previos» en el [README raíz](../../README.md#requisitos-previos).
