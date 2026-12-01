---
inclusion: always
---

# Producto

Repositorio público que implementa los 25 casos de la guía técnica de agentes de IA de Radha Fernández, de cero a producción en AWS, Google Cloud y Azure. Lo usan arquitectos, desarrolladores y equipos de plataforma que quieren llevar un caso a su organización: lo prueban en local, lo adaptan a sus datos y lo despliegan en su nube.

Qué esperan del código:
- Que cada caso corra sin credenciales (`make test`, `make eval`) y que el README lleve paso a paso hasta producción.
- Que la seguridad venga resuelta: identidad con Entra ID, mínimo privilegio, cifrado, secretos fuera del estado, decisiones con impacto en manos de una persona.
- Que la calidad sea medible: golden set por caso como compuerta de despliegue.

Los 25 casos y su estado: #[[file:cases/README.md]]

Cuando trabaje en un caso, su spec está en `.kiro/specs/<NN-nombre>/` y su README en `cases/<NN-nombre>/README.md`. El spec describe lo que ya está construido; un cambio nuevo agrega requisitos y tareas al spec en vez de reescribirlo.
