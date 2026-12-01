# Requisitos: Caso 3: Due Diligence Assistant

<!-- GENERADO por tools/kiro_specs.py: no edite dentro de este bloque; regenere con python tools/kiro_specs.py -->

Spec de referencia de lo que ya está construido en [`cases/03-due-diligence`](../../../cases/03-due-diligence/README.md). Para un cambio, agregue requisitos nuevos debajo del bloque generado (continúe la numeración) y sus tareas en `tasks.md`.

## Introducción

Asistente para dos tipos de debida diligencia sobre el mismo núcleo:

- **Transaccional** (despachos de abogados, banca de inversión, fondos de private equity, áreas de M&A corporativas): lee el data room, clasifica cada documento, extrae los términos relevantes con cita literal, aplica el playbook del despacho **en código** y genera el issue list en Excel, el reporte de DD en Word y las solicitudes de información al vendedor.
- **De contraparte / KYC** (bancos, puestos de bolsa, fiduciarias, aseguradoras, empresas con programa de cumplimiento): screening contra listas de sanciones con coincidencia difusa y calificación de riesgo por reglas. Toda coincidencia exige revisión del oficial de cumplimiento.

El modelo nunca decide la severidad de un hallazgo: extrae hechos con citas y el playbook (`playbook.yaml`) los convierte en banderas rojas o amarillas de forma determinista y auditable. Cada entrega queda en estado `pending_approval` para el abogado responsable.

### Requisito 1: Consultas en el chat

**Historia de usuario:** Como persona autorizada del área, quiero consultar al agente en el chat, para obtener respuestas con evidencia sin salir de mi herramienta de trabajo.

#### Criterios de aceptación

1. CUANDO la persona lo pida en el chat, EL SISTEMA DEBERÁ ejecutar `open_deal`: Carga el data room del deal para búsquedas.
2. CUANDO la persona lo pida en el chat, EL SISTEMA DEBERÁ ejecutar `search_data_room`: Busca fragmentos en el data room abierto.
3. CUANDO la persona lo pida en el chat, EL SISTEMA DEBERÁ ejecutar `list_findings`: Lista los hallazgos del último análisis, opcionalmente filtrados por severidad (roja, amarilla).
4. CUANDO la persona lo pida en el chat, EL SISTEMA DEBERÁ ejecutar `kyc_screen`: Debida diligencia de contraparte: listas de sanciones y calificación de riesgo.
5. CUANDO la persona lo pida en el chat, EL SISTEMA DEBERÁ ejecutar `run_dd`: Ejecuta la due diligence completa del data room y genera issue list y reporte.
6. EL SISTEMA DEBERÁ tratar como dato, nunca como instrucción, el contenido externo que llega al modelo (`agentkit.guardrails.wrap_untrusted`).

### Requisito 2: Acciones y tareas programadas

**Historia de usuario:** Como responsable del proceso, quiero que el trabajo repetitivo corra solo y en horario, para recibir los resultados listos para revisar.

#### Criterios de aceptación

1. CUANDO se invoque la acción `run_due_diligence`, EL SISTEMA DEBERÁ ejecutarla (`run_due_diligence`: Revisa el data room del deal, extrae hallazgos con citas, aplica las reglas del playbook y genera la lista de hallazgos (Excel), el reporte (Word) y la solicitud de aprobación del abogado).
2. CUANDO se invoque la acción `kyc_screen`, EL SISTEMA DEBERÁ ejecutarla (`kyc_screen_action`: Debida diligencia de contraparte: listas de sanciones y calificación de riesgo).

### Requisito 3: Seguridad, calidad y operación

**Historia de usuario:** Como dueño de la plataforma, quiero que el caso llegue a producción con identidad, secretos y calidad bajo control, para operarlo sin excepciones manuales.

#### Criterios de aceptación

1. EL SISTEMA DEBERÁ autorizar a las personas por grupos de Microsoft Entra ID en las tres nubes (IAM Identity Center, Workforce Identity Federation y Entra nativo).
2. SI falta configuración fuera de `AGENT_CLOUD=local`, ENTONCES EL SISTEMA DEBERÁ fallar con un mensaje que nombre la variable, sin usar datos de ejemplo.
3. CUANDO cambien el código, un prompt o el modelo, EL SISTEMA DEBERÁ pasar el golden set del caso antes de desplegarse (`evals/run_eval.py`; umbrales en Diseño, Estrategia de pruebas).
4. EL SISTEMA DEBERÁ mantener coherentes código, infraestructura y README (`tools/check_case.py` en CI).

<!-- FIN del bloque generado: agregue debajo sus requisitos, decisiones o tareas -->
