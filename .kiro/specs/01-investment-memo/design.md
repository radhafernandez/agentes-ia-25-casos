# Diseño: Caso 1: Investment Memo Generator

<!-- GENERADO por tools/kiro_specs.py: no edite dentro de este bloque; regenere con python tools/kiro_specs.py -->

## Visión general

Genera el borrador del memo para el comité de inversión a partir del data room de un deal, con cada cifra y afirmación citada a su documento y página, cálculos financieros hechos en código y un verificador que marca lo que no se puede respaldar. El analista recibe un Word en borrador, un anexo Excel con fórmulas vivas y una solicitud de aprobación.

Paso a paso de cero a producción, permisos y runbook: [`cases/01-investment-memo/README.md`](../../../cases/01-investment-memo/README.md).

## Componentes

| Ruta | Contenido |
| --- | --- |
| `src/memo_agent/schemas.py` | Esquemas Pydantic (estados financieros, riesgos, mercado, memo) |
| `src/memo_agent/metrics.py` | Cálculos deterministas: crecimiento, márgenes, conversión de caja, apalancamiento |
| `src/memo_agent/pipeline.py` | Flujo: extracción, métricas, riesgos, mercado, redacción, verificación |
| `src/memo_agent/tools.py` | Herramientas del agente (búsqueda en data room, métricas, datos de mercado vía MCP) |
| `src/memo_agent/service.py` | Servicio común: lee el data room del almacenamiento, ejecuta y guarda salidas |
| `src/memo_agent/render.py` | Word con fuentes numeradas y Excel con fórmulas |
| `src/memo_agent/runtimes/` | `aws_agentcore.py` (Strands), `gcp_agent_engine.py` (ADK), `azure_foundry.py` (Agent Framework) |
| `prompts/` | Prompts listos: extracción, riesgos, mercado, redacción, chat del analista |
| `evals/` | Golden set de ejemplo y evaluador con umbrales (compuerta de CI) |
| `tests/` | Pruebas unitarias e integración con proveedor falso (sin credenciales) |
| `sample_data/` | Data room sintético de una empresa ficticia para pruebas |
| `infra/terraform/{aws,gcp,azure}` | Terraform por nube |
| `infra/cdk` | Alternativa nativa AWS (CDK Python) |
| `infra/bicep` | Alternativa nativa Azure (Bicep) |
| `scripts/register_hosted_agent.py` | Registro del hosted agent en Foundry Agent Service |
| `Dockerfile.aws`, `Dockerfile.azure` | Imágenes para AgentCore Runtime y hosted agents de Foundry |

## Contrato del runtime

- Herramientas en AWS (Strands, `TOOLS`): `search_data_room`, `compute_metrics`, `market_data`
- Herramientas en Google Cloud y Azure (`ADK_TOOLS`): `search_data_room`, `compute_metrics`, `market_data`
- Acciones (`ACTIONS`): `generate_memo`
- Aprobación en Foundry (`APPROVAL_REQUIRED`): ninguna
- Scripts: `scripts/register_hosted_agent.py`

## Datos y convenciones del código

Docstring de `app.py` (o de `service.py` en el caso 1):

```text
Servicio común a los tres runtimes: carga el data room desde el almacenamiento de la nube,
ejecuta el pipeline, guarda el memo y el anexo, y devuelve la solicitud de aprobación.

Convención de rutas en el bucket/contenedor (una carpeta por deal, permisos por prefijo):
  deals/<deal_id>/dataroom/<archivos .pdf|.txt|.md>
  deals/<deal_id>/outputs/<timestamp>/memo.docx | anexo.xlsx | resultado.json | aprobacion.json
```

## Despliegue por nube

| Nube | Runtime | Terraform (`infra/terraform/<nube>`) | Alternativa |
| --- | --- | --- | --- |
| AWS | AgentCore Runtime (`Dockerfile.aws`) | access.tf, main.tf, market.tf, outputs.tf, variables.tf | CDK (`infra/cdk/app.py`) |
| Google Cloud | Agent Engine (`make package-gcp`) | access.tf, main.tf, market.tf, outputs.tf, variables.tf | No aplica |
| Azure | Hosted agent de Foundry (`Dockerfile.azure`) | access.tf, main.tf, outputs.tf, variables.tf | Bicep (`infra/bicep/main.bicep`) |

## Seguridad

- Identidad de personas: Entra ID por grupo; modelo completo en [`docs/identidad.md`](../../../docs/identidad.md).
- Controles de infraestructura: [`docs/seguridad-iac.md`](../../../docs/seguridad-iac.md).
- Reglas para cualquier cambio: [`AGENTS.md`](../../../AGENTS.md).

## Estrategia de pruebas

Pruebas unitarias (`cases/01-investment-memo/tests`, 7 funciones; algunas parametrizadas):

- `test_metrics_are_deterministic`
- `test_compute_metrics_tool_returns_table`
- `test_invalid_unit_rejected`
- `test_deal_id_validation`
- `test_generate_memo_end_to_end`
- `test_outputs_are_valid_office_files`
- `test_search_tool_is_isolated_per_deal`

Golden set (`evals/run_eval.py`):

```text
Evaluación del caso 1 contra el golden set.

Modos:
  --mode replay  (por defecto, CI sin credenciales): usa respuestas grabadas para probar la
                 mecánica completa del pipeline, la verificación y las métricas.
  --mode live    usa el proveedor de la nube configurado en AGENT_CLOUD y mide la calidad real
                 del modelo. Se ejecuta en el pipeline de despliegue antes de promover a prod.

Umbrales (bloquean el despliegue si no se cumplen):
  exactitud de ingresos y EBITDA del último periodo = 100 %
  deuda neta calculada = 100 %
  recall de riesgos clave >= 90 %
  tasa de verificación de afirmaciones >= 85 % (live)

Uso:  python evals/run_eval.py --golden evals/golden_set.sample.jsonl --mode live
Reemplace el archivo de ejemplo por 10 a 20 memos históricos reales con su data room.
```

<!-- FIN del bloque generado: agregue debajo sus requisitos, decisiones o tareas -->
