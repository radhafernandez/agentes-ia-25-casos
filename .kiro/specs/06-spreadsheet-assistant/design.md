# Diseño: Caso 6: Spreadsheet AI Assistant

<!-- GENERADO por tools/kiro_specs.py: no edite dentro de este bloque; regenere con python tools/kiro_specs.py -->

## Visión general

Asistente de hojas de cálculo para equipos de finanzas, contraloría, FP&A, operaciones y ventas. Responde preguntas sobre libros de Excel y CSV, limpia datos, construye tablas resumen y gráficos, y escribe fórmulas.

Paso a paso de cero a producción, permisos y runbook: [`cases/06-spreadsheet-assistant/README.md`](../../../cases/06-spreadsheet-assistant/README.md).

## Componentes

| Ruta | Contenido |
| --- | --- |
| `src/sheets_agent/schemas.py` | Perfil, pasos del plan, gráfico, respuesta y fórmula |
| `src/sheets_agent/engine.py` | Lectura (xlsx/csv), perfil con detección de problemas, evaluador restringido y ejecutor de planes |
| `src/sheets_agent/pipeline.py` | `analyze` (plan, ejecución, respuesta verificada) y `formula` (validación y escritura con relleno hacia abajo) |
| `src/sheets_agent/render.py` | Libro de salida con hoja de resultado, gráfico (barras, líneas, pastel) y hoja de pasos |
| `src/sheets_agent/app.py` | Acciones `profile`, `analyze`, `formula` y herramientas del chat |
| `prompts/` | `plan`, `answer`, `formula`, `chat` |
| `sample_data/` | `ventas_2025.xlsx` (con costos como texto, espacios y duplicados a propósito), `gastos_2025.csv` y el script que los genera |

## Contrato del runtime

- Herramientas en AWS (Strands, `TOOLS`): `list_workbooks`, `open_workbook`, `ask_data`, `write_formula`
- Herramientas en Google Cloud y Azure (`ADK_TOOLS`): `list_workbooks`, `open_workbook`, `ask_data`, `write_formula`
- Acciones (`ACTIONS`): `profile`, `analyze`, `formula`
- Aprobación en Foundry (`APPROVAL_REQUIRED`): ninguna
- Scripts: `scripts/register_hosted_agent.py`

## Datos y convenciones del código

Docstring de `app.py` (o de `service.py` en el caso 1):

```text
Definición del caso 6 para los runtimes.

Almacenamiento:
  workbooks/inbox/<archivo>.xlsx|csv             libros cargados por el usuario (nunca se modifican)
  workbooks/outputs/<archivo>/<ts>/              resultado.xlsx (copia con hojas nuevas), plan.json, respuesta.json
```

## Despliegue por nube

| Nube | Runtime | Terraform (`infra/terraform/<nube>`) | Alternativa |
| --- | --- | --- | --- |
| AWS | AgentCore Runtime (`Dockerfile.aws`) | access.tf, main.tf, outputs.tf, variables.tf | CDK (`infra/cdk/app.py`) |
| Google Cloud | Agent Engine (`make package-gcp`) | access.tf, main.tf, outputs.tf, variables.tf | No aplica |
| Azure | Hosted agent de Foundry (`Dockerfile.azure`) | access.tf, main.tf, outputs.tf, variables.tf | Bicep (`infra/bicep/main.bicep`) |

## Seguridad

- Identidad de personas: Entra ID por grupo; modelo completo en [`docs/identidad.md`](../../../docs/identidad.md).
- Controles de infraestructura: [`docs/seguridad-iac.md`](../../../docs/seguridad-iac.md).
- Reglas para cualquier cambio: [`AGENTS.md`](../../../AGENTS.md).

## Estrategia de pruebas

Pruebas unitarias (`cases/06-spreadsheet-assistant/tests`, 10 funciones; algunas parametrizadas):

- `test_margin_by_region_matches_independent_calculation`
- `test_top_join_and_csv`
- `test_plan_error_triggers_one_correction`
- `test_unsupported_number_in_answer_is_flagged`
- `test_expression_sandbox_rejects`
- `test_expression_evaluator`
- `test_formula_written_and_filled_down`
- `test_formula_validation_blocks_dangerous_functions`
- `test_profile_reports_quality_and_redacts_pii`
- `test_key_validation`

Golden set (`evals/run_eval.py`):

```text
Evaluación del caso 6.

Umbrales: resultado correcto 100 % (comparado con valores calculados de forma independiente), respuesta sin
cifras inventadas 100 %, gráfico cuando se pide 100 %.

  python evals/run_eval.py --mode replay
  python evals/run_eval.py --mode live --golden evals/golden_set.jsonl --data-root <carpeta con workbooks/inbox>
Golden set real: 20 a 30 preguntas frecuentes del equipo sobre sus libros reales, con la respuesta correcta
calculada por un analista (tabla dinámica o fórmula) y anotada como key_col/value_col/values.
```

<!-- FIN del bloque generado: agregue debajo sus requisitos, decisiones o tareas -->
