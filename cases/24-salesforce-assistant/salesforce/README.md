# Configuración de Salesforce para el caso 24

La hace el administrador de Salesforce con la gerencia comercial. Son seis piezas: campos de la metodología, dos External Client Apps (una para las personas y otra para el usuario de integración), el usuario de integración, el historial de campos y, si quiere clientes de IA genéricos, los servidores MCP alojados por Salesforce.

Requisitos: Enterprise Edition o superior, Mi dominio activo (`https://<dominio>.my.salesforce.com`) y el perfil de administrador.

## 1. Campos de la metodología (MEDDICC)

Setup > Object Manager > Opportunity > Fields & Relationships > New. Cree seis campos de texto (255):

| Etiqueta | Nombre de API |
| --- | --- |
| Metrics | `Metrics__c` |
| Economic Buyer | `Economic_Buyer__c` |
| Decision Criteria | `Decision_Criteria__c` |
| Decision Process | `Decision_Process__c` |
| Identified Pain | `Identified_Pain__c` |
| Champion | `Champion__c` |

- Dé lectura y edición a los perfiles o conjuntos de permisos de ventas, y solo lectura al conjunto de permisos del usuario de integración (paso 4).
- Si usa otra metodología (BANT, SPICED) o nombres distintos, cámbielos en `sf/config/sales.yaml` (`meddicc_fields`, `stages[].requires`, `editable`). El código valida contra ese archivo, no contra nombres fijos.
- Ajuste en el mismo archivo los valores de `StageName` y `ForecastCategoryName` de su org (Setup > Object Manager > Opportunity > Fields > Stage > Values). Una etapa que no está en `stages` se rechaza.

## 2. Historial de campos

Setup > Object Manager > Opportunity > Fields & Relationships > Set History Tracking. Active el seguimiento de `Amount`, `CloseDate`, `StageName`, `ForecastCategoryName`, `NextStep` y los seis campos de MEDDICC.

Los cambios que confirma un vendedor quedan en Salesforce con su usuario (historial de la oportunidad) y en la auditoría del caso (`sf/audit/`, con antes y después). Son dos registros independientes.

## 3. External Client App para las personas (OAuth con PKCE)

Setup > Quick Find "External Client App Manager" > New External Client App.

1. **Basic Information:** nombre `Asistente de ventas`, distribución `Local`, correo de contacto del equipo de plataforma.
2. **API (Enable OAuth Settings):**
   - Callback URL: `https://<gateway>/api/salesforce/callback`. En el primer despliegue todavía no conoce la URL del gateway: use un valor temporal y reemplácelo en el paso 6 del README del caso.
   - OAuth Scopes: `Manage user data via APIs (api)` y `Perform requests at any time (refresh_token, offline_access)`. Nada más.
   - Flow Enablement: ninguno (solo el flujo web server, que es el predeterminado).
   - Security: marque `Require Proof Key for Code Exchange (PKCE) extension for Supported Authorization Flows`. Desmarque `Require secret for Web Server Flow` y `Require secret for Refresh Token Flow`: el gateway es un cliente con PKCE y no guarda secreto de la app. Si su política exige secreto, márquelos, cargue el secreto (README del caso, paso 5) y despliegue con `sf_app_requires_secret = true`.
3. **Policies > OAuth Policies:**
   - Permitted Users: `Admin approved users are pre-authorized`. Asigne la app con un conjunto de permisos (`Asistente de ventas - usuarios`) solo a los vendedores y gerentes del piloto.
   - Refresh Token Policy: `Expire refresh token after` 30 días de inactividad (o el plazo de su política). Al vencer, el asistente pide reconectar.
   - Active `Refresh Token Rotation`: cada renovación entrega un refresh token nuevo y el gateway lo guarda; el anterior deja de servir.
   - IP Relaxation: `Enforce IP restrictions` si sus usuarios tienen rangos de IP en el perfil.
4. **Settings > OAuth Settings > Consumer Key and Secret:** copie el Consumer Key. Es `sf_client_id` (Terraform), `sfClientId` (Bicep) o `-c sf_client_id` (CDK).

La app puede tardar hasta 30 minutos en estar disponible después de crearla.

**Qué puede hacer el asistente con el token de una persona:** lo mismo que esa persona en la API. Salesforce aplica su perfil, sus conjuntos de permisos, la seguridad de campos y las reglas de compartición. El gateway agrega sus propios límites encima: solo los campos de `editable`, solo con evidencia literal y solo lo que la persona confirma.

## 4. Usuario de integración de solo lectura (higiene y reporte)

1. **Usuario:** Setup > Users > New User.
   - Licencia `Salesforce Integration` y perfil `Minimum Access - API Only Integrations`.
   - Nombre: `Asistente ventas integración`.
2. **Conjunto de permisos** `Asistente de ventas - integración (lectura)`:
   - System Permissions: `API Enabled` y `API Only User`.
   - Object Settings, solo `Read` y `View All Records`: Opportunity, Account, Contact, Task y User (lectura). `OpportunityContactRole` hereda de Opportunity.
   - Field Permissions: lectura de los campos de `queries` y de MEDDICC.
   - Ningún permiso de edición, creación ni borrado.
3. **External Client App** `Asistente de ventas - integración`:
   - OAuth Scopes: `Manage user data via APIs (api)`.
   - Flow Enablement: `Enable Client Credentials Flow` (acepte el aviso).
   - Security: deje `Require secret` marcado. PKCE no aplica a este flujo.
   - Policies > OAuth Flows and External Client App Enhancements: `Enable Client Credentials Flow` y, en `Run As (Username)`, el usuario del punto 1.
   - Permitted Users: `Admin approved users are pre-authorized`, asignada al mismo conjunto de permisos.
4. Copie Consumer Key y Consumer Secret. Se cargan como `{"client_id": "...", "client_secret": "..."}` en el secreto `sf-integration` de la nube (README del caso, paso 5). El secreto lo lee el runtime del agente, nunca el gateway.

El código también lo impone: el cliente de integración se crea con `read_only=True` y cualquier escritura falla antes de llegar a Salesforce.

## 5. Rotación y revocación

| Qué | Cómo |
| --- | --- |
| Secreto de la app de integración | External Client App Manager > la app > Settings > Consumer Key and Secret > Generate New Secret. Cargue el nuevo valor en el secreto de la nube y revoque el anterior. Cada 90 días o según su política. |
| Conexión de una persona | Ella misma con `POST /api/salesforce/disconnect` (revoca en Salesforce y borra la bóveda). El administrador: Setup > Connected Apps OAuth Usage > la app > el usuario > Revoke. |
| Todas las conexiones | Desactive la External Client App de personas o quite el conjunto de permisos. En la siguiente llamada, cada persona recibe "vuelva a conectar". |
| Persona que deja la empresa | Al desactivar su usuario de Salesforce se invalidan sus tokens. Al deshabilitarla en Entra ID ya no obtiene token para el gateway. Su refresh token cifrado queda inútil; bórrelo con `disconnect` o por la ruta `sf/tokens/<sha256(oid)>.bin`. |

## 6. Servidores MCP alojados por Salesforce (opcional)

Para personas que usan clientes de IA genéricos (Claude, ChatGPT, Copilot) y quieren consultar Salesforce desde ellos, Salesforce ofrece servidores MCP alojados. Son de disponibilidad general desde abril de 2026 en Enterprise Edition o superior. Se activan en Setup > API Catalog > MCP Servers y requieren una External Client App con los alcances `mcp_api` y `refresh_token`.

No reemplazan a este caso. Con MCP, el cliente de IA lee y escribe con el usuario de la persona, sin los controles del gateway: evidencia literal, campos críticos sin marcar, lista de consultas permitidas, cifras verificadas y confirmación explícita. Si los activa:

- use una External Client App distinta de la de este caso;
- active solo los servidores de lectura;
- limite la app a un conjunto de permisos.
