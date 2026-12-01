# Diseño: Caso 25: AI Sales Assistant for Snowflake

<!-- GENERADO por tools/kiro_specs.py: no edite dentro de este bloque; regenere con python tools/kiro_specs.py -->

## Visión general

Asistente de análisis comercial sobre los datos que viven en Snowflake: ventas por canal, cliente, producto y territorio, cumplimiento de cuota y sell-out de distribuidores, combinados con documentos comerciales (política de descuentos, catálogo, crédito).

Paso a paso de cero a producción, permisos y runbook: [`cases/25-snowflake-sales/README.md`](../../../cases/25-snowflake-sales/README.md).

## Componentes

| Ruta | Contenido |
| --- | --- |
| `snowflake/` | SQL en orden (roles, warehouse y monitor, tablas, acceso por fila y enmascaramiento, documentos, Cortex Search, agente, External OAuth, usuario de servicio, monitoreo), `semantica/ventas.yaml` y `README.md` con la configuración de Snowflake y Entra ID |
| `scripts/deploy_snowflake.py` | Despliegue idempotente de los objetos de Snowflake (`--dry-run` para revisar el SQL) |
| `src/snow_agent/snowflake.py` | Cliente REST de Cortex Agents con el token de la persona, sesión de servicio con WIF y una cuenta simulada que emula acceso por fila, enmascaramiento y respuestas del agente |
| `src/snow_agent/answers.py` | Lectura de la respuesta (texto, SQL, tablas, citas, gráfico) y verificación de cifras |
| `src/snow_agent/app.py` | `ask`, `feedback`, compartir con confirmación (gateway); `weekly` y `usage` (runtime); herramientas del agente de BI |
| `src/snow_agent/serve.py` | Gateway: Lambda, Cloud Run o Container Apps |
| `src/snow_agent/cards.py` | Tarjetas adaptativas: respuesta con SQL, comentarios y compartir; resumen semanal |
| `integrations/openapi.yaml` | Contrato del gateway para el conector de Copilot Studio |
| `scripts/feedback_to_verified.py` | Respuestas incorrectas a candidatas a consulta verificada |
| `scripts/make_samples.py` | Empresa de bebidas ficticia: 5 territorios, 40 clientes, 6 productos, 26 semanas de ventas, cuotas, sell-out, acceso y documentos |
| `scripts/local_cycle.py` | Ciclo completo en local |
| `evals/` | Exactitud, verificación, acceso por rol y resumen semanal |
| `infra/terraform/{aws,gcp,azure}` | Agente, `snowflake.tf` (secreto de Teams, tareas, salida para WIF), `gateway.tf` y `access.tf` |
| `infra/cdk`, `infra/bicep` | Alternativas equivalentes para AWS y Azure |

## Contrato del runtime

- Herramientas en AWS (Strands, `TOOLS`): `bi_query`, `semantic_guide`, `usage_report`, `weekly_run`, `weekly_summary`
- Herramientas en Google Cloud y Azure (`ADK_TOOLS`): `bi_query`, `semantic_guide`, `usage_report`, `weekly_run`, `weekly_summary`
- Acciones (`ACTIONS`): `weekly`, `usage`
- Aprobación en Foundry (`APPROVAL_REQUIRED`): ninguna
- Scripts: `scripts/__init__.py`; `scripts/deploy_snowflake.py`; `scripts/feedback_to_verified.py`; `scripts/local_cycle.py`; `scripts/make_samples.py`; `scripts/register_hosted_agent.py`
- Gateway con validación de tokens: `src/snow_agent/serve.py`

## Datos y convenciones del código

Docstring de `app.py` (o de `service.py` en el caso 1):

```text
Definición del caso 25.

Dos identidades hacia Snowflake:
  - Cada persona, con su token de Entra ID (gateway, serve.py): preguntas al Cortex Agent, comentarios para BI y
    compartir una respuesta verificada en un canal de Teams con confirmación. Snowflake aplica su usuario, su rol, el
    acceso por territorio y el enmascaramiento.
  - El usuario de servicio SVC_ASISTENTE_VENTAS (runtime del agente, WIF sin secretos): resumen semanal por
    supervisor, reporte de uso y consultas de BI. Ve todos los territorios; por eso el runtime solo se asigna a BI y
    operaciones comerciales, y cada supervisor recibe solo el resumen de su zona.

Almacenamiento:
  snow/config/asistente.yaml          agente, vista semántica, reglas del resumen, canales para compartir
  snow/audit/<fecha>/<id>.json        cada pregunta: usuario, SQL, filas, verificación (sin el token)
  snow/feedback/<fecha>/<id>.json     respuestas marcadas como incorrectas o correctas (insumo de consultas verificadas)
  snow/actions/<id>.json              propuestas para compartir en Teams y su resultado
  snow/weekly/<fecha>/<sha>.json      resumen por supervisor (sha256 del login) y resumen.json
  snow/reports/<mes>.json             uso, créditos, exactitud reportada
```

## Despliegue por nube

| Nube | Runtime | Terraform (`infra/terraform/<nube>`) | Alternativa |
| --- | --- | --- | --- |
| AWS | AgentCore Runtime (`Dockerfile.aws`) | access.tf, gateway.tf, main.tf, outputs.tf, snowflake.tf, variables.tf | CDK (`infra/cdk/app.py`) |
| Google Cloud | Agent Engine (`make package-gcp`) | access.tf, gateway.tf, main.tf, outputs.tf, snowflake.tf, variables.tf | No aplica |
| Azure | Hosted agent de Foundry (`Dockerfile.azure`) | access.tf, gateway.tf, main.tf, outputs.tf, snowflake.tf, variables.tf | Bicep (`infra/bicep/main.bicep`) |

## Seguridad

- Identidad de personas: Entra ID por grupo; modelo completo en [`docs/identidad.md`](../../../docs/identidad.md).
- Controles de infraestructura: [`docs/seguridad-iac.md`](../../../docs/seguridad-iac.md).
- Reglas para cualquier cambio: [`AGENTS.md`](../../../AGENTS.md).

## Estrategia de pruebas

Pruebas unitarias (`cases/25-snowflake-sales/tests`, 17 funciones; algunas parametrizadas):

- `test_row_access_by_territory`
- `test_unknown_user_is_rejected_and_masking_applies`
- `test_parse_collects_sql_tables_and_citations`
- `test_verify_flags_numbers_not_in_results`
- `test_ask_records_audit_without_token`
- `test_feedback_and_share_rules`
- `test_share_expires`
- `test_gateway_token_rules`
- `test_gateway_flow`
- `test_cortex_client_headers_and_errors`
- `test_sample_account_only_in_local`
- `test_weekly_summary_per_supervisor`
- `test_weekly_falls_back_when_model_keeps_inventing`
- `test_usage_report`
- `test_runtime_contract`
- `test_deploy_renders_valid_plan`
- `test_feedback_becomes_candidate`

Golden set (`evals/run_eval.py`):

```text
Evaluación del caso 25.

Métricas y umbrales:
  exactitud      la respuesta (texto o tabla) contiene los valores que BI validó para esa pregunta y ese usuario  90 %
  verificacion   las respuestas con cifras sin respaldo se marcan y las respaldadas no                           100 %
  acceso         cada usuario ve solo los territorios que le corresponden (vendedor, supervisor, gerencia)       100 %
  resumen        clientes con caída por supervisor                                                               100 %

  python evals/run_eval.py --mode replay
  python evals/run_eval.py --mode live --golden evals/golden_set.jsonl
En modo live las preguntas van al Cortex Agent real con un token por usuario de prueba: SNOWFLAKE_ACCOUNT_URL y
SNOWFLAKE_EVAL_TOKENS='{"jose.perez@empresa.com": "<PAT>", ...}' (tokens de acceso programático de usuarios de
prueba con el mismo rol y territorio que las personas reales; véase snowflake/README.md, sección 6).
Golden set real (fase 0): 100 preguntas de gerentes y vendedores con la respuesta que validó BI.
```

<!-- FIN del bloque generado: agregue debajo sus requisitos, decisiones o tareas -->
