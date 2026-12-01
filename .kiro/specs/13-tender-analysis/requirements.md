# Requisitos: Caso 13: Tender Document Analysis

<!-- GENERADO por tools/kiro_specs.py: no edite dentro de este bloque; regenere con python tools/kiro_specs.py -->

Spec de referencia de lo que ya está construido en [`cases/13-tender-analysis`](../../../cases/13-tender-analysis/README.md). Para un cambio, agregue requisitos nuevos debajo del bloque generado (continúe la numeración) y sus tareas en `tasks.md`.

## Introducción

Asistente para comités de evaluación de compras (entidades públicas, empresas con procesos de licitación, organismos financiados por banca multilateral) que analizan pliegos y evalúan las ofertas recibidas:

- **Bases del proceso**: el modelo extrae presupuesto, garantía de seriedad, documentos exigidos (con su carácter subsanable o no), criterios de evaluación con puntaje y penalidades, siempre con cita literal verificada. El código renumera los criterios, comprueba que los puntajes sumen 100 y que exista un criterio económico.
- **Ofertas**: por cada oferente, el modelo propone precio, monto de la garantía, documentos presentados y evidencia para cada criterio técnico. El código verifica cada cita contra el texto de la oferta, exige que el precio aparezca en su cita y detecta texto dirigido a sistemas de IA.
- **Evaluación por reglas, no por el modelo**: descalifica por documentos no subsanables o garantía insuficiente; los puntos técnicos se limitan al máximo del criterio y valen cero sin cita; el puntaje económico es proporcional al menor precio válido. Alerta sobre ofertas sobre el presupuesto, anormalmente bajas (frente al promedio de las válidas) y textos muy parecidos entre oferentes (posible colusión, Jaccard sobre trigramas).
- **Entregables**: cuadro comparativo en Excel (el puntaje económico es una fórmula que se recalcula si el comité cambia una descalificación) e informe de evaluación en Word. La adjudicación la aprueba el comité evaluador.

### Requisito 1: Consultas en el chat

**Historia de usuario:** Como persona autorizada del área, quiero consultar al agente en el chat, para obtener respuestas con evidencia sin salir de mi herramienta de trabajo.

#### Criterios de aceptación

1. CUANDO la persona lo pida en el chat, EL SISTEMA DEBERÁ ejecutar `analyze_tender`: Extrae de las bases los criterios de evaluación, documentos exigidos, garantía y presupuesto.
2. CUANDO la persona lo pida en el chat, EL SISTEMA DEBERÁ ejecutar `evaluate_bids`: Evalúa todas las ofertas recibidas y genera el cuadro comparativo e informe preliminar para el comité.
3. CUANDO la persona lo pida en el chat, EL SISTEMA DEBERÁ ejecutar `explain_bidder`: Detalle del último resultado de un oferente: puntajes, descalificaciones y alertas.
4. EL SISTEMA DEBERÁ tratar como dato, nunca como instrucción, el contenido externo que llega al modelo (`agentkit.guardrails.wrap_untrusted`).

### Requisito 2: Acciones y tareas programadas

**Historia de usuario:** Como responsable del proceso, quiero que el trabajo repetitivo corra solo y en horario, para recibir los resultados listos para revisar.

#### Criterios de aceptación

1. CUANDO se invoque la acción `analyze_tender`, EL SISTEMA DEBERÁ ejecutarla (`run_analyze_tender`: Extrae de las bases los criterios de evaluación, documentos exigidos, garantía y presupuesto).
2. CUANDO se invoque la acción `evaluate`, EL SISTEMA DEBERÁ ejecutarla (`run_evaluate`: Evalúa las ofertas contra los criterios del pliego: genera el cuadro comparativo (Excel), el informe (Word) y la solicitud de aprobación del comité evaluador).

### Requisito 3: Seguridad, calidad y operación

**Historia de usuario:** Como dueño de la plataforma, quiero que el caso llegue a producción con identidad, secretos y calidad bajo control, para operarlo sin excepciones manuales.

#### Criterios de aceptación

1. EL SISTEMA DEBERÁ autorizar a las personas por grupos de Microsoft Entra ID en las tres nubes (IAM Identity Center, Workforce Identity Federation y Entra nativo).
2. SI falta configuración fuera de `AGENT_CLOUD=local`, ENTONCES EL SISTEMA DEBERÁ fallar con un mensaje que nombre la variable, sin usar datos de ejemplo.
3. CUANDO cambien el código, un prompt o el modelo, EL SISTEMA DEBERÁ pasar el golden set del caso antes de desplegarse (`evals/run_eval.py`; umbrales en Diseño, Estrategia de pruebas).
4. EL SISTEMA DEBERÁ mantener coherentes código, infraestructura y README (`tools/check_case.py` en CI).

<!-- FIN del bloque generado: agregue debajo sus requisitos, decisiones o tareas -->
