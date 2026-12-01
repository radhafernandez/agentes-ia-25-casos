-- Caso 25. Fragmentos y Cortex Search. deploy_snowflake.py corre este archivo después de cargar DOCS_RAW; vuelva a
-- correrlo (o --solo-docs) cada vez que cambien los documentos.
USE ROLE VENTAS_IA_OWNER;
USE SCHEMA {{DB}}.DOCS;
USE WAREHOUSE {{WH}};

-- Fragmentos de 1500 caracteres con 200 de solape; deploy_snowflake.py vuelve a correr esto después de cada carga
INSERT OVERWRITE INTO DOCS_CHUNKS
  SELECT d.doc_id, d.titulo, d.ruta, c.index::NUMBER, c.value::VARCHAR
  FROM DOCS_RAW d,
       LATERAL FLATTEN(input => SNOWFLAKE.CORTEX.SPLIT_TEXT_RECURSIVE_CHARACTER(d.contenido, 'markdown', 1500, 200)) c;

CREATE OR REPLACE CORTEX SEARCH SERVICE BUSQUEDA_COMERCIAL
  ON fragmento
  ATTRIBUTES titulo, doc_id
  WAREHOUSE = {{WH}}
  TARGET_LAG = '1 hour'
  COMMENT = 'Políticas comerciales, catálogo y crédito'
AS (SELECT fragmento, titulo, doc_id, ruta, chunk_n FROM DOCS_CHUNKS);

GRANT USAGE ON CORTEX SEARCH SERVICE BUSQUEDA_COMERCIAL TO ROLE VENTAS_VENDEDOR;
GRANT USAGE ON CORTEX SEARCH SERVICE BUSQUEDA_COMERCIAL TO ROLE VENTAS_SERVICIO;
