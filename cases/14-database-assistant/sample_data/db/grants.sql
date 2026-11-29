-- Permisos del rol del agente (lo ejecuta scripts/seed.py con el administrador). {{AGENT_ROLE}} se reemplaza por el usuario
-- del agente: agent_ro (AWS, IAM), <cuenta-de-servicio>@<proyecto>.iam (GCP) o el nombre de la identidad administrada (Azure).
-- Defensa en profundidad: aunque el agente valida el SQL, la base solo permite lectura y oculta las columnas personales.
CREATE EXTENSION IF NOT EXISTS pg_stat_statements;
GRANT USAGE ON SCHEMA ventas TO "{{AGENT_ROLE}}";
GRANT SELECT ON ventas.vendedores, ventas.productos, ventas.facturas, ventas.factura_lineas TO "{{AGENT_ROLE}}";
GRANT SELECT (id, nombre, provincia, segmento, notas, creado_en) ON ventas.clientes TO "{{AGENT_ROLE}}";
GRANT pg_read_all_stats TO "{{AGENT_ROLE}}";
ALTER ROLE "{{AGENT_ROLE}}" SET default_transaction_read_only = on;
ALTER ROLE "{{AGENT_ROLE}}" SET statement_timeout = '15s';
ALTER ROLE "{{AGENT_ROLE}}" SET idle_in_transaction_session_timeout = '30s';
