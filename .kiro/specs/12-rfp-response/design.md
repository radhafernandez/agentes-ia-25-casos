# Diseño: Caso 12: RFP Response Assistant

<!-- GENERADO por tools/kiro_specs.py: no edite dentro de este bloque; regenere con python tools/kiro_specs.py -->

## Visión general

Asistente para equipos de preventa y licitaciones (integradores TI, telcos, consultoras, constructoras, proveedores del Estado) que responden RFP, RFI, licitaciones públicas y cuestionarios de seguridad:

- **Requisitos del pliego**: de documentos (PDF, DOCX, TXT, con OCR si están escaneados) los extrae el modelo con cita literal verificada; de cuestionarios en Excel, el código lee las filas directamente. Cada requisito queda clasificado (técnico, seguridad, servicio, comercial, legal, experiencia) y marcado como obligatorio o valorable.
- **Respuestas solo con contenido aprobado**: la biblioteca de respuestas tiene dueño y fecha de vencimiento; las vencidas no se usan. El modelo propone la respuesta y el estado (cumple, parcial, no cumple, requiere especialista); el código verifica que las fuentes existan y estén vigentes y que toda cifra de la respuesta esté en las fuentes. Si algo no cuadra, pasa a "requiere especialista" con el motivo.
- **Asignación a especialistas** por categoría y **decisión de participar** por reglas: un obligatorio que no se cumple excluye; el puntaje combina cobertura, obligatorios cumplidos, tiempo disponible y ajuste estratégico con pesos configurables. La aprueba el gerente de licitaciones.
- **Entregables**: matriz de cumplimiento en Excel (estado editable, filtros, resumen con fórmulas) y borrador de propuesta técnica en Word con los pendientes marcados.

Paso a paso de cero a producción, permisos y runbook: [`cases/12-rfp-response/README.md`](../../../cases/12-rfp-response/README.md).

## Componentes

| Ruta | Contenido |
| --- | --- |
| `src/rfp_agent/pipeline.py` | Lectura de pliegos y cuestionarios, extracción de requisitos y metadatos, respuestas, revisión y decisión |
| `src/rfp_agent/render.py` | Matriz de cumplimiento y propuesta técnica |
| `src/rfp_agent/app.py` | Acción `analyze_rfp`, biblioteca, configuración y herramientas del chat |
| `prompts/` | `requirements`, `meta`, `draft`, `chat` |
| `sample_data/` | Pliego ficticio de una entidad pública, cuestionario de seguridad, biblioteca (con una respuesta vencida) y ficha técnica |
| `infra/terraform/*/ocr.tf` | OCR administrado para pliegos escaneados |

## Contrato del runtime

- Herramientas en AWS (Strands, `TOOLS`): `analyze_rfp`, `pending_items`, `search_library`
- Herramientas en Google Cloud y Azure (`ADK_TOOLS`): `analyze_rfp`, `pending_items`, `search_library`
- Acciones (`ACTIONS`): `analyze_rfp`
- Aprobación en Foundry (`APPROVAL_REQUIRED`): ninguna
- Scripts: `scripts/register_hosted_agent.py`

## Datos y convenciones del código

Docstring de `app.py` (o de `service.py` en el caso 1):

```text
Definición del caso 12 para los runtimes.

Almacenamiento:
  rfp/library/answers.jsonl            respuestas aprobadas: id, question, answer, tags, approved_by, expires
  rfp/library/docs/*.md|pdf            fichas técnicas, certificaciones, políticas publicables
  rfp/config.yaml                      company, owners (categoría -> especialista), decision (pesos y umbrales)
  rfp/inbox/<proceso>/*                pliego (pdf, docx, txt) y cuestionarios (xlsx)
  rfp/outputs/<proceso>/<ts>/          matriz.xlsx, propuesta.docx, resultado.json, aprobacion.json
```

## Despliegue por nube

| Nube | Runtime | Terraform (`infra/terraform/<nube>`) | Alternativa |
| --- | --- | --- | --- |
| AWS | AgentCore Runtime (`Dockerfile.aws`) | access.tf, main.tf, ocr.tf, outputs.tf, variables.tf | CDK (`infra/cdk/app.py`) |
| Google Cloud | Agent Engine (`make package-gcp`) | access.tf, main.tf, ocr.tf, outputs.tf, variables.tf | No aplica |
| Azure | Hosted agent de Foundry (`Dockerfile.azure`) | access.tf, main.tf, ocr.tf, outputs.tf, variables.tf | Bicep (`infra/bicep/main.bicep`) |

## Seguridad

- Identidad de personas: Entra ID por grupo; modelo completo en [`docs/identidad.md`](../../../docs/identidad.md).
- Controles de infraestructura: [`docs/seguridad-iac.md`](../../../docs/seguridad-iac.md).
- Reglas para cualquier cambio: [`AGENTS.md`](../../../AGENTS.md).

## Estrategia de pruebas

Pruebas unitarias (`cases/12-rfp-response/tests`, 5 funciones; algunas parametrizadas):

- `test_full_analysis_and_decision`
- `test_outputs`
- `test_decision_rules`
- `test_expired_library_excluded`
- `test_questionnaire_without_question_column_fails`

Golden set (`evals/run_eval.py`):

```text
Evaluación del caso 12.

Umbrales: requisitos extraídos (recall) >= 95 %, cumplimiento correcto >= 90 %, decisión correcta 100 %, fecha límite 100 %,
cero respuestas con cifras o fuentes sin respaldo marcadas como "cumple".

  python evals/run_eval.py --mode replay
  python evals/run_eval.py --mode live --golden evals/golden_set.jsonl --data-root <carpeta con rfp/inbox, rfp/library y rfp/config.yaml>
Golden set real: 5 a 10 licitaciones pasadas con la matriz de cumplimiento final que presentó el equipo y la decisión tomada.
```

<!-- FIN del bloque generado: agregue debajo sus requisitos, decisiones o tareas -->
