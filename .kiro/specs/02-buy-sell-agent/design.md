# Diseño: Caso 2: Buy vs. Sell Side Agent

<!-- GENERADO por tools/kiro_specs.py: no edite dentro de este bloque; regenere con python tools/kiro_specs.py -->

## Visión general

Agente de research de renta variable con dos perfiles sobre el mismo núcleo:

- **buy** (gestoras, fondos, mesas propias): ante cada comunicado de resultados extrae los KPIs con citas, calcula sorpresas contra consenso en código y evalúa la tesis registrada del emisor (confirma, debilita o invalida). Los pilares cuantitativos los decide el código, no el modelo.
- **sell** (bancos de inversión, casas y puestos de bolsa): redacta el borrador de la nota de resultados con disclaimers obligatorios, verifica la lista restringida y bloquea la publicación si falta algo. Siempre requiere aprobación del supervisor de research y de cumplimiento.

Paso a paso de cero a producción, permisos y runbook: [`cases/02-buy-sell-agent/README.md`](../../../cases/02-buy-sell-agent/README.md).

## Componentes

| Ruta | Contenido |
| --- | --- |
| `src/buysell_agent/schemas.py` | KPIs con citas, guía, sorpresas, tesis y pilares, thesis check, nota, cumplimiento |
| `src/buysell_agent/analytics.py` | Sorpresas contra consenso y evaluación de pilares cuantitativos (deterministas) |
| `src/buysell_agent/edgar.py` | Cliente SEC EDGAR: 8-K Item 2.02 y Exhibit 99.1 (con User-Agent y límite de tasa) |
| `src/buysell_agent/compliance.py` | Barrera de información (`BarrierStore`), lista restringida, disclaimers |
| `src/buysell_agent/pipeline.py` | Extracción, sorpresas, thesis check o nota, verificación |
| `src/buysell_agent/app.py` | Herramientas, acciones `analyze_release` y `scan_coverage`, instrucciones |
| `src/buysell_agent/jobs.py` | Entrada para trabajos programados |
| `scheduler/aws_lambda_scan.py` | Lambda que dispara el escaneo en AgentCore |
| `prompts/` | Extracción de KPIs, thesis check, nota de resultados, chat |
| `infra/terraform/*/scheduler.tf` | Programación: EventBridge Scheduler + Lambda, Cloud Scheduler, Container Apps Job |

## Contrato del runtime

- Herramientas en AWS (Strands, `TOOLS`): `latest_earnings_release`, `get_consensus`, `check_restricted`, `analyze_release`
- Herramientas en Google Cloud y Azure (`ADK_TOOLS`): `latest_earnings_release`, `get_consensus`, `check_restricted`, `analyze_release`, `run_coverage_scan`
- Acciones (`ACTIONS`): `analyze_release`, `scan_coverage`
- Aprobación en Foundry (`APPROVAL_REQUIRED`): ninguna
- Scripts: `scripts/register_hosted_agent.py`

## Datos y convenciones del código

Docstring de `app.py` (o de `service.py` en el caso 1):

```text
Definición del caso 2 para los tres runtimes: herramientas, acciones e instrucciones.

Convenciones en el almacenamiento:
  coverage/universe.csv                 ticker,issuer,profile (buy|sell),source (edgar|storage)
  consensus/<TICKER>/<periodo>.json     {"revenue": ..., "eps_diluted": ..., ...}
  theses/<TICKER>.json                  tesis vigente (perfil buy, memoria de largo plazo)
  releases/<TICKER>/<archivo>.txt|pdf   comunicados de emisores sin EDGAR
  compliance/restricted_list.csv        ticker
  outputs/<perfil>/<TICKER>/<timestamp>/resultado.json | nota.docx | aprobacion.json
  state/last_seen.json                  último 8-K procesado por ticker
```

## Despliegue por nube

| Nube | Runtime | Terraform (`infra/terraform/<nube>`) | Alternativa |
| --- | --- | --- | --- |
| AWS | AgentCore Runtime (`Dockerfile.aws`) | access.tf, main.tf, outputs.tf, scheduler.tf, variables.tf | CDK (`infra/cdk/app.py`) |
| Google Cloud | Agent Engine (`make package-gcp`) | access.tf, main.tf, outputs.tf, scheduler.tf, variables.tf | No aplica |
| Azure | Hosted agent de Foundry (`Dockerfile.azure`) | access.tf, main.tf, outputs.tf, scheduler.tf, variables.tf | Bicep (`infra/bicep/main.bicep`) |

## Seguridad

- Identidad de personas: Entra ID por grupo; modelo completo en [`docs/identidad.md`](../../../docs/identidad.md).
- Controles de infraestructura: [`docs/seguridad-iac.md`](../../../docs/seguridad-iac.md).
- Reglas para cualquier cambio: [`AGENTS.md`](../../../AGENTS.md).

## Estrategia de pruebas

Pruebas unitarias (`cases/02-buy-sell-agent/tests`, 7 funciones; algunas parametrizadas):

- `test_surprises_computed_in_code`
- `test_buy_profile_code_overrides_model_on_quant_pillars`
- `test_sell_profile_blocks_missing_disclaimers`
- `test_information_barrier`
- `test_edgar_requires_user_agent`
- `test_html_to_text`
- `test_scan_coverage_skips_storage_sources`

Golden set (`evals/run_eval.py`):

```text
Evaluación del caso 2.

Umbrales: KPIs extraídos 100 % exactos, guía 100 %, veredicto o bloqueo de cumplimiento 100 %,
verificación de afirmaciones >= 90 % (live).

  python evals/run_eval.py --mode replay            # CI sin credenciales
  python evals/run_eval.py --mode live --data-root <carpeta con releases/consensus/theses>
Reemplace el golden set por 2 trimestres de notas reales de su cobertura.
```

<!-- FIN del bloque generado: agregue debajo sus requisitos, decisiones o tareas -->
