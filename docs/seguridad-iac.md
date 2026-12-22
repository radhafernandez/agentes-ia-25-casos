# Seguridad de la infraestructura

Todos los módulos aplican por defecto: cifrado con llaves administradas (KMS, CMEK, Key Vault), almacenamiento privado con TLS obligatorio y versionado, identidad propia del agente con mínimo privilegio, logs con retención, guardrails gestionados (Bedrock Guardrails, Model Armor) y autenticación sin claves compartidas en Azure. El acceso de las personas se centraliza en Microsoft Entra ID para las tres nubes (`docs/identidad.md`); cada caso autoriza grupos, no usuarios.

El análisis estático corre con checkov (`.checkov.yaml`). Las omisiones listadas allí corresponden a controles que dependen del ambiente; en producción se activan con variables:

| Control | dev | prod | Cómo activarlo |
| --- | --- | --- | --- |
| Acceso de red público a Foundry, Key Vault, Storage, ACR | Permitido | Bloqueado | `public_network_access = false` en Terraform o `publicNetworkAccess=false` en Bicep, y Private Endpoints. El registro pasa solo a SKU Premium, que admite Private Link |
| Logs de acceso a buckets | Opcional | Obligatorio | `access_log_bucket = "<bucket central>"` |
| Protección contra purga en Key Vault | No | Sí | Automático con `env = "prod"` |
| Replicación de almacenamiento | LRS | ZRS | Automático con `env = "prod"` |
| Red privada del runtime de AgentCore | Pública | VPC | `network_mode = "VPC"` con subredes y grupos de seguridad |
| Funciones avanzadas de ACR (firma, retención, georreplicación) | Standard | Premium | Automático al cerrar el acceso público; configure las funciones en el registro Premium |
| Llaves del cliente en Foundry y Storage | No | Según política | Configurar CMK en Key Vault |
| Sitios públicos (caso 22): certificado propio y TLS 1.2 | Dominio del CDN | Dominio propio | `site_domain` y `acm_certificate_arn` (AWS); certificado administrado en Google Cloud y Azure |
| Key Vault editorial (casos 21 y 23): restricción de red | Sin restricción (solo Entra ID) | `editor_allowed_ip_ranges` con los rangos de la oficina o VPN | Sin endpoint privado porque lo usan personas desde sus equipos |
| Sitios públicos (caso 22): WAF y logs del CDN | Opcional (Azure: WAF con límite de tasa siempre) | Obligatorio | `waf_web_acl_arn` y `cdn_log_bucket_domain` (AWS); Front Door Premium para reglas administradas (Azure) |
| Bóveda de tokens de Salesforce (caso 24) en Azure | Llave RSA de software (Key Vault estándar) | RSA-HSM si la política lo exige | Key Vault Premium y `key_type = "RSA-HSM"` (Terraform) o `kty: 'RSA-HSM'` (Bicep) |
| Gateways con URL pública (casos 19, 24 y 25) | JWT de Entra ID en la aplicación | WAF delante con límite de tasa | CloudFront + AWS WAF, balanceador externo con Cloud Armor, Front Door con WAF |

Las omisiones de checkov por recurso llevan su justificación en el mismo bloque (`# checkov:skip=<id>:<motivo>`, `// checkov:skip=...` en Bicep). Las de los sitios públicos del caso 22 responden a que el contenido es público por diseño: lectura anónima del bucket del sitio en Google Cloud (el backend bucket de Cloud CDN lo exige), cifrado SSE-S3 en el bucket del sitio en AWS (no se da a CloudFront acceso a la llave de los datos) y sin restricción geográfica.

Ejecución local:
```bash
pip install checkov
checkov --config-file .checkov.yaml -d platform/infra -d cases
```

## Nombres globales en Azure

Key Vault, Storage, el subdominio de Foundry y el Container Registry de cada caso tienen nombres únicos en todo Azure. Los módulos agregan un sufijo determinista de 6 caracteres, para que dos lectores de la guía (o dev y prod del mismo caso) no choquen al desplegar:
- Terraform: `sha1` del id del grupo de recursos (salida `name_suffix` de `azure-agent-base`).
- Bicep: `uniqueString(resourceGroup().id)` (salida `nameSuffix`).
Los nombres que no son globales (grupo de recursos, identidades, Container Apps, Log Analytics) se mantienen legibles: `<tipo>-<caso>-<env>`.

Un caso que referencia un recurso del módulo base como `existing` en Bicep debe repetir la misma fórmula (nombre compacto, inicial del ambiente y sufijo); los casos 16 y 17 lo hacen para la cuenta de almacenamiento que firma las URL de audio de Speech. En Terraform se usan las salidas del módulo, nunca el nombre reconstruido.

## Tareas programadas y autorizador JWT en AWS

Los casos con tareas programadas (17 de 25) invocan el runtime de AgentCore con SigV4. El autorizador JWT de AgentCore (ruta B de `docs/identidad.md`) desactiva SigV4, así que `access.tf` de esos casos lo impide con una precondición y las personas usan IAM Identity Center (ruta A).

## Secretos de integraciones

- La infraestructura crea el secreto sin valor (no queda en el estado de Terraform) y da lectura solo a la identidad que lo usa: el runtime del agente, el gateway o el rol de una persona (WordPress en los casos 21 y 23).
- El código los lee con `agentkit.secrets.get_secret("<NOMBRE>")`, que en la nube resuelve `<NOMBRE>_SECRET_ID` en Secrets Manager, Secret Manager o Key Vault. La variable `<NOMBRE>` con el valor en claro solo se acepta en desarrollo local. Los gateways de Cloud Run y Container Apps reciben secretos como referencias de la plataforma (`secret_key_ref`, `secretRef`), nunca como texto.
- El valor se carga desde un archivo que crea la persona con un editor y que borra al terminar (`file://`, `--data-file`, `--file`), nunca en la línea de comandos, donde queda en el historial y en la lista de procesos.
- Las imágenes instalan agentkit sin extras: si el código lee secretos, `requirements-azure.txt` incluye `azure-keyvault-secrets` y `requirements-gcp.txt`, `google-cloud-secret-manager`; si valida tokens, `pyjwt[crypto]`. `tools/check_case.py` lo verifica en CI.

## Datos de ejemplo y fallas cerradas

Los casos traen datos de ejemplo para correr sin nube (FHIR local, base DuckDB, organización de Salesforce y cuenta de Snowflake simuladas). En la nube (`AGENT_CLOUD` distinto de `local`) esas fuentes no se usan aunque falte la configuración: el agente falla con un mensaje que indica la variable que falta (`FHIR_SOURCE`, `AGENT_DB`, `SF_LOGIN_URL`, `SNOWFLAKE_ACCOUNT_URL`), en lugar de responder con datos ficticios.
