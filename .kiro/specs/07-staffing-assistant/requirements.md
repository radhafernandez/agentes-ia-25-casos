# Requisitos: Caso 7: AI Staffing Assistant

<!-- GENERADO por tools/kiro_specs.py: no edite dentro de este bloque; regenere con python tools/kiro_specs.py -->

Spec de referencia de lo que ya está construido en [`cases/07-staffing-assistant`](../../../cases/07-staffing-assistant/README.md). Para un cambio, agregue requisitos nuevos debajo del bloque generado (continúe la numeración) y sus tareas en `tasks.md`.

## Introducción

Planificación de personal para operaciones con turnos: centros de contacto y soporte TI, hoteles, clínicas, retail, seguridad, logística y servicios de campo.

Reparto de responsabilidades:
- **El optimizador decide** (OR-Tools CP-SAT): asigna personas a turnos cumpliendo habilidades, certificaciones, sedes, disponibilidad, horas semanales (el menor entre el contrato y la ley), descanso mínimo entre turnos y descanso semanal. Minimiza puestos sin cubrir, luego costo y, al reoptimizar, cambios sobre el horario ya publicado.
- **Un verificador independiente** revisa cualquier horario, incluido uno editado a mano.
- **El modelo de lenguaje interpreta** solicitudes del supervisor ("Luis estará de licencia el miércoles y jueves", "necesito dos de soporte en Santiago el sábado de 9 a 1") contra el catálogo real de personas, habilidades y sedes. El código valida la interpretación antes de usarla y rechaza lo que no existe.
- **Las brechas se explican** con su motivo (sin elegibles por habilidad, sede o disponibilidad, o elegibles ocupados por límites de horas y descanso).
- Todo horario queda **pendiente de aprobación** del supervisor, que decide con `scripts/supervisor.py` y su propia identidad de la nube (el agente no puede aprobar). Al aprobar, el horario se congela con su hash y las notificaciones se calculan contra el último horario aprobado; si se reoptimiza después, hace falta una aprobación nueva.

### Requisito 1: Consultas en el chat

**Historia de usuario:** Como persona autorizada del área, quiero consultar al agente en el chat, para obtener respuestas con evidencia sin salir de mi herramienta de trabajo.

#### Criterios de aceptación

1. CUANDO la persona lo pida en el chat, EL SISTEMA DEBERÁ ejecutar `get_schedule`: Horario vigente de la semana, opcionalmente de un colaborador.
2. CUANDO la persona lo pida en el chat, EL SISTEMA DEBERÁ ejecutar `coverage_report`: Cobertura, brechas, costo y horas por colaborador de la semana.
3. CUANDO la persona lo pida en el chat, EL SISTEMA DEBERÁ ejecutar `find_candidates`: Colaboradores elegibles para un turno, con horas ya asignadas en la semana.
4. CUANDO la persona lo pida en el chat, EL SISTEMA DEBERÁ ejecutar `submit_request`: Procesa una solicitud en lenguaje natural (nuevo turno, ausencia o búsqueda de candidatos) y reoptimiza si aplica.
5. CUANDO la persona lo pida en el chat, EL SISTEMA DEBERÁ ejecutar `plan_week`: Genera el horario óptimo de la semana a partir de la demanda cargada.
6. EL SISTEMA DEBERÁ tratar como dato, nunca como instrucción, el contenido externo que llega al modelo (`agentkit.guardrails.wrap_untrusted`).

### Requisito 2: Acciones y tareas programadas

**Historia de usuario:** Como responsable del proceso, quiero que el trabajo repetitivo corra solo y en horario, para recibir los resultados listos para revisar.

#### Criterios de aceptación

1. CUANDO se invoque la acción `plan_week`, EL SISTEMA DEBERÁ ejecutarla (`run_plan_week`: Genera el horario óptimo de la semana y deja la solicitud de aprobación del supervisor).
2. CUANDO se invoque la acción `absence`, EL SISTEMA DEBERÁ ejecutarla (`run_absence`: Registra una ausencia y reoptimiza minimizando cambios respecto al horario vigente).
3. CUANDO se invoque la acción `request`, EL SISTEMA DEBERÁ ejecutarla (`run_request`: Interpreta una solicitud en lenguaje natural, la valida contra el catálogo real y aplica ausencia, nuevo turno o búsqueda de candidatos).
4. CUANDO llegue la hora programada (planificación semanal automática: cada jueves genera el horario de la semana siguiente (queda pendiente de aprobación)), EL SISTEMA DEBERÁ ejecutar `plan_week` con la identidad del agente: EventBridge Scheduler en AWS, Cloud Scheduler en Google Cloud y Container Apps Jobs en Azure.
5. CUANDO Cloud Scheduler invoque el agente en Google Cloud, EL SISTEMA DEBERÁ resolver la tarea con una herramienta de `ADK_TOOLS` (`plan_week`).

### Requisito 3: Decisiones de personas con su identidad

**Historia de usuario:** Como responsable de una decisión con impacto, quiero tomarla con mi propia identidad, para que quede atribuida a mí y ni el modelo ni otra persona puedan tomarla en mi nombre.

#### Criterios de aceptación

1. CUANDO una persona ejecute `scripts/supervisor.py` (decisión del supervisor de operaciones con SU identidad de la nube sobre el horario propuesto), EL SISTEMA DEBERÁ registrar como responsable su identidad de la nube (`agentkit.whoami`), no un dato declarado.
2. EL SISTEMA NO DEBERÁ exponer decisiones con impacto como herramientas del modelo (`TOOLS`, `ADK_TOOLS`) ni como acciones del runtime (`ACTIONS`).

### Requisito 4: Seguridad, calidad y operación

**Historia de usuario:** Como dueño de la plataforma, quiero que el caso llegue a producción con identidad, secretos y calidad bajo control, para operarlo sin excepciones manuales.

#### Criterios de aceptación

1. EL SISTEMA DEBERÁ autorizar a las personas por grupos de Microsoft Entra ID en las tres nubes (IAM Identity Center, Workforce Identity Federation y Entra nativo).
2. SI falta configuración fuera de `AGENT_CLOUD=local`, ENTONCES EL SISTEMA DEBERÁ fallar con un mensaje que nombre la variable, sin usar datos de ejemplo.
3. CUANDO cambien el código, un prompt o el modelo, EL SISTEMA DEBERÁ pasar el golden set del caso antes de desplegarse (`evals/run_eval.py`; umbrales en Diseño, Estrategia de pruebas).
4. EL SISTEMA DEBERÁ mantener coherentes código, infraestructura y README (`tools/check_case.py` en CI).

<!-- FIN del bloque generado: agregue debajo sus requisitos, decisiones o tareas -->
