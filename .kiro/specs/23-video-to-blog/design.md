# Diseño: Caso 23: Video to Blog Post Generator

<!-- GENERADO por tools/kiro_specs.py: no edite dentro de este bloque; regenere con python tools/kiro_specs.py -->

## Visión general

Convierte videos con derechos propios (pódcast en video, webinars, conferencias, demos, clases) en artículos de blog con citas literales y su minuto. También produce capítulos para YouTube, fotogramas de momentos clave, metadatos SEO y piezas derivadas: newsletter, LinkedIn, hilo de X y carrusel de Instagram.

Paso a paso de cero a producción, permisos y runbook: [`cases/23-video-to-blog/README.md`](../../../cases/23-video-to-blog/README.md).

## Componentes

| Ruta | Contenido |
| --- | --- |
| `src/video_agent/transcripts.py` | Transcribe, Speech-to-Text v2 (Chirp 3) y Azure AI Speech: inicio, recogida y normalización con diarización; vocabulario |
| `src/video_agent/media.py` | ffmpeg (incluido en `imageio-ffmpeg`): duración, audio FLAC de 16 kHz y fotogramas |
| `src/video_agent/speakers.py` | Etiquetas de diarización a nombres, con evidencia verificada |
| `src/video_agent/chapters.py` | Capítulos con las reglas de YouTube |
| `src/video_agent/quotes.py` | Verificación literal de citas y de atribución |
| `src/video_agent/article.py` | Redacción, controles, revisor de fidelidad y reintento |
| `src/video_agent/derivatives.py` | Newsletter, LinkedIn, hilo, carrusel y descripción de YouTube, con sus controles |
| `src/video_agent/render.py` | Markdown, HTML escapado, descripción de YouTube y paquete para invitados |
| `src/video_agent/app.py` | Acciones `process`, `status`, `report`; funciones del editor fuera de `ACTIONS` |
| `scripts/editor.py` | Decisiones del editor: `pending`, `review`, `guest`, `redo`, `approve`, `publish`, `withdraw` |
| `scripts/local_cycle.py` | Ciclo completo en local |
| `prompts/` | `speakers`, `chapters`, `article`, `verify`, `derivatives`, `chat` |
| `sample_data/video/` | Episodio ficticio de 7 minutos con tres hablantes: metadatos, salidas de transcripción de las tres nubes y configuración editorial |
| `evals/` | Golden set de citas, hablantes y artículo |
| `infra/terraform/{aws,gcp,azure}` | Agente, `video.tf` (transcripción, tareas, WordPress, rol de editor) y `access.tf` (grupos de Entra ID) |
| `infra/cdk`, `infra/bicep` | Alternativas equivalentes para AWS y Azure |

## Contrato del runtime

- Herramientas en AWS (Strands, `TOOLS`): `process_pending`, `video_status`, `list_videos`, `search_archive`, `monthly_report`
- Herramientas en Google Cloud y Azure (`ADK_TOOLS`): `process_pending`, `video_status`, `list_videos`, `search_archive`, `monthly_report`
- Acciones (`ACTIONS`): `process`, `status`, `report`
- Aprobación en Foundry (`APPROVAL_REQUIRED`): ninguna
- Scripts: `scripts/editor.py` (identidad de quien decide); `scripts/local_cycle.py`; `scripts/make_samples.py`; `scripts/register_hosted_agent.py`

## Datos y convenciones del código

Docstring de `app.py` (o de `service.py` en el caso 1):

```text
Definición del caso 23 para los runtimes.

Flujo por video (estado en video/state/<id>.json):
  recibido -> derechos y autorizaciones verificados -> audio extraído -> transcribiendo -> transcrito
  -> borrador (artículo, citas verificadas, capítulos, fotogramas candidatos, derivados) o revisar (hallazgos)
  -> validacion_invitados (si un invitado citado lo exige) -> APROBADO POR EL EDITOR (scripts/editor.py, su identidad)
  -> publicado como borrador o pendiente en el CMS (el editor, con su credencial)

El agente no aprueba, no publica y no registra respuestas de invitados: esas funciones no están en ACTIONS ni en TOOLS.

Almacenamiento:
  video/config/settings.yaml   guía de estilo, límites del artículo, SEO, canales, costos y presupuesto
  video/config/links.csv       catálogo de enlaces internos permitidos
  video/inbox/<id>.json        metadatos: derechos, participantes y autorizaciones (quote_consent, image_consent, quote_review)
  video/inbox/<archivo>        el video (mp4, mov, mkv o webm)
  video/audio/<id>.flac        audio para transcribir
  video/raw/<proveedor>/       salida del servicio de transcripción
  video/transcripts/<id>.json  transcripción normalizada con diarización
  video/drafts/<id>.json       capítulos, artículo, citas, fotogramas, derivados, hallazgos y versiones
  video/frames/<id>/           fotogramas candidatos (jpg)
  video/guest-review/<id>/     paquetes de validación de citas para invitados
  video/out/<id>/              paquete aprobado: artículo (md y html), YouTube, newsletter y redes
  video/audit/<fecha>/         quién procesó, aprobó, publicó o retiró
```

## Despliegue por nube

| Nube | Runtime | Terraform (`infra/terraform/<nube>`) | Alternativa |
| --- | --- | --- | --- |
| AWS | AgentCore Runtime (`Dockerfile.aws`) | access.tf, main.tf, outputs.tf, variables.tf, video.tf | CDK (`infra/cdk/app.py`) |
| Google Cloud | Agent Engine (`make package-gcp`) | access.tf, main.tf, outputs.tf, variables.tf, video.tf | No aplica |
| Azure | Hosted agent de Foundry (`Dockerfile.azure`) | access.tf, main.tf, outputs.tf, variables.tf, video.tf | Bicep (`infra/bicep/main.bicep`) |

## Seguridad

- Identidad de personas: Entra ID por grupo; modelo completo en [`docs/identidad.md`](../../../docs/identidad.md).
- Controles de infraestructura: [`docs/seguridad-iac.md`](../../../docs/seguridad-iac.md).
- Reglas para cualquier cambio: [`AGENTS.md`](../../../AGENTS.md).

## Estrategia de pruebas

Pruebas unitarias (`cases/23-video-to-blog/tests`, 17 funciones; algunas parametrizadas):

- `test_three_clouds_normalize_to_same_transcript_with_diarization`
- `test_vocabulary_fixes_only_case_and_accents`
- `test_speaker_mapping_requires_literal_evidence`
- `test_quotes_are_literal_attributed_and_authorized`
- `test_quote_may_span_consecutive_segments_of_same_speaker`
- `test_chapters_follow_youtube_rules`
- `test_article_checks_numbers_attribution_links_and_seo`
- `test_process_end_to_end_retries_and_waits_for_guest`
- `test_rights_consent_and_budget_gates`
- `test_unnamed_speaker_cannot_be_quoted`
- `test_editor_functions_are_not_agent_actions_or_tools`
- `test_guest_validation_frames_consent_and_approval_package`
- `test_redo_with_editor_note_creates_new_version`
- `test_publish_to_wordpress_as_pending_with_frames`
- `test_withdraw_consent`
- `test_derivatives_cannot_add_numbers_quotes_or_links`
- `test_archive_search_and_report`

Golden set (`evals/run_eval.py`):

```text
Evaluación del caso 23.

Métricas y umbrales:
  citas        la verificación acepta las citas literales del hablante correcto y rechaza paráfrasis, atribuciones
               falsas, cortes y cifras cambiadas                                                         100 %
  hablantes    la correspondencia etiqueta -> nombre solo se acepta con evidencia literal y del hablante    100 %
  articulo     el artículo pasa todos los controles (fuentes, cifras, atribución, citas, fidelidad) tras
               uno o dos intentos y tiene al menos el mínimo de citas verificadas                         100 %

  python evals/run_eval.py --mode replay
  python evals/run_eval.py --mode live --golden evals/golden_set.jsonl --data-root <carpeta con video/>
Golden set real (fase 1): 10 videos con su transcripción revisada, 40 citas etiquetadas (literal, paráfrasis,
atribución) y la calificación de legibilidad del editor de 1 a 5 (meta: 4 o más), que se registra aparte.
```

<!-- FIN del bloque generado: agregue debajo sus requisitos, decisiones o tareas -->
