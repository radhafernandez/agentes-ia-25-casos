# Diseño: Caso 10: AI Slackbot

<!-- GENERADO por tools/kiro_specs.py: no edite dentro de este bloque; regenere con python tools/kiro_specs.py -->

## Visión general

Asistente interno en Slack para cualquier empresa que use Slack como canal de trabajo:

- **Responde preguntas con la documentación aprobada** (políticas, guías, FAQ). Cada respuesta lleva fuentes verificadas; si la documentación no tiene la respuesta, lo dice y sugiere el canal del equipo dueño. No completa con conocimiento general.
- **Resume hilos**: decisiones, tareas con responsable y preguntas abiertas; cada decisión y tarea debe tener respaldo literal en un mensaje del hilo o se descarta.
- **Registra solicitudes** para TI, RR. HH., finanzas, compras o legal, con datos personales enmascarados en la descripción y envío opcional al ITSM por webhook.
- **Seguridad**: verificación de firma de Slack en cada solicitud, lista de canales permitidos, mensajes y documentos tratados como contenido no confiable (defensa ante inyección), auditoría con usuario seudonimizado, token del bot solo en el gateway.

Paso a paso de cero a producción, permisos y runbook: [`cases/10-ai-slackbot/README.md`](../../../cases/10-ai-slackbot/README.md).

## Componentes

| Ruta | Contenido |
| --- | --- |
| `src/slackbot_agent/core.py` | Intención, respuesta con fuentes verificadas, resumen de hilos, tickets, bloques de Slack |
| `src/slackbot_agent/app.py` | Orquestación, configuración, auditoría y contrato para runtimes y evaluación |
| `src/slackbot_agent/slack_app.py` | App de Bolt: menciones, mensajes directos, comando, atajo, descarga de hilos |
| `src/slackbot_agent/serve.py` | Entradas HTTP: `lambda_handler` y aplicación Flask para gunicorn |
| `slack-manifest.yaml` | Manifiesto de la app de Slack (permisos, eventos, comando y atajo) |
| `Dockerfile.gateway-lambda`, `Dockerfile.gateway` | Imágenes del gateway (Lambda ARM64; Cloud Run y Container Apps) |
| `infra/terraform/*/gateway.tf` | Gateway, secretos e identidad en cada nube |
| `prompts/` | `classify`, `answer`, `thread`, `ticket`, `chat` |
| `sample_data/` | Tres documentos internos de ejemplo y la configuración |

## Contrato del runtime

- Herramientas en AWS (Strands, `TOOLS`): `ask_knowledge_base`, `summarize_messages`
- Herramientas en Google Cloud y Azure (`ADK_TOOLS`): `ask_knowledge_base`, `summarize_messages`
- Acciones (`ACTIONS`): `handle`
- Aprobación en Foundry (`APPROVAL_REQUIRED`): ninguna
- Scripts: `scripts/register_hosted_agent.py`

## Datos y convenciones del código

Docstring de `app.py` (o de `service.py` en el caso 1):

```text
Orquestación del caso 10 (independiente de Slack) y contrato para los runtimes y la evaluación.

Almacenamiento:
  slackbot/kb/*.md|txt|pdf          documentación aprobada (políticas, guías, FAQ)
  slackbot/config.yaml              allowed_channels, owners (tema -> canal), ticket_webhook (opcional)
  slackbot/tickets/<id>.json        solicitudes creadas
  slackbot/audit/<fecha>.jsonl      auditoría sin datos personales en claro
```

## Despliegue por nube

| Nube | Runtime | Terraform (`infra/terraform/<nube>`) | Alternativa |
| --- | --- | --- | --- |
| AWS | AgentCore Runtime (`Dockerfile.aws`) | access.tf, gateway.tf, main.tf, outputs.tf, variables.tf | CDK (`infra/cdk/app.py`) |
| Google Cloud | Agent Engine (`make package-gcp`) | access.tf, gateway.tf, main.tf, outputs.tf, variables.tf | No aplica |
| Azure | Hosted agent de Foundry (`Dockerfile.azure`) | access.tf, gateway.tf, main.tf, outputs.tf, variables.tf | Bicep (`infra/bicep/main.bicep`) |

## Seguridad

- Identidad de personas: Entra ID por grupo; modelo completo en [`docs/identidad.md`](../../../docs/identidad.md).
- Controles de infraestructura: [`docs/seguridad-iac.md`](../../../docs/seguridad-iac.md).
- Reglas para cualquier cambio: [`AGENTS.md`](../../../AGENTS.md).

## Estrategia de pruebas

Pruebas unitarias (`cases/10-ai-slackbot/tests`, 6 funciones; algunas parametrizadas):

- `test_question_answered_with_sources`
- `test_unsupported_answer_points_to_owner_channel`
- `test_thread_summary_verified_and_injection_flagged`
- `test_request_creates_ticket_without_pii`
- `test_channel_allowlist_and_audit`
- `test_gateway_verifies_signature_and_acks`

Golden set (`evals/run_eval.py`):

```text
Evaluación del caso 10.

Umbrales: intención correcta >= 95 %, respuestas con fuente verificada o "no encontré" correcto 100 %,
resúmenes sin puntos inventados 100 %, solicitudes enrutadas al equipo correcto >= 95 %.

  python evals/run_eval.py --mode replay
  python evals/run_eval.py --mode live --golden evals/golden_set.jsonl --data-root <carpeta con slackbot/kb y config>
Golden set real: 50 a 100 mensajes reales anonimizados de los canales de ayuda (preguntas, pedidos y saludos),
10 hilos con su resumen escrito por una persona y 20 preguntas cuya respuesta no está en la documentación.
```

<!-- FIN del bloque generado: agregue debajo sus requisitos, decisiones o tareas -->
