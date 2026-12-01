-- Caso 25. Acceso por fila (territorio) y enmascaramiento. Fallan cerrado: quien no está en las tablas de acceso no ve
-- filas, incluidos los administradores. La vista semántica, Cortex Analyst y el agente heredan estas políticas.
USE ROLE VENTAS_IA_OWNER;
USE SCHEMA {{DB}}.SEGURIDAD;

CREATE TABLE IF NOT EXISTS ACCESO_TERRITORIO (user_name VARCHAR(200), territorio_id VARCHAR(10), PRIMARY KEY (user_name, territorio_id))
  COMMENT = 'Nombre de usuario de Snowflake (CURRENT_USER) y territorio que puede ver';
CREATE TABLE IF NOT EXISTS ACCESO_TOTAL (user_name VARCHAR(200) PRIMARY KEY, motivo VARCHAR(200))
  COMMENT = 'Usuarios que ven todos los territorios: gerencia nacional, BI y el usuario de servicio';

CREATE ROW ACCESS POLICY IF NOT EXISTS RAP_TERRITORIO AS (p_territorio VARCHAR) RETURNS BOOLEAN ->
  EXISTS (SELECT 1 FROM {{DB}}.SEGURIDAD.ACCESO_TOTAL t WHERE t.user_name = CURRENT_USER())
  OR EXISTS (SELECT 1 FROM {{DB}}.SEGURIDAD.ACCESO_TERRITORIO a WHERE a.user_name = CURRENT_USER() AND a.territorio_id = p_territorio)
  COMMENT = 'Cada usuario ve los territorios asignados; falla cerrado';

-- Teléfono de clientes: solo BI. Costo (y por lo tanto margen): supervisores, BI y servicio.
CREATE MASKING POLICY IF NOT EXISTS MP_TELEFONO AS (val VARCHAR) RETURNS VARCHAR ->
  CASE WHEN IS_ROLE_IN_SESSION('VENTAS_BI') THEN val ELSE '***' END;
CREATE MASKING POLICY IF NOT EXISTS MP_COSTO AS (val NUMBER(14,2)) RETURNS NUMBER(14,2) ->
  CASE WHEN IS_ROLE_IN_SESSION('VENTAS_SUPERVISOR') OR IS_ROLE_IN_SESSION('VENTAS_SERVICIO') THEN val ELSE NULL END;
CREATE MASKING POLICY IF NOT EXISTS MP_COSTO_CAJA AS (val NUMBER(10,2)) RETURNS NUMBER(10,2) ->
  CASE WHEN IS_ROLE_IN_SESSION('VENTAS_SUPERVISOR') OR IS_ROLE_IN_SESSION('VENTAS_SERVICIO') THEN val ELSE NULL END;

-- Se aplican una sola vez; para cambiar una política use ALTER ... SET BODY (ver snowflake/README.md)
ALTER TABLE {{DB}}.DATOS.VENTAS ADD ROW ACCESS POLICY RAP_TERRITORIO ON (territorio_id);
ALTER TABLE {{DB}}.DATOS.CLIENTES ADD ROW ACCESS POLICY RAP_TERRITORIO ON (territorio_id);
ALTER TABLE {{DB}}.DATOS.CUOTAS ADD ROW ACCESS POLICY RAP_TERRITORIO ON (territorio_id);
ALTER TABLE {{DB}}.DATOS.SELL_OUT ADD ROW ACCESS POLICY RAP_TERRITORIO ON (territorio_id);
ALTER TABLE {{DB}}.DATOS.CLIENTES MODIFY COLUMN telefono SET MASKING POLICY MP_TELEFONO;
ALTER TABLE {{DB}}.DATOS.VENTAS MODIFY COLUMN costo SET MASKING POLICY MP_COSTO;
ALTER TABLE {{DB}}.DATOS.PRODUCTOS MODIFY COLUMN costo_caja SET MASKING POLICY MP_COSTO_CAJA;
