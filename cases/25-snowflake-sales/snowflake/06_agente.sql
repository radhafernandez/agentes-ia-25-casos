-- Caso 25. Cortex Agent: orquesta Cortex Analyst (vista semántica) y Cortex Search (documentos).
-- La vista semántica se crea antes con semantica/ventas.yaml (scripts/deploy_snowflake.py).
USE ROLE VENTAS_IA_OWNER;
USE SCHEMA {{DB}}.APP;

GRANT SELECT ON SEMANTIC VIEW {{DB}}.SEMANTICA.VENTAS TO ROLE VENTAS_VENDEDOR;
GRANT SELECT ON SEMANTIC VIEW {{DB}}.SEMANTICA.VENTAS TO ROLE VENTAS_SERVICIO;

CREATE OR REPLACE AGENT ASISTENTE_VENTAS
  COPY GRANTS
  COMMENT = 'Asistente de análisis comercial (caso 25)'
  FROM SPECIFICATION
$$
models:
  orchestration: {{ORCHESTRATION_MODEL}}
orchestration:
  budget:
    seconds: 60
    tokens: 24000
instructions:
  response: >-
    Responde en español, breve y con cifras exactas tal como salen de los resultados. Indica el periodo y la unidad
    (cajas o USD). Si una cifra no está en los resultados de la herramienta, no la menciones. Para políticas, cita el
    documento. Si la pregunta pide datos que el usuario no puede ver, di que no hay datos para su acceso; no supongas.
  orchestration: >-
    Usa VentasAnalyst para cualquier cifra de ventas, cuotas, sell-out o clientes. Usa PoliticasSearch para descuentos,
    crédito, catálogo y reglas comerciales. "Venta neta" es en USD después de descuentos; "volumen" es en cajas;
    "cumplimiento" es cajas vendidas entre cuota en cajas del mes. La semana empieza el lunes. Nunca inventes datos.
  sample_questions:
    - question: "¿Cuál fue la venta neta por canal el mes pasado?"
    - question: "¿Cómo va el cumplimiento de cuota de este mes por territorio?"
    - question: "¿Qué clientes bajaron más su volumen en las últimas cuatro semanas?"
    - question: "¿Cuánto descuento adicional puedo dar sin aprobación?"
tools:
  - tool_spec:
      type: cortex_analyst_text_to_sql
      name: VentasAnalyst
      description: "Ventas semanales, cuotas mensuales, sell-out de distribuidores, clientes, productos y territorios"
  - tool_spec:
      type: cortex_search
      name: PoliticasSearch
      description: "Política de descuentos, catálogo de productos y política de crédito"
tool_resources:
  VentasAnalyst:
    semantic_view: "{{DB}}.SEMANTICA.VENTAS"
    execution_environment:
      type: warehouse
      warehouse: "{{WH}}"
      query_timeout: 60
  PoliticasSearch:
    search_service: "{{DB}}.DOCS.BUSQUEDA_COMERCIAL"
    max_results: "4"
    id_column: "doc_id"
    title_column: "titulo"
$$;

GRANT USAGE ON AGENT ASISTENTE_VENTAS TO ROLE VENTAS_VENDEDOR;
GRANT USAGE ON AGENT ASISTENTE_VENTAS TO ROLE VENTAS_SERVICIO;
