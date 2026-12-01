-- Caso 25. External OAuth con Microsoft Entra ID: el gateway reenvía el token de cada persona (emitido para el recurso
-- de Snowflake en Entra ID) y Snowflake lo valida y abre la sesión con su usuario y su rol predeterminado.
-- Ejecuta: ACCOUNTADMIN. Pasos en Entra ID: snowflake/README.md, sección 2.
USE ROLE ACCOUNTADMIN;

CREATE SECURITY INTEGRATION IF NOT EXISTS ENTRA_ASISTENTE_VENTAS
  TYPE = EXTERNAL_OAUTH
  ENABLED = TRUE
  EXTERNAL_OAUTH_TYPE = AZURE
  EXTERNAL_OAUTH_ISSUER = 'https://sts.windows.net/{{ENTRA_TENANT_ID}}/'
  EXTERNAL_OAUTH_JWS_KEYS_URL = 'https://login.microsoftonline.com/{{ENTRA_TENANT_ID}}/discovery/v2.0/keys'
  EXTERNAL_OAUTH_AUDIENCE_LIST = ('{{SNOWFLAKE_APP_ID_URI}}')
  EXTERNAL_OAUTH_TOKEN_USER_MAPPING_CLAIM = 'upn'
  EXTERNAL_OAUTH_SNOWFLAKE_USER_MAPPING_ATTRIBUTE = 'LOGIN_NAME'
  EXTERNAL_OAUTH_ANY_ROLE_MODE = 'ENABLE'
  COMMENT = 'Personas del asistente de ventas (caso 25): sesión con su usuario y rol predeterminado';
-- EXTERNAL_OAUTH_BLOCKED_ROLES_LIST queda en su valor por defecto: ACCOUNTADMIN, ORGADMIN y SECURITYADMIN no se
-- pueden usar con estos tokens.
DESC SECURITY INTEGRATION ENTRA_ASISTENTE_VENTAS;
