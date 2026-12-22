# Caso 14: Database Assistant for PostgreSQL

Asistente de datos para equipos de negocio y de base de datos sobre PostgreSQL (Aurora, Cloud SQL, Azure Database for PostgreSQL o servidores propios):

- **Preguntas de negocio en lenguaje natural**: el modelo propone una consulta con el catálogo de la base y una capa semántica (métricas, glosario, ejemplos validados). El modelo nunca ve las columnas con datos personales.
- **El código decide qué se ejecuta** (sqlglot): una sola sentencia de lectura; sin INSERT, UPDATE, DELETE, DDL, COPY, SELECT INTO ni FOR UPDATE; sin funciones peligrosas (`pg_sleep`, `pg_read_file`, `dblink`, `set_config`...); solo tablas permitidas; sin columnas personales ni `SELECT *` sobre tablas que las tengan; LIMIT obligatorio. Si el costo estimado por EXPLAIN supera el máximo, no se ejecuta.
- **La base lo vuelve a impedir**: rol de solo lectura con privilegios por columna, `default_transaction_read_only`, `statement_timeout` y transacción READ ONLY en cada consulta. Autenticación sin contraseñas en las tres nubes (IAM en AWS y GCP, Microsoft Entra en Azure).
- **Respuesta con cifras verificadas**: toda cifra de la respuesta debe estar en el resultado; si no, se reemplaza por un resumen automático. Las filas se tratan como dato no confiable y se alerta si contienen instrucciones dirigidas a IA. Cada pregunta queda en una bitácora (usuario, SQL, filas, estado).
- **Revisión de rendimiento para el DBA**: consultas más costosas de `pg_stat_statements` con plan genérico (`EXPLAIN (GENERIC_PLAN)`), reglas de Seq Scan con filtro sin índice y de claves foráneas sin índice. Genera `migracion.sql` con `CREATE INDEX CONCURRENTLY` que nunca se ejecuta sola: la aprueba el DBA. Corre cada semana.

## Qué hay en esta carpeta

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

## Datos de entrada

```
db/semantic.yaml     schemas, blocked_tables, pii_columns, max_rows, max_cost, seq_scan_min_rows, tables, metrics, glossary, examples
db/catalog.json      catálogo introspectado (acción refresh_catalog)
```
Salidas: `db/outputs/<ts>/consulta.xlsx` (resultado completo y hoja con el SQL), `rendimiento.xlsx`, `migracion.sql`, `aprobacion.json`; bitácora en `db/audit/<fecha>/`.

## Fase 0. Preparación (2 semanas)

```bash
cd cases/14-database-assistant
python -m venv .venv && source .venv/bin/activate
pip install -e "../../platform/agentkit[dev]" -e .
make test     # 15 pruebas con DuckDB en memoria: consultas, rechazos, reintento, aclaración, inyección, cifras, costo, rendimiento
make eval     # 13 preguntas: exactitud de ejecución, estado, datos personales, cifras verificadas
make seed-local   # opcional: PostgreSQL real en Docker con datos y rol agent_ro
AGENT_DB=password DB_HOST=localhost DB_NAME=distribuidora DB_USER=agent_ro DB_PASSWORD=agent DB_SSLMODE=disable make eval-live
```

1. **Réplica de lectura**: conecte el agente a una réplica o al endpoint de lectura, nunca al primario de una base transaccional.
2. **Capa semántica** (`db/semantic.yaml`): el equipo de datos define esquemas permitidos, tablas bloqueadas, columnas personales, métricas oficiales y 10 a 20 ejemplos validados. Es lo que más mejora la exactitud.
3. **Rol del agente**: adapte `sample_data/db/grants.sql` a sus tablas (privilegios por columna para excluir datos personales).
4. **Golden set**: 50 a 100 preguntas frecuentes con el SQL validado y 10 a 20 que deben rechazarse.

## Fase 1. MVP por nube (2 semanas)

Los pasos de modelos, credenciales y trazas son los del caso 1. Este caso agrega una base de datos privada.

### AWS
```bash
cd infra/terraform/aws && cp terraform.tfvars.example terraform.tfvars   # revise zone_ids: AgentCore en VPC solo admite ciertas zonas
terraform init && terraform apply -target=module.base
export ECR_URL=$(terraform output -raw ecr_repository_url)
cd ../../.. && make build-aws push-aws package-scheduler-aws TAG=v1
cd infra/terraform/aws && terraform apply -var image_tag=v1
cd ../../.. && python scripts/seed.py rds-data --cluster-arn $(terraform -chdir=infra/terraform/aws output -raw db_cluster_arn) \
  --secret-arn $(terraform -chdir=infra/terraform/aws output -raw db_master_secret_arn) --agent-role agent_ro
aws s3 cp sample_data/db/semantic.yaml s3://$(terraform -chdir=infra/terraform/aws output -raw bucket_name)/db/semantic.yaml
ARN=$(terraform -chdir=infra/terraform/aws output -raw agent_runtime_arn)
aws bedrock-agentcore invoke-agent-runtime --agent-runtime-arn $ARN --runtime-session-id $(uuidgen)$(uuidgen | cut -c1-8) \
  --cli-binary-format raw-in-base64-out --payload '{"action":"ask","question":"Ventas netas por mes en 2026","user":"ana"}' r.json && cat r.json
```
Consola: RDS > Query Editor permite revisar los datos con el secreto del administrador. La red no tiene salida a internet: el runtime llega a Bedrock, ECR, CloudWatch, X-Ray y STS por VPC endpoints. Alternativa CDK: `make package-scheduler-aws && cd infra/cdk && cdk deploy -c env=dev -c azs=<zonas> ...`.

### Google Cloud
```bash
make package-gcp
cd infra/terraform/gcp && cp terraform.tfvars.example terraform.tfvars && terraform init && terraform apply
cd ../../.. && DB_PASSWORD=$(gcloud secrets versions access latest --secret=$(terraform -chdir=infra/terraform/gcp output -raw db_admin_secret)) \
  python scripts/seed.py cloudsql --instance $(terraform -chdir=infra/terraform/gcp output -raw db_instance_connection_name) \
  --agent-role $(terraform -chdir=infra/terraform/gcp output -raw db_agent_user)
gcloud storage cp sample_data/db/semantic.yaml gs://$(terraform -chdir=infra/terraform/gcp output -raw bucket_name)/db/semantic.yaml
```
Agent Engine > database-assistant-dev > Playground: "¿Qué vendedor tuvo el mayor ticket promedio en el cuarto trimestre de 2025?". La instancia tiene IP pública sin redes autorizadas y exige certificado de cliente: solo entra el Cloud SQL Connector autorizado por IAM. Para IP privada, configure PSC-I en el Agent Engine y `db_ip_type = "private"`.

### Azure
```bash
cd infra/terraform/azure && cp terraform.tfvars.example terraform.tfvars   # db_admin_principal_name y admin_ip_addresses
terraform init && terraform apply -target=module.base -target=azurerm_container_registry.acr
export ACR_NAME=$(terraform output -raw acr_login_server | cut -d. -f1)
cd ../../.. && make build-azure push-azure TAG=v1
cd infra/terraform/azure && terraform apply -var image_tag=v1
cd ../../.. && PGPASSWORD=$(az account get-access-token --resource-type oss-rdbms --query accessToken -o tsv) \
  python scripts/seed.py postgres --host $(terraform -chdir=infra/terraform/azure output -raw db_host) --user <su-upn> \
  --agent-role $(terraform -chdir=infra/terraform/azure output -raw db_agent_user) --create-role azure
python scripts/register_hosted_agent.py --endpoint $(terraform -chdir=infra/terraform/azure output -raw foundry_project_endpoint) \
  --image $ACR_NAME.azurecr.io/database-assistant:v1 --model principal --fast-model rapido \
  --storage-url $(terraform -chdir=infra/terraform/azure output -raw storage_account_url) \
  --extra-env AGENT_DB=azure --extra-env DB_HOST=$(terraform -chdir=infra/terraform/azure output -raw db_host) \
  --extra-env DB_NAME=distribuidora --extra-env DB_USER=$(terraform -chdir=infra/terraform/azure output -raw db_agent_user) \
  --extra-env AZURE_CLIENT_ID=$(terraform -chdir=infra/terraform/azure output -raw agent_identity_client_id)
```
El servidor solo acepta tokens de Entra. Si el hosted agent se ejecuta con otra identidad (la del proyecto o una identidad de agente), cree su principal con `--agent-role <nombre>` y `--create-role azure`. Alternativa Bicep: `az deployment group create -g <grupo> -f infra/bicep/main.bicep -p infra/bicep/main.bicepparam`.

**Criterio de salida del MVP**: exactitud de ejecución al menos 90 % en el golden set real, 100 % de rechazos correctos, cero datos personales en resultados, cero cifras sin respaldo en las respuestas.

## Fase 2. Piloto (4 semanas, 10 a 20 usuarios de negocio)

1. Los usuarios preguntan por el chat (Slack con el gateway del caso 10, o la consola de cada nube) y ven siempre el SQL y los supuestos.
2. El equipo de datos revisa la bitácora cada semana: preguntas rechazadas, aclaraciones y respuestas corregidas se convierten en ejemplos de `semantic.yaml`.
3. El DBA revisa la migración semanal, aprueba o descarta cada índice y lo aplica fuera de horario pico.
4. Mida: preguntas respondidas sin intervención de analistas, exactitud verificada por muestreo, tiempo de respuesta, índices aplicados y su efecto en `mean_exec_time`.

## Fase 3. Producción

- [ ] Firewall de Azure: la regla `AllowAzureServices` (0.0.0.0) admite conexiones desde recursos de cualquier inquilino de Azure; la protección real es la autenticación solo con Entra ID. En prod, cambie a red delegada o endpoint privado y elimine esa regla.
- [ ] Seguridad por fila: si distintos usuarios ven datos distintos (por región o sucursal), use Row Level Security en PostgreSQL y pase el usuario con `SET LOCAL` en la sesión, o un rol por grupo.
- [ ] Catálogo grande (cientos de tablas): `relevant_tables` limita el contexto; agregue descripciones de negocio a las tablas clave y bloquee las de staging.
- [ ] Caché de resultados para preguntas repetidas y límites de uso por usuario.
- [ ] Retención de la bitácora según la política de auditoría (S3 Object Lock, GCS retention, Blob inmutable).
- [ ] Conexión privada en GCP (PSC-I) y Azure (private endpoint) cuando el runtime del agente lo permita.

## Fase 4. Operación

| Señal | Acción |
| --- | --- |
| Rechazos por "tabla no permitida" frecuentes | Falta una vista o tabla en `schemas`, o el modelo inventa nombres: agregue ejemplos |
| Muchas aclaraciones | Las preguntas no indican periodo: defina un periodo por defecto en las métricas |
| "cifras sin respaldo" | El modelo calcula por su cuenta: refuerce `answer.md` o pida la cifra en el SQL |
| "costo estimado excede el máximo" | Consultas sin filtro de fecha: ajuste `max_cost` o cree vistas agregadas |
| Alertas de inyección en resultados | Texto libre de usuarios en la base: revise el origen y considere excluir esa columna |
| Índices sugeridos que no mejoran | Revise el plan con `explain_query` y `seq_scan_min_rows` |

## Acceso de usuarios (Entra ID)

Las personas entran con su cuenta de Microsoft Entra ID en las tres nubes y se autorizan por grupo de seguridad. La federación se configura una vez por organización (docs/identidad.md); en este caso solo se indica qué grupos pueden usar el agente:

| Nube | Configuración del caso |
| --- | --- |
| AWS | Asigne la política `database-assistant-<env>-invoke` (salida `invoke_policy_name`) al conjunto de permisos del grupo en `platform/infra/terraform/identity/aws-identity-center`. Para descargar salidas: `invoker_read_prefixes = ["<prefijo-de-salidas>/"]`. |
| Google Cloud | `invoker_members = ["principalSet://iam.googleapis.com/locations/global/workforcePools/<pool>/group/<id-grupo-entra>"]` e `invoker_read_prefixes = ["<prefijo-de-salidas>/"]`. |
| Azure | `invoker_group_object_ids = ["<id-grupo-entra>"]` e `invoker_read_prefixes = ["<prefijo-de-salidas>/"]` (Bicep: `invokerGroupObjectIds`, `invokerReadPrefixes`). |

Este caso tiene tareas programadas que invocan el runtime con SigV4, así que en AWS solo admite la ruta A (Terraform y CDK impiden activar el autorizador JWT).

## Runbook

| Síntoma | Causa | Solución |
| --- | --- | --- |
| `Falta la variable de entorno DB_HOST` | Variables de base no configuradas | Revise `AGENT_DB` y `DB_*` en el runtime |
| `password authentication failed` / `PAM authentication failed` (AWS) | Usuario sin `rds_iam` o política `rds-db:connect` con otro recurso | Ejecute `seed.py` (crea el rol) y revise `db_resource_id` |
| `permission denied for table` | Falta GRANT para una tabla nueva | Agréguela a `grants.sql` y ejecute `seed.py --skip-data` |
| Timeout de conexión (AWS) | Subred o grupo de seguridad | El runtime debe estar en las subredes del caso y la base aceptar 5432 desde `agent_security_group_id` |
| `Cloud SQL IAM user not found` (GCP) | Usuario IAM no creado | `terraform apply` crea `google_sql_user.agent`; en base existente créelo manualmente |
| `revisión sin consultas` | Falta `pg_stat_statements` o `pg_read_all_stats` | Ejecute `grants.sql` con el administrador |
| `AGENT_DB es obligatorio en la nube` | Runtime sin `AGENT_DB` | Configure `AGENT_DB` (`aws`, `gcp`, `azure` o `password`) y `DB_*`; la base de ejemplo solo corre en local |

## Costos

El agente cobra por uso: tokens del modelo, tiempo de ejecución del runtime y almacenamiento. Estos recursos del caso cobran aunque nadie use el agente:

| Nube | Recursos con costo aunque no haya uso |
| --- | --- |
| AWS | Llave de KMS del caso (cobro mensual por llave); Repositorio de ECR (almacenamiento de imágenes); Aurora PostgreSQL Serverless v2 (cobra la capacidad mínima `db_min_acu` aunque no haya consultas); Endpoints de interfaz de la VPC (cobro por hora y por zona) |
| Google Cloud | Llave de Cloud KMS del caso (cobro mensual por versión de llave); Repositorio de Artifact Registry (almacenamiento); Secretos de Secret Manager (cobro mensual por versión activa); Instancia de Cloud SQL (cobro por hora mientras esté encendida) |
| Azure | Container Registry Standard (cobro diario mientras exista); Log Analytics y Application Insights (cobro por datos ingeridos); PostgreSQL flexible (cobro por hora mientras esté encendido) |

Antes de desplegar, calcule el costo en su región con la calculadora oficial de cada nube ([AWS](https://calculator.aws/), [Google Cloud](https://cloud.google.com/products/calculator), [Azure](https://azure.microsoft.com/pricing/calculator/)). Al terminar una prueba, elimine lo desplegado (sección Limpieza).

## Limpieza

Fuera de prod, los buckets, el repositorio de imágenes y las llaves se eliminan con el despliegue. En prod están protegidos a propósito: vacíe los buckets y quite la protección antes de eliminar.

- **Terraform:** desde `infra/terraform/<nube>`, `terraform destroy` con el mismo `terraform.tfvars` que usó para desplegar.
- **CDK:** desde `infra/cdk`, `cdk destroy` con los mismos parámetros `-c` que usó en `cdk deploy`.
- **Bicep:** `az group delete -n <grupo>` (por ejemplo `rg-database-assistant-dev`). El Key Vault y la cuenta de Foundry quedan en eliminación temporal; si va a desplegar de nuevo en el mismo grupo, púrguelos con `az keyvault purge --name <kv>` y `az cognitiveservices account purge -g <grupo> -l <región> -n <cuenta>`.
- La base de datos tiene protección contra borrado en AWS y Google Cloud (`deletion_protection = true` por defecto). Aplique primero con `-var deletion_protection=false` y luego ejecute `terraform destroy`.

Requisitos de las herramientas (Terraform, CDK, Docker con ARM64): ver «Requisitos previos» en el [README raíz](../../README.md#requisitos-previos).
