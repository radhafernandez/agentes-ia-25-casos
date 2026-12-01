# Tareas: Caso 16: Call Center QA Agent

<!-- GENERADO por tools/kiro_specs.py: no edite dentro de este bloque; regenere con python tools/kiro_specs.py -->

## Implementado

- [x] 1. Inicio de trabajos de transcripción por nube y normalizadores de cada formato de salida (`src/qa_agent/transcripts.py`)
- [x] 2. Redacción y detección de datos sensibles (`src/qa_agent/redact.py`)
- [x] 3. Carga de la ficha, reglas, aplicabilidad por canal y puntaje (`src/qa_agent/scorecard.py`)
- [x] 4. Evaluación con verificación de citas, ventanas, hablante y confianza (`src/qa_agent/evaluate.py`)
- [x] 5. Coaching semanal verificado con respaldo determinista (`src/qa_agent/coaching.py`)
- [x] 6. Concordancia y kappa por criterio (`src/qa_agent/calibration.py`)
- [x] 7. Acciones `nightly`, `ingest`, `transcribe`, `evaluate`, `weekly_report`, `calibrate` (`src/qa_agent/app.py`)
- [x] 8. `evaluate`, `coaching`, `chat` (`prompts/`)
- [x] 9. Ficha de una ARS ficticia, 3 llamadas (en el formato de salida de cada nube) y 2 chats, etiquetas de QA humano (`sample_data/qa/`)
- [x] 10. Generador de las interacciones de ejemplo (`scripts/make_samples.py`)
- [x] 11. Infraestructura en Terraform para AWS, Google Cloud y Azure, CDK y Bicep, con permisos por grupo de Entra ID
- [x] 12. Pruebas unitarias, golden set y controles de coherencia en CI

## Adaptación a su organización

Estas tareas preparan cambios en el repositorio. Desplegar, cargar secretos y correr `make eval-live` lo hace una persona siguiendo el README.

- [ ] 1. Reemplazar los datos de ejemplo por el formato de sus fuentes
  - Ajuste `sample_data/` y los adaptadores de `src/qa_agent/` sin quitar las validaciones; actualice las pruebas que dependan del formato.

- [ ] 2. Revisar los prompts con su terminología y políticas
  - Edite `prompts/*.md`; conserve las reglas sobre contenido no confiable, citas y lo que el modelo no decide.

- [ ] 3. Construir el golden set real
  - Parta de `evals/golden_set.sample.jsonl` y cree `evals/golden_set.jsonl` con casos revisados por el área; si contiene datos reales o personales, no lo suba al repositorio.

- [ ] 4. Preparar las variables de su nube
  - Copie `infra/terraform/<nube>/terraform.tfvars.example` a `terraform.tfvars` y complete ambiente, región, modelo y grupos de Entra ID.

- [ ] 5. Validar antes de entregar
  - Corra `make test`, `python evals/run_eval.py`, `python ../../tools/check_case.py .` y `ruff check .`; si tocó infraestructura, `terraform validate`, checkov, `make cdk-synth` y `make bicep-build`.

<!-- FIN del bloque generado: agregue debajo sus requisitos, decisiones o tareas -->
