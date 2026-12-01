# Tareas: Caso 7: AI Staffing Assistant

<!-- GENERADO por tools/kiro_specs.py: no edite dentro de este bloque; regenere con python tools/kiro_specs.py -->

## Implementado

- [x] 1. Modelo CP-SAT, elegibilidad, explicación de brechas y verificador independiente (`src/staffing_agent/optimizer.py`)
- [x] 2. Lectura de personal, disponibilidad, demanda y reglas desde el almacenamiento (`src/staffing_agent/data.py`)
- [x] 3. Acciones `plan_week`, `absence`, `request`; herramientas del chat; notificaciones; decisión del supervisor (fuera del agente) (`src/staffing_agent/app.py`)
- [x] 4. Pendientes, detalle y decisión del supervisor (aprobar o rechazar el horario) con su identidad (`scripts/supervisor.py`)
- [x] 5. Permiso del supervisor: leer horarios y escribir solo la decisión, el horario aprobado y sus notificaciones (`infra/terraform/*/supervisor.tf`)
- [x] 6. Excel: cuadrícula persona x día, asignaciones con totales, brechas y controles (`src/staffing_agent/render.py`)
- [x] 7. `parse_request` (solicitud a datos) y `chat` (`prompts/`)
- [x] 8. 14 colaboradores, 3 sedes, 51 turnos de una semana, reglas de referencia (`sample_data/`)
- [x] 9. Planificación automática cada jueves para la semana siguiente (`infra/terraform/*/jobs.tf`)
- [x] 10. Infraestructura en Terraform para AWS, Google Cloud y Azure, CDK y Bicep, con permisos por grupo de Entra ID
- [x] 11. Pruebas unitarias, golden set y controles de coherencia en CI

## Adaptación a su organización

Estas tareas preparan cambios en el repositorio. Desplegar, cargar secretos y correr `make eval-live` lo hace una persona siguiendo el README.

- [ ] 1. Reemplazar los datos de ejemplo por el formato de sus fuentes
  - Ajuste `sample_data/` y los adaptadores de `src/staffing_agent/` sin quitar las validaciones; actualice las pruebas que dependan del formato.

- [ ] 2. Revisar los prompts con su terminología y políticas
  - Edite `prompts/*.md`; conserve las reglas sobre contenido no confiable, citas y lo que el modelo no decide.

- [ ] 3. Construir el golden set real
  - Parta de `evals/golden_set.sample.jsonl` y cree `evals/golden_set.jsonl` con casos revisados por el área; si contiene datos reales o personales, no lo suba al repositorio.

- [ ] 4. Preparar las variables de su nube
  - Copie `infra/terraform/<nube>/terraform.tfvars.example` a `terraform.tfvars` y complete ambiente, región, modelo y grupos de Entra ID.

- [ ] 5. Validar antes de entregar
  - Corra `make test`, `python evals/run_eval.py`, `python ../../tools/check_case.py .` y `ruff check .`; si tocó infraestructura, `terraform validate`, checkov, `make cdk-synth` y `make bicep-build`.

<!-- FIN del bloque generado: agregue debajo sus requisitos, decisiones o tareas -->
