# Configuración de Snowflake y Entra ID para el caso 25

La hacen el administrador de Snowflake, el equipo de BI y el administrador de Entra ID. Son seis piezas: objetos de Snowflake, recurso de Snowflake en Entra ID, External OAuth, usuarios del piloto con su territorio, usuario de servicio sin secretos y pruebas por rol.

Requisitos:
- Cuenta de Snowflake Enterprise o superior, en una región con Cortex Agents, Cortex Analyst y Cortex Search.
- Un usuario con ACCOUNTADMIN para el despliegue inicial.
- Python 3.11 con `pip install -e ".[deploy]"` en `cases/25-snowflake-sales`.

## 1. Objetos de Snowflake

```bash
cd cases/25-snowflake-sales
make snowflake-plan SNOW_ARGS="--datos-ejemplo"          # revise el SQL que se ejecutará
make snowflake-deploy SNOW_ACCOUNT=<org>-<cuenta> SNOW_USER=<admin> SNOW_ARGS="--datos-ejemplo --credit-quota 50"
```

| Paso | Archivo | Qué crea |
| --- | --- | --- |
| base | `01_base.sql` | Roles `VENTAS_VENDEDOR` < `VENTAS_SUPERVISOR` < `VENTAS_BI`, `VENTAS_SERVICIO` y `VENTAS_IA_OWNER`; warehouse XSMALL con suspensión a los 60 s; monitor de créditos mensual (aviso al 75 % y 90 %, suspensión al 100 %); base `VENTAS_IA` y esquemas |
| tablas | `02_tablas.sql` | Territorios, clientes, productos, ventas semanales, cuotas mensuales y sell-out |
| seguridad | `03_seguridad.sql` | `ACCESO_TERRITORIO`, `ACCESO_TOTAL`, política de acceso por fila por territorio (falla cerrada) y enmascaramiento de teléfono (solo BI) y costo (supervisores, BI y servicio) |
| documentos, docs, busqueda | `04_documentos.sql`, `05_busqueda.sql` | Texto de los documentos, fragmentos de 1500 caracteres y servicio de Cortex Search |
| semantica | `semantica/ventas.yaml` | Vista semántica `VENTAS_IA.SEMANTICA.VENTAS`: métricas oficiales, sinónimos, relaciones, instrucciones y 6 consultas verificadas |
| agente | `06_agente.sql` | Cortex Agent `VENTAS_IA.APP.ASISTENTE_VENTAS` con Cortex Analyst y Cortex Search |
| entra | `07_entra_oauth.sql` | Integración External OAuth con Entra ID (sección 3) |
| servicio | `08_servicio.sql` | Usuario de servicio `SVC_ASISTENTE_VENTAS` con WIF (sección 5) |
| monitoreo | `09_monitoreo.sql` | Vistas seguras de uso del agente y créditos del warehouse para el servicio y BI |

- Sin `--datos-ejemplo`, las tablas quedan vacías: cárguelas con sus procesos (Openflow, conectores o ELT) con las mismas columnas.
- Para PDF en lugar de Markdown, súbalos a un stage, extraiga el texto con `AI_PARSE_DOCUMENT` hacia `DOCS_RAW` y corra `--solo busqueda`.
- Vuelva a correr un paso con `--solo`, por ejemplo `--solo semantica,agente` tras cambiar la vista semántica.
- Las políticas se aplican una vez. Para cambiar su lógica, use `ALTER ROW ACCESS POLICY VENTAS_IA.SEGURIDAD.RAP_TERRITORIO SET BODY -> ...`: no la quite y la vuelva a poner, porque mientras tanto las tablas quedarían abiertas.
- El modelo de orquestación queda en `auto`. Para fijar uno disponible en su región (Claude Sonnet 5.5, por ejemplo), use `--orchestration-model <nombre>`.

**Métricas oficiales (fase 0):** acuerde con finanzas las definiciones de `semantica/ventas.yaml` antes del piloto:
- venta neta en USD después de descuentos;
- volumen en cajas;
- margen = venta neta menos costo;
- cumplimiento = cajas vendidas entre la cuota del mes;
- clientes con compra.

## 2. Recurso de Snowflake en Entra ID

Portal de Azure > Microsoft Entra ID > Registros de aplicaciones.

1. **Nuevo registro:** `Snowflake ventas (recurso)`, solo este directorio, sin URI de redirección.
2. **Exponer una API:**
   - URI del identificador de la aplicación: `api://snowflake-ventas` (o el que prefiera; es `snowflake_app_id_uri` en Terraform y `--snowflake-app-uri` en el despliegue).
   - Agregar un ámbito: `session:role-any`, consentimiento de administradores y usuarios, descripción "Sesión de Snowflake con el rol predeterminado del usuario".
3. **Manifiesto:** deje `accessTokenAcceptedVersion` en `null` (tokens v1). La integración de Snowflake valida el emisor `https://sts.windows.net/<inquilino>/`.
4. **Aplicaciones empresariales > Snowflake ventas (recurso) > Propiedades:** Asignación requerida = Sí. Asigne el grupo del piloto (`GRP-AgentesIA-Ventas`, docs/identidad.md). Sin asignación, Entra ID no emite el token.
5. **Aplicación cliente** (la usa el conector de Copilot Studio o una app web): `Snowflake ventas (cliente)`.
   - API permissions > My APIs > Snowflake ventas (recurso) > Delegated > `session:role-any`, con consentimiento de administrador.
   - La URI de redirección es la que muestra el conector al configurarlo.

El token que llega al gateway trae `aud` = el URI del recurso, `scp` = `session:role-any` y `upn` = el correo corporativo. El gateway exige los tres y lo reenvía sin modificarlo.

## 3. External OAuth

```bash
make snowflake-deploy SNOW_ACCOUNT=... SNOW_USER=... SNOW_ARGS="--solo entra --entra-tenant <inquilino> --snowflake-app-uri api://snowflake-ventas"
```

- Snowflake busca al usuario por `LOGIN_NAME` = `upn` del token.
- La sesión usa el rol predeterminado del usuario (`EXTERNAL_OAUTH_ANY_ROLE_MODE = ENABLE` con el ámbito `session:role-any`).
- ACCOUNTADMIN, ORGADMIN y SECURITYADMIN quedan bloqueados para estos tokens (valor por defecto de la integración).
- Verifique con `DESC SECURITY INTEGRATION ENTRA_ASISTENTE_VENTAS` que el emisor termina en `/` y que la audiencia es el URI exacto.

## 4. Usuarios del piloto y territorios

Copie `usuarios.sql.example` a `usuarios.sql` (está en `.gitignore`) y complete:
- Un usuario por persona, con `LOGIN_NAME` = UPN de Entra ID, sin contraseña, `DEFAULT_ROLE` según su función (`VENTAS_VENDEDOR` o `VENTAS_SUPERVISOR`) y `DEFAULT_SECONDARY_ROLES = ()`.
- Sus territorios en `VENTAS_IA.SEGURIDAD.ACCESO_TERRITORIO`, con el nombre de usuario de Snowflake (lo que devuelve `CURRENT_USER()`), no el login.
- Gerencia nacional y BI en `ACCESO_TOTAL`.

En producción, provisione usuarios con SCIM desde Entra ID y mantenga `ACCESO_TERRITORIO` desde su sistema de territorios o CRM con una tarea. El resumen semanal toma el supervisor de cada territorio de `TERRITORIOS.supervisor_login`.

## 5. Usuario de servicio sin secretos (WIF)

El runtime del agente entra a Snowflake con su identidad de nube. Despliegue primero la infraestructura de la nube y luego:

| Nube | Comando |
| --- | --- |
| AWS | `--solo servicio --wif aws --wif-valor $(terraform output -raw runtime_role_arn)` |
| Google Cloud | `--solo servicio --wif gcp --wif-valor $(terraform output -raw agent_service_account_unique_id)` |
| Azure | `--solo servicio --wif azure --entra-tenant <inquilino> --wif-valor $(terraform output -raw agent_identity_principal_id) --wif-adicional foundry=$(terraform output -raw foundry_principal_id)` |

- En Azure, las tareas programadas corren con la identidad del agente. El hosted agent de Foundry corre con la identidad del recurso de Foundry: confirme cuál usa en el portal (Foundry > Agentes > el agente > Identidad) antes de pasar `--wif-adicional`.
- Antes de usar WIF en Azure, el administrador debe dar consentimiento a la aplicación multiinquilino de Snowflake. Siga el enlace de consentimiento de la documentación de WIF de Snowflake.
- El usuario de servicio está en `ACCESO_TOTAL`: ve todos los territorios, pero no los teléfonos. Por eso el runtime del agente solo se asigna a BI y operaciones comerciales, y cada supervisor recibe solo el resumen de su zona.
- Para cambiar de identidad o de nube: `DROP USER SVC_ASISTENTE_VENTAS` y vuelva a correr el paso.

## 6. Pruebas por rol (criterio de salida de la fase 1)

Haga la misma pregunta con un vendedor, un supervisor, la gerencia y un administrador:

| Usuario | Pregunta | Esperado con los datos de ejemplo |
| --- | --- | --- |
| Vendedor de T01 | "¿Cómo va el cumplimiento de cuota de este mes?" | Solo Santo Domingo Norte (103.2 %) |
| Supervisora de Metro | la misma | Santo Domingo Este (76.9 %) y Norte (103.2 %) |
| Gerente nacional | la misma | Los cinco territorios |
| ACCOUNTADMIN en una hoja de trabajo | `SELECT COUNT(*) FROM VENTAS_IA.DATOS.VENTAS` | 0 (la política falla cerrada) |
| Vendedor | "Margen por zona del mes pasado" | El margen no está disponible para su rol |

Para la evaluación automática (`make eval-live`), cree usuarios de prueba `TYPE = PERSON` con el mismo rol y territorio que las personas reales y un token de acceso programático (PAT) para cada uno:
- `ALTER USER ... ADD PROGRAMMATIC ACCESS TOKEN ...`, con una política de red, que los PAT requieren;
- guarde los tokens en `SNOWFLAKE_EVAL_TOKENS`, solo en el entorno de CI.

Auditoría:

```sql
SELECT START_TIME, USER_NAME, REQUEST_ID, TOKEN_CREDITS FROM VENTAS_IA.MONITOREO.USO_AGENTE ORDER BY START_TIME DESC;
SELECT QUERY_TEXT, USER_NAME, ROLE_NAME, START_TIME FROM SNOWFLAKE.ACCOUNT_USAGE.QUERY_HISTORY
WHERE WAREHOUSE_NAME = 'WH_ASISTENTE_VENTAS' ORDER BY START_TIME DESC LIMIT 100;
```

## 7. Canal nativo de Snowflake en Teams (alternativa)

Snowflake publica Cortex Agents en Microsoft Teams y Microsoft 365 Copilot sin gateway propio, con la integración de Teams que se configura desde Snowsight (consulte la guía vigente de Snowflake para el paso a paso). Es el camino más corto para un primer piloto. Este caso agrega el gateway porque aporta lo que el canal nativo no trae:
- verificación de cifras contra los resultados;
- comentarios de "respuesta incorrecta" que alimentan las consultas verificadas;
- compartir en un canal solo respuestas verificadas y con confirmación;
- auditoría en su nube.

Ambos caminos usan el mismo agente, la misma vista semántica y las mismas políticas, así que pueden convivir.
