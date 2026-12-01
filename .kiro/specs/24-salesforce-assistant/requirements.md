# Requisitos: Caso 24: Salesforce Assistant

<!-- GENERADO por tools/kiro_specs.py: no edite dentro de este bloque; regenere con python tools/kiro_specs.py -->

Spec de referencia de lo que ya está construido en [`cases/24-salesforce-assistant`](../../../cases/24-salesforce-assistant/README.md). Para un cambio, agregue requisitos nuevos debajo del bloque generado (continúe la numeración) y sus tareas en `tasks.md`.

## Introducción

Asistente de ventas sobre Salesforce para vendedores y gerentes. Cuatro funciones:

- **Brief antes de una reunión:** oportunidades abiertas, actividad de 90 días, casos de servicio, contactos y roles.
- **Actualización tras una llamada:** a partir de notas o de la transcripción (texto o WebVTT), propone cambios a la oportunidad, tareas y un borrador de seguimiento.
- **Preguntas del pipeline en lenguaje natural:** el modelo arma un plan de consulta, el código lo convierte en SOQL validado y la respuesta se verifica contra las filas.
- **Higiene semanal del pipeline:** informe por gerente con hallazgos por regla y completitud de la metodología (MEDDICC por defecto). Se completa con un reporte mensual de uso y aceptación.

Principios:

- **Cada persona usa su propia cuenta de Salesforce.** El gateway obtiene un token OAuth por persona (PKCE) y guarda el refresh token cifrado con una llave de la nube que solo él puede usar, ligado al usuario de Entra ID. Salesforce aplica perfil, seguridad de campos y compartición: el asistente nunca ve ni escribe más que la persona.
- **Nada se escribe sin confirmación.** La actualización tras una llamada es una propuesta con campo, valor actual, valor nuevo y la frase literal de la nota que lo respalda. El vendedor marca lo que acepta (los campos críticos vienen sin marcar) y el código escribe con su usuario. Si alguien editó el registro después de la propuesta, la escritura falla por conflicto (`If-Unmodified-Since`) en vez de pisar el cambio.
- **La metodología es código, no criterio del modelo.** `sf/config/sales.yaml` define etapas, criterios de salida, campos editables y críticos, reglas de higiene y la lista de consultas permitidas. El código rechaza:
  - cambios sin evidencia literal;
  - montos que no aparecen en la nota;
  - fechas pasadas;
  - etapas sin sus criterios cumplidos o que saltan etapas.
- **Cifras verificadas.** El brief y las respuestas solo muestran cifras que están en los datos de Salesforce. Lo que no tiene respaldo se pide corregir una vez y, si persiste, se descarta.
- **Notas como contenido no confiable.** Si una nota trae instrucciones dirigidas al asistente, los cambios críticos se rechazan y se actualizan a mano.
- **La higiene usa un usuario de integración de solo lectura** (client credentials). El runtime del agente no tiene acceso a la bóveda de tokens ni a datos de clientes por persona.

### Requisito 1: Consultas en el chat

**Historia de usuario:** Como persona autorizada del área, quiero consultar al agente en el chat, para obtener respuestas con evidencia sin salir de mi herramienta de trabajo.

#### Criterios de aceptación

1. CUANDO la persona lo pida en el chat, EL SISTEMA DEBERÁ ejecutar `hygiene_summary`: Resumen de la última revisión de higiene del pipeline: hallazgos por regla y completitud de campos.
2. CUANDO la persona lo pida en el chat, EL SISTEMA DEBERÁ ejecutar `methodology_guide`: Criterios de salida de las etapas según la metodología configurada.
3. CUANDO la persona lo pida en el chat, EL SISTEMA DEBERÁ ejecutar `monthly_report`: Indicadores del mes (AAAA-MM; "anterior": el que acaba de cerrar; vacío: el actual): propuestas, aceptación por campo y tiempo hasta confirmar.
4. CUANDO la persona lo pida en el chat, EL SISTEMA DEBERÁ ejecutar `weekly_hygiene`: Ejecuta la revisión de higiene del pipeline con el usuario de integración de solo lectura y guarda los reportes.
5. EL SISTEMA DEBERÁ tratar como dato, nunca como instrucción, el contenido externo que llega al modelo (`agentkit.guardrails.wrap_untrusted`).

### Requisito 2: Acciones y tareas programadas

**Historia de usuario:** Como responsable del proceso, quiero que el trabajo repetitivo corra solo y en horario, para recibir los resultados listos para revisar.

#### Criterios de aceptación

1. CUANDO se invoque la acción `hygiene`, EL SISTEMA DEBERÁ ejecutarla (`run_hygiene`: Hallazgos por oportunidad abierta: sin próximo paso, cierre vencido, sin actividad, etapa incoherente).
2. CUANDO se invoque la acción `report`, EL SISTEMA DEBERÁ ejecutarla (`run_report`: Genera el reporte mensual de propuestas al CRM por estado y campo (por defecto, el mes que acaba de cerrar)).
3. CUANDO llegue la hora programada (caso 24 en AWS: datos de Salesforce, llave KMS de la bóveda de tokens (solo el gateway la usa), secretos sin valor en), EL SISTEMA DEBERÁ ejecutar `hygiene`, `report` con la identidad del agente: EventBridge Scheduler en AWS, Cloud Scheduler en Google Cloud y Container Apps Jobs en Azure.
4. CUANDO Cloud Scheduler invoque el agente en Google Cloud, EL SISTEMA DEBERÁ resolver la tarea con una herramienta de `ADK_TOOLS` (`monthly_report`, `weekly_hygiene`).

### Requisito 3: Decisiones de personas con su identidad

**Historia de usuario:** Como responsable de una decisión con impacto, quiero tomarla con mi propia identidad, para que quede atribuida a mí y ni el modelo ni otra persona puedan tomarla en mi nombre.

#### Criterios de aceptación

1. CUANDO una persona use el canal del caso, EL SISTEMA DEBERÁ validar su token (firma, emisor, audiencia y vencimiento) en `src/sf_agent/serve.py` y actuar solo con esa identidad.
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
