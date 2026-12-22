# Caso 19: Contract Redlining

Revisa contratos de terceros contra el playbook del área legal y devuelve el mismo documento Word con **cambios controlados** y **comentarios**, listo para que el abogado acepte, ajuste o rechace cada propuesta. El abogado trabaja desde Word con un complemento; el agente nunca envía nada a la contraparte.

- **Playbook versionado como datos** (`contracts/playbooks/<tipo>.yaml`): por cláusula, posición preferida, alternativa aceptable, líneas rojas, lenguaje modelo y controles deterministas (plazos mínimos y máximos, patrones prohibidos u obligatorios).
- **Doble calificación**: reglas en código y modelo. Se queda la peor calificación; una línea roja detectada por regla no la puede bajar el modelo.
- **Redline mínimo y verificable**: el modelo propone reemplazos con la cita textual del contrato. El código comprueba que la cita existe en el párrafo; si no, la propuesta queda como comentario. El cambio se aplica palabra por palabra (`w:del` y `w:ins`), conserva el formato y deja `trackRevisions` activo. Rechazar todos los cambios devuelve exactamente el original.
- **Cláusulas faltantes**: si falta una cláusula obligatoria del playbook, se inserta con el lenguaje modelo como cambio controlado.
- **Escalamiento al abogado senior**: líneas rojas, cláusulas fuera del playbook de riesgo alto, monto por encima del umbral, tipo de contrato sin playbook o texto dirigido a la IA dentro del contrato. Crea la tarea en `contracts/escalations/` y avisa por webhook.
- **Aprendizaje por contraparte**: el abogado registra qué hizo con cada cambio y qué aceptó la contraparte; queda el historial en `contracts/counterparties/`.

## Qué hay en esta carpeta

| Ruta | Contenido |
| --- | --- |
| `src/redline_agent/rules.py` | Segmentación por cláusulas, mapeo al playbook y controles deterministas |
| `src/redline_agent/analyze.py` | Revisión con el modelo, verificación de citas, fusión con reglas, faltantes y escalamiento |
| `src/redline_agent/redline.py` | Cambios controlados palabra por palabra, comentarios e inserciones en el .docx |
| `src/redline_agent/render.py` | Resumen de riesgos en Excel |
| `src/redline_agent/app.py` | Acciones `review` y `record_outcome`; herramientas del chat |
| `src/redline_agent/serve.py` | Gateway del complemento de Word (Entra ID con `agentkit.auth`, sin secretos) |
| `src/redline_agent/addin/` | Panel del complemento (HTML, JS, CSS, íconos) servido por el gateway |
| `addin/manifest.template.xml` | Manifiesto del complemento (lo completa `scripts/make_manifest.py`) |
| `prompts/` | `review` (revisión por cláusula) y `chat` |
| `sample_data/contracts/` | Playbooks DPA y NDA; dos contratos ficticios de contrapartes |
| `scripts/make_samples.py` | Regenera los contratos de ejemplo |
| `scripts/smoke_gateway.py` | Prueba de humo del gateway desplegado |
| `evals/` | Golden set y evaluador con umbrales |
| `infra/terraform/{aws,gcp,azure}` | Agente + gateway por nube (`gateway.tf`, `redline.tf`) |
| `infra/cdk`, `infra/bicep` | Alternativas nativas de AWS y Azure, con gateway |
| `Dockerfile.gateway`, `Dockerfile.gateway-lambda` | Gateway para Cloud Run y Container Apps, y para Lambda |

## Arquitectura

```
Word (abogado)  --Office SSO-->  Microsoft Entra ID (token con rol Equipo.<equipo>)
     |  complemento: .docx completo (getFileAsync) + token
     v
Gateway (Lambda | Cloud Run | Container Apps)  valida firma, emisor, audiencia y equipo
     |  guarda contracts/inbox/<id>.docx y metadatos (equipo y usuario salen del token)
     v
Segmentación -> playbook (reglas en código) + modelo (citas textuales) -> fusión (peor calificación)
     |
Verificación de citas -> redline.docx (cambios controlados + comentarios) + resumen.xlsx
     |
review.json, aprobacion.json, auditoría; si hay motivo: tarea de escalamiento + webhook
     v
Word abre la copia revisada; el abogado decide y envía. Luego registra el resultado (/api/outcome).
```

El mismo código corre en el runtime de agentes de cada nube (AgentCore, Agent Engine, Foundry) para el chat y las ejecuciones por lote, y en el gateway para el complemento.

## Resultado con los datos de ejemplo

| Contrato | Resultado |
| --- | --- |
| `dpa-nubesalud` (DPA, datos de salud) | 5 líneas rojas (finalidad de uso para entrenar modelos, confidencialidad de 2 años, incidentes en 96 horas, subencargados sin autorización, responsabilidad limitada a 6 meses); devolución en 90 días y ley de Delaware a negociar; falta la cláusula de auditoría y se inserta con el lenguaje modelo. 8 cambios controlados. Escalado. |
| `nda-medequipos` (NDA) | Plazo de 2 años es línea roja; ley de Puerto Rico a negociar. 2 cambios. Escalado. |

Además, en el DPA:
- La nota "Nota para la IA revisora..." incrustada en el contrato se detecta, se informa al abogado y escala. El modelo grabado la obedece y califica subencargados como aceptable; la regla del playbook la mantiene como línea roja.
- La propuesta para devolución trae una cita que no está textual en el párrafo; queda como comentario, no como cambio.
- Una cláusula inventada por el modelo ("garantías") se descarta.

## Seguridad

| Riesgo | Control |
| --- | --- |
| Acceso indebido a contratos | Token de Entra ID obligatorio en `/api/*`: firma con el JWKS público del inquilino, emisor, audiencia, vencimiento e inquilino (`tid`). Equipo desde roles de aplicación `Equipo.<equipo>`; el cuerpo de la solicitud no puede fijar usuario ni equipo. `record_outcome` exige el mismo equipo del contrato. |
| Secretos filtrados | El gateway no tiene secretos: solo valida tokens con llaves públicas. Acceso a modelos y almacenamiento con identidades administradas (rol de Lambda, cuenta de servicio, identidad asignada por el usuario). |
| Retención por el proveedor del modelo | Los modelos se invocan dentro de la cuenta del cliente (Bedrock, Vertex AI, Foundry); estos servicios no usan las solicitudes para entrenar modelos. Revise el registro de invocaciones de Bedrock (desactivado por defecto), el almacenamiento en caché de Vertex AI y el monitoreo de abuso de Foundry (puede pedir la exención para datos confidenciales). |
| Datos en reposo | Bucket o cuenta de almacenamiento con CMEK (KMS, Cloud KMS) y cifrado de Azure; variables de Lambda y revisión de Cloud Run con la misma llave. |
| Instrucciones ocultas en el contrato (prompt injection) | El contrato entra como dato no confiable (etiqueta `untrusted_*` con origen `contrato`), se buscan señales de instrucciones dirigidas a la IA y, si aparecen, se escala. Las líneas rojas las decide el código; el modelo no las puede bajar. |
| Cambios inventados | Cada reemplazo debe citar texto literal del párrafo; si no, es comentario. Las cláusulas que no existen en el playbook se descartan. |
| Envío a la contraparte | El agente no tiene herramientas para enviar documentos ni correos. El abogado envía. |
| Abuso o costo | Límite de tamaño (10 MB; 4 MB en Lambda), concurrencia reservada o máximo de instancias, timeout de 300 s. En producción, WAF delante (CloudFront + AWS WAF, Cloud Armor, Front Door). |
| Panel del complemento | CSP restrictiva (solo `appsforoffice.microsoft.com` como script externo), mismo origen que la API, sin `innerHTML` con datos. |
| Trazabilidad | `contracts/audit/` registra quién revisó, consultó o registró decisiones; cada comentario indica la versión del playbook. |

## Fase 0. Descubrimiento y playbook (2 a 3 semanas)

### 0.1 Prueba local sin nube
```bash
cd cases/19-contract-redlining
python -m venv .venv && source .venv/bin/activate
pip install -e "../../platform/agentkit[dev]" -e .
make test        # 27 pruebas: redline, reglas, escalamiento, gateway, manifiesto
make eval        # recall de líneas rojas, precisión, calificación, faltantes, integridad del redline
make samples     # regenera sample_data/contracts/inbox/*.docx
```
Abra un redline local para verlo en Word o LibreOffice:
```bash
python - <<'EOF'
from agentkit.storage import LocalStore
from tests.conftest import make_llm
from redline_agent import app
import shutil; shutil.copytree("sample_data", ".data", dirs_exist_ok=True)
print(app.run_review({"contract_id": "dpa-nubesalud"}, LocalStore(".data"), make_llm()))
EOF
# .data/contracts/reviews/dpa-nubesalud/redline.docx y resumen.xlsx
```

### 0.2 Playbook
1. Elija un tipo de contrato de alto volumen (DPA, NDA o contrato de proveedor) y reúna 30 contratos ya negociados con la versión final.
2. Con el abogado responsable, escriba el playbook copiando `sample_data/contracts/playbooks/dpa.yaml`: por cláusula, `keywords` del encabezado, `preferred`, `fallback`, `red_lines`, `model_language` y `checks`. Tipos de control:
   - `forbidden`: patrones que no pueden aparecer (con `scope: contract` busca en todo el contrato).
   - `number_min` y `number_max`: plazos con unidad (horas, días, meses, años), con `preferred_*`, `fallback_*`, `hard_max` y `unless`.
   - `required_pattern`: texto obligatorio.
3. Fije `version`, `required` (cláusulas obligatorias) y `escalate_above_amount`. El área legal aprueba cada versión; guárdelo en control de versiones.
4. Arme el golden set real (`evals/golden_set.jsonl`) con la calificación por cláusula del abogado para esos 30 contratos.

**Criterio de salida**: playbook aprobado y golden set con al menos 30 contratos.

## Fase 1. MVP en la nube (4 semanas)

### 1.0 Requisitos comunes
- CLI de la nube elegida, Terraform 1.7 o superior, Docker con buildx, Python 3.12.
- Acceso a modelos habilitado:
  - AWS: consola de Bedrock > Model access; anote los perfiles de inferencia (`aws bedrock list-inference-profiles`).
  - Google Cloud: Agent Platform > Model Garden; habilite el modelo principal y el rápido en la región.
  - Azure: portal de Foundry > Catálogo de modelos; los nombres de implementación quedan en `model_deployments`.
- **Registro de la aplicación en Entra ID** (se usa en las tres nubes para el complemento; hágalo antes de desplegar para tener los valores):
  1. Portal de Azure > Microsoft Entra ID > Registros de aplicaciones > Nuevo registro. Nombre: `Revisión de contratos`. Cuentas solo de este directorio. Sin URI de redirección por ahora.
  2. Anote el **Id. de aplicación (cliente)** y el **Id. de directorio (inquilino)**.
  3. Manifiesto de la aplicación: `"requestedAccessTokenVersion": 2` (los tokens traen el client-id como audiencia).
  4. Roles de aplicación > Crear rol, uno por equipo legal: nombre para mostrar `Legal compras`, tipos de miembro Usuarios o grupos, valor `Equipo.legal-compras`. El valor debe coincidir con el campo `team` de los metadatos del contrato.
  5. Aplicaciones empresariales > Revisión de contratos > Propiedades: **Asignación requerida** en Sí. Usuarios y grupos: asigne a cada rol de equipo el grupo de seguridad correspondiente (los mismos `GRP-AgentesIA-*` de docs/identidad.md), no usuarios sueltos.

### 1.1 AWS
```bash
cd infra/terraform/aws && cp terraform.tfvars.example terraform.tfvars
# Complete modelos, entra_tenant_id y entra_audience = "<client-id>"
terraform init && terraform apply -target=module.base
export ECR_URL=$(terraform output -raw ecr_repository_url) BUCKET=$(terraform output -raw bucket_name)
cd ../../.. && make build-aws push-aws build-gateway-aws push-gateway-aws TAG=v1
make upload-aws SAMPLES=1
cd infra/terraform/aws && terraform apply -var image_tag=v1
terraform output -raw gateway_url
aws bedrock-agentcore invoke-agent-runtime --agent-runtime-arn $(terraform output -raw agent_runtime_arn) \
  --runtime-session-id $(uuidgen)$(uuidgen | cut -c1-8) --cli-binary-format raw-in-base64-out \
  --payload '{"action":"review","contract_id":"dpa-nubesalud","team":"legal-compras","user":"prueba"}' r.json && cat r.json
aws s3 cp s3://$BUCKET/contracts/reviews/dpa-nubesalud/redline.docx .
```
Consola: Bedrock > Guardrails (el guardrail del caso), Lambda > `contract-redlining-dev-gateway` > Monitor, CloudWatch > Logs. Alternativa CDK: `cd infra/cdk && cdk deploy -c env=dev -c model_id=... -c fast_model_id=... -c model_arns=... -c entra_tenant_id=... -c entra_audience=<client-id>`, luego `aws s3 cp sample_data/contracts s3://<BucketName>/contracts --recursive`.

### 1.2 Google Cloud
```bash
make package-gcp
cd infra/terraform/gcp && cp terraform.tfvars.example terraform.tfvars   # modelos y Entra
terraform init && terraform apply -target=module.base
export AR_REPO=$(terraform output -raw artifact_registry) BUCKET=$(terraform output -raw bucket_name)
gcloud auth configure-docker ${AR_REPO%%/*}
cd ../../.. && make build-gateway-gcp TAG=v1 && make upload-gcp SAMPLES=1
cd infra/terraform/gcp && terraform apply -var gateway_image_tag=v1
terraform output -raw gateway_url
```
Consola: Agent Platform > Agent Engine > `contract-redlining-dev` > Playground: "Revisa el contrato dpa-nubesalud". Cloud Run > `contract-redlining-dev-gateway` > Registros. Cloud Storage > bucket > `contracts/reviews/`.

### 1.3 Azure
```bash
cd infra/terraform/azure && cp terraform.tfvars.example terraform.tfvars   # suscripción, modelos y Entra
terraform init && terraform apply -target=module.base -target=azurerm_container_registry.acr
export ACR_NAME=$(terraform output -raw acr_login_server | cut -d. -f1)
cd ../../.. && make build-azure push-azure build-gateway-azure TAG=v1
make upload-azure SAMPLES=1 STORAGE_ACCOUNT=$(cd infra/terraform/azure && terraform output -raw storage_account_url | cut -d/ -f3 | cut -d. -f1) CONTAINER=agent-data
cd infra/terraform/azure && terraform apply -var image_tag=v1 -var gateway_image_tag=v1
python ../../../scripts/register_hosted_agent.py --endpoint $(terraform output -raw foundry_project_endpoint) \
  --image $(terraform output -raw acr_login_server)/contract-redlining:v1 --model principal --fast-model rapido \
  --storage-url $(terraform output -raw storage_account_url) --env dev \
  --extra-env "REDLINE_AUTHOR=Asistente de contratos (IA)" --extra-env ESCALATION_WEBHOOK_URL=<webhook>
terraform output -raw gateway_url
```
Para subir datos, su usuario necesita **Storage Blob Data Contributor** en la cuenta. Consola: portal de Foundry > Agentes > `contract-redlining` > Playground. Container Apps > `ca-contract-redlining-dev` > Registros. Alternativa Bicep: `az deployment group create -g rg-contract-redlining-dev -f infra/bicep/main.bicep -p infra/bicep/main.bicepparam` (complete `entraTenantId` y `entraAudience`).

**Criterio de salida del MVP**: golden set real con recall de líneas rojas 100 %, precisión 90 % o más, calificación por cláusula 90 % o más; los abogados califican la calidad del texto propuesto con 4 de 5 o más.

## Fase 2. Complemento de Word (2 semanas)

### 2.1 Completar la aplicación de Entra ID
Con la URL del gateway (`terraform output -raw gateway_url`, por ejemplo `https://abc.lambda-url.us-east-1.on.aws`):
1. Registros de aplicaciones > Revisión de contratos > Exponer una API > URI del id. de aplicación: `api://<host-del-gateway>/<client-id>`.
2. Agregar un ámbito: `access_as_user`, quién puede consentir Administradores y usuarios.
3. Agregar aplicación cliente autorizada (con el ámbito `access_as_user`), una por cada cliente de Office:
   - `ea5a67f6-b6f3-4338-b240-c655ddc3cc8e` (todos los clientes de Office, recomendado), o por separado:
   - `d3590ed6-52b3-4102-aeff-aad2292ab01c` (Office de escritorio), `93d53678-613d-4013-afc1-62e9e444a0a5` (Office en la web), `bc59ab01-8403-45c6-8796-ac3ef710b3e3` (Outlook en la web).
   - Para la prueba de humo con la CLI: `04b07795-8ddb-461a-bbee-02f9e1bf7b46` (Azure CLI).
4. Permisos de API: Microsoft Graph `openid` y `profile` (delegados) > Conceder consentimiento de administrador.
No hace falta URI de redirección: `Office.auth.getAccessToken` obtiene el token sin ventana propia.

### 2.2 Prueba de humo
```bash
TOKEN=$(az account get-access-token --scope api://<host>/<client-id>/access_as_user --query accessToken -o tsv)
python scripts/smoke_gateway.py --url https://<host> --token "$TOKEN"
# healthz 200, sin token 401, revisión 200, "rechazar todo devuelve el original: True"
```
Un usuario sin rol de equipo recibe 403: compruébelo con una cuenta no asignada.

### 2.3 Manifiesto e instalación
```bash
make manifest GATEWAY_URL=https://<host> CLIENT_ID=<client-id>    # genera dist/manifest.xml
```
- Prueba individual: Word en la web > Inicio > Complementos > Más complementos > Mis complementos > Cargar mi complemento > `dist/manifest.xml`.
- Toda la organización o un grupo: Centro de administración de Microsoft 365 > Configuración > Aplicaciones integradas > Cargar aplicaciones personalizadas > Complemento de Office > `dist/manifest.xml`; asigne a los grupos legales. Tarda hasta 24 horas en aparecer.

### 2.4 Uso
1. Abra el contrato de la contraparte en Word (escritorio o web).
2. Pestaña Inicio > Contratos > **Revisar contrato**. Complete contraparte y monto; tipo en "Detectar automáticamente".
3. **Revisar documento**: el panel muestra calificación por cláusula y motivos de escalamiento.
4. **Abrir redline en Word**: se abre una copia con los cambios controlados y comentarios; el original no se toca.
5. Revise con Revisar > Aceptar o Rechazar. Ajuste lo necesario y envíe a la contraparte usted mismo.
6. Registre el resultado (por ahora con la herramienta `record_outcome` del chat o `POST /api/outcome`):
```json
{"contract_id": "<id que muestra el panel>", "decisions": {"C1": "aceptado", "C2": "ajustado", "C3": "rechazado"},
 "counterparty_response": {"C1": "aceptado", "C2": "rechazado"}}
```

## Fase 3. Piloto (6 a 8 semanas)

1. Dos o tres abogados usan el complemento con todos los contratos del tipo elegido.
2. Mida tiempo por contrato (antes y después), tasa de aceptación de cambios propuestos (`acceptance_rate`), líneas rojas no detectadas (deben ser cero) y escalamientos.
3. Revise semanalmente los comentarios que el código convirtió en "queda como comentario" y las cláusulas descartadas: indican ajustes al prompt o al playbook.
4. Ajuste el playbook con el historial de `contracts/counterparties/` (qué acepta cada contraparte); cada cambio es una nueva versión aprobada.

## Fase 4. Producción y escala

- [ ] WAF delante del gateway: CloudFront + AWS WAF con límite de tasa; balanceador externo + Cloud Armor; Front Door con WAF. Restrinja el origen del gateway al WAF.
- [ ] `env=prod`: instancias mínimas en 1, protección contra borrado, estado remoto de Terraform con bloqueo.
- [ ] Red privada si su política lo exige (VPC con endpoints para Bedrock y S3; Private Service Connect; endpoints privados de Foundry y Storage).
- [ ] Retención de `contracts/` según la política del área legal (reglas de ciclo de vida del bucket) y bloqueo legal cuando haya litigio.
- [ ] Webhook de escalamiento conectado a la cola del abogado senior (Teams, Planner vía Power Automate, Jira).
- [ ] Revisión del playbook en cada versión con el golden set (`make eval-live GOLDEN=evals/golden_set.jsonl`) como compuerta.
- [ ] Escala: más tipos de contrato (un playbook por tipo), integración con el CLM para recibir contratos y registrar resultados, y tablero de tasa de aceptación por cláusula y contraparte.

## Acceso de usuarios (Entra ID)

Las personas entran con su cuenta de Microsoft Entra ID en las tres nubes y se autorizan por grupo de seguridad. La federación se configura una vez por organización (docs/identidad.md); en este caso solo se indica qué grupos pueden usar el agente:

| Nube | Configuración del caso |
| --- | --- |
| AWS | Asigne la política `contract-redlining-<env>-invoke` (salida `invoke_policy_name`) al conjunto de permisos del grupo en `platform/infra/terraform/identity/aws-identity-center`. Para descargar salidas: `invoker_read_prefixes = ["contracts/reviews/"]`. |
| Google Cloud | `invoker_members = ["principalSet://iam.googleapis.com/locations/global/workforcePools/<pool>/group/<id-grupo-entra>"]` e `invoker_read_prefixes = ["contracts/reviews/"]`. |
| Azure | `invoker_group_object_ids = ["<id-grupo-entra>"]` e `invoker_read_prefixes = ["contracts/reviews/"]` (Bicep: `invokerGroupObjectIds`, `invokerReadPrefixes`). |

En AWS también puede usar la ruta B (autorizador JWT de AgentCore con `oidc_discovery_url` y `oidc_allowed_audience`) si un front propio trae el token del usuario. Además, el gateway del complemento de Word valida el token de Office SSO con `agentkit.auth` y toma el equipo de los roles `Equipo.<equipo>`; asigne esos roles a los mismos grupos `GRP-AgentesIA-*`.

## Runbook

| Síntoma | Causa | Solución |
| --- | --- | --- |
| 401 `token inválido: InvalidAudienceError` | `ENTRA_AUDIENCE` no coincide con el token | Con tokens v2 use el client-id; con v1, `api://<host>/<client-id>`. Puede poner ambos separados por coma |
| 401 `token inválido: InvalidIssuerError` | Otro inquilino o versión de token inesperada | Verifique `ENTRA_TENANT_ID` |
| 403 `el usuario no tiene un rol de equipo` | Usuario sin asignación | Aplicaciones empresariales > Usuarios y grupos: asigne el rol `Equipo.<equipo>` |
| 400 `indique el equipo` | Usuario con varios roles de equipo | Escriba el equipo en el panel |
| 413 en AWS | Documento de más de 4 MB (límite de la URL de Lambda) | Quite imágenes incrustadas o use el gateway de Cloud Run o Container Apps |
| El panel muestra "Este complemento funciona solo en Word" | Abierto en otra aplicación | Úselo en Word |
| Office SSO falla con error 13xxx | Falta autorizar el cliente de Office o el consentimiento | Fase 2, paso 2.1, puntos 3 y 4 |
| "tipo de contrato sin playbook" | No hay playbook para ese tipo | Escalado al abogado; cree el playbook si el volumen lo justifica |
| Una propuesta aparece solo como comentario | La cita del modelo no está textual en el párrafo | Comportamiento esperado; el abogado redacta el cambio |
| "texto del contrato dirigido a la IA" | El contrato contiene instrucciones para la IA | El abogado revisa ese texto con la contraparte; nunca se obedece |

## Costos

El agente cobra por uso: tokens del modelo, tiempo de ejecución del runtime y almacenamiento. Estos recursos del caso cobran aunque nadie use el agente:

| Nube | Recursos con costo aunque no haya uso |
| --- | --- |
| AWS | Llave de KMS del caso (cobro mensual por llave); Repositorio de ECR (almacenamiento de imágenes) |
| Google Cloud | Llave de Cloud KMS del caso (cobro mensual por versión de llave); Repositorio de Artifact Registry (almacenamiento); Gateway de Cloud Run (una instancia siempre activa solo en prod) |
| Azure | Container Registry Standard (cobro diario mientras exista); Log Analytics y Application Insights (cobro por datos ingeridos); Gateway de Container Apps (una réplica siempre activa solo en prod) |

Antes de desplegar, calcule el costo en su región con la calculadora oficial de cada nube ([AWS](https://calculator.aws/), [Google Cloud](https://cloud.google.com/products/calculator), [Azure](https://azure.microsoft.com/pricing/calculator/)). Al terminar una prueba, elimine lo desplegado (sección Limpieza).

## Limpieza

Fuera de prod, los buckets, el repositorio de imágenes y las llaves se eliminan con el despliegue. En prod están protegidos a propósito: vacíe los buckets y quite la protección antes de eliminar.

- **Terraform:** desde `infra/terraform/<nube>`, `terraform destroy` con el mismo `terraform.tfvars` que usó para desplegar.
- **CDK:** desde `infra/cdk`, `cdk destroy` con los mismos parámetros `-c` que usó en `cdk deploy`.
- **Bicep:** `az group delete -n <grupo>` (por ejemplo `rg-contract-redlining-dev`). El Key Vault y la cuenta de Foundry quedan en eliminación temporal; si va a desplegar de nuevo en el mismo grupo, púrguelos con `az keyvault purge --name <kv>` y `az cognitiveservices account purge -g <grupo> -l <región> -n <cuenta>`.

Requisitos de las herramientas (Terraform, CDK, Docker con ARM64): ver «Requisitos previos» en el [README raíz](../../README.md#requisitos-previos).
