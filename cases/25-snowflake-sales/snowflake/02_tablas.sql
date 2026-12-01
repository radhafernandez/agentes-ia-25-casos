-- Caso 25. Tablas de ventas. En producción, las cargan sus procesos de datos (Openflow, conectores o ELT); los
-- nombres y columnas son los que espera la vista semántica (semantica/ventas.yaml).
USE ROLE VENTAS_IA_OWNER;
USE SCHEMA {{DB}}.DATOS;

CREATE TABLE IF NOT EXISTS TERRITORIOS (
  territorio_id VARCHAR(10) PRIMARY KEY, nombre VARCHAR(100), zona VARCHAR(50), region VARCHAR(50), supervisor_login VARCHAR(200));
CREATE TABLE IF NOT EXISTS CLIENTES (
  cliente_id VARCHAR(20) PRIMARY KEY, nombre VARCHAR(200), canal VARCHAR(30), territorio_id VARCHAR(10), vendedor_login VARCHAR(200),
  telefono VARCHAR(30));
CREATE TABLE IF NOT EXISTS PRODUCTOS (
  producto_id VARCHAR(10) PRIMARY KEY, sku VARCHAR(30), marca VARCHAR(100), categoria VARCHAR(50), presentacion VARCHAR(50),
  precio_caja NUMBER(10,2), costo_caja NUMBER(10,2));
CREATE TABLE IF NOT EXISTS VENTAS (
  venta_id VARCHAR(20) PRIMARY KEY, fecha DATE, cliente_id VARCHAR(20), producto_id VARCHAR(10), territorio_id VARCHAR(10),
  cajas NUMBER(12,0), venta_neta NUMBER(14,2), costo NUMBER(14,2))
  COMMENT = 'Ventas semanales por cliente y producto (fecha = lunes de la semana)';
CREATE TABLE IF NOT EXISTS CUOTAS (
  mes DATE, territorio_id VARCHAR(10), vendedor_login VARCHAR(200), cuota_cajas NUMBER(12,0), PRIMARY KEY (mes, territorio_id));
CREATE TABLE IF NOT EXISTS SELL_OUT (
  semana DATE, distribuidor_id VARCHAR(20), producto_id VARCHAR(10), territorio_id VARCHAR(10), cajas_sell_out NUMBER(12,0),
  puntos_venta_activos NUMBER(8,0), PRIMARY KEY (semana, distribuidor_id, producto_id));

GRANT SELECT ON ALL TABLES IN SCHEMA {{DB}}.DATOS TO ROLE VENTAS_VENDEDOR;
GRANT SELECT ON FUTURE TABLES IN SCHEMA {{DB}}.DATOS TO ROLE VENTAS_VENDEDOR;
GRANT SELECT ON ALL TABLES IN SCHEMA {{DB}}.DATOS TO ROLE VENTAS_SERVICIO;
GRANT SELECT ON FUTURE TABLES IN SCHEMA {{DB}}.DATOS TO ROLE VENTAS_SERVICIO;
