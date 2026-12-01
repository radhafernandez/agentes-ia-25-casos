-- Caso 25. Documentos comerciales: texto original y fragmentos. scripts/deploy_snowflake.py carga DOCS_RAW desde sample_data/snow/docs
-- (o desde la carpeta que indique con --docs) antes de 05_busqueda.sql. Con PDF: stage y AI_PARSE_DOCUMENT (README).
USE ROLE VENTAS_IA_OWNER;
USE SCHEMA {{DB}}.DOCS;
USE WAREHOUSE {{WH}};

CREATE TABLE IF NOT EXISTS DOCS_RAW (doc_id VARCHAR(100) PRIMARY KEY, titulo VARCHAR(300), ruta VARCHAR(500), contenido VARCHAR,
  cargado_en TIMESTAMP_LTZ DEFAULT CURRENT_TIMESTAMP());

CREATE TABLE IF NOT EXISTS DOCS_CHUNKS (doc_id VARCHAR(100), titulo VARCHAR(300), ruta VARCHAR(500), chunk_n NUMBER, fragmento VARCHAR);
