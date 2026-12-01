# Tareas: Caso 17: SOAP Notes Generator

<!-- GENERADO por tools/kiro_specs.py: no edite dentro de este bloque; regenere con python tools/kiro_specs.py -->

## Implementado

- [x] 1. Trabajos de transcripción por nube y normalizadores con diarización (`src/soap_agent/transcripts.py`)
- [x] 2. Antecedentes desde FHIR (alergias, medicación, problemas, resultados) (`src/soap_agent/history.py`, `fhir.py`)
- [x] 3. Verificador clínico (`src/soap_agent/verify.py`)
- [x] 4. Plantillas por especialidad, reactividad cruzada, catálogo CIE-10 de muestra, negaciones, retención (`src/soap_agent/rules.yaml`)
- [x] 5. Acciones `transcribe`, `ingest`, `process`, `generate_note`, `purge_audio`, `report_error` (la firma queda fuera del agente) (`src/soap_agent/app.py`)
- [x] 6. Revisar, firmar o rechazar la nota con la identidad del médico (`scripts/clinician.py`)
- [x] 7. Formato del mapa identidad de la nube -> Practitioner (en la nube lo carga el administrador clínico) (`sample_data/config/profesionales.json`)
- [x] 8. Rol clínico: `soap/`, borrado del audio de la consulta, lectura del mapa y escritura en FHIR (`infra/terraform/*/clinician.tf`)
- [x] 9. `soap`, `chat` (`prompts/`)
- [x] 10. Tres consultas ficticias (Transcribe, Azure y Chirp; la tercera sin consentimiento) y la historia FHIR sintética (`sample_data/soap/`)
- [x] 11. Generador de las consultas de ejemplo (`scripts/make_samples.py`)
- [x] 12. Carga la historia sintética en el almacén FHIR de la nube (`scripts/load_fhir.py`)
- [x] 13. Infraestructura en Terraform para AWS, Google Cloud y Azure, CDK y Bicep, con permisos por grupo de Entra ID
- [x] 14. Pruebas unitarias, golden set y controles de coherencia en CI

## Adaptación a su organización

Estas tareas preparan cambios en el repositorio. Desplegar, cargar secretos y correr `make eval-live` lo hace una persona siguiendo el README.

- [ ] 1. Reemplazar los datos de ejemplo por el formato de sus fuentes
  - Ajuste `sample_data/` y los adaptadores de `src/soap_agent/` sin quitar las validaciones; actualice las pruebas que dependan del formato.

- [ ] 2. Revisar los prompts con su terminología y políticas
  - Edite `prompts/*.md`; conserve las reglas sobre contenido no confiable, citas y lo que el modelo no decide.

- [ ] 3. Construir el golden set real
  - Parta de `evals/golden_set.sample.jsonl` y cree `evals/golden_set.jsonl` con casos revisados por el área; si contiene datos reales o personales, no lo suba al repositorio.

- [ ] 4. Preparar las variables de su nube
  - Copie `infra/terraform/<nube>/terraform.tfvars.example` a `terraform.tfvars` y complete ambiente, región, modelo y grupos de Entra ID.

- [ ] 5. Validar antes de entregar
  - Corra `make test`, `python evals/run_eval.py`, `python ../../tools/check_case.py .` y `ruff check .`; si tocó infraestructura, `terraform validate`, checkov, `make cdk-synth` y `make bicep-build`.

<!-- FIN del bloque generado: agregue debajo sus requisitos, decisiones o tareas -->
