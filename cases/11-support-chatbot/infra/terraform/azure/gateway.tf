# Gateway web del chatbot en Azure Container Apps. Secretos jwt-secret y backend-api-key en Key Vault (créelos
# antes de aplicar). En producción, use Azure Front Door con WAF delante.

resource "azurerm_container_app_environment" "gateway" {
  name                       = "cae-support-chatbot-${var.env}"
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
  name                         = "ca-support-chatbot-${var.env}"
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

  secret {
    name                = "jwt-secret"
    identity            = module.base.agent_identity_id
    key_vault_secret_id = "${module.base.key_vault_uri}secrets/jwt-secret"
  }

  secret {
    name                = "backend-api-key"
    identity            = module.base.agent_identity_id
    key_vault_secret_id = "${module.base.key_vault_uri}secrets/backend-api-key"
  }

  ingress {
    external_enabled = true
    target_port      = 8080
    traffic_weight {
      latest_revision = true
      percentage      = 100
    }
  }

  template {
    min_replicas = 1
    max_replicas = 5
    container {
      name   = "gateway"
      image  = "${azurerm_container_registry.acr.login_server}/support-chatbot-gateway:${var.gateway_image_tag}"
      cpu    = 0.5
      memory = "1Gi"
      env {
        name  = "AGENT_CLOUD"
        value = "azure"
      }
      env {
        name  = "AZURE_CLIENT_ID"
        value = module.base.agent_identity_client_id
      }
      env {
        name  = "FOUNDRY_PROJECT_ENDPOINT"
        value = module.base.foundry_project_endpoint
      }
      env {
        name  = "AGENT_MODEL_ID"
        value = "principal"
      }
      env {
        name  = "AGENT_FAST_MODEL_ID"
        value = "rapido"
      }
      env {
        name  = "AZURE_STORAGE_ACCOUNT_URL"
        value = module.base.storage_account_url
      }
      env {
        name  = "AGENT_CONTAINER"
        value = module.base.storage_container
      }
      env {
        name  = "ALLOWED_ORIGINS"
        value = var.allowed_origins
      }
      env {
        name  = "BACKEND_URL"
        value = var.backend_url
      }
      env {
        name  = "JWT_JWKS_URL"
        value = var.jwt_jwks_url
      }
      env {
        name  = "JWT_ISSUER"
        value = var.jwt_issuer
      }
      env {
        name  = "JWT_AUDIENCE"
        value = var.jwt_audience
      }
      env {
        name  = "HANDOFF_WEBHOOK"
        value = var.handoff_webhook
      }
      env {
        name        = "JWT_SECRET"
        secret_name = "jwt-secret"
      }
      env {
        name        = "BACKEND_API_KEY"
        secret_name = "backend-api-key"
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

output "chat_url" { value = "https://${azurerm_container_app.gateway.ingress[0].fqdn}" }

variable "allowed_origins" {
  description = "Orígenes permitidos para CORS (sitio web de la empresa), separados por coma"
  type        = string
  default     = ""
}

variable "backend_url" {
  description = "API de pedidos y casos (vacío: datos de demostración en el almacenamiento)"
  type        = string
  default     = ""
}

variable "jwt_jwks_url" {
  description = "JWKS del proveedor de identidad para validar JWT RS256 (vacío: HS256 con jwt-secret)"
  type        = string
  default     = ""
}

variable "jwt_issuer" {
  description = "Emisor (iss) esperado en los JWT del IdP cuando se usa jwt_jwks_url (vacío: no se valida; configúrelo en producción)"
  type        = string
  default     = ""
}

variable "jwt_audience" {
  description = "Audiencia (aud) esperada en los JWT (vacío: no se valida; configúrela en producción)"
  type        = string
  default     = ""
}

variable "handoff_webhook" {
  description = "Webhook del centro de contacto para traspasos (Amazon Connect, CCAI, Dynamics 365 Contact Center, Zendesk)"
  type        = string
  default     = ""
}
