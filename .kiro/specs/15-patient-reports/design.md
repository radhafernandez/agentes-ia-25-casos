# Diseño: Caso 15: Patient Reports

<!-- GENERADO por tools/kiro_specs.py: no edite dentro de este bloque; regenere con python tools/kiro_specs.py -->

## Visión general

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

Paso a paso de cero a producción, permisos y runbook: [`cases/15-patient-reports/README.md`](../../../cases/15-patient-reports/README.md).

## Componentes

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

## Contrato del runtime

- Herramientas en AWS (Strands, `TOOLS`): `generate_report`, `explain_findings`, `previsit_batch`
- Herramientas en Google Cloud y Azure (`ADK_TOOLS`): `generate_report`, `explain_findings`, `previsit_batch`
- Acciones (`ACTIONS`): `generate_report`, `previsit_batch`, `ingest_labs`
- Aprobación en Foundry (`APPROVAL_REQUIRED`): ninguna
- Scripts: `scripts/clinician.py` (identidad de quien decide); `scripts/generate_fhir.py`; `scripts/load_fhir.py`; `scripts/register_hosted_agent.py`

## Datos y convenciones del código

Docstring de `app.py` (o de `service.py` en el caso 1):

```text
Definición del caso 15 para los runtimes.

Almacenamiento:
  reports/fhir/bundles/*.json            datos FHIR sintéticos (solo FHIR_SOURCE=local)
  reports/inbox/labs/*                   informes de laboratorio externos (pdf, txt)
  reports/<paciente>/<reporte>/          borrador.docx, borrador.json, aprobacion.json, firmado.json
  reports/<paciente>/labs/<ts>/          propuesta.json (resultados extraídos pendientes de confirmación)
  reports/outbox/portal/<paciente>/      versiones para paciente firmadas, listas para el portal
  reports/audit/<fecha>/                 quién generó, consultó, firmó o confirmó cada documento
```

## Despliegue por nube

| Nube | Runtime | Terraform (`infra/terraform/<nube>`) | Alternativa |
| --- | --- | --- | --- |
| AWS | AgentCore Runtime (`Dockerfile.aws`) | access.tf, clinician.tf, healthlake.tf, jobs.tf, main.tf, ocr.tf, outputs.tf, variables.tf | CDK (`infra/cdk/app.py`) |
| Google Cloud | Agent Engine (`make package-gcp`) | access.tf, clinician.tf, healthcare.tf, jobs.tf, main.tf, ocr.tf, outputs.tf, variables.tf | No aplica |
| Azure | Hosted agent de Foundry (`Dockerfile.azure`) | access.tf, clinician.tf, fhir.tf, jobs.tf, main.tf, ocr.tf, outputs.tf, variables.tf | Bicep (`infra/bicep/main.bicep`) |

## Seguridad

- Identidad de personas: Entra ID por grupo; modelo completo en [`docs/identidad.md`](../../../docs/identidad.md).
- Controles de infraestructura: [`docs/seguridad-iac.md`](../../../docs/seguridad-iac.md).
- Reglas para cualquier cambio: [`AGENTS.md`](../../../AGENTS.md).

## Estrategia de pruebas

Pruebas unitarias (`cases/15-patient-reports/tests`, 17 funciones; algunas parametrizadas):

- `test_pagination_and_patient_param`
- `test_sigv4_adds_aws_headers`
- `test_clean_previsit_has_no_findings`
- `test_patient_identity_never_sent_to_model`
- `test_verifier_catches_clinical_errors`
- `test_undocumented_allergies`
- `test_injection_in_note_is_flagged`
- `test_referral_free_sections`
- `test_patient_version_and_portal`
- `test_sign_writes_document_reference`
- `test_sign_blocked_with_critical_findings`
- `test_previsit_batch`
- `test_lab_extraction_and_confirmation`
- `test_scope_enforced`
- `test_readability`
- `test_signing_is_not_an_agent_action_and_uses_mapped_identity`
- `test_fhir_sample_data_never_used_in_the_cloud`

Golden set (`evals/run_eval.py`):

```text
Evaluación del caso 15.

Umbrales: errores críticos sembrados detectados 100 %, cero hallazgos críticos falsos en borradores correctos,
estado correcto 100 %, afirmaciones con referencia válida >= 95 %.

  python evals/run_eval.py --mode replay
  FHIR_SOURCE=aws FHIR_BASE_URL=... python evals/run_eval.py --mode live --golden evals/golden_set.jsonl
En modo live se omiten los casos con "seeded_errors" (los errores sembrados solo existen en replay) y se mide la calidad
del modelo real: sin críticos, sin afirmaciones sin respaldo. Además, el comité clínico califica 50 borradores
(exactitud por afirmación >= 90 %, cero errores críticos) antes del piloto.
```

<!-- FIN del bloque generado: agregue debajo sus requisitos, decisiones o tareas -->
