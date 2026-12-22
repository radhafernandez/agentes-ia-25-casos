# Caso 23: Video to Blog Post Generator

Convierte videos con derechos propios (pódcast en video, webinars, conferencias, demos, clases) en artículos de blog con citas literales y su minuto. También produce capítulos para YouTube, fotogramas de momentos clave, metadatos SEO y piezas derivadas: newsletter, LinkedIn, hilo de X y carrusel de Instagram.

- **Derechos antes de procesar.** Un video entra solo si sus metadatos traen:
  - el titular de los derechos y quién los confirmó;
  - autorizaciones explícitas de cada participante: cita, imagen y si debe validar sus citas.
  Sin eso, no se extrae ni el audio.
- **Transcripción con diarización.** Hay un servicio por nube y un vocabulario que corrige solo mayúsculas y tildes de los nombres conocidos ("logistica caribe" pasa a "Logística Caribe"). No hay corrección aproximada: la transcripción es la fuente de las citas.
- **Hablantes con evidencia.** Cada etiqueta de diarización se asocia a un nombre solo con una frase literal donde la persona se presenta o la presentan. Si no hay evidencia, queda como "Hablante N": no se le atribuyen ideas por nombre ni se la cita.
- **Citas verificadas en código.** Una cita se publica solo si cumple todo esto:
  - está literal en la transcripción;
  - es de la persona a quien se atribuye;
  - esa persona autorizó ser citada;
  - no tiene cortes.
  Se publica el texto de la transcripción con su minuto, no el que escribió el modelo.
- **Fidelidad.** Cada párrafo del artículo indica los segmentos que lo sostienen:
  - el código verifica que existan, que las cifras estén en esos segmentos y que, si el párrafo nombra a alguien, cite un segmento de esa persona;
  - un modelo revisor, distinto del redactor, confirma que el párrafo dice lo que dicen sus segmentos;
  - hay un reintento con los hallazgos; lo que persista queda para el editor.
- **Validación de invitados.** Si un invitado lo exige, el agente prepara un paquete con sus citas y el contexto. El editor registra la respuesta: las citas rechazadas salen del artículo.
- **El agente no aprueba, no publica ni registra respuestas de invitados.** Lo hace el editor con `scripts/editor.py` y su identidad de Entra ID. Al CMS solo llega como borrador o pendiente.
- **Costo por minuto procesado.** Se estima por video y se respetan dos topes: duración máxima por video y minutos por mes.

## Qué hay en esta carpeta

| Ruta | Contenido |
| --- | --- |
| `src/video_agent/transcripts.py` | Transcribe, Speech-to-Text v2 (Chirp 3) y Azure AI Speech: inicio, recogida y normalización con diarización; vocabulario |
| `src/video_agent/media.py` | ffmpeg (incluido en `imageio-ffmpeg`): duración, audio FLAC de 16 kHz y fotogramas |
| `src/video_agent/speakers.py` | Etiquetas de diarización a nombres, con evidencia verificada |
| `src/video_agent/chapters.py` | Capítulos con las reglas de YouTube |
| `src/video_agent/quotes.py` | Verificación literal de citas y de atribución |
| `src/video_agent/article.py` | Redacción, controles, revisor de fidelidad y reintento |
| `src/video_agent/derivatives.py` | Newsletter, LinkedIn, hilo, carrusel y descripción de YouTube, con sus controles |
| `src/video_agent/render.py` | Markdown, HTML escapado, descripción de YouTube y paquete para invitados |
| `src/video_agent/app.py` | Acciones `process`, `status`, `report`; funciones del editor fuera de `ACTIONS` |
| `scripts/editor.py` | Decisiones del editor: `pending`, `review`, `guest`, `redo`, `approve`, `publish`, `withdraw` |
| `scripts/local_cycle.py` | Ciclo completo en local |
| `prompts/` | `speakers`, `chapters`, `article`, `verify`, `derivatives`, `chat` |
| `sample_data/video/` | Episodio ficticio de 7 minutos con tres hablantes: metadatos, salidas de transcripción de las tres nubes y configuración editorial |
| `evals/` | Golden set de citas, hablantes y artículo |
| `infra/terraform/{aws,gcp,azure}` | Agente, `video.tf` (transcripción, tareas, WordPress, rol de editor) y `access.tf` (grupos de Entra ID) |
| `infra/cdk`, `infra/bicep` | Alternativas equivalentes para AWS y Azure |

La guía de estilo de marca y el cliente de WordPress son compartidos con el caso 21 (`agentkit.style` y `agentkit.cms`).

## Arquitectura

```
video + <id>.json (derechos y autorizaciones) en video/inbox/
  -> ciclo cada 15 min: derechos y presupuesto -> audio FLAC -> transcripción con diarización (servicio de la nube)
  -> transcripción normalizada + vocabulario -> hablantes con evidencia -> capítulos
  -> artículo (modelo principal) -> controles + revisor de fidelidad (otro modelo) -> un reintento
  -> fotogramas candidatos -> derivados (modelo rápido) con controles
  -> [paquete para invitados que deben validar] -> EDITOR registra respuestas, elige fotogramas y aprueba
  -> paquete en video/out/<id>/ -> EDITOR publica en WordPress como borrador o pendiente
```

| Componente | AWS | Google Cloud | Azure |
| --- | --- | --- | --- |
| Agente | AgentCore Runtime | Agent Engine | Foundry hosted agent |
| Transcripción | Amazon Transcribe con etiquetas de hablante y vocabulario | Speech-to-Text v2, Chirp 3, diarización y frases de adaptación | Azure AI Speech, transcripción por lotes con diarización |
| Acceso del servicio al audio | Permisos de quien inicia el trabajo (rol del runtime) | Agente de servicio de Speech: lee `video/audio/`, escribe `video/raw/gcp/` | SAS de delegación de usuario, solo lectura, 6 horas, sin llaves |
| Tareas | EventBridge Scheduler + Lambda | Cloud Scheduler (mensaje al agente) | Container Apps Jobs |
| Credencial de WordPress | Secrets Manager, solo el editor | Secret Manager, solo el editor | Key Vault editorial aparte, sin rol del agente |

**Alternativas por nube** (fase 4 o si el volumen lo justifica): Bedrock Data Automation (audio y video con capítulos), Gemini con comprensión nativa de video para detectar diapositivas y demostraciones, y Azure AI Video Indexer o Content Understanding. El contrato con el resto del flujo es el mismo: una transcripción normalizada con diarización.

## Resultado con los datos de ejemplo

`make local-cycle` (transcripción y modelo grabados, video sintético de 7 minutos):

| Paso | Resultado |
| --- | --- |
| Transcripción | 28 segmentos de tres hablantes. Las tres salidas (Transcribe, Speech v2, Azure Speech) se normalizan al mismo texto. El vocabulario corrige "logistica caribe" (2 veces) y "ana lucia perez". |
| Hablantes | Laura Méndez (se presenta), Carlos Rivas y Ana Lucía Pérez (presentados justo antes de hablar), con evidencia literal. |
| Capítulos | 8 capítulos desde 00:00. "Migrar por etapas" duraba 10 segundos y se unió al anterior. |
| Artículo, primer intento | El código detecta: <br>- una cita parafraseada; <br>- una frase de Carlos atribuida a Ana Lucía; <br>- "40 por ciento" sin respaldo en sus segmentos; <br>- un enlace fuera del catálogo. <br>El revisor marca "todas las pymes sin excepción" como no sostenido. La raya larga se corrige sola. |
| Artículo, segundo intento | 527 palabras en 6 secciones, sin hallazgos. 4 citas verificadas: 2 de Carlos y 2 de Ana Lucía, que exige validarlas. |
| Derivados | El primer intento agrega "50 %" y un enlace externo; el segundo pasa. Newsletter, LinkedIn, hilo de 3 publicaciones, carrusel de 3 diapositivas y descripción de YouTube con capítulos. |
| Invitada | Paquete `video/guest-review/ep48/ana-lucia-perez.md` con cada cita y su contexto. El editor registra la respuesta. |
| Aprobación | Ana Lucía no autorizó su imagen: aprobar con fotogramas exige `--confirm-no-people`. Paquete con artículo (md y html), YouTube, newsletter, redes y fotogramas. |
| Costo | 8 llamadas al modelo. Unos USD 0,05 por minuto en modelos (estimación por caracteres), más la transcripción de cada nube: USD 0,016 a 0,024 por minuto con los precios de `settings.yaml`. |

## Seguridad y cumplimiento

| Riesgo | Control |
| --- | --- |
| Citas inexactas o atribuciones falsas | Verificación literal por hablante en código; se publica el texto de la transcripción. No se cita a hablantes sin nombre verificado ni sin autorización. |
| Contenido que pierde matices o agrega lo que no se dijo | Fuentes por párrafo, cifras verificadas, atribución por segmento, revisor de fidelidad con otro modelo y revisión del editor. Validación del invitado cuando la exige. |
| Derechos de imagen y voz | Metadatos obligatorios con titular de derechos y autorizaciones por persona. Sin autorización de imagen, los fotogramas exigen confirmación explícita del editor. Retiro de autorización con `withdraw`: quita las citas de una persona o todo el material derivado del video. |
| Publicación no autorizada | El agente no tiene acción ni herramienta para aprobar ni publicar. La credencial de WordPress la lee solo el editor. En Azure vive en un Key Vault editorial aparte, porque la identidad del agente lee todos los secretos del Key Vault del caso. WordPress recibe borradores o pendientes, nunca publicados. |
| Instrucciones dentro de lo que se dice en el video | La transcripción entra al modelo como contenido no confiable (`untrusted`). Las herramientas no ejecutan acciones con efecto. |
| Exposición del audio | Google Cloud: el agente de servicio de Speech solo lee el audio y solo escribe la salida. Azure: SAS de delegación de usuario de solo lectura por 6 horas, sin llaves de cuenta. AWS: el servicio actúa con los permisos del runtime. |
| Costos | Duración máxima por video y minutos por mes (`budget`). El video que excede queda en `en_espera_presupuesto`. Costo estimado por video y en el reporte mensual. |
| HTML del artículo | Todo texto se escapa. Los enlaces internos salen solo del catálogo. |
| Trazabilidad | Historial de estados, versiones del borrador con la indicación del editor, respuestas de invitados con evidencia y auditoría en `video/audit/`. |

## Fase 0. Descubrimiento (1 semana)

### 0.1 Prueba local
```bash
cd cases/23-video-to-blog
python -m venv .venv && source .venv/bin/activate
pip install -e "../../platform/agentkit[dev]" -e .
make test          # 17 pruebas: transcripción en tres nubes, hablantes, citas, capítulos, artículo, flujo, editor, WordPress
make eval          # citas, hablantes y artículo
make local-cycle   # ciclo completo; revise .data/video/out/ep48/
```

### 0.2 Inventario, derechos y formato
1. **Archivo de videos:** inventaríe los episodios y cruce sus temas con la demanda de búsqueda. Puede usar la investigación del caso 22. Priorice los de temas con búsquedas.
2. **Derechos:** confirme con legal la propiedad del contenido y la autorización de cada invitado para reutilizar sus palabras e imagen. Agregue a los contratos de invitados tres casillas, que alimentan los metadatos de cada video:
   - cita (`quote_consent`);
   - imagen (`image_consent`);
   - validación previa de citas (`quote_review`).
3. **Formato y estilo:** ajuste `video/config/settings.yaml` con el editor:
   - guía de estilo (la misma del caso 21 si ya existe);
   - extensión y número de citas;
   - límites de SEO y de cada canal;
   - precios por minuto;
   - presupuesto.
4. **Enlaces internos:** cargue `video/config/links.csv` con los artículos del blog que se pueden enlazar.
5. **Metadatos de cada video** (`video/inbox/<id>.json`): use como plantilla `sample_data/video/inbox/ep48.json`. `speaker_map` es opcional: si producción ya sabe qué etiqueta es de quién, evita depender de las presentaciones.

## Fase 1. MVP (2 a 3 semanas)

### 1.1 AWS
```bash
make package-scheduler-aws
cd infra/terraform/aws && cp terraform.tfvars.example terraform.tfvars   # modelos, review_model_id, vocabulario, publish_wordpress
terraform init && terraform apply -target=module.base
export ECR_URL=$(terraform output -raw ecr_repository_url) BUCKET=$(terraform output -raw bucket_name)
cd ../../.. && make build-aws push-aws TAG=v1
make upload-aws VIDEO=ep49.mp4 ID=ep49        # ep49.json con derechos y autorizaciones en la carpeta actual
cd infra/terraform/aws && terraform apply -var image_tag=v1
```
- **Procesamiento:** el ciclo corre cada 15 minutos. Para forzarlo: `aws bedrock-agentcore invoke-agent-runtime ... --payload '{"action":"process","user":"<su-usuario>"}'`.
- **Consola:** Amazon Transcribe > Trabajos de transcripción (`video-ep49-...`); S3 > `video/raw/aws/`; EventBridge > Scheduler (`video-process`, `video-report`); CloudWatch > Logs.
- **Vocabulario:** `transcribe_vocabulary_phrases`, con guiones en las frases de varias palabras (`Logística-Caribe`). Los nombres de cada episodio se corrigen además con el vocabulario de los metadatos.
- **Disco:** el runtime copia el video a un directorio temporal para extraer audio y fotogramas. Para videos de más de 2 horas, use la tarea programada con más disco o extraiga el audio con MediaConvert.
- **Alternativa CDK:** `cdk deploy -c env=dev -c model_id=... -c fast_model_id=... -c model_arns=... [-c review_model_id=...] [-c vocabulary=Logística-Caribe] [-c publish_wordpress=true]`.

### 1.2 Google Cloud
```bash
make package-gcp
cd infra/terraform/gcp && cp terraform.tfvars.example terraform.tfvars   # modelos, speech_location, editor_members
terraform init && terraform apply
export BUCKET=$(terraform output -raw bucket_name) && cd ../../.. && make upload-gcp VIDEO=ep49.mp4 ID=ep49
```
- **Ubicación:** Chirp 3 está disponible en las ubicaciones `us` y `eu` de Speech-to-Text v2 (`speech_location`).
- **Procesamiento:** Cloud Scheduler envía `process_pending` al agente cada 15 minutos. También puede pedirlo en Agent Platform > Agent Engine > `video-to-blog-dev` > Playground.
- **Consola:** Speech-to-Text > Operaciones; Cloud Storage > `video/raw/gcp/<id>/`.

### 1.3 Azure
```bash
cd infra/terraform/azure && cp terraform.tfvars.example terraform.tfvars && terraform init
terraform apply -target=module.base -target=azurerm_container_registry.acr
export ACR_NAME=$(terraform output -raw acr_login_server | cut -d. -f1)
cd ../../.. && make build-azure push-azure TAG=v1
cd infra/terraform/azure && terraform apply -var image_tag=v1
python ../../../scripts/register_hosted_agent.py --endpoint $(terraform output -raw foundry_project_endpoint) \
  --image $(terraform output -raw acr_login_server)/video-to-blog:v1 --model principal --fast-model rapido \
  --storage-url $(terraform output -raw storage_account_url) --env dev \
  $(terraform output -json hosted_agent_extra_env | python -c "import json,sys; print(' '.join(f'--extra-env {k}={v}' for k,v in json.load(sys.stdin).items()))")
```
- **Subida del episodio:** `make upload-azure STORAGE_ACCOUNT=<cuenta> CONTAINER=agent-data VIDEO=ep49.mp4 ID=ep49`.
- **Procesamiento:** el trabajo `video-process` de Container Apps corre cada 15 minutos.
- **Consola:** Speech > `spch-video-to-blog-dev` (sin llaves locales); Container Apps > Trabajos > Historial de ejecuciones.
- **Alternativa Bicep:** `az deployment group create -g rg-video-to-blog-dev -f infra/bicep/main.bicep -p infra/bicep/main.bicepparam -p 'editorGroupObjectIds=["<id>"]'`.

### 1.4 Ciclo del editor (cualquier nube)
1. `editor.py pending`: videos en `revisar`, `validacion_invitados`, `borrador` o `aprobado`.
2. `editor.py review --video ep49`: artículo con los segmentos de cada párrafo, citas con minuto, hablantes y su evidencia, hallazgos y fotogramas. Si hay hallazgos, pida otra versión con `editor.py redo --video ep49 --note "<indicación>"`.
3. **Invitados que validan:** envíe `video/guest-review/ep49/<nombre>.md` y registre la respuesta con `editor.py guest --video ep49 --speaker "<Nombre>" [--reject q3] --evidence "<correo y fecha>"`.
4. **Aprobación:** `editor.py approve --video ep49 --frame <archivo.jpg>`. Si algún participante no autorizó su imagen, agregue `--confirm-no-people` solo si los fotogramas elegidos no lo muestran.
5. **Publicación:** `editor.py publish --video ep49 --status pending`. Requiere `WP_CREDENTIALS_SECRET_ID`; en Azure, además `KEY_VAULT_URI` con la salida `editorial_key_vault_uri`.
6. **Derivados:** copie `newsletter.md`, `social.json` y `youtube.txt` de `video/out/ep49/` a sus herramientas. Reemplace `{ARTICLE_URL}` por la URL publicada.

**Evaluación del MVP (10 videos):**
- 100 % de citas textuales: lo exige el código.
- Nada atribuido que no se dijo: cero hallazgos de atribución y de fidelidad en los aprobados.
- Legibilidad calificada por el editor de 1 a 5, con meta de 4 o más.
- Corra `make eval-live` con el golden set real.

## Fase 2. Piloto (4 a 6 semanas)

1. Procese los episodios nuevos de cada semana y 20 del archivo, priorizados por demanda de búsqueda.
2. **Fotogramas y derivados:** el editor elige fotogramas en cada aprobación y publica los derivados en sus canales.
3. **Indicadores:** el reporte mensual (`report`, el día 1, del mes que acaba de cerrar; `monthly_report` con un mes `AAAA-MM` para otro) da:
   - videos y minutos procesados;
   - artículos aprobados y publicados;
   - mediana de horas desde el borrador hasta la aprobación;
   - citas rechazadas por invitados;
   - costo estimado por minuto.
   Agregue el tráfico orgánico a los artículos desde Search Console o la analítica del blog.

## Fase 3. Producción (3 semanas)

- [ ] **Disparo automático:** el ciclo de 15 minutos toma cada video nuevo con sus metadatos. Si necesita inmediatez, conecte el evento de carga (S3 Event Notifications, Eventarc o Event Grid) a la acción `process` con el `video_id`.
- [ ] **Verificación de citas como código:** ya activa y sin opción de desactivarla. Revise el golden set real cada trimestre.
- [ ] **Política de aprobación y de validación con invitados:** casillas en los contratos, plazo de respuesta y quién registra la evidencia.
- [ ] **Control de costos:** topes en `budget`, alerta de presupuesto de la nube y revisión del costo por minuto del reporte contra la factura.
- [ ] **WordPress:** credencial con rol Autor o Editor (no Administrador), contraseña de aplicación rotada cada 90 días.

## Fase 4. Escala

- **Traducción del artículo aprobado** para otras audiencias. Las citas se traducen marcadas como traducción, con el original y el minuto.
- **Archivo consultable:** la herramienta `search_archive` busca en todas las transcripciones y devuelve video, hablante y minuto. Para archivos grandes, indexe las transcripciones en Bedrock Knowledge Bases, Vertex AI Search o Azure AI Search.
- **Comprensión visual:** detectar diapositivas y demostraciones con un modelo multimodal (Gemini con video, Bedrock Data Automation o Video Indexer), para elegir mejores fotogramas.

## Acceso de usuarios (Entra ID)

| Nube | Configuración del caso |
| --- | --- |
| AWS | Asigne al grupo editorial (por ejemplo `AgentesIA-Contenido`) en `platform/infra/terraform/identity/aws-identity-center`: <br>- `video-to-blog-<env>-invoke` (salida `invoke_policy_name`); <br>- `video-to-blog-<env>-editor` (salida `editor_policy_name`). <br>Para descargar paquetes: `invoker_read_prefixes = ["video/out/"]`. |
| Google Cloud | `invoker_members` y `editor_members` con `principalSet://iam.googleapis.com/locations/global/workforcePools/<pool>/group/<id-grupo-entra>`. El editor recibe la carpeta administrada `video/` y, con `publish_wordpress`, el acceso al secreto. |
| Azure | `invoker_group_object_ids`, `editor_group_object_ids` y `secret_officer_object_ids` (quien carga la credencial). <br>Bicep: `invokerGroupObjectIds`, `editorGroupObjectIds` y `secretOfficerObjectIds`. |

Este caso tiene tareas programadas: en AWS use la ruta A (IAM Identity Center); el autorizador JWT (ruta B) desactiva SigV4 y las tareas no podrían invocar el runtime.

## Runbook

| Síntoma | Causa | Solución |
| --- | --- | --- |
| `bloqueado_derechos` | Faltan `rights` o autorizaciones explícitas en los metadatos | Complete el `.json`, borre `video/state/<id>.json` y espere el ciclo. |
| `en_espera_presupuesto` | Se alcanzó `monthly_minutes` | Suba el tope con el dueño del presupuesto o espere al mes siguiente; el ciclo lo retoma solo. |
| Se queda en `transcribiendo` | El trabajo sigue en curso o falló | AWS: consola de Transcribe. Google Cloud: Speech > Operaciones. Azure: `GET` de la URL guardada en `job`. Si falló, el estado pasa a `error`; corrija y borre el estado para reintentar. |
| `revisar` con "sin nombre verificado" | No hubo presentación clara de un hablante | Agregue `speaker_map` a los metadatos y pida `redo`. |
| Muchas citas "no está literal" | El modelo corrige la gramática o la puntuación | Es el control funcionando. Si persiste, revise el prompt `article`; nunca relaje la verificación. |
| Errores de nombres en citas | La transcripción escribió mal un nombre | Agregue el nombre a `vocabulary` (corrige mayúsculas y tildes). Si el error es fonético, agréguelo al vocabulario de Transcribe o a las frases de Chirp y vuelva a transcribir. |
| `PermissionError` al aprobar con fotogramas | Hay participantes sin autorización de imagen | Elija fotogramas sin esas personas y agregue `--confirm-no-people`, o apruebe sin fotogramas. |
| WordPress 401 o 403 | Contraseña de aplicación vencida o rol insuficiente | Genere otra en WordPress (Usuarios > Perfil > Contraseñas de aplicación) y actualice el secreto. |
| Speech de Azure 401 | Falta el rol `Cognitive Services Speech User` o se usa una llave | El recurso no admite llaves locales: use la identidad del agente. |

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
- **Bicep:** `az group delete -n <grupo>` (por ejemplo `rg-video-to-blog-dev`). El Key Vault y la cuenta de Foundry quedan en eliminación temporal; si va a desplegar de nuevo en el mismo grupo, púrguelos con `az keyvault purge --name <kv>` y `az cognitiveservices account purge -g <grupo> -l <región> -n <cuenta>`.
- **Secretos de AWS:** quedan 7 días en recuperación. Para desplegar de nuevo con el mismo nombre antes de ese plazo, restáurelos o bórrelos con `aws secretsmanager delete-secret --force-delete-without-recovery --secret-id <arn>`.

Requisitos de las herramientas (Terraform, CDK, Docker con ARM64): ver «Requisitos previos» en el [README raíz](../../README.md#requisitos-previos).
