# Diseño: Caso 22: Programmatic SEO Tool

<!-- GENERADO por tools/kiro_specs.py: no edite dentro de este bloque; regenere con python tools/kiro_specs.py -->

## Visión general

Genera y mantiene páginas de aterrizaje por combinación de datos propios (aquí: tipo de propiedad, operación y sector de un portal inmobiliario) para captar búsquedas de cola larga. Cada página aporta datos que el sitio tiene y la competencia no: inventario activo, precios, tamaños y servicios, actualizados a diario.

Paso a paso de cero a producción, permisos y runbook: [`cases/22-programmatic-seo/README.md`](../../../cases/22-programmatic-seo/README.md).

## Componentes

| Ruta | Contenido |
| --- | --- |
| `src/seo_agent/dataset.py` | Inventario a combinaciones con estadísticas (mediana, percentiles 10 y 90, precio por m2, servicios) y huella de datos |
| `src/seo_agent/demand.py` | Consultas de búsqueda a combinaciones (sinónimos del config); el resto queda como otras intenciones |
| `src/seo_agent/generate.py` | Solicitud al modelo, controles en código y reintento |
| `src/seo_agent/site.py` | HTML con datos estructurados (BreadcrumbList, ItemList), índices, inicio, 404, redirecciones, sitemap y robots |
| `src/seo_agent/search_console.py` | Desempeño por página: API de Search Console o CSV |
| `src/seo_agent/batch.py` | Generación por lotes: formato de Bedrock Batch, Gemini batch y Foundry Batch |
| `src/seo_agent/app.py` | Acciones `research`, `plan`, `generate`, `publish`, `monitor`, `daily`, `batch_export`, `batch_import` |
| `scripts/owner.py` | Decisiones del dueño con su identidad: `batches`, `review`, `approve`, `proposals`, `apply` |
| `scripts/local_cycle.py` | Ciclo completo en local con el modelo grabado |
| `prompts/` | `blocks` (bloques por página), `intents` (agrupación de otras intenciones), `chat` |
| `sample_data/seo/` | Portal ficticio: 1.800 anuncios en 12 sectores, 229 consultas con volumen, exportación de Search Console y `page_types.yaml` |
| `evals/` | Golden set: demanda, plan, verificación de bloques y detección de errores sembrados |
| `infra/terraform/{aws,gcp,azure}` | Agente, `seo.tf` (sitio con CDN, escritura del agente, Search Console, tareas, rol del dueño), `access.tf` (grupos de Entra ID) |
| `infra/cdk`, `infra/bicep` | Alternativas equivalentes para AWS y Azure |

## Contrato del runtime

- Herramientas en AWS (Strands, `TOOLS`): `research_demand`, `plan_pages`, `generate_pages`, `publish_approved`, `monitor_pages`, `daily_cycle`, `page_status`
- Herramientas en Google Cloud y Azure (`ADK_TOOLS`): `research_demand`, `plan_pages`, `generate_pages`, `publish_approved`, `monitor_pages`, `daily_cycle`, `page_status`
- Acciones (`ACTIONS`): `research`, `plan`, `generate`, `publish`, `monitor`, `daily`, `batch_export`, `batch_import`
- Aprobación en Foundry (`APPROVAL_REQUIRED`): ninguna
- Scripts: `scripts/__init__.py`; `scripts/local_cycle.py`; `scripts/make_samples.py`; `scripts/owner.py` (identidad de quien decide); `scripts/register_hosted_agent.py`

## Datos y convenciones del código

Docstring de `app.py` (o de `service.py` en el caso 1):

```text
Definición del caso 22 para los runtimes.

Ciclo: demanda -> plan (solo combinaciones con datos propios mínimos y demanda real) -> generación de bloques con
controles -> MUESTRA para revisión humana -> APROBACIÓN DEL LOTE por el dueño editorial (scripts/owner.py, su
identidad) -> publicación gradual (cupo diario) -> monitoreo con Search Console -> propuestas de mejorar o retirar,
que aplica el dueño.

Almacenamiento:
  seo/config/page_types.yaml        tipos de página, mínimos de datos, ritmo, grupo de control, muestreo
  seo/data/listings.csv             inventario (exportado del warehouse)
  seo/data/search_terms.csv         investigación de palabras clave
  seo/data/search_console.csv       desempeño por página (si no se usa la API)
  seo/pages/<page_id>.json          estado, datos, bloques, hallazgos e historial de cada página
  seo/batches/<id>.json             lote generado, muestra, revisión y aprobación
  seo/reports/<fecha>/              demanda, plan, monitoreo y propuestas
  seo/audit/<fecha>/                quién generó, aprobó, publicó o retiró
  sitio (SITE_BUCKET o seo/site/)   HTML, sitemap.xml, robots.txt, redirects.json
```

## Despliegue por nube

| Nube | Runtime | Terraform (`infra/terraform/<nube>`) | Alternativa |
| --- | --- | --- | --- |
| AWS | AgentCore Runtime (`Dockerfile.aws`) | access.tf, main.tf, outputs.tf, seo.tf, variables.tf | CDK (`infra/cdk/app.py`) |
| Google Cloud | Agent Engine (`make package-gcp`) | access.tf, main.tf, outputs.tf, seo.tf, variables.tf | No aplica |
| Azure | Hosted agent de Foundry (`Dockerfile.azure`) | access.tf, main.tf, outputs.tf, seo.tf, variables.tf | Bicep (`infra/bicep/main.bicep`) |

## Seguridad

- Identidad de personas: Entra ID por grupo; modelo completo en [`docs/identidad.md`](../../../docs/identidad.md).
- Controles de infraestructura: [`docs/seguridad-iac.md`](../../../docs/seguridad-iac.md).
- Reglas para cualquier cambio: [`AGENTS.md`](../../../AGENTS.md).

## Estrategia de pruebas

Pruebas unitarias (`cases/22-programmatic-seo/tests`, 17 funciones; algunas parametrizadas):

- `test_combos_and_facts_come_from_active_inventory`
- `test_demand_parses_synonyms_and_keeps_other_intents`
- `test_research_clusters_only_keep_real_queries`
- `test_plan_requires_own_data_and_demand_and_holds_out_control_group`
- `test_check_flags_invented_numbers_other_sectors_claims_dashes_and_length`
- `test_generate_retries_once_and_rejects_what_still_fails`
- `test_approval_is_not_an_agent_action_or_tool`
- `test_owner_needs_identity_outside_local_mode`
- `test_sample_rejection_within_tolerance_rejects_only_those_pages`
- `test_sample_rejection_above_tolerance_rejects_whole_batch`
- `test_publish_respects_daily_quota_and_builds_site`
- `test_page_html_escapes_data_and_has_structured_data`
- `test_page_that_loses_data_is_retired_and_redirected`
- `test_new_data_keeps_published_version_until_new_one_is_approved`
- `test_monitor_proposes_and_owner_applies`
- `test_batch_export_import_roundtrip`
- `test_page_status_tool_validates_ids`

Golden set (`evals/run_eval.py`):

```text
Evaluación del caso 22.

Métricas y umbrales:
  demanda       consulta -> combinación (o ninguna) con los sinónimos del config          100 %
  plan          decisión por combinación: crear, control, sin página, noindex             100 %
  verificacion  bloques del modelo que pasan todos los controles en uno o dos intentos      95 %
  controles     el verificador detecta cada error sembrado (cifra, sector, afirmación,     100 %
                raya larga, casi duplicado)

  python evals/run_eval.py --mode replay
  python evals/run_eval.py --mode live --golden evals/golden_set.jsonl --data-root <carpeta con seo/>
Golden set real: 50 consultas reales etiquetadas, 30 combinaciones con su decisión esperada y 40 combinaciones para
redactar con el modelo de producción; la revisión editorial a ciegas de una muestra completa la medición (README).
```

<!-- FIN del bloque generado: agregue debajo sus requisitos, decisiones o tareas -->
