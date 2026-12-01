# Diseño: Caso 18: Protocol Summarizer

<!-- GENERADO por tools/kiro_specs.py: no edite dentro de este bloque; regenere con python tools/kiro_specs.py -->

## Visión general

Resume y operacionaliza protocolos de ensayos clínicos para el equipo del sitio de investigación (coordinadores, investigadores, farmacia, laboratorio):

- **Extracción estructurada con cita**: sinopsis, criterios de inclusión y exclusión atómicos, calendario de visitas (día objetivo, ventana, procedimientos), dosis y ajustes, medicación concomitante prohibida y permitida. Cada elemento lleva la línea literal del protocolo y se descarta si la cita no existe.
- **Controles del calendario**: el día y la ventana deben aparecer en la cita; días crecientes, ventanas no negativas y sin solapamiento entre visitas; procedimientos presentes en la línea citada.
- **Salidas versionadas**: sinopsis (Word), checklist de elegibilidad (Excel con lista Sí/No y fórmula de resultado), calendario (matriz de visitas y procedimientos más una calculadora de fechas con fórmulas a partir de la fecha de aleatorización). Todas indican el estudio y la versión.
- **Diferencial de enmiendas determinista**: compara la versión nueva con la anterior (criterios agregados, eliminados o modificados; visitas y ventanas; procedimientos por visita; dosis; medicación concomitante). El modelo solo explica el impacto y la acción por rol de cambios ya detectados; los materiales a actualizar los asigna el código. Aviso opcional por webhook (Google Chat, Teams o Slack).
- **Preguntas del sitio con cita exacta**: si el protocolo no lo responde, la respuesta es escalar al monitor o al investigador principal. Nunca responde sin cita verificada.
- **Precalificación (opcional)**: con aprobación del comité de ética (`prescreen_approved`) y una lista explícita de pacientes del sitio, evalúa con código las reglas de cada criterio contra FHIR (edad, diagnósticos CIE-10, laboratorios LOINC recientes, medicación activa o iniciada recientemente). Lista posibles candidatos y lo que falta verificar a mano; nunca declara elegibilidad ni enrola.

Paso a paso de cero a producción, permisos y runbook: [`cases/18-protocol-summarizer/README.md`](../../../cases/18-protocol-summarizer/README.md).

## Componentes

| Ruta | Contenido |
| --- | --- |
| `src/protocol_agent/extract.py` | Extracción y verificación (citas, calendario, reglas de precalificación) |
| `src/protocol_agent/diff.py` | Diferencial entre versiones y explicación verificada del impacto |
| `src/protocol_agent/qa.py` | Preguntas con BM25 sobre el protocolo vigente y citas verificadas |
| `src/protocol_agent/prescreen.py` | Evaluación determinista de criterios contra FHIR |
| `src/protocol_agent/render.py` | Sinopsis, checklist, calendario con calculadora, cambios, precalificación |
| `src/protocol_agent/app.py` | Acciones `process_version`, `check_new_versions`, `ask`, `prescreen` |
| `prompts/` | `extract`, `amendment`, `qa`, `chat` |
| `sample_data/protocols/` | Protocolo ficticio CARDIO-DR-201 (versión 1.0 y Enmienda 1), `study.yaml` y 5 pacientes sintéticos |

## Contrato del runtime

- Herramientas en AWS (Strands, `TOOLS`): `ask_protocol`, `amendment_changes`, `visit_schedule`, `check_new_versions`
- Herramientas en Google Cloud y Azure (`ADK_TOOLS`): `ask_protocol`, `amendment_changes`, `visit_schedule`, `check_new_versions`
- Acciones (`ACTIONS`): `process_version`, `check_new_versions`, `ask`, `prescreen`
- Aprobación en Foundry (`APPROVAL_REQUIRED`): ninguna
- Scripts: `scripts/make_samples.py`; `scripts/register_hosted_agent.py`

## Datos y convenciones del código

Docstring de `app.py` (o de `service.py` en el caso 1):

```text
Definición del caso 18 para los runtimes.

Almacenamiento por estudio (acceso restringido por estudio):
  protocols/<estudio>/study.yaml                 versión vigente, aprobación de ética para precalificar, roles
  protocols/<estudio>/<versión>/                 protocolo y enmiendas (pdf, docx, txt) y meta.json
  protocols/<estudio>/<versión>/salidas/         spec.json, sinopsis.docx, elegibilidad.xlsx, calendario.xlsx, cambios.docx
  protocols/<estudio>/precalificacion/<ts>/      precalificacion.xlsx, resultado.json
  protocols/<estudio>/auditoria/<fecha>/         preguntas, precalificaciones y procesamiento de versiones
```

## Despliegue por nube

| Nube | Runtime | Terraform (`infra/terraform/<nube>`) | Alternativa |
| --- | --- | --- | --- |
| AWS | AgentCore Runtime (`Dockerfile.aws`) | access.tf, fhir.tf, jobs.tf, main.tf, ocr.tf, outputs.tf, variables.tf | CDK (`infra/cdk/app.py`) |
| Google Cloud | Agent Engine (`make package-gcp`) | access.tf, fhir.tf, jobs.tf, main.tf, ocr.tf, outputs.tf, variables.tf | No aplica |
| Azure | Hosted agent de Foundry (`Dockerfile.azure`) | access.tf, fhir.tf, jobs.tf, main.tf, ocr.tf, outputs.tf, variables.tf | Bicep (`infra/bicep/main.bicep`) |

## Seguridad

- Identidad de personas: Entra ID por grupo; modelo completo en [`docs/identidad.md`](../../../docs/identidad.md).
- Controles de infraestructura: [`docs/seguridad-iac.md`](../../../docs/seguridad-iac.md).
- Reglas para cualquier cambio: [`AGENTS.md`](../../../AGENTS.md).

## Estrategia de pruebas

Pruebas unitarias (`cases/18-protocol-summarizer/tests`, 8 funciones; algunas parametrizadas):

- `test_extraction_v1`
- `test_amendment_diff`
- `test_extraction_errors_are_caught`
- `test_calendar_formulas`
- `test_qa_with_citations_and_escalation`
- `test_prescreen`
- `test_prescreen_requires_ethics_and_explicit_list`
- `test_notification`

Golden set (`evals/run_eval.py`):

```text
Evaluación del caso 18.

Umbrales: calendario exacto (día, ventana y procedimientos por visita) 100 %, criterios extraídos 100 %, cambios de la
enmienda detectados y sin falsos 100 %, preguntas con respuesta correcta o escalamiento 100 % y cero respuestas sin cita,
precalificación idéntica a la revisión del investigador 100 %.

  python evals/run_eval.py --mode replay
  python evals/run_eval.py --mode live --golden evals/golden_set.jsonl --data-root <carpeta con protocols/...>
Golden set real: 3 protocolos activos con enmiendas; dos coordinadores validan cada criterio y cada celda del calendario;
50 preguntas reales del sitio; lista de pacientes revisada por el investigador.
```

<!-- FIN del bloque generado: agregue debajo sus requisitos, decisiones o tareas -->
