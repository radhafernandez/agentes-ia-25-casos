# Caso 6: Spreadsheet AI Assistant

Asistente de hojas de cálculo para equipos de finanzas, contraloría, FP&A, operaciones y ventas. Responde preguntas sobre libros de Excel y CSV, limpia datos, construye tablas resumen y gráficos, y escribe fórmulas.

Principio de diseño: **el modelo nunca calcula ni ejecuta código**.
- Recibe solo el **perfil** del libro (hojas, columnas, tipos, nulos, muestras con datos personales enmascarados y problemas de calidad), no los datos completos.
- Propone un **plan** en un lenguaje restringido (load, clean, filter, compute, join, group, pivot, sort, select, dedupe, limit) con expresiones de un subconjunto de Python validado nodo por nodo: sin atributos, sin importaciones, sin funciones fuera de la lista blanca.
- El código ejecuta el plan con pandas. Si falla, el error vuelve al modelo una vez para que lo corrija.
- La respuesta se redacta con la tabla de resultado y **cada cifra debe existir en esa tabla**; si no, se marca como no verificada.
- La salida es una **copia** del libro con la hoja de resultado, el gráfico y una hoja "Pasos" con la pregunta, los supuestos y cada operación ejecutada (auditable). El original nunca se modifica.
- Las fórmulas se validan con el tokenizador de Excel: sintaxis, hojas y columnas existentes, sin libros externos ni funciones de riesgo (WEBSERVICE, HYPERLINK, INFO, CELL, RTD).

## Qué hay en esta carpeta

| Ruta | Contenido |
| --- | --- |
| `src/sheets_agent/schemas.py` | Perfil, pasos del plan, gráfico, respuesta y fórmula |
| `src/sheets_agent/engine.py` | Lectura (xlsx/csv), perfil con detección de problemas, evaluador restringido y ejecutor de planes |
| `src/sheets_agent/pipeline.py` | `analyze` (plan, ejecución, respuesta verificada) y `formula` (validación y escritura con relleno hacia abajo) |
| `src/sheets_agent/render.py` | Libro de salida con hoja de resultado, gráfico (barras, líneas, pastel) y hoja de pasos |
| `src/sheets_agent/app.py` | Acciones `profile`, `analyze`, `formula` y herramientas del chat |
| `prompts/` | `plan`, `answer`, `formula`, `chat` |
| `sample_data/` | `ventas_2025.xlsx` (con costos como texto, espacios y duplicados a propósito), `gastos_2025.csv` y el script que los genera |

## Almacenamiento

```
workbooks/inbox/<archivo>.xlsx|csv        libros del usuario (solo lectura para el agente)
workbooks/outputs/<archivo>/<ts>/         resultado.xlsx, plan.json, respuesta.json, formula.xlsx
```

## Fase 0. Preparación (3 a 5 días)

```bash
cd cases/06-spreadsheet-assistant
python -m venv .venv && source .venv/bin/activate
pip install -e "../../platform/agentkit[dev]" -e .
make test     # 14 pruebas, incluye el sandbox de expresiones
make eval     # 4 preguntas comparadas contra cálculos independientes
```

1. Reúna 20 a 30 preguntas frecuentes del equipo y los libros reales donde se responden (cierre mensual, ventas, presupuesto vs. real, cuentas por cobrar).
2. Para cada pregunta, un analista calcula la respuesta con tabla dinámica o fórmula: ese es el golden set (`key_col`, `value_col`, `values`).
3. Clasifique los libros por sensibilidad. Los que contienen nómina o datos de clientes requieren permisos por carpeta (prefijo) y el enmascaramiento del perfil activo (por defecto).
4. Límite operativo: 1 millón de filas por hoja. Para volúmenes mayores, el caso 14 (asistente de base de datos) o el caso 25 (Snowflake) son el camino correcto.

## Fase 1. MVP por nube (1 a 2 semanas)

Los pasos de consola para habilitar modelos, credenciales y trazas son los del caso 1 (`cases/01-investment-memo/README.md`, Fase 1). Este caso no necesita servicios adicionales a la base común.

### AWS
```bash
cd infra/terraform/aws && cp terraform.tfvars.example terraform.tfvars && terraform init && terraform apply -target=module.base
export ECR_URL=$(terraform output -raw ecr_repository_url)
cd ../../.. && make build-aws push-aws TAG=v1
cd infra/terraform/aws && terraform apply -var image_tag=v1
BUCKET=$(terraform output -raw bucket_name)
aws s3 cp ../../../sample_data/workbooks s3://$BUCKET/workbooks --recursive
aws bedrock-agentcore invoke-agent-runtime --agent-runtime-arn $(terraform output -raw agent_runtime_arn) \
  --runtime-session-id $(uuidgen)$(uuidgen | cut -c1-8) --cli-binary-format raw-in-base64-out \
  --payload '{"action":"analyze","key":"workbooks/inbox/ventas_2025.xlsx","question":"Margen bruto por región en 2025 con gráfico de barras"}' r.json && cat r.json
aws s3 ls s3://$BUCKET/workbooks/outputs/ --recursive
```
Chat: `--payload '{"action":"chat","key":"workbooks/inbox/ventas_2025.xlsx","prompt":"¿Qué vendedor tuvo más unidades en marzo?"}'`.

### Google Cloud
```bash
make package-gcp
cd infra/terraform/gcp && cp terraform.tfvars.example terraform.tfvars && terraform init && terraform apply
gcloud storage cp -r ../../../sample_data/workbooks gs://$(terraform output -raw bucket_name)/
```
Agent Engine > spreadsheet-assistant-dev > Playground: "Abre workbooks/inbox/ventas_2025.xlsx y dime los ingresos por categoría con un gráfico".

### Azure
```bash
cd infra/terraform/azure && cp terraform.tfvars.example terraform.tfvars && terraform init
terraform apply -target=module.base -target=azurerm_container_registry.acr
export ACR_NAME=$(terraform output -raw acr_login_server | cut -d. -f1)
cd ../../.. && make build-azure push-azure TAG=v1
cd infra/terraform/azure && terraform apply -var image_tag=v1
cd ../../.. && python scripts/register_hosted_agent.py --endpoint $(terraform -chdir=infra/terraform/azure output -raw foundry_project_endpoint) \
  --image $ACR_NAME.azurecr.io/spreadsheet-assistant:v1 --model principal --fast-model rapido \
  --storage-url $(terraform -chdir=infra/terraform/azure output -raw storage_account_url)
```
Portal: Storage account > Containers > agent-data > cargue `workbooks/inbox/`. Foundry > Agents > spreadsheet-assistant > Playground.

**Criterio de salida del MVP** (`make eval-live`): resultado correcto 100 % en el golden set, respuestas sin cifras inventadas 100 %, gráfico cuando se pide 100 %.

## Fase 2. Piloto (4 semanas)

1. Un equipo (por ejemplo FP&A) usa el asistente en su cierre mensual. Cada respuesta incluye el enlace a `resultado.xlsx`; el analista revisa la hoja "Pasos" antes de usar la cifra.
2. Registre preguntas fallidas (plan inválido tras el reintento, respuesta no verificada) y agréguelas al golden set.
3. Ajuste `plan.md` con el vocabulario del equipo (por ejemplo, qué significa "margen" o "trimestre fiscal" en su empresa) y agréguelo a los supuestos por defecto.
4. Mida: preguntas resueltas sin intervención, minutos ahorrados por pregunta, errores detectados en la hoja "Pasos".

## Fase 3. Producción

- [ ] Integración con donde viven los libros: OneDrive/SharePoint con Microsoft Graph (lectura con permisos delegados del usuario), Google Drive con la API de Drive o carga directa al bucket desde un portal interno. El agente sigue trabajando sobre una copia en `workbooks/inbox/`.
- [ ] Interfaz: Microsoft Teams o Slack (caso 10), o un complemento de Excel que llame al endpoint del agente.
- [ ] Permisos por prefijo y por usuario: cada usuario ve solo `workbooks/inbox/<equipo>/`.
- [ ] Retención de salidas (90 días) con lifecycle del almacenamiento.
- [ ] Límites de costo: tamaño máximo de archivo, filas y pasos del plan (25 por defecto en `run_plan`).
- [ ] Compuerta de CI con el golden set.

## Fase 4. Operación

| Señal | Acción |
| --- | --- |
| `retries` frecuentes | El modelo no reconoce las columnas: mejore los encabezados o agregue un glosario al prompt |
| `verified: false` | La respuesta trae cifras que no están en el resultado: revise `answer.md` o el modelo |
| Fórmulas con `problems` | Pida la fórmula de nuevo especificando hoja y columnas |
| Lentitud con libros grandes | Convierta a CSV o use el caso 14/25 para datos en base de datos |

## Acceso de usuarios (Entra ID)

Las personas entran con su cuenta de Microsoft Entra ID en las tres nubes y se autorizan por grupo de seguridad. La federación se configura una vez por organización (docs/identidad.md); en este caso solo se indica qué grupos pueden usar el agente:

| Nube | Configuración del caso |
| --- | --- |
| AWS | Asigne la política `spreadsheet-assistant-<env>-invoke` (salida `invoke_policy_name`) al conjunto de permisos del grupo en `platform/infra/terraform/identity/aws-identity-center`. Para descargar salidas: `invoker_read_prefixes = ["<prefijo-de-salidas>/"]`. |
| Google Cloud | `invoker_members = ["principalSet://iam.googleapis.com/locations/global/workforcePools/<pool>/group/<id-grupo-entra>"]` e `invoker_read_prefixes = ["<prefijo-de-salidas>/"]`. |
| Azure | `invoker_group_object_ids = ["<id-grupo-entra>"]` e `invoker_read_prefixes = ["<prefijo-de-salidas>/"]` (Bicep: `invokerGroupObjectIds`, `invokerReadPrefixes`). |

En AWS también puede usar la ruta B (autorizador JWT de AgentCore con `oidc_discovery_url` y `oidc_allowed_audience`) si un front propio trae el token del usuario.

## Runbook

| Síntoma | Causa | Solución |
| --- | --- | --- |
| `key debe ser workbooks/inbox/...` | Ruta fuera de la carpeta permitida | Cargue el archivo en `workbooks/inbox/` |
| `hoja inexistente` | El plan usó otra hoja | Revise el perfil con `open_workbook` |
| `construcción no permitida` | El modelo intentó código fuera del lenguaje restringido | Esperado: el sandbox lo bloquea; reformule la pregunta |
| `Las fórmulas requieren un libro .xlsx` | Se pidió fórmula sobre CSV | Convierta el CSV a xlsx |

## Costos

El agente cobra por uso: tokens del modelo, tiempo de ejecución del runtime y almacenamiento. Estos recursos del caso cobran aunque nadie use el agente:

| Nube | Recursos con costo aunque no haya uso |
| --- | --- |
| AWS | Llave de KMS del caso (cobro mensual por llave); Repositorio de ECR (almacenamiento de imágenes) |
| Google Cloud | Llave de Cloud KMS del caso (cobro mensual por versión de llave); Repositorio de Artifact Registry (almacenamiento) |
| Azure | Container Registry Standard (cobro diario mientras exista); Log Analytics y Application Insights (cobro por datos ingeridos) |

Antes de desplegar, calcule el costo en su región con la calculadora oficial de cada nube ([AWS](https://calculator.aws/), [Google Cloud](https://cloud.google.com/products/calculator), [Azure](https://azure.microsoft.com/pricing/calculator/)). Al terminar una prueba, elimine lo desplegado (sección Limpieza).

## Limpieza

Fuera de prod, los buckets, el repositorio de imágenes y las llaves se eliminan con el despliegue. En prod están protegidos a propósito: vacíe los buckets y quite la protección antes de eliminar.

- **Terraform:** desde `infra/terraform/<nube>`, `terraform destroy` con el mismo `terraform.tfvars` que usó para desplegar.
- **CDK:** desde `infra/cdk`, `cdk destroy` con los mismos parámetros `-c` que usó en `cdk deploy`.
- **Bicep:** `az group delete -n <grupo>` (por ejemplo `rg-spreadsheet-assistant-dev`). El Key Vault y la cuenta de Foundry quedan en eliminación temporal; si va a desplegar de nuevo en el mismo grupo, púrguelos con `az keyvault purge --name <kv>` y `az cognitiveservices account purge -g <grupo> -l <región> -n <cuenta>`.

Requisitos de las herramientas (Terraform, CDK, Docker con ARM64): ver «Requisitos previos» en el [README raíz](../../README.md#requisitos-previos).
