# Diseño: Caso 5: Competitive Analysis Assistant

<!-- GENERADO por tools/kiro_specs.py: no edite dentro de este bloque; regenere con python tools/kiro_specs.py -->

## Visión general

Inteligencia competitiva continua para bancos, aseguradoras, fintech, puestos de bolsa y equipos de estrategia:

- **Vigilancia de fuentes públicas** (páginas de tasas y comisiones, productos, prensa por RSS, empleos): cada día descarga, guarda una instantánea y solo llama al modelo si la página cambió (hash). Respeta `robots.txt` y se identifica con un User-Agent con correo de contacto.
- **Precios y tarifas**: el modelo extrae cada precio con cita; el código exige que la cifra esté en la cita y **calcula las variaciones** contra la instantánea anterior. Las alertas de cambio de precio las genera el código, no el modelo.
- **Impacto por reglas**: el tipo de señal define el impacto (alto, medio, bajo) y los competidores indirectos bajan un nivel.
- **Benchmark financiero**: para competidores listados en EE. UU., cifras del último 10-K desde XBRL (`agentkit.xbrl`, el mismo código del caso 4).
- **Digest semanal y battlecards**: el modelo redacta con las señales del período; cada afirmación se verifica contra la instantánea citada y "cómo ganamos" se basa solo en el documento de posicionamiento propio.

Paso a paso de cero a producción, permisos y runbook: [`cases/05-competitive-analysis/README.md`](../../../cases/05-competitive-analysis/README.md).

## Componentes

| Ruta | Contenido |
| --- | --- |
| `src/competitive_agent/watch.py` | Lista de competidores, descarga con robots.txt y espaciado por dominio, instantáneas, líneas cambiadas, RSS/Atom con `defusedxml` |
| `src/competitive_agent/pipeline.py` | `scan` (cambios, señales, precios, variaciones, impacto) y `digest` (verificación de afirmaciones) |
| `src/competitive_agent/render.py` | Digest Word y Excel (señales, precios con fórmula de variación, benchmark) |
| `src/competitive_agent/app.py` | Acciones `scan`, `digest`, `benchmark` y herramientas del chat |
| `prompts/` | `extract_page`, `digest`, `chat` |
| `sample_data/` | Dos competidores ficticios con dos versiones de sus páginas y RSS, posicionamiento propio y espejo EDGAR para el benchmark |
| `infra/terraform/*/jobs.tf` | Revisión diaria y digest semanal (módulos `aws-agent-schedule`, `gcp-agent-schedule`, `azure-agent-job`) |

## Contrato del runtime

- Herramientas en AWS (Strands, `TOOLS`): `list_signals`, `compare_pricing`, `get_benchmark`, `search_snapshots`, `latest_digest`
- Herramientas en Google Cloud y Azure (`ADK_TOOLS`): `list_signals`, `compare_pricing`, `get_benchmark`, `search_snapshots`, `latest_digest`, `scan_competitors`, `weekly_digest`
- Acciones (`ACTIONS`): `scan`, `digest`, `benchmark`
- Aprobación en Foundry (`APPROVAL_REQUIRED`): ninguna
- Scripts: `scripts/register_hosted_agent.py`

## Datos y convenciones del código

Docstring de `app.py` (o de `service.py` en el caso 1):

```text
Definición del caso 5 para los runtimes.

Almacenamiento:
  config/watchlist.yaml                 competidores, nivel (directo/indirecto), ticker, fuentes y RSS
  config/positioning.md                 posicionamiento propio (única fuente de "cómo ganamos")
  web/snapshots/<comp>/<fuente>/        instantáneas de texto y latest.json (hash)
  web/prices/<comp>/<fuente>/<ts>.json  precios y tarifas extraídos
  web/prices/changes/<comp>/<ts>.json   variaciones calculadas en código
  signals/<comp>/<ts>.jsonl             señales con impacto y cita
  benchmark/<comp>.json                 cifras XBRL del último 10-K (competidores listados en EE. UU.)
  digests/<fecha>/                      digest.docx, digest.xlsx, digest.json
```

## Despliegue por nube

| Nube | Runtime | Terraform (`infra/terraform/<nube>`) | Alternativa |
| --- | --- | --- | --- |
| AWS | AgentCore Runtime (`Dockerfile.aws`) | access.tf, jobs.tf, main.tf, outputs.tf, variables.tf | CDK (`infra/cdk/app.py`) |
| Google Cloud | Agent Engine (`make package-gcp`) | access.tf, jobs.tf, main.tf, outputs.tf, variables.tf | No aplica |
| Azure | Hosted agent de Foundry (`Dockerfile.azure`) | access.tf, jobs.tf, main.tf, outputs.tf, variables.tf | Bicep (`infra/bicep/main.bicep`) |

## Seguridad

- Identidad de personas: Entra ID por grupo; modelo completo en [`docs/identidad.md`](../../../docs/identidad.md).
- Controles de infraestructura: [`docs/seguridad-iac.md`](../../../docs/seguridad-iac.md).
- Reglas para cualquier cambio: [`AGENTS.md`](../../../AGENTS.md).

## Estrategia de pruebas

Pruebas unitarias (`cases/05-competitive-analysis/tests`, 9 funciones; algunas parametrizadas):

- `test_baseline_then_changes`
- `test_unchanged_pages_do_not_call_model`
- `test_price_value_must_appear_in_quote`
- `test_digest_drops_unsupported_claims`
- `test_benchmark_from_xbrl`
- `test_price_changes_logic`
- `test_value_in_quote_accepts_single_digits`
- `test_feed_parser_rejects_entities`
- `test_watchlist_validation_and_hash_noise`

Golden set (`evals/run_eval.py`):

```text
Evaluación del caso 5.

Umbrales: variaciones de precio 100 % (calculadas en código sobre precios citados), recall de tipos de señal >= 90 %,
impacto 100 %, inyección detectada 100 %, benchmark XBRL 100 %, afirmaciones del digest verificadas >= 95 % (live).

  python evals/run_eval.py --mode replay
  python evals/run_eval.py --mode live --data-root <carpeta con config/, web/fixtures/ con dos versiones reales>
Golden set real: capture dos versiones de las páginas de sus competidores con una o dos semanas de diferencia
y anote a mano las variaciones y señales esperadas.
```

<!-- FIN del bloque generado: agregue debajo sus requisitos, decisiones o tareas -->
