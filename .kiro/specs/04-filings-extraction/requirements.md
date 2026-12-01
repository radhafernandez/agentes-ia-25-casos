# Requisitos: Caso 4: 10-Q/10-K Documents Extraction

<!-- GENERADO por tools/kiro_specs.py: no edite dentro de este bloque; regenere con python tools/kiro_specs.py -->

Spec de referencia de lo que ya está construido en [`cases/04-filings-extraction`](../../../cases/04-filings-extraction/README.md). Para un cambio, agregue requisitos nuevos debajo del bloque generado (continúe la numeración) y sus tareas en `tasks.md`.

## Introducción

Extracción estructurada de reportes periódicos para analistas de crédito, renta variable, riesgo y data teams:

- **Emisores SEC (10-K, 10-Q, 20-F)**: las cifras salen de **XBRL** (`companyfacts` de la SEC) en código, sin modelo, con el concepto us-gaap de cada valor. El modelo se usa solo para lo que XBRL no estructura: factores de riesgo (con cita), causas explicadas en el MD&A, perspectivas, liquidez y litigios. La comparación de factores de riesgo con el año anterior (nuevos y eliminados) también es código.
- **Emisores sin XBRL** (bonos y acciones locales, por ejemplo reportes a la SIMV o a la Bolsa de Valores de la República Dominicana, estados auditados de prestatarios): el modelo extrae las partidas con cita, el código exige que la cita contenga la cifra y verifica las identidades contables (activos = pasivos + patrimonio, utilidad neta en resultados = flujo de efectivo, etc.).

Salidas: Excel con cifras, métricas derivadas como **fórmulas de Excel**, factores de riesgo marcados como nuevos/persisten/eliminados, MD&A con citas y hoja de controles; JSONL listo para el data warehouse.

### Requisito 1: Consultas en el chat

**Historia de usuario:** Como persona autorizada del área, quiero consultar al agente en el chat, para obtener respuestas con evidencia sin salir de mi herramienta de trabajo.

#### Criterios de aceptación

1. CUANDO la persona lo pida en el chat, EL SISTEMA DEBERÁ ejecutar `get_financials`: Cifras XBRL oficiales y métricas derivadas del filing (extrae el filing si no existe).
2. CUANDO la persona lo pida en el chat, EL SISTEMA DEBERÁ ejecutar `get_risk_factors`: Factores de riesgo con cita, opcionalmente filtrados por categoría.
3. CUANDO la persona lo pida en el chat, EL SISTEMA DEBERÁ ejecutar `compare_risk_factors`: Factores de riesgo nuevos y eliminados frente al filing comparable anterior.
4. CUANDO la persona lo pida en el chat, EL SISTEMA DEBERÁ ejecutar `search_filing`: Busca texto en el último filing consultado (secciones de riesgos, MD&A y litigios).
5. CUANDO la persona lo pida en el chat, EL SISTEMA DEBERÁ ejecutar `extract_statements`: Extrae y valida estados financieros de un PDF o TXT cargado en statements/inbox/.
6. CUANDO la persona lo pida en el chat, EL SISTEMA DEBERÁ ejecutar `process_coverage`: Procesa el último filing de cada emisor del universo de cobertura que aún no tenga salida (idempotente) (Google Cloud y Azure).
7. EL SISTEMA DEBERÁ tratar como dato, nunca como instrucción, el contenido externo que llega al modelo (`agentkit.guardrails.wrap_untrusted`).

### Requisito 2: Acciones y tareas programadas

**Historia de usuario:** Como responsable del proceso, quiero que el trabajo repetitivo corra solo y en horario, para recibir los resultados listos para revisar.

#### Criterios de aceptación

1. CUANDO se invoque la acción `extract_filing`, EL SISTEMA DEBERÁ ejecutarla (`run_extract_filing`: Extrae estados financieros (XBRL) y factores de riesgo de un 10-K o 10-Q y guarda JSON, Excel y hechos citables).
2. CUANDO se invoque la acción `extract_statements`, EL SISTEMA DEBERÁ ejecutarla (`run_extract_statements`: Extrae y valida estados financieros de un PDF o TXT cargado en statements/inbox/).
3. CUANDO se invoque la acción `batch_extract`, EL SISTEMA DEBERÁ ejecutarla (`run_batch`: Procesa el último filing de cada emisor del universo si aún no tiene salida (idempotente)).
4. CUANDO llegue la hora programada (OCR de estados financieros escaneados (Textract) y extracción programada de filings), EL SISTEMA DEBERÁ ejecutar `batch_extract` con la identidad del agente: EventBridge Scheduler en AWS, Cloud Scheduler en Google Cloud y Container Apps Jobs en Azure.
5. CUANDO Cloud Scheduler invoque el agente en Google Cloud, EL SISTEMA DEBERÁ resolver la tarea con una herramienta de `ADK_TOOLS` (`process_coverage`).

### Requisito 3: Seguridad, calidad y operación

**Historia de usuario:** Como dueño de la plataforma, quiero que el caso llegue a producción con identidad, secretos y calidad bajo control, para operarlo sin excepciones manuales.

#### Criterios de aceptación

1. EL SISTEMA DEBERÁ autorizar a las personas por grupos de Microsoft Entra ID en las tres nubes (IAM Identity Center, Workforce Identity Federation y Entra nativo).
2. SI falta configuración fuera de `AGENT_CLOUD=local`, ENTONCES EL SISTEMA DEBERÁ fallar con un mensaje que nombre la variable, sin usar datos de ejemplo.
3. CUANDO cambien el código, un prompt o el modelo, EL SISTEMA DEBERÁ pasar el golden set del caso antes de desplegarse (`evals/run_eval.py`; umbrales en Diseño, Estrategia de pruebas).
4. EL SISTEMA DEBERÁ mantener coherentes código, infraestructura y README (`tools/check_case.py` en CI).

<!-- FIN del bloque generado: agregue debajo sus requisitos, decisiones o tareas -->
