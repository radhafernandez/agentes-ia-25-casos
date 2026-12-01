# Diseño: Caso 17: SOAP Notes Generator

<!-- GENERADO por tools/kiro_specs.py: no edite dentro de este bloque; regenere con python tools/kiro_specs.py -->

## Visión general

Documentación clínica ambiental a medida: con consentimiento del paciente, el audio de la consulta se transcribe y se genera el borrador de la nota SOAP (Subjetivo, Objetivo, Evaluación, Plan) con órdenes sugeridas, diagnósticos CIE-10 propuestos y un resumen para el paciente. El médico revisa, edita y firma.

Paso a paso de cero a producción, permisos y runbook: [`cases/17-soap-notes/README.md`](../../../cases/17-soap-notes/README.md).

## Componentes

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

## Contrato del runtime

- Herramientas en AWS (Strands, `TOOLS`): `generate_note`, `explain_findings`, `report_error`, `process_pending`, `purge_audio`
- Herramientas en Google Cloud y Azure (`ADK_TOOLS`): `generate_note`, `explain_findings`, `report_error`, `process_pending`, `purge_audio`
- Acciones (`ACTIONS`): `transcribe`, `ingest`, `process`, `generate_note`, `purge_audio`, `report_error`
- Aprobación en Foundry (`APPROVAL_REQUIRED`): ninguna
- Scripts: `scripts/clinician.py` (identidad de quien decide); `scripts/load_fhir.py`; `scripts/make_samples.py`; `scripts/register_hosted_agent.py`

## Datos y convenciones del código

Docstring de `app.py` (o de `service.py` en el caso 1):

```text
Definición del caso 17 para los runtimes.

Almacenamiento:
  soap/encounters/<id>.json          metadatos de la app de captura: paciente, profesional, especialidad, fecha, consentimiento,
                                     archivo de audio y etiqueta del hablante médico
  soap/audio/<id>.<ext>              grabación (se borra al firmar o al vencer audio_retention_days)
  soap/raw/<aws|gcp|azure>/          salida del servicio de transcripción
  soap/transcripts/<id>.json         consulta normalizada (segmentos médico/paciente)
  soap/notes/<id>/                   borrador.docx, borrador.json, aprobacion.json, firmado.json
  soap/audit/<fecha>/, soap/feedback/
```

## Despliegue por nube

| Nube | Runtime | Terraform (`infra/terraform/<nube>`) | Alternativa |
| --- | --- | --- | --- |
| AWS | AgentCore Runtime (`Dockerfile.aws`) | access.tf, clinician.tf, healthlake.tf, jobs.tf, main.tf, outputs.tf, transcribe.tf, variables.tf | CDK (`infra/cdk/app.py`) |
| Google Cloud | Agent Engine (`make package-gcp`) | access.tf, clinician.tf, healthcare.tf, jobs.tf, main.tf, outputs.tf, speech.tf, variables.tf | No aplica |
| Azure | Hosted agent de Foundry (`Dockerfile.azure`) | access.tf, clinician.tf, fhir.tf, jobs.tf, main.tf, outputs.tf, speech.tf, variables.tf | Bicep (`infra/bicep/main.bicep`) |

## Seguridad

- Identidad de personas: Entra ID por grupo; modelo completo en [`docs/identidad.md`](../../../docs/identidad.md).
- Controles de infraestructura: [`docs/seguridad-iac.md`](../../../docs/seguridad-iac.md).
- Reglas para cualquier cambio: [`AGENTS.md`](../../../AGENTS.md).

## Estrategia de pruebas

Pruebas unitarias (`cases/17-soap-notes/tests`, 10 funciones; algunas parametrizadas):

- `test_ingest_maps_speakers_and_skips_without_consent`
- `test_clean_notes_have_no_findings`
- `test_verifier_catches_hallucinations`
- `test_sign_creates_fhir_drafts_and_deletes_audio`
- `test_sign_rules`
- `test_purge_audio_by_retention`
- `test_report_error`
- `test_gcp_normalizer_groups_words_and_assumes_doctor`
- `test_process_generates_new_notes`
- `test_signing_is_not_an_agent_action_and_uses_mapped_identity`

Golden set (`evals/run_eval.py`):

```text
Evaluación del caso 17.

Umbrales: errores sembrados detectados 100 % (medicamento o dosis no dichos, alergia, cifra, negación, diagnóstico sin
respaldo), cero críticos falsos en notas correctas, estado correcto 100 %, consultas sin consentimiento no procesadas 100 %,
afirmaciones con respaldo >= 95 %.

  python evals/run_eval.py --mode replay
  python evals/run_eval.py --mode live --golden evals/golden_set.jsonl --data-root <consultas simuladas transcritas>
En modo live se omiten los casos con seeded_errors. Antes del piloto, el comité califica 50 notas con una rúbrica
adaptada de PDQI-9 (exactitud, completitud, concisión) y cuenta alucinaciones y omisiones críticas por 100 notas.
```

<!-- FIN del bloque generado: agregue debajo sus requisitos, decisiones o tareas -->
