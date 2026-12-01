# Tareas: Caso 8: Staff Training Assistant

<!-- GENERADO por tools/kiro_specs.py: no edite dentro de este bloque; regenere con python tools/kiro_specs.py -->

## Implementado

- [x] 1. `build_course` (esquema, módulos, control de calidad) y `tutor` (`src/training_agent/pipeline.py`)
- [x] 2. Validación de preguntas, Leitner, calificación, certificación, objetivos débiles, xAPI (`src/training_agent/learning.py`)
- [x] 3. Manual para el revisor y reporte de avance con fórmulas (`src/training_agent/render.py`)
- [x] 4. Acciones `build_course`, `start_quiz`, `submit_answers`, `report`; herramientas del chat (`src/training_agent/app.py`)
- [x] 5. Estado y publicación del curso por el dueño del contenido, con su identidad (`agentkit.whoami`) (`scripts/owner.py`)
- [x] 6. Permiso del dueño del contenido: leer y escribir en `training/courses/` (`infra/terraform/*/owner.tf`)
- [x] 7. `outline`, `module`, `tutor`, `chat` (`prompts/`)
- [x] 8. Procedimiento de reclamos de tarjetas y política de seguridad para agentes (ficticios) (`sample_data/`)
- [x] 9. Reporte semanal de avance (`infra/terraform/*/jobs.tf`)
- [x] 10. Infraestructura en Terraform para AWS, Google Cloud y Azure, CDK y Bicep, con permisos por grupo de Entra ID
- [x] 11. Pruebas unitarias, golden set y controles de coherencia en CI

## Adaptación a su organización

Estas tareas preparan cambios en el repositorio. Desplegar, cargar secretos y correr `make eval-live` lo hace una persona siguiendo el README.

- [ ] 1. Reemplazar los datos de ejemplo por el formato de sus fuentes
  - Ajuste `sample_data/` y los adaptadores de `src/training_agent/` sin quitar las validaciones; actualice las pruebas que dependan del formato.

- [ ] 2. Revisar los prompts con su terminología y políticas
  - Edite `prompts/*.md`; conserve las reglas sobre contenido no confiable, citas y lo que el modelo no decide.

- [ ] 3. Construir el golden set real
  - Parta de `evals/golden_set.sample.jsonl` y cree `evals/golden_set.jsonl` con casos revisados por el área; si contiene datos reales o personales, no lo suba al repositorio.

- [ ] 4. Preparar las variables de su nube
  - Copie `infra/terraform/<nube>/terraform.tfvars.example` a `terraform.tfvars` y complete ambiente, región, modelo y grupos de Entra ID.

- [ ] 5. Validar antes de entregar
  - Corra `make test`, `python evals/run_eval.py`, `python ../../tools/check_case.py .` y `ruff check .`; si tocó infraestructura, `terraform validate`, checkov, `make cdk-synth` y `make bicep-build`.

<!-- FIN del bloque generado: agregue debajo sus requisitos, decisiones o tareas -->
