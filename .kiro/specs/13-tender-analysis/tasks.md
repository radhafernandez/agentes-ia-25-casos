# Tareas: Caso 13: Tender Document Analysis

<!-- GENERADO por tools/kiro_specs.py: no edite dentro de este bloque; regenere con python tools/kiro_specs.py -->

## Implementado

- [x] 1. Esquemas de bases (`TenderSpec`), extracción de oferta (`BidExtraction`) y resultado (`BidResult`) (`src/tender_agent/schemas.py`)
- [x] 2. Análisis de bases y extracción por oferta con verificación de citas y defensa ante inyección (`src/tender_agent/pipeline.py`)
- [x] 3. Reglas de descalificación, puntajes, alertas y ranking (`src/tender_agent/evaluation.py`)
- [x] 4. Cuadro comparativo e informe de evaluación (`src/tender_agent/render.py`)
- [x] 5. Acciones `analyze_tender` y `evaluate`, herramientas del chat (`src/tender_agent/app.py`)
- [x] 6. `tender`, `bid`, `chat` (`prompts/`)
- [x] 7. Proceso ficticio de un ayuntamiento (120 portátiles) con cuatro ofertas que ejercitan cada regla (`sample_data/`)
- [x] 8. OCR administrado para bases y ofertas escaneadas (`infra/terraform/*/ocr.tf`)
- [x] 9. Infraestructura en Terraform para AWS, Google Cloud y Azure, CDK y Bicep, con permisos por grupo de Entra ID
- [x] 10. Pruebas unitarias, golden set y controles de coherencia en CI

## Adaptación a su organización

Estas tareas preparan cambios en el repositorio. Desplegar, cargar secretos y correr `make eval-live` lo hace una persona siguiendo el README.

- [ ] 1. Reemplazar los datos de ejemplo por el formato de sus fuentes
  - Ajuste `sample_data/` y los adaptadores de `src/tender_agent/` sin quitar las validaciones; actualice las pruebas que dependan del formato.

- [ ] 2. Revisar los prompts con su terminología y políticas
  - Edite `prompts/*.md`; conserve las reglas sobre contenido no confiable, citas y lo que el modelo no decide.

- [ ] 3. Construir el golden set real
  - Parta de `evals/golden_set.sample.jsonl` y cree `evals/golden_set.jsonl` con casos revisados por el área; si contiene datos reales o personales, no lo suba al repositorio.

- [ ] 4. Preparar las variables de su nube
  - Copie `infra/terraform/<nube>/terraform.tfvars.example` a `terraform.tfvars` y complete ambiente, región, modelo y grupos de Entra ID.

- [ ] 5. Validar antes de entregar
  - Corra `make test`, `python evals/run_eval.py`, `python ../../tools/check_case.py .` y `ruff check .`; si tocó infraestructura, `terraform validate`, checkov, `make cdk-synth` y `make bicep-build`.

<!-- FIN del bloque generado: agregue debajo sus requisitos, decisiones o tareas -->
