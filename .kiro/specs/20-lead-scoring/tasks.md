# Tareas: Caso 20: Lead Scoring Agent

<!-- GENERADO por tools/kiro_specs.py: no edite dentro de este bloque; regenere con python tools/kiro_specs.py -->

## Implementado

- [x] 1. Variables del modelo (sin país ni región: se reservan para auditar) (`src/lead_agent/features.py`)
- [x] 2. Entrenamiento, validación temporal, compuerta, auditoría por segmento, puntuación, explicación exacta, deriva (`src/lead_agent/model.py`)
- [x] 3. Señales del texto con cita verificada; inyección: se descarta el texto (`src/lead_agent/signals.py`)
- [x] 4. Firmografía por dominio (local o proveedor HTTP), con consentimiento y caché de 90 días (`src/lead_agent/enrich.py`)
- [x] 5. Asignación por vertical, territorio, carga y decil; grupo de control (`src/lead_agent/routing.py`)
- [x] 6. Explicación y primer mensaje verificados (`src/lead_agent/narrate.py`)
- [x] 7. Conectores local, HubSpot, Salesforce y Dynamics 365 (Dataverse) (`src/lead_agent/crm.py`)
- [x] 8. Acciones `score_lead`, `score_pending`, `train`, `record_outcome`, `monitor`, `forget_lead` (`src/lead_agent/app.py`)
- [x] 9. Publicación de un candidato por el dueño del modelo, con su identidad de la nube (`scripts/promote_model.py`)
- [x] 10. `signals`, `narrate`, `chat` (`prompts/`)
- [x] 11. 4.200 leads históricos sintéticos (24 meses), 6 leads nuevos, firmografía, `routing.yaml`, `crm.yaml` (`sample_data/leads/`)
- [x] 12. Agente, `leads.tf` (secretos, variables, tareas), `access.tf` (grupos de Entra ID) (`infra/terraform/{aws,gcp,azure}`)
- [x] 13. Alternativas nativas de AWS y Azure, con tareas (`infra/cdk`, `infra/bicep`)
- [x] 14. Infraestructura en Terraform para AWS, Google Cloud y Azure, CDK y Bicep, con permisos por grupo de Entra ID
- [x] 15. Pruebas unitarias, golden set y controles de coherencia en CI

## Adaptación a su organización

Estas tareas preparan cambios en el repositorio. Desplegar, cargar secretos y correr `make eval-live` lo hace una persona siguiendo el README.

- [ ] 1. Reemplazar los datos de ejemplo por el formato de sus fuentes
  - Ajuste `sample_data/` y los adaptadores de `src/lead_agent/` sin quitar las validaciones; actualice las pruebas que dependan del formato.

- [ ] 2. Revisar los prompts con su terminología y políticas
  - Edite `prompts/*.md`; conserve las reglas sobre contenido no confiable, citas y lo que el modelo no decide.

- [ ] 3. Construir el golden set real
  - Parta de `evals/golden_set.sample.jsonl` y cree `evals/golden_set.jsonl` con casos revisados por el área; si contiene datos reales o personales, no lo suba al repositorio.

- [ ] 4. Preparar las variables de su nube
  - Copie `infra/terraform/<nube>/terraform.tfvars.example` a `terraform.tfvars` y complete ambiente, región, modelo y grupos de Entra ID.

- [ ] 5. Validar antes de entregar
  - Corra `make test`, `python evals/run_eval.py`, `python ../../tools/check_case.py .` y `ruff check .`; si tocó infraestructura, `terraform validate`, checkov, `make cdk-synth` y `make bicep-build`.

<!-- FIN del bloque generado: agregue debajo sus requisitos, decisiones o tareas -->
