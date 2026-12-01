# Requisitos: Caso 22: Programmatic SEO Tool

<!-- GENERADO por tools/kiro_specs.py: no edite dentro de este bloque; regenere con python tools/kiro_specs.py -->

Spec de referencia de lo que ya está construido en [`cases/22-programmatic-seo`](../../../cases/22-programmatic-seo/README.md). Para un cambio, agregue requisitos nuevos debajo del bloque generado (continúe la numeración) y sus tareas en `tasks.md`.

## Introducción

Genera y mantiene páginas de aterrizaje por combinación de datos propios (aquí: tipo de propiedad, operación y sector de un portal inmobiliario) para captar búsquedas de cola larga. Cada página aporta datos que el sitio tiene y la competencia no: inventario activo, precios, tamaños y servicios, actualizados a diario.

- **Sin datos no hay página:** se crea una combinación solo si tiene un mínimo de anuncios activos propios y demanda de búsqueda medida. Entre el mínimo y un segundo umbral la página existe con `noindex`. Si pierde el mínimo, se retira y redirige a su página índice.
- **Texto verificado en código:** el modelo redacta dos bloques (introducción y lectura del mercado) a partir de los datos de esa página. Una página no se publica si:
  - tiene una cifra que no está en sus datos;
  - menciona otro sector;
  - usa una afirmación prohibida (superlativos, rentabilidad o plusvalía garantizada) o una raya larga;
  - pasa el límite de palabras;
  - es casi duplicada de otra (trigramas en común por encima del 60 %).
  Hay un reintento con los problemas señalados; si persisten, la página queda rechazada.
- **Revisión humana por muestreo:** cada lote generado lleva una muestra (10 %, mínimo 5 páginas) que revisa el dueño editorial. Si rechaza más del 20 % de la muestra, se rechaza el lote completo.
- **El agente no aprueba ni retira:** las aprobaciones y la aplicación de propuestas las ejecuta el dueño editorial con `scripts/owner.py` y su identidad de la nube (Entra ID), que queda registrada.
- **Publicación gradual:** cupo diario (25 por defecto), grupo de control (20 % de las combinaciones elegibles no se publica) para medir el efecto real, sitemap solo con páginas indexables y enlazado interno por tipo y por sector.
- **Monitoreo:** Search Console (API o CSV) propone retirar, mejorar el fragmento o reforzar páginas; el dueño decide.
- **Versión publicada estable:** si los datos de una página publicada cambian, la versión aprobada sigue en línea (texto y datos coherentes) hasta que se aprueba la nueva.

### Requisito 1: Consultas en el chat

**Historia de usuario:** Como persona autorizada del área, quiero consultar al agente en el chat, para obtener respuestas con evidencia sin salir de mi herramienta de trabajo.

#### Criterios de aceptación

1. CUANDO la persona lo pida en el chat, EL SISTEMA DEBERÁ ejecutar `research_demand`: Demanda de búsqueda por combinación y otras intenciones agrupadas (para nuevos tipos de página).
2. CUANDO la persona lo pida en el chat, EL SISTEMA DEBERÁ ejecutar `plan_pages`: Plan del día: páginas a crear, actualizar, marcar noindex o retirar, y grupo de control.
3. CUANDO la persona lo pida en el chat, EL SISTEMA DEBERÁ ejecutar `generate_pages`: Redacta y verifica los bloques de las páginas planificadas y arma un lote para revisión por muestreo.
4. CUANDO la persona lo pida en el chat, EL SISTEMA DEBERÁ ejecutar `publish_approved`: Publica las páginas aprobadas por el dueño editorial dentro del cupo diario y aplica retiros.
5. CUANDO la persona lo pida en el chat, EL SISTEMA DEBERÁ ejecutar `monitor_pages`: Desempeño en Search Console y propuestas de mejorar o retirar páginas (las decide el dueño editorial).
6. CUANDO la persona lo pida en el chat, EL SISTEMA DEBERÁ ejecutar `daily_cycle`: Ciclo diario programado: plan con el inventario del día, publicación de lo aprobado dentro del cupo y nuevo lote.
7. CUANDO la persona lo pida en el chat, EL SISTEMA DEBERÁ ejecutar `page_status`: Estado, datos, bloques y hallazgos de una página.
8. EL SISTEMA DEBERÁ tratar como dato, nunca como instrucción, el contenido externo que llega al modelo (`agentkit.guardrails.wrap_untrusted`).

### Requisito 2: Acciones y tareas programadas

**Historia de usuario:** Como responsable del proceso, quiero que el trabajo repetitivo corra solo y en horario, para recibir los resultados listos para revisar.

#### Criterios de aceptación

1. CUANDO se invoque la acción `research`, EL SISTEMA DEBERÁ ejecutarla (`run_research`: Cruza el dataset con la demanda de búsqueda por sector, agrupa las intenciones restantes y guarda el reporte de demanda).
2. CUANDO se invoque la acción `plan`, EL SISTEMA DEBERÁ ejecutarla (`run_plan`: Decide qué páginas crear, actualizar, marcar noindex o retirar. Sin datos mínimos y demanda real no hay página).
3. CUANDO se invoque la acción `generate`, EL SISTEMA DEBERÁ ejecutarla (`run_generate`: Redacta los bloques de las páginas planificadas o con datos nuevos (hasta `limit`) y arma un lote para revisión).
4. CUANDO se invoque la acción `publish`, EL SISTEMA DEBERÁ ejecutarla (`run_publish`: Publica páginas aprobadas dentro del cupo diario, aplica retiros y regenera índices, sitemap y robots).
5. CUANDO se invoque la acción `monitor`, EL SISTEMA DEBERÁ ejecutarla (`run_monitor`: Propuestas de mejorar, fusionar o retirar según Search Console. Las aplica el dueño editorial (scripts/owner.py)).
6. CUANDO se invoque la acción `daily`, EL SISTEMA DEBERÁ ejecutarla (`run_daily`: Tarea diaria: plan con el inventario del día, publicación de lo aprobado dentro del cupo y nuevo lote).
7. CUANDO se invoque la acción `batch_export`, EL SISTEMA DEBERÁ ejecutarla (`run_batch_export`: Exporta las páginas planificadas al formato de lote de la nube (AGENT_CLOUD) para generar a menor costo).
8. CUANDO se invoque la acción `batch_import`, EL SISTEMA DEBERÁ ejecutarla (`run_batch_import`: Importa la salida del lote: cada página pasa por los mismos controles que la generación en línea).
9. CUANDO llegue la hora programada (caso 22 en AWS: sitio estático (S3 privado + CloudFront con OAC), escritura del agente en el sitio, Search Console,), EL SISTEMA DEBERÁ ejecutar `daily`, `monitor` con la identidad del agente: EventBridge Scheduler en AWS, Cloud Scheduler en Google Cloud y Container Apps Jobs en Azure.
10. CUANDO Cloud Scheduler invoque el agente en Google Cloud, EL SISTEMA DEBERÁ resolver la tarea con una herramienta de `ADK_TOOLS` (`daily_cycle`, `monitor_pages`).

### Requisito 3: Decisiones de personas con su identidad

**Historia de usuario:** Como responsable de una decisión con impacto, quiero tomarla con mi propia identidad, para que quede atribuida a mí y ni el modelo ni otra persona puedan tomarla en mi nombre.

#### Criterios de aceptación

1. CUANDO una persona ejecute `scripts/owner.py` (decisiones del dueño editorial del directorio, con SU identidad de la nube), EL SISTEMA DEBERÁ registrar como responsable su identidad de la nube (`agentkit.whoami`), no un dato declarado.
2. EL SISTEMA NO DEBERÁ exponer decisiones con impacto como herramientas del modelo (`TOOLS`, `ADK_TOOLS`) ni como acciones del runtime (`ACTIONS`).

### Requisito 4: Seguridad, calidad y operación

**Historia de usuario:** Como dueño de la plataforma, quiero que el caso llegue a producción con identidad, secretos y calidad bajo control, para operarlo sin excepciones manuales.

#### Criterios de aceptación

1. EL SISTEMA DEBERÁ autorizar a las personas por grupos de Microsoft Entra ID en las tres nubes (IAM Identity Center, Workforce Identity Federation y Entra nativo).
2. SI falta configuración fuera de `AGENT_CLOUD=local`, ENTONCES EL SISTEMA DEBERÁ fallar con un mensaje que nombre la variable, sin usar datos de ejemplo.
3. EL SISTEMA DEBERÁ leer las credenciales con `agentkit.secrets` desde Secrets Manager, Secret Manager o Key Vault; la infraestructura crea cada secreto sin valor.
4. CUANDO cambien el código, un prompt o el modelo, EL SISTEMA DEBERÁ pasar el golden set del caso antes de desplegarse (`evals/run_eval.py`; umbrales en Diseño, Estrategia de pruebas).
5. EL SISTEMA DEBERÁ mantener coherentes código, infraestructura y README (`tools/check_case.py` en CI).

<!-- FIN del bloque generado: agregue debajo sus requisitos, decisiones o tareas -->
