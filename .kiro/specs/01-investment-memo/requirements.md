# Requisitos: Caso 1: Investment Memo Generator

<!-- GENERADO por tools/kiro_specs.py: no edite dentro de este bloque; regenere con python tools/kiro_specs.py -->

Spec de referencia de lo que ya está construido en [`cases/01-investment-memo`](../../../cases/01-investment-memo/README.md). Para un cambio, agregue requisitos nuevos debajo del bloque generado (continúe la numeración) y sus tareas en `tasks.md`.

## Introducción

Genera el borrador del memo para el comité de inversión a partir del data room de un deal, con cada cifra y afirmación citada a su documento y página, cálculos financieros hechos en código y un verificador que marca lo que no se puede respaldar. El analista recibe un Word en borrador, un anexo Excel con fórmulas vivas y una solicitud de aprobación.

### Requisito 1: Consultas en el chat

**Historia de usuario:** Como persona autorizada del área, quiero consultar al agente en el chat, para obtener respuestas con evidencia sin salir de mi herramienta de trabajo.

#### Criterios de aceptación

1. CUANDO la persona lo pida en el chat, EL SISTEMA DEBERÁ ejecutar `search_data_room`: Busca en los documentos del data room del deal activo.
2. CUANDO la persona lo pida en el chat, EL SISTEMA DEBERÁ ejecutar `compute_metrics`: Calcula métricas financieras (crecimiento, márgenes, conversión de caja, apalancamiento).
3. CUANDO la persona lo pida en el chat, EL SISTEMA DEBERÁ ejecutar `market_data`: Consulta el proveedor de datos de mercado configurado (servidor MCP licenciado por la firma).
4. EL SISTEMA DEBERÁ tratar como dato, nunca como instrucción, el contenido externo que llega al modelo (`agentkit.guardrails.wrap_untrusted`).

### Requisito 2: Acciones y tareas programadas

**Historia de usuario:** Como responsable del proceso, quiero que el trabajo repetitivo corra solo y en horario, para recibir los resultados listos para revisar.

#### Criterios de aceptación

1. CUANDO se invoque la acción `generate_memo`, EL SISTEMA DEBERÁ ejecutarla (`generate_memo`: Genera el borrador del memo y lo deja pendiente de aprobación del analista).

### Requisito 3: Seguridad, calidad y operación

**Historia de usuario:** Como dueño de la plataforma, quiero que el caso llegue a producción con identidad, secretos y calidad bajo control, para operarlo sin excepciones manuales.

#### Criterios de aceptación

1. EL SISTEMA DEBERÁ autorizar a las personas por grupos de Microsoft Entra ID en las tres nubes (IAM Identity Center, Workforce Identity Federation y Entra nativo).
2. SI falta configuración fuera de `AGENT_CLOUD=local`, ENTONCES EL SISTEMA DEBERÁ fallar con un mensaje que nombre la variable, sin usar datos de ejemplo.
3. EL SISTEMA DEBERÁ leer las credenciales con `agentkit.secrets` desde Secrets Manager, Secret Manager o Key Vault; la infraestructura crea cada secreto sin valor.
4. CUANDO cambien el código, un prompt o el modelo, EL SISTEMA DEBERÁ pasar el golden set del caso antes de desplegarse (`evals/run_eval.py`; umbrales en Diseño, Estrategia de pruebas).
5. EL SISTEMA DEBERÁ mantener coherentes código, infraestructura y README (`tools/check_case.py` en CI).

<!-- FIN del bloque generado: agregue debajo sus requisitos, decisiones o tareas -->
