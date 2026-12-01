# Requisitos: Caso 6: Spreadsheet AI Assistant

<!-- GENERADO por tools/kiro_specs.py: no edite dentro de este bloque; regenere con python tools/kiro_specs.py -->

Spec de referencia de lo que ya está construido en [`cases/06-spreadsheet-assistant`](../../../cases/06-spreadsheet-assistant/README.md). Para un cambio, agregue requisitos nuevos debajo del bloque generado (continúe la numeración) y sus tareas en `tasks.md`.

## Introducción

Asistente de hojas de cálculo para equipos de finanzas, contraloría, FP&A, operaciones y ventas. Responde preguntas sobre libros de Excel y CSV, limpia datos, construye tablas resumen y gráficos, y escribe fórmulas.

Principio de diseño: **el modelo nunca calcula ni ejecuta código**.
- Recibe solo el **perfil** del libro (hojas, columnas, tipos, nulos, muestras con datos personales enmascarados y problemas de calidad), no los datos completos.
- Propone un **plan** en un lenguaje restringido (load, clean, filter, compute, join, group, pivot, sort, select, dedupe, limit) con expresiones de un subconjunto de Python validado nodo por nodo: sin atributos, sin importaciones, sin funciones fuera de la lista blanca.
- El código ejecuta el plan con pandas. Si falla, el error vuelve al modelo una vez para que lo corrija.
- La respuesta se redacta con la tabla de resultado y **cada cifra debe existir en esa tabla**; si no, se marca como no verificada.
- La salida es una **copia** del libro con la hoja de resultado, el gráfico y una hoja "Pasos" con la pregunta, los supuestos y cada operación ejecutada (auditable). El original nunca se modifica.
- Las fórmulas se validan con el tokenizador de Excel: sintaxis, hojas y columnas existentes, sin libros externos ni funciones de riesgo (WEBSERVICE, HYPERLINK, INFO, CELL, RTD).

### Requisito 1: Consultas en el chat

**Historia de usuario:** Como persona autorizada del área, quiero consultar al agente en el chat, para obtener respuestas con evidencia sin salir de mi herramienta de trabajo.

#### Criterios de aceptación

1. CUANDO la persona lo pida en el chat, EL SISTEMA DEBERÁ ejecutar `list_workbooks`: Libros disponibles en workbooks/inbox/.
2. CUANDO la persona lo pida en el chat, EL SISTEMA DEBERÁ ejecutar `open_workbook`: Abre un libro y devuelve su perfil (hojas, columnas, tipos, nulos, problemas de calidad). No devuelve todos los datos.
3. CUANDO la persona lo pida en el chat, EL SISTEMA DEBERÁ ejecutar `ask_data`: Responde una pregunta sobre el libro con un plan verificable; genera una hoja de resultado y, si aplica, un gráfico.
4. CUANDO la persona lo pida en el chat, EL SISTEMA DEBERÁ ejecutar `write_formula`: Escribe una fórmula de Excel validada en una copia del libro.
5. EL SISTEMA DEBERÁ tratar como dato, nunca como instrucción, el contenido externo que llega al modelo (`agentkit.guardrails.wrap_untrusted`).

### Requisito 2: Acciones y tareas programadas

**Historia de usuario:** Como responsable del proceso, quiero que el trabajo repetitivo corra solo y en horario, para recibir los resultados listos para revisar.

#### Criterios de aceptación

1. CUANDO se invoque la acción `profile`, EL SISTEMA DEBERÁ ejecutarla (`run_profile`: Perfila las hojas del libro (tipos, nulos, rangos) sin enviar datos completos al modelo).
2. CUANDO se invoque la acción `analyze`, EL SISTEMA DEBERÁ ejecutarla (`run_analyze`: Responde una pregunta sobre el libro: el modelo planifica, el código calcula y la respuesta se verifica contra el resultado).
3. CUANDO se invoque la acción `formula`, EL SISTEMA DEBERÁ ejecutarla (`run_formula`: Propone y valida una fórmula de Excel para la hoja indicada; si pasa la validación, entrega el libro con la fórmula).

### Requisito 3: Seguridad, calidad y operación

**Historia de usuario:** Como dueño de la plataforma, quiero que el caso llegue a producción con identidad, secretos y calidad bajo control, para operarlo sin excepciones manuales.

#### Criterios de aceptación

1. EL SISTEMA DEBERÁ autorizar a las personas por grupos de Microsoft Entra ID en las tres nubes (IAM Identity Center, Workforce Identity Federation y Entra nativo).
2. SI falta configuración fuera de `AGENT_CLOUD=local`, ENTONCES EL SISTEMA DEBERÁ fallar con un mensaje que nombre la variable, sin usar datos de ejemplo.
3. CUANDO cambien el código, un prompt o el modelo, EL SISTEMA DEBERÁ pasar el golden set del caso antes de desplegarse (`evals/run_eval.py`; umbrales en Diseño, Estrategia de pruebas).
4. EL SISTEMA DEBERÁ mantener coherentes código, infraestructura y README (`tools/check_case.py` en CI).

<!-- FIN del bloque generado: agregue debajo sus requisitos, decisiones o tareas -->
