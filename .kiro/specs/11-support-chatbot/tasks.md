# Tareas: Caso 11: Customer Support Chatbot

<!-- GENERADO por tools/kiro_specs.py: no edite dentro de este bloque; regenere con python tools/kiro_specs.py -->

## Implementado

- [x] 1. Ruteo, respuestas del centro de ayuda, plantillas de cuenta, reglas de traspaso, resumen para el agente (`src/support_agent/bot.py`)
- [x] 2. Contrato del backend (pedidos y casos) con implementación HTTP y de demostración (`src/support_agent/backend.py`)
- [x] 3. Sesiones, traspasos, CSAT, reporte; contrato para runtimes y evaluación (`src/support_agent/app.py`)
- [x] 4. Gateway HTTP (Lambda y Flask), verificación de JWT, CORS (`src/support_agent/serve.py`)
- [x] 5. Widget de chat accesible, sin dependencias, con calificación CSAT (`src/support_agent/widget.html`)
- [x] 6. Reporte diario en Excel (`src/support_agent/render.py`)
- [x] 7. `route`, `answer`, `handoff`, `case`, `chat` (`prompts/`)
- [x] 8. Centro de ayuda de una tienda ficticia y pedidos y casos de dos clientes de demostración (`sample_data/`)
- [x] 9. Gateway, secretos, identidad y reporte diario (`infra/terraform/*/gateway.tf`, `jobs.tf`)
- [x] 10. Infraestructura en Terraform para AWS, Google Cloud y Azure, CDK y Bicep, con permisos por grupo de Entra ID
- [x] 11. Pruebas unitarias, golden set y controles de coherencia en CI

## Adaptación a su organización

Estas tareas preparan cambios en el repositorio. Desplegar, cargar secretos y correr `make eval-live` lo hace una persona siguiendo el README.

- [ ] 1. Reemplazar los datos de ejemplo por el formato de sus fuentes
  - Ajuste `sample_data/` y los adaptadores de `src/support_agent/` sin quitar las validaciones; actualice las pruebas que dependan del formato.

- [ ] 2. Revisar los prompts con su terminología y políticas
  - Edite `prompts/*.md`; conserve las reglas sobre contenido no confiable, citas y lo que el modelo no decide.

- [ ] 3. Construir el golden set real
  - Parta de `evals/golden_set.sample.jsonl` y cree `evals/golden_set.jsonl` con casos revisados por el área; si contiene datos reales o personales, no lo suba al repositorio.

- [ ] 4. Preparar las variables de su nube
  - Copie `infra/terraform/<nube>/terraform.tfvars.example` a `terraform.tfvars` y complete ambiente, región, modelo y grupos de Entra ID.

- [ ] 5. Validar antes de entregar
  - Corra `make test`, `python evals/run_eval.py`, `python ../../tools/check_case.py .` y `ruff check .`; si tocó infraestructura, `terraform validate`, checkov, `make cdk-synth` y `make bicep-build`.

<!-- FIN del bloque generado: agregue debajo sus requisitos, decisiones o tareas -->
