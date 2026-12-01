# Requisitos: Caso 17: SOAP Notes Generator

<!-- GENERADO por tools/kiro_specs.py: no edite dentro de este bloque; regenere con python tools/kiro_specs.py -->

Spec de referencia de lo que ya está construido en [`cases/17-soap-notes`](../../../cases/17-soap-notes/README.md). Para un cambio, agregue requisitos nuevos debajo del bloque generado (continúe la numeración) y sus tareas en `tasks.md`.

## Introducción

Documentación clínica ambiental a medida: con consentimiento del paciente, el audio de la consulta se transcribe y se genera el borrador de la nota SOAP (Subjetivo, Objetivo, Evaluación, Plan) con órdenes sugeridas, diagnósticos CIE-10 propuestos y un resumen para el paciente. El médico revisa, edita y firma.

**Antes de construir, evalúe comprar.** Microsoft Dragon Copilot y Amazon Connect Health (sobre AWS HealthScribe) son productos maduros. Este caso se justifica cuando el idioma, la especialidad o la integración con la HCE local no están cubiertos; por ejemplo, AWS HealthScribe solo admite inglés de EE. UU., por lo que en AWS este caso usa Amazon Transcribe en es-US.

- **Consentimiento obligatorio**: sin consentimiento registrado por la app de captura, el audio no se transcribe ni se procesa (queda en la bitácora como omitido).
- **Transcripción con diarización** (un micrófono): Amazon Transcribe con identificación de hablantes, Speech-to-Text v2 con Chirp o Azure AI Speech; cada salida se normaliza a segmentos médico y paciente (o acompañante) con marca de tiempo y confianza.
- **Evidencia por afirmación**: cada oración de la nota cita los segmentos de la consulta (y, para antecedentes, los recursos FHIR de la historia). El borrador en Word muestra el minuto de la grabación que respalda cada afirmación.
- **Verificador clínico por reglas** (independiente del modelo):
  - críticos: medicamento que el médico no dijo, dosis, frecuencia o duración que no se dijo, medicamento con alergia registrada o mencionada en la consulta (reactividad cruzada), cifras no dichas en Objetivo o Plan (signos vitales, dosis);
  - mayores: afirmación sin respaldo, negación invertida ("no tengo tos" convertido en "tos"), diagnóstico no expresado por el médico, código CIE-10 fuera del catálogo vigente, plan apoyado en audio de confianza baja, resumen para el paciente difícil de leer;
  - menores: alergia mencionada pero no registrada en la historia (propone registrarla), medicamento ya activo, hallazgo objetivo citado solo del paciente.
  Las cifras dichas en palabras ("tres días") se reconocen.
- **Firma del médico**: la nota entra a la historia como `DocumentReference`; los medicamentos y estudios quedan como `MedicationRequest` y `ServiceRequest` en borrador para completarlos en la HCE. Se registra cuánto editó el médico (KPI). Solo el profesional de la consulta puede firmar, con `scripts/clinician.py` y su sesión de la nube: el Practitioner sale de `config/profesionales.json` según esa identidad, y la firma no es herramienta del modelo ni acción del runtime.
- **Retención del audio**: se borra al firmar y, como máximo, a los `audio_retention_days` (7 por defecto) con una tarea diaria.
- **Reporte de errores en un clic** con revisión en 24 horas.

### Requisito 1: Consultas en el chat

**Historia de usuario:** Como persona autorizada del área, quiero consultar al agente en el chat, para obtener respuestas con evidencia sin salir de mi herramienta de trabajo.

#### Criterios de aceptación

1. CUANDO la persona lo pida en el chat, EL SISTEMA DEBERÁ ejecutar `generate_note`: Genera el borrador de la nota SOAP de una consulta ya transcrita, con evidencia y hallazgos del verificador.
2. CUANDO la persona lo pida en el chat, EL SISTEMA DEBERÁ ejecutar `explain_findings`: Hallazgos del verificador de un borrador de nota.
3. CUANDO la persona lo pida en el chat, EL SISTEMA DEBERÁ ejecutar `report_error`: Reporta un error en una nota generada; se revisa en 24 horas.
4. CUANDO la persona lo pida en el chat, EL SISTEMA DEBERÁ ejecutar `process_pending`: Normaliza las transcripciones terminadas y genera sus borradores (lo usa la tarea programada).
5. CUANDO la persona lo pida en el chat, EL SISTEMA DEBERÁ ejecutar `purge_audio`: Borra el audio de consultas que superaron la retención (lo usa la tarea programada).
6. EL SISTEMA DEBERÁ tratar como dato, nunca como instrucción, el contenido externo que llega al modelo (`agentkit.guardrails.wrap_untrusted`).

### Requisito 2: Acciones y tareas programadas

**Historia de usuario:** Como responsable del proceso, quiero que el trabajo repetitivo corra solo y en horario, para recibir los resultados listos para revisar.

#### Criterios de aceptación

1. CUANDO se invoque la acción `transcribe`, EL SISTEMA DEBERÁ ejecutarla (`run_transcribe`: Inicia la transcripción del audio de la consulta con el servicio de voz de la nube configurado).
2. CUANDO se invoque la acción `ingest`, EL SISTEMA DEBERÁ ejecutarla (`run_ingest`: Normaliza las transcripciones nuevas de cada proveedor de voz al formato común del caso).
3. CUANDO se invoque la acción `process`, EL SISTEMA DEBERÁ ejecutarla (`run_process`: Programado (cada 15 minutos): normaliza transcripciones terminadas y genera sus borradores).
4. CUANDO se invoque la acción `generate_note`, EL SISTEMA DEBERÁ ejecutarla (`run_generate`: Genera el borrador de la nota SOAP de una consulta ya transcrita, con evidencia y hallazgos del verificador).
5. CUANDO se invoque la acción `purge_audio`, EL SISTEMA DEBERÁ ejecutarla (`run_purge_audio`: Programado (diario): borra el audio de consultas con más de audio_retention_days, firmadas o no).
6. CUANDO se invoque la acción `report_error`, EL SISTEMA DEBERÁ ejecutarla (`run_report_error`: Reporta un error en una nota generada; se revisa en 24 horas).
7. CUANDO llegue la hora programada (cada 15 minutos: normaliza transcripciones terminadas y genera borradores. Diario (07:00 UTC): purga de audio vencido), EL SISTEMA DEBERÁ ejecutar `process`, `purge_audio` con la identidad del agente: EventBridge Scheduler en AWS, Cloud Scheduler en Google Cloud y Container Apps Jobs en Azure.
8. CUANDO Cloud Scheduler invoque el agente en Google Cloud, EL SISTEMA DEBERÁ resolver la tarea con una herramienta de `ADK_TOOLS` (`process_pending`, `purge_audio`).

### Requisito 3: Decisiones de personas con su identidad

**Historia de usuario:** Como responsable de una decisión con impacto, quiero tomarla con mi propia identidad, para que quede atribuida a mí y ni el modelo ni otra persona puedan tomarla en mi nombre.

#### Criterios de aceptación

1. CUANDO una persona ejecute `scripts/clinician.py` (decisiones del médico con SU identidad de la nube: revisar, firmar o rechazar notas SOAP), EL SISTEMA DEBERÁ registrar como responsable su identidad de la nube (`agentkit.whoami`), no un dato declarado.
2. EL SISTEMA NO DEBERÁ exponer decisiones con impacto como herramientas del modelo (`TOOLS`, `ADK_TOOLS`) ni como acciones del runtime (`ACTIONS`).

### Requisito 4: Seguridad, calidad y operación

**Historia de usuario:** Como dueño de la plataforma, quiero que el caso llegue a producción con identidad, secretos y calidad bajo control, para operarlo sin excepciones manuales.

#### Criterios de aceptación

1. EL SISTEMA DEBERÁ autorizar a las personas por grupos de Microsoft Entra ID en las tres nubes (IAM Identity Center, Workforce Identity Federation y Entra nativo).
2. SI falta configuración fuera de `AGENT_CLOUD=local`, ENTONCES EL SISTEMA DEBERÁ fallar con un mensaje que nombre la variable, sin usar datos de ejemplo.
3. CUANDO cambien el código, un prompt o el modelo, EL SISTEMA DEBERÁ pasar el golden set del caso antes de desplegarse (`evals/run_eval.py`; umbrales en Diseño, Estrategia de pruebas).
4. EL SISTEMA DEBERÁ mantener coherentes código, infraestructura y README (`tools/check_case.py` en CI).

<!-- FIN del bloque generado: agregue debajo sus requisitos, decisiones o tareas -->
