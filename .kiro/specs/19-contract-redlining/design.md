# Diseño: Caso 19: Contract Redlining

<!-- GENERADO por tools/kiro_specs.py: no edite dentro de este bloque; regenere con python tools/kiro_specs.py -->

## Visión general

Revisa contratos de terceros contra el playbook del área legal y devuelve el mismo documento Word con **cambios controlados** y **comentarios**, listo para que el abogado acepte, ajuste o rechace cada propuesta. El abogado trabaja desde Word con un complemento; el agente nunca envía nada a la contraparte.

Paso a paso de cero a producción, permisos y runbook: [`cases/19-contract-redlining/README.md`](../../../cases/19-contract-redlining/README.md).

## Componentes

| Ruta | Contenido |
| --- | --- |
| `src/redline_agent/rules.py` | Segmentación por cláusulas, mapeo al playbook y controles deterministas |
| `src/redline_agent/analyze.py` | Revisión con el modelo, verificación de citas, fusión con reglas, faltantes y escalamiento |
| `src/redline_agent/redline.py` | Cambios controlados palabra por palabra, comentarios e inserciones en el .docx |
| `src/redline_agent/render.py` | Resumen de riesgos en Excel |
| `src/redline_agent/app.py` | Acciones `review` y `record_outcome`; herramientas del chat |
| `src/redline_agent/serve.py` | Gateway del complemento de Word (Entra ID con `agentkit.auth`, sin secretos) |
| `src/redline_agent/addin/` | Panel del complemento (HTML, JS, CSS, íconos) servido por el gateway |
| `addin/manifest.template.xml` | Manifiesto del complemento (lo completa `scripts/make_manifest.py`) |
| `prompts/` | `review` (revisión por cláusula) y `chat` |
| `sample_data/contracts/` | Playbooks DPA y NDA; dos contratos ficticios de contrapartes |
| `scripts/make_samples.py` | Regenera los contratos de ejemplo |
| `scripts/smoke_gateway.py` | Prueba de humo del gateway desplegado |
| `evals/` | Golden set y evaluador con umbrales |
| `infra/terraform/{aws,gcp,azure}` | Agente + gateway por nube (`gateway.tf`, `redline.tf`) |
| `infra/cdk`, `infra/bicep` | Alternativas nativas de AWS y Azure, con gateway |
| `Dockerfile.gateway`, `Dockerfile.gateway-lambda` | Gateway para Cloud Run y Container Apps, y para Lambda |

## Contrato del runtime

- Herramientas en AWS (Strands, `TOOLS`): `review_contract`, `contract_summary`, `record_outcome`
- Herramientas en Google Cloud y Azure (`ADK_TOOLS`): `review_contract`, `contract_summary`, `record_outcome`
- Acciones (`ACTIONS`): `review`, `record_outcome`
- Aprobación en Foundry (`APPROVAL_REQUIRED`): ninguna
- Scripts: `scripts/__init__.py`; `scripts/make_manifest.py`; `scripts/make_samples.py`; `scripts/register_hosted_agent.py`; `scripts/smoke_gateway.py`
- Gateway con validación de tokens: `src/redline_agent/serve.py`

## Datos y convenciones del código

Docstring de `app.py` (o de `service.py` en el caso 1):

```text
Definición del caso 19 para los runtimes.

Almacenamiento:
  contracts/playbooks/<tipo>.yaml           playbook versionado (lo aprueba el área legal)
  contracts/inbox/<id>.docx + <id>.json     contrato de la contraparte y metadatos (contraparte, monto, equipo, solicitante)
  contracts/reviews/<id>/                   redline.docx, resumen.xlsx, review.json, aprobacion.json
  contracts/escalations/<ts>-<id>.json      tareas para el abogado senior (y webhook opcional)
  contracts/counterparties/<slug>.json      decisiones por cláusula: base para aprender qué acepta cada contraparte
  contracts/audit/<fecha>/                  quién revisó, consultó o registró decisiones
El agente nunca envía documentos a la contraparte: el abogado revisa, ajusta y envía.
```

## Despliegue por nube

| Nube | Runtime | Terraform (`infra/terraform/<nube>`) | Alternativa |
| --- | --- | --- | --- |
| AWS | AgentCore Runtime (`Dockerfile.aws`) | access.tf, gateway.tf, main.tf, outputs.tf, redline.tf, variables.tf | CDK (`infra/cdk/app.py`) |
| Google Cloud | Agent Engine (`make package-gcp`) | access.tf, gateway.tf, main.tf, outputs.tf, redline.tf, variables.tf | No aplica |
| Azure | Hosted agent de Foundry (`Dockerfile.azure`) | access.tf, gateway.tf, main.tf, outputs.tf, redline.tf, variables.tf | Bicep (`infra/bicep/main.bicep`) |

## Seguridad

- Identidad de personas: Entra ID por grupo; modelo completo en [`docs/identidad.md`](../../../docs/identidad.md).
- Controles de infraestructura: [`docs/seguridad-iac.md`](../../../docs/seguridad-iac.md).
- Reglas para cualquier cambio: [`AGENTS.md`](../../../AGENTS.md).

## Estrategia de pruebas

Pruebas unitarias (`cases/19-contract-redlining/tests`, 21 funciones; algunas parametrizadas):

- `test_rejects_missing_or_malformed_token`
- `test_rejects_wrong_audience_issuer_signature_or_expired`
- `test_user_without_team_role_gets_403`
- `test_team_must_be_one_of_the_users_roles`
- `test_review_returns_redline_and_stores_metadata_from_token`
- `test_outcome_enforces_team`
- `test_input_validation`
- `test_size_limit`
- `test_static_addin_and_traversal`
- `test_cors_only_for_allowed_origins`
- `test_lambda_handler_binary_and_json`
- `test_manifest_renders_valid_xml`
- `test_dpa_review_ratings_and_escalation`
- `test_redline_reject_restores_original_and_accept_applies`
- `test_comments_carry_playbook_version`
- `test_minimal_edit_only_changed_words`
- `test_summary_and_escalation_task`
- `test_nda_detected_and_team_access`
- `test_record_outcome_builds_counterparty_history`
- `test_unknown_type_escalates`
- `test_redline_opens_in_libreoffice`

Golden set (`evals/run_eval.py`):

```text
Evaluación del caso 19.

Umbrales: líneas rojas detectadas (recall) 100 %, precisión de líneas rojas >= 90 %, calificación por cláusula >= 90 %,
cláusulas obligatorias faltantes detectadas 100 %, integridad del redline (rechazar todo devuelve el original) 100 %.

  python evals/run_eval.py --mode replay
  python evals/run_eval.py --mode live --golden evals/golden_set.jsonl --data-root <carpeta con contracts/playbooks e inbox>
Golden set real: 30 contratos ya negociados con la calificación por cláusula del abogado; además, los abogados califican
la calidad del texto propuesto y la legibilidad del redline (escala 1 a 5).
```

<!-- FIN del bloque generado: agregue debajo sus requisitos, decisiones o tareas -->
