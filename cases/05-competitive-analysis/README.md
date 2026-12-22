# Caso 5: Competitive Analysis Assistant

Inteligencia competitiva continua para bancos, aseguradoras, fintech, puestos de bolsa y equipos de estrategia:

- **Vigilancia de fuentes públicas** (páginas de tasas y comisiones, productos, prensa por RSS, empleos): cada día descarga, guarda una instantánea y solo llama al modelo si la página cambió (hash). Respeta `robots.txt` y se identifica con un User-Agent con correo de contacto.
- **Precios y tarifas**: el modelo extrae cada precio con cita; el código exige que la cifra esté en la cita y **calcula las variaciones** contra la instantánea anterior. Las alertas de cambio de precio las genera el código, no el modelo.
- **Impacto por reglas**: el tipo de señal define el impacto (alto, medio, bajo) y los competidores indirectos bajan un nivel.
- **Benchmark financiero**: para competidores listados en EE. UU., cifras del último 10-K desde XBRL (`agentkit.xbrl`, el mismo código del caso 4).
- **Digest semanal y battlecards**: el modelo redacta con las señales del período; cada afirmación se verifica contra la instantánea citada y "cómo ganamos" se basa solo en el documento de posicionamiento propio.

## Qué hay en esta carpeta

| Ruta | Contenido |
| --- | --- |
| `src/competitive_agent/watch.py` | Lista de competidores, descarga con robots.txt y espaciado por dominio, instantáneas, líneas cambiadas, RSS/Atom con `defusedxml` |
| `src/competitive_agent/pipeline.py` | `scan` (cambios, señales, precios, variaciones, impacto) y `digest` (verificación de afirmaciones) |
| `src/competitive_agent/render.py` | Digest Word y Excel (señales, precios con fórmula de variación, benchmark) |
| `src/competitive_agent/app.py` | Acciones `scan`, `digest`, `benchmark` y herramientas del chat |
| `prompts/` | `extract_page`, `digest`, `chat` |
| `sample_data/` | Dos competidores ficticios con dos versiones de sus páginas y RSS, posicionamiento propio y espejo EDGAR para el benchmark |
| `infra/terraform/*/jobs.tf` | Revisión diaria y digest semanal (módulos `aws-agent-schedule`, `gcp-agent-schedule`, `azure-agent-job`) |

## Almacenamiento

```
config/watchlist.yaml                 competidores: name, slug, tier (directo|indirecto), ticker, sources[url,kind,slug], rss[]
config/positioning.md                 posicionamiento propio, aprobado por mercadeo
web/snapshots/<comp>/<fuente>/        <ts>.txt y latest.json (hash, instantánea, precios vigentes)
web/prices/...                        precios extraídos y variaciones calculadas
signals/<comp>/<ts>.jsonl             señales con tipo, impacto, cita y URL
benchmark/<comp>.json                 XBRL del último 10-K
digests/<fecha>/                      digest.docx, digest.xlsx, digest.json
```

`kind` admite `pricing`, `product`, `press`, `careers` y `other`. La primera lectura de cada fuente es **línea base**: guarda precios y no genera alertas.

## Fase 0. Preparación (1 semana)

```bash
cd cases/05-competitive-analysis
python -m venv .venv && source .venv/bin/activate
pip install -e "../../platform/agentkit[dev]" -e .
make test        # 9 pruebas sin credenciales
make eval        # simula una semana: línea base, cambios, digest y benchmark
```

1. **Lista de competidores** con el equipo comercial: 5 a 10 competidores, nivel directo o indirecto y 2 a 4 URLs públicas por competidor (tarifario, productos, prensa). Prefiera RSS de prensa cuando exista.
2. **Revisión legal**: solo fuentes públicas; revise términos de uso de cada sitio y `robots.txt` (el agente lo respeta y omite lo prohibido, devolviendo 403 en el reporte). Nada de cuentas, inicios de sesión ni información confidencial de terceros. En banca, los tarifarios publicados por exigencia regulatoria (por ejemplo, los que exige la Superintendencia de Bancos en República Dominicana) son una fuente primaria ideal.
3. **Posicionamiento propio** en `config/positioning.md`, aprobado por mercadeo y cumplimiento: es la única fuente de los argumentos de venta.
4. **User-Agent**: `CRAWLER_USER_AGENT="MiBancoCI/1.0 (inteligencia@mibanco.com)"`.

## Fase 1. MVP por nube (2 semanas)

Los pasos de consola para habilitar modelos, credenciales y trazas son los del caso 1 (`cases/01-investment-memo/README.md`, Fase 1). Diferencias: salida a internet hacia los sitios vigilados y dos trabajos programados.

### AWS

```bash
cd infra/terraform/aws && cp terraform.tfvars.example terraform.tfvars   # modelos, crawler_user_agent, sec_user_agent
terraform init && terraform apply -target=module.base
export ECR_URL=$(terraform output -raw ecr_repository_url)
cd ../../.. && make build-aws push-aws TAG=v1 && make package-scheduler-aws
cd infra/terraform/aws && terraform apply -var image_tag=v1          # runtime + scan diario + digest semanal
BUCKET=$(terraform output -raw bucket_name)
aws s3 cp ../../../sample_data/config s3://$BUCKET/config --recursive   # reemplace por su watchlist y posicionamiento
ARN=$(terraform output -raw agent_runtime_arn)
for a in scan digest; do aws bedrock-agentcore invoke-agent-runtime --agent-runtime-arn $ARN \
  --runtime-session-id $(uuidgen)$(uuidgen | cut -c1-8) --cli-binary-format raw-in-base64-out \
  --payload "{\"action\":\"$a\"}" $a.json && cat $a.json; done
```
Para la demo sin internet: `-var web_source=store -var edgar_source=store`, copie todo `sample_data` al bucket, ejecute `scan`, copie `web/fixtures/index-v2.json` sobre `web/fixtures/index.json`, ejecute `scan` y `digest`.
Consola: EventBridge > Scheduler > `compet-dev-scan` y `compet-dev-digest`; errores en las colas `*-dlq`.

### Google Cloud

```bash
make package-gcp
cd infra/terraform/gcp && cp terraform.tfvars.example terraform.tfvars && terraform init && terraform apply
gcloud storage cp -r ../../../sample_data/config gs://$(terraform output -raw bucket_name)/
```
Agent Engine > competitive-analysis-dev > Playground: "Ejecuta scan" y luego "¿Qué cambió en las tasas de Banco Horizonte?". Cloud Scheduler > `compet-dev-scan` > Force run.

### Azure

```bash
cd infra/terraform/azure && cp terraform.tfvars.example terraform.tfvars && terraform init
terraform apply -target=module.base -target=azurerm_container_registry.acr
export ACR_NAME=$(terraform output -raw acr_login_server | cut -d. -f1)
cd ../../.. && make build-azure push-azure TAG=v1
cd infra/terraform/azure && terraform apply -var image_tag=v1       # dos Container Apps Jobs en un entorno
cd ../../.. && python scripts/register_hosted_agent.py --endpoint $(terraform -chdir=infra/terraform/azure output -raw foundry_project_endpoint) \
  --image $ACR_NAME.azurecr.io/competitive-analysis:v1 --model principal --fast-model rapido \
  --storage-url $(terraform -chdir=infra/terraform/azure output -raw storage_account_url) \
  --extra-env "CRAWLER_USER_AGENT=MiEmpresaCI/1.0 (inteligencia@miempresa.com)" --extra-env "SEC_USER_AGENT=Mi Empresa datos@miempresa.com"
```
Portal: Container Apps Jobs > `job-compet-scan-dev` > Run now; Foundry > Agents > competitive-analysis > Playground. Alternativa Bicep con `infra/bicep/main.bicep`.

**Criterio de salida del MVP** (`make eval-live` con su golden set): variaciones de precio 100 %, impacto 100 %, recall de tipos de señal al menos 90 %, afirmaciones del digest verificadas al menos 95 %.

## Fase 2. Piloto (6 semanas)

1. Corra el scan diario sobre los competidores reales. El analista revisa las señales de impacto alto cada mañana (`list_signals` con `impact=alto` o el Excel del digest).
2. Distribuya el digest del lunes al comité comercial; recoja qué battlecards se usaron en ventas.
3. Ajuste: fuentes ruidosas (páginas que cambian por banners o fechas) se reemplazan o se agrega una URL más específica; reglas de impacto en `IMPACT` según su negocio.
4. Mida: señales accionables por semana, horas de investigación manual ahorradas, tiempo desde el cambio del competidor hasta la alerta.

## Fase 3. Producción

- [ ] Distribución: publique el digest en el canal del equipo (Teams, Slack o correo) con el conector de su plataforma o un paso de notificación al final del trabajo programado.
- [ ] Páginas con JavaScript: si un tarifario se renderiza en el navegador, use un navegador administrado (AgentCore Browser, un servicio de renderizado en Cloud Run o Playwright en Container Apps) y guarde el HTML resultante como instantánea.
- [ ] Retención de instantáneas (12 a 24 meses) con lifecycle del almacenamiento: son evidencia de qué publicó el competidor y cuándo.
- [ ] Alertas inmediatas para impacto alto (por ejemplo, cambios de tasa) además del digest semanal.
- [ ] Compuerta de CI con el golden set.

## Fase 4. Operación

| Señal | Acción |
| --- | --- |
| Muchos `unchanged` en 0 y alertas sin contenido | La página cambia por ruido (fechas, banners): use una URL más específica |
| Precios en `invalid` | La cifra no está literal en la página (imagen o JS): revise la fuente |
| `errors` con 403 | `robots.txt` lo prohíbe o el sitio bloquea bots: retire la fuente |
| Afirmaciones descartadas en el digest | El modelo agregó cifras: refuerce `digest.md` |
| `alerts` de inyección | La página contiene instrucciones para IA: el contenido se trató como dato; informe al analista |

## Acceso de usuarios (Entra ID)

Las personas entran con su cuenta de Microsoft Entra ID en las tres nubes y se autorizan por grupo de seguridad. La federación se configura una vez por organización (docs/identidad.md); en este caso solo se indica qué grupos pueden usar el agente:

| Nube | Configuración del caso |
| --- | --- |
| AWS | Asigne la política `competitive-analysis-<env>-invoke` (salida `invoke_policy_name`) al conjunto de permisos del grupo en `platform/infra/terraform/identity/aws-identity-center`. Para descargar salidas: `invoker_read_prefixes = ["<prefijo-de-salidas>/"]`. |
| Google Cloud | `invoker_members = ["principalSet://iam.googleapis.com/locations/global/workforcePools/<pool>/group/<id-grupo-entra>"]` e `invoker_read_prefixes = ["<prefijo-de-salidas>/"]`. |
| Azure | `invoker_group_object_ids = ["<id-grupo-entra>"]` e `invoker_read_prefixes = ["<prefijo-de-salidas>/"]` (Bicep: `invokerGroupObjectIds`, `invokerReadPrefixes`). |

Este caso tiene tareas programadas que invocan el runtime con SigV4, así que en AWS solo admite la ruta A (Terraform y CDK impiden activar el autorizador JWT).

## Runbook

| Síntoma | Causa | Solución |
| --- | --- | --- |
| `Configure CRAWLER_USER_AGENT` | Variable ausente con `WEB_SOURCE=http` | Defínala con nombre del bot y correo |
| `config/watchlist.yaml` no encontrado | Configuración sin cargar | Copie `config/` al almacenamiento |
| `kind inválido` | Tipo de fuente no admitido | Use pricing, product, press, careers u other |
| Benchmark con `error` | Ticker inexistente o sin acceso a EDGAR | Revise el ticker y `SEC_USER_AGENT` |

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
- **Bicep:** `az group delete -n <grupo>` (por ejemplo `rg-competitive-analysis-dev`). El Key Vault y la cuenta de Foundry quedan en eliminación temporal; si va a desplegar de nuevo en el mismo grupo, púrguelos con `az keyvault purge --name <kv>` y `az cognitiveservices account purge -g <grupo> -l <región> -n <cuenta>`.

Requisitos de las herramientas (Terraform, CDK, Docker con ARM64): ver «Requisitos previos» en el [README raíz](../../README.md#requisitos-previos).
