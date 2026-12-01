# Diseño: Caso 4: 10-Q/10-K Documents Extraction

<!-- GENERADO por tools/kiro_specs.py: no edite dentro de este bloque; regenere con python tools/kiro_specs.py -->

## Visión general

Extracción estructurada de reportes periódicos para analistas de crédito, renta variable, riesgo y data teams:

- **Emisores SEC (10-K, 10-Q, 20-F)**: las cifras salen de **XBRL** (`companyfacts` de la SEC) en código, sin modelo, con el concepto us-gaap de cada valor. El modelo se usa solo para lo que XBRL no estructura: factores de riesgo (con cita), causas explicadas en el MD&A, perspectivas, liquidez y litigios. La comparación de factores de riesgo con el año anterior (nuevos y eliminados) también es código.
- **Emisores sin XBRL** (bonos y acciones locales, por ejemplo reportes a la SIMV o a la Bolsa de Valores de la República Dominicana, estados auditados de prestatarios): el modelo extrae las partidas con cita, el código exige que la cita contenga la cifra y verifica las identidades contables (activos = pasivos + patrimonio, utilidad neta en resultados = flujo de efectivo, etc.).

Paso a paso de cero a producción, permisos y runbook: [`cases/04-filings-extraction/README.md`](../../../cases/04-filings-extraction/README.md).

## Componentes

| Ruta | Contenido |
| --- | --- |
| `src/filings_agent/xbrl.py` | Mapa de métricas a conceptos us-gaap, selección por accession y período (trimestre o año), comparativo del año anterior, derivadas y controles |
| `src/filings_agent/sections.py` | Separación de Items del 10-K/10-Q (ignora el índice; maneja Partes I y II del 10-Q) y paginación citable |
| `src/filings_agent/analysis.py` | Comparación de factores de riesgo entre años; validación de citas y controles de estados en PDF |
| `src/filings_agent/pipeline.py` | `extract_filing` y `extract_statements` |
| `src/filings_agent/render.py` | Excel (fórmulas, filtros) y JSONL |
| `src/filings_agent/app.py` | Herramientas del agente y acciones `extract_filing`, `extract_statements`, `batch_extract` |
| `prompts/` | `risk_factors`, `mdna`, `statements`, `chat` |
| `../../platform/agentkit/src/agentkit/sec.py` | Cliente EDGAR (sec.gov / data.sec.gov) y espejo en almacenamiento con la misma interfaz |
| `sample_data/` | Espejo EDGAR ficticio (ACME: 10-K 2025 y 2024, 10-Q 3T 2025, companyfacts) y estados de un emisor local ficticio |
| `infra/terraform/*/jobs.tf` | OCR (Textract, Document AI con CMEK, Document Intelligence) y lote programado (módulos `*-agent-schedule` / `azure-agent-job`) |

## Contrato del runtime

- Herramientas en AWS (Strands, `TOOLS`): `get_financials`, `get_risk_factors`, `compare_risk_factors`, `search_filing`, `extract_statements`
- Herramientas en Google Cloud y Azure (`ADK_TOOLS`): `get_financials`, `get_risk_factors`, `compare_risk_factors`, `search_filing`, `extract_statements`, `process_coverage`
- Acciones (`ACTIONS`): `extract_filing`, `extract_statements`, `batch_extract`
- Aprobación en Foundry (`APPROVAL_REQUIRED`): ninguna
- Scripts: `scripts/register_hosted_agent.py`

## Datos y convenciones del código

Docstring de `app.py` (o de `service.py` en el caso 1):

```text
Definición del caso 4 para los runtimes.

Almacenamiento:
  coverage/universe.csv                                ticker,forms   (ej. ACME,10-K;10-Q)
  filings/<TICKER>/<FORM>/<cierre>/                    extraction.json, filing.xlsx, facts.jsonl
  filings/<TICKER>/risk_cache/<accession>.json         factores de riesgo ya extraídos (idempotencia)
  statements/inbox/<archivo>.pdf|txt                   estados financieros de emisores sin XBRL
  statements/outputs/<doc_id>/                         statements.json, statements.xlsx, aprobacion.json
  edgar/...                                            espejo de EDGAR si EDGAR_SOURCE=store
```

## Despliegue por nube

| Nube | Runtime | Terraform (`infra/terraform/<nube>`) | Alternativa |
| --- | --- | --- | --- |
| AWS | AgentCore Runtime (`Dockerfile.aws`) | access.tf, jobs.tf, main.tf, outputs.tf, variables.tf | CDK (`infra/cdk/app.py`) |
| Google Cloud | Agent Engine (`make package-gcp`) | access.tf, jobs.tf, main.tf, outputs.tf, variables.tf | No aplica |
| Azure | Hosted agent de Foundry (`Dockerfile.azure`) | access.tf, jobs.tf, main.tf, outputs.tf, variables.tf | Bicep (`infra/bicep/main.bicep`) |

## Seguridad

- Identidad de personas: Entra ID por grupo; modelo completo en [`docs/identidad.md`](../../../docs/identidad.md).
- Controles de infraestructura: [`docs/seguridad-iac.md`](../../../docs/seguridad-iac.md).
- Reglas para cualquier cambio: [`AGENTS.md`](../../../AGENTS.md).

## Estrategia de pruebas

Pruebas unitarias (`cases/04-filings-extraction/tests`, 10 funciones; algunas parametrizadas):

- `test_10k_full_extraction`
- `test_risk_cache_avoids_reextraction`
- `test_10q_uses_quarter_and_skips_short_risk_section`
- `test_unsupported_number_in_mda_is_dropped`
- `test_statements_pdf_path`
- `test_statement_value_not_in_quote_is_nulled`
- `test_batch_is_idempotent`
- `test_sections_ignore_table_of_contents`
- `test_diff_risks_tolerates_rewording`
- `test_input_validation`

Golden set (`evals/run_eval.py`):

```text
Evaluación del caso 4.

Umbrales: cifras XBRL 100 % (deterministas), cifras de estados en PDF 100 %, controles contables 100 %,
recall de factores de riesgo >= 95 %, nuevos y eliminados 100 %, afirmaciones de MD&A verificadas >= 95 %,
detección de inyección 100 %.

  python evals/run_eval.py --mode replay                       # CI sin credenciales (espejo EDGAR local)
  EDGAR_SOURCE=sec SEC_USER_AGENT="Empresa correo@empresa.com" \
  python evals/run_eval.py --mode live --golden evals/golden_set.jsonl
Golden set real: 10 a 20 filings de su cobertura con los factores de riesgo marcados por un analista.
```

<!-- FIN del bloque generado: agregue debajo sus requisitos, decisiones o tareas -->
