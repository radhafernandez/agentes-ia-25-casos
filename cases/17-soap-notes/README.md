# Caso 17: SOAP Notes Generator

Documentación clínica ambiental a medida: con consentimiento del paciente, el audio de la consulta se transcribe y se genera el borrador de la nota SOAP (Subjetivo, Objetivo, Evaluación, Plan) con órdenes sugeridas, diagnósticos CIE-10 propuestos y un resumen para el paciente. El médico revisa, edita y firma.

**Antes de construir, evalúe comprar.** Microsoft Dragon Copilot y Amazon Connect Health (sobre AWS HealthScribe) son productos maduros. Este caso se justifica cuando el idioma, la especialidad o la integración con la HCE local no están cubiertos; por ejemplo, AWS HealthScribe solo admite inglés de EE. UU., por lo que en AWS este caso usa Amazon Transcribe en es-US.

- **Consentimiento obligatorio**: sin consentimiento registrado por la app de captura, el audio no se transcribe ni se procesa (queda en la bitácora como omitido).
- **Transcripción con diarización** (un micrófono): Amazon Transcribe con identificación de hablantes, Speech-to-Text v2 con Chirp o Azure AI Speech; cada salida se normaliza a segmentos médico y paciente (o acompañante) con marca de tiempo y confianza.
- **Evidencia por afirmación**: cada oración de la nota cita los segmentos de la consulta (y, para antecedentes, los recursos FHIR de la historia). El borrador en Word muestra el minuto de la grabación que respalda cada afirmación.
- **Verificador clínico por reglas** (independiente del modelo):
  - críticos: medicamento que el médico no dijo, dosis, frecuencia o duración que no se dijo, medicamento con alergia registrada o mencionada en la consulta (reactividad cruzada), cifras no dichas en Objetivo o Plan (signos vitales, dosis);
  - mayores: afirmación sin respaldo, negación invertida ("no tengo tos" convertido en "tos"), diagnóstico no expresado por el médico, código CIE-10 fuera del catálogo vigente, plan apoyado en audio de confianza baja, resumen para el paciente difícil de leer;
  - menores: alergia mencionada pero no registrada en la historia (propone registrarla), medicamento ya activo, hallazgo objetivo citado solo del paciente.
  Las cifras dichas en palabras ("tres días") se reconocen.
- **Firma del médico**: la nota entra a la historia como `DocumentReference`; los medicamentos y estudios quedan como `MedicationRequest` y `ServiceRequest` en borrador para completarlos en la HCE. Se registra cuánto editó el médico (KPI). Solo el profesional de la consulta puede firmar, con `scripts/clinician.py` y su sesión de la nube: el Practitioner sale de `config/profesionales.json` según esa identidad, y la firma no es herramienta del modelo ni acción del runtime.
- **Retención del audio**: se borra al firmar y, como máximo, a los `audio_retention_days` (7 por defecto) con una tarea diaria.
- **Reporte de errores en un clic** con revisión en 24 horas.

## Qué hay en esta carpeta

| Ruta | Contenido |
| --- | --- |
| `src/soap_agent/transcripts.py` | Trabajos de transcripción por nube y normalizadores con diarización |
| `src/soap_agent/history.py`, `fhir.py` | Antecedentes desde FHIR (alergias, medicación, problemas, resultados) |
| `src/soap_agent/verify.py` | Verificador clínico |
| `src/soap_agent/rules.yaml` | Plantillas por especialidad, reactividad cruzada, catálogo CIE-10 de muestra, negaciones, retención |
| `src/soap_agent/app.py` | Acciones `transcribe`, `ingest`, `process`, `generate_note`, `purge_audio`, `report_error` (la firma queda fuera del agente) |
| `scripts/clinician.py` | Revisar, firmar o rechazar la nota con la identidad del médico |
| `sample_data/config/profesionales.json` | Formato del mapa identidad de la nube -> Practitioner (en la nube lo carga el administrador clínico) |
| `infra/terraform/*/clinician.tf` | Rol clínico: `soap/`, borrado del audio de la consulta, lectura del mapa y escritura en FHIR |
| `prompts/` | `soap`, `chat` |
| `sample_data/soap/` | Tres consultas ficticias (Transcribe, Azure y Chirp; la tercera sin consentimiento) y la historia FHIR sintética |
| `scripts/make_samples.py` | Generador de las consultas de ejemplo |
| `scripts/load_fhir.py` | Carga la historia sintética en el almacén FHIR de la nube |

## Datos de entrada

La app de captura escribe `soap/encounters/<id>.json` con paciente, profesional, especialidad, fecha, consentimiento (`obtained`, `method`, `recorded_by`, `at`), nombre del audio y `doctor_speaker` (etiqueta del hablante médico, si el médico se identifica al iniciar), y sube el audio a `soap/audio/`.

## Fase 0. Descubrimiento (2 a 3 semanas)

```bash
cd cases/17-soap-notes
python -m venv .venv && source .venv/bin/activate
pip install -e "../../platform/agentkit[dev]" -e .
make test     # 10 pruebas: diarización, consentimiento, notas limpias, errores sembrados, firma, purga, reporte, firma solo con identidad mapeada
make eval
```

1. Línea base: minutos de documentación por consulta y horas fuera de horario por médico.
2. Evaluación de productos comerciales contra sus requisitos (español, especialidades, integración con su HCE, residencia de datos, costo por médico).
3. Comité clínico: plantilla por especialidad (`rules.yaml`), errores inaceptables, catálogo CIE-10 oficial y tabla de reactividad cruzada de su formulario.
4. Consentimiento verbal grabado o escrito, opción de rechazo sin consecuencias, y política de retención del audio.
5. Pruebe la tasa de error de transcripción (WER) con 50 consultas simuladas en el español de sus pacientes en los tres servicios.

## Fase 1. MVP con consultas simuladas (4 a 6 semanas)

Los pasos de modelos, credenciales y trazas son los del caso 1; la historia FHIR se configura como en el caso 15. Use solo servicios y regiones cubiertos por el acuerdo de datos de salud (BAA o equivalente).

### AWS
```bash
cd infra/terraform/aws && cp terraform.tfvars.example terraform.tfvars && terraform init && terraform apply -target=module.base
export ECR_URL=$(terraform output -raw ecr_repository_url)
cd ../../.. && make build-aws push-aws package-scheduler-aws TAG=v1
cd infra/terraform/aws && terraform apply -var image_tag=v1
BUCKET=$(terraform output -raw bucket_name)
aws s3 cp ../../../sample_data/soap s3://$BUCKET/soap --recursive --exclude "fhir/*"
cd ../../.. && FHIR_SOURCE=aws FHIR_BASE_URL=$(terraform -chdir=infra/terraform/aws output -raw fhir_base_url) python scripts/load_fhir.py && cd infra/terraform/aws
ARN=$(terraform output -raw agent_runtime_arn)
aws bedrock-agentcore invoke-agent-runtime --agent-runtime-arn $ARN --runtime-session-id $(uuidgen)$(uuidgen | cut -c1-8) \
  --cli-binary-format raw-in-base64-out --payload '{"action":"process"}' r.json && cat r.json
```
Con audio real: suba el audio y el `.json` de la consulta e invoque `{"action":"transcribe","encounter_id":"<id>"}`; el programa cada 15 minutos genera el borrador cuando termina la transcripción. Con versionado de S3 activo, las versiones previas del audio expiran según `noncurrent_retention_days` del módulo base: ajústelo a su política. Alternativa CDK: `cd infra/cdk && cdk deploy -c env=dev ...`.

### Google Cloud
```bash
make package-gcp
cd infra/terraform/gcp && cp terraform.tfvars.example terraform.tfvars && terraform init && terraform apply
gcloud storage cp -r ../../../sample_data/soap gs://$(terraform output -raw bucket_name)/
cd ../../.. && FHIR_SOURCE=gcp FHIR_BASE_URL=$(terraform -chdir=infra/terraform/gcp output -raw fhir_base_url) python scripts/load_fhir.py
```
Agent Engine > Playground: "Genera la nota de la consulta e-001". MedGemma en Vertex AI es una opción si necesita un modelo abierto ajustable.

### Azure
```bash
cd infra/terraform/azure && cp terraform.tfvars.example terraform.tfvars && terraform init
terraform apply -target=module.base -target=azurerm_container_registry.acr
export ACR_NAME=$(terraform output -raw acr_login_server | cut -d. -f1)
cd ../../.. && make build-azure push-azure TAG=v1
cd infra/terraform/azure && terraform apply -var image_tag=v1
```
Registre el hosted agent como en el caso 15, con `--extra-env SOAP_TRANSCRIBE=azure --extra-env SPEECH_ENDPOINT=$(terraform output -raw speech_endpoint) --extra-env FHIR_SOURCE=azure --extra-env FHIR_BASE_URL=$(terraform output -raw fhir_base_url)`. Alternativa Bicep: `az deployment group create -g <grupo> -f infra/bicep/main.bicep -p infra/bicep/main.bicepparam`.

**Criterio de salida del MVP**: cero alucinaciones clínicamente relevantes en el set de prueba (calificación con rúbrica adaptada de PDQI-9) y detección del 100 % de los errores sembrados.

### Firma del médico (las tres nubes)

1. Cada médico ejecuta `python scripts/clinician.py whoami` con su sesión (`aws sso login`, `gcloud auth login` con Workforce Identity Federation o `az login`); el administrador clínico sube `config/profesionales.json` con `{"<identidad>": "<id de Practitioner>"}`. Los médicos lo leen pero no lo modifican.
2. Asigne el rol clínico: AWS `clinician_policy_name`; Google Cloud `clinician_members`; Azure `clinician_group_object_ids` (Bicep: `clinicianGroupObjectIds`).
3. El médico revisa y firma:
```bash
export AGENT_CLOUD=aws AGENT_BUCKET=$(terraform -chdir=infra/terraform/aws output -raw bucket_name) FHIR_SOURCE=aws \
  FHIR_BASE_URL=$(terraform -chdir=infra/terraform/aws output -raw fhir_base_url)
# Google Cloud: AGENT_CLOUD=gcp AGENT_BUCKET=... GOOGLE_CLOUD_PROJECT=... FHIR_SOURCE=gcp FHIR_BASE_URL=...
# Azure:        AGENT_CLOUD=azure AZURE_STORAGE_ACCOUNT_URL=... AGENT_CONTAINER=agent-data FHIR_SOURCE=azure FHIR_BASE_URL=...
python scripts/clinician.py show --encounter e-001
python scripts/clinician.py sign --encounter e-001                                  # sin hallazgos críticos
python scripts/clinician.py sign --encounter e-001 --final-text-file nota.txt --ack-critical
python scripts/clinician.py reject --encounter e-001 --reason "audio incompleto"
```
La firma crea el `DocumentReference` y los borradores de órdenes, borra el audio de la consulta y guarda en `firmado.json` el Practitioner y la identidad de la nube (`signed_by`).

## Fase 2. Piloto (8 a 12 semanas)

1. 10 a 20 médicos voluntarios de 2 especialidades, con 1 hora de capacitación (cómo leer la evidencia y los hallazgos).
2. Cada nota se revisa y firma; `firmado.json` guarda el porcentaje editado y la bitácora los hallazgos por tipo.
3. Encuestas de carga cognitiva y agotamiento antes y después; encuesta breve a pacientes.
4. Compare tiempo de documentación y horas fuera de horario contra la línea base.

## Fase 3. Producción (6 semanas)

- [ ] Integración nativa con la HCE (bandeja de borradores y firma) para eliminar copiar y pegar.
- [ ] Consentimiento en el flujo de admisión; rechazo sin consecuencias para el paciente.
- [ ] Auditoría mensual de una muestra por especialidad; tablero de hallazgos y reportes de error.
- [ ] Soporte: reporte en un clic y revisión en 24 horas (`report_error`).

## Fase 4. Escala

- Nuevas especialidades y enfermería (plantillas en `rules.yaml`).
- Codificación para facturación con revisión del codificador; resúmenes para el paciente tras la consulta.

## Acceso de usuarios (Entra ID)

Las personas entran con su cuenta de Microsoft Entra ID en las tres nubes y se autorizan por grupo de seguridad. La federación se configura una vez por organización (docs/identidad.md); en este caso solo se indica qué grupos pueden usar el agente:

| Nube | Configuración del caso |
| --- | --- |
| AWS | Asigne la política `soap-notes-<env>-invoke` (salida `invoke_policy_name`) al conjunto de permisos del grupo en `platform/infra/terraform/identity/aws-identity-center`. Para descargar salidas: `invoker_read_prefixes = ["<prefijo-de-salidas>/"]`. |
| Google Cloud | `invoker_members = ["principalSet://iam.googleapis.com/locations/global/workforcePools/<pool>/group/<id-grupo-entra>"]` e `invoker_read_prefixes = ["<prefijo-de-salidas>/"]`. |
| Azure | `invoker_group_object_ids = ["<id-grupo-entra>"]` e `invoker_read_prefixes = ["<prefijo-de-salidas>/"]` (Bicep: `invokerGroupObjectIds`, `invokerReadPrefixes`). |

Este caso tiene tareas programadas que invocan el runtime con SigV4, así que en AWS solo admite la ruta A (Terraform y CDK impiden activar el autorizador JWT).

Rol clínico (firmar o rechazar con `scripts/clinician.py`): AWS `clinician_policy_name`; Google Cloud `clinician_members`; Azure `clinician_group_object_ids` (Bicep: `clinicianGroupObjectIds`). Lee `soap/`, escribe notas y bitácora, borra el audio de la consulta, lee `config/profesionales.json` y crea recursos FHIR sin poder borrarlos. En Google Cloud no repita `soap/` en `invoker_read_prefixes` de ese grupo (la carpeta administrada ya existe).

## Runbook

| Síntoma | Causa | Solución |
| --- | --- | --- |
| `sin consentimiento del paciente` | La app no registró el consentimiento | No se procesa; obtener consentimiento en la próxima consulta |
| "hablante supuesto" en todas las notas | La app no envía `doctor_speaker` | Pida al médico identificarse al iniciar y envíe la etiqueta |
| Muchas "cifras no dichas" | La transcripción escribe números compuestos en palabras | Active la normalización de números del servicio o amplíe `words_to_digits` |
| "negación invertida" frecuente | Plantilla o modelo resumen negaciones | Revise el prompt y la lista `negation_words` |
| Audio no se borra en AWS | Versionado del bucket | Las versiones previas expiran con `noncurrent_retention_days` |
| `solo el profesional de la consulta puede firmar` | La identidad mapeada no es el profesional de la consulta | Reasigne la consulta en la HCE |
| `la identidad ... no está en config/profesionales.json` | Médico sin mapa | El administrador agrega la salida de `clinician.py whoami` con su Practitioner |
| `FHIR_SOURCE es obligatorio en la nube` | Runtime sin `FHIR_SOURCE` | Configure `FHIR_SOURCE` y `FHIR_BASE_URL` (en Azure, con `--extra-env`) |

## Costos

El agente cobra por uso: tokens del modelo, tiempo de ejecución del runtime y almacenamiento. Estos recursos del caso cobran aunque nadie use el agente:

| Nube | Recursos con costo aunque no haya uso |
| --- | --- |
| AWS | Llave de KMS del caso (cobro mensual por llave); Repositorio de ECR (almacenamiento de imágenes); Almacén FHIR de HealthLake (cobro por hora mientras exista) |
| Google Cloud | Llave de Cloud KMS del caso (cobro mensual por versión de llave); Repositorio de Artifact Registry (almacenamiento); Almacén FHIR de Cloud Healthcare (cobra por almacenamiento) |
| Azure | Container Registry Standard (cobro diario mientras exista); Log Analytics y Application Insights (cobro por datos ingeridos); Servicio FHIR de Azure Health Data Services (cobra por almacenamiento y solicitudes) |

Antes de desplegar, calcule el costo en su región con la calculadora oficial de cada nube ([AWS](https://calculator.aws/), [Google Cloud](https://cloud.google.com/products/calculator), [Azure](https://azure.microsoft.com/pricing/calculator/)). Al terminar una prueba, elimine lo desplegado (sección Limpieza).

## Limpieza

Fuera de prod, los buckets, el repositorio de imágenes y las llaves se eliminan con el despliegue. En prod están protegidos a propósito: vacíe los buckets y quite la protección antes de eliminar.

- **Terraform:** desde `infra/terraform/<nube>`, `terraform destroy` con el mismo `terraform.tfvars` que usó para desplegar.
- **CDK:** desde `infra/cdk`, `cdk destroy` con los mismos parámetros `-c` que usó en `cdk deploy`.
- **Bicep:** `az group delete -n <grupo>` (por ejemplo `rg-soap-notes-dev`). El Key Vault y la cuenta de Foundry quedan en eliminación temporal; si va a desplegar de nuevo en el mismo grupo, púrguelos con `az keyvault purge --name <kv>` y `az cognitiveservices account purge -g <grupo> -l <región> -n <cuenta>`.

Requisitos de las herramientas (Terraform, CDK, Docker con ARM64): ver «Requisitos previos» en el [README raíz](../../README.md#requisitos-previos).
