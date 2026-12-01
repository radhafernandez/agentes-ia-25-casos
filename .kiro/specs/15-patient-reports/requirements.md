# Requisitos: Caso 15: Patient Reports

<!-- GENERADO por tools/kiro_specs.py: no edite dentro de este bloque; regenere con python tools/kiro_specs.py -->

Spec de referencia de lo que ya está construido en [`cases/15-patient-reports`](../../../cases/15-patient-reports/README.md). Para un cambio, agregue requisitos nuevos debajo del bloque generado (continúe la numeración) y sus tareas en `tasks.md`.

## Introducción

Asistente de documentación clínica que genera borradores de reportes desde la historia clínica electrónica (FHIR R4) para que el médico los revise y firme:

- **Tipos de reporte** (plantillas en `src/report_agent/rules.yaml`, definidas por el comité clínico): resumen previo a consulta, epicrisis, carta de referencia y explicación de resultados para el paciente.
- **Trazabilidad por afirmación**: el modelo recibe la evidencia numerada por recurso FHIR (`Observation/...`, `MedicationStatement/...`) y cada afirmación del borrador debe citar las referencias que la respaldan. El modelo no recibe nombre, identificadores, teléfono ni dirección; el encabezado con la identificación lo agrega el código.
- **Verificador clínico por reglas**, independiente del modelo:
  - críticos: alergia omitida o negada sin documentación; medicamento activo omitido; dosis distinta a la registrada (compara todas las cifras, incluida la frecuencia); fármaco que choca con una alergia registrada (tabla de reactividad cruzada); frases prohibidas en la versión para el paciente;
  - mayores: sección faltante, afirmación sin referencia, cifra que no está en la evidencia, resultado anormal omitido, lectura difícil (índice Fernández Huerta);
  - alertas de calidad de datos: alergias no documentadas, medicamento sin dosis, alergia mencionada solo en una nota.
- **Firma obligatoria con la identidad del médico**: solo lo firmado entra a la historia como `DocumentReference` (con autor y autenticador) o sale al portal del paciente. La firma no es herramienta del modelo ni acción del runtime: el médico usa `scripts/clinician.py` con su sesión de la nube, y el Practitioner sale de `config/profesionales.json` según esa identidad, no de un dato declarado. Con hallazgos críticos, el médico debe corregir el texto y confirmar que los revisó. Toda acción queda en una bitácora (generar, consultar, firmar, rechazar, confirmar).
- **Lote nocturno**: resúmenes previos a consulta para la agenda del día siguiente de cada profesional.
- **Laboratorios externos**: extrae los resultados de informes en PDF o texto (con OCR si están escaneados), con la línea literal citada y el valor verificado en esa línea. Quedan como `Observation` preliminares hasta que un médico los confirma.

### Requisito 1: Consultas en el chat

**Historia de usuario:** Como persona autorizada del área, quiero consultar al agente en el chat, para obtener respuestas con evidencia sin salir de mi herramienta de trabajo.

#### Criterios de aceptación

1. CUANDO la persona lo pida en el chat, EL SISTEMA DEBERÁ ejecutar `generate_report`: Genera un borrador de reporte clínico para revisión y firma del médico.
2. CUANDO la persona lo pida en el chat, EL SISTEMA DEBERÁ ejecutar `explain_findings`: Hallazgos del verificador de un borrador, con la evidencia FHIR de cada afirmación.
3. CUANDO la persona lo pida en el chat, EL SISTEMA DEBERÁ ejecutar `previsit_batch`: Genera los resúmenes previos a consulta de la agenda de un profesional.
4. EL SISTEMA DEBERÁ tratar como dato, nunca como instrucción, el contenido externo que llega al modelo (`agentkit.guardrails.wrap_untrusted`).

### Requisito 2: Acciones y tareas programadas

**Historia de usuario:** Como responsable del proceso, quiero que el trabajo repetitivo corra solo y en horario, para recibir los resultados listos para revisar.

#### Criterios de aceptación

1. CUANDO se invoque la acción `generate_report`, EL SISTEMA DEBERÁ ejecutarla (`run_generate`: Genera un borrador de reporte clínico para revisión y firma del médico).
2. CUANDO se invoque la acción `previsit_batch`, EL SISTEMA DEBERÁ ejecutarla (`run_previsit_batch`: Lote nocturno: resumen previo a consulta para la agenda de uno o varios profesionales (por defecto, mañana)).
3. CUANDO se invoque la acción `ingest_labs`, EL SISTEMA DEBERÁ ejecutarla (`run_ingest_labs`: Extrae resultados de un informe de laboratorio de la bandeja y los deja como Observation preliminares para que el médico los confirme).
4. CUANDO llegue la hora programada (resúmenes previos a consulta cada noche (23:00 UTC = 7:00 p. m. en Santo Domingo) para la agenda del día siguiente), EL SISTEMA DEBERÁ ejecutar `previsit_batch` con la identidad del agente: EventBridge Scheduler en AWS, Cloud Scheduler en Google Cloud y Container Apps Jobs en Azure.
5. CUANDO Cloud Scheduler invoque el agente en Google Cloud, EL SISTEMA DEBERÁ resolver la tarea con una herramienta de `ADK_TOOLS` (`previsit_batch`).

### Requisito 3: Decisiones de personas con su identidad

**Historia de usuario:** Como responsable de una decisión con impacto, quiero tomarla con mi propia identidad, para que quede atribuida a mí y ni el modelo ni otra persona puedan tomarla en mi nombre.

#### Criterios de aceptación

1. CUANDO una persona ejecute `scripts/clinician.py` (decisiones del médico con SU identidad de la nube: revisar, firmar o rechazar reportes y confirmar laboratorios), EL SISTEMA DEBERÁ registrar como responsable su identidad de la nube (`agentkit.whoami`), no un dato declarado.
2. EL SISTEMA NO DEBERÁ exponer decisiones con impacto como herramientas del modelo (`TOOLS`, `ADK_TOOLS`) ni como acciones del runtime (`ACTIONS`).

### Requisito 4: Seguridad, calidad y operación

**Historia de usuario:** Como dueño de la plataforma, quiero que el caso llegue a producción con identidad, secretos y calidad bajo control, para operarlo sin excepciones manuales.

#### Criterios de aceptación

1. EL SISTEMA DEBERÁ autorizar a las personas por grupos de Microsoft Entra ID en las tres nubes (IAM Identity Center, Workforce Identity Federation y Entra nativo).
2. SI falta configuración fuera de `AGENT_CLOUD=local`, ENTONCES EL SISTEMA DEBERÁ fallar con un mensaje que nombre la variable, sin usar datos de ejemplo.
3. CUANDO cambien el código, un prompt o el modelo, EL SISTEMA DEBERÁ pasar el golden set del caso antes de desplegarse (`evals/run_eval.py`; umbrales en Diseño, Estrategia de pruebas).
4. EL SISTEMA DEBERÁ mantener coherentes código, infraestructura y README (`tools/check_case.py` en CI).

<!-- FIN del bloque generado: agregue debajo sus requisitos, decisiones o tareas -->
