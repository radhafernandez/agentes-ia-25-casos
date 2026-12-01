# Tareas: Caso 25: AI Sales Assistant for Snowflake

<!-- GENERADO por tools/kiro_specs.py: no edite dentro de este bloque; regenere con python tools/kiro_specs.py -->

## Implementado

- [x] 1. SQL en orden (roles, warehouse y monitor, tablas, acceso por fila y enmascaramiento, documentos, Cortex Search, agente, External OAuth, usuario de servicio, monitoreo), `semantica/ventas.yaml` y `README.md` con la configuración de Snowflake y Entra ID (`snowflake/`)
- [x] 2. Despliegue idempotente de los objetos de Snowflake (`--dry-run` para revisar el SQL) (`scripts/deploy_snowflake.py`)
- [x] 3. Cliente REST de Cortex Agents con el token de la persona, sesión de servicio con WIF y una cuenta simulada que emula acceso por fila, enmascaramiento y respuestas del agente (`src/snow_agent/snowflake.py`)
- [x] 4. Lectura de la respuesta (texto, SQL, tablas, citas, gráfico) y verificación de cifras (`src/snow_agent/answers.py`)
- [x] 5. `ask`, `feedback`, compartir con confirmación (gateway); `weekly` y `usage` (runtime); herramientas del agente de BI (`src/snow_agent/app.py`)
- [x] 6. Gateway: Lambda, Cloud Run o Container Apps (`src/snow_agent/serve.py`)
- [x] 7. Tarjetas adaptativas: respuesta con SQL, comentarios y compartir; resumen semanal (`src/snow_agent/cards.py`)
- [x] 8. Contrato del gateway para el conector de Copilot Studio (`integrations/openapi.yaml`)
- [x] 9. Respuestas incorrectas a candidatas a consulta verificada (`scripts/feedback_to_verified.py`)
- [x] 10. Empresa de bebidas ficticia: 5 territorios, 40 clientes, 6 productos, 26 semanas de ventas, cuotas, sell-out, acceso y documentos (`scripts/make_samples.py`)
- [x] 11. Ciclo completo en local (`scripts/local_cycle.py`)
- [x] 12. Exactitud, verificación, acceso por rol y resumen semanal (`evals/`)
- [x] 13. Agente, `snowflake.tf` (secreto de Teams, tareas, salida para WIF), `gateway.tf` y `access.tf` (`infra/terraform/{aws,gcp,azure}`)
- [x] 14. Alternativas equivalentes para AWS y Azure (`infra/cdk`, `infra/bicep`)
- [x] 15. Infraestructura en Terraform para AWS, Google Cloud y Azure, CDK y Bicep, con permisos por grupo de Entra ID
- [x] 16. Pruebas unitarias, golden set y controles de coherencia en CI

## Adaptación a su organización

Estas tareas preparan cambios en el repositorio. Desplegar, cargar secretos y correr `make eval-live` lo hace una persona siguiendo el README.

- [ ] 1. Reemplazar los datos de ejemplo por el formato de sus fuentes
  - Ajuste `sample_data/` y los adaptadores de `src/snow_agent/` sin quitar las validaciones; actualice las pruebas que dependan del formato.

- [ ] 2. Revisar los prompts con su terminología y políticas
  - Edite `prompts/*.md`; conserve las reglas sobre contenido no confiable, citas y lo que el modelo no decide.

- [ ] 3. Construir el golden set real
  - Parta de `evals/golden_set.sample.jsonl` y cree `evals/golden_set.jsonl` con casos revisados por el área; si contiene datos reales o personales, no lo suba al repositorio.

- [ ] 4. Preparar las variables de su nube
  - Copie `infra/terraform/<nube>/terraform.tfvars.example` a `terraform.tfvars` y complete ambiente, región, modelo y grupos de Entra ID.

- [ ] 5. Validar antes de entregar
  - Corra `make test`, `python evals/run_eval.py`, `python ../../tools/check_case.py .` y `ruff check .`; si tocó infraestructura, `terraform validate`, checkov, `make cdk-synth` y `make bicep-build`.

<!-- FIN del bloque generado: agregue debajo sus requisitos, decisiones o tareas -->
