# Tareas: Caso 1: Investment Memo Generator

<!-- GENERADO por tools/kiro_specs.py: no edite dentro de este bloque; regenere con python tools/kiro_specs.py -->

## Implementado

- [x] 1. Esquemas Pydantic (estados financieros, riesgos, mercado, memo) (`src/memo_agent/schemas.py`)
- [x] 2. Cálculos deterministas: crecimiento, márgenes, conversión de caja, apalancamiento (`src/memo_agent/metrics.py`)
- [x] 3. Flujo: extracción, métricas, riesgos, mercado, redacción, verificación (`src/memo_agent/pipeline.py`)
- [x] 4. Herramientas del agente (búsqueda en data room, métricas, datos de mercado vía MCP) (`src/memo_agent/tools.py`)
- [x] 5. Servicio común: lee el data room del almacenamiento, ejecuta y guarda salidas (`src/memo_agent/service.py`)
- [x] 6. Word con fuentes numeradas y Excel con fórmulas (`src/memo_agent/render.py`)
- [x] 7. `aws_agentcore.py` (Strands), `gcp_agent_engine.py` (ADK), `azure_foundry.py` (Agent Framework) (`src/memo_agent/runtimes/`)
- [x] 8. Prompts listos: extracción, riesgos, mercado, redacción, chat del analista (`prompts/`)
- [x] 9. Golden set de ejemplo y evaluador con umbrales (compuerta de CI) (`evals/`)
- [x] 10. Pruebas unitarias e integración con proveedor falso (sin credenciales) (`tests/`)
- [x] 11. Data room sintético de una empresa ficticia para pruebas (`sample_data/`)
- [x] 12. Terraform por nube (`infra/terraform/{aws,gcp,azure}`)
- [x] 13. Alternativa nativa AWS (CDK Python) (`infra/cdk`)
- [x] 14. Alternativa nativa Azure (Bicep) (`infra/bicep`)
- [x] 15. Registro del hosted agent en Foundry Agent Service (`scripts/register_hosted_agent.py`)
- [x] 16. Imágenes para AgentCore Runtime y hosted agents de Foundry (`Dockerfile.aws`, `Dockerfile.azure`)
- [x] 17. Infraestructura en Terraform para AWS, Google Cloud y Azure, CDK y Bicep, con permisos por grupo de Entra ID
- [x] 18. Pruebas unitarias, golden set y controles de coherencia en CI

## Adaptación a su organización

Estas tareas preparan cambios en el repositorio. Desplegar, cargar secretos y correr `make eval-live` lo hace una persona siguiendo el README.

- [ ] 1. Reemplazar los datos de ejemplo por el formato de sus fuentes
  - Ajuste `sample_data/` y los adaptadores de `src/memo_agent/` sin quitar las validaciones; actualice las pruebas que dependan del formato.

- [ ] 2. Revisar los prompts con su terminología y políticas
  - Edite `prompts/*.md`; conserve las reglas sobre contenido no confiable, citas y lo que el modelo no decide.

- [ ] 3. Construir el golden set real
  - Parta de `evals/golden_set.sample.jsonl` y cree `evals/golden_set.jsonl` con casos revisados por el área; si contiene datos reales o personales, no lo suba al repositorio.

- [ ] 4. Preparar las variables de su nube
  - Copie `infra/terraform/<nube>/terraform.tfvars.example` a `terraform.tfvars` y complete ambiente, región, modelo y grupos de Entra ID.

- [ ] 5. Validar antes de entregar
  - Corra `make test`, `python evals/run_eval.py`, `python ../../tools/check_case.py .` y `ruff check .`; si tocó infraestructura, `terraform validate`, checkov, `make cdk-synth` y `make bicep-build`.

<!-- FIN del bloque generado: agregue debajo sus requisitos, decisiones o tareas -->
