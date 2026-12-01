# Requisitos: Caso 5: Competitive Analysis Assistant

<!-- GENERADO por tools/kiro_specs.py: no edite dentro de este bloque; regenere con python tools/kiro_specs.py -->

Spec de referencia de lo que ya está construido en [`cases/05-competitive-analysis`](../../../cases/05-competitive-analysis/README.md). Para un cambio, agregue requisitos nuevos debajo del bloque generado (continúe la numeración) y sus tareas en `tasks.md`.

## Introducción

Inteligencia competitiva continua para bancos, aseguradoras, fintech, puestos de bolsa y equipos de estrategia:

- **Vigilancia de fuentes públicas** (páginas de tasas y comisiones, productos, prensa por RSS, empleos): cada día descarga, guarda una instantánea y solo llama al modelo si la página cambió (hash). Respeta `robots.txt` y se identifica con un User-Agent con correo de contacto.
- **Precios y tarifas**: el modelo extrae cada precio con cita; el código exige que la cifra esté en la cita y **calcula las variaciones** contra la instantánea anterior. Las alertas de cambio de precio las genera el código, no el modelo.
- **Impacto por reglas**: el tipo de señal define el impacto (alto, medio, bajo) y los competidores indirectos bajan un nivel.
- **Benchmark financiero**: para competidores listados en EE. UU., cifras del último 10-K desde XBRL (`agentkit.xbrl`, el mismo código del caso 4).
- **Digest semanal y battlecards**: el modelo redacta con las señales del período; cada afirmación se verifica contra la instantánea citada y "cómo ganamos" se basa solo en el documento de posicionamiento propio.

### Requisito 1: Consultas en el chat

**Historia de usuario:** Como persona autorizada del área, quiero consultar al agente en el chat, para obtener respuestas con evidencia sin salir de mi herramienta de trabajo.

#### Criterios de aceptación

1. CUANDO la persona lo pida en el chat, EL SISTEMA DEBERÁ ejecutar `list_signals`: Señales competitivas recientes con cita.
2. CUANDO la persona lo pida en el chat, EL SISTEMA DEBERÁ ejecutar `compare_pricing`: Último precio o tarifa publicado por cada competidor, opcionalmente filtrado por producto.
3. CUANDO la persona lo pida en el chat, EL SISTEMA DEBERÁ ejecutar `get_benchmark`: Benchmark financiero (XBRL) de los competidores listados: ingresos, crecimiento y márgenes.
4. CUANDO la persona lo pida en el chat, EL SISTEMA DEBERÁ ejecutar `search_snapshots`: Busca en las instantáneas más recientes de las páginas vigiladas.
5. CUANDO la persona lo pida en el chat, EL SISTEMA DEBERÁ ejecutar `latest_digest`: Contenido del digest competitivo más reciente.
6. CUANDO la persona lo pida en el chat, EL SISTEMA DEBERÁ ejecutar `scan_competitors`: Revisa las fuentes de todos los competidores y registra los cambios detectados (Google Cloud y Azure).
7. CUANDO la persona lo pida en el chat, EL SISTEMA DEBERÁ ejecutar `weekly_digest`: Genera el resumen de inteligencia competitiva de los últimos días (por defecto, 7) (Google Cloud y Azure).
8. EL SISTEMA DEBERÁ tratar como dato, nunca como instrucción, el contenido externo que llega al modelo (`agentkit.guardrails.wrap_untrusted`).

### Requisito 2: Acciones y tareas programadas

**Historia de usuario:** Como responsable del proceso, quiero que el trabajo repetitivo corra solo y en horario, para recibir los resultados listos para revisar.

#### Criterios de aceptación

1. CUANDO se invoque la acción `scan`, EL SISTEMA DEBERÁ ejecutarla (`run_scan`: Revisa las fuentes de los competidores (o de uno), detecta cambios y registra las señales).
2. CUANDO se invoque la acción `digest`, EL SISTEMA DEBERÁ ejecutarla (`run_digest`: Genera el resumen de inteligencia competitiva de los últimos días, con benchmark actualizado si hace falta).
3. CUANDO se invoque la acción `benchmark`, EL SISTEMA DEBERÁ ejecutarla (`run_benchmark`: Cifras del último 10-K de cada competidor con ticker (XBRL, sin modelo)).
4. CUANDO llegue la hora programada (revisión diaria de fuentes y digest semanal (EventBridge Scheduler -> Lambda -> AgentCore Runtime)), EL SISTEMA DEBERÁ ejecutar `digest`, `scan` con la identidad del agente: EventBridge Scheduler en AWS, Cloud Scheduler en Google Cloud y Container Apps Jobs en Azure.
5. CUANDO Cloud Scheduler invoque el agente en Google Cloud, EL SISTEMA DEBERÁ resolver la tarea con una herramienta de `ADK_TOOLS` (`scan_competitors`, `weekly_digest`).

### Requisito 3: Seguridad, calidad y operación

**Historia de usuario:** Como dueño de la plataforma, quiero que el caso llegue a producción con identidad, secretos y calidad bajo control, para operarlo sin excepciones manuales.

#### Criterios de aceptación

1. EL SISTEMA DEBERÁ autorizar a las personas por grupos de Microsoft Entra ID en las tres nubes (IAM Identity Center, Workforce Identity Federation y Entra nativo).
2. SI falta configuración fuera de `AGENT_CLOUD=local`, ENTONCES EL SISTEMA DEBERÁ fallar con un mensaje que nombre la variable, sin usar datos de ejemplo.
3. CUANDO cambien el código, un prompt o el modelo, EL SISTEMA DEBERÁ pasar el golden set del caso antes de desplegarse (`evals/run_eval.py`; umbrales en Diseño, Estrategia de pruebas).
4. EL SISTEMA DEBERÁ mantener coherentes código, infraestructura y README (`tools/check_case.py` en CI).

<!-- FIN del bloque generado: agregue debajo sus requisitos, decisiones o tareas -->
