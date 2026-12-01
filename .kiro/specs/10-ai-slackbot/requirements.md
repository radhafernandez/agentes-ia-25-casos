# Requisitos: Caso 10: AI Slackbot

<!-- GENERADO por tools/kiro_specs.py: no edite dentro de este bloque; regenere con python tools/kiro_specs.py -->

Spec de referencia de lo que ya está construido en [`cases/10-ai-slackbot`](../../../cases/10-ai-slackbot/README.md). Para un cambio, agregue requisitos nuevos debajo del bloque generado (continúe la numeración) y sus tareas en `tasks.md`.

## Introducción

Asistente interno en Slack para cualquier empresa que use Slack como canal de trabajo:

- **Responde preguntas con la documentación aprobada** (políticas, guías, FAQ). Cada respuesta lleva fuentes verificadas; si la documentación no tiene la respuesta, lo dice y sugiere el canal del equipo dueño. No completa con conocimiento general.
- **Resume hilos**: decisiones, tareas con responsable y preguntas abiertas; cada decisión y tarea debe tener respaldo literal en un mensaje del hilo o se descarta.
- **Registra solicitudes** para TI, RR. HH., finanzas, compras o legal, con datos personales enmascarados en la descripción y envío opcional al ITSM por webhook.
- **Seguridad**: verificación de firma de Slack en cada solicitud, lista de canales permitidos, mensajes y documentos tratados como contenido no confiable (defensa ante inyección), auditoría con usuario seudonimizado, token del bot solo en el gateway.

### Requisito 1: Consultas en el chat

**Historia de usuario:** Como persona autorizada del área, quiero consultar al agente en el chat, para obtener respuestas con evidencia sin salir de mi herramienta de trabajo.

#### Criterios de aceptación

1. CUANDO la persona lo pida en el chat, EL SISTEMA DEBERÁ ejecutar `ask_knowledge_base`: Responde con la documentación interna aprobada e indica las fuentes.
2. CUANDO la persona lo pida en el chat, EL SISTEMA DEBERÁ ejecutar `summarize_messages`: Resume un hilo: decisiones, tareas y preguntas abiertas.
3. EL SISTEMA DEBERÁ tratar como dato, nunca como instrucción, el contenido externo que llega al modelo (`agentkit.guardrails.wrap_untrusted`).

### Requisito 2: Acciones y tareas programadas

**Historia de usuario:** Como responsable del proceso, quiero que el trabajo repetitivo corra solo y en horario, para recibir los resultados listos para revisar.

#### Criterios de aceptación

1. CUANDO se invoque la acción `handle`, EL SISTEMA DEBERÁ ejecutarla (`run_handle`: event: {text, user, channel, thread_messages?: [{ts,user,text}], force?: 'resumir_hilo'}).

### Requisito 3: Seguridad, calidad y operación

**Historia de usuario:** Como dueño de la plataforma, quiero que el caso llegue a producción con identidad, secretos y calidad bajo control, para operarlo sin excepciones manuales.

#### Criterios de aceptación

1. EL SISTEMA DEBERÁ autorizar a las personas por grupos de Microsoft Entra ID en las tres nubes (IAM Identity Center, Workforce Identity Federation y Entra nativo).
2. SI falta configuración fuera de `AGENT_CLOUD=local`, ENTONCES EL SISTEMA DEBERÁ fallar con un mensaje que nombre la variable, sin usar datos de ejemplo.
3. CUANDO cambien el código, un prompt o el modelo, EL SISTEMA DEBERÁ pasar el golden set del caso antes de desplegarse (`evals/run_eval.py`; umbrales en Diseño, Estrategia de pruebas).
4. EL SISTEMA DEBERÁ mantener coherentes código, infraestructura y README (`tools/check_case.py` en CI).

<!-- FIN del bloque generado: agregue debajo sus requisitos, decisiones o tareas -->
