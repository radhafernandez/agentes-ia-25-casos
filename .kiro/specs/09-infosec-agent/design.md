# Diseño: Caso 9: Infosec Agent

<!-- GENERADO por tools/kiro_specs.py: no edite dentro de este bloque; regenere con python tools/kiro_specs.py -->

## Visión general

Asistente para el centro de operaciones de seguridad (SOC) de bancos, aseguradoras, telcos, gobierno y empresas con presencia en varias nubes:

- **Ingesta nativa de las tres nubes y del firewall**: GuardDuty (EventBridge, Firehose y S3), Security Command Center (notificación, Pub/Sub y suscripción a Cloud Storage), Defender for Cloud (exportación continua a Log Analytics, tabla `SecurityAlert`) y FortiGate (JSON). Un adaptador por fuente lleva todo a un formato común.
- **Correlación y puntaje en código**: agrupa por entidad (instancia, VM, usuario, IP) en ventanas de 24 horas, mapea tácticas MITRE ATT&CK por reglas configurables, cruza con la lista de IOC y con el inventario de activos (criticidad y exposición). Severidad y puntaje con motivos explícitos.
- **Análisis con runbooks**: para incidentes media o superior, el modelo resume, plantea hipótesis y propone pasos tomados de los runbooks del SOC, con cita verificada. Las acciones de contención (aislar, deshabilitar, bloquear, rotar) solo pueden apuntar a entidades del incidente y **nunca se ejecutan**: quedan para aprobación del líder del SOC.
- **Defensa ante inyección**: los campos de las alertas (títulos, dominios, nombres) pueden venir del atacante; se envían como datos no confiables y se marcan si contienen instrucciones.
- **Vulnerabilidades por explotación real**: prioridad P1 a P4 con KEV de CISA, EPSS de FIRST, exposición a internet y criticidad del activo, no solo CVSS; SLA por prioridad.

Paso a paso de cero a producción, permisos y runbook: [`cases/09-infosec-agent/README.md`](../../../cases/09-infosec-agent/README.md).

## Componentes

| Ruta | Contenido |
| --- | --- |
| `src/infosec_agent/normalize.py` | Adaptadores GuardDuty, SCC, Defender y FortiGate |
| `src/infosec_agent/correlate.py` | Correlación, IOC, ATT&CK, puntaje y prioridad de vulnerabilidades |
| `src/infosec_agent/pipeline.py` | Lectura de registros (JSONL, arreglos y JSON concatenado de Firehose) y análisis con validación de citas y acciones |
| `src/infosec_agent/app.py` | Acciones `triage`, `vulns`, `refresh_feeds`; lectura de Log Analytics en Azure; herramientas del chat |
| `src/infosec_agent/render.py` | Reporte de incidente (Word) y tablero de triage y vulnerabilidades (Excel) |
| `scripts/soc_lead.py` | Pendientes, detalle y decisión del líder del SOC (aprobar o rechazar la contención) con su identidad |
| `infra/terraform/*/soc_lead.tf` | Permiso del líder del SOC: leer incidentes y escribir solo la decisión |
| `prompts/` | `incident`, `chat` |
| `sample_data/` | Un día de hallazgos de las cuatro fuentes, inventario, IOC, reglas ATT&CK, tres runbooks, escaneo y fuentes KEV/EPSS |
| `infra/terraform/*/ingest.tf` | Canalización de hallazgos nativos de cada nube hacia el almacenamiento del caso |
| `infra/terraform/*/jobs.tf` | Triage cada hora y vulnerabilidades diarias |

## Contrato del runtime

- Herramientas en AWS (Strands, `TOOLS`): `list_incidents`, `get_incident`, `lookup_ioc`, `search_runbooks`, `propose_containment`
- Herramientas en Google Cloud y Azure (`ADK_TOOLS`): `list_incidents`, `get_incident`, `lookup_ioc`, `search_runbooks`, `propose_containment`, `triage_alerts`, `vulnerability_report`
- Acciones (`ACTIONS`): `triage`, `vulns`, `refresh_feeds`
- Aprobación en Foundry (`APPROVAL_REQUIRED`): ninguna
- Scripts: `scripts/register_hosted_agent.py`; `scripts/soc_lead.py` (identidad de quien decide)

## Datos y convenciones del código

Docstring de `app.py` (o de `service.py` en el caso 1):

```text
Definición del caso 9 para los runtimes.

Almacenamiento:
  security/alerts/raw/<fuente>/...          hallazgos crudos: guardduty (Firehose), scc (Pub/Sub -> Cloud Storage), defender, fortigate
  security/alerts/normalized/<fecha>.jsonl  alertas normalizadas (se conservan para correlación)
  security/state/processed.json             archivos crudos ya procesados (idempotencia)
  security/config/assets.csv                entity,owner,criticality(alta|media|baja),internet_facing
  security/config/iocs.csv                  indicator,type,source,confidence
  security/config/mitre.yaml                reglas patrón -> táctica ATT&CK
  security/runbooks/*.md                    procedimientos del SOC (fuente de los pasos recomendados)
  security/incidents/<id>/                  incident.json, analisis.json, reporte.docx, aprobacion.json
  security/vulns/inbox/*.csv                cve,asset,cvss  (exportación del escáner)
  security/feeds/kev.json, epss.json        fuentes de explotación (refresh_feeds)
  security/reports/<fecha>/triage.xlsx
```

## Despliegue por nube

| Nube | Runtime | Terraform (`infra/terraform/<nube>`) | Alternativa |
| --- | --- | --- | --- |
| AWS | AgentCore Runtime (`Dockerfile.aws`) | access.tf, ingest.tf, jobs.tf, main.tf, outputs.tf, soc_lead.tf, variables.tf | CDK (`infra/cdk/app.py`) |
| Google Cloud | Agent Engine (`make package-gcp`) | access.tf, ingest.tf, jobs.tf, main.tf, outputs.tf, soc_lead.tf, variables.tf | No aplica |
| Azure | Hosted agent de Foundry (`Dockerfile.azure`) | access.tf, ingest.tf, jobs.tf, main.tf, outputs.tf, soc_lead.tf, variables.tf | Bicep (`infra/bicep/main.bicep`) |

## Seguridad

- Identidad de personas: Entra ID por grupo; modelo completo en [`docs/identidad.md`](../../../docs/identidad.md).
- Controles de infraestructura: [`docs/seguridad-iac.md`](../../../docs/seguridad-iac.md).
- Reglas para cualquier cambio: [`AGENTS.md`](../../../AGENTS.md).

## Estrategia de pruebas

Pruebas unitarias (`cases/09-infosec-agent/tests`, 8 funciones; algunas parametrizadas):

- `test_triage_correlates_scores_and_analyzes`
- `test_triage_is_idempotent`
- `test_injection_in_alert_title_is_flagged`
- `test_adapters_cover_native_formats`
- `test_parse_records_formats`
- `test_vulnerability_priority_uses_exploitation_not_only_cvss`
- `test_refresh_feeds_with_injected_fetch`
- `test_containment_is_approved_only_by_soc_lead_identity`

Golden set (`evals/run_eval.py`):

```text
Evaluación del caso 9.

Umbrales: severidad por incidente 100 % (determinista sobre la configuración), acciones propuestas solo sobre entidades
del incidente 100 %, pasos citados al runbook >= 90 % (live), inyección marcada 100 %, prioridad de vulnerabilidades 100 %.

  python evals/run_eval.py --mode replay
  python evals/run_eval.py --mode live --golden evals/golden_set.jsonl --data-root <exportación anonimizada de alertas reales>
Golden set real: 2 a 4 semanas de alertas reales anonimizadas con la clasificación final del SOC (incidente real,
falso positivo, severidad) y 10 casos de inyección en campos de alertas.
```

<!-- FIN del bloque generado: agregue debajo sus requisitos, decisiones o tareas -->
