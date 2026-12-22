# Identidad y acceso con Microsoft Entra ID en las tres nubes

Este documento define quién puede usar cada agente y con qué identidad opera cada agente. Aplica a los 25 casos y a los que se agreguen con `tools/scaffold_case.py`.

## Modelo

Hay dos identidades distintas y no se mezclan:

| Identidad | Para qué | Cómo se resuelve |
| --- | --- | --- |
| **Del agente** (carga de trabajo) | Llamar modelos, leer y escribir su almacenamiento, usar sus servicios | Una por caso y ambiente, creada por el módulo base: rol de IAM `<caso>-<env>-runtime` (AWS), cuenta de servicio `<caso>-<env>-agent` (Google Cloud), identidad administrada `id-<caso>-<env>` (Azure). Mínimo privilegio, sin secretos. |
| **De la persona** (usuario) | Invocar el agente, descargar sus salidas, aprobar | **Microsoft Entra ID como único proveedor de identidad** en las tres nubes. La autorización se da a **grupos de seguridad**, nunca a usuarios sueltos. |

```
                      Microsoft Entra ID (usuarios, grupos, MFA, acceso condicional)
                 /                         |                            \
     SAML + SCIM                    OIDC (ID token)                   nativo
   IAM Identity Center      Workforce Identity Federation        Entra ID (RBAC)
   conjunto de permisos      principalSet://.../group/<id>       rol en Foundry
   -> <caso>-<env>-invoke    -> roles/aiplatform.user             -> Azure AI User
          |                           |                                 |
   AgentCore Runtime              Agent Engine                   Foundry Agent Service
```

Ventajas: un solo lugar para altas, bajas, MFA y acceso condicional; la baja en Entra ID quita el acceso en las tres nubes; los auditores revisan grupos, no cuentas por nube.

### Grupos recomendados

Un grupo por audiencia de negocio y ambiente, por ejemplo `GRP-AgentesIA-Legal-Prod`, `GRP-AgentesIA-Finanzas-Prod`. Cada grupo recibe en cada caso solo lo que necesita. Use grupos de seguridad con miembros directos: el aprovisionamiento hacia AWS no expande grupos anidados.

## Qué ya está en cada caso

Cada caso trae `infra/terraform/<nube>/access.tf` (y el equivalente en CDK y Bicep):

| Nube | Variable | Qué crea |
| --- | --- | --- |
| AWS | (siempre) | Política administrada `<caso>-<env>-invoke` con `bedrock-agentcore:InvokeAgentRuntime` sobre ese runtime. Salida `invoke_policy_name`. |
| AWS | `invoker_read_prefixes` | Agrega lectura de esos prefijos del bucket y `kms:Decrypt` (descargar salidas). |
| AWS | `oidc_discovery_url`, `oidc_allowed_audience` | Autorizador JWT de AgentCore con Entra ID (ruta B, ver abajo). |
| Google Cloud | `invoker_members` | `roles/aiplatform.user` y `roles/serviceusage.serviceUsageConsumer` en el proyecto. El rol vale para todos los agentes y modelos del proyecto, así que use un proyecto por caso y ambiente. |
| Google Cloud | `invoker_read_prefixes` | Una carpeta administrada por prefijo con `roles/storage.objectViewer` (leer y listar dentro). |
| Azure | `invoker_group_object_ids` | `Azure AI User` en el recurso de Foundry. |
| Azure | `invoker_read_prefixes` | `Storage Blob Data Reader` en el contenedor con condición ABAC: ruta del blob para leer y prefijo de la solicitud para listar. |

Algunos casos agregan permisos de un rol de negocio además del uso. Por ejemplo, en el caso 20 el dueño del modelo es el único que publica modelos (política `lead-scoring-<env>-model-owner`, `model_owner_members` o `model_owner_group_object_ids`): el agente puede entrenar candidatos pero no publicarlos. En el caso 21, el editor aprueba y publica (política `writing-assistant-<env>-editor`, `editor_members` o `editor_group_object_ids`). En el caso 22, el dueño editorial aprueba lotes por muestreo y aplica retiros (política `programmatic-seo-<env>-owner`, `owner_members` u `owner_group_object_ids`): lee `seo/` y solo escribe en `seo/batches/`, `seo/pages/` y `seo/audit/`. En el caso 23, el editor registra la validación de citas de los invitados, aprueba, publica y retira autorizaciones (política `video-to-blog-<env>-editor`, `editor_members` o `editor_group_object_ids`). El mismo patrón cubre:
- caso 7: el supervisor de operaciones aprueba o rechaza el horario propuesto; al aprobar se congela el horario con su hash y se generan las notificaciones contra el último aprobado (política `staffing-assistant-<env>-supervisor`, `supervisor_members` o `supervisor_group_object_ids`; `scripts/supervisor.py`);
- caso 8: el dueño del contenido publica cursos (política `training-assistant-<env>-owner`, `owner_members` u `owner_group_object_ids`; `scripts/owner.py`);
- caso 9: el líder del SOC aprueba o rechaza la contención propuesta (política `infosec-agent-<env>-soc-lead`, `soc_lead_members` o `soc_lead_group_object_ids`; `scripts/soc_lead.py`);
- casos 15 y 17: el médico firma o rechaza reportes y notas, y en el 15 confirma laboratorios (política `<caso>-<env>-clinician`, `clinician_members` o `clinician_group_object_ids`; `scripts/clinician.py`). El rol clínico también crea recursos en el almacén FHIR, sin poder borrarlos. El Practitioner que firma sale de `config/profesionales.json` (identidad de la nube -> Practitioner), que mantiene el administrador clínico y que los médicos solo leen.

En todos, la persona ejecuta un script con su sesión de la nube y `agentkit.whoami` registra su identidad real como aprobador. Esas funciones no están en `TOOLS`, `ADK_TOOLS` ni `ACTIONS` (lo verifica `tools/check_case.py` en CI), así que ni el modelo ni quien solo puede invocar el runtime puede ejecutarlas.

### Lo que el runtime no puede verificar

AgentCore Runtime (ruta A), Agent Engine y los hosted agents de Foundry autentican a quien invoca, pero no entregan a las herramientas una identidad de usuario verificada:
- Los campos `user`, `learner_id` o similares que llegan en la invocación los declara el llamador. Úselos para auditoría y personalización, nunca para autorizar.
- Cuando una acción depende de quién es la persona (por ejemplo, el progreso de un colaborador en el caso 8), el permiso de invocar se da solo al rol de la integración que autentica a esa persona con Entra ID (LMS, Teams, portal) y envía su `oid`; la persona no recibe el permiso de invocar.
- En Google Cloud y Azure, `prepare_session` no se ejecuta en el chat: la bitácora del agente registra `desconocido` como usuario. La identidad federada de quien invocó queda en Cloud Audit Logs (Data Access de Vertex AI) y en el registro de actividad de Azure; active esos registros en los casos con datos personales o de salud.
- Si un caso necesita autorizar por persona dentro de cada solicitud, use un gateway con `agentkit.auth` (casos 10, 11, 19, 24 y 25) o el autorizador JWT de AgentCore (ruta B) reenviando el encabezado `Authorization` al contenedor para leer sus reclamaciones.

### Credenciales que usan solo personas

La credencial de WordPress (casos 21 y 23) la lee el editor, nunca el agente:

| Nube | Dónde vive | Por qué el agente no la lee |
| --- | --- | --- |
| AWS | Secrets Manager, con `secretsmanager:GetSecretValue` solo en la política del editor | El rol del runtime no tiene permiso sobre ese secreto. |
| Google Cloud | Secret Manager, con `secretAccessor` solo para `editor_members` | La cuenta de servicio del agente no tiene rol en el secreto. |
| Azure | Key Vault editorial aparte (`azure-editorial-vault`, `editorial-vault.bicep`), con `Key Vault Secrets User` para los editores | La identidad del agente lee todos los secretos del Key Vault del caso; un rol sobre un secreto de ese vault no lo impediría. |


### Permisos por prefijo: listar también

Los scripts de estas personas listan objetos (lotes pendientes, modelos, piezas), y listar se autoriza distinto en cada nube:

| Nube | Cómo se limita por prefijo | Por qué |
| --- | --- | --- |
| AWS | `s3:ListBucket` con condición `s3:prefix` y `s3:GetObject` o `s3:PutObject` sobre `<prefijo>*` | La condición de listado existe en IAM. |
| Google Cloud | Carpetas administradas (`google_storage_managed_folder`) con el rol en la carpeta | Una condición sobre `resource.name` no autoriza listar: el listado se evalúa sobre el bucket, y el atributo de prefijo de listado solo existe en Credential Access Boundaries. |
| Azure | ABAC con dos cláusulas: `blobs:path` para leer y escribir, y `@Request[...blobs:prefix]` para `Blob.List` | Listar es la suboperación `Blob.List` de la acción de lectura y no tiene ruta de blob; sin la segunda cláusula se niega. |

El módulo `platform/infra/bicep/blob-conditional-role.bicep` asigna un rol con condición a grupos de Entra ID cuando la condición la arma el caso (caso 22).

CDK: `-c invoker_read_prefixes=...`, `-c oidc_discovery_url=...`, `-c oidc_allowed_audience=...` (salida `InvokePolicyName`). Bicep: parámetros `invokerGroupObjectIds` e `invokerReadPrefixes` (módulo `platform/infra/bicep/agent-access.bicep`).

Los gateways propios (casos 11 y 19, y los que vengan) validan tokens con `agentkit.auth`.

## AWS: IAM Identity Center federado con Entra ID

Se hace una vez por organización, en la cuenta de administración o en la cuenta delegada de Identity Center.

### Ruta A (personas, recomendada)

**Paso 1. Fuente de identidad (consola, una vez)**
1. AWS: IAM Identity Center > Settings > Identity source > Actions > Change identity source > **External identity provider**. Descargue el archivo de metadatos del proveedor de servicio.
2. Entra ID: Aplicaciones empresariales > Nueva aplicación > busque **AWS IAM Identity Center** > Crear.
3. En la aplicación: Inicio de sesión único > SAML > **Cargar archivo de metadatos** (el de AWS) > Guardar. Descargue el **XML de metadatos de federación**.
4. AWS: cargue ese XML como metadatos del IdP > escriba ACCEPT > Change identity source.

**Paso 2. Aprovisionamiento de usuarios y grupos (SCIM)**
1. AWS: Settings > Automatic provisioning > **Enable**. Copie el **SCIM endpoint** y el **Access token** (se muestra una sola vez).
2. Entra ID, misma aplicación: Aprovisionamiento > Automático. URL del inquilino = SCIM endpoint; Token secreto = access token. Probar conexión > Guardar.
3. Configuración: Ámbito **Sincronizar solo usuarios y grupos asignados**. Usuarios y grupos: asigne los grupos `GRP-AgentesIA-*`. Inicie el aprovisionamiento.
4. Espere el primer ciclo (hasta 40 minutos) y confirme que los grupos aparecen en Identity Center > Groups.
5. Anote en el calendario la rotación del token SCIM: vence al año. Al rotarlo, genere uno nuevo en AWS y actualícelo en Entra ID.

**Paso 3. Políticas por caso.** Despliegue cada caso con su Terraform (o CDK). Cada uno deja en su cuenta la política `<caso>-<env>-invoke`:
```bash
cd cases/19-contract-redlining/infra/terraform/aws
terraform apply -var 'invoker_read_prefixes=["contracts/reviews/"]'
terraform output -raw invoke_policy_name   # contract-redlining-prod-invoke
```

**Paso 4. Conjuntos de permisos y asignaciones (Terraform)**
```bash
cd platform/infra/terraform/identity/aws-identity-center
cp terraform.tfvars.example terraform.tfvars   # un conjunto por grupo: cuentas y políticas de los casos
terraform init && terraform apply
```
El conjunto referencia las políticas por nombre: deben existir en cada cuenta asignada, o el aprovisionamiento de esa cuenta falla.

**Paso 5. Uso**
- Portal de acceso de AWS (Identity Center > Settings > AWS access portal URL) con la cuenta de Entra ID y su MFA.
- CLI: `aws configure sso` y luego `aws bedrock-agentcore invoke-agent-runtime --profile <perfil> ...`.

### Ruta B (aplicaciones que traen el token del usuario)

Para un front propio que ya tiene el token de Entra ID del usuario, AgentCore puede validar ese token directamente:
```hcl
oidc_discovery_url    = "https://login.microsoftonline.com/<tenant>/v2.0/.well-known/openid-configuration"
oidc_allowed_audience = ["<client-id-de-la-app>"]   # tokens v2 (requestedAccessTokenVersion = 2)
```
Use `oidc_allowed_audience` con Entra ID: sus tokens no traen `client_id`, así que `oidc_allowed_clients` no sirve. Un runtime acepta SigV4 o JWT, no ambos. Los casos con tareas programadas (04, 05, 07, 08, 09, 11, 14, 15, 16, 17 y 18) invocan con SigV4 y Terraform y CDK impiden activar la ruta B en ellos.

## Google Cloud: Workforce Identity Federation con Entra ID

Se hace una vez por organización. Requiere `roles/iam.workforcePoolAdmin` en la organización y, en Entra ID, Application Administrator.

**Paso 1. Federación (Terraform: crea la aplicación de Entra ID, el pool y el proveedor)**
```bash
cd platform/infra/terraform/identity/gcp-workforce-entra
cp terraform.tfvars.example terraform.tfvars   # organización, inquilino y grupos que pueden entrar
az login --tenant <inquilino> && gcloud auth application-default login
terraform init && terraform apply
terraform output principal_set_group_prefix
```
Qué configura y por qué:
- Aplicación de Entra ID con asignación obligatoria: solo los grupos asignados inician sesión.
- Reclamación `groups` en el ID token, limitada a los grupos asignados a la aplicación (evita el límite de grupos por token).
- Flujo `ID_TOKEN`: sin secreto de cliente que guardar ni rotar.
- Condición `assertion.tid == '<inquilino>'`: rechaza tokens de otros inquilinos.

Sin Terraform (consola): Entra ID > Registros de aplicaciones > Nuevo registro con URI de redirección web `https://auth.cloud.google/signin-callback/locations/global/workforcePools/<pool>/providers/<proveedor>`; Autenticación > Tokens de id; Configuración de token > Agregar reclamación de grupos > Grupos asignados a la aplicación. Google Cloud: IAM y administración > Workforce Identity Federation > Crear pool > Proveedor OIDC con emisor `https://login.microsoftonline.com/<inquilino>/v2.0`, client ID de la app, tipo de respuesta Token de id y la misma asignación de atributos.

**Paso 2. Autorización por caso**
```hcl
invoker_members       = ["principalSet://iam.googleapis.com/locations/global/workforcePools/entra-personal/group/<id-objeto-grupo>"]
invoker_read_prefixes = ["contracts/reviews/"]
```
`roles/aiplatform.user` abarca todo Agent Platform del proyecto: en producción use un proyecto por caso y ambiente.

**Paso 3. Uso**
- Consola federada: salida `console_sign_in_url`.
- CLI: ejecute la salida `gcloud_login_config`, luego `gcloud auth login --login-config=login-config.json` y `gcloud config set billing/quota_project <proyecto>`.
- Agent Platform tiene soporte GA para Workforce Identity Federation; valide el Playground de Agent Engine con un usuario federado durante el piloto.

## Azure: Entra ID nativo

No hay federación que configurar. Por caso:
```hcl
invoker_group_object_ids = ["<id-objeto-GRP-AgentesIA-Legal-Prod>"]
invoker_read_prefixes    = ["contracts/reviews/"]
```
Bicep: `az deployment group create ... -p main.bicepparam -p 'invokerGroupObjectIds=["<id>"]' 'invokerReadPrefixes=["contracts/reviews/"]'`. Los usuarios entran al portal de Foundry o usan el SDK con su cuenta de Entra ID.

## Gateways propios (agentkit.auth)

Los casos con un front propio (complemento de Word, widget web) validan el token en su gateway con `agentkit.auth`:
- `verify_oidc(header, entra_from_env())`: firma con el JWKS público del inquilino, emisores v1 y v2, audiencia, vencimiento e inquilino. Sin secretos.
- `teams_from_roles` y `pick_team`: el equipo sale de roles de aplicación `Equipo.<equipo>` asignados a grupos en la aplicación empresarial; el cuerpo de la solicitud nunca decide el usuario ni el equipo.
- `oidc_config` para otros IdP OIDC y `verify_hs256` solo para sesiones de clientes externos firmadas por un sitio propio (caso 11). Ambos exigen `exp`.

### Gateway que actúa con la cuenta de la persona en un SaaS (caso 24)

El caso 24 no usa una cuenta técnica para leer y escribir en Salesforce. Cada persona entra al gateway con su token de Entra ID y conecta su propia cuenta de Salesforce una vez (OAuth con PKCE). Después:
- El gateway corre con una identidad propia, distinta de la del agente: rol de Lambda, cuenta de servicio de Cloud Run o identidad administrada de Container Apps. Solo esa identidad puede usar la llave de la bóveda de tokens.
- El refresh token de Salesforce se guarda cifrado en `sf/tokens/<sha256(oid)>.bin` y ligado al `oid` de Entra ID:
  - AWS: contexto de cifrado de KMS. La política de la llave deja a la cuenta administrarla sin usarla.
  - Google Cloud: AAD de Cloud KMS.
  - Azure: sobre AES-GCM con AAD y llave RSA de Key Vault con Crypto User solo para el gateway.
  Copiar el archivo de un usuario a la ruta de otro no sirve para descifrarlo.
- En cada solicitud, el gateway obtiene un access token de esa persona y Salesforce aplica sus permisos y su compartición.
- Las escrituras requieren confirmación explícita de la persona en la tarjeta. Quedan con su usuario en el historial de Salesforce y en `sf/audit/`.
- Lo programado (higiene semanal y reporte) usa un usuario de integración de Salesforce de solo lectura (client credentials). Su secreto lo lee el runtime del agente, nunca el gateway.

Al deshabilitar a una persona en Entra ID, pierde el acceso al gateway. Al desactivarla en Salesforce, su refresh token deja de servir.

### Token de la persona reenviado a un SaaS con External OAuth (caso 25)

Snowflake acepta tokens de Entra ID directamente (External OAuth), así que el caso 25 no guarda ningún token:
- El cliente (Teams, Copilot Studio o web) pide a Entra ID un token para el recurso de Snowflake, con el ámbito `session:role-any`. El recurso exige asignación al grupo del piloto.
- El gateway valida firma, emisor, audiencia, inquilino, alcance y `upn`, y reenvía el mismo token a Cortex Agents. No lo escribe en registros ni auditoría.
- Snowflake busca al usuario por `LOGIN_NAME` = UPN y abre la sesión con su rol predeterminado. La política de acceso por fila (territorio) y el enmascaramiento deciden qué ve. Los roles administrativos están bloqueados para estos tokens.
- Lo programado (resumen semanal y uso) usa el usuario de servicio `SVC_ASISTENTE_VENTAS`, sin secretos: federación de identidades de la carga de trabajo (WIF) con el rol del runtime (AWS), la cuenta de servicio del agente (Google Cloud) o la identidad administrada (Azure).

Al deshabilitar a una persona en Entra ID, deja de obtener tokens para Snowflake; al desactivarla en Snowflake (o por SCIM), Snowflake los rechaza.

## Acceso condicional y controles recomendados en Entra ID

- MFA resistente a phishing para los grupos `GRP-AgentesIA-*` y dispositivos administrados para datos sensibles (casos de salud y legales).
- Revisiones de acceso trimestrales de cada grupo (Entra ID Governance).
- Privileged Identity Management para los grupos de administración de las nubes; los grupos de uso de agentes no necesitan privilegios.
- Registro: los inicios de sesión quedan en Entra ID; las invocaciones, en CloudTrail, Cloud Audit Logs y el registro de actividad de Azure, con la identidad federada del usuario.

## Verificación

| Prueba | Resultado esperado |
| --- | --- |
| Usuario del grupo invoca el agente en cada nube | Funciona |
| Usuario fuera del grupo | AWS: sin el conjunto de permisos en el portal. Google Cloud: `PERMISSION_DENIED`. Azure: 403 |
| Usuario dado de baja en Entra ID | Pierde acceso en las tres nubes (AWS tras el siguiente ciclo de SCIM; las sesiones vigentes duran hasta `session_duration`) |
| Descarga fuera de `invoker_read_prefixes` | Denegada |
| Token de otro inquilino en un gateway | 401 |

## Runbook

| Síntoma | Causa | Solución |
| --- | --- | --- |
| El grupo no aparece en Identity Center | SCIM no ha sincronizado o el grupo no está asignado | Entra ID > aplicación > Aprovisionamiento > Aprovisionar a petición; revise el ámbito |
| `terraform apply` de aws-identity-center no encuentra el grupo | Nombre para mostrar distinto | Use el nombre exacto que muestra Identity Center > Groups |
| Asignación de cuenta en estado fallido | La política `<caso>-<env>-invoke` no existe en esa cuenta | Despliegue el caso en esa cuenta y vuelva a aprovisionar el conjunto |
| SCIM deja de sincronizar | Token vencido (un año) | Genere uno nuevo en AWS y actualícelo en Entra ID |
| Google: `The given credential is rejected by the attribute condition` | Token de otro inquilino | Revise `entra_tenant_id` |
| Google: el usuario entra pero no ve el agente | El grupo no está en `invoker_members` del caso o falta el proyecto de cuota | Agregue el `principalSet`; `gcloud config set billing/quota_project` |
| Google: faltan grupos en el token | El grupo no está asignado a la aplicación de Entra ID | Asígnelo (la reclamación solo incluye grupos asignados) |
| AWS ruta B: 403 con SigV4 | El runtime tiene autorizador JWT | Es el comportamiento esperado; use la ruta A para personas |
