# Caso 22: Programmatic SEO Tool

Genera y mantiene páginas de aterrizaje por combinación de datos propios (aquí: tipo de propiedad, operación y sector de un portal inmobiliario) para captar búsquedas de cola larga. Cada página aporta datos que el sitio tiene y la competencia no: inventario activo, precios, tamaños y servicios, actualizados a diario.

- **Sin datos no hay página:** se crea una combinación solo si tiene un mínimo de anuncios activos propios y demanda de búsqueda medida. Entre el mínimo y un segundo umbral la página existe con `noindex`. Si pierde el mínimo, se retira y redirige a su página índice.
- **Texto verificado en código:** el modelo redacta dos bloques (introducción y lectura del mercado) a partir de los datos de esa página. Una página no se publica si:
  - tiene una cifra que no está en sus datos;
  - menciona otro sector;
  - usa una afirmación prohibida (superlativos, rentabilidad o plusvalía garantizada) o una raya larga;
  - pasa el límite de palabras;
  - es casi duplicada de otra (trigramas en común por encima del 60 %).
  Hay un reintento con los problemas señalados; si persisten, la página queda rechazada.
- **Revisión humana por muestreo:** cada lote generado lleva una muestra (10 %, mínimo 5 páginas) que revisa el dueño editorial. Si rechaza más del 20 % de la muestra, se rechaza el lote completo.
- **El agente no aprueba ni retira:** las aprobaciones y la aplicación de propuestas las ejecuta el dueño editorial con `scripts/owner.py` y su identidad de la nube (Entra ID), que queda registrada.
- **Publicación gradual:** cupo diario (25 por defecto), grupo de control (20 % de las combinaciones elegibles no se publica) para medir el efecto real, sitemap solo con páginas indexables y enlazado interno por tipo y por sector.
- **Monitoreo:** Search Console (API o CSV) propone retirar, mejorar el fragmento o reforzar páginas; el dueño decide.
- **Versión publicada estable:** si los datos de una página publicada cambian, la versión aprobada sigue en línea (texto y datos coherentes) hasta que se aprueba la nueva.

## Qué hay en esta carpeta

| Ruta | Contenido |
| --- | --- |
| `src/seo_agent/dataset.py` | Inventario a combinaciones con estadísticas (mediana, percentiles 10 y 90, precio por m2, servicios) y huella de datos |
| `src/seo_agent/demand.py` | Consultas de búsqueda a combinaciones (sinónimos del config); el resto queda como otras intenciones |
| `src/seo_agent/generate.py` | Solicitud al modelo, controles en código y reintento |
| `src/seo_agent/site.py` | HTML con datos estructurados (BreadcrumbList, ItemList), índices, inicio, 404, redirecciones, sitemap y robots |
| `src/seo_agent/search_console.py` | Desempeño por página: API de Search Console o CSV |
| `src/seo_agent/batch.py` | Generación por lotes: formato de Bedrock Batch, Gemini batch y Foundry Batch |
| `src/seo_agent/app.py` | Acciones `research`, `plan`, `generate`, `publish`, `monitor`, `daily`, `batch_export`, `batch_import` |
| `scripts/owner.py` | Decisiones del dueño con su identidad: `batches`, `review`, `approve`, `proposals`, `apply` |
| `scripts/local_cycle.py` | Ciclo completo en local con el modelo grabado |
| `prompts/` | `blocks` (bloques por página), `intents` (agrupación de otras intenciones), `chat` |
| `sample_data/seo/` | Portal ficticio: 1.800 anuncios en 12 sectores, 229 consultas con volumen, exportación de Search Console y `page_types.yaml` |
| `evals/` | Golden set: demanda, plan, verificación de bloques y detección de errores sembrados |
| `infra/terraform/{aws,gcp,azure}` | Agente, `seo.tf` (sitio con CDN, escritura del agente, Search Console, tareas, rol del dueño), `access.tf` (grupos de Entra ID) |
| `infra/cdk`, `infra/bicep` | Alternativas equivalentes para AWS y Azure |

## Arquitectura

```
inventario (warehouse -> listings.csv) + palabras clave (Search Console, Keyword Planner, Semrush o Ahrefs)
  -> plan diario: combinaciones con datos mínimos y demanda; noindex si son débiles; grupo de control; retiros
  -> generación (modelo rápido): bloques por página -> controles en código -> un reintento -> lote con muestra
  -> DUEÑO revisa la muestra y aprueba o rechaza el lote (scripts/owner.py, su identidad)
  -> publicación dentro del cupo: HTML estático en el bucket del sitio -> CDN (CloudFront, Cloud CDN, Front Door)
  -> monitoreo semanal (Search Console) -> propuestas -> DUEÑO aplica: retirar (redirección) o regenerar
```

| Componente | AWS | Google Cloud | Azure |
| --- | --- | --- | --- |
| Agente | AgentCore Runtime | Agent Engine | Foundry hosted agent |
| Sitio | S3 privado + CloudFront con OAC y función de índice | Bucket + Cloud CDN en balanceador HTTPS externo | Sitio web estático + Azure Front Door con WAF |
| Tareas | EventBridge Scheduler + Lambda | Cloud Scheduler (mensaje al agente) | Container Apps Jobs |
| Search Console | Secreto con cuenta de servicio de solo lectura | Cuenta de servicio del agente (sin llaves) | Secreto en Key Vault |
| Lotes de bajo costo | Bedrock Batch Inference | Gemini batch en Agent Platform | Foundry Batch |

## Resultado con los datos de ejemplo

`make local-cycle` (modelo grabado con errores realistas):

| Paso | Resultado |
| --- | --- |
| Plan | 110 combinaciones con inventario. 62 sin el mínimo de 10 anuncios activos (sin página). De las 48 elegibles, 10 quedan en el grupo de control y 38 se planifican; 16 de ellas con `noindex` (menos de 15 anuncios). |
| Generación | 45 llamadas para 38 páginas. Apartamentos en venta en Piantini: el primer intento compara con Naco, usa "el mejor sector" y una cifra que no está en los datos; el reintento corrige. 35 generadas y 3 rechazadas: Gazcue (dos páginas) inventa "subieron 12 %" en ambos intentos, y casas en alquiler en Piantini queda casi duplicada de otra página. |
| Muestra | 5 páginas al azar del lote. El dueño las revisa con `owner.py review` y aprueba. |
| Publicación | 25 páginas (cupo del día), 10 aprobadas en espera, 6 de las publicadas con `noindex`. Índices por tipo y operación, inicio, 404, sitemap y robots. |
| Monitoreo | Con el CSV de ejemplo, cuando las páginas cumplen 28 días publicadas (la prueba lo simula): apartamentos en venta en Piantini (4.100 impresiones, CTR 1 %) recibe la propuesta de mejorar el fragmento; apartamentos en alquiler en Naco (posición 8,4), la de reforzar. |

## Seguridad y cumplimiento

| Riesgo | Control |
| --- | --- |
| Contenido delgado o duplicado a escala (spam para buscadores) | Mínimo de datos propios y de demanda por página; `noindex` para las débiles; casi duplicados rechazados; cupo diario; muestreo humano por lote; retiro de páginas que pierden datos o no reciben impresiones en 90 días. |
| Cifras inventadas o afirmaciones engañosas | Toda cifra del texto debe estar en los datos de la página; afirmaciones prohibidas configurables; sin menciones de otros sectores. |
| Publicación sin revisión | El agente no tiene herramienta ni acción para aprobar lotes ni aplicar retiros. El dueño lo hace con su identidad (`agentkit.whoami`). |
| Inyección de HTML o script desde los datos | Todo valor se escapa en el HTML. En JSON-LD se codifican `<` y `>` (`<`). La CSP del CDN bloquea scripts (`default-src 'none'`). |
| Exposición de datos internos | El modelo recibe solo estadísticas agregadas de la combinación, sin identificadores de anuncios. El sitio está en un bucket separado de los datos del agente. |
| Acceso al sitio | AWS: bucket privado, solo CloudFront lo lee (OAC). Azure: Front Door con WAF y límite de tasa. Todas: HTTPS obligatorio, HSTS, `nosniff`, `X-Frame-Options`. |
| Credencial de Search Console | Solo lectura. En Google Cloud no hay llaves: se agrega la cuenta de servicio del agente a la propiedad. En AWS y Azure, en el almacén de secretos, sin valor en el estado de Terraform. |
| Trazabilidad | Historial por página (estados, quién y cuándo), lotes con muestra y revisor, reportes diarios y auditoría en `seo/audit/`. |

## Fase 0. Descubrimiento (1 a 2 semanas)

### 0.1 Prueba local
```bash
cd cases/22-programmatic-seo
python -m venv .venv && source .venv/bin/activate
pip install -e "../../platform/agentkit[dev]" -e .
make test          # 19 pruebas: plan, controles, reintento, muestreo, cupo, sitio, retiros, versiones, monitoreo, lotes
make eval          # demanda, plan, verificación de bloques y detección de errores sembrados
make local-cycle   # ciclo completo; abra .data/seo/site/alquiler/apartamento/naco/index.html
```

### 0.2 Datos y alcance
1. **Inventario:** exporte del warehouse a `seo/data/listings.csv` con las columnas del ejemplo (`listing_id, type, operation, sector, price_usd, m2, bedrooms, amenities, status, updated_at`). Programe la exportación diaria antes del ciclo (06:00).
2. **Demanda:** exporte consultas y volumen mensual a `seo/data/search_terms.csv` (`query, monthly_volume, difficulty`) desde Search Console, Keyword Planner, Semrush o Ahrefs.
3. **Tipo de página:** ajuste `seo/config/page_types.yaml` con el dueño editorial:
   - URL, título y H1;
   - mínimos (`min_active_listings`, `noindex_below`, `min_monthly_volume`);
   - límites de palabras, sinónimos y afirmaciones prohibidas;
   - ritmo (`publish_per_day`), grupo de control y muestreo.
   - `site.base_url` debe ser el dominio final: las URL canónicas y el sitemap salen de ahí.
4. **Línea base:** tráfico orgánico actual de las secciones equivalentes y páginas indexadas (Search Console > Indexación).
5. **Otras intenciones:** `research` agrupa las consultas que no encajan en el tipo piloto y propone tipos de página nuevos, con los datos que necesitarían. El dueño decide si alguno merece un tipo; las consultas que el modelo agregue y no estén en los datos se descartan.

## Fase 1. MVP (3 semanas)

### 1.1 AWS
```bash
make package-scheduler-aws
cd infra/terraform/aws && cp terraform.tfvars.example terraform.tfvars   # modelos; site_domain y acm_certificate_arn si ya tiene dominio
terraform init && terraform apply -target=module.base
export ECR_URL=$(terraform output -raw ecr_repository_url) BUCKET=$(terraform output -raw bucket_name)
cd ../../.. && make build-aws push-aws TAG=v1 && make upload-aws
cd infra/terraform/aws && terraform apply -var image_tag=v1
ARN=$(terraform output -raw agent_runtime_arn); SID=$(uuidgen)$(uuidgen | cut -c1-8)
for A in plan generate; do
  aws bedrock-agentcore invoke-agent-runtime --agent-runtime-arn $ARN --runtime-session-id $SID --cli-binary-format raw-in-base64-out \
    --payload "{\"action\":\"$A\",\"user\":\"<su-usuario>\"}" r.json && cat r.json; echo
done
```
El dueño editorial, con su sesión de IAM Identity Center y la política `owner_policy_name` en su conjunto de permisos:
```bash
cd ../../.. && export AGENT_CLOUD=aws AGENT_BUCKET=$BUCKET
python scripts/owner.py batches
python scripts/owner.py review --batch <id>
python scripts/owner.py approve --batch <id> [--reject <page_id>]
```
Publicación (o espere al ciclo diario de las 06:00, que planifica, publica lo aprobado y arma el siguiente lote):
```bash
aws bedrock-agentcore invoke-agent-runtime --agent-runtime-arn $ARN --runtime-session-id $SID --cli-binary-format raw-in-base64-out \
  --payload '{"action":"publish"}' r.json && cat r.json
curl -sI https://$(cd infra/terraform/aws && terraform output -raw site_cdn_domain)/alquiler/apartamento/
```
- **Dominio:** cree el certificado en ACM (us-east-1) con validación DNS, aplique con `site_domain` y `acm_certificate_arn`, y apunte el dominio a la salida `site_cdn_domain` (CNAME o alias de Route 53).
- **Consola:** CloudFront > Distribuciones (comportamiento, función `-index`, política de encabezados); S3 > bucket `-site-` (objetos publicados); EventBridge > Scheduler (`seo-daily`, `seo-monitor`); CloudWatch > Logs.
- **Alternativa CDK:** `cdk deploy -c env=dev -c model_id=... -c fast_model_id=... -c model_arns=... [-c site_domain=... -c acm_certificate_arn=...] [-c gsc_site_url=...]` (las reglas de EventBridge van en UTC).

### 1.2 Google Cloud
```bash
make package-gcp
cd infra/terraform/gcp && cp terraform.tfvars.example terraform.tfvars   # modelos, site_domain, owner_members
terraform init && terraform apply
export BUCKET=$(terraform output -raw bucket_name) && cd ../../.. && make upload-gcp
```
- **Dominio:** cree un registro A con la salida `site_ip`. El certificado administrado pasa a `ACTIVE` cuando el DNS resuelve (Red > Balanceo de cargas > Certificados); puede tardar hasta una hora.
- **Agente:** consola Agent Platform > Agent Engine > `programmatic-seo-dev` > Playground. Pida "planifica y genera las páginas".
- **Dueño:** con su sesión federada (`gcloud auth login --login-config=...`):
  ```bash
  AGENT_CLOUD=gcp AGENT_BUCKET=$BUCKET GOOGLE_CLOUD_PROJECT=<proyecto> python scripts/owner.py approve --batch <id>
  ```
- **Tareas:** Cloud Scheduler envía al agente los mensajes de `daily_cycle` (diario) y `monitor_pages` (lunes).
- **Sin dominio** (`site_domain` vacío): solo se crea el bucket del sitio, útil para revisar el HTML antes de exponerlo.

### 1.3 Azure
```bash
cd infra/terraform/azure && cp terraform.tfvars.example terraform.tfvars && terraform init
terraform apply -target=module.base -target=azurerm_container_registry.acr
export ACR_NAME=$(terraform output -raw acr_login_server | cut -d. -f1)
cd ../../.. && make build-azure push-azure TAG=v1
make upload-azure STORAGE_ACCOUNT=$(cd infra/terraform/azure && terraform output -raw storage_account_url | cut -d/ -f3 | cut -d. -f1) CONTAINER=agent-data
cd infra/terraform/azure && terraform apply -var image_tag=v1
python ../../../scripts/register_hosted_agent.py --endpoint $(terraform output -raw foundry_project_endpoint) \
  --image $(terraform output -raw acr_login_server)/programmatic-seo:v1 --model principal --fast-model rapido \
  --storage-url $(terraform output -raw storage_account_url) --env dev \
  $(terraform output -json hosted_agent_extra_env | python -c "import json,sys; print(' '.join(f'--extra-env {k}={v}' for k,v in json.load(sys.stdin).items()))")
```
- **Dominio:** cree el CNAME hacia `site_frontdoor_host` y el TXT `_dnsauth.<dominio>` con `custom_domain_validation_token`. Front Door emite el certificado administrado.
- **Dueño:** con `az login` y su grupo en `owner_group_object_ids`, ejecute `AGENT_CLOUD=azure AZURE_STORAGE_ACCOUNT_URL=... AGENT_CONTAINER=agent-data python scripts/owner.py ...`.
- **Consola:** Front Door > `afd-programmatic-seo-dev` (ruta, conjunto de reglas `seguridad`, directiva WAF); cuenta `stseo...` > Sitio web estático; Container Apps > Trabajos (`seo-daily`, `seo-monitor`).
- **Alternativa Bicep:** `az deployment group create -g rg-programmatic-seo-dev -f infra/bicep/main.bicep -p infra/bicep/main.bicepparam -p 'ownerGroupObjectIds=["<id>"]'`. Después active el sitio web estático con el comando de la salida `enableStaticWebsite` (es una propiedad del plano de datos que ARM no expone).

### 1.4 Ciclo del dueño editorial (cualquier nube)
1. `owner.py batches`: lotes pendientes y su muestra.
2. `owner.py review --batch <id>`: datos y bloques de cada página de la muestra. Revise:
   - que cada cifra coincida con la tabla de datos;
   - que el texto sea útil para quien busca, no relleno;
   - el tono.
3. `owner.py approve --batch <id> [--reject <page_id> ...]`: las rechazadas se vuelven a planificar en el siguiente ciclo. Más del 20 % rechazado rechaza el lote.
4. Semanalmente: `owner.py proposals` y `owner.py apply --accept <page_id>:retirar --accept <page_id>:mejorar_snippet`.

**Criterio de salida del MVP:**
- 100 % de las páginas publicadas pasan los controles.
- Muestra revisada sin rechazos por cifras.
- Las páginas del piloto aparecen como indexadas en Search Console (Indexación > Páginas) en 2 a 4 semanas.

## Fase 2. Piloto (6 a 8 semanas)

1. **Search Console por API:**
   - Google Cloud: agregue la salida `agent_service_account_for_search_console` como usuario restringido de la propiedad (Search Console > Configuración > Usuarios y permisos) y aplique con `gsc_site_url`.
   - AWS y Azure: cree en Google Cloud una cuenta de servicio sin roles, genere su llave JSON y agréguela como usuario restringido de la propiedad. Cárguela:
     - AWS: `aws secretsmanager put-secret-value --secret-id $(terraform output -raw gsc_secret_arn) --secret-string file://gsc-reader.json`
     - Azure: `az keyvault secret set --vault-name <kv> --name seo-gsc --file gsc-reader.json`
     Borre el archivo local.
2. **Sitemap:** envíe `https://<dominio>/sitemap.xml` en Search Console > Sitemaps. Enlace la página índice desde la navegación del portal para que los buscadores la descubran.
3. **Medición contra el grupo de control:** después de 6 semanas, compare impresiones y clics de las publicadas con las búsquedas de las combinaciones del grupo de control (sin página). El dueño decide ampliar el ritmo solo si la diferencia es positiva y la tasa de indexación supera el 70 %.
4. **Generación por lotes** (más de unos cientos de páginas):
   1. `batch_export` (acción con `cloud`).
   2. Lote en la consola de cada nube con el JSONL resultante: Bedrock > Batch inference; Agent Platform > Batch predictions; Foundry > Batch.
   3. `batch_import` con `output_key`.
   Las páginas importadas pasan por los mismos controles y la misma muestra.

## Fase 3. Producción (3 a 4 semanas)

- [ ] Dominio con certificado propio, WAF (AWS: `waf_web_acl_arn`; Azure: Premium si la política exige reglas administradas) y logs del CDN (`cdn_log_bucket_domain`).
- [ ] Exportación diaria del inventario automatizada antes de las 06:00, con alerta si no llega (el plan usaría datos viejos).
- [ ] Revisión de muestra como rutina semanal del dueño, con suplente en el grupo de Entra ID.
- [ ] Redirecciones 301 en el CDN si el volumen de retiros lo justifica (ver Redirecciones).
- [ ] Alertas: lote rechazado, más del 10 % de páginas rechazadas en la generación, caída de páginas indexadas.

## Fase 4. Escala

- Más tipos de página con la misma disciplina, solo donde haya datos propios. Por ejemplo, rangos de precio por sector o proyectos nuevos por zona, a partir de las intenciones que agrupa `research`.
- Otras ciudades: `site.city` y sectores por ciudad.
- Páginas por anuncio fuera de este caso: ya las genera el portal.

## Redirecciones

Al retirar una página, el agente reemplaza su HTML por una redirección inmediata (meta refresh de 0 segundos, canónica a la página índice y `noindex`) y registra la ruta en `redirects.json`. Google interpreta el meta refresh inmediato como redirección permanente. Para respuestas 301 del servidor, use `redirects.json` como fuente:

| Nube | Opción |
| --- | --- |
| AWS | CloudFront Functions con KeyValueStore |
| Google Cloud | Reglas de redirección en el URL map |
| Azure | Conjunto de reglas de Front Door |

## Acceso de usuarios (Entra ID)

Las personas entran con su cuenta de Microsoft Entra ID en las tres nubes y se autorizan por grupo de seguridad. La federación se configura una vez por organización (docs/identidad.md); en este caso solo se indican los grupos:

| Nube | Configuración del caso |
| --- | --- |
| AWS | Asigne `programmatic-seo-<env>-invoke` (salida `invoke_policy_name`) al conjunto de permisos del equipo de SEO, y `programmatic-seo-<env>-owner` (salida `owner_policy_name`) al del dueño editorial, en `platform/infra/terraform/identity/aws-identity-center` (ejemplo: grupo `AgentesIA-SEO`). Para descargar reportes: `invoker_read_prefixes = ["seo/reports/"]`. |
| Google Cloud | `invoker_members` con el grupo de SEO (`principalSet://iam.googleapis.com/locations/global/workforcePools/<pool>/group/<id-grupo-entra>`) e `invoker_read_prefixes = ["seo/reports/"]`. Dueño: `owner_members` (carpeta administrada `seo/`). |
| Azure | `invoker_group_object_ids` e `invoker_read_prefixes = ["seo/reports/"]`. Dueño: `owner_group_object_ids` (Bicep: `invokerGroupObjectIds`, `invokerReadPrefixes`, `ownerGroupObjectIds`). |

Este caso tiene tareas programadas: en AWS use la ruta A (IAM Identity Center); el autorizador JWT (ruta B) desactiva SigV4 y las tareas no podrían invocar el runtime.

## Runbook

| Síntoma | Causa | Solución |
| --- | --- | --- |
| Muchas páginas `rechazada` por cifras | El modelo calcula o redondea | Revise el prompt `blocks`. Si la cifra es legítima (derivada de los datos), agréguela a los datos de la página en `dataset.py`, nunca relaje el control. |
| `casi duplicado` frecuente | Combinaciones con datos casi iguales o un modelo poco variado | Revise si ambas combinaciones merecen página. Suba `min_active_listings` o ajuste el prompt. No suba el umbral sin el dueño. |
| `solo se rechazan páginas de la muestra revisada` | `--reject` con una página fuera de la muestra | Rechace solo páginas de la muestra; las demás se corrigen en el siguiente lote. |
| `el lote está aprobado` o `rechazado` | El lote ya se revisó | `owner.py batches` muestra los pendientes. |
| No se publica nada | Cupo del día agotado o sin páginas aprobadas | `publish` informa `quota_left` y `pending_approved`. |
| 403 o 404 en `/ruta/` (AWS) | Falta la función de índice o el objeto | CloudFront > Funciones > `-index` publicada y asociada; objeto `ruta/index.html` en el bucket. |
| Certificado de Google en `PROVISIONING` | El DNS aún no apunta a `site_ip` | Corrija el registro A y espere. |
| Front Door 404 | Sitio web estático sin activar (Bicep) | Ejecute el comando de `enableStaticWebsite`. |
| Search Console 403 | La cuenta no es usuario de la propiedad o `GSC_SITE_URL` no coincide | Agregue la cuenta en Search Console y use el identificador exacto (`sc-domain:` o la URL con barra final). |
| `no se pudo determinar la identidad del dueño editorial` | Sin sesión de la nube | `aws sso login`, `gcloud auth login --login-config=...` o `az login`. |

## Costos

El agente cobra por uso: tokens del modelo, tiempo de ejecución del runtime y almacenamiento. Estos recursos del caso cobran aunque nadie use el agente:

| Nube | Recursos con costo aunque no haya uso |
| --- | --- |
| AWS | Llave de KMS del caso (cobro mensual por llave); Repositorio de ECR (almacenamiento de imágenes); Secretos de Secrets Manager (cobro mensual por secreto); CloudFront y, si lo agrega, AWS WAF (cuota mensual por regla) |
| Google Cloud | Llave de Cloud KMS del caso (cobro mensual por versión de llave); Repositorio de Artifact Registry (almacenamiento); Regla de reenvío del balanceador HTTPS global (cobro por hora) |
| Azure | Container Registry Standard (cobro diario mientras exista); Log Analytics y Application Insights (cobro por datos ingeridos); Front Door Standard y su directiva WAF (cuota mensual base) |

Antes de desplegar, calcule el costo en su región con la calculadora oficial de cada nube ([AWS](https://calculator.aws/), [Google Cloud](https://cloud.google.com/products/calculator), [Azure](https://azure.microsoft.com/pricing/calculator/)). Al terminar una prueba, elimine lo desplegado (sección Limpieza).

## Limpieza

Fuera de prod, los buckets, el repositorio de imágenes y las llaves se eliminan con el despliegue. En prod están protegidos a propósito: vacíe los buckets y quite la protección antes de eliminar.

- **Terraform:** desde `infra/terraform/<nube>`, `terraform destroy` con el mismo `terraform.tfvars` que usó para desplegar.
- **CDK:** desde `infra/cdk`, `cdk destroy` con los mismos parámetros `-c` que usó en `cdk deploy`.
- **Bicep:** `az group delete -n <grupo>` (por ejemplo `rg-programmatic-seo-dev`). El Key Vault y la cuenta de Foundry quedan en eliminación temporal; si va a desplegar de nuevo en el mismo grupo, púrguelos con `az keyvault purge --name <kv>` y `az cognitiveservices account purge -g <grupo> -l <región> -n <cuenta>`.
- **Secretos de AWS:** quedan 7 días en recuperación. Para desplegar de nuevo con el mismo nombre antes de ese plazo, restáurelos o bórrelos con `aws secretsmanager delete-secret --force-delete-without-recovery --secret-id <arn>`.
- Los buckets del sitio público no se vacían solos en AWS ni en Google Cloud. Vacíelos antes de `terraform destroy` (`aws s3 rm s3://<bucket> --recursive`, `gcloud storage rm "gs://<bucket>/**"`).

Requisitos de las herramientas (Terraform, CDK, Docker con ARM64): ver «Requisitos previos» en el [README raíz](../../README.md#requisitos-previos).
