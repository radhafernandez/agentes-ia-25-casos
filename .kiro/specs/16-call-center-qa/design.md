# Diseño: Caso 16: Call Center QA Agent

<!-- GENERADO por tools/kiro_specs.py: no edite dentro de este bloque; regenere con python tools/kiro_specs.py -->

## Visión general

Evalúa el 100 % de las interacciones del contact center (llamadas, chat, WhatsApp) contra la ficha de calidad, en lugar del 1 al 3 % que revisa un equipo manual:

- **Transcripción por lotes** de grabaciones estéreo (canal del agente y del cliente separados) con Amazon Transcribe Call Analytics, Speech-to-Text v2 (Chirp) o Azure AI Speech. Cada salida se normaliza a un formato común con marcas de tiempo y confianza por segmento.
- **Redacción de datos sensibles antes del modelo**: tarjetas (validadas con Luhn), códigos de seguridad, cédulas, correos y teléfonos. Si el cliente dicta o escribe una tarjeta, se genera una alerta crítica con la marca de tiempo.
- **Ficha de calidad verificable** (`qa/scorecard.yaml`): cada criterio es una pregunta con ejemplos de cumple y no cumple, peso, hablante, ventana de tiempo y si es crítico.
  - Criterios objetivos con **regla** (por ejemplo, el aviso de grabación): decide el código con patrones.
  - Criterios **regla o modelo**: si la regla encuentra la frase, cumple; si no, el modelo evalúa paráfrasis.
  - Criterios **modelo** (verificación de identidad, empatía, resolución): el modelo responde con cita literal.
- **El código verifica la evidencia**: toda respuesta "cumple" necesita una cita que exista en el segmento indicado, del hablante correcto y dentro de la ventana. Lo que no se verifica, o se apoya en un segmento con confianza de transcripción baja, queda **en revisión** y no cuenta en el puntaje hasta que un analista lo confirme. El puntaje ponderado y la falla crítica los calcula el código.
- **Riesgos y alertas**: amenaza de acudir al regulador, queja formal, amenaza de abandono, datos sensibles; cada uno con cita y marca de tiempo verificadas.
- **Coaching semanal por agente**: 2 fortalezas y 2 oportunidades con ejemplos de sus propias interacciones; el código descarta puntos con interacciones ajenas, criterios incoherentes o citas inexistentes. El supervisor lo revisa antes de compartir.
- **Calibración con QA humano**: concordancia y kappa de Cohen por criterio, con la lista de desacuerdos para ajustar definiciones.
- **Analítica**: una fila plana por interacción en `qa/analytics/date=<fecha>/` (particionada) para BigQuery, Athena y QuickSight, o Fabric y Power BI.

Paso a paso de cero a producción, permisos y runbook: [`cases/16-call-center-qa/README.md`](../../../cases/16-call-center-qa/README.md).

## Componentes

| Ruta | Contenido |
| --- | --- |
| `src/qa_agent/transcripts.py` | Inicio de trabajos de transcripción por nube y normalizadores de cada formato de salida |
| `src/qa_agent/redact.py` | Redacción y detección de datos sensibles |
| `src/qa_agent/scorecard.py` | Carga de la ficha, reglas, aplicabilidad por canal y puntaje |
| `src/qa_agent/evaluate.py` | Evaluación con verificación de citas, ventanas, hablante y confianza |
| `src/qa_agent/coaching.py` | Coaching semanal verificado con respaldo determinista |
| `src/qa_agent/calibration.py` | Concordancia y kappa por criterio |
| `src/qa_agent/app.py` | Acciones `nightly`, `ingest`, `transcribe`, `evaluate`, `weekly_report`, `calibrate` |
| `prompts/` | `evaluate`, `coaching`, `chat` |
| `sample_data/qa/` | Ficha de una ARS ficticia, 3 llamadas (en el formato de salida de cada nube) y 2 chats, etiquetas de QA humano |
| `scripts/make_samples.py` | Generador de las interacciones de ejemplo |

## Contrato del runtime

- Herramientas en AWS (Strands, `TOOLS`): `evaluate_interaction`, `agent_summary`, `calibration_report`, `process_pending`, `weekly_report`
- Herramientas en Google Cloud y Azure (`ADK_TOOLS`): `evaluate_interaction`, `agent_summary`, `calibration_report`, `process_pending`, `weekly_report`
- Acciones (`ACTIONS`): `nightly`, `ingest`, `transcribe`, `evaluate`, `weekly_report`, `calibrate`
- Aprobación en Foundry (`APPROVAL_REQUIRED`): ninguna
- Scripts: `scripts/make_samples.py`; `scripts/register_hosted_agent.py`

## Datos y convenciones del código

Docstring de `app.py` (o de `service.py` en el caso 1):

```text
Definición del caso 16 para los runtimes.

Almacenamiento:
  qa/scorecard.yaml                          ficha de calidad (criterios verificables)
  qa/inbox/chat/*.json                       chats y WhatsApp exportados del CCaaS
  qa/inbox/voice/<id>.json (+ audio)         metadatos de llamadas (agente, equipo, canal, inicio) y grabación estéreo
  qa/raw/<aws|gcp|azure>/<id>.json           salida del servicio de transcripción
  qa/transcripts/<id>.json                   transcripción normalizada (sin redactar: acceso restringido)
  qa/evaluations/<fecha>/<id>.json           evaluación con citas, marcas de tiempo y segmentos redactados
  qa/analytics/date=<fecha>/<id>.json        fila plana para BI (BigQuery, Athena/QuickSight, Fabric/Power BI)
  qa/alerts/<fecha>/<id>.json                incumplimientos críticos y riesgos (regulador, queja formal, dato sensible)
  qa/calibration/*.jsonl                     etiquetas de QA humano
  qa/reports/<semana>/                       equipo.xlsx, coaching/<agente>.docx, aprobacion.json, calibracion.xlsx
```

## Despliegue por nube

| Nube | Runtime | Terraform (`infra/terraform/<nube>`) | Alternativa |
| --- | --- | --- | --- |
| AWS | AgentCore Runtime (`Dockerfile.aws`) | access.tf, jobs.tf, main.tf, outputs.tf, transcribe.tf, variables.tf | CDK (`infra/cdk/app.py`) |
| Google Cloud | Agent Engine (`make package-gcp`) | access.tf, jobs.tf, main.tf, outputs.tf, speech.tf, variables.tf | No aplica |
| Azure | Hosted agent de Foundry (`Dockerfile.azure`) | access.tf, jobs.tf, main.tf, outputs.tf, speech.tf, variables.tf | Bicep (`infra/bicep/main.bicep`) |

## Seguridad

- Identidad de personas: Entra ID por grupo; modelo completo en [`docs/identidad.md`](../../../docs/identidad.md).
- Controles de infraestructura: [`docs/seguridad-iac.md`](../../../docs/seguridad-iac.md).
- Reglas para cualquier cambio: [`AGENTS.md`](../../../AGENTS.md).

## Estrategia de pruebas

Pruebas unitarias (`cases/16-call-center-qa/tests`, 13 funciones; algunas parametrizadas):

- `test_ingest_normalizes_all_providers`
- `test_scores_and_critical`
- `test_evidence_has_quote_and_timestamp`
- `test_unverified_quote_and_low_confidence_go_to_review`
- `test_risks_pii_and_alerts`
- `test_injection_flagged_and_ignored`
- `test_model_never_sees_pii`
- `test_analytics_rows`
- `test_weekly_report_and_coaching`
- `test_calibration`
- `test_redaction_luhn`
- `test_nightly_without_transcription`
- `test_nightly_starts_pending_jobs`

Golden set (`evals/run_eval.py`):

```text
Evaluación del caso 16 (concordancia con QA humano).

Umbrales: concordancia en criterios objetivos >= 90 %, subjetivos >= 80 % (metas de la ficha), fallas críticas idénticas
a las de QA 100 %, riesgos esperados detectados 100 %, puntaje dentro de +/- 5 puntos del de QA >= 90 %.
Los criterios en revisión no cuentan como desacuerdo (quedan para el analista).

  python evals/run_eval.py --mode replay
  python evals/run_eval.py --mode live --golden evals/golden_set.jsonl --data-root <carpeta con qa/scorecard.yaml y qa/transcripts>
Golden set real: 200 interacciones ya evaluadas por QA, con el puntaje y las respuestas por criterio.
```

<!-- FIN del bloque generado: agregue debajo sus requisitos, decisiones o tareas -->
