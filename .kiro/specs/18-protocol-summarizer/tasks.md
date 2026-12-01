# Tareas: Caso 18: Protocol Summarizer

<!-- GENERADO por tools/kiro_specs.py: no edite dentro de este bloque; regenere con python tools/kiro_specs.py -->

## Implementado

- [x] 1. Extracción y verificación (citas, calendario, reglas de precalificación) (`src/protocol_agent/extract.py`)
- [x] 2. Diferencial entre versiones y explicación verificada del impacto (`src/protocol_agent/diff.py`)
- [x] 3. Preguntas con BM25 sobre el protocolo vigente y citas verificadas (`src/protocol_agent/qa.py`)
- [x] 4. Evaluación determinista de criterios contra FHIR (`src/protocol_agent/prescreen.py`)
- [x] 5. Sinopsis, checklist, calendario con calculadora, cambios, precalificación (`src/protocol_agent/render.py`)
- [x] 6. Acciones `process_version`, `check_new_versions`, `ask`, `prescreen` (`src/protocol_agent/app.py`)
- [x] 7. `extract`, `amendment`, `qa`, `chat` (`prompts/`)
- [x] 8. Protocolo ficticio CARDIO-DR-201 (versión 1.0 y Enmienda 1), `study.yaml` y 5 pacientes sintéticos (`sample_data/protocols/`)
- [x] 9. Infraestructura en Terraform para AWS, Google Cloud y Azure, CDK y Bicep, con permisos por grupo de Entra ID
- [x] 10. Pruebas unitarias, golden set y controles de coherencia en CI

## Adaptación a su organización

Estas tareas preparan cambios en el repositorio. Desplegar, cargar secretos y correr `make eval-live` lo hace una persona siguiendo el README.

- [ ] 1. Reemplazar los datos de ejemplo por el formato de sus fuentes
  - Ajuste `sample_data/` y los adaptadores de `src/protocol_agent/` sin quitar las validaciones; actualice las pruebas que dependan del formato.

- [ ] 2. Revisar los prompts con su terminología y políticas
  - Edite `prompts/*.md`; conserve las reglas sobre contenido no confiable, citas y lo que el modelo no decide.

- [ ] 3. Construir el golden set real
  - Parta de `evals/golden_set.sample.jsonl` y cree `evals/golden_set.jsonl` con casos revisados por el área; si contiene datos reales o personales, no lo suba al repositorio.

- [ ] 4. Preparar las variables de su nube
  - Copie `infra/terraform/<nube>/terraform.tfvars.example` a `terraform.tfvars` y complete ambiente, región, modelo y grupos de Entra ID.

- [ ] 5. Validar antes de entregar
  - Corra `make test`, `python evals/run_eval.py`, `python ../../tools/check_case.py .` y `ruff check .`; si tocó infraestructura, `terraform validate`, checkov, `make cdk-synth` y `make bicep-build`.

<!-- FIN del bloque generado: agregue debajo sus requisitos, decisiones o tareas -->
