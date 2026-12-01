---
inclusion: fileMatch
fileMatchPattern: ["**/infra/**", "platform/infra/**", "**/*.tf", "**/*.bicep", "**/Dockerfile.*", "**/requirements-*.txt"]
---

# Infraestructura como código

- Tres implementaciones por caso que deben coincidir: Terraform por nube, CDK (AWS) y Bicep (Azure). Detalle de controles: #[[file:docs/seguridad-iac.md]]
- Permisos de personas por grupo de Entra ID (`invoke_policy_name`, `invoker_members`, `invoker_group_object_ids` y los roles del caso). Modelo completo: #[[file:docs/identidad.md]]
- Acceso por prefijo: en Google Cloud con carpetas administradas; en Azure con ABAC que incluye la suboperación `Blob.List` y el prefijo de la solicitud.
- Azure: Key Vault, Storage, Foundry y Container Registry llevan el sufijo determinista del módulo base. En Terraform use las salidas del módulo; en un recurso `existing` de Bicep repita la fórmula `take(uniqueString(resourceGroup().id), 6)`.
- AWS: los casos con tareas programadas mantienen la precondición que impide el autorizador JWT (las tareas invocan con SigV4).
- Secretos creados sin valor, cifrados con la llave del caso, con lectura solo para la identidad que los usa.
- Si aparece una falla nueva de checkov, corrija el recurso; un `checkov:skip` necesita una justificación concreta en el mismo comentario.
- Las imágenes copian solo lo que el runtime lee (`src/`, `prompts/`, datos que el código abre). No copie `.kiro/`, `tests/` ni `sample_data/` salvo que el código los lea.
