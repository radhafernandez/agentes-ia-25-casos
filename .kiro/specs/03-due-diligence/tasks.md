# Tareas: Caso 3: Due Diligence Assistant

<!-- GENERADO por tools/kiro_specs.py: no edite dentro de este bloque; regenere con python tools/kiro_specs.py -->

## Implementado

- [x] 1. Reglas del despacho (cambio de control, exclusividad, responsabilidad, vencimientos, cesión, litigios) y umbral de materialidad (`playbook.yaml`)
- [x] 2. Tipos de documento, términos de contrato y litigio con cita por campo, hallazgos, resultado KYC (`src/dd_agent/schemas.py`)
- [x] 3. Motor del playbook (operadores `is_true`, `missing`, `lt`, `contains`, etc.; campos sintéticos `_material` y `_months_to_expiry`) (`src/dd_agent/rules.py`)
- [x] 4. Clasificación, extracción por tipo, verificación de citas, playbook, reporte; paralelo y con caché idempotente (`src/dd_agent/pipeline.py`)
- [x] 5. Normalización de razones sociales, coincidencia difusa, calificación de riesgo (`src/dd_agent/kyc.py`)
- [x] 6. Issue list (estado con lista desplegable, filtros, colores por severidad), reporte Word (`src/dd_agent/render.py`)
- [x] 7. Herramientas del agente, acciones `run_due_diligence` y `kyc_screen`, OCR administrado (`src/dd_agent/app.py`)
- [x] 8. `classify`, `extract_contract`, `extract_litigation`, `report`, `chat` (`prompts/`)
- [x] 9. Data room ficticio `demo-logistica` (4 documentos, uno con inyección de instrucciones) y listas de sanciones de demostración (`sample_data/`)
- [x] 10. Golden set y `run_eval.py` (replay y live) (`evals/`)
- [x] 11. Base común + runtime del agente + OCR (Textract, Document AI con CMEK, Document Intelligence) (`infra/terraform/{aws,gcp,azure}`)
- [x] 12. Alternativas nativas de AWS y Azure (`infra/cdk`, `infra/bicep`)
- [x] 13. Infraestructura en Terraform para AWS, Google Cloud y Azure, CDK y Bicep, con permisos por grupo de Entra ID
- [x] 14. Pruebas unitarias, golden set y controles de coherencia en CI

## Adaptación a su organización

Estas tareas preparan cambios en el repositorio. Desplegar, cargar secretos y correr `make eval-live` lo hace una persona siguiendo el README.

- [ ] 1. Reemplazar los datos de ejemplo por el formato de sus fuentes
  - Ajuste `sample_data/` y los adaptadores de `src/dd_agent/` sin quitar las validaciones; actualice las pruebas que dependan del formato.

- [ ] 2. Revisar los prompts con su terminología y políticas
  - Edite `prompts/*.md`; conserve las reglas sobre contenido no confiable, citas y lo que el modelo no decide.

- [ ] 3. Construir el golden set real
  - Parta de `evals/golden_set.sample.jsonl` y cree `evals/golden_set.jsonl` con casos revisados por el área; si contiene datos reales o personales, no lo suba al repositorio.

- [ ] 4. Preparar las variables de su nube
  - Copie `infra/terraform/<nube>/terraform.tfvars.example` a `terraform.tfvars` y complete ambiente, región, modelo y grupos de Entra ID.

- [ ] 5. Validar antes de entregar
  - Corra `make test`, `python evals/run_eval.py`, `python ../../tools/check_case.py .` y `ruff check .`; si tocó infraestructura, `terraform validate`, checkov, `make cdk-synth` y `make bicep-build`.

<!-- FIN del bloque generado: agregue debajo sus requisitos, decisiones o tareas -->
