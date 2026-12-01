-- Caso 25. Usuario de servicio sin secretos: federación de identidades de la carga de trabajo (WIF). El runtime del
-- agente (rol de AgentCore, cuenta de servicio de Agent Engine o identidad administrada de Azure) se autentica con su
-- identidad de nube. deploy_snowflake.py arma {{WORKLOAD_IDENTITY}} con --wif aws|gcp|azure y el valor de Terraform.
-- Para cambiar de nube o de identidad: DROP USER SVC_ASISTENTE_VENTAS y vuelva a correr este archivo.
USE ROLE ACCOUNTADMIN;

CREATE USER IF NOT EXISTS SVC_ASISTENTE_VENTAS
  TYPE = SERVICE
  WORKLOAD_IDENTITY = ({{WORKLOAD_IDENTITY}})
  DEFAULT_ROLE = VENTAS_SERVICIO
  DEFAULT_WAREHOUSE = {{WH}}
  COMMENT = 'Runtime del asistente de ventas (caso 25): resumen semanal, uso y consultas de BI';
GRANT ROLE VENTAS_SERVICIO TO USER SVC_ASISTENTE_VENTAS;

USE ROLE VENTAS_IA_OWNER;
MERGE INTO {{DB}}.SEGURIDAD.ACCESO_TOTAL t USING (SELECT 'SVC_ASISTENTE_VENTAS' AS user_name) s ON t.user_name = s.user_name
  WHEN NOT MATCHED THEN INSERT (user_name, motivo) VALUES ('SVC_ASISTENTE_VENTAS', 'resumen semanal y uso (servicio)');
