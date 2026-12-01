# Tareas: Caso 12: RFP Response Assistant

<!-- GENERADO por tools/kiro_specs.py: no edite dentro de este bloque; regenere con python tools/kiro_specs.py -->

## Implementado

- [x] 1. Lectura de pliegos y cuestionarios, extracción de requisitos y metadatos, respuestas, revisión y decisión (`src/rfp_agent/pipeline.py`)
- [x] 2. Matriz de cumplimiento y propuesta técnica (`src/rfp_agent/render.py`)
- [x] 3. Acción `analyze_rfp`, biblioteca, configuración y herramientas del chat (`src/rfp_agent/app.py`)
- [x] 4. `requirements`, `meta`, `draft`, `chat` (`prompts/`)
- [x] 5. Pliego ficticio de una entidad pública, cuestionario de seguridad, biblioteca (con una respuesta vencida) y ficha técnica (`sample_data/`)
- [x] 6. OCR administrado para pliegos escaneados (`infra/terraform/*/ocr.tf`)
- [x] 7. Infraestructura en Terraform para AWS, Google Cloud y Azure, CDK y Bicep, con permisos por grupo de Entra ID
- [x] 8. Pruebas unitarias, golden set y controles de coherencia en CI

## Adaptación a su organización

Estas tareas preparan cambios en el repositorio. Desplegar, cargar secretos y correr `make eval-live` lo hace una persona siguiendo el README.

- [ ] 1. Reemplazar los datos de ejemplo por el formato de sus fuentes
  - Ajuste `sample_data/` y los adaptadores de `src/rfp_agent/` sin quitar las validaciones; actualice las pruebas que dependan del formato.

- [ ] 2. Revisar los prompts con su terminología y políticas
  - Edite `prompts/*.md`; conserve las reglas sobre contenido no confiable, citas y lo que el modelo no decide.

- [ ] 3. Construir el golden set real
  - Parta de `evals/golden_set.sample.jsonl` y cree `evals/golden_set.jsonl` con casos revisados por el área; si contiene datos reales o personales, no lo suba al repositorio.

- [ ] 4. Preparar las variables de su nube
  - Copie `infra/terraform/<nube>/terraform.tfvars.example` a `terraform.tfvars` y complete ambiente, región, modelo y grupos de Entra ID.

- [ ] 5. Validar antes de entregar
  - Corra `make test`, `python evals/run_eval.py`, `python ../../tools/check_case.py .` y `ruff check .`; si tocó infraestructura, `terraform validate`, checkov, `make cdk-synth` y `make bicep-build`.

<!-- FIN del bloque generado: agregue debajo sus requisitos, decisiones o tareas -->
