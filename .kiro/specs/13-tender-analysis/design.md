# Diseño: Caso 13: Tender Document Analysis

<!-- GENERADO por tools/kiro_specs.py: no edite dentro de este bloque; regenere con python tools/kiro_specs.py -->

## Visión general

Asistente para comités de evaluación de compras (entidades públicas, empresas con procesos de licitación, organismos financiados por banca multilateral) que analizan pliegos y evalúan las ofertas recibidas:

- **Bases del proceso**: el modelo extrae presupuesto, garantía de seriedad, documentos exigidos (con su carácter subsanable o no), criterios de evaluación con puntaje y penalidades, siempre con cita literal verificada. El código renumera los criterios, comprueba que los puntajes sumen 100 y que exista un criterio económico.
- **Ofertas**: por cada oferente, el modelo propone precio, monto de la garantía, documentos presentados y evidencia para cada criterio técnico. El código verifica cada cita contra el texto de la oferta, exige que el precio aparezca en su cita y detecta texto dirigido a sistemas de IA.
- **Evaluación por reglas, no por el modelo**: descalifica por documentos no subsanables o garantía insuficiente; los puntos técnicos se limitan al máximo del criterio y valen cero sin cita; el puntaje económico es proporcional al menor precio válido. Alerta sobre ofertas sobre el presupuesto, anormalmente bajas (frente al promedio de las válidas) y textos muy parecidos entre oferentes (posible colusión, Jaccard sobre trigramas).
- **Entregables**: cuadro comparativo en Excel (el puntaje económico es una fórmula que se recalcula si el comité cambia una descalificación) e informe de evaluación en Word. La adjudicación la aprueba el comité evaluador.

Paso a paso de cero a producción, permisos y runbook: [`cases/13-tender-analysis/README.md`](../../../cases/13-tender-analysis/README.md).

## Componentes

| Ruta | Contenido |
| --- | --- |
| `src/tender_agent/schemas.py` | Esquemas de bases (`TenderSpec`), extracción de oferta (`BidExtraction`) y resultado (`BidResult`) |
| `src/tender_agent/pipeline.py` | Análisis de bases y extracción por oferta con verificación de citas y defensa ante inyección |
| `src/tender_agent/evaluation.py` | Reglas de descalificación, puntajes, alertas y ranking |
| `src/tender_agent/render.py` | Cuadro comparativo e informe de evaluación |
| `src/tender_agent/app.py` | Acciones `analyze_tender` y `evaluate`, herramientas del chat |
| `prompts/` | `tender`, `bid`, `chat` |
| `sample_data/` | Proceso ficticio de un ayuntamiento (120 portátiles) con cuatro ofertas que ejercitan cada regla |
| `infra/terraform/*/ocr.tf` | OCR administrado para bases y ofertas escaneadas |

## Contrato del runtime

- Herramientas en AWS (Strands, `TOOLS`): `analyze_tender`, `evaluate_bids`, `explain_bidder`
- Herramientas en Google Cloud y Azure (`ADK_TOOLS`): `analyze_tender`, `evaluate_bids`, `explain_bidder`
- Acciones (`ACTIONS`): `analyze_tender`, `evaluate`
- Aprobación en Foundry (`APPROVAL_REQUIRED`): ninguna
- Scripts: `scripts/register_hosted_agent.py`

## Datos y convenciones del código

Docstring de `app.py` (o de `service.py` en el caso 1):

```text
Definición del caso 13 para los runtimes.

Almacenamiento:
  tenders/<proceso>/bases/*              pliego de condiciones y anexos (pdf, txt, md; OCR si están escaneados)
  tenders/<proceso>/bids/<oferente>/*    documentos de cada oferta
  tenders/config.yaml                    abnormally_low_pct, similarity_threshold, guarantee_tolerance
  tenders/<proceso>/outputs/<ts>/        cuadro.xlsx, informe.docx, resultado.json, aprobacion.json
```

## Despliegue por nube

| Nube | Runtime | Terraform (`infra/terraform/<nube>`) | Alternativa |
| --- | --- | --- | --- |
| AWS | AgentCore Runtime (`Dockerfile.aws`) | access.tf, main.tf, ocr.tf, outputs.tf, variables.tf | CDK (`infra/cdk/app.py`) |
| Google Cloud | Agent Engine (`make package-gcp`) | access.tf, main.tf, ocr.tf, outputs.tf, variables.tf | No aplica |
| Azure | Hosted agent de Foundry (`Dockerfile.azure`) | access.tf, main.tf, ocr.tf, outputs.tf, variables.tf | Bicep (`infra/bicep/main.bicep`) |

## Seguridad

- Identidad de personas: Entra ID por grupo; modelo completo en [`docs/identidad.md`](../../../docs/identidad.md).
- Controles de infraestructura: [`docs/seguridad-iac.md`](../../../docs/seguridad-iac.md).
- Reglas para cualquier cambio: [`AGENTS.md`](../../../AGENTS.md).

## Estrategia de pruebas

Pruebas unitarias (`cases/13-tender-analysis/tests`, 5 funciones; algunas parametrizadas):

- `test_tender_spec`
- `test_full_evaluation`
- `test_tss_citation_not_in_offer_marks_missing`
- `test_price_must_be_verifiable`
- `test_similarity`

Golden set (`evals/run_eval.py`):

```text
Evaluación del caso 13.

Umbrales: ranking idéntico al del comité 100 %, descalificaciones correctas 100 %, alertas esperadas detectadas (recall) >= 95 %,
puntaje total por oferente dentro de +/- 0.5 puntos >= 95 %, cero puntos técnicos asignados sin cita verificada.

  python evals/run_eval.py --mode replay
  python evals/run_eval.py --mode live --golden evals/golden_set.jsonl --data-root <carpeta con tenders/<id>/bases, bids y config.yaml>
Golden set real: 5 a 10 procesos ya adjudicados con el informe de evaluación firmado por el comité (ranking, descalificaciones y puntajes).
```

<!-- FIN del bloque generado: agregue debajo sus requisitos, decisiones o tareas -->
