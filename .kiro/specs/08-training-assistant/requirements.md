# Requisitos: Caso 8: Staff Training Assistant

<!-- GENERADO por tools/kiro_specs.py: no edite dentro de este bloque; regenere con python tools/kiro_specs.py -->

Spec de referencia de lo que ya está construido en [`cases/08-training-assistant`](../../../cases/08-training-assistant/README.md). Para un cambio, agregue requisitos nuevos debajo del bloque generado (continúe la numeración) y sus tareas en `tasks.md`.

## Introducción

Capacitación del personal a partir de los procedimientos internos vigentes: centros de contacto, sucursales bancarias, hoteles, clínicas, plantas y equipos de campo.

- **Curso desde los documentos**: el modelo propone módulos, objetivos observables, puntos clave y preguntas de opción múltiple. Cada punto clave y cada pregunta lleva cita literal; el código descarta lo que no cita bien, las preguntas con opciones repetidas o "todas las anteriores" y los puntos con cifras sin respaldo.
- **Revisión humana obligatoria**: el curso nace como borrador con un manual Word que incluye el banco de preguntas y lo descartado. Solo el dueño del contenido lo publica, con `scripts/owner.py` y su propia identidad de la nube: publicar no es herramienta del modelo ni acción del runtime, y el aprobador queda registrado sin ser un dato declarado.
- **Práctica con repetición espaciada (Leitner)**: cada colaborador recibe primero lo que tiene vencido; acertar sube de caja (1, 3, 7, 14, 30 días), fallar vuelve a la caja 1. La calificación es código, no modelo.
- **Certificación** con puntaje mínimo y dominio del 80 % del banco.
- **Tutor** que responde dudas solo con los procedimientos y escala al supervisor lo que no está documentado.
- **xAPI** por cada respuesta y resultado, para el LRS del LMS (Moodle, Cornerstone, Docebo, SuccessFactors Learning).

### Requisito 1: Consultas en el chat

**Historia de usuario:** Como persona autorizada del área, quiero consultar al agente en el chat, para obtener respuestas con evidencia sin salir de mi herramienta de trabajo.

#### Criterios de aceptación

1. CUANDO la persona lo pida en el chat, EL SISTEMA DEBERÁ ejecutar `ask_tutor`: Responde dudas sobre los procedimientos del curso con citas; si no está en los documentos, escala al supervisor.
2. CUANDO la persona lo pida en el chat, EL SISTEMA DEBERÁ ejecutar `start_quiz`: Inicia una práctica con preguntas que te tocan hoy (repetición espaciada) (solo AWS).
3. CUANDO la persona lo pida en el chat, EL SISTEMA DEBERÁ ejecutar `submit_answers`: Califica tus respuestas y actualiza tu progreso (solo AWS).
4. CUANDO la persona lo pida en el chat, EL SISTEMA DEBERÁ ejecutar `my_progress`: Tu avance: intentos, dominio y objetivos a reforzar (solo AWS).
5. CUANDO la persona lo pida en el chat, EL SISTEMA DEBERÁ ejecutar `progress_report`: Genera el reporte de avance del curso (Excel por colaborador y por objetivo) (Google Cloud y Azure).
6. EL SISTEMA DEBERÁ tratar como dato, nunca como instrucción, el contenido externo que llega al modelo (`agentkit.guardrails.wrap_untrusted`).

### Requisito 2: Acciones y tareas programadas

**Historia de usuario:** Como responsable del proceso, quiero que el trabajo repetitivo corra solo y en horario, para recibir los resultados listos para revisar.

#### Criterios de aceptación

1. CUANDO se invoque la acción `build_course`, EL SISTEMA DEBERÁ ejecutarla (`run_build_course`: Construye el curso en borrador desde las fuentes aprobadas (módulos, preguntas y manual) y deja la solicitud de aprobación del dueño).
2. CUANDO se invoque la acción `start_quiz`, EL SISTEMA DEBERÁ ejecutarla (`run_start_quiz`: Inicia una práctica con preguntas que te tocan hoy (repetición espaciada)).
3. CUANDO se invoque la acción `submit_answers`, EL SISTEMA DEBERÁ ejecutarla (`run_submit`: Califica tus respuestas y actualiza tu progreso).
4. CUANDO se invoque la acción `report`, EL SISTEMA DEBERÁ ejecutarla (`run_report`: Genera el reporte de avance del curso en Excel, por colaborador y por objetivo).
5. CUANDO llegue la hora programada (reporte semanal de avance del curso (lunes 7:00 a. m.). Antes de aplicar: make package-scheduler-aws), EL SISTEMA DEBERÁ ejecutar `report` con la identidad del agente: EventBridge Scheduler en AWS, Cloud Scheduler en Google Cloud y Container Apps Jobs en Azure.
6. CUANDO Cloud Scheduler invoque el agente en Google Cloud, EL SISTEMA DEBERÁ resolver la tarea con una herramienta de `ADK_TOOLS` (`progress_report`).

### Requisito 3: Decisiones de personas con su identidad

**Historia de usuario:** Como responsable de una decisión con impacto, quiero tomarla con mi propia identidad, para que quede atribuida a mí y ni el modelo ni otra persona puedan tomarla en mi nombre.

#### Criterios de aceptación

1. CUANDO una persona ejecute `scripts/owner.py` (decisión del dueño del contenido con SU identidad de la nube: revisar el estado y publicar un curso), EL SISTEMA DEBERÁ registrar como responsable su identidad de la nube (`agentkit.whoami`), no un dato declarado.
2. EL SISTEMA NO DEBERÁ exponer decisiones con impacto como herramientas del modelo (`TOOLS`, `ADK_TOOLS`) ni como acciones del runtime (`ACTIONS`).

### Requisito 4: Seguridad, calidad y operación

**Historia de usuario:** Como dueño de la plataforma, quiero que el caso llegue a producción con identidad, secretos y calidad bajo control, para operarlo sin excepciones manuales.

#### Criterios de aceptación

1. EL SISTEMA DEBERÁ autorizar a las personas por grupos de Microsoft Entra ID en las tres nubes (IAM Identity Center, Workforce Identity Federation y Entra nativo).
2. SI falta configuración fuera de `AGENT_CLOUD=local`, ENTONCES EL SISTEMA DEBERÁ fallar con un mensaje que nombre la variable, sin usar datos de ejemplo.
3. CUANDO cambien el código, un prompt o el modelo, EL SISTEMA DEBERÁ pasar el golden set del caso antes de desplegarse (`evals/run_eval.py`; umbrales en Diseño, Estrategia de pruebas).
4. EL SISTEMA DEBERÁ mantener coherentes código, infraestructura y README (`tools/check_case.py` en CI).

<!-- FIN del bloque generado: agregue debajo sus requisitos, decisiones o tareas -->
