# Seguridad de la infraestructura

Todos los módulos aplican por defecto: cifrado con llaves administradas (KMS, CMEK, Key Vault), almacenamiento privado con TLS obligatorio y versionado, identidad propia del agente con mínimo privilegio, logs con retención, guardrails gestionados (Bedrock Guardrails, Model Armor) y autenticación sin claves compartidas en Azure. El acceso de las personas se centraliza en Microsoft Entra ID para las tres nubes (`docs/identidad.md`); cada caso autoriza grupos, no usuarios.

El análisis estático corre con checkov (`.checkov.yaml`). Las omisiones listadas allí corresponden a controles que dependen del ambiente; en producción se activan con variables:

| Control | dev | prod | Cómo activarlo |
| --- | --- | --- | --- |
| Acceso de red público a Foundry, Key Vault, Storage, ACR | Permitido | Bloqueado | `public_network_access = false` y Private Endpoints |
| Logs de acceso a buckets | Opcional | Obligatorio | `access_log_bucket = "<bucket central>"` |
| Protección contra purga en Key Vault | No | Sí | Automático con `env = "prod"` |
| Replicación de almacenamiento | LRS | ZRS | Automático con `env = "prod"` |
| Red privada del runtime de AgentCore | Pública | VPC | `network_mode = "VPC"` con subredes y grupos de seguridad |
| Funciones avanzadas de ACR (firma, retención, georreplicación) | Standard | Premium | Cambiar `sku` a `Premium` |
| Llaves del cliente en Foundry y Storage | No | Según política | Configurar CMK en Key Vault |

Ejecución local:
```bash
pip install checkov
checkov --config-file .checkov.yaml -d platform/infra -d cases
```
