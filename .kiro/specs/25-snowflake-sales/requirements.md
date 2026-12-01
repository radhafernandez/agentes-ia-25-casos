# Requisitos: Caso 25: AI Sales Assistant for Snowflake

<!-- GENERADO por tools/kiro_specs.py: no edite dentro de este bloque; regenere con python tools/kiro_specs.py -->

Spec de referencia de lo que ya está construido en [`cases/25-snowflake-sales`](../../../cases/25-snowflake-sales/README.md). Para un cambio, agregue requisitos nuevos debajo del bloque generado (continúe la numeración) y sus tareas en `tasks.md`.

## Introducción

Asistente de análisis comercial sobre los datos que viven en Snowflake: ventas por canal, cliente, producto y territorio, cumplimiento de cuota y sell-out de distribuidores, combinados con documentos comerciales (política de descuentos, catálogo, crédito).

Cada respuesta trae la consulta SQL usada, la tabla de resultados, las fuentes y una marca de verificación de cifras. Además:
- cada lunes, cada supervisor recibe las cuentas de su zona con caída de volumen;
- cada mes, operaciones comerciales recibe el uso, la exactitud reportada y el costo.

La pieza central es nativa de Snowflake (la guía recomienda comprar): un **Cortex Agent** que orquesta **Cortex Analyst** sobre una **vista semántica** con las métricas oficiales y **Cortex Search** sobre los documentos. Este caso agrega lo que hace falta para llevarlo a producción con gobierno:

- **Cada persona consulta con su identidad.**
  - El cliente (Teams, Copilot Studio o web) pide a Entra ID un token para el recurso de Snowflake.
  - El gateway valida firma, emisor, audiencia, alcance y `upn`, y lo reenvía a Cortex Agents (External OAuth).
  - Snowflake encuentra al usuario por `LOGIN_NAME` = UPN y aplica su rol, la política de acceso por fila (cada vendedor ve su territorio, cada supervisor su zona) y el enmascaramiento (costo y margen solo para supervisores; teléfonos solo para BI).
  - El gateway no guarda el token ni secretos de Snowflake.
- **Cifras verificadas.** Cada número del texto debe estar en los resultados de Cortex Analyst, en los documentos citados o en la pregunta, con la precisión con que aparece. Lo que no aparece se marca. La persona ve la advertencia y la tabla, y esa respuesta no se puede compartir.
- **Mejora continua con BI.** Las respuestas marcadas como incorrectas se convierten en candidatas a consulta verificada (`make feedback-candidates`). BI corrige la SQL y la agrega a la vista semántica. Nada se agrega solo.
- **Acciones solo con confirmación.** Compartir una respuesta en un canal de Teams requiere tres condiciones: que esté verificada, que el canal esté en la lista permitida y que la misma persona confirme antes de 24 horas.
- **Usuario de servicio sin secretos.** El resumen semanal y el reporte de uso corren en el runtime del agente, que entra a Snowflake con su identidad de nube por federación de identidades (WIF): rol de IAM, cuenta de servicio o identidad administrada. Las cifras del resumen las calcula SQL; el modelo solo redacta, y el código verifica que no invente números ni clientes.
- **Costo bajo control.** Warehouse XSMALL con suspensión a los 60 s, monitor de créditos mensual que suspende al 100 % y uso por usuario y por pregunta en el reporte mensual.

### Requisito 1: Consultas en el chat

**Historia de usuario:** Como persona autorizada del área, quiero consultar al agente en el chat, para obtener respuestas con evidencia sin salir de mi herramienta de trabajo.

#### Criterios de aceptación

1. CUANDO la persona lo pida en el chat, EL SISTEMA DEBERÁ ejecutar `bi_query`: Pregunta al Cortex Agent como usuario de servicio (todos los territorios) y verifica las cifras. Solo BI.
2. CUANDO la persona lo pida en el chat, EL SISTEMA DEBERÁ ejecutar `semantic_guide`: Métricas oficiales, sinónimos y consultas verificadas de la vista semántica de ventas.
3. CUANDO la persona lo pida en el chat, EL SISTEMA DEBERÁ ejecutar `usage_report`: Reporte de uso del asistente (AAAA-MM; "anterior": el que acaba de cerrar; vacío: el actual).
4. CUANDO la persona lo pida en el chat, EL SISTEMA DEBERÁ ejecutar `weekly_run`: Genera el resumen semanal ahora (as_of AAAA-MM-DD; vacío: hoy).
5. CUANDO la persona lo pida en el chat, EL SISTEMA DEBERÁ ejecutar `weekly_summary`: Último resumen semanal de clientes con caída de volumen. zona: Metro, Norte, Este o vacío para todas.
6. EL SISTEMA DEBERÁ tratar como dato, nunca como instrucción, el contenido externo que llega al modelo (`agentkit.guardrails.wrap_untrusted`).

### Requisito 2: Acciones y tareas programadas

**Historia de usuario:** Como responsable del proceso, quiero que el trabajo repetitivo corra solo y en horario, para recibir los resultados listos para revisar.

#### Criterios de aceptación

1. CUANDO se invoque la acción `weekly`, EL SISTEMA DEBERÁ ejecutarla (`run_weekly`: Clientes con caída de volumen por supervisor. Las cifras las calcula SQL; el modelo solo redacta).
2. CUANDO se invoque la acción `usage`, EL SISTEMA DEBERÁ ejecutarla (`run_usage`: Uso del mes: preguntas, verificación, comentarios, acciones (almacenamiento del caso) y créditos (Snowflake)).
3. CUANDO llegue la hora programada (caso 25 en AWS: conexión con Snowflake, secreto de los flujos de Teams (solo el gateway lo lee) y tareas programadas), EL SISTEMA DEBERÁ ejecutar `usage`, `weekly` con la identidad del agente: EventBridge Scheduler en AWS, Cloud Scheduler en Google Cloud y Container Apps Jobs en Azure.
4. CUANDO Cloud Scheduler invoque el agente en Google Cloud, EL SISTEMA DEBERÁ resolver la tarea con una herramienta de `ADK_TOOLS` (`usage_report`, `weekly_run`).

### Requisito 3: Decisiones de personas con su identidad

**Historia de usuario:** Como responsable de una decisión con impacto, quiero tomarla con mi propia identidad, para que quede atribuida a mí y ni el modelo ni otra persona puedan tomarla en mi nombre.

#### Criterios de aceptación

1. CUANDO una persona use el canal del caso, EL SISTEMA DEBERÁ validar su token (firma, emisor, audiencia y vencimiento) en `src/snow_agent/serve.py` y actuar solo con esa identidad.
2. SI el token falta, no es válido o la configuración está incompleta, ENTONCES EL SISTEMA DEBERÁ rechazar la solicitud sin revelar el motivo interno.
3. EL SISTEMA NO DEBERÁ exponer decisiones con impacto como herramientas del modelo (`TOOLS`, `ADK_TOOLS`) ni como acciones del runtime (`ACTIONS`).

### Requisito 4: Seguridad, calidad y operación

**Historia de usuario:** Como dueño de la plataforma, quiero que el caso llegue a producción con identidad, secretos y calidad bajo control, para operarlo sin excepciones manuales.

#### Criterios de aceptación

1. EL SISTEMA DEBERÁ autorizar a las personas por grupos de Microsoft Entra ID en las tres nubes (IAM Identity Center, Workforce Identity Federation y Entra nativo).
2. SI falta configuración fuera de `AGENT_CLOUD=local`, ENTONCES EL SISTEMA DEBERÁ fallar con un mensaje que nombre la variable, sin usar datos de ejemplo.
3. EL SISTEMA DEBERÁ leer las credenciales con `agentkit.secrets` desde Secrets Manager, Secret Manager o Key Vault; la infraestructura crea cada secreto sin valor.
4. CUANDO cambien el código, un prompt o el modelo, EL SISTEMA DEBERÁ pasar el golden set del caso antes de desplegarse (`evals/run_eval.py`; umbrales en Diseño, Estrategia de pruebas).
5. EL SISTEMA DEBERÁ mantener coherentes código, infraestructura y README (`tools/check_case.py` en CI).

<!-- FIN del bloque generado: agregue debajo sus requisitos, decisiones o tareas -->
