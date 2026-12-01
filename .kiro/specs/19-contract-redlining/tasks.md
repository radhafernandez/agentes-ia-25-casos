# Tareas: Caso 19: Contract Redlining

<!-- GENERADO por tools/kiro_specs.py: no edite dentro de este bloque; regenere con python tools/kiro_specs.py -->

## Implementado

- [x] 1. Segmentación por cláusulas, mapeo al playbook y controles deterministas (`src/redline_agent/rules.py`)
- [x] 2. Revisión con el modelo, verificación de citas, fusión con reglas, faltantes y escalamiento (`src/redline_agent/analyze.py`)
- [x] 3. Cambios controlados palabra por palabra, comentarios e inserciones en el .docx (`src/redline_agent/redline.py`)
- [x] 4. Resumen de riesgos en Excel (`src/redline_agent/render.py`)
- [x] 5. Acciones `review` y `record_outcome`; herramientas del chat (`src/redline_agent/app.py`)
- [x] 6. Gateway del complemento de Word (Entra ID con `agentkit.auth`, sin secretos) (`src/redline_agent/serve.py`)
- [x] 7. Panel del complemento (HTML, JS, CSS, íconos) servido por el gateway (`src/redline_agent/addin/`)
- [x] 8. Manifiesto del complemento (lo completa `scripts/make_manifest.py`) (`addin/manifest.template.xml`)
- [x] 9. `review` (revisión por cláusula) y `chat` (`prompts/`)
- [x] 10. Playbooks DPA y NDA; dos contratos ficticios de contrapartes (`sample_data/contracts/`)
- [x] 11. Regenera los contratos de ejemplo (`scripts/make_samples.py`)
- [x] 12. Prueba de humo del gateway desplegado (`scripts/smoke_gateway.py`)
- [x] 13. Golden set y evaluador con umbrales (`evals/`)
- [x] 14. Agente + gateway por nube (`gateway.tf`, `redline.tf`) (`infra/terraform/{aws,gcp,azure}`)
- [x] 15. Alternativas nativas de AWS y Azure, con gateway (`infra/cdk`, `infra/bicep`)
- [x] 16. Gateway para Cloud Run y Container Apps, y para Lambda (`Dockerfile.gateway`, `Dockerfile.gateway-lambda`)
- [x] 17. Infraestructura en Terraform para AWS, Google Cloud y Azure, CDK y Bicep, con permisos por grupo de Entra ID
- [x] 18. Pruebas unitarias, golden set y controles de coherencia en CI

## Adaptación a su organización

Estas tareas preparan cambios en el repositorio. Desplegar, cargar secretos y correr `make eval-live` lo hace una persona siguiendo el README.

- [ ] 1. Reemplazar los datos de ejemplo por el formato de sus fuentes
  - Ajuste `sample_data/` y los adaptadores de `src/redline_agent/` sin quitar las validaciones; actualice las pruebas que dependan del formato.

- [ ] 2. Revisar los prompts con su terminología y políticas
  - Edite `prompts/*.md`; conserve las reglas sobre contenido no confiable, citas y lo que el modelo no decide.

- [ ] 3. Construir el golden set real
  - Parta de `evals/golden_set.sample.jsonl` y cree `evals/golden_set.jsonl` con casos revisados por el área; si contiene datos reales o personales, no lo suba al repositorio.

- [ ] 4. Preparar las variables de su nube
  - Copie `infra/terraform/<nube>/terraform.tfvars.example` a `terraform.tfvars` y complete ambiente, región, modelo y grupos de Entra ID.

- [ ] 5. Validar antes de entregar
  - Corra `make test`, `python evals/run_eval.py`, `python ../../tools/check_case.py .` y `ruff check .`; si tocó infraestructura, `terraform validate`, checkov, `make cdk-synth` y `make bicep-build`.

<!-- FIN del bloque generado: agregue debajo sus requisitos, decisiones o tareas -->
