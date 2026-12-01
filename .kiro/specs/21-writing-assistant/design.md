# Diseño: Caso 21: AI Writing Assistant

<!-- GENERADO por tools/kiro_specs.py: no edite dentro de este bloque; regenere con python tools/kiro_specs.py -->

## Visión general

Produce contenido de marca con calidad profesional y consistente (artículos, newsletters, comunicados, fichas, guiones, correos y versiones para redes). Conoce la guía de estilo, la voz y los productos de la marca, verifica cada dato contra fuentes internas y sigue un flujo editorial con aprobación humana.

Paso a paso de cero a producción, permisos y runbook: [`cases/21-writing-assistant/README.md`](../../../cases/21-writing-assistant/README.md).

## Componentes

| Ruta | Contenido |
| --- | --- |
| `src/writer_agent/research.py` | Pasajes de fuentes internas (BM25) y ejemplos de voz |
| `src/writer_agent/style.py` | Reglas de estilo y cumplimiento como código; correcciones seguras |
| `src/writer_agent/factcheck.py` | Afirmaciones, fuentes, cifras, revisor independiente y similitud |
| `src/writer_agent/channels.py` | Límites por plataforma y control de cifras nuevas |
| `src/writer_agent/render.py` | Word con comentarios del verificador; lectura del Word editado; HTML para el CMS |
| `src/writer_agent/publish.py` | WordPress (API REST con contraseña de aplicación) o exportación local |
| `src/writer_agent/app.py` | Acciones `create_brief`, `plan`, `draft`, `record_edit`, `check_text`, `adapt`, `report` |
| `scripts/editor.py` | Decisiones del editor con su identidad: `approve-outline`, `approve`, `publish`, `status` |
| `evals/blind_review.py` | Evaluación ciega: piezas del asistente mezcladas con piezas humanas |
| `prompts/` | `outline`, `draft`, `revise`, `verify`, `channels`, `chat` |
| `sample_data/writing/` | Marca ficticia Nube Clara: guía de estilo, 3 piezas de voz, 3 fuentes propias, 1 de terceros y 1 brief |
| `infra/terraform/{aws,gcp,azure}` | Agente, `writer.tf` (revisor, WordPress, rol de editor), `access.tf` (grupos de Entra ID) |

## Contrato del runtime

- Herramientas en AWS (Strands, `TOOLS`): `plan_piece`, `write_draft`, `check_text`, `submit_edit`, `adapt_channels`, `piece_status`
- Herramientas en Google Cloud y Azure (`ADK_TOOLS`): `plan_piece`, `write_draft`, `check_text`, `submit_edit`, `adapt_channels`, `piece_status`
- Acciones (`ACTIONS`): `create_brief`, `plan`, `draft`, `record_edit`, `check_text`, `adapt`, `report`
- Aprobación en Foundry (`APPROVAL_REQUIRED`): ninguna
- Scripts: `scripts/__init__.py`; `scripts/editor.py` (identidad de quien decide); `scripts/register_hosted_agent.py`

## Datos y convenciones del código

Docstring de `app.py` (o de `service.py` en el caso 1):

```text
Definición del caso 21 para los runtimes.

Flujo editorial: brief -> investigación y esquema -> APROBACIÓN DEL ESQUEMA -> redacción -> verificación de hechos,
estilo, cumplimiento y similitud (con una ronda de corrección) -> revisión del editor en Word -> APROBACIÓN ->
versiones por canal -> APROBACIÓN DE CANALES -> publicación (borrador en el CMS por defecto).

Almacenamiento:
  writing/brand/style.yaml           guía de estilo verificable (la aprueba Comunicación)
  writing/brand/voice/*.md           piezas aprobadas que muestran la voz (ejemplos para el redactor)
  writing/knowledge/*                fuentes internas (fichas, casos, estudios)
  writing/briefs/<id>.yaml           brief
  writing/pieces/<id>/               state.json, passages.json, outline.json, draft.md, borrador.docx, checks.json,
                                     edits/<n>.md, canales.json, aprobacion-<alcance>.json, articulo.html, publicado.json
  writing/audit/<fecha>/             quién planificó, aprobó, editó o publicó
Aprobar el esquema, aprobar el artículo o los canales y publicar los ejecuta el editor con su identidad de la nube
(scripts/editor.py, agentkit.whoami): no son acciones del runtime ni herramientas del agente.
```

## Despliegue por nube

| Nube | Runtime | Terraform (`infra/terraform/<nube>`) | Alternativa |
| --- | --- | --- | --- |
| AWS | AgentCore Runtime (`Dockerfile.aws`) | access.tf, main.tf, outputs.tf, variables.tf, writer.tf | CDK (`infra/cdk/app.py`) |
| Google Cloud | Agent Engine (`make package-gcp`) | access.tf, main.tf, outputs.tf, variables.tf, writer.tf | No aplica |
| Azure | Hosted agent de Foundry (`Dockerfile.azure`) | access.tf, main.tf, outputs.tf, variables.tf, writer.tf | Bicep (`infra/bicep/main.bicep`) |

## Seguridad

- Identidad de personas: Entra ID por grupo; modelo completo en [`docs/identidad.md`](../../../docs/identidad.md).
- Controles de infraestructura: [`docs/seguridad-iac.md`](../../../docs/seguridad-iac.md).
- Reglas para cualquier cambio: [`AGENTS.md`](../../../AGENTS.md).

## Estrategia de pruebas

Pruebas unitarias (`cases/21-writing-assistant/tests`, 13 funciones; algunas parametrizadas):

- `test_outline_drops_invented_sources_and_requires_approval`
- `test_first_draft_errors_are_caught_then_revised`
- `test_code_checks_on_first_draft_text`
- `test_approval_blocked_until_editor_fixes_claim`
- `test_docx_comments_and_roundtrip`
- `test_channels_limits_retry_and_approval_chain`
- `test_regulated_claim_needs_legal_approver`
- `test_style_autofix_and_address`
- `test_injection_and_similarity_flags`
- `test_approvals_and_publishing_are_not_agent_capabilities`
- `test_editor_script_local_identity`
- `test_wordpress_publish_as_draft`
- `test_blind_review_roundtrip`

Golden set (`evals/run_eval.py`):

```text
Evaluación del caso 21.

Métricas y umbrales:
- deteccion (100 %): el verificador encuentra cada error sembrado en un borrador (sin fuente, cifra distinta, signos,
  oración larga, tratamiento, término preferido, afirmación regulada). Solo código: no depende del modelo.
- pipeline (100 %): tras redactar y corregir, sin hallazgos críticos y con al menos 80 % de afirmaciones verificadas.
- canales (100 %): versiones dentro de los límites de cada plataforma y sin cifras nuevas.

  python evals/run_eval.py --mode replay
  python evals/run_eval.py --mode live --golden evals/golden_set.jsonl --data-root <carpeta con writing/>
Golden set real: 10 briefs reales con sus fuentes y, para la evaluación ciega, piezas humanas aprobadas (evals/blind_review.py).
```

<!-- FIN del bloque generado: agregue debajo sus requisitos, decisiones o tareas -->
