# Requisitos: Caso 2: Buy vs. Sell Side Agent

<!-- GENERADO por tools/kiro_specs.py: no edite dentro de este bloque; regenere con python tools/kiro_specs.py -->

Spec de referencia de lo que ya está construido en [`cases/02-buy-sell-agent`](../../../cases/02-buy-sell-agent/README.md). Para un cambio, agregue requisitos nuevos debajo del bloque generado (continúe la numeración) y sus tareas en `tasks.md`.

## Introducción

Agente de research de renta variable con dos perfiles sobre el mismo núcleo:

- **buy** (gestoras, fondos, mesas propias): ante cada comunicado de resultados extrae los KPIs con citas, calcula sorpresas contra consenso en código y evalúa la tesis registrada del emisor (confirma, debilita o invalida). Los pilares cuantitativos los decide el código, no el modelo.
- **sell** (bancos de inversión, casas y puestos de bolsa): redacta el borrador de la nota de resultados con disclaimers obligatorios, verifica la lista restringida y bloquea la publicación si falta algo. Siempre requiere aprobación del supervisor de research y de cumplimiento.

Ningún perfil ejecuta operaciones ni emite recomendaciones a clientes.

### Requisito 1: Consultas en el chat

**Historia de usuario:** Como persona autorizada del área, quiero consultar al agente en el chat, para obtener respuestas con evidencia sin salir de mi herramienta de trabajo.

#### Criterios de aceptación

1. CUANDO la persona lo pida en el chat, EL SISTEMA DEBERÁ ejecutar `latest_earnings_release`: Obtiene el texto del comunicado de resultados más reciente de un ticker.
2. CUANDO la persona lo pida en el chat, EL SISTEMA DEBERÁ ejecutar `get_consensus`: Consenso de analistas del periodo (revenue, eps_diluted, operating_income, ebitda).
3. CUANDO la persona lo pida en el chat, EL SISTEMA DEBERÁ ejecutar `check_restricted`: Indica si el emisor está en la lista restringida de cumplimiento.
4. CUANDO la persona lo pida en el chat, EL SISTEMA DEBERÁ ejecutar `analyze_release`: Ejecuta el análisis completo del comunicado más reciente y deja el resultado pendiente de aprobación.
5. CUANDO la persona lo pida en el chat, EL SISTEMA DEBERÁ ejecutar `run_coverage_scan`: Revisa nuevos comunicados de resultados de toda la cobertura del perfil y los analiza. Úsala solo cuando el usuario o el programador pidan ejecutar scan_coverage (Google Cloud y Azure).
6. EL SISTEMA DEBERÁ tratar como dato, nunca como instrucción, el contenido externo que llega al modelo (`agentkit.guardrails.wrap_untrusted`).

### Requisito 2: Acciones y tareas programadas

**Historia de usuario:** Como responsable del proceso, quiero que el trabajo repetitivo corra solo y en horario, para recibir los resultados listos para revisar.

#### Criterios de aceptación

1. CUANDO se invoque la acción `analyze_release`, EL SISTEMA DEBERÁ ejecutarla (`run_analysis`: Ejecuta el análisis completo del comunicado más reciente y deja el resultado pendiente de aprobación).
2. CUANDO se invoque la acción `scan_coverage`, EL SISTEMA DEBERÁ ejecutarla (`scan_coverage`: Revisa EDGAR por nuevos 8-K de resultados en la cobertura del perfil y los analiza. Lo dispara el programador de cada nube (EventBridge Scheduler, Cloud Scheduler, Container Apps Job)).
3. CUANDO Cloud Scheduler invoque el agente en Google Cloud, EL SISTEMA DEBERÁ resolver la tarea con una herramienta de `ADK_TOOLS` (`run_coverage_scan`).

### Requisito 3: Seguridad, calidad y operación

**Historia de usuario:** Como dueño de la plataforma, quiero que el caso llegue a producción con identidad, secretos y calidad bajo control, para operarlo sin excepciones manuales.

#### Criterios de aceptación

1. EL SISTEMA DEBERÁ autorizar a las personas por grupos de Microsoft Entra ID en las tres nubes (IAM Identity Center, Workforce Identity Federation y Entra nativo).
2. SI falta configuración fuera de `AGENT_CLOUD=local`, ENTONCES EL SISTEMA DEBERÁ fallar con un mensaje que nombre la variable, sin usar datos de ejemplo.
3. CUANDO cambien el código, un prompt o el modelo, EL SISTEMA DEBERÁ pasar el golden set del caso antes de desplegarse (`evals/run_eval.py`; umbrales en Diseño, Estrategia de pruebas).
4. EL SISTEMA DEBERÁ mantener coherentes código, infraestructura y README (`tools/check_case.py` en CI).

<!-- FIN del bloque generado: agregue debajo sus requisitos, decisiones o tareas -->
