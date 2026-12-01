# Diseño: Caso 20: Lead Scoring Agent

<!-- GENERADO por tools/kiro_specs.py: no edite dentro de este bloque; regenere con python tools/kiro_specs.py -->

## Visión general

Prioriza los leads para que el equipo comercial dedique su tiempo a los de mayor probabilidad de conversión. Cada lead nuevo del CRM se enriquece, se puntúa, se explica en lenguaje natural, se asigna al vendedor correcto y recibe un primer mensaje sugerido que el vendedor decide si envía.

Paso a paso de cero a producción, permisos y runbook: [`cases/20-lead-scoring/README.md`](../../../cases/20-lead-scoring/README.md).

## Componentes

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

## Contrato del runtime

- Herramientas en AWS (Strands, `TOOLS`): `score_lead`, `lead_details`, `model_status`, `record_outcome`, `process_pending_leads`, `train_model`, `run_monitoring`
- Herramientas en Google Cloud y Azure (`ADK_TOOLS`): `score_lead`, `lead_details`, `model_status`, `record_outcome`, `process_pending_leads`, `train_model`, `run_monitoring`
- Acciones (`ACTIONS`): `score_lead`, `score_pending`, `train`, `record_outcome`, `monitor`, `forget_lead`
- Aprobación en Foundry (`APPROVAL_REQUIRED`): ninguna
- Scripts: `scripts/__init__.py`; `scripts/make_samples.py`; `scripts/promote_model.py` (identidad de quien decide); `scripts/register_hosted_agent.py`

## Datos y convenciones del código

Docstring de `app.py` (o de `service.py` en el caso 1):

```text
Definición del caso 20 para los runtimes.

Almacenamiento:
  leads/config/routing.yaml, crm.yaml        reglas de asignación y mapeo del CRM (versionados, los aprueba ventas)
  leads/history/*.csv                        historial exportado del CRM con resultado (entrenamiento)
  leads/inbox/<id>.json                      leads del CRM local de ejemplo (con CRM real se leen por API)
  leads/firmographics.json                   fuente firmográfica local (ENRICHMENT_PROVIDER=local)
  leads/models/current.json                  modelo vigente (JSON, sin pickle); history/<versión>.json
  leads/models/candidates/<versión>/         model.json, ficha.xlsx, aprobacion.json
  leads/scored/<id>.json                     variables en el momento de puntuar, puntuación, factores, ruta, borrador
  leads/outcomes/<id>.json                   resultado y observaciones del vendedor (reentrenamiento)
  leads/reports/<fecha>/                     monitoreo: deriva, calibración, A/B y rendimiento por fuente
  leads/state/                               cursor del CRM y carga por vendedor
  leads/audit/<fecha>/                       quién puntuó, entrenó, publicó, registró u olvidó
El modelo de lenguaje extrae señales y redacta; la probabilidad, el decil y la asignación los calcula el código.
```

## Despliegue por nube

| Nube | Runtime | Terraform (`infra/terraform/<nube>`) | Alternativa |
| --- | --- | --- | --- |
| AWS | AgentCore Runtime (`Dockerfile.aws`) | access.tf, leads.tf, main.tf, outputs.tf, variables.tf | CDK (`infra/cdk/app.py`) |
| Google Cloud | Agent Engine (`make package-gcp`) | access.tf, leads.tf, main.tf, outputs.tf, variables.tf | No aplica |
| Azure | Hosted agent de Foundry (`Dockerfile.azure`) | access.tf, leads.tf, main.tf, outputs.tf, variables.tf | Bicep (`infra/bicep/main.bicep`) |

## Seguridad

- Identidad de personas: Entra ID por grupo; modelo completo en [`docs/identidad.md`](../../../docs/identidad.md).
- Controles de infraestructura: [`docs/seguridad-iac.md`](../../../docs/seguridad-iac.md).
- Reglas para cualquier cambio: [`AGENTS.md`](../../../AGENTS.md).

## Estrategia de pruebas

Pruebas unitarias (`cases/20-lead-scoring/tests`, 18 funciones; algunas parametrizadas):

- `test_model_quality_and_recovered_effects`
- `test_explanations_are_exact_for_linear_model`
- `test_high_intent_lead_scored_routed_and_drafted`
- `test_free_email_no_enrichment_and_invented_number_falls_back`
- `test_injection_discards_text_signals`
- `test_no_enrichment_consent_and_invented_budget_discarded`
- `test_opt_out_not_processed`
- `test_promises_and_foreign_numbers_removed_from_draft`
- `test_control_group_hides_score_from_rep`
- `test_capacity_and_release`
- `test_score_pending_is_idempotent`
- `test_agent_cannot_publish_models`
- `test_promote_script_local`
- `test_train_promote_requires_gate_approver_and_justification`
- `test_outcomes_feed_training_and_monitor`
- `test_drift_detects_shift`
- `test_forget_lead_removes_personal_data`
- `test_crm_adapters_map_fields_and_validate_inputs`

Golden set (`evals/run_eval.py`):

```text
Evaluación del caso 20.

Umbrales: señales verificadas 95 %, enrutamiento 100 %, políticas (opt-out, consentimiento, inyección) 100 %,
y compuerta del modelo (AUC >= 0.75, lift del decil superior >= 2.5, ECE <= 0.05) sobre el historial.

  python evals/run_eval.py --mode replay
  python evals/run_eval.py --mode live --golden evals/golden_set.jsonl --data-root <carpeta con leads/>
Golden set real: 100 leads recientes con las señales y el equipo que marcaría un analista comercial; el modelo se
evalúa con validación temporal sobre el historial exportado del CRM.
```

<!-- FIN del bloque generado: agregue debajo sus requisitos, decisiones o tareas -->
