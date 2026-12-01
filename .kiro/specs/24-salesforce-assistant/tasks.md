# Tareas: Caso 24: Salesforce Assistant

<!-- GENERADO por tools/kiro_specs.py: no edite dentro de este bloque; regenere con python tools/kiro_specs.py -->

## Implementado

- [x] 1. `compile_soql` (consultas validadas y escapadas), cliente REST (paginación, conflicto, límites de API) y org en memoria con compartición por jerarquía (`src/sf_agent/salesforce.py`)
- [x] 2. PKCE, autorización, intercambio, renovación, revocación, client credentials e identidad desde la respuesta de token (`src/sf_agent/oauth.py`)
- [x] 3. Bóveda de refresh tokens: KMS (AWS), Cloud KMS (Google Cloud), sobre con llave RSA de Key Vault (Azure) y Fernet (local) (`src/sf_agent/vault.py`)
- [x] 4. Validación de cambios contra la metodología y reglas de higiene (`src/sf_agent/methodology.py`)
- [x] 5. `brief`, `post_call`, `confirm`, `reject`, `ask` (gateway, con el token de cada persona); `hygiene` y `report` (runtime) (`src/sf_agent/app.py`)
- [x] 6. Tarjetas adaptativas para Teams y Outlook (`src/sf_agent/cards.py`)
- [x] 7. Gateway: Lambda, Cloud Run o Container Apps (`src/sf_agent/serve.py`)
- [x] 8. Contrato del gateway para el conector de Copilot Studio o Power Platform (`integrations/openapi.yaml`)
- [x] 9. Configuración de Salesforce: campos, External Client Apps, usuario de integración, historial y MCP (`salesforce/README.md`)
- [x] 10. Ciclo completo en local (`scripts/local_cycle.py`)
- [x] 11. Org ficticia (8 cuentas, 9 oportunidades, jerarquía de gerentes), notas de llamada y `sales.yaml` (`scripts/make_samples.py`)
- [x] 12. `brief`, `post_call`, `query`, `answer`, `chat` (`prompts/`)
- [x] 13. Golden set de campos propuestos, consultas, permisos e higiene (`evals/`)
- [x] 14. Agente, `sales.tf` (llave de la bóveda, secretos, tareas), `gateway.tf` y `access.tf` (`infra/terraform/{aws,gcp,azure}`)
- [x] 15. Alternativas equivalentes para AWS y Azure (`infra/cdk`, `infra/bicep`)
- [x] 16. Infraestructura en Terraform para AWS, Google Cloud y Azure, CDK y Bicep, con permisos por grupo de Entra ID
- [x] 17. Pruebas unitarias, golden set y controles de coherencia en CI

## Adaptación a su organización

Estas tareas preparan cambios en el repositorio. Desplegar, cargar secretos y correr `make eval-live` lo hace una persona siguiendo el README.

- [ ] 1. Reemplazar los datos de ejemplo por el formato de sus fuentes
  - Ajuste `sample_data/` y los adaptadores de `src/sf_agent/` sin quitar las validaciones; actualice las pruebas que dependan del formato.

- [ ] 2. Revisar los prompts con su terminología y políticas
  - Edite `prompts/*.md`; conserve las reglas sobre contenido no confiable, citas y lo que el modelo no decide.

- [ ] 3. Construir el golden set real
  - Parta de `evals/golden_set.sample.jsonl` y cree `evals/golden_set.jsonl` con casos revisados por el área; si contiene datos reales o personales, no lo suba al repositorio.

- [ ] 4. Preparar las variables de su nube
  - Copie `infra/terraform/<nube>/terraform.tfvars.example` a `terraform.tfvars` y complete ambiente, región, modelo y grupos de Entra ID.

- [ ] 5. Validar antes de entregar
  - Corra `make test`, `python evals/run_eval.py`, `python ../../tools/check_case.py .` y `ruff check .`; si tocó infraestructura, `terraform validate`, checkov, `make cdk-synth` y `make bicep-build`.

<!-- FIN del bloque generado: agregue debajo sus requisitos, decisiones o tareas -->
