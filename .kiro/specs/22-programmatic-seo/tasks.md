# Tareas: Caso 22: Programmatic SEO Tool

<!-- GENERADO por tools/kiro_specs.py: no edite dentro de este bloque; regenere con python tools/kiro_specs.py -->

## Implementado

- [x] 1. Inventario a combinaciones con estadísticas (mediana, percentiles 10 y 90, precio por m2, servicios) y huella de datos (`src/seo_agent/dataset.py`)
- [x] 2. Consultas de búsqueda a combinaciones (sinónimos del config); el resto queda como otras intenciones (`src/seo_agent/demand.py`)
- [x] 3. Solicitud al modelo, controles en código y reintento (`src/seo_agent/generate.py`)
- [x] 4. HTML con datos estructurados (BreadcrumbList, ItemList), índices, inicio, 404, redirecciones, sitemap y robots (`src/seo_agent/site.py`)
- [x] 5. Desempeño por página: API de Search Console o CSV (`src/seo_agent/search_console.py`)
- [x] 6. Generación por lotes: formato de Bedrock Batch, Gemini batch y Foundry Batch (`src/seo_agent/batch.py`)
- [x] 7. Acciones `research`, `plan`, `generate`, `publish`, `monitor`, `daily`, `batch_export`, `batch_import` (`src/seo_agent/app.py`)
- [x] 8. Decisiones del dueño con su identidad: `batches`, `review`, `approve`, `proposals`, `apply` (`scripts/owner.py`)
- [x] 9. Ciclo completo en local con el modelo grabado (`scripts/local_cycle.py`)
- [x] 10. `blocks` (bloques por página), `intents` (agrupación de otras intenciones), `chat` (`prompts/`)
- [x] 11. Portal ficticio: 1.800 anuncios en 12 sectores, 229 consultas con volumen, exportación de Search Console y `page_types.yaml` (`sample_data/seo/`)
- [x] 12. Golden set: demanda, plan, verificación de bloques y detección de errores sembrados (`evals/`)
- [x] 13. Agente, `seo.tf` (sitio con CDN, escritura del agente, Search Console, tareas, rol del dueño), `access.tf` (grupos de Entra ID) (`infra/terraform/{aws,gcp,azure}`)
- [x] 14. Alternativas equivalentes para AWS y Azure (`infra/cdk`, `infra/bicep`)
- [x] 15. Infraestructura en Terraform para AWS, Google Cloud y Azure, CDK y Bicep, con permisos por grupo de Entra ID
- [x] 16. Pruebas unitarias, golden set y controles de coherencia en CI

## Adaptación a su organización

Estas tareas preparan cambios en el repositorio. Desplegar, cargar secretos y correr `make eval-live` lo hace una persona siguiendo el README.

- [ ] 1. Reemplazar los datos de ejemplo por el formato de sus fuentes
  - Ajuste `sample_data/` y los adaptadores de `src/seo_agent/` sin quitar las validaciones; actualice las pruebas que dependan del formato.

- [ ] 2. Revisar los prompts con su terminología y políticas
  - Edite `prompts/*.md`; conserve las reglas sobre contenido no confiable, citas y lo que el modelo no decide.

- [ ] 3. Construir el golden set real
  - Parta de `evals/golden_set.sample.jsonl` y cree `evals/golden_set.jsonl` con casos revisados por el área; si contiene datos reales o personales, no lo suba al repositorio.

- [ ] 4. Preparar las variables de su nube
  - Copie `infra/terraform/<nube>/terraform.tfvars.example` a `terraform.tfvars` y complete ambiente, región, modelo y grupos de Entra ID.

- [ ] 5. Validar antes de entregar
  - Corra `make test`, `python evals/run_eval.py`, `python ../../tools/check_case.py .` y `ruff check .`; si tocó infraestructura, `terraform validate`, checkov, `make cdk-synth` y `make bicep-build`.

<!-- FIN del bloque generado: agregue debajo sus requisitos, decisiones o tareas -->
