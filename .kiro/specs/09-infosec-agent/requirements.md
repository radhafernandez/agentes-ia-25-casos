# Requisitos: Caso 9: Infosec Agent

<!-- GENERADO por tools/kiro_specs.py: no edite dentro de este bloque; regenere con python tools/kiro_specs.py -->

Spec de referencia de lo que ya está construido en [`cases/09-infosec-agent`](../../../cases/09-infosec-agent/README.md). Para un cambio, agregue requisitos nuevos debajo del bloque generado (continúe la numeración) y sus tareas en `tasks.md`.

## Introducción

Asistente para el centro de operaciones de seguridad (SOC) de bancos, aseguradoras, telcos, gobierno y empresas con presencia en varias nubes:

- **Ingesta nativa de las tres nubes y del firewall**: GuardDuty (EventBridge, Firehose y S3), Security Command Center (notificación, Pub/Sub y suscripción a Cloud Storage), Defender for Cloud (exportación continua a Log Analytics, tabla `SecurityAlert`) y FortiGate (JSON). Un adaptador por fuente lleva todo a un formato común.
- **Correlación y puntaje en código**: agrupa por entidad (instancia, VM, usuario, IP) en ventanas de 24 horas, mapea tácticas MITRE ATT&CK por reglas configurables, cruza con la lista de IOC y con el inventario de activos (criticidad y exposición). Severidad y puntaje con motivos explícitos.
- **Análisis con runbooks**: para incidentes media o superior, el modelo resume, plantea hipótesis y propone pasos tomados de los runbooks del SOC, con cita verificada. Las acciones de contención (aislar, deshabilitar, bloquear, rotar) solo pueden apuntar a entidades del incidente y **nunca se ejecutan**: quedan para aprobación del líder del SOC.
- **Defensa ante inyección**: los campos de las alertas (títulos, dominios, nombres) pueden venir del atacante; se envían como datos no confiables y se marcan si contienen instrucciones.
- **Vulnerabilidades por explotación real**: prioridad P1 a P4 con KEV de CISA, EPSS de FIRST, exposición a internet y criticidad del activo, no solo CVSS; SLA por prioridad.

### Requisito 1: Consultas en el chat

**Historia de usuario:** Como persona autorizada del área, quiero consultar al agente en el chat, para obtener respuestas con evidencia sin salir de mi herramienta de trabajo.

#### Criterios de aceptación

1. CUANDO la persona lo pida en el chat, EL SISTEMA DEBERÁ ejecutar `list_incidents`: Incidentes correlacionados, del más grave al menos grave.
2. CUANDO la persona lo pida en el chat, EL SISTEMA DEBERÁ ejecutar `get_incident`: Detalle de un incidente: alertas, motivos del puntaje y análisis con pasos del runbook.
3. CUANDO la persona lo pida en el chat, EL SISTEMA DEBERÁ ejecutar `lookup_ioc`: Busca una IP, dominio o hash en la lista de IOC y en las alertas de los últimos 7 días.
4. CUANDO la persona lo pida en el chat, EL SISTEMA DEBERÁ ejecutar `search_runbooks`: Busca en los runbooks del SOC.
5. CUANDO la persona lo pida en el chat, EL SISTEMA DEBERÁ ejecutar `propose_containment`: Muestra las acciones de contención propuestas para aprobación del líder del SOC (no las ejecuta).
6. CUANDO la persona lo pida en el chat, EL SISTEMA DEBERÁ ejecutar `triage_alerts`: Ingresa las alertas nuevas, las correlaciona en incidentes y prepara el análisis (no ejecuta contención) (Google Cloud y Azure).
7. CUANDO la persona lo pida en el chat, EL SISTEMA DEBERÁ ejecutar `vulnerability_report`: Prioriza vulnerabilidades con KEV y EPSS; con refresh actualiza antes esas fuentes (Google Cloud y Azure).
8. EL SISTEMA DEBERÁ tratar como dato, nunca como instrucción, el contenido externo que llega al modelo (`agentkit.guardrails.wrap_untrusted`).

### Requisito 2: Acciones y tareas programadas

**Historia de usuario:** Como responsable del proceso, quiero que el trabajo repetitivo corra solo y en horario, para recibir los resultados listos para revisar.

#### Criterios de aceptación

1. CUANDO se invoque la acción `triage`, EL SISTEMA DEBERÁ ejecutarla (`run_triage`: Ingresa alertas nuevas, las correlaciona en incidentes, prepara el análisis y propone contención para aprobación (no la ejecuta)).
2. CUANDO se invoque la acción `vulns`, EL SISTEMA DEBERÁ ejecutarla (`run_vulns`: Prioriza vulnerabilidades con KEV y EPSS (con refresh, actualiza antes esas fuentes) y genera el tablero).
3. CUANDO se invoque la acción `refresh_feeds`, EL SISTEMA DEBERÁ ejecutarla (`run_refresh_feeds`: Descarga el catálogo KEV de CISA y los puntajes EPSS de FIRST para los CVE del inventario).
4. CUANDO llegue la hora programada (triage cada hora y priorización de vulnerabilidades diaria (con actualización de KEV y EPSS)), EL SISTEMA DEBERÁ ejecutar `triage`, `vulns` con la identidad del agente: EventBridge Scheduler en AWS, Cloud Scheduler en Google Cloud y Container Apps Jobs en Azure.
5. CUANDO Cloud Scheduler invoque el agente en Google Cloud, EL SISTEMA DEBERÁ resolver la tarea con una herramienta de `ADK_TOOLS` (`triage_alerts`, `vulnerability_report`).

### Requisito 3: Decisiones de personas con su identidad

**Historia de usuario:** Como responsable de una decisión con impacto, quiero tomarla con mi propia identidad, para que quede atribuida a mí y ni el modelo ni otra persona puedan tomarla en mi nombre.

#### Criterios de aceptación

1. CUANDO una persona ejecute `scripts/soc_lead.py` (decisión del líder del SOC con SU identidad de la nube sobre las acciones de contención propuestas), EL SISTEMA DEBERÁ registrar como responsable su identidad de la nube (`agentkit.whoami`), no un dato declarado.
2. EL SISTEMA NO DEBERÁ exponer decisiones con impacto como herramientas del modelo (`TOOLS`, `ADK_TOOLS`) ni como acciones del runtime (`ACTIONS`).

### Requisito 4: Seguridad, calidad y operación

**Historia de usuario:** Como dueño de la plataforma, quiero que el caso llegue a producción con identidad, secretos y calidad bajo control, para operarlo sin excepciones manuales.

#### Criterios de aceptación

1. EL SISTEMA DEBERÁ autorizar a las personas por grupos de Microsoft Entra ID en las tres nubes (IAM Identity Center, Workforce Identity Federation y Entra nativo).
2. SI falta configuración fuera de `AGENT_CLOUD=local`, ENTONCES EL SISTEMA DEBERÁ fallar con un mensaje que nombre la variable, sin usar datos de ejemplo.
3. CUANDO cambien el código, un prompt o el modelo, EL SISTEMA DEBERÁ pasar el golden set del caso antes de desplegarse (`evals/run_eval.py`; umbrales en Diseño, Estrategia de pruebas).
4. EL SISTEMA DEBERÁ mantener coherentes código, infraestructura y README (`tools/check_case.py` en CI).

<!-- FIN del bloque generado: agregue debajo sus requisitos, decisiones o tareas -->
