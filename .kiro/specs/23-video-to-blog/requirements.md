# Requisitos: Caso 23: Video to Blog Post Generator

<!-- GENERADO por tools/kiro_specs.py: no edite dentro de este bloque; regenere con python tools/kiro_specs.py -->

Spec de referencia de lo que ya está construido en [`cases/23-video-to-blog`](../../../cases/23-video-to-blog/README.md). Para un cambio, agregue requisitos nuevos debajo del bloque generado (continúe la numeración) y sus tareas en `tasks.md`.

## Introducción

Convierte videos con derechos propios (pódcast en video, webinars, conferencias, demos, clases) en artículos de blog con citas literales y su minuto. También produce capítulos para YouTube, fotogramas de momentos clave, metadatos SEO y piezas derivadas: newsletter, LinkedIn, hilo de X y carrusel de Instagram.

- **Derechos antes de procesar.** Un video entra solo si sus metadatos traen:
  - el titular de los derechos y quién los confirmó;
  - autorizaciones explícitas de cada participante: cita, imagen y si debe validar sus citas.
  Sin eso, no se extrae ni el audio.
- **Transcripción con diarización.** Hay un servicio por nube y un vocabulario que corrige solo mayúsculas y tildes de los nombres conocidos ("logistica caribe" pasa a "Logística Caribe"). No hay corrección aproximada: la transcripción es la fuente de las citas.
- **Hablantes con evidencia.** Cada etiqueta de diarización se asocia a un nombre solo con una frase literal donde la persona se presenta o la presentan. Si no hay evidencia, queda como "Hablante N": no se le atribuyen ideas por nombre ni se la cita.
- **Citas verificadas en código.** Una cita se publica solo si cumple todo esto:
  - está literal en la transcripción;
  - es de la persona a quien se atribuye;
  - esa persona autorizó ser citada;
  - no tiene cortes.
  Se publica el texto de la transcripción con su minuto, no el que escribió el modelo.
- **Fidelidad.** Cada párrafo del artículo indica los segmentos que lo sostienen:
  - el código verifica que existan, que las cifras estén en esos segmentos y que, si el párrafo nombra a alguien, cite un segmento de esa persona;
  - un modelo revisor, distinto del redactor, confirma que el párrafo dice lo que dicen sus segmentos;
  - hay un reintento con los hallazgos; lo que persista queda para el editor.
- **Validación de invitados.** Si un invitado lo exige, el agente prepara un paquete con sus citas y el contexto. El editor registra la respuesta: las citas rechazadas salen del artículo.
- **El agente no aprueba, no publica ni registra respuestas de invitados.** Lo hace el editor con `scripts/editor.py` y su identidad de Entra ID. Al CMS solo llega como borrador o pendiente.
- **Costo por minuto procesado.** Se estima por video y se respetan dos topes: duración máxima por video y minutos por mes.

### Requisito 1: Consultas en el chat

**Historia de usuario:** Como persona autorizada del área, quiero consultar al agente en el chat, para obtener respuestas con evidencia sin salir de mi herramienta de trabajo.

#### Criterios de aceptación

1. CUANDO la persona lo pida en el chat, EL SISTEMA DEBERÁ ejecutar `process_pending`: Procesa los videos nuevos o en curso: transcripción, borrador, citas verificadas y derivados.
2. CUANDO la persona lo pida en el chat, EL SISTEMA DEBERÁ ejecutar `video_status`: Estado de un video, hallazgos y costo estimado.
3. CUANDO la persona lo pida en el chat, EL SISTEMA DEBERÁ ejecutar `list_videos`: Videos y su estado.
4. CUANDO la persona lo pida en el chat, EL SISTEMA DEBERÁ ejecutar `search_archive`: Busca en las transcripciones del archivo y devuelve fragmentos con video, hablante y minuto.
5. CUANDO la persona lo pida en el chat, EL SISTEMA DEBERÁ ejecutar `monthly_report`: KPIs del mes (AAAA-MM; "anterior": el que acaba de cerrar; vacío: el actual): videos, minutos, aprobados, horas hasta aprobar y costo por minuto.
6. EL SISTEMA DEBERÁ tratar como dato, nunca como instrucción, el contenido externo que llega al modelo (`agentkit.guardrails.wrap_untrusted`).

### Requisito 2: Acciones y tareas programadas

**Historia de usuario:** Como responsable del proceso, quiero que el trabajo repetitivo corra solo y en horario, para recibir los resultados listos para revisar.

#### Criterios de aceptación

1. CUANDO se invoque la acción `process`, EL SISTEMA DEBERÁ ejecutarla (`run_process`: Programado: inicia lo nuevo, recoge transcripciones terminadas y redacta borradores. Idempotente).
2. CUANDO se invoque la acción `status`, EL SISTEMA DEBERÁ ejecutarla (`run_status`: Estado de un video en el flujo: historial reciente, costo, observaciones y versión del borrador).
3. CUANDO se invoque la acción `report`, EL SISTEMA DEBERÁ ejecutarla (`run_report`: KPIs: videos, minutos, artículos aprobados, horas hasta la aprobación, exactitud de citas y costo por minuto).
4. CUANDO llegue la hora programada (caso 23 en AWS: Amazon Transcribe con diarización, vocabulario personalizado opcional, tareas programadas), EL SISTEMA DEBERÁ ejecutar `process`, `report` con la identidad del agente: EventBridge Scheduler en AWS, Cloud Scheduler en Google Cloud y Container Apps Jobs en Azure.
5. CUANDO Cloud Scheduler invoque el agente en Google Cloud, EL SISTEMA DEBERÁ resolver la tarea con una herramienta de `ADK_TOOLS` (`monthly_report`, `process_pending`).

### Requisito 3: Decisiones de personas con su identidad

**Historia de usuario:** Como responsable de una decisión con impacto, quiero tomarla con mi propia identidad, para que quede atribuida a mí y ni el modelo ni otra persona puedan tomarla en mi nombre.

#### Criterios de aceptación

1. CUANDO una persona ejecute `scripts/editor.py` (decisiones del editor, con SU identidad de la nube), EL SISTEMA DEBERÁ registrar como responsable su identidad de la nube (`agentkit.whoami`), no un dato declarado.
2. EL SISTEMA NO DEBERÁ exponer decisiones con impacto como herramientas del modelo (`TOOLS`, `ADK_TOOLS`) ni como acciones del runtime (`ACTIONS`).

### Requisito 4: Seguridad, calidad y operación

**Historia de usuario:** Como dueño de la plataforma, quiero que el caso llegue a producción con identidad, secretos y calidad bajo control, para operarlo sin excepciones manuales.

#### Criterios de aceptación

1. EL SISTEMA DEBERÁ autorizar a las personas por grupos de Microsoft Entra ID en las tres nubes (IAM Identity Center, Workforce Identity Federation y Entra nativo).
2. SI falta configuración fuera de `AGENT_CLOUD=local`, ENTONCES EL SISTEMA DEBERÁ fallar con un mensaje que nombre la variable, sin usar datos de ejemplo.
3. CUANDO cambien el código, un prompt o el modelo, EL SISTEMA DEBERÁ pasar el golden set del caso antes de desplegarse (`evals/run_eval.py`; umbrales en Diseño, Estrategia de pruebas).
4. EL SISTEMA DEBERÁ mantener coherentes código, infraestructura y README (`tools/check_case.py` en CI).

<!-- FIN del bloque generado: agregue debajo sus requisitos, decisiones o tareas -->
