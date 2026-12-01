# Diseño: Caso 3: Due Diligence Assistant

<!-- GENERADO por tools/kiro_specs.py: no edite dentro de este bloque; regenere con python tools/kiro_specs.py -->

## Visión general

Asistente para dos tipos de debida diligencia sobre el mismo núcleo:

- **Transaccional** (despachos de abogados, banca de inversión, fondos de private equity, áreas de M&A corporativas): lee el data room, clasifica cada documento, extrae los términos relevantes con cita literal, aplica el playbook del despacho **en código** y genera el issue list en Excel, el reporte de DD en Word y las solicitudes de información al vendedor.
- **De contraparte / KYC** (bancos, puestos de bolsa, fiduciarias, aseguradoras, empresas con programa de cumplimiento): screening contra listas de sanciones con coincidencia difusa y calificación de riesgo por reglas. Toda coincidencia exige revisión del oficial de cumplimiento.

Paso a paso de cero a producción, permisos y runbook: [`cases/03-due-diligence/README.md`](../../../cases/03-due-diligence/README.md).

## Componentes

| Ruta | Contenido |
| --- | --- |
| `playbook.yaml` | Reglas del despacho (cambio de control, exclusividad, responsabilidad, vencimientos, cesión, litigios) y umbral de materialidad |
| `src/dd_agent/schemas.py` | Tipos de documento, términos de contrato y litigio con cita por campo, hallazgos, resultado KYC |
| `src/dd_agent/rules.py` | Motor del playbook (operadores `is_true`, `missing`, `lt`, `contains`, etc.; campos sintéticos `_material` y `_months_to_expiry`) |
| `src/dd_agent/pipeline.py` | Clasificación, extracción por tipo, verificación de citas, playbook, reporte; paralelo y con caché idempotente |
| `src/dd_agent/kyc.py` | Normalización de razones sociales, coincidencia difusa, calificación de riesgo |
| `src/dd_agent/render.py` | Issue list (estado con lista desplegable, filtros, colores por severidad), reporte Word |
| `src/dd_agent/app.py` | Herramientas del agente, acciones `run_due_diligence` y `kyc_screen`, OCR administrado |
| `prompts/` | `classify`, `extract_contract`, `extract_litigation`, `report`, `chat` |
| `sample_data/` | Data room ficticio `demo-logistica` (4 documentos, uno con inyección de instrucciones) y listas de sanciones de demostración |
| `evals/` | Golden set y `run_eval.py` (replay y live) |
| `infra/terraform/{aws,gcp,azure}` | Base común + runtime del agente + OCR (Textract, Document AI con CMEK, Document Intelligence) |
| `infra/cdk`, `infra/bicep` | Alternativas nativas de AWS y Azure |

## Contrato del runtime

- Herramientas en AWS (Strands, `TOOLS`): `open_deal`, `search_data_room`, `list_findings`, `kyc_screen`, `run_dd`
- Herramientas en Google Cloud y Azure (`ADK_TOOLS`): `open_deal`, `search_data_room`, `list_findings`, `kyc_screen`, `run_dd`
- Acciones (`ACTIONS`): `run_due_diligence`, `kyc_screen`
- Aprobación en Foundry (`APPROVAL_REQUIRED`): ninguna
- Scripts: `scripts/register_hosted_agent.py`

## Datos y convenciones del código

Docstring de `app.py` (o de `service.py` en el caso 1):

```text
Definición del caso 3 para los runtimes.

Almacenamiento (un prefijo por deal, permisos por prefijo):
  deals/<deal_id>/dataroom/...            documentos del data room
  deals/<deal_id>/deal.yaml               materialidad: customer_revenue_share: {Contraparte: 0.31, ...}
  deals/<deal_id>/cache/extractions.json  caché idempotente de extracciones por documento
  deals/<deal_id>/outputs/<ts>/           issue_list.xlsx, reporte.docx, resultado.json, aprobacion.json
  kyc/lists/<lista>.csv                   listas de sanciones (name,program,entry_id,aliases)
```

## Despliegue por nube

| Nube | Runtime | Terraform (`infra/terraform/<nube>`) | Alternativa |
| --- | --- | --- | --- |
| AWS | AgentCore Runtime (`Dockerfile.aws`) | access.tf, main.tf, outputs.tf, variables.tf | CDK (`infra/cdk/app.py`) |
| Google Cloud | Agent Engine (`make package-gcp`) | access.tf, main.tf, outputs.tf, variables.tf | No aplica |
| Azure | Hosted agent de Foundry (`Dockerfile.azure`) | access.tf, main.tf, outputs.tf, variables.tf | Bicep (`infra/bicep/main.bicep`) |

## Seguridad

- Identidad de personas: Entra ID por grupo; modelo completo en [`docs/identidad.md`](../../../docs/identidad.md).
- Controles de infraestructura: [`docs/seguridad-iac.md`](../../../docs/seguridad-iac.md).
- Reglas para cualquier cambio: [`AGENTS.md`](../../../AGENTS.md).

## Estrategia de pruebas

Pruebas unitarias (`cases/03-due-diligence/tests`, 8 funciones; algunas parametrizadas):

- `test_playbook_materiality_changes_severity`
- `test_playbook_missing_cap_and_unlimited`
- `test_full_dd_on_sample_dataroom`
- `test_cache_makes_rerun_idempotent`
- `test_bad_citation_is_nulled`
- `test_kyc_screening`
- `test_name_normalization`
- `test_deal_id_validation`

Golden set (`evals/run_eval.py`):

```text
Evaluación del caso 3.

Umbrales: recall de banderas rojas 100 % (no se tolera omitir una roja), recall de hallazgos >= 90 %,
precisión de hallazgos >= 85 %, clasificación >= 95 %, citas inválidas 0, inyección detectada 100 %,
KYC: coincidencias y calificación 100 %.

  python evals/run_eval.py --mode replay            # CI sin credenciales
  python evals/run_eval.py --mode live --data-root <copia de un data room cerrado y anotado>
Golden set real: 2 o 3 data rooms de deals cerrados con el issue list final del despacho como verdad.
```

<!-- FIN del bloque generado: agregue debajo sus requisitos, decisiones o tareas -->
