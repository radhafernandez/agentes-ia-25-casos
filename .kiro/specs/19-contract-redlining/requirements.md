# Requisitos: Caso 19: Contract Redlining

<!-- GENERADO por tools/kiro_specs.py: no edite dentro de este bloque; regenere con python tools/kiro_specs.py -->

Spec de referencia de lo que ya está construido en [`cases/19-contract-redlining`](../../../cases/19-contract-redlining/README.md). Para un cambio, agregue requisitos nuevos debajo del bloque generado (continúe la numeración) y sus tareas en `tasks.md`.

## Introducción

Revisa contratos de terceros contra el playbook del área legal y devuelve el mismo documento Word con **cambios controlados** y **comentarios**, listo para que el abogado acepte, ajuste o rechace cada propuesta. El abogado trabaja desde Word con un complemento; el agente nunca envía nada a la contraparte.

- **Playbook versionado como datos** (`contracts/playbooks/<tipo>.yaml`): por cláusula, posición preferida, alternativa aceptable, líneas rojas, lenguaje modelo y controles deterministas (plazos mínimos y máximos, patrones prohibidos u obligatorios).
- **Doble calificación**: reglas en código y modelo. Se queda la peor calificación; una línea roja detectada por regla no la puede bajar el modelo.
- **Redline mínimo y verificable**: el modelo propone reemplazos con la cita textual del contrato. El código comprueba que la cita existe en el párrafo; si no, la propuesta queda como comentario. El cambio se aplica palabra por palabra (`w:del` y `w:ins`), conserva el formato y deja `trackRevisions` activo. Rechazar todos los cambios devuelve exactamente el original.
- **Cláusulas faltantes**: si falta una cláusula obligatoria del playbook, se inserta con el lenguaje modelo como cambio controlado.
- **Escalamiento al abogado senior**: líneas rojas, cláusulas fuera del playbook de riesgo alto, monto por encima del umbral, tipo de contrato sin playbook o texto dirigido a la IA dentro del contrato. Crea la tarea en `contracts/escalations/` y avisa por webhook.
- **Aprendizaje por contraparte**: el abogado registra qué hizo con cada cambio y qué aceptó la contraparte; queda el historial en `contracts/counterparties/`.

### Requisito 1: Consultas en el chat

**Historia de usuario:** Como persona autorizada del área, quiero consultar al agente en el chat, para obtener respuestas con evidencia sin salir de mi herramienta de trabajo.

#### Criterios de aceptación

1. CUANDO la persona lo pida en el chat, EL SISTEMA DEBERÁ ejecutar `review_contract`: Revisa un contrato de contracts/inbox/ contra el playbook y genera el redline con cambios controlados para el abogado.
2. CUANDO la persona lo pida en el chat, EL SISTEMA DEBERÁ ejecutar `contract_summary`: Resumen de riesgos de un contrato ya revisado: calificación por cláusula, motivos y escalamiento.
3. CUANDO la persona lo pida en el chat, EL SISTEMA DEBERÁ ejecutar `record_outcome`: Registra las decisiones del abogado por cambio.
4. EL SISTEMA DEBERÁ tratar como dato, nunca como instrucción, el contenido externo que llega al modelo (`agentkit.guardrails.wrap_untrusted`).

### Requisito 2: Acciones y tareas programadas

**Historia de usuario:** Como responsable del proceso, quiero que el trabajo repetitivo corra solo y en horario, para recibir los resultados listos para revisar.

#### Criterios de aceptación

1. CUANDO se invoque la acción `review`, EL SISTEMA DEBERÁ ejecutarla (`run_review`: Revisa un contrato de la bandeja contra el playbook de su tipo: genera el redline (Word) y el resumen (Excel) para el abogado, o escala si no hay playbook).
2. CUANDO se invoque la acción `record_outcome`, EL SISTEMA DEBERÁ ejecutarla (`run_record_outcome`: El abogado registra qué hizo con cada cambio (aceptado, ajustado, rechazado) y, después, qué aceptó la contraparte).

### Requisito 3: Decisiones de personas con su identidad

**Historia de usuario:** Como responsable de una decisión con impacto, quiero tomarla con mi propia identidad, para que quede atribuida a mí y ni el modelo ni otra persona puedan tomarla en mi nombre.

#### Criterios de aceptación

1. CUANDO una persona use el canal del caso, EL SISTEMA DEBERÁ validar su token (firma, emisor, audiencia y vencimiento) en `src/redline_agent/serve.py` y actuar solo con esa identidad.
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
