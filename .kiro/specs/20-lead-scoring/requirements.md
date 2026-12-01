# Requisitos: Caso 20: Lead Scoring Agent

<!-- GENERADO por tools/kiro_specs.py: no edite dentro de este bloque; regenere con python tools/kiro_specs.py -->

Spec de referencia de lo que ya está construido en [`cases/20-lead-scoring`](../../../cases/20-lead-scoring/README.md). Para un cambio, agregue requisitos nuevos debajo del bloque generado (continúe la numeración) y sus tareas en `tasks.md`.

## Introducción

Prioriza los leads para que el equipo comercial dedique su tiempo a los de mayor probabilidad de conversión. Cada lead nuevo del CRM se enriquece, se puntúa, se explica en lenguaje natural, se asigna al vendedor correcto y recibe un primer mensaje sugerido que el vendedor decide si envía.

**Principio de diseño: modelo predictivo para puntuar, modelo de lenguaje para extraer y explicar.**
- **Puntuación:** regresión logística regularizada entrenada con el historial del CRM. Es calibrada y barata, y la explicación es exacta: la contribución de cada variable es su coeficiente por el valor estandarizado.
- **Formato del modelo:** se exporta como JSON, sin pickle. Cargarlo no ejecuta código.
- **Modelo de lenguaje:** lee el mensaje libre del prospecto y extrae presupuesto, plazo, rol en la decisión, necesidad y competidor.
- **Cita obligatoria:** cada señal trae su frase textual. Si la frase no está en el mensaje, la señal se descarta.
- **Explicación y borrador:** el modelo de lenguaje los redacta con controles en código. No puede usar cifras ajenas a los hechos ni prometer precio, descuento o garantía.
- **Asignación determinista:** por vertical, territorio, carga del vendedor y decil (`routing.yaml`).
- **Grupo de control:** 10 % de los leads, estable por hash. Se atienden como siempre, sin puntuación visible. Mide el efecto real y evita la profecía autocumplida.
- **MLOps:**
  - Validación temporal (los últimos 3 meses no entrenan).
  - Compuerta antes de publicar: AUC, lift del decil superior y error de calibración.
  - Auditoría por región y tamaño.
  - Publicación solo por el dueño del modelo, con su propia identidad (`scripts/promote_model.py`). El agente puede entrenar candidatos pero no publicarlos.
  - Deriva (PSI), calibración reciente y prueba A/B en el monitoreo diario.
- **Cumplimiento:**
  - El opt-out no se procesa.
  - Sin consentimiento de enriquecimiento no se consulta la fuente firmográfica, y sin consentimiento de contacto no hay borrador.
  - Derecho de supresión con `forget_lead`.

### Requisito 1: Consultas en el chat

**Historia de usuario:** Como persona autorizada del área, quiero consultar al agente en el chat, para obtener respuestas con evidencia sin salir de mi herramienta de trabajo.

#### Criterios de aceptación

1. CUANDO la persona lo pida en el chat, EL SISTEMA DEBERÁ ejecutar `score_lead`: Puntúa (o repuntúa) un lead del CRM: probabilidad, decil, explicación, dueño sugerido y borrador de mensaje.
2. CUANDO la persona lo pida en el chat, EL SISTEMA DEBERÁ ejecutar `lead_details`: Puntuación guardada de un lead con sus factores, señales verificadas y ruta.
3. CUANDO la persona lo pida en el chat, EL SISTEMA DEBERÁ ejecutar `model_status`: Modelo vigente: versión, ventana de datos, métricas de validación y segmentos auditados.
4. CUANDO la persona lo pida en el chat, EL SISTEMA DEBERÁ ejecutar `record_outcome`: Registra el resultado de un lead o la observación del vendedor sobre su puntuación.
5. CUANDO la persona lo pida en el chat, EL SISTEMA DEBERÁ ejecutar `process_pending_leads`: Puntúa los leads nuevos del CRM desde la última ejecución (tarea programada; idempotente).
6. CUANDO la persona lo pida en el chat, EL SISTEMA DEBERÁ ejecutar `train_model`: Entrena un modelo candidato con el historial y los resultados registrados. No lo publica.
7. CUANDO la persona lo pida en el chat, EL SISTEMA DEBERÁ ejecutar `run_monitoring`: Monitoreo: deriva de variables, calibración reciente, prueba A/B y rendimiento por fuente.
8. EL SISTEMA DEBERÁ tratar como dato, nunca como instrucción, el contenido externo que llega al modelo (`agentkit.guardrails.wrap_untrusted`).

### Requisito 2: Acciones y tareas programadas

**Historia de usuario:** Como responsable del proceso, quiero que el trabajo repetitivo corra solo y en horario, para recibir los resultados listos para revisar.

#### Criterios de aceptación

1. CUANDO se invoque la acción `score_lead`, EL SISTEMA DEBERÁ ejecutarla (`run_score_lead`: Puntúa (o repuntúa) un lead del CRM: probabilidad, decil, explicación, dueño sugerido y borrador de mensaje).
2. CUANDO se invoque la acción `score_pending`, EL SISTEMA DEBERÁ ejecutarla (`run_score_pending`: Lee del CRM los leads creados desde el último cursor y puntúa los que falten (idempotente)).
3. CUANDO se invoque la acción `train`, EL SISTEMA DEBERÁ ejecutarla (`run_train`: Entrena un modelo candidato, lo valida contra la compuerta (AUC, lift y calibración) y deja su ficha para el dueño del modelo).
4. CUANDO se invoque la acción `record_outcome`, EL SISTEMA DEBERÁ ejecutarla (`run_record_outcome`: Registra el resultado de un lead o la observación del vendedor sobre su puntuación).
5. CUANDO se invoque la acción `monitor`, EL SISTEMA DEBERÁ ejecutarla (`run_monitor`: Deriva de variables, calibración reciente, prueba A/B y rendimiento por fuente y decil).
6. CUANDO se invoque la acción `forget_lead`, EL SISTEMA DEBERÁ ejecutarla (`run_forget_lead`: Derecho de supresión: borra datos personales del lead; conserva variables y resultado sin identificadores directos).
7. CUANDO llegue la hora programada (caso 20 en AWS: secretos de integración (sin valores en el estado de Terraform), variables del agente y tareas), EL SISTEMA DEBERÁ ejecutar `monitor`, `score_pending`, `train` con la identidad del agente: EventBridge Scheduler en AWS, Cloud Scheduler en Google Cloud y Container Apps Jobs en Azure.
8. CUANDO Cloud Scheduler invoque el agente en Google Cloud, EL SISTEMA DEBERÁ resolver la tarea con una herramienta de `ADK_TOOLS` (`process_pending_leads`, `run_monitoring`, `train_model`).

### Requisito 3: Decisiones de personas con su identidad

**Historia de usuario:** Como responsable de una decisión con impacto, quiero tomarla con mi propia identidad, para que quede atribuida a mí y ni el modelo ni otra persona puedan tomarla en mi nombre.

#### Criterios de aceptación

1. CUANDO una persona ejecute `scripts/promote_model.py` (publica un modelo candidato como vigente. Lo ejecuta el dueño del modelo con SU identidad, no el agente), EL SISTEMA DEBERÁ registrar como responsable su identidad de la nube (`agentkit.whoami`), no un dato declarado.
2. EL SISTEMA NO DEBERÁ exponer decisiones con impacto como herramientas del modelo (`TOOLS`, `ADK_TOOLS`) ni como acciones del runtime (`ACTIONS`).

### Requisito 4: Seguridad, calidad y operación

**Historia de usuario:** Como dueño de la plataforma, quiero que el caso llegue a producción con identidad, secretos y calidad bajo control, para operarlo sin excepciones manuales.

#### Criterios de aceptación

1. EL SISTEMA DEBERÁ autorizar a las personas por grupos de Microsoft Entra ID en las tres nubes (IAM Identity Center, Workforce Identity Federation y Entra nativo).
2. SI falta configuración fuera de `AGENT_CLOUD=local`, ENTONCES EL SISTEMA DEBERÁ fallar con un mensaje que nombre la variable, sin usar datos de ejemplo.
3. EL SISTEMA DEBERÁ leer las credenciales con `agentkit.secrets` desde Secrets Manager, Secret Manager o Key Vault; la infraestructura crea cada secreto sin valor.
4. CUANDO cambien el código, un prompt o el modelo, EL SISTEMA DEBERÁ pasar el golden set del caso antes de desplegarse (`evals/run_eval.py`; umbrales en Diseño, Estrategia de pruebas).
5. EL SISTEMA DEBERÁ mantener coherentes código, infraestructura y README (`tools/check_case.py` en CI).

<!-- FIN del bloque generado: agregue debajo sus requisitos, decisiones o tareas -->
