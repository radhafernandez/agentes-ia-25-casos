# Requisitos: Caso 12: RFP Response Assistant

<!-- GENERADO por tools/kiro_specs.py: no edite dentro de este bloque; regenere con python tools/kiro_specs.py -->

Spec de referencia de lo que ya está construido en [`cases/12-rfp-response`](../../../cases/12-rfp-response/README.md). Para un cambio, agregue requisitos nuevos debajo del bloque generado (continúe la numeración) y sus tareas en `tasks.md`.

## Introducción

Asistente para equipos de preventa y licitaciones (integradores TI, telcos, consultoras, constructoras, proveedores del Estado) que responden RFP, RFI, licitaciones públicas y cuestionarios de seguridad:

- **Requisitos del pliego**: de documentos (PDF, DOCX, TXT, con OCR si están escaneados) los extrae el modelo con cita literal verificada; de cuestionarios en Excel, el código lee las filas directamente. Cada requisito queda clasificado (técnico, seguridad, servicio, comercial, legal, experiencia) y marcado como obligatorio o valorable.
- **Respuestas solo con contenido aprobado**: la biblioteca de respuestas tiene dueño y fecha de vencimiento; las vencidas no se usan. El modelo propone la respuesta y el estado (cumple, parcial, no cumple, requiere especialista); el código verifica que las fuentes existan y estén vigentes y que toda cifra de la respuesta esté en las fuentes. Si algo no cuadra, pasa a "requiere especialista" con el motivo.
- **Asignación a especialistas** por categoría y **decisión de participar** por reglas: un obligatorio que no se cumple excluye; el puntaje combina cobertura, obligatorios cumplidos, tiempo disponible y ajuste estratégico con pesos configurables. La aprueba el gerente de licitaciones.
- **Entregables**: matriz de cumplimiento en Excel (estado editable, filtros, resumen con fórmulas) y borrador de propuesta técnica en Word con los pendientes marcados.

### Requisito 1: Consultas en el chat

**Historia de usuario:** Como persona autorizada del área, quiero consultar al agente en el chat, para obtener respuestas con evidencia sin salir de mi herramienta de trabajo.

#### Criterios de aceptación

1. CUANDO la persona lo pida en el chat, EL SISTEMA DEBERÁ ejecutar `analyze_rfp`: Analiza el pliego de rfp/inbox/<rfp_id>/ y genera la matriz de cumplimiento y el borrador de propuesta.
2. CUANDO la persona lo pida en el chat, EL SISTEMA DEBERÁ ejecutar `pending_items`: Requisitos del último análisis que requieren especialista o no se cumplen.
3. CUANDO la persona lo pida en el chat, EL SISTEMA DEBERÁ ejecutar `search_library`: Busca en la biblioteca de respuestas aprobadas y vigentes.
4. EL SISTEMA DEBERÁ tratar como dato, nunca como instrucción, el contenido externo que llega al modelo (`agentkit.guardrails.wrap_untrusted`).

### Requisito 2: Acciones y tareas programadas

**Historia de usuario:** Como responsable del proceso, quiero que el trabajo repetitivo corra solo y en horario, para recibir los resultados listos para revisar.

#### Criterios de aceptación

1. CUANDO se invoque la acción `analyze_rfp`, EL SISTEMA DEBERÁ ejecutarla (`run_analyze`: Analiza el pliego de rfp/inbox/<rfp_id>/ y genera la matriz de cumplimiento y el borrador de propuesta).

### Requisito 3: Seguridad, calidad y operación

**Historia de usuario:** Como dueño de la plataforma, quiero que el caso llegue a producción con identidad, secretos y calidad bajo control, para operarlo sin excepciones manuales.

#### Criterios de aceptación

1. EL SISTEMA DEBERÁ autorizar a las personas por grupos de Microsoft Entra ID en las tres nubes (IAM Identity Center, Workforce Identity Federation y Entra nativo).
2. SI falta configuración fuera de `AGENT_CLOUD=local`, ENTONCES EL SISTEMA DEBERÁ fallar con un mensaje que nombre la variable, sin usar datos de ejemplo.
3. CUANDO cambien el código, un prompt o el modelo, EL SISTEMA DEBERÁ pasar el golden set del caso antes de desplegarse (`evals/run_eval.py`; umbrales en Diseño, Estrategia de pruebas).
4. EL SISTEMA DEBERÁ mantener coherentes código, infraestructura y README (`tools/check_case.py` en CI).

<!-- FIN del bloque generado: agregue debajo sus requisitos, decisiones o tareas -->
