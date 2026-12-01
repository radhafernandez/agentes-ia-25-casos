# Tareas: Caso 14: Database Assistant for PostgreSQL

<!-- GENERADO por tools/kiro_specs.py: no edite dentro de este bloque; regenere con python tools/kiro_specs.py -->

## Implementado

- [x] 1. Validación del SQL (lectura, funciones, tablas, datos personales, LIMIT) (`src/db_agent/guard.py`)
- [x] 2. Ejecución de solo lectura: DuckDB local, PostgreSQL con contraseña, IAM (AWS), Cloud SQL Connector (GCP), Entra (Azure) (`src/db_agent/executors.py`)
- [x] 3. Capa semántica, ocultamiento de columnas personales y selección de tablas relevantes (`src/db_agent/catalog.py`)
- [x] 4. Reglas de índices sobre planes y catálogo (`src/db_agent/plan.py`)
- [x] 5. Pregunta, SQL, validación, costo, ejecución, respuesta verificada; explicación de planes; revisión de rendimiento (`src/db_agent/pipeline.py`)
- [x] 6. Acciones `ask`, `refresh_catalog`, `performance_review` y herramientas del chat (`src/db_agent/app.py`)
- [x] 7. `sql`, `answer`, `plan`, `chat` (`prompts/`)
- [x] 8. Base ficticia de una distribuidora (esquema, 720 facturas), `semantic.yaml`, `grants.sql` y planes grabados de un servidor de tamaño productivo (`sample_data/db/`)
- [x] 9. Carga de esquema, datos y permisos por RDS Data API, Cloud SQL Connector o psycopg (`scripts/seed.py`)
- [x] 10. Generador determinista de los datos de ejemplo (`scripts/generate_seed.py`)
- [x] 11. PostgreSQL 16 local con `pg_stat_statements` (`docker-compose.yml`)
- [x] 12. VPC privada con endpoints, Aurora PostgreSQL Serverless v2, AgentCore en modo VPC, job semanal (`infra/terraform/aws/`)
- [x] 13. Cloud SQL para PostgreSQL 18 con CMEK y usuario IAM del agente, job semanal (`infra/terraform/gcp/`)
- [x] 14. PostgreSQL Flexible Server solo con Entra, diagnóstico, Container Apps Job semanal (`infra/terraform/azure/`)
- [x] 15. Infraestructura en Terraform para AWS, Google Cloud y Azure, CDK y Bicep, con permisos por grupo de Entra ID
- [x] 16. Pruebas unitarias, golden set y controles de coherencia en CI

## Adaptación a su organización

Estas tareas preparan cambios en el repositorio. Desplegar, cargar secretos y correr `make eval-live` lo hace una persona siguiendo el README.

- [ ] 1. Reemplazar los datos de ejemplo por el formato de sus fuentes
  - Ajuste `sample_data/` y los adaptadores de `src/db_agent/` sin quitar las validaciones; actualice las pruebas que dependan del formato.

- [ ] 2. Revisar los prompts con su terminología y políticas
  - Edite `prompts/*.md`; conserve las reglas sobre contenido no confiable, citas y lo que el modelo no decide.

- [ ] 3. Construir el golden set real
  - Parta de `evals/golden_set.sample.jsonl` y cree `evals/golden_set.jsonl` con casos revisados por el área; si contiene datos reales o personales, no lo suba al repositorio.

- [ ] 4. Preparar las variables de su nube
  - Copie `infra/terraform/<nube>/terraform.tfvars.example` a `terraform.tfvars` y complete ambiente, región, modelo y grupos de Entra ID.

- [ ] 5. Validar antes de entregar
  - Corra `make test`, `python evals/run_eval.py`, `python ../../tools/check_case.py .` y `ruff check .`; si tocó infraestructura, `terraform validate`, checkov, `make cdk-synth` y `make bicep-build`.

<!-- FIN del bloque generado: agregue debajo sus requisitos, decisiones o tareas -->
