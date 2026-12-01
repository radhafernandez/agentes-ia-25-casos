# Tareas: Caso 9: Infosec Agent

<!-- GENERADO por tools/kiro_specs.py: no edite dentro de este bloque; regenere con python tools/kiro_specs.py -->

## Implementado

- [x] 1. Adaptadores GuardDuty, SCC, Defender y FortiGate (`src/infosec_agent/normalize.py`)
- [x] 2. Correlación, IOC, ATT&CK, puntaje y prioridad de vulnerabilidades (`src/infosec_agent/correlate.py`)
- [x] 3. Lectura de registros (JSONL, arreglos y JSON concatenado de Firehose) y análisis con validación de citas y acciones (`src/infosec_agent/pipeline.py`)
- [x] 4. Acciones `triage`, `vulns`, `refresh_feeds`; lectura de Log Analytics en Azure; herramientas del chat (`src/infosec_agent/app.py`)
- [x] 5. Reporte de incidente (Word) y tablero de triage y vulnerabilidades (Excel) (`src/infosec_agent/render.py`)
- [x] 6. Pendientes, detalle y decisión del líder del SOC (aprobar o rechazar la contención) con su identidad (`scripts/soc_lead.py`)
- [x] 7. Permiso del líder del SOC: leer incidentes y escribir solo la decisión (`infra/terraform/*/soc_lead.tf`)
- [x] 8. `incident`, `chat` (`prompts/`)
- [x] 9. Un día de hallazgos de las cuatro fuentes, inventario, IOC, reglas ATT&CK, tres runbooks, escaneo y fuentes KEV/EPSS (`sample_data/`)
- [x] 10. Canalización de hallazgos nativos de cada nube hacia el almacenamiento del caso (`infra/terraform/*/ingest.tf`)
- [x] 11. Triage cada hora y vulnerabilidades diarias (`infra/terraform/*/jobs.tf`)
- [x] 12. Infraestructura en Terraform para AWS, Google Cloud y Azure, CDK y Bicep, con permisos por grupo de Entra ID
- [x] 13. Pruebas unitarias, golden set y controles de coherencia en CI

## Adaptación a su organización

Estas tareas preparan cambios en el repositorio. Desplegar, cargar secretos y correr `make eval-live` lo hace una persona siguiendo el README.

- [ ] 1. Reemplazar los datos de ejemplo por el formato de sus fuentes
  - Ajuste `sample_data/` y los adaptadores de `src/infosec_agent/` sin quitar las validaciones; actualice las pruebas que dependan del formato.

- [ ] 2. Revisar los prompts con su terminología y políticas
  - Edite `prompts/*.md`; conserve las reglas sobre contenido no confiable, citas y lo que el modelo no decide.

- [ ] 3. Construir el golden set real
  - Parta de `evals/golden_set.sample.jsonl` y cree `evals/golden_set.jsonl` con casos revisados por el área; si contiene datos reales o personales, no lo suba al repositorio.

- [ ] 4. Preparar las variables de su nube
  - Copie `infra/terraform/<nube>/terraform.tfvars.example` a `terraform.tfvars` y complete ambiente, región, modelo y grupos de Entra ID.

- [ ] 5. Validar antes de entregar
  - Corra `make test`, `python evals/run_eval.py`, `python ../../tools/check_case.py .` y `ruff check .`; si tocó infraestructura, `terraform validate`, checkov, `make cdk-synth` y `make bicep-build`.

<!-- FIN del bloque generado: agregue debajo sus requisitos, decisiones o tareas -->
