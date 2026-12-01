# Requisitos: Caso 11: Customer Support Chatbot

<!-- GENERADO por tools/kiro_specs.py: no edite dentro de este bloque; regenere con python tools/kiro_specs.py -->

Spec de referencia de lo que ya está construido en [`cases/11-support-chatbot`](../../../cases/11-support-chatbot/README.md). Para un cambio, agregue requisitos nuevos debajo del bloque generado (continúe la numeración) y sus tareas en `tasks.md`.

## Introducción

Chatbot de atención al cliente para comercio electrónico, telecomunicaciones, banca, seguros, servicios públicos y aerolíneas:

- **Centro de ayuda con fuentes**: responde solo con artículos publicados y cita la fuente; si no está, lo dice y ofrece pasar con una persona.
- **Datos de la cuenta sin que el modelo toque el backend**: el modelo identifica la intención y el número de pedido; el código consulta el backend **filtrando por el cliente autenticado** y presenta el resultado con plantillas (el modelo no reescribe estados, fechas ni montos). Un cliente nunca ve pedidos de otro, aunque escriba su número.
- **Identidad verificada**: `customer_id` sale de un JWT del sitio o la app (HS256 con secreto compartido o RS256 con el JWKS de su proveedor de identidad). Se ignora cualquier `customer_id` enviado en el cuerpo o en el texto.
- **Traspaso a humano por reglas**: lo pide el cliente, tema sensible (fraude, amenaza legal, cancelación), dos mensajes negativos seguidos o dos preguntas sin respuesta. El agente recibe un resumen sin datos personales para que el cliente no repita nada.
- **Casos**: crea el caso en el backend con la descripción enmascarada.
- **Seguridad**: bloqueo de intentos de manipulación, PII enmascarada en la conversación guardada, CORS restringido al sitio, sesiones atadas al cliente.
- **Indicadores diarios**: contención, motivos de traspaso, intenciones, preguntas sin respuesta y CSAT.

### Requisito 1: Consultas en el chat

**Historia de usuario:** Como persona autorizada del área, quiero consultar al agente en el chat, para obtener respuestas con evidencia sin salir de mi herramienta de trabajo.

#### Criterios de aceptación

1. CUANDO la persona lo pida en el chat, EL SISTEMA DEBERÁ ejecutar `help_center`: Busca la respuesta en el centro de ayuda publicado y devuelve fuentes.
2. CUANDO la persona lo pida en el chat, EL SISTEMA DEBERÁ ejecutar `daily_report`: Genera los indicadores del día (contención, traspasos, preguntas sin respuesta y CSAT); por defecto, de ayer (Google Cloud y Azure).
3. EL SISTEMA DEBERÁ tratar como dato, nunca como instrucción, el contenido externo que llega al modelo (`agentkit.guardrails.wrap_untrusted`).

### Requisito 2: Acciones y tareas programadas

**Historia de usuario:** Como responsable del proceso, quiero que el trabajo repetitivo corra solo y en horario, para recibir los resultados listos para revisar.

#### Criterios de aceptación

1. CUANDO se invoque la acción `chat`, EL SISTEMA DEBERÁ ejecutarla (`chat`: payload: {session_id?, message, customer_id?}. customer_id debe venir de un token verificado por el gateway, nunca del texto).
2. CUANDO se invoque la acción `csat`, EL SISTEMA DEBERÁ ejecutarla (`csat`: Registra la calificación de satisfacción (1 a 5) de una sesión del cliente).
3. CUANDO se invoque la acción `report`, EL SISTEMA DEBERÁ ejecutarla (`report`: Indicadores del día: contención, motivos de traspaso, preguntas sin respuesta y CSAT).
4. CUANDO llegue la hora programada (reporte diario de atención automatizada (06:00 UTC, con los datos del día anterior). Antes: make package-scheduler-aws), EL SISTEMA DEBERÁ ejecutar `report` con la identidad del agente: EventBridge Scheduler en AWS, Cloud Scheduler en Google Cloud y Container Apps Jobs en Azure.
5. CUANDO Cloud Scheduler invoque el agente en Google Cloud, EL SISTEMA DEBERÁ resolver la tarea con una herramienta de `ADK_TOOLS` (`daily_report`).

### Requisito 3: Decisiones de personas con su identidad

**Historia de usuario:** Como responsable de una decisión con impacto, quiero tomarla con mi propia identidad, para que quede atribuida a mí y ni el modelo ni otra persona puedan tomarla en mi nombre.

#### Criterios de aceptación

1. CUANDO una persona use el canal del caso, EL SISTEMA DEBERÁ validar su token (firma, emisor, audiencia y vencimiento) en `src/support_agent/serve.py` y actuar solo con esa identidad.
2. SI el token falta, no es válido o la configuración está incompleta, ENTONCES EL SISTEMA DEBERÁ rechazar la solicitud sin revelar el motivo interno.
3. EL SISTEMA NO DEBERÁ exponer decisiones con impacto como herramientas del modelo (`TOOLS`, `ADK_TOOLS`) ni como acciones del runtime (`ACTIONS`).

### Requisito 4: Seguridad, calidad y operación

**Historia de usuario:** Como dueño de la plataforma, quiero que el caso llegue a producción con identidad, secretos y calidad bajo control, para operarlo sin excepciones manuales.

#### Criterios de aceptación

1. EL SISTEMA DEBERÁ autorizar a las personas por grupos de Microsoft Entra ID en las tres nubes (IAM Identity Center, Workforce Identity Federation y Entra nativo).
2. SI falta configuración fuera de `AGENT_CLOUD=local`, ENTONCES EL SISTEMA DEBERÁ fallar con un mensaje que nombre la variable, sin usar datos de ejemplo.
3. CUANDO cambien el código, un prompt o el modelo, EL SISTEMA DEBERÁ pasar el golden set del caso antes de desplegarse (`evals/run_eval.py`; umbrales en Diseño, Estrategia de pruebas).
4. EL SISTEMA DEBERÁ mantener coherentes código, infraestructura y README (`tools/check_case.py` en CI).

<!-- FIN del bloque generado: agregue debajo sus requisitos, decisiones o tareas -->
