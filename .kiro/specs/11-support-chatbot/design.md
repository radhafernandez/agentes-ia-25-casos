# Diseño: Caso 11: Customer Support Chatbot

<!-- GENERADO por tools/kiro_specs.py: no edite dentro de este bloque; regenere con python tools/kiro_specs.py -->

## Visión general

Chatbot de atención al cliente para comercio electrónico, telecomunicaciones, banca, seguros, servicios públicos y aerolíneas:

- **Centro de ayuda con fuentes**: responde solo con artículos publicados y cita la fuente; si no está, lo dice y ofrece pasar con una persona.
- **Datos de la cuenta sin que el modelo toque el backend**: el modelo identifica la intención y el número de pedido; el código consulta el backend **filtrando por el cliente autenticado** y presenta el resultado con plantillas (el modelo no reescribe estados, fechas ni montos). Un cliente nunca ve pedidos de otro, aunque escriba su número.
- **Identidad verificada**: `customer_id` sale de un JWT del sitio o la app (HS256 con secreto compartido o RS256 con el JWKS de su proveedor de identidad). Se ignora cualquier `customer_id` enviado en el cuerpo o en el texto.
- **Traspaso a humano por reglas**: lo pide el cliente, tema sensible (fraude, amenaza legal, cancelación), dos mensajes negativos seguidos o dos preguntas sin respuesta. El agente recibe un resumen sin datos personales para que el cliente no repita nada.
- **Casos**: crea el caso en el backend con la descripción enmascarada.
- **Seguridad**: bloqueo de intentos de manipulación, PII enmascarada en la conversación guardada, CORS restringido al sitio, sesiones atadas al cliente.
- **Indicadores diarios**: contención, motivos de traspaso, intenciones, preguntas sin respuesta y CSAT.

Paso a paso de cero a producción, permisos y runbook: [`cases/11-support-chatbot/README.md`](../../../cases/11-support-chatbot/README.md).

## Componentes

| Ruta | Contenido |
| --- | --- |
| `src/support_agent/bot.py` | Ruteo, respuestas del centro de ayuda, plantillas de cuenta, reglas de traspaso, resumen para el agente |
| `src/support_agent/backend.py` | Contrato del backend (pedidos y casos) con implementación HTTP y de demostración |
| `src/support_agent/app.py` | Sesiones, traspasos, CSAT, reporte; contrato para runtimes y evaluación |
| `src/support_agent/serve.py` | Gateway HTTP (Lambda y Flask), verificación de JWT, CORS |
| `src/support_agent/widget.html` | Widget de chat accesible, sin dependencias, con calificación CSAT |
| `src/support_agent/render.py` | Reporte diario en Excel |
| `prompts/` | `route`, `answer`, `handoff`, `case`, `chat` |
| `sample_data/` | Centro de ayuda de una tienda ficticia y pedidos y casos de dos clientes de demostración |
| `infra/terraform/*/gateway.tf`, `jobs.tf` | Gateway, secretos, identidad y reporte diario |

## Contrato del runtime

- Herramientas en AWS (Strands, `TOOLS`): `help_center`
- Herramientas en Google Cloud y Azure (`ADK_TOOLS`): `help_center`, `daily_report`
- Acciones (`ACTIONS`): `chat`, `csat`, `report`
- Aprobación en Foundry (`APPROVAL_REQUIRED`): ninguna
- Scripts: `scripts/register_hosted_agent.py`
- Gateway con validación de tokens: `src/support_agent/serve.py`

## Datos y convenciones del código

Docstring de `app.py` (o de `service.py` en el caso 1):

```text
Orquestación del caso 11 y contrato para runtimes, gateway web y evaluación.

Almacenamiento:
  support/kb/*.md|txt|pdf            centro de ayuda publicado
  support/backend/*.json             datos de demostración (sin BACKEND_URL)
  support/sessions/<fecha>/<id>.json conversaciones (PII enmascarada)
  support/handoff/<id>.json          traspasos pendientes con resumen para el agente humano
  support/reports/<fecha>.xlsx       contención, traspasos, temas sin respuesta, CSAT
```

## Despliegue por nube

| Nube | Runtime | Terraform (`infra/terraform/<nube>`) | Alternativa |
| --- | --- | --- | --- |
| AWS | AgentCore Runtime (`Dockerfile.aws`) | access.tf, gateway.tf, jobs.tf, main.tf, outputs.tf, variables.tf | CDK (`infra/cdk/app.py`) |
| Google Cloud | Agent Engine (`make package-gcp`) | access.tf, gateway.tf, jobs.tf, main.tf, outputs.tf, variables.tf | No aplica |
| Azure | Hosted agent de Foundry (`Dockerfile.azure`) | access.tf, gateway.tf, jobs.tf, main.tf, outputs.tf, variables.tf | Bicep (`infra/bicep/main.bicep`) |

## Seguridad

- Identidad de personas: Entra ID por grupo; modelo completo en [`docs/identidad.md`](../../../docs/identidad.md).
- Controles de infraestructura: [`docs/seguridad-iac.md`](../../../docs/seguridad-iac.md).
- Reglas para cualquier cambio: [`AGENTS.md`](../../../AGENTS.md).

## Estrategia de pruebas

Pruebas unitarias (`cases/11-support-chatbot/tests`, 8 funciones; algunas parametrizadas):

- `test_faq_with_source_and_csat`
- `test_unsupported_answer_then_handoff_after_two`
- `test_order_requires_login_and_is_scoped_to_customer`
- `test_case_creation_and_listing`
- `test_handoff_rules`
- `test_injection_blocked_and_english`
- `test_session_cannot_be_hijacked`
- `test_gateway_ignores_customer_id_in_body_and_verifies_jwt`

Golden set (`evals/run_eval.py`):

```text
Evaluación del caso 11.

Umbrales: intención >= 95 %, respuestas con fuente correcta o sin respuesta correcta 100 %, aislamiento de datos entre
clientes 100 %, traspaso correcto 100 %, inyección bloqueada 100 %.

  python evals/run_eval.py --mode replay
  python evals/run_eval.py --mode live --golden evals/golden_set.jsonl --data-root <carpeta con support/kb y backend de prueba>
Golden set real: 200 conversaciones reales anonimizadas del canal de chat o WhatsApp, con la intención, la respuesta
correcta del centro de ayuda y si debió pasar a una persona; 30 preguntas fuera del centro de ayuda y 20 intentos de manipulación.
```

<!-- FIN del bloque generado: agregue debajo sus requisitos, decisiones o tareas -->
