# Tareas: Caso 10: AI Slackbot

<!-- GENERADO por tools/kiro_specs.py: no edite dentro de este bloque; regenere con python tools/kiro_specs.py -->

## Implementado

- [x] 1. Intención, respuesta con fuentes verificadas, resumen de hilos, tickets, bloques de Slack (`src/slackbot_agent/core.py`)
- [x] 2. Orquestación, configuración, auditoría y contrato para runtimes y evaluación (`src/slackbot_agent/app.py`)
- [x] 3. App de Bolt: menciones, mensajes directos, comando, atajo, descarga de hilos (`src/slackbot_agent/slack_app.py`)
- [x] 4. Entradas HTTP: `lambda_handler` y aplicación Flask para gunicorn (`src/slackbot_agent/serve.py`)
- [x] 5. Manifiesto de la app de Slack (permisos, eventos, comando y atajo) (`slack-manifest.yaml`)
- [x] 6. Imágenes del gateway (Lambda ARM64; Cloud Run y Container Apps) (`Dockerfile.gateway-lambda`, `Dockerfile.gateway`)
- [x] 7. Gateway, secretos e identidad en cada nube (`infra/terraform/*/gateway.tf`)
- [x] 8. `classify`, `answer`, `thread`, `ticket`, `chat` (`prompts/`)
- [x] 9. Tres documentos internos de ejemplo y la configuración (`sample_data/`)
- [x] 10. Infraestructura en Terraform para AWS, Google Cloud y Azure, CDK y Bicep, con permisos por grupo de Entra ID
- [x] 11. Pruebas unitarias, golden set y controles de coherencia en CI

## Adaptación a su organización

Estas tareas preparan cambios en el repositorio. Desplegar, cargar secretos y correr `make eval-live` lo hace una persona siguiendo el README.

- [ ] 1. Reemplazar los datos de ejemplo por el formato de sus fuentes
  - Ajuste `sample_data/` y los adaptadores de `src/slackbot_agent/` sin quitar las validaciones; actualice las pruebas que dependan del formato.

- [ ] 2. Revisar los prompts con su terminología y políticas
  - Edite `prompts/*.md`; conserve las reglas sobre contenido no confiable, citas y lo que el modelo no decide.

- [ ] 3. Construir el golden set real
  - Parta de `evals/golden_set.sample.jsonl` y cree `evals/golden_set.jsonl` con casos revisados por el área; si contiene datos reales o personales, no lo suba al repositorio.

- [ ] 4. Preparar las variables de su nube
  - Copie `infra/terraform/<nube>/terraform.tfvars.example` a `terraform.tfvars` y complete ambiente, región, modelo y grupos de Entra ID.

- [ ] 5. Validar antes de entregar
  - Corra `make test`, `python evals/run_eval.py`, `python ../../tools/check_case.py .` y `ruff check .`; si tocó infraestructura, `terraform validate`, checkov, `make cdk-synth` y `make bicep-build`.

<!-- FIN del bloque generado: agregue debajo sus requisitos, decisiones o tareas -->
