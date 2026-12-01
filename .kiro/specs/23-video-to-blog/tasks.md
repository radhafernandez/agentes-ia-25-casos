# Tareas: Caso 23: Video to Blog Post Generator

<!-- GENERADO por tools/kiro_specs.py: no edite dentro de este bloque; regenere con python tools/kiro_specs.py -->

## Implementado

- [x] 1. Transcribe, Speech-to-Text v2 (Chirp 3) y Azure AI Speech: inicio, recogida y normalización con diarización; vocabulario (`src/video_agent/transcripts.py`)
- [x] 2. ffmpeg (incluido en `imageio-ffmpeg`): duración, audio FLAC de 16 kHz y fotogramas (`src/video_agent/media.py`)
- [x] 3. Etiquetas de diarización a nombres, con evidencia verificada (`src/video_agent/speakers.py`)
- [x] 4. Capítulos con las reglas de YouTube (`src/video_agent/chapters.py`)
- [x] 5. Verificación literal de citas y de atribución (`src/video_agent/quotes.py`)
- [x] 6. Redacción, controles, revisor de fidelidad y reintento (`src/video_agent/article.py`)
- [x] 7. Newsletter, LinkedIn, hilo, carrusel y descripción de YouTube, con sus controles (`src/video_agent/derivatives.py`)
- [x] 8. Markdown, HTML escapado, descripción de YouTube y paquete para invitados (`src/video_agent/render.py`)
- [x] 9. Acciones `process`, `status`, `report`; funciones del editor fuera de `ACTIONS` (`src/video_agent/app.py`)
- [x] 10. Decisiones del editor: `pending`, `review`, `guest`, `redo`, `approve`, `publish`, `withdraw` (`scripts/editor.py`)
- [x] 11. Ciclo completo en local (`scripts/local_cycle.py`)
- [x] 12. `speakers`, `chapters`, `article`, `verify`, `derivatives`, `chat` (`prompts/`)
- [x] 13. Episodio ficticio de 7 minutos con tres hablantes: metadatos, salidas de transcripción de las tres nubes y configuración editorial (`sample_data/video/`)
- [x] 14. Golden set de citas, hablantes y artículo (`evals/`)
- [x] 15. Agente, `video.tf` (transcripción, tareas, WordPress, rol de editor) y `access.tf` (grupos de Entra ID) (`infra/terraform/{aws,gcp,azure}`)
- [x] 16. Alternativas equivalentes para AWS y Azure (`infra/cdk`, `infra/bicep`)
- [x] 17. Infraestructura en Terraform para AWS, Google Cloud y Azure, CDK y Bicep, con permisos por grupo de Entra ID
- [x] 18. Pruebas unitarias, golden set y controles de coherencia en CI

## Adaptación a su organización

Estas tareas preparan cambios en el repositorio. Desplegar, cargar secretos y correr `make eval-live` lo hace una persona siguiendo el README.

- [ ] 1. Reemplazar los datos de ejemplo por el formato de sus fuentes
  - Ajuste `sample_data/` y los adaptadores de `src/video_agent/` sin quitar las validaciones; actualice las pruebas que dependan del formato.

- [ ] 2. Revisar los prompts con su terminología y políticas
  - Edite `prompts/*.md`; conserve las reglas sobre contenido no confiable, citas y lo que el modelo no decide.

- [ ] 3. Construir el golden set real
  - Parta de `evals/golden_set.sample.jsonl` y cree `evals/golden_set.jsonl` con casos revisados por el área; si contiene datos reales o personales, no lo suba al repositorio.

- [ ] 4. Preparar las variables de su nube
  - Copie `infra/terraform/<nube>/terraform.tfvars.example` a `terraform.tfvars` y complete ambiente, región, modelo y grupos de Entra ID.

- [ ] 5. Validar antes de entregar
  - Corra `make test`, `python evals/run_eval.py`, `python ../../tools/check_case.py .` y `ruff check .`; si tocó infraestructura, `terraform validate`, checkov, `make cdk-synth` y `make bicep-build`.

<!-- FIN del bloque generado: agregue debajo sus requisitos, decisiones o tareas -->
