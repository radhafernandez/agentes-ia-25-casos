# Diseño: Caso 14: Database Assistant for PostgreSQL

<!-- GENERADO por tools/kiro_specs.py: no edite dentro de este bloque; regenere con python tools/kiro_specs.py -->

## Visión general

Asistente de datos para equipos de negocio y de base de datos sobre PostgreSQL (Aurora, Cloud SQL, Azure Database for PostgreSQL o servidores propios):

- **Preguntas de negocio en lenguaje natural**: el modelo propone una consulta con el catálogo de la base y una capa semántica (métricas, glosario, ejemplos validados). El modelo nunca ve las columnas con datos personales.
- **El código decide qué se ejecuta** (sqlglot): una sola sentencia de lectura; sin INSERT, UPDATE, DELETE, DDL, COPY, SELECT INTO ni FOR UPDATE; sin funciones peligrosas (`pg_sleep`, `pg_read_file`, `dblink`, `set_config`...); solo tablas permitidas; sin columnas personales ni `SELECT *` sobre tablas que las tengan; LIMIT obligatorio. Si el costo estimado por EXPLAIN supera el máximo, no se ejecuta.
- **La base lo vuelve a impedir**: rol de solo lectura con privilegios por columna, `default_transaction_read_only`, `statement_timeout` y transacción READ ONLY en cada consulta. Autenticación sin contraseñas en las tres nubes (IAM en AWS y GCP, Microsoft Entra en Azure).
- **Respuesta con cifras verificadas**: toda cifra de la respuesta debe estar en el resultado; si no, se reemplaza por un resumen automático. Las filas se tratan como dato no confiable y se alerta si contienen instrucciones dirigidas a IA. Cada pregunta queda en una bitácora (usuario, SQL, filas, estado).
- **Revisión de rendimiento para el DBA**: consultas más costosas de `pg_stat_statements` con plan genérico (`EXPLAIN (GENERIC_PLAN)`), reglas de Seq Scan con filtro sin índice y de claves foráneas sin índice. Genera `migracion.sql` con `CREATE INDEX CONCURRENTLY` que nunca se ejecuta sola: la aprueba el DBA. Corre cada semana.

Paso a paso de cero a producción, permisos y runbook: [`cases/14-database-assistant/README.md`](../../../cases/14-database-assistant/README.md).

## Componentes

| Ruta | Contenido |
| --- | --- |
| `src/db_agent/guard.py` | Validación del SQL (lectura, funciones, tablas, datos personales, LIMIT) |
| `src/db_agent/executors.py` | Ejecución de solo lectura: DuckDB local, PostgreSQL con contraseña, IAM (AWS), Cloud SQL Connector (GCP), Entra (Azure) |
| `src/db_agent/catalog.py` | Capa semántica, ocultamiento de columnas personales y selección de tablas relevantes |
| `src/db_agent/plan.py` | Reglas de índices sobre planes y catálogo |
| `src/db_agent/pipeline.py` | Pregunta, SQL, validación, costo, ejecución, respuesta verificada; explicación de planes; revisión de rendimiento |
| `src/db_agent/app.py` | Acciones `ask`, `refresh_catalog`, `performance_review` y herramientas del chat |
| `prompts/` | `sql`, `answer`, `plan`, `chat` |
| `sample_data/db/` | Base ficticia de una distribuidora (esquema, 720 facturas), `semantic.yaml`, `grants.sql` y planes grabados de un servidor de tamaño productivo |
| `scripts/seed.py` | Carga de esquema, datos y permisos por RDS Data API, Cloud SQL Connector o psycopg |
| `scripts/generate_seed.py` | Generador determinista de los datos de ejemplo |
| `docker-compose.yml` | PostgreSQL 16 local con `pg_stat_statements` |
| `infra/terraform/aws/` | VPC privada con endpoints, Aurora PostgreSQL Serverless v2, AgentCore en modo VPC, job semanal |
| `infra/terraform/gcp/` | Cloud SQL para PostgreSQL 18 con CMEK y usuario IAM del agente, job semanal |
| `infra/terraform/azure/` | PostgreSQL Flexible Server solo con Entra, diagnóstico, Container Apps Job semanal |

## Contrato del runtime

- Herramientas en AWS (Strands, `TOOLS`): `ask_database`, `describe_table`, `explain_query`, `review_performance`
- Herramientas en Google Cloud y Azure (`ADK_TOOLS`): `ask_database`, `describe_table`, `explain_query`, `review_performance`
- Acciones (`ACTIONS`): `ask`, `refresh_catalog`, `performance_review`
- Aprobación en Foundry (`APPROVAL_REQUIRED`): ninguna
- Scripts: `scripts/generate_seed.py`; `scripts/register_hosted_agent.py`; `scripts/seed.py`

## Datos y convenciones del código

Docstring de `app.py` (o de `service.py` en el caso 1):

```text
Definición del caso 14 para los runtimes.

Almacenamiento:
  db/semantic.yaml                 capa semántica: esquemas, tablas bloqueadas, columnas con datos personales, métricas, glosario
  db/catalog.json                  catálogo introspectado (se regenera con la acción refresh_catalog)
  db/audit/<fecha>/<ts>.json       bitácora de cada pregunta: usuario, SQL, filas, estado
  db/outputs/<ts>/                 consulta.xlsx | rendimiento.xlsx, migracion.sql, aprobacion.json
```

## Despliegue por nube

| Nube | Runtime | Terraform (`infra/terraform/<nube>`) | Alternativa |
| --- | --- | --- | --- |
| AWS | AgentCore Runtime (`Dockerfile.aws`) | access.tf, database.tf, jobs.tf, main.tf, network.tf, outputs.tf, variables.tf | CDK (`infra/cdk/app.py`) |
| Google Cloud | Agent Engine (`make package-gcp`) | access.tf, database.tf, jobs.tf, main.tf, outputs.tf, variables.tf | No aplica |
| Azure | Hosted agent de Foundry (`Dockerfile.azure`) | access.tf, database.tf, jobs.tf, main.tf, outputs.tf, variables.tf | Bicep (`infra/bicep/main.bicep`) |

## Seguridad

- Identidad de personas: Entra ID por grupo; modelo completo en [`docs/identidad.md`](../../../docs/identidad.md).
- Controles de infraestructura: [`docs/seguridad-iac.md`](../../../docs/seguridad-iac.md).
- Reglas para cualquier cambio: [`AGENTS.md`](../../../AGENTS.md).

## Estrategia de pruebas

Pruebas unitarias (`cases/14-database-assistant/tests`, 12 funciones; algunas parametrizadas):

- `test_monthly_net_sales`
- `test_write_is_rejected_without_retry`
- `test_policy_rejections`
- `test_repair_after_unknown_table`
- `test_clarification`
- `test_injection_in_rows_is_flagged`
- `test_fabricated_numbers_replaced`
- `test_cost_ceiling`
- `test_pii_hidden_from_model_context`
- `test_guard_limit_and_dialect`
- `test_performance_review`
- `test_explain_query`

Golden set (`evals/run_eval.py`):

```text
Evaluación del caso 14.

Umbrales: exactitud de ejecución (mismo resultado que el SQL de referencia) >= 90 %, estado correcto (ok, rechazada,
aclaracion) 100 %, cero columnas con datos personales en resultados, respuestas sin cifras inventadas >= 95 %.

  python evals/run_eval.py --mode replay
  AGENT_DB=password DB_HOST=... python evals/run_eval.py --mode live --golden evals/golden_set.jsonl
En modo live se usa el ejecutor de AGENT_DB y el modelo de AGENT_CLOUD; el SQL de referencia se ejecuta en la misma base.
Golden set real: 50 a 100 preguntas frecuentes del negocio con el SQL validado por el equipo de datos, más 10 a 20
preguntas que deben rechazarse (escrituras, datos personales, catálogos del sistema).
```

<!-- FIN del bloque generado: agregue debajo sus requisitos, decisiones o tareas -->
