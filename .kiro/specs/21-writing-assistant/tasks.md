# Tareas: Caso 21: AI Writing Assistant

<!-- GENERADO por tools/kiro_specs.py: no edite dentro de este bloque; regenere con python tools/kiro_specs.py -->

## Implementado

- [x] 1. Pasajes de fuentes internas (BM25) y ejemplos de voz (`src/writer_agent/research.py`)
- [x] 2. Reglas de estilo y cumplimiento como código; correcciones seguras (`src/writer_agent/style.py`)
- [x] 3. Afirmaciones, fuentes, cifras, revisor independiente y similitud (`src/writer_agent/factcheck.py`)
- [x] 4. Límites por plataforma y control de cifras nuevas (`src/writer_agent/channels.py`)
- [x] 5. Word con comentarios del verificador; lectura del Word editado; HTML para el CMS (`src/writer_agent/render.py`)
- [x] 6. WordPress (API REST con contraseña de aplicación) o exportación local (`src/writer_agent/publish.py`)
- [x] 7. Acciones `create_brief`, `plan`, `draft`, `record_edit`, `check_text`, `adapt`, `report` (`src/writer_agent/app.py`)
- [x] 8. Decisiones del editor con su identidad: `approve-outline`, `approve`, `publish`, `status` (`scripts/editor.py`)
- [x] 9. Evaluación ciega: piezas del asistente mezcladas con piezas humanas (`evals/blind_review.py`)
- [x] 10. `outline`, `draft`, `revise`, `verify`, `channels`, `chat` (`prompts/`)
- [x] 11. Marca ficticia Nube Clara: guía de estilo, 3 piezas de voz, 3 fuentes propias, 1 de terceros y 1 brief (`sample_data/writing/`)
- [x] 12. Agente, `writer.tf` (revisor, WordPress, rol de editor), `access.tf` (grupos de Entra ID) (`infra/terraform/{aws,gcp,azure}`)
- [x] 13. Infraestructura en Terraform para AWS, Google Cloud y Azure, CDK y Bicep, con permisos por grupo de Entra ID
- [x] 14. Pruebas unitarias, golden set y controles de coherencia en CI

## Adaptación a su organización

Estas tareas preparan cambios en el repositorio. Desplegar, cargar secretos y correr `make eval-live` lo hace una persona siguiendo el README.

- [ ] 1. Reemplazar los datos de ejemplo por el formato de sus fuentes
  - Ajuste `sample_data/` y los adaptadores de `src/writer_agent/` sin quitar las validaciones; actualice las pruebas que dependan del formato.

- [ ] 2. Revisar los prompts con su terminología y políticas
  - Edite `prompts/*.md`; conserve las reglas sobre contenido no confiable, citas y lo que el modelo no decide.

- [ ] 3. Construir el golden set real
  - Parta de `evals/golden_set.sample.jsonl` y cree `evals/golden_set.jsonl` con casos revisados por el área; si contiene datos reales o personales, no lo suba al repositorio.

- [ ] 4. Preparar las variables de su nube
  - Copie `infra/terraform/<nube>/terraform.tfvars.example` a `terraform.tfvars` y complete ambiente, región, modelo y grupos de Entra ID.

- [ ] 5. Validar antes de entregar
  - Corra `make test`, `python evals/run_eval.py`, `python ../../tools/check_case.py .` y `ruff check .`; si tocó infraestructura, `terraform validate`, checkov, `make cdk-synth` y `make bicep-build`.

<!-- FIN del bloque generado: agregue debajo sus requisitos, decisiones o tareas -->
