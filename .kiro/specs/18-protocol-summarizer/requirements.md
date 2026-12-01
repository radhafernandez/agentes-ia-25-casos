# Requisitos: Caso 18: Protocol Summarizer

<!-- GENERADO por tools/kiro_specs.py: no edite dentro de este bloque; regenere con python tools/kiro_specs.py -->

Spec de referencia de lo que ya está construido en [`cases/18-protocol-summarizer`](../../../cases/18-protocol-summarizer/README.md). Para un cambio, agregue requisitos nuevos debajo del bloque generado (continúe la numeración) y sus tareas en `tasks.md`.

## Introducción

Resume y operacionaliza protocolos de ensayos clínicos para el equipo del sitio de investigación (coordinadores, investigadores, farmacia, laboratorio):

- **Extracción estructurada con cita**: sinopsis, criterios de inclusión y exclusión atómicos, calendario de visitas (día objetivo, ventana, procedimientos), dosis y ajustes, medicación concomitante prohibida y permitida. Cada elemento lleva la línea literal del protocolo y se descarta si la cita no existe.
- **Controles del calendario**: el día y la ventana deben aparecer en la cita; días crecientes, ventanas no negativas y sin solapamiento entre visitas; procedimientos presentes en la línea citada.
- **Salidas versionadas**: sinopsis (Word), checklist de elegibilidad (Excel con lista Sí/No y fórmula de resultado), calendario (matriz de visitas y procedimientos más una calculadora de fechas con fórmulas a partir de la fecha de aleatorización). Todas indican el estudio y la versión.
- **Diferencial de enmiendas determinista**: compara la versión nueva con la anterior (criterios agregados, eliminados o modificados; visitas y ventanas; procedimientos por visita; dosis; medicación concomitante). El modelo solo explica el impacto y la acción por rol de cambios ya detectados; los materiales a actualizar los asigna el código. Aviso opcional por webhook (Google Chat, Teams o Slack).
- **Preguntas del sitio con cita exacta**: si el protocolo no lo responde, la respuesta es escalar al monitor o al investigador principal. Nunca responde sin cita verificada.
- **Precalificación (opcional)**: con aprobación del comité de ética (`prescreen_approved`) y una lista explícita de pacientes del sitio, evalúa con código las reglas de cada criterio contra FHIR (edad, diagnósticos CIE-10, laboratorios LOINC recientes, medicación activa o iniciada recientemente). Lista posibles candidatos y lo que falta verificar a mano; nunca declara elegibilidad ni enrola.

### Requisito 1: Consultas en el chat

**Historia de usuario:** Como persona autorizada del área, quiero consultar al agente en el chat, para obtener respuestas con evidencia sin salir de mi herramienta de trabajo.

#### Criterios de aceptación

1. CUANDO la persona lo pida en el chat, EL SISTEMA DEBERÁ ejecutar `ask_protocol`: Responde una pregunta sobre el protocolo vigente del estudio con cita exacta, o indica escalar si no está.
2. CUANDO la persona lo pida en el chat, EL SISTEMA DEBERÁ ejecutar `amendment_changes`: Cambios de una versión respecto de la anterior, con impacto por rol y materiales a actualizar.
3. CUANDO la persona lo pida en el chat, EL SISTEMA DEBERÁ ejecutar `visit_schedule`: Calendario de visitas de la versión vigente: día objetivo, ventana y procedimientos.
4. CUANDO la persona lo pida en el chat, EL SISTEMA DEBERÁ ejecutar `check_new_versions`: Procesa las versiones nuevas de protocolos cargadas (lo usa la tarea programada).
5. EL SISTEMA DEBERÁ tratar como dato, nunca como instrucción, el contenido externo que llega al modelo (`agentkit.guardrails.wrap_untrusted`).

### Requisito 2: Acciones y tareas programadas

**Historia de usuario:** Como responsable del proceso, quiero que el trabajo repetitivo corra solo y en horario, para recibir los resultados listos para revisar.

#### Criterios de aceptación

1. CUANDO se invoque la acción `process_version`, EL SISTEMA DEBERÁ ejecutarla (`run_process_version`: Procesa una versión del protocolo: extrae la especificación y genera sinopsis, lista de elegibilidad, calendario y, si hay versión anterior, el resumen de cambios).
2. CUANDO se invoque la acción `check_new_versions`, EL SISTEMA DEBERÁ ejecutarla (`run_check_new_versions`: Programado (diario): procesa versiones cargadas que aún no tienen salidas (en orden, para que exista el diferencial)).
3. CUANDO se invoque la acción `ask`, EL SISTEMA DEBERÁ ejecutarla (`run_ask`: Responde una pregunta sobre la versión vigente del protocolo con citas, o dice que no está en el documento).
4. CUANDO se invoque la acción `prescreen`, EL SISTEMA DEBERÁ ejecutarla (`run_prescreen`: Precalifica pacientes del sitio contra los criterios de elegibilidad, solo con aprobación del comité de ética y una lista explícita de pacientes).
5. CUANDO llegue la hora programada (diario (10:00 UTC = 6:00 a. m. en Santo Domingo): procesa versiones nuevas de protocolos y notifica las enmiendas), EL SISTEMA DEBERÁ ejecutar `check_new_versions` con la identidad del agente: EventBridge Scheduler en AWS, Cloud Scheduler en Google Cloud y Container Apps Jobs en Azure.
6. CUANDO Cloud Scheduler invoque el agente en Google Cloud, EL SISTEMA DEBERÁ resolver la tarea con una herramienta de `ADK_TOOLS` (`check_new_versions`).

### Requisito 3: Seguridad, calidad y operación

**Historia de usuario:** Como dueño de la plataforma, quiero que el caso llegue a producción con identidad, secretos y calidad bajo control, para operarlo sin excepciones manuales.

#### Criterios de aceptación

1. EL SISTEMA DEBERÁ autorizar a las personas por grupos de Microsoft Entra ID en las tres nubes (IAM Identity Center, Workforce Identity Federation y Entra nativo).
2. SI falta configuración fuera de `AGENT_CLOUD=local`, ENTONCES EL SISTEMA DEBERÁ fallar con un mensaje que nombre la variable, sin usar datos de ejemplo.
3. CUANDO cambien el código, un prompt o el modelo, EL SISTEMA DEBERÁ pasar el golden set del caso antes de desplegarse (`evals/run_eval.py`; umbrales en Diseño, Estrategia de pruebas).
4. EL SISTEMA DEBERÁ mantener coherentes código, infraestructura y README (`tools/check_case.py` en CI).

<!-- FIN del bloque generado: agregue debajo sus requisitos, decisiones o tareas -->
