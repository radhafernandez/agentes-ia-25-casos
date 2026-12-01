# Tareas: Caso 6: Spreadsheet AI Assistant

<!-- GENERADO por tools/kiro_specs.py: no edite dentro de este bloque; regenere con python tools/kiro_specs.py -->

## Implementado

- [x] 1. Perfil, pasos del plan, gráfico, respuesta y fórmula (`src/sheets_agent/schemas.py`)
- [x] 2. Lectura (xlsx/csv), perfil con detección de problemas, evaluador restringido y ejecutor de planes (`src/sheets_agent/engine.py`)
- [x] 3. `analyze` (plan, ejecución, respuesta verificada) y `formula` (validación y escritura con relleno hacia abajo) (`src/sheets_agent/pipeline.py`)
- [x] 4. Libro de salida con hoja de resultado, gráfico (barras, líneas, pastel) y hoja de pasos (`src/sheets_agent/render.py`)
- [x] 5. Acciones `profile`, `analyze`, `formula` y herramientas del chat (`src/sheets_agent/app.py`)
- [x] 6. `plan`, `answer`, `formula`, `chat` (`prompts/`)
- [x] 7. `ventas_2025.xlsx` (con costos como texto, espacios y duplicados a propósito), `gastos_2025.csv` y el script que los genera (`sample_data/`)
- [x] 8. Infraestructura en Terraform para AWS, Google Cloud y Azure, CDK y Bicep, con permisos por grupo de Entra ID
- [x] 9. Pruebas unitarias, golden set y controles de coherencia en CI

## Adaptación a su organización

Estas tareas preparan cambios en el repositorio. Desplegar, cargar secretos y correr `make eval-live` lo hace una persona siguiendo el README.

- [ ] 1. Reemplazar los datos de ejemplo por el formato de sus fuentes
  - Ajuste `sample_data/` y los adaptadores de `src/sheets_agent/` sin quitar las validaciones; actualice las pruebas que dependan del formato.

- [ ] 2. Revisar los prompts con su terminología y políticas
  - Edite `prompts/*.md`; conserve las reglas sobre contenido no confiable, citas y lo que el modelo no decide.

- [ ] 3. Construir el golden set real
  - Parta de `evals/golden_set.sample.jsonl` y cree `evals/golden_set.jsonl` con casos revisados por el área; si contiene datos reales o personales, no lo suba al repositorio.

- [ ] 4. Preparar las variables de su nube
  - Copie `infra/terraform/<nube>/terraform.tfvars.example` a `terraform.tfvars` y complete ambiente, región, modelo y grupos de Entra ID.

- [ ] 5. Validar antes de entregar
  - Corra `make test`, `python evals/run_eval.py`, `python ../../tools/check_case.py .` y `ruff check .`; si tocó infraestructura, `terraform validate`, checkov, `make cdk-synth` y `make bicep-build`.

<!-- FIN del bloque generado: agregue debajo sus requisitos, decisiones o tareas -->
