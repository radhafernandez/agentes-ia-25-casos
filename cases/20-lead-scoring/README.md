# Caso 20: Lead Scoring Agent

Prioriza los leads para que el equipo comercial dedique su tiempo a los de mayor probabilidad de conversión. Cada lead nuevo del CRM se enriquece, se puntúa, se explica en lenguaje natural, se asigna al vendedor correcto y recibe un primer mensaje sugerido que el vendedor decide si envía.

**Principio de diseño: modelo predictivo para puntuar, modelo de lenguaje para extraer y explicar.**
- **Puntuación:** regresión logística regularizada entrenada con el historial del CRM. Es calibrada y barata, y la explicación es exacta: la contribución de cada variable es su coeficiente por el valor estandarizado.
- **Formato del modelo:** se exporta como JSON, sin pickle. Cargarlo no ejecuta código.
- **Modelo de lenguaje:** lee el mensaje libre del prospecto y extrae presupuesto, plazo, rol en la decisión, necesidad y competidor.
- **Cita obligatoria:** cada señal trae su frase textual. Si la frase no está en el mensaje, la señal se descarta.
- **Explicación y borrador:** el modelo de lenguaje los redacta con controles en código. No puede usar cifras ajenas a los hechos ni prometer precio, descuento o garantía.
- **Asignación determinista:** por vertical, territorio, carga del vendedor y decil (`routing.yaml`).
- **Grupo de control:** 10 % de los leads, estable por hash. Se atienden como siempre, sin puntuación visible. Mide el efecto real y evita la profecía autocumplida.
- **MLOps:**
  - Validación temporal (los últimos 3 meses no entrenan).
  - Compuerta antes de publicar: AUC, lift del decil superior y error de calibración.
  - Auditoría por región y tamaño.
  - Publicación solo por el dueño del modelo, con su propia identidad (`scripts/promote_model.py`). El agente puede entrenar candidatos pero no publicarlos.
  - Deriva (PSI), calibración reciente y prueba A/B en el monitoreo diario.
- **Cumplimiento:**
  - El opt-out no se procesa.
  - Sin consentimiento de enriquecimiento no se consulta la fuente firmográfica, y sin consentimiento de contacto no hay borrador.
  - Derecho de supresión con `forget_lead`.

## Qué hay en esta carpeta

| Ruta | Contenido |
| --- | --- |
| `src/lead_agent/features.py` | Variables del modelo (sin país ni región: se reservan para auditar) |
| `src/lead_agent/model.py` | Entrenamiento, validación temporal, compuerta, auditoría por segmento, puntuación, explicación exacta, deriva |
| `src/lead_agent/signals.py` | Señales del texto con cita verificada; inyección: se descarta el texto |
| `src/lead_agent/enrich.py` | Firmografía por dominio (local o proveedor HTTP), con consentimiento y caché de 90 días |
| `src/lead_agent/routing.py` | Asignación por vertical, territorio, carga y decil; grupo de control |
| `src/lead_agent/narrate.py` | Explicación y primer mensaje verificados |
| `src/lead_agent/crm.py` | Conectores local, HubSpot, Salesforce y Dynamics 365 (Dataverse) |
| `src/lead_agent/app.py` | Acciones `score_lead`, `score_pending`, `train`, `record_outcome`, `monitor`, `forget_lead` |
| `scripts/promote_model.py` | Publicación de un candidato por el dueño del modelo, con su identidad de la nube |
| `prompts/` | `signals`, `narrate`, `chat` |
| `sample_data/leads/` | 4.200 leads históricos sintéticos (24 meses), 6 leads nuevos, firmografía, `routing.yaml`, `crm.yaml` |
| `infra/terraform/{aws,gcp,azure}` | Agente, `leads.tf` (secretos, variables, tareas), `access.tf` (grupos de Entra ID) |
| `infra/cdk`, `infra/bicep` | Alternativas nativas de AWS y Azure, con tareas |

## Arquitectura

```
CRM (HubSpot | Salesforce | Dynamics 365)  --cada 15 min-->  score_pending (cursor, idempotente)
        |                                                         |
        |   opt-out: no se procesa                                v
        |                                     consentimiento -> firmografía por dominio (fuente licenciada)
        |                                     mensaje libre  -> señales con cita verificada (modelo rápido)
        |                                                         |
        |                                     variables -> regresión logística (JSON) -> probabilidad, decil, factores
        |                                                         |
        |                                     grupo de control (10 %) | asignación: vertical, territorio, carga, decil
        |                                                         |
        +<-- puntuación, explicación, dueño sugerido, borrador ---+  (control: solo la marca de grupo)
                                                                  |
resultados del vendedor -> record_outcome -> train (mensual) -> compuerta -> dueño del modelo: promote_model.py -> monitor (diario)
```

## Resultado con los datos de ejemplo

Modelo entrenado con 4.200 leads (validación temporal con 506): AUC 0,811; lift del decil superior 2,83; error de calibración 0,039. Ningún segmento de región o tamaño supera la diferencia de calibración de 6 puntos.

| Lead | Resultado |
| --- | --- |
| L-1001, directora financiera de una red de clínicas | Probabilidad 98 %, decil 10. Equipo salud por vertical; vendedora senior. Presupuesto de USD 80,000, plazo del trimestre y rol decisor, cada uno con su cita. Borrador de mensaje. |
| L-1002, estudiante con correo gratuito | Decil 1. Sin enriquecimiento. La explicación del modelo traía una cifra inventada y se reemplazó por la plantilla. |
| L-1003, mensaje con instrucciones para la IA | Se descartan las señales del texto y se marca para revisión; decil 5 con datos estructurados. |
| L-1004, sin consentimiento de enriquecimiento | Sin firmografía. El modelo inventó un presupuesto que el prospecto no menciona: descartado por cita inexistente. |
| L-1005, opt-out | No se procesa ni se escribe en el CRM. |
| L-1006, en inglés, con competidor | Decil 10. El borrador prometía un descuento del 20 %: descartado. |

## Seguridad y cumplimiento

| Riesgo | Control |
| --- | --- |
| Credenciales del CRM o del proveedor de datos | Solo en Secrets Manager, Secret Manager o Key Vault, sin valor en el estado de Terraform. El agente las lee con su identidad (`agentkit.secrets`). En Azure, Dynamics usa la identidad administrada, sin secreto. |
| Datos personales sin base legal | El opt-out no se procesa. Sin consentimiento de enriquecimiento no se consulta la fuente. Solo datos de la empresa, nunca de la persona. Supresión con `forget_lead`. |
| Prompt injection en el formulario | Si el mensaje trae instrucciones para la IA, se descartan sus señales y se marca para revisión. La puntuación y la asignación las calcula el código. |
| Señales o cifras inventadas | Cita textual obligatoria por señal; los montos deben estar en la cita. Explicación y borrador sin cifras ajenas a los hechos. |
| Promesas comerciales | El borrador se descarta si promete precio, descuento o garantía. Nunca se envía: lo decide el vendedor. |
| Sesgo | El modelo no usa país ni región. La auditoría compara calibración por región y tamaño en cada entrenamiento. Si hay alertas, publicar exige una justificación comercial escrita. |
| Modelo malicioso o corrupto | Modelo en JSON (sin pickle). El agente no tiene herramienta ni acción para publicar: lo hace el dueño del modelo con su identidad y un permiso de escritura limitado a `leads/models/` y `leads/audit/`. Exige compuerta aprobada y queda el aprobador. Historial en `leads/models/history/`. |
| Inyección en consultas al CRM | Identificadores y fechas validados con expresiones regulares antes de SOQL u OData. |
| Profecía autocumplida | Grupo de control estable del 10 % atendido como siempre. La prueba A/B se mide en el monitoreo. |
| Acceso de personas | Grupos de Entra ID por nube (`access.tf`; ver "Acceso de usuarios"). Auditoría en `leads/audit/`. |

## Fase 0. Descubrimiento (2 semanas)

### 0.1 Prueba local
```bash
cd cases/20-lead-scoring
python -m venv .venv && source .venv/bin/activate
pip install -e "../../platform/agentkit[dev]" -e .
make test       # 18 pruebas: modelo, señales, consentimiento, control, CRM, MLOps, publicación
make eval       # señales, enrutamiento, políticas y compuerta del modelo
make samples    # regenera los datos sintéticos
```

### 0.2 Datos y definiciones
1. **Historial del CRM:** exporte 12 a 24 meses de leads con resultado. `converted` = 1 si pasó a oportunidad calificada.
   - Columnas: las de `sample_data/leads/history/historico.csv`.
   - Si las señales del texto no existen en el historial, déjelas en `desconocido`. Se acumulan con cada lead puntuado.
   - Sin historial confiable (menos de 500 leads con resultado), empiece con reglas y recolecte datos.
2. **Definición de calificado:** con ventas, defina qué es MQL y SQL, el perfil de cliente ideal y los motivos de descalificación.
3. **Asignación:** escriba `routing.yaml` (territorios, verticales, vendedores, capacidad) y hágalo aprobar por la gerencia comercial.
4. **Base legal:** confirme con legal la base para enriquecer y contactar (consentimiento, interés legítimo) y la retención de datos de prospectos. Referencias: Ley 172-13 en República Dominicana y GDPR si aplica.

**Criterio de salida:** historial exportado, definición de conversión firmada por ventas, `routing.yaml` aprobado.

## Fase 1. MVP (4 semanas)

Los valores secretos se cargan desde archivos que usted crea con un editor (no con `echo` ni en la línea de comandos, para que no queden en el historial ni en la lista de procesos) y que borra al terminar (`shred -u <archivo>`).

### 1.1 Preparar el CRM (consola, una vez)
Cree los campos que escribe el agente. Los nombres van en `crm.yaml`; ajústelos si usa otros.
- **HubSpot:**
  1. Configuración > Propiedades > Contacto: cree `ai_lead_score` (número), `ai_lead_decile` (número), `ai_lead_explanation` (texto de varias líneas), `ai_suggested_owner`, `ai_first_message_draft`, `ai_model_version` y `ai_control_group` (casilla).
  2. Configuración > Integraciones > Aplicaciones privadas: cree una con los alcances `crm.objects.contacts.read` y `crm.objects.contacts.write`, y copie el token.
- **Salesforce:**
  1. Configuración > Gestor de objetos > Prospecto: cree los campos personalizados (`AI_Lead_Score__c`, etc.) y actualice `crm.yaml`.
  2. Gestor de aplicaciones: cree una aplicación conectada con OAuth y **flujo de credenciales de cliente**.
  3. Como usuario de ejecución, asigne un usuario de integración con un conjunto de permisos que solo lea y edite Prospectos y esos campos.
- **Dynamics 365:**
  1. Power Apps > Tablas > Cliente potencial: cree las columnas (`new_aileadscore`, etc.) y actualice `crm.yaml`.
  2. Centro de administración de Power Platform > Entorno > Configuración > Usuarios de aplicación > Nuevo. Elija la aplicación: en Azure, la identidad administrada `id-lead-scoring-<env>`; en AWS o Google Cloud, un registro de aplicación de Entra ID con secreto.
  3. Asigne un rol de seguridad personalizado con lectura y escritura solo de Clientes potenciales.

### 1.2 AWS
```bash
cd infra/terraform/aws && cp terraform.tfvars.example terraform.tfvars
# modelos; crm_provider, enrichment_provider y alert_webhook_url (o déjelos en local para la demo)
terraform init && terraform apply -target=module.base
export ECR_URL=$(terraform output -raw ecr_repository_url) BUCKET=$(terraform output -raw bucket_name)
cd ../../.. && make build-aws push-aws package-scheduler-aws TAG=v1 && make upload-aws
cd infra/terraform/aws && terraform apply -var image_tag=v1
# Credencial del CRM (si crm_provider no es local):
aws secretsmanager put-secret-value --secret-id $(terraform output -raw crm_secret_arn) --secret-string file://crm.txt && shred -u crm.txt
```
Entrene el primer modelo con el agente y publíquelo como dueño del modelo, con su sesión de IAM Identity Center (necesita la política `model_owner_policy_name`):
```bash
ARN=$(terraform output -raw agent_runtime_arn); SID=$(uuidgen)$(uuidgen | cut -c1-8)
aws bedrock-agentcore invoke-agent-runtime --agent-runtime-arn $ARN --runtime-session-id $SID \
  --cli-binary-format raw-in-base64-out --payload '{"action":"train","user":"<su-usuario>"}' r.json && cat r.json
aws s3 cp s3://$BUCKET/leads/models/candidates/<version>/ficha.xlsx .      # revise métricas y segmentos
cd ../../.. && AGENT_CLOUD=aws AGENT_BUCKET=$BUCKET python scripts/promote_model.py --version <version>
cd infra/terraform/aws && aws bedrock-agentcore invoke-agent-runtime --agent-runtime-arn $ARN --runtime-session-id $SID \
  --cli-binary-format raw-in-base64-out --payload '{"action":"score_pending"}' r.json && cat r.json
```
Consola: EventBridge > Reglas (`leads-<env>-score`, `-train`, `-monitor`), CloudWatch > Logs, S3 > `leads/scored/`. Alternativa CDK: `make package-scheduler-aws && cd infra/cdk && cdk deploy -c env=dev -c model_id=... -c fast_model_id=... -c model_arns=... [-c crm_provider=...]`.

### 1.3 Google Cloud
```bash
make package-gcp
cd infra/terraform/gcp && cp terraform.tfvars.example terraform.tfvars   # modelos e integraciones
terraform init && terraform apply
export BUCKET=$(terraform output -raw bucket_name)
cd ../../.. && make upload-gcp
gcloud secrets versions add lead-scoring-dev-crm --data-file=crm.txt && shred -u crm.txt   # si crm_provider no es local
```
Consola: Agent Platform > Agent Engine > `lead-scoring-dev` > Playground.
1. "Entrena un modelo candidato" (herramienta `train_model`).
2. Revise `leads/models/candidates/<versión>/ficha.xlsx` en Cloud Storage.
3. Publique como dueño del modelo, con su sesión federada (`gcloud auth login --login-config=...`) y el permiso `model_owner_members`: `AGENT_CLOUD=gcp AGENT_BUCKET=$BUCKET GOOGLE_CLOUD_PROJECT=<proyecto> python scripts/promote_model.py --version <versión>`.
4. Cloud Scheduler muestra las tareas `leads-dev-score`, `-train` y `-monitor`.

Si el modelo solo se ofrece en el endpoint global, use `model_location = "global"`.

### 1.4 Azure
```bash
cd infra/terraform/azure && cp terraform.tfvars.example terraform.tfvars && terraform init
terraform apply -target=module.base -target=azurerm_container_registry.acr
export ACR_NAME=$(terraform output -raw acr_login_server | cut -d. -f1)
cd ../../.. && make build-azure push-azure TAG=v1
make upload-azure STORAGE_ACCOUNT=$(cd infra/terraform/azure && terraform output -raw storage_account_url | cut -d/ -f3 | cut -d. -f1) CONTAINER=agent-data
cd infra/terraform/azure && terraform apply -var image_tag=v1
az keyvault secret set --vault-name $(terraform output -raw key_vault_uri | cut -d/ -f3 | cut -d. -f1) -n lead-crm --file crm.txt && shred -u crm.txt   # si aplica
terraform output -json hosted_agent_extra_env   # una --extra-env por variable al registrar el hosted agent
python ../../../scripts/register_hosted_agent.py --endpoint $(terraform output -raw foundry_project_endpoint) \
  --image $(terraform output -raw acr_login_server)/lead-scoring:v1 --model principal --fast-model rapido \
  --storage-url $(terraform output -raw storage_account_url) --env dev --extra-env CRM_PROVIDER=local --extra-env ENRICHMENT_PROVIDER=local
az containerapp job start -g $(terraform output -raw resource_group) -n job-leads-train-dev
# Publicación por el dueño del modelo (grupo en model_owner_group_object_ids), con su cuenta de Entra ID:
az login && AGENT_CLOUD=azure AZURE_STORAGE_ACCOUNT_URL=$(terraform output -raw storage_account_url) AGENT_CONTAINER=agent-data \
  python ../../../scripts/promote_model.py --version <version>
```
Para cargar datos y secretos, su usuario necesita Storage Blob Data Contributor y Key Vault Secrets Officer. Consola: Container Apps > Trabajos (`score`, `train`, `monitor`) > Historial de ejecuciones; portal de Foundry > Agentes > `lead-scoring` > Playground. Alternativa Bicep: `az deployment group create -g rg-lead-scoring-dev -f infra/bicep/main.bicep -p infra/bicep/main.bicepparam`.

### 1.5 Validación del MVP
1. AUC y lift del decil superior en la ficha del modelo. Con datos reales, el umbral de la compuerta es AUC de 0,70 o más y lift de 2 o más; ajústelo en `POLICY` o con `policy` en la acción `train`.
2. Cinco variables de enriquecimiento de mayor valor confirmadas con ventas.
3. Revisión de 50 explicaciones por dos vendedores: claras y fieles a los factores.

**Criterio de salida del MVP:**
- Compuerta aprobada con validación temporal.
- Cero señales sin cita en el golden set real.
- Cero borradores con promesas comerciales.

## Fase 2. Piloto (6 a 8 semanas)

1. Active la escritura en el CRM (`write_back: true`). Mantenga `assign_owner: false`: el dueño queda como sugerencia y el gerente asigna.
2. Prueba A/B: el grupo de control (10 %) se atiende como siempre. Para una comparación más fuerte, suba `control_group_pct` a 50 durante el piloto.
3. Los vendedores registran resultados y observaciones (`record_outcome`, `puntuacion_alta` o `puntuacion_baja`) desde el chat del agente o una automatización del CRM.
4. Mida, en el reporte diario `leads/reports/<fecha>/rendimiento.xlsx`:
   - tiempo de primera respuesta;
   - conversión a oportunidad por decil y por fuente;
   - conversión del grupo tratado frente al de control;
   - ciclo de venta.

## Fase 3. Producción (4 semanas)

- [ ] MLOps: reentrenamiento mensual automático (candidato) y publicación solo por el dueño del modelo con `scripts/promote_model.py`.
- [ ] Alertas de deriva (PSI mayor a 0,2) y de calibración (más de 5 puntos), por webhook.
- [ ] Auditoría de sesgo en cada candidato. Las alertas exigen justificación comercial escrita, que queda en el historial del modelo.
- [ ] `assign_owner: true` solo si el piloto muestra que la asignación automática no empeora la conversión del grupo tratado.
- [ ] Cumplimiento:
  - opt-out respetado de punta a punta;
  - fuente firmográfica con licencia vigente;
  - retención de `leads/` con reglas de ciclo de vida;
  - `forget_lead` conectado a las solicitudes de supresión.
- [ ] Panel de rendimiento por fuente para marketing (el Excel del monitoreo, o la tabla de `leads/scored/` exportada a Athena, BigQuery o Fabric).

## Fase 4. Escala

- Puntuación de cuentas (account-based) y de oportunidades abiertas (probabilidad de cierre), con el mismo patrón: modelo calibrado, compuerta y auditoría.
- Nutrición automática por correo para los deciles 1 a 3, con el consentimiento de contacto.
- Comparar con gradient boosting calibrado cuando el historial supere unos 20.000 leads. Mantenga la explicación con SHAP y el formato sin pickle (por ejemplo, exportando árboles a JSON).

## Acceso de usuarios (Entra ID)

Las personas entran con su cuenta de Microsoft Entra ID en las tres nubes y se autorizan por grupo de seguridad. La federación se configura una vez por organización (docs/identidad.md); en este caso solo se indica qué grupos pueden usar el agente:

| Nube | Configuración del caso |
| --- | --- |
| AWS | Asigne la política `lead-scoring-<env>-invoke` (salida `invoke_policy_name`) al conjunto de permisos del grupo en `platform/infra/terraform/identity/aws-identity-center`. Para descargar reportes: `invoker_read_prefixes = ["leads/reports/", "leads/models/candidates/"]`. |
| Google Cloud | `invoker_members = ["principalSet://iam.googleapis.com/locations/global/workforcePools/<pool>/group/<id-grupo-entra>"]` e `invoker_read_prefixes = ["leads/reports/", "leads/models/candidates/"]`. |
| Azure | `invoker_group_object_ids = ["<id-grupo-entra>"]` e `invoker_read_prefixes = ["leads/reports/", "leads/models/candidates/"]` (Bicep: `invokerGroupObjectIds`, `invokerReadPrefixes`). |

Este caso tiene tareas programadas que invocan el runtime con SigV4, así que en AWS solo admite la ruta A (Terraform y CDK impiden activar el autorizador JWT). Los vendedores ven la puntuación en el CRM, no en la nube: solo marketing, la gerencia comercial y el dueño del modelo necesitan acceso al agente. El dueño del modelo recibe además el permiso de publicación: la política `lead-scoring-<env>-model-owner` (AWS), `model_owner_members` (Google Cloud) o `model_owner_group_object_ids` (Azure; Bicep: `modelOwnerGroupObjectIds`).

## Runbook

| Síntoma | Causa | Solución |
| --- | --- | --- |
| `no hay modelo vigente` | No se ha publicado ningún modelo | `train` y luego `scripts/promote_model.py` por el dueño del modelo |
| `AccessDenied` o 403 al publicar | La identidad no tiene el permiso de dueño del modelo | Asigne `model_owner_policy_name` (AWS), `model_owner_members` (Google Cloud) o `model_owner_group_object_ids` (Azure) |
| `historial insuficiente` | Menos de 500 leads para entrenar o 200 para validar | Amplíe la ventana de exportación o empiece con reglas |
| Compuerta rechazada | AUC, lift o calibración bajo el umbral, o caída frente al modelo vigente | Revise la ficha; no publique. Investigue cambios en el CRM (campos, fuentes) |
| `hay segmentos con diferencias de calibración` | Un segmento se sobrestima o subestima más de 6 puntos | Analice la causa; publique solo con justificación comercial escrita |
| Alerta de deriva en `source` | Cambió la mezcla de campañas | Reentrene; si la fuente es nueva, espere resultados antes de confiar en su efecto |
| `equipo sin capacidad` | Todos los vendedores del equipo están al máximo | Ajuste `capacity` o registre resultados para liberar carga |
| Error 401 o 403 del CRM | Token vencido o permisos insuficientes | Rote la credencial en el CRM y actualice el secreto (`put-secret-value`, `versions add`, `az keyvault secret set`) |
| Lead sin borrador | Sin consentimiento de contacto, grupo de control o borrador descartado por los controles | Comportamiento esperado; revise `issues` en `leads/scored/<id>.json` |
| "instrucciones dirigidas a la IA" | El mensaje del prospecto trae texto para la IA | El vendedor revisa el mensaje; la puntuación usa solo datos estructurados |

## Costos

El agente cobra por uso: tokens del modelo, tiempo de ejecución del runtime y almacenamiento. Estos recursos del caso cobran aunque nadie use el agente:

| Nube | Recursos con costo aunque no haya uso |
| --- | --- |
| AWS | Llave de KMS del caso (cobro mensual por llave); Repositorio de ECR (almacenamiento de imágenes); Secretos de Secrets Manager (cobro mensual por secreto) |
| Google Cloud | Llave de Cloud KMS del caso (cobro mensual por versión de llave); Repositorio de Artifact Registry (almacenamiento); Secretos de Secret Manager (cobro mensual por versión activa) |
| Azure | Container Registry Standard (cobro diario mientras exista); Log Analytics y Application Insights (cobro por datos ingeridos) |

Antes de desplegar, calcule el costo en su región con la calculadora oficial de cada nube ([AWS](https://calculator.aws/), [Google Cloud](https://cloud.google.com/products/calculator), [Azure](https://azure.microsoft.com/pricing/calculator/)). Al terminar una prueba, elimine lo desplegado (sección Limpieza).

## Limpieza

Fuera de prod, los buckets, el repositorio de imágenes y las llaves se eliminan con el despliegue. En prod están protegidos a propósito: vacíe los buckets y quite la protección antes de eliminar.

- **Terraform:** desde `infra/terraform/<nube>`, `terraform destroy` con el mismo `terraform.tfvars` que usó para desplegar.
- **CDK:** desde `infra/cdk`, `cdk destroy` con los mismos parámetros `-c` que usó en `cdk deploy`.
- **Bicep:** `az group delete -n <grupo>` (por ejemplo `rg-lead-scoring-dev`). El Key Vault y la cuenta de Foundry quedan en eliminación temporal; si va a desplegar de nuevo en el mismo grupo, púrguelos con `az keyvault purge --name <kv>` y `az cognitiveservices account purge -g <grupo> -l <región> -n <cuenta>`.
- **Secretos de AWS:** quedan 7 días en recuperación. Para desplegar de nuevo con el mismo nombre antes de ese plazo, restáurelos o bórrelos con `aws secretsmanager delete-secret --force-delete-without-recovery --secret-id <arn>`.

Requisitos de las herramientas (Terraform, CDK, Docker con ARM64): ver «Requisitos previos» en el [README raíz](../../README.md#requisitos-previos).
