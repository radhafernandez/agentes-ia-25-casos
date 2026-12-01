# Tareas: Caso 15: Patient Reports

<!-- GENERADO por tools/kiro_specs.py: no edite dentro de este bloque; regenere con python tools/kiro_specs.py -->

## Implementado

- [x] 1. Clientes FHIR: local, AWS HealthLake (SigV4), Cloud Healthcare API, Azure Health Data Services; búsquedas siempre por paciente (`src/report_agent/fhir.py`)
- [x] 2. Evidencia clínica canónica desde FHIR y alertas de calidad de datos (`src/report_agent/context.py`)
- [x] 3. Verificador clínico y legibilidad (`src/report_agent/verify.py`)
- [x] 4. Plantillas por tipo de reporte, reactividad cruzada, frases prohibidas, umbral de lectura, aviso al paciente (`src/report_agent/rules.yaml`)
- [x] 5. Redacción del borrador y extracción de laboratorios (`src/report_agent/pipeline.py`)
- [x] 6. Acciones `generate_report`, `previsit_batch`, `ingest_labs` (firmar y confirmar laboratorios quedan fuera del agente) (`src/report_agent/app.py`)
- [x] 7. Revisar, firmar o rechazar reportes y confirmar laboratorios con la identidad del médico (`scripts/clinician.py`)
- [x] 8. Formato del mapa identidad de la nube -> Practitioner (en la nube lo carga el administrador clínico) (`sample_data/config/profesionales.json`)
- [x] 9. Rol clínico: `reports/`, lectura del mapa y escritura en FHIR (`infra/terraform/*/clinician.tf`)
- [x] 10. `report`, `report_patient`, `labs`, `chat` (`prompts/`)
- [x] 11. Tres pacientes sintéticos (ficticios) que ejercitan cada regla, generados con `scripts/generate_fhir.py` (`sample_data/reports/fhir/bundles/`)
- [x] 12. Informe de laboratorio externo ficticio (con una instrucción maliciosa incrustada) (`sample_data/reports/inbox/labs/`)
- [x] 13. Carga los bundles en el almacén FHIR de la nube (`scripts/load_fhir.py`)
- [x] 14. HealthLake (awscc), Cloud Healthcare API con CMEK, Azure Health Data Services; OCR; lote nocturno (`infra/terraform/*/`)
- [x] 15. Infraestructura en Terraform para AWS, Google Cloud y Azure, CDK y Bicep, con permisos por grupo de Entra ID
- [x] 16. Pruebas unitarias, golden set y controles de coherencia en CI

## Adaptación a su organización

Estas tareas preparan cambios en el repositorio. Desplegar, cargar secretos y correr `make eval-live` lo hace una persona siguiendo el README.

- [ ] 1. Reemplazar los datos de ejemplo por el formato de sus fuentes
  - Ajuste `sample_data/` y los adaptadores de `src/report_agent/` sin quitar las validaciones; actualice las pruebas que dependan del formato.

- [ ] 2. Revisar los prompts con su terminología y políticas
  - Edite `prompts/*.md`; conserve las reglas sobre contenido no confiable, citas y lo que el modelo no decide.

- [ ] 3. Construir el golden set real
  - Parta de `evals/golden_set.sample.jsonl` y cree `evals/golden_set.jsonl` con casos revisados por el área; si contiene datos reales o personales, no lo suba al repositorio.

- [ ] 4. Preparar las variables de su nube
  - Copie `infra/terraform/<nube>/terraform.tfvars.example` a `terraform.tfvars` y complete ambiente, región, modelo y grupos de Entra ID.

- [ ] 5. Validar antes de entregar
  - Corra `make test`, `python evals/run_eval.py`, `python ../../tools/check_case.py .` y `ruff check .`; si tocó infraestructura, `terraform validate`, checkov, `make cdk-synth` y `make bicep-build`.

<!-- FIN del bloque generado: agregue debajo sus requisitos, decisiones o tareas -->
