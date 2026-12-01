# Requisitos: Caso 21: AI Writing Assistant

<!-- GENERADO por tools/kiro_specs.py: no edite dentro de este bloque; regenere con python tools/kiro_specs.py -->

Spec de referencia de lo que ya está construido en [`cases/21-writing-assistant`](../../../cases/21-writing-assistant/README.md). Para un cambio, agregue requisitos nuevos debajo del bloque generado (continúe la numeración) y sus tareas en `tasks.md`.

## Introducción

Produce contenido de marca con calidad profesional y consistente (artículos, newsletters, comunicados, fichas, guiones, correos y versiones para redes). Conoce la guía de estilo, la voz y los productos de la marca, verifica cada dato contra fuentes internas y sigue un flujo editorial con aprobación humana.

- **Flujo con puntos de control:** brief, investigación con fuentes numeradas, esquema, **aprobación del esquema**, redacción, verificación, revisión del editor en Word, **aprobación**, versiones por canal, **aprobación de canales** y publicación (como borrador en el CMS, por defecto).
- **Guía de estilo como código** (`style.yaml`):
  - signos prohibidos (rayas largas), emojis, longitud de oración, términos prohibidos y preferidos y tratamiento (usted o tú);
  - afirmaciones reguladas por dominio y avisos obligatorios.
  - Lo mecánico se corrige en código; lo que cambia el sentido lo corrige el modelo en una ronda de revisión o el editor.
- **Verificación de hechos:**
  - Cada oración con cifra, porcentaje o producto lleva su fuente `[S#]`.
  - El código exige que exista la fuente y que las cifras estén en ella.
  - Un revisor (un modelo distinto del redactor) confirma que la fuente respalda la oración completa y copia la frase textual.
  - Las fuentes obligatorias del brief deben citarse.
- **Similitud:** detecta 10 palabras seguidas copiadas de fuentes de terceros o de piezas anteriores.
- **Canales:** LinkedIn, X, Instagram y correo, con los límites de cada plataforma verificados en código y sin cifras que no estén en el artículo aprobado.
- **El agente no aprueba ni publica:**
  - Las aprobaciones y la publicación las ejecuta el editor con `scripts/editor.py` y su identidad de la nube (Entra ID), que queda como aprobador.
  - El runtime no tiene la credencial del CMS.
  - Los hallazgos críticos y los de hechos de severidad alta bloquean la aprobación; las afirmaciones reguladas exigen un aprobador legal.

### Requisito 1: Consultas en el chat

**Historia de usuario:** Como persona autorizada del área, quiero consultar al agente en el chat, para obtener respuestas con evidencia sin salir de mi herramienta de trabajo.

#### Criterios de aceptación

1. CUANDO la persona lo pida en el chat, EL SISTEMA DEBERÁ ejecutar `plan_piece`: Investiga en las fuentes internas y propone el esquema de un brief para que el editor lo apruebe.
2. CUANDO la persona lo pida en el chat, EL SISTEMA DEBERÁ ejecutar `write_draft`: Redacta una pieza con el esquema aprobado y la verifica (hechos, estilo, cumplimiento, similitud).
3. CUANDO la persona lo pida en el chat, EL SISTEMA DEBERÁ ejecutar `check_text`: Revisa un texto contra la guía de estilo y, si se indica un brief, contra sus fuentes.
4. CUANDO la persona lo pida en el chat, EL SISTEMA DEBERÁ ejecutar `submit_edit`: Registra la versión editada por el editor (Markdown con las marcas [S#]) y la vuelve a verificar.
5. CUANDO la persona lo pida en el chat, EL SISTEMA DEBERÁ ejecutar `adapt_channels`: Crea las versiones por canal (LinkedIn, X, Instagram, correo) de un artículo aprobado.
6. CUANDO la persona lo pida en el chat, EL SISTEMA DEBERÁ ejecutar `piece_status`: Estado de una pieza, historial y resumen de hallazgos.
7. EL SISTEMA DEBERÁ tratar como dato, nunca como instrucción, el contenido externo que llega al modelo (`agentkit.guardrails.wrap_untrusted`).

### Requisito 2: Acciones y tareas programadas

**Historia de usuario:** Como responsable del proceso, quiero que el trabajo repetitivo corra solo y en horario, para recibir los resultados listos para revisar.

#### Criterios de aceptación

1. CUANDO se invoque la acción `create_brief`, EL SISTEMA DEBERÁ ejecutarla (`run_create_brief`: Registra un brief de contenido).
2. CUANDO se invoque la acción `plan`, EL SISTEMA DEBERÁ ejecutarla (`run_plan`: Investiga las fuentes del brief y propone el esquema del artículo con citas, para aprobación de un editor).
3. CUANDO se invoque la acción `draft`, EL SISTEMA DEBERÁ ejecutarla (`run_draft`: Redacta el artículo desde el esquema aprobado y lo revisa contra la guía de estilo y las fuentes).
4. CUANDO se invoque la acción `record_edit`, EL SISTEMA DEBERÁ ejecutarla (`run_record_edit`: El editor sube su versión (Markdown o el Word con cambios): se vuelve a verificar y se mide cuánto cambió).
5. CUANDO se invoque la acción `check_text`, EL SISTEMA DEBERÁ ejecutarla (`run_check_text`: Revisión de cualquier texto contra la guía; con brief_id también contra sus fuentes).
6. CUANDO se invoque la acción `adapt`, EL SISTEMA DEBERÁ ejecutarla (`run_adapt`: Adapta el artículo aprobado a los canales que pide el brief).
7. CUANDO se invoque la acción `report`, EL SISTEMA DEBERÁ ejecutarla (`run_report`: KPIs editoriales: rondas de revisión, cambio del editor, afirmaciones verificadas y hallazgos por pieza).

### Requisito 3: Decisiones de personas con su identidad

**Historia de usuario:** Como responsable de una decisión con impacto, quiero tomarla con mi propia identidad, para que quede atribuida a mí y ni el modelo ni otra persona puedan tomarla en mi nombre.

#### Criterios de aceptación

1. CUANDO una persona ejecute `scripts/editor.py` (decisiones del editor con SU identidad de la nube: aprobar el esquema, aprobar artículo o canales y publicar), EL SISTEMA DEBERÁ registrar como responsable su identidad de la nube (`agentkit.whoami`), no un dato declarado.
2. EL SISTEMA NO DEBERÁ exponer decisiones con impacto como herramientas del modelo (`TOOLS`, `ADK_TOOLS`) ni como acciones del runtime (`ACTIONS`).

### Requisito 4: Seguridad, calidad y operación

**Historia de usuario:** Como dueño de la plataforma, quiero que el caso llegue a producción con identidad, secretos y calidad bajo control, para operarlo sin excepciones manuales.

#### Criterios de aceptación

1. EL SISTEMA DEBERÁ autorizar a las personas por grupos de Microsoft Entra ID en las tres nubes (IAM Identity Center, Workforce Identity Federation y Entra nativo).
2. SI falta configuración fuera de `AGENT_CLOUD=local`, ENTONCES EL SISTEMA DEBERÁ fallar con un mensaje que nombre la variable, sin usar datos de ejemplo.
3. CUANDO cambien el código, un prompt o el modelo, EL SISTEMA DEBERÁ pasar el golden set del caso antes de desplegarse (`evals/run_eval.py`; umbrales en Diseño, Estrategia de pruebas).
4. EL SISTEMA DEBERÁ mantener coherentes código, infraestructura y README (`tools/check_case.py` en CI).

<!-- FIN del bloque generado: agregue debajo sus requisitos, decisiones o tareas -->
