# Tareas: Caso 5: Competitive Analysis Assistant

<!-- GENERADO por tools/kiro_specs.py: no edite dentro de este bloque; regenere con python tools/kiro_specs.py -->

## Implementado

- [x] 1. Lista de competidores, descarga con robots.txt y espaciado por dominio, instantáneas, líneas cambiadas, RSS/Atom con `defusedxml` (`src/competitive_agent/watch.py`)
- [x] 2. `scan` (cambios, señales, precios, variaciones, impacto) y `digest` (verificación de afirmaciones) (`src/competitive_agent/pipeline.py`)
- [x] 3. Digest Word y Excel (señales, precios con fórmula de variación, benchmark) (`src/competitive_agent/render.py`)
- [x] 4. Acciones `scan`, `digest`, `benchmark` y herramientas del chat (`src/competitive_agent/app.py`)
- [x] 5. `extract_page`, `digest`, `chat` (`prompts/`)
- [x] 6. Dos competidores ficticios con dos versiones de sus páginas y RSS, posicionamiento propio y espejo EDGAR para el benchmark (`sample_data/`)
- [x] 7. Revisión diaria y digest semanal (módulos `aws-agent-schedule`, `gcp-agent-schedule`, `azure-agent-job`) (`infra/terraform/*/jobs.tf`)
- [x] 8. Infraestructura en Terraform para AWS, Google Cloud y Azure, CDK y Bicep, con permisos por grupo de Entra ID
- [x] 9. Pruebas unitarias, golden set y controles de coherencia en CI

## Adaptación a su organización

Estas tareas preparan cambios en el repositorio. Desplegar, cargar secretos y correr `make eval-live` lo hace una persona siguiendo el README.

- [ ] 1. Reemplazar los datos de ejemplo por el formato de sus fuentes
  - Ajuste `sample_data/` y los adaptadores de `src/competitive_agent/` sin quitar las validaciones; actualice las pruebas que dependan del formato.

- [ ] 2. Revisar los prompts con su terminología y políticas
  - Edite `prompts/*.md`; conserve las reglas sobre contenido no confiable, citas y lo que el modelo no decide.

- [ ] 3. Construir el golden set real
  - Parta de `evals/golden_set.sample.jsonl` y cree `evals/golden_set.jsonl` con casos revisados por el área; si contiene datos reales o personales, no lo suba al repositorio.

- [ ] 4. Preparar las variables de su nube
  - Copie `infra/terraform/<nube>/terraform.tfvars.example` a `terraform.tfvars` y complete ambiente, región, modelo y grupos de Entra ID.

- [ ] 5. Validar antes de entregar
  - Corra `make test`, `python evals/run_eval.py`, `python ../../tools/check_case.py .` y `ruff check .`; si tocó infraestructura, `terraform validate`, checkov, `make cdk-synth` y `make bicep-build`.

<!-- FIN del bloque generado: agregue debajo sus requisitos, decisiones o tareas -->
