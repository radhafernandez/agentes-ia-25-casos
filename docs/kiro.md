# Desarrollar los casos con Kiro

Kiro es el entorno de desarrollo con agente de AWS (IDE, CLI y web). Trabaja con specs (requisitos, diseño y tareas), steering (reglas que el agente lee siempre) y hooks (automatizaciones ante eventos). Este repositorio trae los tres listos, para que el agente conozca las reglas del proyecto antes de proponer un cambio.

Vigente a diciembre de 2026. Kiro cambia rápido: si un nombre de menú o de evento no coincide, la referencia es su documentación (kiro.dev/docs). Los hooks y la regeneración de specs (`tools/kiro_specs.py`) se verifican en este repositorio; los prompts son guías y conviene revisarlos con cada versión de Kiro.

Nota de transparencia: la autora trabaja con la práctica de AWS de un proveedor de servicios en la nube. El repositorio no depende de Kiro: los 25 casos se prueban y despliegan igual sin él, y las reglas viven en `AGENTS.md`, que también leen otros asistentes de desarrollo.

## Qué trae el repositorio

| Ruta | Para qué sirve | Cuándo lo usa Kiro |
| --- | --- | --- |
| `AGENTS.md` | Reglas que no se negocian: decisiones con identidad, Entra ID, secretos, contenido no confiable, falla cerrada, paridad de nubes, nada de despliegues desde el asistente | Siempre |
| `.kiro/steering/product.md`, `tech.md`, `structure.md` | Para quién es el repositorio, la tecnología, los comandos y dónde va cada cosa | Siempre |
| `.kiro/steering/infraestructura.md` | Reglas de Terraform, CDK, Bicep, imágenes y dependencias | Al trabajar en `infra/`, `*.tf`, `*.bicep`, Dockerfile o requirements |
| `.kiro/steering/salud.md` | Reglas de los casos 15 a 18 (datos de salud, firma clínica, FHIR) | Al trabajar en esos casos |
| `.kiro/steering/documentacion.md` | Estilo y exactitud de los README | Al editar Markdown |
| `.kiro/specs/<NN-nombre>/` | Spec de referencia de cada caso: requisitos en EARS, diseño y tareas | Al abrir el spec o pedir cambios sobre el caso |
| `.kiro/hooks/validar-al-terminar.json` | Corre `tools/kiro_check.py` al terminar cada turno: pytest, golden set simulado, `check_case.py`, ruff y specs, solo en los casos cambiados | Evento Stop |
| `.kiro/hooks/proteger-despliegue.json` | `tools/kiro_guard.py` niega `terraform apply` o `destroy`, `cdk deploy`, despliegues y secretos en la CLI de cada nube, `make eval-live` y `git push --force` | Antes de pedir permiso para un comando de shell |
| `.kiro/hooks/actualizar-spec.json` | Recuerda actualizar README y spec cuando el agente guarda código de un caso | Al guardar un archivo del caso |

Los specs tienen un bloque generado desde el código (herramientas, acciones, tareas programadas, scripts de decisión, pruebas y umbrales del golden set). Lo que el equipo escribe debajo del bloque se conserva al regenerar con `python tools/kiro_specs.py`, y el CI falla si el bloque no coincide con el código (`--check`).

## Preparación (una vez)

```bash
git clone https://github.com/radhafernandez/agentes-ia-25-casos && cd agentes-ia-25-casos
python -m venv .venv && source .venv/bin/activate        # los hooks usan el python del entorno activo
pip install -e "platform/agentkit[dev]" ruff
pip install -e cases/07-staffing-assistant               # el caso con el que va a trabajar
```

1. Abra la carpeta raíz del repositorio en Kiro (no la del caso), para que lea `AGENTS.md`, el steering y los hooks.
2. En el panel de Kiro, revise que aparezcan los steering y los hooks, y que los specs de los 25 casos estén listados.
3. Primer prompt de verificación: "Lee AGENTS.md y el spec de 07-staffing-assistant y dime qué reglas aplican si agrego una herramienta nueva." La respuesta debe mencionar `ADK_TOOLS`, la paridad de nubes y que las decisiones con impacto no van en herramientas ni acciones.

Kiro solo lee esta configuración: no cambia cómo se construyen las imágenes, cómo corre el CI ni cómo se despliega. Las imágenes copian `src/` y `prompts/`, no `.kiro/`.

## Flujo recomendado

1. **Entender.** Pida un recorrido del caso con su spec y su README antes de tocar código.
2. **Especificar.** Para un cambio con comportamiento nuevo, cree un spec de tipo Feature (Requirements-First) o agregue requisitos debajo del bloque generado del spec del caso. Para un defecto, use un spec de tipo Bugfix con el comportamiento actual, el esperado y lo que no debe cambiar.
3. **Implementar por tareas.** Ejecute las tareas de una en una al principio; revise el diff de cada una. El hook de validación corre al terminar cada turno.
4. **Cerrar.** Pida que actualice README, `docs/` si aplica y el spec, y que regenere el bloque con `python tools/kiro_specs.py`.
5. **Desplegar.** Lo hace una persona siguiendo el README del caso. El asistente puede preparar `terraform.tfvars` y explicar cada comando, pero el hook niega ejecutarlos.

## Prompts que sirven en cualquier caso

Reemplace `<caso>` por la carpeta, por ejemplo `09-infosec-agent`.

| Objetivo | Prompt |
| --- | --- |
| Entender | "Explícame el caso <caso> a partir de su spec y su README: qué herramientas ve el modelo, qué acciones corren programadas, qué decide una persona y con qué identidad, y qué pruebas lo cubren. No cambies archivos." |
| Adaptar datos | "Quiero usar el caso <caso> con mis datos. Este es el formato de mi fuente: <columnas o ejemplo sin datos reales>. Propón los cambios en el adaptador y en sample_data como un spec Feature, conservando las validaciones y el envoltorio de contenido no confiable." |
| Golden set | "Ayúdame a armar evals/golden_set.jsonl del caso <caso> con el formato de golden_set.sample.jsonl. Te doy <n> ejemplos revisados por el área; no inventes valores esperados: si falta uno, pregúntame." |
| Nueva herramienta | "Agrega al caso <caso> una herramienta que <qué hace>. Sigue el contrato de AGENTS.md: función con docstring, en TOOLS y ADK_TOOLS, pruebas, README y spec. Si la herramienta toca datos externos, envuelve el contenido con wrap_untrusted." |
| Nuevo lote programado | "Agrega al caso <caso> un lote que <qué hace> cada <frecuencia>. Debe quedar como run_<lote> en ACTIONS, como herramienta con nombre propio en ADK_TOOLS y como tarea en jobs.tf de las tres nubes, con CDK y Bicep si aplica." |
| Nuevo rol de persona | "El caso <caso> necesita que <rol> apruebe <decisión>. Implementa el patrón de docs/identidad.md: scripts/<rol>.py con agentkit.whoami, <rol>.tf en las tres nubes, CDK y Bicep, fila en Acceso de usuarios del README y prueba de que la función no está en TOOLS, ADK_TOOLS ni ACTIONS." |
| Preparar despliegue | "Prepárame el despliegue del caso <caso> en <AWS, Google Cloud o Azure>: completa terraform.tfvars desde el ejemplo con estos valores <región, modelo, grupos de Entra ID> y dame los comandos del README en orden, explicando qué crea cada uno. No los ejecutes." |
| Diagnosticar | "En <nube>, el caso <caso> devuelve <error o síntoma>. Revisa el runbook del README y el código; propón la causa más probable, cómo confirmarla en la consola y la corrección como spec Bugfix." |
| Revisar seguridad | "Revisa mi cambio en <caso> contra AGENTS.md y docs/seguridad-iac.md: identidad, secretos, contenido no confiable, falla cerrada, mínimo privilegio y paridad de nubes. Lista lo que no cumple con archivo y línea." |

## Prompts por caso

Cada caso tiene dos prompts de partida: uno para adaptarlo a su organización y otro para extenderlo. Todos asumen que Kiro ya leyó `AGENTS.md` y el spec del caso.

### 1. Investment Memo Generator (`01-investment-memo`)
- Adaptar: "Cambia la plantilla del memo de 01-investment-memo a las secciones que usa nuestro comité (<lista>). Mantén las citas por documento y página y el verificador; actualiza el golden set de ejemplo y las pruebas."
- Extender: "Conecta market_data de 01-investment-memo al servidor MCP de nuestro proveedor (<URL>), leyendo el token con MARKET_MCP_TOKEN_SECRET_ID como indica el README. No pongas el token en ningún archivo."

### 2. Buy vs. Sell Side Agent (`02-buy-sell-agent`)
- Adaptar: "Carga nuestro universo de cobertura en coverage/universe.csv de 02-buy-sell-agent con este formato <ticker, emisor, perfil, fuente> y verifica que check_restricted bloquee los emisores de la lista restringida."
- Extender: "Agrega a 02-buy-sell-agent la comparación contra el consenso del trimestre anterior además del actual, con las cifras calculadas en código y citadas al comunicado."

### 3. Due Diligence Assistant (`03-due-diligence`)
- Adaptar: "Ajusta playbook.yaml de 03-due-diligence a nuestras reglas de materialidad (<umbrales>) y agrega una prueba por regla nueva."
- Extender: "Agrega a 03-due-diligence una fuente KYC de nuestro proveedor (<API>) detrás de la misma interfaz de kyc_screen, con el secreto en el gestor de cada nube y respuesta envuelta como no confiable."

### 4. 10-Q/10-K Documents Extraction (`04-filings-extraction`)
- Adaptar: "Cambia el universo de cobertura de 04-filings-extraction a estos emisores <lista> y explica qué hace process_coverage en cada nube cuando se programa."
- Extender: "Agrega a 04-filings-extraction la extracción de la sección de liquidez (MD&A) con citas por párrafo y el mismo verificador de cifras."

### 5. Competitive Analysis Assistant (`05-competitive-analysis`)
- Adaptar: "Reemplaza los competidores de ejemplo de 05-competitive-analysis por los nuestros <lista con URL de precios y productos> y nuestro posicionamiento en config/positioning.md."
- Extender: "Agrega a 05-competitive-analysis una alerta cuando un competidor cambia una tasa o un precio más de <x> %, calculada en código, sin depender del resumen semanal."

### 6. Spreadsheet AI Assistant (`06-spreadsheet-assistant`)
- Adaptar: "Agrega a 06-spreadsheet-assistant los tipos de libro que usamos en contraloría (<ejemplo de encabezados sin datos reales>) y pruebas de que las celdas se tratan como contenido no confiable."
- Extender: "Agrega a 06-spreadsheet-assistant la conciliación de dos hojas por una clave, hecha en código, con la explicación del modelo y el libro de resultado."

### 7. AI Staffing Assistant (`07-staffing-assistant`)
- Adaptar: "Cambia las reglas laborales de 07-staffing-assistant (staffing/rules.yaml) a las de <país> (horas semanales, descanso entre turnos, días seguidos) y agrega pruebas del verificador para cada regla."
- Extender: "Diseña el envío de notificaciones de 07-staffing-assistant (Fase 3) por <correo, SMS o WhatsApp Business>: debe leer solo notificaciones_aprobadas.json, verificar que aprobado.json coincide con el horario vigente y guardar el resultado de cada envío. Hazlo como spec Feature, con la credencial del proveedor en el gestor de secretos de cada nube."

### 8. Staff Training Assistant (`08-training-assistant`)
- Adaptar: "Construye en 08-training-assistant el curso de nuestro procedimiento <nombre> desde training/sources y explícame qué revisa el dueño del contenido antes de publicar con scripts/owner.py."
- Extender: "Diseña la integración del LMS de 08-training-assistant: un servicio que autentica al colaborador con Entra ID y llama start_quiz y submit_answers con su oid. Hazlo como spec Feature; no des permiso de invocar a los colaboradores."

### 9. Infosec Agent (`09-infosec-agent`)
- Adaptar: "Conecta 09-infosec-agent a nuestras alertas de <GuardDuty, Security Command Center, Defender for Cloud o FortiGate> con el adaptador de normalize.py y actualiza el inventario de activos de ejemplo al formato del nuestro."
- Extender: "Diseña la Fase 3 de 09-infosec-agent: un playbook de SOAR que se dispara solo con aprobacion.json en approved, ejecuta las acciones listadas y registra el resultado. El agente no recibe permisos de contención."

### 10. AI Slackbot (`10-ai-slackbot`)
- Adaptar: "Configura las fuentes de conocimiento de 10-ai-slackbot para nuestros canales <lista> y verifica que el bot responda solo con lo que el usuario puede ver."
- Extender: "Agrega a 10-ai-slackbot un comando para resumir un hilo largo con citas a los mensajes, respetando los permisos del canal y envolviendo los mensajes como no confiables."

### 11. Customer Support Chatbot (`11-support-chatbot`)
- Adaptar: "Reemplaza el centro de ayuda de ejemplo de 11-support-chatbot por nuestros artículos (<formato>) y ajusta las reglas de traspaso a humano a nuestros horarios."
- Extender: "Agrega a 11-support-chatbot la consulta del estado de un pedido contra nuestra API, con la sesión firmada del cliente y sin exponer pedidos de otros clientes. Incluye pruebas de acceso cruzado."

### 12. RFP Response Assistant (`12-rfp-response`)
- Adaptar: "Carga en 12-rfp-response nuestra biblioteca de respuestas aprobadas (<formato>) y explica cómo marca las respuestas sin evidencia."
- Extender: "Agrega a 12-rfp-response la detección de requisitos obligatorios que no cumplimos, con la cita al pliego y una lista para el gerente de la propuesta."

### 13. Tender Document Analysis (`13-tender-analysis`)
- Adaptar: "Ajusta tenders/config.yaml de 13-tender-analysis a la ley de compras de <país> (criterios, ponderaciones y causales de descalificación) con pruebas por criterio."
- Extender: "Agrega a 13-tender-analysis la verificación de vigencia de documentos legales de cada oferente (fechas calculadas en código) en el cuadro comparativo."

### 14. Database Assistant for PostgreSQL (`14-database-assistant`)
- Adaptar: "Describe nuestro modelo de datos en la capa semántica de 14-database-assistant (<tablas y métricas>) y agrega preguntas de ejemplo al golden set con sus resultados esperados."
- Extender: "Agrega a 14-database-assistant una vista de solo lectura para el equipo de finanzas con enmascaramiento de columnas personales. Muestra cómo el guard de SQL sigue rechazando escrituras."

### 15. Patient Reports (`15-patient-reports`)
- Adaptar: "Agrega a 15-patient-reports el tipo de reporte <nombre> definido por nuestro comité clínico en rules.yaml, con sus secciones obligatorias y pruebas del verificador. Usa solo datos sintéticos."
- Extender: "Diseña la integración SMART on FHIR de 15-patient-reports para que el médico revise y firme desde la HCE con su identidad, sin mover la firma a herramientas ni acciones del agente."

### 16. Call Center QA Agent (`16-call-center-qa`)
- Adaptar: "Reemplaza la ficha de calidad de ejemplo de 16-call-center-qa por la nuestra (<criterios y pesos>) y corre la calibración contra las evaluaciones humanas de ejemplo."
- Extender: "Agrega a 16-call-center-qa la detección de promesas de pago o compromisos del agente, con la cita al minuto de la transcripción."

### 17. SOAP Notes Generator (`17-soap-notes`)
- Adaptar: "Ajusta las secciones de la nota de 17-soap-notes a la especialidad <nombre> y agrega errores sembrados de ejemplo para esa especialidad. Usa solo audio y texto ficticios."
- Extender: "Agrega a 17-soap-notes la sugerencia de códigos CIE-10 como borrador para el médico, con la frase de la transcripción que la justifica y sin enviarlos a la HCE antes de la firma."

### 18. Protocol Summarizer (`18-protocol-summarizer`)
- Adaptar: "Procesa en 18-protocol-summarizer el protocolo de nuestro estudio (<id>) desde protocols/<id> y explícame qué revisa el coordinador en el resumen de cambios."
- Extender: "Mueve en 18-protocol-summarizer la aprobación del comité de ética (prescreen_approved) a una decisión con identidad: scripts/coordinador.py con agentkit.whoami y rol por nube."

### 19. Contract Redlining (`19-contract-redlining`)
- Adaptar: "Escribe el playbook de 19-contract-redlining para nuestros acuerdos de confidencialidad (<posiciones estándar y de respaldo>) y agrega contratos de ejemplo que lo ejerciten."
- Extender: "Agrega a 19-contract-redlining un nuevo tipo de contrato (<tipo>) con su playbook; si falta el playbook, el caso debe seguir escalando al abogado."

### 20. Lead Scoring Agent (`20-lead-scoring`)
- Adaptar: "Conecta 20-lead-scoring a nuestro CRM (<proveedor>) con el secreto en el gestor de cada nube y mapea nuestros campos al esquema del caso."
- Extender: "Agrega a 20-lead-scoring una variable nueva (<señal>) al modelo, con su efecto en la compuerta (AUC, lift y calibración) y la explicación por lead."

### 21. AI Writing Assistant (`21-writing-assistant`)
- Adaptar: "Reemplaza la guía de estilo de ejemplo de 21-writing-assistant (writing/brand/style.yaml) por la nuestra (<voz, términos prohibidos, productos>) y agrega pruebas del revisor de estilo."
- Extender: "Agrega a 21-writing-assistant el canal <LinkedIn, newsletter u otro> con su formato y límites, adaptado solo desde el artículo aprobado por el editor."

### 22. Programmatic SEO Tool (`22-programmatic-seo`)
- Adaptar: "Cambia el dataset de 22-programmatic-seo a nuestro catálogo (<dimensiones>) y define los datos mínimos que debe tener una página para publicarse."
- Extender: "Agrega a 22-programmatic-seo un reporte de páginas que perdieron tráfico en 90 días con la recomendación de mejorar, consolidar o retirar, calculada en código."

### 23. Video to Blog Post Generator (`23-video-to-blog`)
- Adaptar: "Configura 23-video-to-blog para nuestro canal: video/config/settings.yaml con nuestro tono, idioma y destino de publicación, y un video de ejemplo con derechos propios."
- Extender: "Agrega a 23-video-to-blog la generación de un hilo para redes desde el artículo aprobado, con cada cita y su minuto verificados contra la transcripción."

### 24. Salesforce Assistant (`24-salesforce-assistant`)
- Adaptar: "Agrega a la lista de consultas permitidas de 24-salesforce-assistant las de nuestro proceso comercial (<objetos y campos>) y explica cómo se confirma cada escritura."
- Extender: "Agrega a 24-salesforce-assistant la propuesta de próximos pasos para oportunidades estancadas, con evidencia literal de la última actividad y confirmación del vendedor antes de escribir."

### 25. AI Sales Assistant for Snowflake (`25-snowflake-sales`)
- Adaptar: "Ajusta el modelo semántico de 25-snowflake-sales (snowflake/semantica/ventas.yaml) a nuestras tablas y agrega consultas verificadas para las 5 preguntas más frecuentes de gerencia."
- Extender: "Agrega a 25-snowflake-sales un resumen mensual por territorio con cifras calculadas en SQL y el modelo solo redactando, como el semanal, con su tarea programada en las tres nubes."

## Límites y buenas prácticas

- No pegue datos reales de clientes, pacientes o empleados en el chat ni en los specs. Use `sample_data/` o ejemplos con la forma de sus datos.
- El hook de protección niega comandos, pero no reemplaza permisos: use credenciales de desarrollo en la máquina donde corre Kiro, nunca las de producción. El hook de permisos solo se activa cuando Kiro va a pedir aprobación; no autorice de forma permanente comandos de despliegue en la configuración de Kiro.
- Revise cada diff. Las reglas de `AGENTS.md` y los controles de CI (`check_case.py`, `kiro_specs.py --check`, checkov, golden set) son la red de seguridad, no un reemplazo de la revisión.
- Si trabaja con otro asistente, `AGENTS.md` tiene las mismas reglas; los specs de `.kiro/specs/` son Markdown y se pueden leer como documentación del caso.
