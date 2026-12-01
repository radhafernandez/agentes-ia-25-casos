# Diseño: Caso 24: Salesforce Assistant

<!-- GENERADO por tools/kiro_specs.py: no edite dentro de este bloque; regenere con python tools/kiro_specs.py -->

## Visión general

Asistente de ventas sobre Salesforce para vendedores y gerentes. Cuatro funciones:

- **Brief antes de una reunión:** oportunidades abiertas, actividad de 90 días, casos de servicio, contactos y roles.
- **Actualización tras una llamada:** a partir de notas o de la transcripción (texto o WebVTT), propone cambios a la oportunidad, tareas y un borrador de seguimiento.
- **Preguntas del pipeline en lenguaje natural:** el modelo arma un plan de consulta, el código lo convierte en SOQL validado y la respuesta se verifica contra las filas.
- **Higiene semanal del pipeline:** informe por gerente con hallazgos por regla y completitud de la metodología (MEDDICC por defecto). Se completa con un reporte mensual de uso y aceptación.

Paso a paso de cero a producción, permisos y runbook: [`cases/24-salesforce-assistant/README.md`](../../../cases/24-salesforce-assistant/README.md).

## Componentes

| Ruta | Contenido |
| --- | --- |
| `src/sf_agent/salesforce.py` | `compile_soql` (consultas validadas y escapadas), cliente REST (paginación, conflicto, límites de API) y org en memoria con compartición por jerarquía |
| `src/sf_agent/oauth.py` | PKCE, autorización, intercambio, renovación, revocación, client credentials e identidad desde la respuesta de token |
| `src/sf_agent/vault.py` | Bóveda de refresh tokens: KMS (AWS), Cloud KMS (Google Cloud), sobre con llave RSA de Key Vault (Azure) y Fernet (local) |
| `src/sf_agent/methodology.py` | Validación de cambios contra la metodología y reglas de higiene |
| `src/sf_agent/app.py` | `brief`, `post_call`, `confirm`, `reject`, `ask` (gateway, con el token de cada persona); `hygiene` y `report` (runtime) |
| `src/sf_agent/cards.py` | Tarjetas adaptativas para Teams y Outlook |
| `src/sf_agent/serve.py` | Gateway: Lambda, Cloud Run o Container Apps |
| `integrations/openapi.yaml` | Contrato del gateway para el conector de Copilot Studio o Power Platform |
| `salesforce/README.md` | Configuración de Salesforce: campos, External Client Apps, usuario de integración, historial y MCP |
| `scripts/local_cycle.py` | Ciclo completo en local |
| `scripts/make_samples.py` | Org ficticia (8 cuentas, 9 oportunidades, jerarquía de gerentes), notas de llamada y `sales.yaml` |
| `prompts/` | `brief`, `post_call`, `query`, `answer`, `chat` |
| `evals/` | Golden set de campos propuestos, consultas, permisos e higiene |
| `infra/terraform/{aws,gcp,azure}` | Agente, `sales.tf` (llave de la bóveda, secretos, tareas), `gateway.tf` y `access.tf` |
| `infra/cdk`, `infra/bicep` | Alternativas equivalentes para AWS y Azure |

## Contrato del runtime

- Herramientas en AWS (Strands, `TOOLS`): `hygiene_summary`, `methodology_guide`, `monthly_report`, `weekly_hygiene`
- Herramientas en Google Cloud y Azure (`ADK_TOOLS`): `hygiene_summary`, `methodology_guide`, `monthly_report`, `weekly_hygiene`
- Acciones (`ACTIONS`): `hygiene`, `report`
- Aprobación en Foundry (`APPROVAL_REQUIRED`): ninguna
- Scripts: `scripts/local_cycle.py`; `scripts/make_samples.py`; `scripts/register_hosted_agent.py`
- Gateway con validación de tokens: `src/sf_agent/serve.py`

## Datos y convenciones del código

Docstring de `app.py` (o de `service.py` en el caso 1):

```text
Definición del caso 24.

Dos identidades hacia Salesforce:
  - Cada vendedor o gerente, con su token OAuth (gateway, serve.py): brief de cuenta, actualización tras una llamada,
    confirmación de propuestas, preguntas del pipeline. Salesforce aplica sus permisos y reglas de compartición.
  - Usuario de integración de solo lectura (runtime del agente, tareas programadas): higiene semanal del pipeline y
    reporte mensual. No escribe.

Política de escritura: el asistente propone (campo, valor actual, valor nuevo, evidencia literal) y el vendedor
confirma desde la tarjeta; la confirmación no es una herramienta del modelo. La escritura usa If-Unmodified-Since:
si el registro cambió, la propuesta se descarta.

Almacenamiento:
  sf/config/sales.yaml        metodología, campos editables y críticos, reglas de higiene, consultas permitidas
  sf/proposals/<id>.json      propuestas y su resultado
  sf/hygiene/<fecha>/         reportes por gerente
  sf/tokens/                  refresh tokens cifrados (solo el gateway los descifra)
  sf/audit/<fecha>/           propuestas, confirmaciones, rechazos y conflictos
  sf/reports/<mes>.json       indicadores
```

## Despliegue por nube

| Nube | Runtime | Terraform (`infra/terraform/<nube>`) | Alternativa |
| --- | --- | --- | --- |
| AWS | AgentCore Runtime (`Dockerfile.aws`) | access.tf, gateway.tf, main.tf, outputs.tf, sales.tf, variables.tf | CDK (`infra/cdk/app.py`) |
| Google Cloud | Agent Engine (`make package-gcp`) | access.tf, gateway.tf, main.tf, outputs.tf, sales.tf, variables.tf | No aplica |
| Azure | Hosted agent de Foundry (`Dockerfile.azure`) | access.tf, gateway.tf, main.tf, outputs.tf, sales.tf, variables.tf | Bicep (`infra/bicep/main.bicep`) |

## Seguridad

- Identidad de personas: Entra ID por grupo; modelo completo en [`docs/identidad.md`](../../../docs/identidad.md).
- Controles de infraestructura: [`docs/seguridad-iac.md`](../../../docs/seguridad-iac.md).
- Reglas para cualquier cambio: [`AGENTS.md`](../../../AGENTS.md).

## Estrategia de pruebas

Pruebas unitarias (`cases/24-salesforce-assistant/tests`, 21 funciones; algunas parametrizadas):

- `test_compile_soql_validates_and_escapes`
- `test_rest_client_query_update_and_errors`
- `test_sharing_follows_role_hierarchy`
- `test_validation_rules`
- `test_brief_only_with_records_and_numbers_from_salesforce`
- `test_post_call_proposes_only_evidenced_valid_changes`
- `test_stage_change_requires_exit_criteria_and_vtt_notes`
- `test_injected_note_cannot_change_critical_fields`
- `test_confirm_applies_selected_changes_as_the_user`
- `test_confirm_detects_conflicts_and_expiry`
- `test_ask_runs_as_user_with_allowed_queries_and_checked_numbers`
- `test_weekly_hygiene_with_read_only_integration_user`
- `test_confirmation_is_not_a_model_tool_or_agent_action`
- `test_gateway_connect_and_post_call_flow`
- `test_gateway_oauth_state_is_single_use_and_bound`
- `test_gateway_hygiene_for_manager`
- `test_vault_binds_tokens_to_user`
- `test_oauth_pkce_and_token_exchange`
- `test_report`
- `test_sample_org_only_in_local`
- `test_azure_envelope_binds_oid_and_key`

Golden set (`evals/run_eval.py`):

```text
Evaluación del caso 24.

Métricas y umbrales:
  campos     exactitud de los campos propuestos tras una llamada: los esperados con su valor y ninguno de los que
             no corresponde (evidencia parafraseada, campo no editable, criterios incumplidos, nota con inyección)  100 %
  consultas  el compilador acepta lo permitido y rechaza objetos, campos y operadores no permitidos           100 %
  permisos   cada usuario ve lo suyo y lo de su equipo (jerarquía de roles de la org de prueba)                100 %
  higiene    hallazgos por oportunidad                                                                        100 %

  python evals/run_eval.py --mode replay
  python evals/run_eval.py --mode live --golden evals/golden_set.jsonl --data-root <carpeta con sf/>
Golden set real (fase 1): 30 cuentas y 30 notas de llamadas de un sandbox, con los campos que un vendedor senior
actualizaría; en modo live las notas se leen de <data-root>/sf/notes y la org es el sandbox (SF_LOGIN_URL).
```

<!-- FIN del bloque generado: agregue debajo sus requisitos, decisiones o tareas -->
