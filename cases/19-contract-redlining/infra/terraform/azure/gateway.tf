# Gateway del complemento de Word en Azure Container Apps. Sin secretos: cada solicitud /api/* trae un token de
# Microsoft Entra ID (Office SSO) que la aplicación valida con el JWKS público del inquilino; el equipo sale de los
# roles de aplicación "Equipo.<equipo>". La identidad administrada del agente accede a Foundry y al almacenamiento.
# En producción, ponga Azure Front Door con WAF delante (límite de tasa y reglas administradas).

resource "azurerm_container_app_environment" "gateway" {
  name                       = "cae-contract-redlining-${var.env}"
  location                   = var.location
  resource_group_name        = module.base.resource_group_name
  log_analytics_workspace_id = module.base.log_analytics_workspace_id
}

resource "azurerm_role_assignment" "gateway_acr_pull" {
  scope                = azurerm_container_registry.acr.id
  role_definition_name = "AcrPull"
  principal_id         = module.base.agent_identity_principal_id
}

resource "azurerm_container_app" "gateway" {
  name                         = "ca-contract-redlining-${var.env}"
  container_app_environment_id = azurerm_container_app_environment.gateway.id
  resource_group_name          = module.base.resource_group_name
  revision_mode                = "Single"

  identity {
    type         = "UserAssigned"
    identity_ids = [module.base.agent_identity_id]
  }

  registry {
    server   = azurerm_container_registry.acr.login_server
    identity = module.base.agent_identity_id
  }

  ingress {
    external_enabled = true
    target_port      = 8080
    transport        = "auto"
    traffic_weight {
      latest_revision = true
      percentage      = 100
    }
  }

  template {
    min_replicas = var.env == "prod" ? 1 : 0
    max_replicas = var.gateway_max_replicas
    container {
      name   = "gateway"
      image  = "${azurerm_container_registry.acr.login_server}/contract-redlining-gateway:${var.gateway_image_tag}"
      cpu    = 0.5
      memory = "1Gi"
      dynamic "env" {
        for_each = merge({
          AGENT_CLOUD               = "azure"
          AGENT_ENV                 = var.env
          AZURE_CLIENT_ID           = module.base.agent_identity_client_id
          FOUNDRY_PROJECT_ENDPOINT  = module.base.foundry_project_endpoint
          AGENT_MODEL_ID            = var.model_id
          AGENT_FAST_MODEL_ID       = var.fast_model_id
          AZURE_STORAGE_ACCOUNT_URL = module.base.storage_account_url
          AGENT_CONTAINER           = module.base.storage_container
          ENTRA_TENANT_ID           = var.entra_tenant_id
          ENTRA_AUDIENCE            = var.entra_audience
          ALLOWED_ORIGINS           = var.allowed_origins
          GATEWAY_MAX_BYTES         = "10485760"
          REDLINE_AUTHOR            = var.redline_author
          ESCALATION_WEBHOOK_URL    = var.escalation_webhook_url
        }, var.extra_env)
        content {
          name  = env.key
          value = env.value
        }
      }
      liveness_probe {
        transport = "HTTP"
        port      = 8080
        path      = "/healthz"
      }
    }
  }

  depends_on = [azurerm_role_assignment.gateway_acr_pull]
}

variable "gateway_image_tag" {
  type    = string
  default = "v1"
}

variable "gateway_max_replicas" {
  description = "Réplicas máximas del gateway (limita costo y abuso)"
  type        = number
  default     = 5
}

variable "model_id" {
  description = "Nombre de la implementación del modelo principal (clave de model_deployments)"
  type        = string
  default     = "principal"
}

variable "fast_model_id" {
  description = "Nombre de la implementación del modelo rápido"
  type        = string
  default     = "rapido"
}

variable "extra_env" {
  description = "Variables de entorno adicionales del gateway"
  type        = map(string)
  default     = {}
}

output "gateway_url" { value = "https://${azurerm_container_app.gateway.ingress[0].fqdn}" }
