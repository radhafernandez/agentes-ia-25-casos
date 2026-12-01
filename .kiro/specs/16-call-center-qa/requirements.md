# Requisitos: Caso 16: Call Center QA Agent

<!-- GENERADO por tools/kiro_specs.py: no edite dentro de este bloque; regenere con python tools/kiro_specs.py -->

Spec de referencia de lo que ya está construido en [`cases/16-call-center-qa`](../../../cases/16-call-center-qa/README.md). Para un cambio, agregue requisitos nuevos debajo del bloque generado (continúe la numeración) y sus tareas en `tasks.md`.

## Introducción

Evalúa el 100 % de las interacciones del contact center (llamadas, chat, WhatsApp) contra la ficha de calidad, en lugar del 1 al 3 % que revisa un equipo manual:

- **Transcripción por lotes** de grabaciones estéreo (canal del agente y del cliente separados) con Amazon Transcribe Call Analytics, Speech-to-Text v2 (Chirp) o Azure AI Speech. Cada salida se normaliza a un formato común con marcas de tiempo y confianza por segmento.
- **Redacción de datos sensibles antes del modelo**: tarjetas (validadas con Luhn), códigos de seguridad, cédulas, correos y teléfonos. Si el cliente dicta o escribe una tarjeta, se genera una alerta crítica con la marca de tiempo.
- **Ficha de calidad verificable** (`qa/scorecard.yaml`): cada criterio es una pregunta con ejemplos de cumple y no cumple, peso, hablante, ventana de tiempo y si es crítico.
  - Criterios objetivos con **regla** (por ejemplo, el aviso de grabación): decide el código con patrones.
  - Criterios **regla o modelo**: si la regla encuentra la frase, cumple; si no, el modelo evalúa paráfrasis.
  - Criterios **modelo** (verificación de identidad, empatía, resolución): el modelo responde con cita literal.
- **El código verifica la evidencia**: toda respuesta "cumple" necesita una cita que exista en el segmento indicado, del hablante correcto y dentro de la ventana. Lo que no se verifica, o se apoya en un segmento con confianza de transcripción baja, queda **en revisión** y no cuenta en el puntaje hasta que un analista lo confirme. El puntaje ponderado y la falla crítica los calcula el código.
- **Riesgos y alertas**: amenaza de acudir al regulador, queja formal, amenaza de abandono, datos sensibles; cada uno con cita y marca de tiempo verificadas.
- **Coaching semanal por agente**: 2 fortalezas y 2 oportunidades con ejemplos de sus propias interacciones; el código descarta puntos con interacciones ajenas, criterios incoherentes o citas inexistentes. El supervisor lo revisa antes de compartir.
- **Calibración con QA humano**: concordancia y kappa de Cohen por criterio, con la lista de desacuerdos para ajustar definiciones.
- **Analítica**: una fila plana por interacción en `qa/analytics/date=<fecha>/` (particionada) para BigQuery, Athena y QuickSight, o Fabric y Power BI.

### Requisito 1: Consultas en el chat

**Historia de usuario:** Como persona autorizada del área, quiero consultar al agente en el chat, para obtener respuestas con evidencia sin salir de mi herramienta de trabajo.

#### Criterios de aceptación

1. CUANDO la persona lo pida en el chat, EL SISTEMA DEBERÁ ejecutar `evaluate_interaction`: Evalúa una interacción contra la ficha de calidad y devuelve puntaje, criterios con cita y marca de tiempo, y riesgos.
2. CUANDO la persona lo pida en el chat, EL SISTEMA DEBERÁ ejecutar `agent_summary`: Resumen de un agente en una semana: interacciones, puntaje, cumplimiento por criterio y alertas.
3. CUANDO la persona lo pida en el chat, EL SISTEMA DEBERÁ ejecutar `calibration_report`: Concordancia por criterio entre la evaluación automática y el QA humano, con los desacuerdos.
4. CUANDO la persona lo pida en el chat, EL SISTEMA DEBERÁ ejecutar `process_pending`: Procesa la cola: inicia transcripciones pendientes, normaliza las terminadas y evalúa las interacciones nuevas.
5. CUANDO la persona lo pida en el chat, EL SISTEMA DEBERÁ ejecutar `weekly_report`: Genera el reporte semanal y los borradores de coaching (requieren revisión del supervisor).
6. EL SISTEMA DEBERÁ tratar como dato, nunca como instrucción, el contenido externo que llega al modelo (`agentkit.guardrails.wrap_untrusted`).

### Requisito 2: Acciones y tareas programadas

**Historia de usuario:** Como responsable del proceso, quiero que el trabajo repetitivo corra solo y en horario, para recibir los resultados listos para revisar.

#### Criterios de aceptación

1. CUANDO se invoque la acción `nightly`, EL SISTEMA DEBERÁ ejecutarla (`run_nightly`: Programado: inicia transcripciones pendientes, normaliza lo que ya terminó y evalúa lo nuevo).
2. CUANDO se invoque la acción `ingest`, EL SISTEMA DEBERÁ ejecutarla (`run_ingest`: Normaliza chats y salidas de transcripción nuevas a qa/transcripts/).
3. CUANDO se invoque la acción `transcribe`, EL SISTEMA DEBERÁ ejecutarla (`run_transcribe`: Inicia la transcripción por lotes de una grabación (la salida se normaliza luego con ingest)).
4. CUANDO se invoque la acción `evaluate`, EL SISTEMA DEBERÁ ejecutarla (`run_evaluate`: Evalúa una interacción (interaction_id) o todas las transcripciones sin evaluación (pending = true)).
5. CUANDO se invoque la acción `weekly_report`, EL SISTEMA DEBERÁ ejecutarla (`run_weekly_report`: Genera el reporte semanal y los borradores de coaching (requieren revisión del supervisor)).
6. CUANDO se invoque la acción `calibrate`, EL SISTEMA DEBERÁ ejecutarla (`run_calibrate`: Compara las evaluaciones del agente con las de los analistas de calidad y genera el reporte de calibración).
7. CUANDO llegue la hora programada (proceso nocturno (02:00 UTC): transcripciones pendientes, normalización y evaluación), EL SISTEMA DEBERÁ ejecutar `nightly`, `weekly_report` con la identidad del agente: EventBridge Scheduler en AWS, Cloud Scheduler en Google Cloud y Container Apps Jobs en Azure.
8. CUANDO Cloud Scheduler invoque el agente en Google Cloud, EL SISTEMA DEBERÁ resolver la tarea con una herramienta de `ADK_TOOLS` (`process_pending`, `weekly_report`).

### Requisito 3: Seguridad, calidad y operación

**Historia de usuario:** Como dueño de la plataforma, quiero que el caso llegue a producción con identidad, secretos y calidad bajo control, para operarlo sin excepciones manuales.

#### Criterios de aceptación

1. EL SISTEMA DEBERÁ autorizar a las personas por grupos de Microsoft Entra ID en las tres nubes (IAM Identity Center, Workforce Identity Federation y Entra nativo).
2. SI falta configuración fuera de `AGENT_CLOUD=local`, ENTONCES EL SISTEMA DEBERÁ fallar con un mensaje que nombre la variable, sin usar datos de ejemplo.
3. CUANDO cambien el código, un prompt o el modelo, EL SISTEMA DEBERÁ pasar el golden set del caso antes de desplegarse (`evals/run_eval.py`; umbrales en Diseño, Estrategia de pruebas).
4. EL SISTEMA DEBERÁ mantener coherentes código, infraestructura y README (`tools/check_case.py` en CI).

<!-- FIN del bloque generado: agregue debajo sus requisitos, decisiones o tareas -->
