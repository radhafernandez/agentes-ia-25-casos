# Tareas: Caso 4: 10-Q/10-K Documents Extraction

<!-- GENERADO por tools/kiro_specs.py: no edite dentro de este bloque; regenere con python tools/kiro_specs.py -->

## Implementado

- [x] 1. Mapa de métricas a conceptos us-gaap, selección por accession y período (trimestre o año), comparativo del año anterior, derivadas y controles (`src/filings_agent/xbrl.py`)
- [x] 2. Separación de Items del 10-K/10-Q (ignora el índice; maneja Partes I y II del 10-Q) y paginación citable (`src/filings_agent/sections.py`)
- [x] 3. Comparación de factores de riesgo entre años; validación de citas y controles de estados en PDF (`src/filings_agent/analysis.py`)
- [x] 4. `extract_filing` y `extract_statements` (`src/filings_agent/pipeline.py`)
- [x] 5. Excel (fórmulas, filtros) y JSONL (`src/filings_agent/render.py`)
- [x] 6. Herramientas del agente y acciones `extract_filing`, `extract_statements`, `batch_extract` (`src/filings_agent/app.py`)
- [x] 7. `risk_factors`, `mdna`, `statements`, `chat` (`prompts/`)
- [x] 8. Cliente EDGAR (sec.gov / data.sec.gov) y espejo en almacenamiento con la misma interfaz (`../../platform/agentkit/src/agentkit/sec.py`)
- [x] 9. Espejo EDGAR ficticio (ACME: 10-K 2025 y 2024, 10-Q 3T 2025, companyfacts) y estados de un emisor local ficticio (`sample_data/`)
- [x] 10. OCR (Textract, Document AI con CMEK, Document Intelligence) y lote programado (módulos `*-agent-schedule` / `azure-agent-job`) (`infra/terraform/*/jobs.tf`)
- [x] 11. Infraestructura en Terraform para AWS, Google Cloud y Azure, CDK y Bicep, con permisos por grupo de Entra ID
- [x] 12. Pruebas unitarias, golden set y controles de coherencia en CI

## Adaptación a su organización

Estas tareas preparan cambios en el repositorio. Desplegar, cargar secretos y correr `make eval-live` lo hace una persona siguiendo el README.

- [ ] 1. Reemplazar los datos de ejemplo por el formato de sus fuentes
  - Ajuste `sample_data/` y los adaptadores de `src/filings_agent/` sin quitar las validaciones; actualice las pruebas que dependan del formato.

- [ ] 2. Revisar los prompts con su terminología y políticas
  - Edite `prompts/*.md`; conserve las reglas sobre contenido no confiable, citas y lo que el modelo no decide.

- [ ] 3. Construir el golden set real
  - Parta de `evals/golden_set.sample.jsonl` y cree `evals/golden_set.jsonl` con casos revisados por el área; si contiene datos reales o personales, no lo suba al repositorio.

- [ ] 4. Preparar las variables de su nube
  - Copie `infra/terraform/<nube>/terraform.tfvars.example` a `terraform.tfvars` y complete ambiente, región, modelo y grupos de Entra ID.

- [ ] 5. Validar antes de entregar
  - Corra `make test`, `python evals/run_eval.py`, `python ../../tools/check_case.py .` y `ruff check .`; si tocó infraestructura, `terraform validate`, checkov, `make cdk-synth` y `make bicep-build`.

<!-- FIN del bloque generado: agregue debajo sus requisitos, decisiones o tareas -->
