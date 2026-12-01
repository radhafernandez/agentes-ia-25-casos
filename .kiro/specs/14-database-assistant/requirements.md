# Requisitos: Caso 14: Database Assistant for PostgreSQL

<!-- GENERADO por tools/kiro_specs.py: no edite dentro de este bloque; regenere con python tools/kiro_specs.py -->

Spec de referencia de lo que ya está construido en [`cases/14-database-assistant`](../../../cases/14-database-assistant/README.md). Para un cambio, agregue requisitos nuevos debajo del bloque generado (continúe la numeración) y sus tareas en `tasks.md`.

## Introducción

Asistente de datos para equipos de negocio y de base de datos sobre PostgreSQL (Aurora, Cloud SQL, Azure Database for PostgreSQL o servidores propios):

- **Preguntas de negocio en lenguaje natural**: el modelo propone una consulta con el catálogo de la base y una capa semántica (métricas, glosario, ejemplos validados). El modelo nunca ve las columnas con datos personales.
- **El código decide qué se ejecuta** (sqlglot): una sola sentencia de lectura; sin INSERT, UPDATE, DELETE, DDL, COPY, SELECT INTO ni FOR UPDATE; sin funciones peligrosas (`pg_sleep`, `pg_read_file`, `dblink`, `set_config`...); solo tablas permitidas; sin columnas personales ni `SELECT *` sobre tablas que las tengan; LIMIT obligatorio. Si el costo estimado por EXPLAIN supera el máximo, no se ejecuta.
- **La base lo vuelve a impedir**: rol de solo lectura con privilegios por columna, `default_transaction_read_only`, `statement_timeout` y transacción READ ONLY en cada consulta. Autenticación sin contraseñas en las tres nubes (IAM en AWS y GCP, Microsoft Entra en Azure).
- **Respuesta con cifras verificadas**: toda cifra de la respuesta debe estar en el resultado; si no, se reemplaza por un resumen automático. Las filas se tratan como dato no confiable y se alerta si contienen instrucciones dirigidas a IA. Cada pregunta queda en una bitácora (usuario, SQL, filas, estado).
- **Revisión de rendimiento para el DBA**: consultas más costosas de `pg_stat_statements` con plan genérico (`EXPLAIN (GENERIC_PLAN)`), reglas de Seq Scan con filtro sin índice y de claves foráneas sin índice. Genera `migracion.sql` con `CREATE INDEX CONCURRENTLY` que nunca se ejecuta sola: la aprueba el DBA. Corre cada semana.

### Requisito 1: Consultas en el chat

**Historia de usuario:** Como persona autorizada del área, quiero consultar al agente en el chat, para obtener respuestas con evidencia sin salir de mi herramienta de trabajo.

#### Criterios de aceptación

1. CUANDO la persona lo pida en el chat, EL SISTEMA DEBERÁ ejecutar `ask_database`: Responde una pregunta de negocio consultando la base en solo lectura. Devuelve SQL, muestra de filas y respuesta.
2. CUANDO la persona lo pida en el chat, EL SISTEMA DEBERÁ ejecutar `describe_table`: Columnas (sin datos personales), claves y descripción de una tabla permitida.
3. CUANDO la persona lo pida en el chat, EL SISTEMA DEBERÁ ejecutar `explain_query`: Explica el plan de ejecución de una consulta SELECT y sugiere índices (no ejecuta la consulta ni crea índices).
4. CUANDO la persona lo pida en el chat, EL SISTEMA DEBERÁ ejecutar `review_performance`: Analiza las consultas más costosas (pg_stat_statements) y las FK sin índice; genera migración para aprobación del DBA.
5. EL SISTEMA DEBERÁ tratar como dato, nunca como instrucción, el contenido externo que llega al modelo (`agentkit.guardrails.wrap_untrusted`).

### Requisito 2: Acciones y tareas programadas

**Historia de usuario:** Como responsable del proceso, quiero que el trabajo repetitivo corra solo y en horario, para recibir los resultados listos para revisar.

#### Criterios de aceptación

1. CUANDO se invoque la acción `ask`, EL SISTEMA DEBERÁ ejecutarla (`run_ask`: Responde una pregunta en lenguaje natural con SQL de solo lectura validado por código y entrega el resultado en Excel).
2. CUANDO se invoque la acción `refresh_catalog`, EL SISTEMA DEBERÁ ejecutarla (`run_refresh_catalog`: Actualiza el catálogo de tablas y columnas de la base y marca las columnas con datos personales).
3. CUANDO se invoque la acción `performance_review`, EL SISTEMA DEBERÁ ejecutarla (`run_performance_review`: Consultas más costosas de pg_stat_statements con plan genérico + reglas de catálogo. No ejecuta cambios).
4. CUANDO llegue la hora programada (revisión semanal de rendimiento (lunes 05:00 UTC): consultas costosas, FK sin índice y migración para aprobación del DBA), EL SISTEMA DEBERÁ ejecutar `performance_review` con la identidad del agente: EventBridge Scheduler en AWS, Cloud Scheduler en Google Cloud y Container Apps Jobs en Azure.
5. CUANDO Cloud Scheduler invoque el agente en Google Cloud, EL SISTEMA DEBERÁ resolver la tarea con una herramienta de `ADK_TOOLS` (`review_performance`).

### Requisito 3: Seguridad, calidad y operación

**Historia de usuario:** Como dueño de la plataforma, quiero que el caso llegue a producción con identidad, secretos y calidad bajo control, para operarlo sin excepciones manuales.

#### Criterios de aceptación

1. EL SISTEMA DEBERÁ autorizar a las personas por grupos de Microsoft Entra ID en las tres nubes (IAM Identity Center, Workforce Identity Federation y Entra nativo).
2. SI falta configuración fuera de `AGENT_CLOUD=local`, ENTONCES EL SISTEMA DEBERÁ fallar con un mensaje que nombre la variable, sin usar datos de ejemplo.
3. CUANDO cambien el código, un prompt o el modelo, EL SISTEMA DEBERÁ pasar el golden set del caso antes de desplegarse (`evals/run_eval.py`; umbrales en Diseño, Estrategia de pruebas).
4. EL SISTEMA DEBERÁ mantener coherentes código, infraestructura y README (`tools/check_case.py` en CI).

<!-- FIN del bloque generado: agregue debajo sus requisitos, decisiones o tareas -->
