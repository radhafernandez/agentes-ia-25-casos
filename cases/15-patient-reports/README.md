# Caso 15: Patient Reports

Asistente de documentación clínica que genera borradores de reportes desde la historia clínica electrónica (FHIR R4) para que el médico los revise y firme:

- **Tipos de reporte** (plantillas en `src/report_agent/rules.yaml`, definidas por el comité clínico): resumen previo a consulta, epicrisis, carta de referencia y explicación de resultados para el paciente.
- **Trazabilidad por afirmación**: el modelo recibe la evidencia numerada por recurso FHIR (`Observation/...`, `MedicationStatement/...`) y cada afirmación del borrador debe citar las referencias que la respaldan. El modelo no recibe nombre, identificadores, teléfono ni dirección; el encabezado con la identificación lo agrega el código.
- **Verificador clínico por reglas**, independiente del modelo:
  - críticos: alergia omitida o negada sin documentación; medicamento activo omitido; dosis distinta a la registrada (compara todas las cifras, incluida la frecuencia); fármaco que choca con una alergia registrada (tabla de reactividad cruzada); frases prohibidas en la versión para el paciente;
  - mayores: sección faltante, afirmación sin referencia, cifra que no está en la evidencia, resultado anormal omitido, lectura difícil (índice Fernández Huerta);
  - alertas de calidad de datos: alergias no documentadas, medicamento sin dosis, alergia mencionada solo en una nota.
- **Firma obligatoria con la identidad del médico**: solo lo firmado entra a la historia como `DocumentReference` (con autor y autenticador) o sale al portal del paciente. La firma no es herramienta del modelo ni acción del runtime: el médico usa `scripts/clinician.py` con su sesión de la nube, y el Practitioner sale de `config/profesionales.json` según esa identidad, no de un dato declarado. Con hallazgos críticos, el médico debe corregir el texto y confirmar que los revisó. Toda acción queda en una bitácora (generar, consultar, firmar, rechazar, confirmar).
- **Lote nocturno**: resúmenes previos a consulta para la agenda del día siguiente de cada profesional.
- **Laboratorios externos**: extrae los resultados de informes en PDF o texto (con OCR si están escaneados), con la línea literal citada y el valor verificado en esa línea. Quedan como `Observation` preliminares hasta que un médico los confirma.

## Qué hay en esta carpeta

| Ruta | Contenido |
| --- | --- |
| `src/report_agent/fhir.py` | Clientes FHIR: local, AWS HealthLake (SigV4), Cloud Healthcare API, Azure Health Data Services; búsquedas siempre por paciente |
| `src/report_agent/context.py` | Evidencia clínica canónica desde FHIR y alertas de calidad de datos |
| `src/report_agent/verify.py` | Verificador clínico y legibilidad |
| `src/report_agent/rules.yaml` | Plantillas por tipo de reporte, reactividad cruzada, frases prohibidas, umbral de lectura, aviso al paciente |
| `src/report_agent/pipeline.py` | Redacción del borrador y extracción de laboratorios |
| `src/report_agent/app.py` | Acciones `generate_report`, `previsit_batch`, `ingest_labs` (firmar y confirmar laboratorios quedan fuera del agente) |
| `scripts/clinician.py` | Revisar, firmar o rechazar reportes y confirmar laboratorios con la identidad del médico |
| `sample_data/config/profesionales.json` | Formato del mapa identidad de la nube -> Practitioner (en la nube lo carga el administrador clínico) |
| `infra/terraform/*/clinician.tf` | Rol clínico: `reports/`, lectura del mapa y escritura en FHIR |
| `prompts/` | `report`, `report_patient`, `labs`, `chat` |
| `sample_data/reports/fhir/bundles/` | Tres pacientes sintéticos (ficticios) que ejercitan cada regla, generados con `scripts/generate_fhir.py` |
| `sample_data/reports/inbox/labs/` | Informe de laboratorio externo ficticio (con una instrucción maliciosa incrustada) |
| `scripts/load_fhir.py` | Carga los bundles en el almacén FHIR de la nube |
| `infra/terraform/*/` | HealthLake (awscc), Cloud Healthcare API con CMEK, Azure Health Data Services; OCR; lote nocturno |

## Datos de entrada

FHIR R4: `Patient`, `Condition`, `MedicationStatement`, `AllergyIntolerance`, `Observation`, `Encounter`, `ServiceRequest`, `DocumentReference` (notas en texto), `Appointment` (agenda).
Salidas en `reports/<paciente>/<reporte>/`: `borrador.docx`, `borrador.json` (afirmaciones, referencias y hallazgos), `aprobacion.json`, `firmado.json`.

## Fase 0. Descubrimiento (2 a 3 semanas)

```bash
cd cases/15-patient-reports
python -m venv .venv && source .venv/bin/activate
pip install -e "../../platform/agentkit[dev]" -e .
make test     # 17 pruebas: borrador limpio, errores sembrados, alergias no documentadas, firma, portal, lote, laboratorios, alcance FHIR
make eval     # 7 casos: detección de críticos sembrados, cero críticos falsos, estado, respaldo
```

1. Elija un reporte y un servicio (por ejemplo, resumen previo a consulta en medicina interna).
2. Mida la calidad de los datos de su HCE: ¿medicación y alergias están estructuradas o solo en notas? Las alertas de calidad de datos del agente lo muestran por paciente.
3. Comité clínico de 3 a 5 médicos: ajuste `rules.yaml` (secciones, reactividad cruzada según su formulario, frases prohibidas) y defina los errores inaceptables.
4. Legal y privacidad: base legal del tratamiento, acuerdo de asociado de negocios (BAA) o equivalente con la nube, residencia de datos (en República Dominicana, Ley 172-13 de protección de datos personales).

## Fase 1. MVP con datos sintéticos (4 a 6 semanas)

Los pasos de modelos, credenciales y trazas son los del caso 1. Use solo modelos y regiones cubiertos por el acuerdo de datos de salud de su nube.

### AWS
```bash
cd infra/terraform/aws && cp terraform.tfvars.example terraform.tfvars && terraform init && terraform apply -target=module.base
export ECR_URL=$(terraform output -raw ecr_repository_url)
cd ../../.. && make build-aws push-aws package-scheduler-aws TAG=v1
cd infra/terraform/aws && terraform apply -var image_tag=v1      # HealthLake tarda varios minutos en quedar ACTIVE
cd ../../.. && FHIR_SOURCE=aws FHIR_BASE_URL=$(terraform -chdir=infra/terraform/aws output -raw fhir_base_url) python scripts/load_fhir.py
aws bedrock-agentcore invoke-agent-runtime --agent-runtime-arn $(terraform -chdir=infra/terraform/aws output -raw agent_runtime_arn) \
  --runtime-session-id $(uuidgen)$(uuidgen | cut -c1-8) --cli-binary-format raw-in-base64-out \
  --payload '{"action":"generate_report","patient_id":"p-001","report_type":"pre_visit","user":"dr-medina"}' r.json && cat r.json
```
Consola: HealthLake > Data stores muestra el almacén; CloudTrail registra las llamadas a la API de HealthLake. Si su almacén no acepta transacciones con PUT, use `load_fhir.py --batch`. Alternativa CDK: `cd infra/cdk && cdk deploy -c env=dev ...`.

### Google Cloud
```bash
make package-gcp
cd infra/terraform/gcp && cp terraform.tfvars.example terraform.tfvars && terraform init && terraform apply
cd ../../.. && FHIR_SOURCE=gcp FHIR_BASE_URL=$(terraform -chdir=infra/terraform/gcp output -raw fhir_base_url) python scripts/load_fhir.py
```
Consola: Healthcare > Navegador > dataset `patient-reports-dev` > FHIR store; Agent Engine > Playground: "Genera el resumen previo a consulta de p-001". Los accesos a datos quedan en Cloud Audit Logs (Data Access).

### Azure
```bash
cd infra/terraform/azure && cp terraform.tfvars.example terraform.tfvars && terraform init
terraform apply -target=module.base -target=azurerm_container_registry.acr
export ACR_NAME=$(terraform output -raw acr_login_server | cut -d. -f1)
cd ../../.. && make build-azure push-azure TAG=v1
cd infra/terraform/azure && terraform apply -var image_tag=v1
az role assignment create --assignee $(az ad signed-in-user show --query id -o tsv) --role "FHIR Data Contributor" \
  --scope $(az resource list -g $(terraform output -raw resource_group) --resource-type Microsoft.HealthcareApis/workspaces/fhirservices --query [0].id -o tsv)
cd ../../.. && FHIR_SOURCE=azure FHIR_BASE_URL=$(terraform -chdir=infra/terraform/azure output -raw fhir_base_url) python scripts/load_fhir.py
python scripts/register_hosted_agent.py --endpoint $(terraform -chdir=infra/terraform/azure output -raw foundry_project_endpoint) \
  --image $ACR_NAME.azurecr.io/patient-reports:v1 --model principal --fast-model rapido \
  --storage-url $(terraform -chdir=infra/terraform/azure output -raw storage_account_url) \
  --extra-env FHIR_SOURCE=azure --extra-env FHIR_BASE_URL=$(terraform -chdir=infra/terraform/azure output -raw fhir_base_url) \
  --extra-env AGENT_OCR=docintel --extra-env DOCINTEL_ENDPOINT=$(terraform -chdir=infra/terraform/azure output -raw docintel_endpoint) \
  --extra-env AZURE_CLIENT_ID=$(terraform -chdir=infra/terraform/azure output -raw agent_identity_client_id)
```
Alternativa Bicep: `az deployment group create -g <grupo> -f infra/bicep/main.bicep -p infra/bicep/main.bicepparam`.

**Criterio de salida del MVP**: el comité califica 50 borradores con cero errores críticos y al menos 90 % de exactitud por afirmación; el verificador detecta el 100 % de los errores sembrados.

### Firma del médico (las tres nubes)

1. El administrador clínico arma el mapa de profesionales: cada médico ejecuta `python scripts/clinician.py whoami` con su sesión (`aws sso login`, `gcloud auth login` con Workforce Identity Federation o `az login`) y el administrador sube `config/profesionales.json` con `{"<identidad>": "<id de Practitioner>"}` al almacenamiento del caso. Los médicos pueden leerlo pero no modificarlo.
2. Asigne el rol clínico al grupo de médicos: AWS `clinician_policy_name` en su conjunto de permisos; Google Cloud `clinician_members`; Azure `clinician_group_object_ids` (Bicep: `clinicianGroupObjectIds`).
3. El médico revisa y firma con su propia sesión:
```bash
export AGENT_CLOUD=aws AGENT_BUCKET=$(terraform -chdir=infra/terraform/aws output -raw bucket_name) FHIR_SOURCE=aws \
  FHIR_BASE_URL=$(terraform -chdir=infra/terraform/aws output -raw fhir_base_url)
# Google Cloud: AGENT_CLOUD=gcp AGENT_BUCKET=... GOOGLE_CLOUD_PROJECT=... FHIR_SOURCE=gcp FHIR_BASE_URL=...
# Azure:        AGENT_CLOUD=azure AZURE_STORAGE_ACCOUNT_URL=... AGENT_CONTAINER=agent-data FHIR_SOURCE=azure FHIR_BASE_URL=...
python scripts/clinician.py show --patient p-001 --report <report_id>
python scripts/clinician.py sign --patient p-001 --report <report_id>                      # sin hallazgos críticos
python scripts/clinician.py sign --patient p-001 --report <report_id> --final-text-file corregido.txt --ack-critical
python scripts/clinician.py reject --patient p-001 --report <report_id> --reason "datos de medicación desactualizados"
python scripts/clinician.py confirm-labs --patient p-002 --proposal <clave de la propuesta>
```
`firmado.json` y la bitácora guardan el Practitioner y la identidad de la nube que firmó (`signed_by`). En producción, la HCE puede ofrecer la misma firma desde su bandeja (Fase 3) llamando a estas funciones con la identidad del médico.

## Fase 2. Piloto clínico (8 semanas)

1. Con aprobación institucional, active para 5 a 10 médicos con datos reales en modo borrador (lote nocturno para su agenda).
2. El médico revisa cada borrador; registre el porcentaje conservado, las ediciones y los errores encontrados (la bitácora y `firmado.json` guardan si hubo edición).
3. Mida minutos de preparación por consulta, satisfacción y errores críticos: deben ser cero para continuar.
4. Agregue la explicación de resultados para el paciente, siempre con firma antes del envío al portal.

## Fase 3. Producción (6 semanas)

- [ ] Integración en la HCE con SMART on FHIR o la integración nativa del proveedor (bandeja de borradores y firma dentro de la HCE).
- [ ] Auditoría: conserve la bitácora y los registros de acceso de la nube según la norma de retención de historias clínicas.
- [ ] Terminologías: mapee medicamentos a RxNorm o al formulario nacional y alergias a SNOMED CT para que la reactividad cruzada no dependa de nombres.
- [ ] Monitoreo de calidad: muestra semanal revisada por el comité; seguimiento de hallazgos por regla.
- [ ] Contingencia: si el agente no responde, la consulta sigue sin el resumen; nunca bloquea el flujo clínico.

## Fase 4. Escala

- Más tipos de reporte (alta hospitalaria completa, resumen para auditoría de aseguradoras) y servicios.
- Integración con el caso 17 (notas SOAP) para que el resumen previo alimente la consulta.

## Acceso de usuarios (Entra ID)

Las personas entran con su cuenta de Microsoft Entra ID en las tres nubes y se autorizan por grupo de seguridad. La federación se configura una vez por organización (docs/identidad.md); en este caso solo se indica qué grupos pueden usar el agente:

| Nube | Configuración del caso |
| --- | --- |
| AWS | Asigne la política `patient-reports-<env>-invoke` (salida `invoke_policy_name`) al conjunto de permisos del grupo en `platform/infra/terraform/identity/aws-identity-center`. Para descargar salidas: `invoker_read_prefixes = ["<prefijo-de-salidas>/"]`. |
| Google Cloud | `invoker_members = ["principalSet://iam.googleapis.com/locations/global/workforcePools/<pool>/group/<id-grupo-entra>"]` e `invoker_read_prefixes = ["<prefijo-de-salidas>/"]`. |
| Azure | `invoker_group_object_ids = ["<id-grupo-entra>"]` e `invoker_read_prefixes = ["<prefijo-de-salidas>/"]` (Bicep: `invokerGroupObjectIds`, `invokerReadPrefixes`). |

Este caso tiene tareas programadas que invocan el runtime con SigV4, así que en AWS solo admite la ruta A (Terraform y CDK impiden activar el autorizador JWT).

Rol clínico (firmar, rechazar y confirmar laboratorios con `scripts/clinician.py`): AWS `clinician_policy_name`; Google Cloud `clinician_members`; Azure `clinician_group_object_ids` (Bicep: `clinicianGroupObjectIds`). Lee y escribe `reports/`, lee `config/profesionales.json` y crea recursos en el almacén FHIR; no puede borrar recursos FHIR. Si da a ese grupo `invoker_read_prefixes` en Google Cloud, no repita `reports/` (la carpeta administrada ya existe).

## Runbook

| Síntoma | Causa | Solución |
| --- | --- | --- |
| `búsqueda de X sin paciente no permitida` | Código o herramienta intentó una búsqueda abierta | Es la protección de alcance: corrija la llamada |
| `FHIR 403` | Rol sin permisos FHIR | AWS: política `healthlake-fhir`; GCP: `roles/healthcare.fhirResourceEditor`; Azure: FHIR Data Contributor |
| `FHIR 401` en Azure | Audiencia del token | `FHIR_BASE_URL` debe ser exactamente la audiencia del servicio |
| `hay hallazgos críticos: corrija el texto` | Firma con críticos sin corrección | El médico corrige el texto (`--final-text-file`) y confirma con `--ack-critical` |
| `la identidad ... no está en config/profesionales.json` | Médico sin mapa | El administrador agrega la salida de `clinician.py whoami` con su Practitioner |
| `FHIR_SOURCE es obligatorio en la nube` | Runtime sin `FHIR_SOURCE` | Configure `FHIR_SOURCE` y `FHIR_BASE_URL` (en Azure, con `--extra-env` al registrar el hosted agent) |
| Muchas alertas "alergias no documentadas" | Datos de origen incompletos | Campaña de documentación en la HCE; no lo resuelve el agente |
| Lab descartado "cita no encontrada" | PDF escaneado sin OCR | Configure `AGENT_OCR` o pida el informe digital |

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
- **Bicep:** `az group delete -n <grupo>` (por ejemplo `rg-patient-reports-dev`). El Key Vault y la cuenta de Foundry quedan en eliminación temporal; si va a desplegar de nuevo en el mismo grupo, púrguelos con `az keyvault purge --name <kv>` y `az cognitiveservices account purge -g <grupo> -l <región> -n <cuenta>`.

Requisitos de las herramientas (Terraform, CDK, Docker con ARM64): ver «Requisitos previos» en el [README raíz](../../README.md#requisitos-previos).
