# Tareas: Caso 2: Buy vs. Sell Side Agent

<!-- GENERADO por tools/kiro_specs.py: no edite dentro de este bloque; regenere con python tools/kiro_specs.py -->

## Implementado

- [x] 1. KPIs con citas, guía, sorpresas, tesis y pilares, thesis check, nota, cumplimiento (`src/buysell_agent/schemas.py`)
- [x] 2. Sorpresas contra consenso y evaluación de pilares cuantitativos (deterministas) (`src/buysell_agent/analytics.py`)
- [x] 3. Cliente SEC EDGAR: 8-K Item 2.02 y Exhibit 99.1 (con User-Agent y límite de tasa) (`src/buysell_agent/edgar.py`)
- [x] 4. Barrera de información (`BarrierStore`), lista restringida, disclaimers (`src/buysell_agent/compliance.py`)
- [x] 5. Extracción, sorpresas, thesis check o nota, verificación (`src/buysell_agent/pipeline.py`)
- [x] 6. Herramientas, acciones `analyze_release` y `scan_coverage`, instrucciones (`src/buysell_agent/app.py`)
- [x] 7. Entrada para trabajos programados (`src/buysell_agent/jobs.py`)
- [x] 8. Lambda que dispara el escaneo en AgentCore (`scheduler/aws_lambda_scan.py`)
- [x] 9. Extracción de KPIs, thesis check, nota de resultados, chat (`prompts/`)
- [x] 10. Programación: EventBridge Scheduler + Lambda, Cloud Scheduler, Container Apps Job (`infra/terraform/*/scheduler.tf`)
- [x] 11. Infraestructura en Terraform para AWS, Google Cloud y Azure, CDK y Bicep, con permisos por grupo de Entra ID
- [x] 12. Pruebas unitarias, golden set y controles de coherencia en CI

## Adaptación a su organización

Estas tareas preparan cambios en el repositorio. Desplegar, cargar secretos y correr `make eval-live` lo hace una persona siguiendo el README.

- [ ] 1. Reemplazar los datos de ejemplo por el formato de sus fuentes
  - Ajuste `sample_data/` y los adaptadores de `src/buysell_agent/` sin quitar las validaciones; actualice las pruebas que dependan del formato.

- [ ] 2. Revisar los prompts con su terminología y políticas
  - Edite `prompts/*.md`; conserve las reglas sobre contenido no confiable, citas y lo que el modelo no decide.

- [ ] 3. Construir el golden set real
  - Parta de `evals/golden_set.sample.jsonl` y cree `evals/golden_set.jsonl` con casos revisados por el área; si contiene datos reales o personales, no lo suba al repositorio.

- [ ] 4. Preparar las variables de su nube
  - Copie `infra/terraform/<nube>/terraform.tfvars.example` a `terraform.tfvars` y complete ambiente, región, modelo y grupos de Entra ID.

- [ ] 5. Validar antes de entregar
  - Corra `make test`, `python evals/run_eval.py`, `python ../../tools/check_case.py .` y `ruff check .`; si tocó infraestructura, `terraform validate`, checkov, `make cdk-synth` y `make bicep-build`.

<!-- FIN del bloque generado: agregue debajo sus requisitos, decisiones o tareas -->
