# Diseño: Caso 7: AI Staffing Assistant

<!-- GENERADO por tools/kiro_specs.py: no edite dentro de este bloque; regenere con python tools/kiro_specs.py -->

## Visión general

Planificación de personal para operaciones con turnos: centros de contacto y soporte TI, hoteles, clínicas, retail, seguridad, logística y servicios de campo.

Paso a paso de cero a producción, permisos y runbook: [`cases/07-staffing-assistant/README.md`](../../../cases/07-staffing-assistant/README.md).

## Componentes

| Ruta | Contenido |
| --- | --- |
| `src/staffing_agent/optimizer.py` | Modelo CP-SAT, elegibilidad, explicación de brechas y verificador independiente |
| `src/staffing_agent/data.py` | Lectura de personal, disponibilidad, demanda y reglas desde el almacenamiento |
| `src/staffing_agent/app.py` | Acciones `plan_week`, `absence`, `request`; herramientas del chat; notificaciones; decisión del supervisor (fuera del agente) |
| `scripts/supervisor.py` | Pendientes, detalle y decisión del supervisor (aprobar o rechazar el horario) con su identidad |
| `infra/terraform/*/supervisor.tf` | Permiso del supervisor: leer horarios y escribir solo la decisión, el horario aprobado y sus notificaciones |
| `src/staffing_agent/render.py` | Excel: cuadrícula persona x día, asignaciones con totales, brechas y controles |
| `prompts/` | `parse_request` (solicitud a datos) y `chat` |
| `sample_data/` | 14 colaboradores, 3 sedes, 51 turnos de una semana, reglas de referencia |
| `infra/terraform/*/jobs.tf` | Planificación automática cada jueves para la semana siguiente |

## Contrato del runtime

- Herramientas en AWS (Strands, `TOOLS`): `get_schedule`, `coverage_report`, `find_candidates`, `submit_request`, `plan_week`
- Herramientas en Google Cloud y Azure (`ADK_TOOLS`): `get_schedule`, `coverage_report`, `find_candidates`, `submit_request`, `plan_week`
- Acciones (`ACTIONS`): `plan_week`, `absence`, `request`
- Aprobación en Foundry (`APPROVAL_REQUIRED`): ninguna
- Scripts: `scripts/register_hosted_agent.py`; `scripts/supervisor.py` (identidad de quien decide)

## Datos y convenciones del código

Docstring de `app.py` (o de `service.py` en el caso 1):

```text
Definición del caso 7 para los runtimes.

Almacenamiento:
  staffing/employees.csv                  id,name,skills,certifications,locations,max_hours_week,hourly_cost,contract (listas con ;)
  staffing/availability.csv               employee_id,date,available,from,to
  staffing/demand/<lunes>.csv             id,date,start,end,location,skill,headcount,certification
  staffing/rules.yaml                     max_hours_week, min_rest_hours, max_days_week, penalizaciones
  staffing/schedules/<lunes>/             schedule.json, horario.xlsx, aprobacion.json, notificaciones.json (vista previa)
  staffing/schedules/<lunes>/             aprobado.json y notificaciones_aprobadas.json: solo los escribe el supervisor
                                          con scripts/supervisor.py y su identidad; el envío de la Fase 3 lee únicamente estos
```

## Despliegue por nube

| Nube | Runtime | Terraform (`infra/terraform/<nube>`) | Alternativa |
| --- | --- | --- | --- |
| AWS | AgentCore Runtime (`Dockerfile.aws`) | access.tf, jobs.tf, main.tf, outputs.tf, supervisor.tf, variables.tf | CDK (`infra/cdk/app.py`) |
| Google Cloud | Agent Engine (`make package-gcp`) | access.tf, jobs.tf, main.tf, outputs.tf, supervisor.tf, variables.tf | No aplica |
| Azure | Hosted agent de Foundry (`Dockerfile.azure`) | access.tf, jobs.tf, main.tf, outputs.tf, supervisor.tf, variables.tf | Bicep (`infra/bicep/main.bicep`) |

## Seguridad

- Identidad de personas: Entra ID por grupo; modelo completo en [`docs/identidad.md`](../../../docs/identidad.md).
- Controles de infraestructura: [`docs/seguridad-iac.md`](../../../docs/seguridad-iac.md).
- Reglas para cualquier cambio: [`AGENTS.md`](../../../AGENTS.md).

## Estrategia de pruebas

Pruebas unitarias (`cases/07-staffing-assistant/tests`, 10 funciones; algunas parametrizadas):

- `test_weekly_plan_respects_rules_and_explains_gaps`
- `test_certification_and_availability_window_enforced`
- `test_absence_reoptimizes_with_few_changes`
- `test_new_shift_request_is_added_and_covered`
- `test_candidates_and_invalid_request`
- `test_rest_rule_blocks_back_to_back_shifts`
- `test_independent_checker_detects_manual_violations`
- `test_week_validation`
- `test_schedule_is_approved_only_by_supervisor_identity`
- `test_reoptimizing_after_approval_needs_new_approval_and_diffs_against_approved`

Golden set (`evals/run_eval.py`):

```text
Evaluación del caso 7.

Umbrales: violaciones de reglas 0 (100 %), brechas esperadas exactas, cobertura y costo dentro de lo esperado,
interpretación de solicitudes 100 % (tipo, persona, fechas, turno), solicitudes inválidas rechazadas 100 %.

  python evals/run_eval.py --mode replay
  python evals/run_eval.py --mode live --golden evals/golden_set.jsonl
Golden set real: 4 a 8 semanas históricas con el horario aprobado por el supervisor y 30 a 50 solicitudes reales
(mensajes de WhatsApp o correo anonimizados) con su interpretación correcta.
```

<!-- FIN del bloque generado: agregue debajo sus requisitos, decisiones o tareas -->
