# Caso 21: AI Writing Assistant

Produce contenido de marca con calidad profesional y consistente (artículos, newsletters, comunicados, fichas, guiones, correos y versiones para redes). Conoce la guía de estilo, la voz y los productos de la marca, verifica cada dato contra fuentes internas y sigue un flujo editorial con aprobación humana.

- **Flujo con puntos de control:** brief, investigación con fuentes numeradas, esquema, **aprobación del esquema**, redacción, verificación, revisión del editor en Word, **aprobación**, versiones por canal, **aprobación de canales** y publicación (como borrador en el CMS, por defecto).
- **Guía de estilo como código** (`style.yaml`):
  - signos prohibidos (rayas largas), emojis, longitud de oración, términos prohibidos y preferidos y tratamiento (usted o tú);
  - afirmaciones reguladas por dominio y avisos obligatorios.
  - Lo mecánico se corrige en código; lo que cambia el sentido lo corrige el modelo en una ronda de revisión o el editor.
- **Verificación de hechos:**
  - Cada oración con cifra, porcentaje o producto lleva su fuente `[S#]`.
  - El código exige que exista la fuente y que las cifras estén en ella.
  - Un revisor (un modelo distinto del redactor) confirma que la fuente respalda la oración completa y copia la frase textual.
  - Las fuentes obligatorias del brief deben citarse.
- **Similitud:** detecta 10 palabras seguidas copiadas de fuentes de terceros o de piezas anteriores.
- **Canales:** LinkedIn, X, Instagram y correo, con los límites de cada plataforma verificados en código y sin cifras que no estén en el artículo aprobado.
- **El agente no aprueba ni publica:**
  - Las aprobaciones y la publicación las ejecuta el editor con `scripts/editor.py` y su identidad de la nube (Entra ID), que queda como aprobador.
  - El runtime no tiene la credencial del CMS.
  - Los hallazgos críticos y los de hechos de severidad alta bloquean la aprobación; las afirmaciones reguladas exigen un aprobador legal.

## Qué hay en esta carpeta

| Ruta | Contenido |
| --- | --- |
| `src/writer_agent/research.py` | Pasajes de fuentes internas (BM25) y ejemplos de voz |
| `src/writer_agent/style.py` | Reglas de estilo y cumplimiento como código; correcciones seguras |
| `src/writer_agent/factcheck.py` | Afirmaciones, fuentes, cifras, revisor independiente y similitud |
| `src/writer_agent/channels.py` | Límites por plataforma y control de cifras nuevas |
| `src/writer_agent/render.py` | Word con comentarios del verificador; lectura del Word editado; HTML para el CMS |
| `src/writer_agent/publish.py` | WordPress (API REST con contraseña de aplicación) o exportación local |
| `src/writer_agent/app.py` | Acciones `create_brief`, `plan`, `draft`, `record_edit`, `check_text`, `adapt`, `report` |
| `scripts/editor.py` | Decisiones del editor con su identidad: `approve-outline`, `approve`, `publish`, `status` |
| `evals/blind_review.py` | Evaluación ciega: piezas del asistente mezcladas con piezas humanas |
| `prompts/` | `outline`, `draft`, `revise`, `verify`, `channels`, `chat` |
| `sample_data/writing/` | Marca ficticia Nube Clara: guía de estilo, 3 piezas de voz, 3 fuentes propias, 1 de terceros y 1 brief |
| `infra/terraform/{aws,gcp,azure}` | Agente, `writer.tf` (revisor, WordPress, rol de editor), `access.tf` (grupos de Entra ID) |

## Arquitectura

```
brief -> investigación (fuentes internas, pasajes [S#]) -> esquema (modelo principal)
      -> EDITOR aprueba o ajusta el esquema (scripts/editor.py, su identidad)
      -> redacción con guía y ejemplos de voz (modelo principal)
      -> correcciones seguras en código -> verificación: estilo, cumplimiento, hechos (código + revisor), similitud
      -> una ronda de corrección del modelo si hay hallazgos -> borrador.docx con comentarios por hallazgo
      -> EDITOR edita en Word y sube su versión (record_edit: se vuelve a verificar y se mide el cambio)
      -> EDITOR aprueba (bloqueo por hallazgos críticos; aprobador legal para afirmaciones reguladas)
      -> versiones por canal (modelo rápido, límites en código) -> EDITOR aprueba canales
      -> EDITOR publica: WordPress como borrador (o programado) + canales.csv para la herramienta de redes
```

## Resultado con los datos de ejemplo

Brief: artículo sobre recuperación de ransomware para pymes, con dos fuentes obligatorias y versiones para LinkedIn, X y correo.

| Paso | Resultado |
| --- | --- |
| Esquema | El modelo citó una fuente inexistente (S99): se quita antes de mostrar el esquema al editor. |
| Primer borrador | El código corrige una raya larga y "e-mail". El verificador detecta un dato inventado (90 % de empresas, sin fuente), una cifra distinta a la ficha (60 días en lugar de 90), una afirmación regulada ("100 % seguro"), una oración de más de 25 palabras y tuteo. |
| Tras la corrección | Sin hallazgos críticos; 7 afirmaciones, 6 verificadas. El revisor marca "restaura cualquier servidor en menos de una hora": la ficha limita esa garantía a servidores de hasta 500 GB en el plan Empresarial. La aprobación queda bloqueada. |
| Edición | El editor corrige esa oración (cambio del 4 %); la verificación pasa y aprueba. |
| Canales | La primera versión de X superaba 280 caracteres y agregaba una cifra que no está en el artículo (70 %). La segunda cumple. |
| Publicación | HTML sin marcas de fuente, con el aviso de uso de IA de la guía, y `canales.csv`. |

## Seguridad y cumplimiento

| Riesgo | Control |
| --- | --- |
| Afirmaciones falsas o exageradas | Fuente obligatoria por dato, cifras verificadas en código y revisor independiente con cita textual. Bloquean la aprobación. |
| Afirmaciones reguladas (financieras, de salud, de seguridad) | Patrones por dominio en la guía. Hallazgo crítico que solo libera un aprobador legal registrado. |
| Plagio o reproducción de terceros | Fuentes de terceros separadas (`knowledge/terceros/`): se cita el dato, no se copia el texto. Similitud de 10 palabras contra terceros y piezas anteriores. |
| Publicación sin revisión | El agente no tiene herramienta ni acción para aprobar o publicar. El editor lo hace con su identidad (`agentkit.whoami`). En WordPress se crea como borrador por defecto. |
| Credencial del CMS | Solo en el almacén de secretos. La lee el rol de editor, no el runtime. Usuario de WordPress con rol Autor o Editor y contraseña de aplicación. Solo HTTPS. |
| Prompt injection en fuentes o borradores | Fuentes y ejemplos van como datos no confiables. El texto con instrucciones para la IA queda marcado. |
| Transparencia | Aviso de uso de IA configurable en la guía y agregado al publicar (se puede omitir si la política de la marca lo permite). |
| Trazabilidad | Historial de estados, ediciones con su porcentaje de cambio, aprobaciones (`aprobacion-*.json`) y auditoría en `writing/audit/`. |

## Fase 0. Descubrimiento (1 a 2 semanas)

### 0.1 Prueba local
```bash
cd cases/21-writing-assistant
python -m venv .venv && source .venv/bin/activate
pip install -e "../../platform/agentkit[dev]" -e .
make test     # 13 pruebas: esquema, verificación, estilo, edición en Word, aprobación, canales, publicación
make eval     # detección de errores sembrados, pipeline y canales
```

### 0.2 Material de la marca
1. Reúna la guía de estilo, el manual de marca y 30 a 50 piezas aprobadas que representen la voz deseada. Copie de 3 a 10 de ellas en `writing/brand/voice/`.
2. Convierta la guía en reglas verificables en `style.yaml`:
   - tratamiento, longitud de oración, signos y términos prohibidos y preferidos;
   - productos, afirmaciones reguladas por dominio, avisos obligatorios;
   - límites por canal y aviso de IA.
   Comunicación aprueba cada versión.
3. Cargue las fuentes internas (fichas, casos, estudios) en `writing/knowledge/` y las de terceros en `writing/knowledge/terceros/`.
4. Mida la línea base: piezas por semana, horas por pieza, rondas de revisión.

## Fase 1. MVP (3 semanas)

Los valores secretos se cargan desde archivos que usted crea con un editor (no con `echo` ni en la línea de comandos, para que no queden en el historial ni en la lista de procesos) y que borra al terminar (`shred -u <archivo>`).

### 1.1 AWS
```bash
cd infra/terraform/aws && cp terraform.tfvars.example terraform.tfvars   # modelos; review_model_id; publish_target
terraform init && terraform apply -target=module.base
export ECR_URL=$(terraform output -raw ecr_repository_url) BUCKET=$(terraform output -raw bucket_name)
cd ../../.. && make build-aws push-aws TAG=v1 && make upload-aws
cd infra/terraform/aws && terraform apply -var image_tag=v1
ARN=$(terraform output -raw agent_runtime_arn); SID=$(uuidgen)$(uuidgen | cut -c1-8)
aws bedrock-agentcore invoke-agent-runtime --agent-runtime-arn $ARN --runtime-session-id $SID --cli-binary-format raw-in-base64-out \
  --payload '{"action":"plan","brief_id":"b-ransomware","user":"<su-usuario>"}' r.json && cat r.json
```
El editor, con su sesión de IAM Identity Center y la política `editor_policy_name` en su conjunto de permisos:
```bash
cd ../../.. && export AGENT_CLOUD=aws AGENT_BUCKET=$BUCKET
python scripts/editor.py approve-outline --piece b-ransomware
# redacción por el agente (acción draft) y descarga del Word con comentarios:
aws bedrock-agentcore invoke-agent-runtime --agent-runtime-arn $ARN --runtime-session-id $SID --cli-binary-format raw-in-base64-out \
  --payload '{"action":"draft","piece_id":"b-ransomware"}' r.json
aws s3 cp s3://$BUCKET/writing/pieces/b-ransomware/borrador.docx .
```
- **Revisor distinto del redactor:** `review_model_id` con otro perfil de inferencia; agregue su ARN a `model_resource_arns`.
- **Consola:** Bedrock > Guardrails (temas prohibidos), CloudWatch > Logs, S3 > `writing/pieces/`.
- **Alternativa CDK:** `cdk deploy -c env=dev -c model_id=... -c fast_model_id=... -c model_arns=... -c review_model_id=... [-c publish_target=wordpress]`.

### 1.2 Google Cloud
```bash
make package-gcp
cd infra/terraform/gcp && cp terraform.tfvars.example terraform.tfvars   # modelos, review_model_id, editor_members
terraform init && terraform apply
export BUCKET=$(terraform output -raw bucket_name) && cd ../../.. && make upload-gcp
```
Consola: Agent Platform > Agent Engine > `writing-assistant-dev` > Playground. Pídale que planifique el brief `b-ransomware`. Luego el editor, con su sesión federada (`gcloud auth login --login-config=...`), ejecuta:
```bash
AGENT_CLOUD=gcp AGENT_BUCKET=$BUCKET GOOGLE_CLOUD_PROJECT=<proyecto> python scripts/editor.py approve-outline --piece b-ransomware
```
De vuelta en el Playground: "redacta la pieza b-ransomware". El Word queda en Cloud Storage, en `writing/pieces/b-ransomware/borrador.docx`.

### 1.3 Azure
```bash
cd infra/terraform/azure && cp terraform.tfvars.example terraform.tfvars && terraform init
terraform apply -target=module.base -target=azurerm_container_registry.acr
export ACR_NAME=$(terraform output -raw acr_login_server | cut -d. -f1)
cd ../../.. && make build-azure push-azure TAG=v1
make upload-azure STORAGE_ACCOUNT=$(cd infra/terraform/azure && terraform output -raw storage_account_url | cut -d/ -f3 | cut -d. -f1) CONTAINER=agent-data
cd infra/terraform/azure && terraform apply -var image_tag=v1
python ../../../scripts/register_hosted_agent.py --endpoint $(terraform output -raw foundry_project_endpoint) \
  --image $(terraform output -raw acr_login_server)/writing-assistant:v1 --model principal --fast-model rapido \
  --storage-url $(terraform output -raw storage_account_url) --env dev --extra-env AGENT_REVIEW_MODEL_ID=rapido
```
- **Revisor:** para un revisor de otro proveedor, agregue una implementación `revisor` en `model_deployments` y use `--extra-env AGENT_REVIEW_MODEL_ID=revisor`.
- **Editor:** con `az login` y un grupo en `editor_group_object_ids`, ejecute `AGENT_CLOUD=azure AZURE_STORAGE_ACCOUNT_URL=... AGENT_CONTAINER=agent-data python scripts/editor.py ...`.
- **Consola:** portal de Foundry > Agentes > `writing-assistant` > Playground.
- **Alternativa Bicep:** `az deployment group create -g rg-writing-assistant-dev -f infra/bicep/main.bicep -p infra/bicep/main.bicepparam -p 'editorGroupObjectIds=["<id>"]'`.

### 1.4 Ciclo editorial completo (cualquier nube)
1. El editor abre `borrador.docx`: cada hallazgo es un comentario en su párrafo, y las fuentes están al final.
2. Edita en Word y sube su versión con la acción `record_edit` (`docx_b64`) o, en el chat, con `submit_edit` (Markdown). El texto se vuelve a verificar y se registra el porcentaje de cambio.
3. Cuando no quedan bloqueos: `python scripts/editor.py approve --piece <id>`. Si hay afirmaciones reguladas, agregue `--legal "<abogado>"`.
4. Versiones por canal con la acción `adapt` o la herramienta `adapt_channels`; luego `python scripts/editor.py approve --piece <id> --scope canales`.
5. Publicación con `python scripts/editor.py publish --piece <id>`: local exporta el HTML; con WordPress crea un borrador. Para programar: `--status future --date 2026-12-05T09:00:00`.

### 1.5 Evaluación ciega
```bash
make blind AI_DIR=<carpeta con 10 piezas del asistente> HUMAN_DIR=<carpeta con 10 piezas humanas>
# los editores califican ciega.xlsx (voz, exactitud, utilidad, de 1 a 5); luego:
python evals/blind_review.py score --sheet ciega.xlsx --key ciega.key.json
```

**Criterio de salida del MVP:**
- Evaluación ciega con el asistente a no más de 0,3 puntos de las piezas humanas en voz, exactitud y utilidad.
- Cero afirmaciones sin fuente en las piezas aprobadas.
- Verificador de estilo sin falsos positivos relevantes en 20 piezas.

## Fase 2. Piloto (4 a 6 semanas)

1. **WordPress:**
   1. Cree un usuario con rol Autor o Editor y una contraseña de aplicación (Usuarios > Perfil > Contraseñas de aplicación).
   2. Aplique con `publish_target = "wordpress"`.
   3. Cargue el secreto:
      - Prepare `wordpress.json` con `{"url":"https://<sitio>","user":"<usuario>","app_password":"<contraseña>"}` y bórrelo después (`shred -u wordpress.json`).
      - AWS: `aws secretsmanager put-secret-value --secret-id $(terraform output -raw wordpress_secret_arn) --secret-string file://wordpress.json`
      - Google Cloud: `gcloud secrets versions add writing-assistant-dev-wordpress --data-file=wordpress.json`
      - Azure: aplique con `secret_officer_object_ids` (quien carga la credencial) y luego `az keyvault secret set --vault-name $(terraform output -raw editorial_key_vault_name) -n wp-credentials --file wordpress.json`. Es un Key Vault editorial aparte: la identidad del agente lee el Key Vault del caso y no debe poder leer esta credencial.
   4. El editor define `PUBLISH_TARGET=wordpress` y `WP_CREDENTIALS_SECRET_ID` (ARN, recurso de Secret Manager o `wp-credentials` con `KEY_VAULT_URI` igual a la salida `editorial_key_vault_uri`).
2. Uso diario por 3 a 5 redactores. Cada edición queda registrada con su porcentaje de cambio.
3. Mida horas por pieza, rondas de revisión (acción `report`) y desempeño del contenido publicado (lecturas, interacción).

## Fase 3. Producción (3 a 4 semanas)

- [ ] Aprobación obligatoria antes de publicar, con registro del aprobador (ya en el flujo).
- [ ] Política de transparencia de IA: texto de `ai_disclosure` aprobado y criterio para omitirlo.
- [ ] Revisión legal para sectores regulados. Amplíe los patrones de `regulated` con legal y registre el aprobador legal.
- [ ] Guardrails gestionados: temas prohibidos en Bedrock Guardrails, Model Armor o Azure AI Content Safety.
- [ ] Biblioteca de briefs y plantillas reutilizables (`create_brief`).
- [ ] Retención de borradores y ediciones según la política de la marca.

## Fase 4. Escala

- Calendario editorial asistido: temas propuestos según tendencias, búsquedas y desempeño histórico.
- Reutilización de contenido: un artículo aprobado se convierte en newsletter, hilo y guion de video (caso 23 a la inversa), con las mismas verificaciones.
- Índice gestionado para fuentes grandes (Bedrock Knowledge Bases, Vertex AI Search o Foundry IQ), con el mismo contrato de pasajes `[S#]`.
- Imágenes de apoyo con los modelos de imagen de cada nube, con revisión de marca.

## Acceso de usuarios (Entra ID)

Las personas entran con su cuenta de Microsoft Entra ID en las tres nubes y se autorizan por grupo de seguridad. La federación se configura una vez por organización (docs/identidad.md); en este caso solo se indica qué grupos pueden usar el agente:

| Nube | Configuración del caso |
| --- | --- |
| AWS | Asigne la política `writing-assistant-<env>-invoke` (salida `invoke_policy_name`) al conjunto de permisos de redactores y editores en `platform/infra/terraform/identity/aws-identity-center`. A los editores agrégueles `writing-assistant-<env>-editor` (salida `editor_policy_name`). Para descargar borradores: `invoker_read_prefixes = ["writing/pieces/"]`. |
| Google Cloud | `invoker_members` con el grupo de redactores (`principalSet://iam.googleapis.com/locations/global/workforcePools/<pool>/group/<id-grupo-entra>`) e `invoker_read_prefixes = ["writing/pieces/"]`. Editores: `editor_members`. |
| Azure | `invoker_group_object_ids` e `invoker_read_prefixes = ["writing/pieces/"]`. Editores: `editor_group_object_ids` (Bicep: `invokerGroupObjectIds`, `invokerReadPrefixes`, `editorGroupObjectIds`). |

En AWS también puede usar la ruta B (autorizador JWT de AgentCore con `oidc_discovery_url` y `oidc_allowed_audience`) si un front propio trae el token del usuario. Este caso no tiene tareas programadas.

## Runbook

| Síntoma | Causa | Solución |
| --- | --- | --- |
| `redactar requiere el esquema aprobado` | Falta la aprobación del editor | `scripts/editor.py approve-outline --piece <id>` |
| `no se puede aprobar con hallazgos críticos abiertos` | Afirmación sin fuente, cifra distinta, afirmación no respaldada o regulada | Corrija en Word y suba la versión (`record_edit`). Para afirmaciones reguladas, aprobación con `--legal` |
| `fuentes obligatorias inexistentes` | El brief cita un documento que no está en `writing/knowledge/` | Cargue la fuente o corrija el brief |
| Muchas oraciones largas | Límite de la guía bajo para el formato | Ajuste `max_sentence_words` en `style.yaml` con Comunicación |
| Falso positivo de tratamiento | Palabra ambigua en la lista | Ajuste el patrón en `style.py` y agregue el caso a las pruebas |
| WordPress 401 | Contraseña de aplicación revocada o usuario sin permisos | Genere otra en WordPress y actualice el secreto |
| `no se pudo determinar la identidad del editor` | Sin sesión de la nube | `aws sso login`, `gcloud auth login --login-config=...` o `az login` |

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
- **Bicep:** `az group delete -n <grupo>` (por ejemplo `rg-writing-assistant-dev`). El Key Vault y la cuenta de Foundry quedan en eliminación temporal; si va a desplegar de nuevo en el mismo grupo, púrguelos con `az keyvault purge --name <kv>` y `az cognitiveservices account purge -g <grupo> -l <región> -n <cuenta>`.
- **Secretos de AWS:** quedan 7 días en recuperación. Para desplegar de nuevo con el mismo nombre antes de ese plazo, restáurelos o bórrelos con `aws secretsmanager delete-secret --force-delete-without-recovery --secret-id <arn>`.

Requisitos de las herramientas (Terraform, CDK, Docker con ARM64): ver «Requisitos previos» en el [README raíz](../../README.md#requisitos-previos).
