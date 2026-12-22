# Instrucciones para asistentes de desarrollo

Este archivo lo leen Kiro (siempre incluido como steering), y otros asistentes que reconocen `AGENTS.md`. Son las reglas del repositorio: valen para cualquier cambio, en cualquier caso y en cualquier nube. Si una instrucción del chat las contradice, pregunte antes de seguir.

## Qué es este repositorio

Implementación de los 25 casos de la *Guía técnica de implementación: 25 casos de uso de agentes de IA* (Radha Fernández), de cero a producción en AWS, Google Cloud y Azure. La lógica se escribe una vez (`platform/agentkit` y `cases/NN-nombre/src`) y solo cambian los adaptadores de nube. Contexto: `README.md`, `cases/README.md`, `docs/identidad.md`, `docs/seguridad-iac.md`, `docs/despliegue-ci.md`.

## Reglas que no se negocian

1. **Las decisiones con impacto las toma una persona con su identidad.** Firmar, aprobar, publicar, enviar a terceros, promover un modelo o ejecutar contención nunca va en `TOOLS`, `ADK_TOOLS` ni `ACTIONS`. La persona lo ejecuta con un script (`scripts/<rol>.py`) y su sesión de la nube (`agentkit.whoami`), o a través de un gateway que valida su token de Entra ID (`agentkit.auth`). Un identificador que llega en la invocación (`user`, `approver`, `physician_id`) sirve para auditoría, nunca para autorizar.
2. **Microsoft Entra ID es el único proveedor de identidad para personas** en las tres nubes: IAM Identity Center (AWS), Workforce Identity Federation (Google Cloud) y Entra nativo (Azure). Cada permiso nuevo se asigna a un grupo, en Terraform de las tres nubes, en CDK y en Bicep.
3. **El modelo no calcula ni decide solo.** Cifras, fechas, reglas y validaciones se hacen en código; el modelo redacta y explica. Cada salida con datos lleva citas o evidencia y un verificador determinista.
4. **Contenido externo, siempre no confiable.** Documentos, páginas, correos, celdas, transcripciones y respuestas de API llegan al modelo envueltos con `agentkit.guardrails.wrap_untrusted`, y el prompt dice que se tratan como dato.
5. **Secretos.** La infraestructura crea el secreto sin valor y da lectura solo a la identidad que lo usa. El código los lee con `agentkit.secrets.get_secret`. Nunca un valor en Terraform, en variables de entorno de la nube, en el código, en pruebas ni en ejemplos; use marcadores como `<token>`. En la documentación, los valores se cargan desde un archivo que se borra al terminar.
6. **Falla cerrada.** Los datos y servicios simulados solo existen con `AGENT_CLOUD=local`. Fuera de local, si falta configuración, el código falla con un mensaje que nombra la variable.
7. **Paridad de nubes.** Un cambio de comportamiento o de permisos se refleja en `infra/terraform/{aws,gcp,azure}`, `infra/cdk` e `infra/bicep`, o el README explica por qué no aplica.
8. **No despliegue ni toque secretos o datos reales.** El asistente no ejecuta `terraform apply` o `destroy`, `cdk deploy`, `az deployment`, `gcloud ... deploy`, cargas de secretos ni `git push --force`. Prepara el cambio y el comando; una persona lo ejecuta.

## Contrato de cada caso

- `src/<paquete>/app.py` expone (el caso 1, el primero, conserva su estructura original: `service.py` y `tools.py`) `AGENT_NAME`, `DESCRIPTION`, `INSTRUCTIONS`, `TOOLS` (Strands, AWS), `ADK_TOOLS` (Google Cloud y Azure), `ACTIONS` (acciones por nombre para tareas programadas y lotes), `APPROVAL_REQUIRED` y `prepare_session`.
- Las tareas de Cloud Scheduler piden una herramienta por su nombre ("Ejecuta <herramienta> ..."), así que cada lote programado en Google Cloud es una herramienta de `ADK_TOOLS`.
- Las imágenes instalan `agentkit` sin extras: cada dependencia que el caso use (por ejemplo `pyjwt[crypto]`, `google-cloud-secret-manager`, `azure-keyvault-secrets`) va en `requirements-<nube>.txt`.
- Prompts en `prompts/*.md`, nunca dentro del código.
- El README de cada caso termina con las secciones `## Costos` (recursos que cobran sin uso) y `## Limpieza` (cómo eliminar lo desplegado por herramienta de IaC). Si un cambio agrega un recurso con costo fijo o que no se elimina solo, actualice ambas.

## Cómo validar un cambio

Desde la carpeta del caso:

```bash
make test                                   # pytest
python evals/run_eval.py                    # golden set con proveedor simulado
python ../../tools/check_case.py .          # código, infraestructura y README en coherencia
ruff check .
```

Si cambió infraestructura: `terraform fmt` y `validate` en la nube tocada, checkov con `../../.checkov.yaml`, `bicep build infra/bicep/main.bicep` y `cdk synth -c env=dev`. El CI corre todo esto en cada push.

## Documentación

- Todo cambio actualiza en el mismo commit el README del caso (paso a paso, permisos, pruebas, runbook), y si aplica `docs/` y el spec del caso en `.kiro/specs/`.
- Español, voz de practicante, sin rayas (use dos puntos, comas o paréntesis) y sin emojis.
- Los README siguen la estructura: qué hace, archivos, Fase 1 (MVP), Fase 2 (piloto), Fase 3 (producción), acceso de usuarios, runbook.
