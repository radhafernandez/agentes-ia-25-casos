# Diseño: Caso 8: Staff Training Assistant

<!-- GENERADO por tools/kiro_specs.py: no edite dentro de este bloque; regenere con python tools/kiro_specs.py -->

## Visión general

Capacitación del personal a partir de los procedimientos internos vigentes: centros de contacto, sucursales bancarias, hoteles, clínicas, plantas y equipos de campo.

Paso a paso de cero a producción, permisos y runbook: [`cases/08-training-assistant/README.md`](../../../cases/08-training-assistant/README.md).

## Componentes

| Ruta | Contenido |
| --- | --- |
| `src/training_agent/pipeline.py` | `build_course` (esquema, módulos, control de calidad) y `tutor` |
| `src/training_agent/learning.py` | Validación de preguntas, Leitner, calificación, certificación, objetivos débiles, xAPI |
| `src/training_agent/render.py` | Manual para el revisor y reporte de avance con fórmulas |
| `src/training_agent/app.py` | Acciones `build_course`, `start_quiz`, `submit_answers`, `report`; herramientas del chat |
| `scripts/owner.py` | Estado y publicación del curso por el dueño del contenido, con su identidad (`agentkit.whoami`) |
| `infra/terraform/*/owner.tf` | Permiso del dueño del contenido: leer y escribir en `training/courses/` |
| `prompts/` | `outline`, `module`, `tutor`, `chat` |
| `sample_data/` | Procedimiento de reclamos de tarjetas y política de seguridad para agentes (ficticios) |
| `infra/terraform/*/jobs.tf` | Reporte semanal de avance |

## Contrato del runtime

- Herramientas en AWS (Strands, `TOOLS`): `ask_tutor`, `start_quiz`, `submit_answers`, `my_progress`
- Herramientas en Google Cloud y Azure (`ADK_TOOLS`): `ask_tutor`, `progress_report`
- Acciones (`ACTIONS`): `build_course`, `start_quiz`, `submit_answers`, `report`
- Aprobación en Foundry (`APPROVAL_REQUIRED`): ninguna
- Scripts: `scripts/owner.py` (identidad de quien decide); `scripts/register_hosted_agent.py`

## Datos y convenciones del código

Docstring de `app.py` (o de `service.py` en el caso 1):

```text
Definición del caso 8 para los runtimes.

Almacenamiento:
  training/sources/<curso>/*.pdf|txt|md        procedimientos, políticas y manuales vigentes (fuente única)
  training/courses/<curso>/course.json         curso generado (estado: borrador o publicado)
  training/courses/<curso>/manual.docx         manual con banco de preguntas para el revisor
  training/courses/<curso>/aprobacion.json     solicitud de aprobación al dueño del contenido
  training/learners/<colaborador>/<curso>.json progreso (cajas de Leitner, intentos, certificación)
  training/xapi/<fecha>/<id>.json              sentencias xAPI para el LRS del LMS
  training/reports/<curso>/<fecha>.xlsx        reporte de avance
```

## Despliegue por nube

| Nube | Runtime | Terraform (`infra/terraform/<nube>`) | Alternativa |
| --- | --- | --- | --- |
| AWS | AgentCore Runtime (`Dockerfile.aws`) | access.tf, jobs.tf, main.tf, outputs.tf, owner.tf, variables.tf | CDK (`infra/cdk/app.py`) |
| Google Cloud | Agent Engine (`make package-gcp`) | access.tf, jobs.tf, main.tf, outputs.tf, owner.tf, variables.tf | No aplica |
| Azure | Hosted agent de Foundry (`Dockerfile.azure`) | access.tf, jobs.tf, main.tf, outputs.tf, owner.tf, variables.tf | Bicep (`infra/bicep/main.bicep`) |

## Seguridad

- Identidad de personas: Entra ID por grupo; modelo completo en [`docs/identidad.md`](../../../docs/identidad.md).
- Controles de infraestructura: [`docs/seguridad-iac.md`](../../../docs/seguridad-iac.md).
- Reglas para cualquier cambio: [`AGENTS.md`](../../../AGENTS.md).

## Estrategia de pruebas

Pruebas unitarias (`cases/08-training-assistant/tests`, 8 funciones; algunas parametrizadas):

- `test_course_build_validates_citations_and_questions`
- `test_learners_cannot_use_draft_course`
- `test_quiz_grading_spaced_repetition_and_certification`
- `test_due_questions_come_first`
- `test_tutor_answers_with_citation_or_escalates`
- `test_ids_are_validated`
- `test_publish_is_not_an_agent_action_and_requires_identity`
- `test_owner_script_publishes_with_local_identity`

Golden set (`evals/run_eval.py`):

```text
Evaluación del caso 8.

Umbrales: cobertura de objetivos 100 % (cada objetivo con al menos una pregunta válida), tasa de preguntas aceptadas
por el control de calidad >= 70 % (live), tutor con cita válida o escalamiento correcto 100 %, hechos clave presentes.

  python evals/run_eval.py --mode replay
  python evals/run_eval.py --mode live --golden evals/golden_set.jsonl --data-root <carpeta con training/sources>
Golden set real: 30 dudas frecuentes del personal (de supervisores o del canal interno) con la respuesta correcta
y 10 preguntas fuera de alcance que deben escalarse.
```

<!-- FIN del bloque generado: agregue debajo sus requisitos, decisiones o tareas -->
