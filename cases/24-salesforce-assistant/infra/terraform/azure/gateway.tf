# Gateway del asistente en Azure Container Apps, con su propia identidad administrada (distinta de la del agente): es
# la única con rol sobre la llave de la bóveda de tokens. Cada solicitud /api/* trae un token de Entra ID validado en
# la aplicación. En producción, ponga Azure Front Door con WAF delante (límite de tasa y reglas administradas).

resource "azurerm_user_assigned_identity" "gateway" {
  name                = "id-${local.name}-${var.env}-gateway"
  location            = var.location
  resource_group_name = module.base.resource_group_name
}

resource "azurerm_role_assignment" "gateway_acr_pull" {
  scope                = azurerm_container_registry.acr.id
  role_definition_name = "AcrPull"
  principal_id         = azurerm_user_assigned_identity.gateway.principal_id
  principal_type       = "ServicePrincipal"
}

resource "azurerm_role_assignment" "gateway_models" {
  scope                = data.azurerm_cognitive_account.foundry.id
  role_definition_name = "Azure AI User"
  principal_id         = azurerm_user_assigned_identity.gateway.principal_id
  principal_type       = "ServicePrincipal"
}

# Propuestas, auditoría, tokens cifrados y estados de OAuth bajo sf/ (ABAC: ruta para leer y escribir, prefijo para listar)
resource "azurerm_role_assignment" "gateway_storage" {
  scope                = "${module.base.storage_account_id}/blobServices/default/containers/${module.base.storage_container}"
  role_definition_name = "Storage Blob Data Contributor"
  principal_id         = azurerm_user_assigned_identity.gateway.principal_id
  principal_type       = "ServicePrincipal"
  condition_version    = "2.0"
  condition            = "((!(ActionMatches{'Microsoft.Storage/storageAccounts/blobServices/containers/blobs/read'} AND NOT SubOperationMatches{'Blob.List'}) AND !(ActionMatches{'Microsoft.Storage/storageAccounts/blobServices/containers/blobs/write'}) AND !(ActionMatches{'Microsoft.Storage/storageAccounts/blobServices/containers/blobs/add/action'}) AND !(ActionMatches{'Microsoft.Storage/storageAccounts/blobServices/containers/blobs/delete'})) OR (@Resource[Microsoft.Storage/storageAccounts/blobServices/containers/blobs:path] StringStartsWith 'sf/')) AND ((!(ActionMatches{'Microsoft.Storage/storageAccounts/blobServices/containers/blobs/read'} AND SubOperationMatches{'Blob.List'})) OR (@Request[Microsoft.Storage/storageAccounts/blobServices/containers/blobs:prefix] StringStartsWith 'sf/'))"
}

resource "azurerm_container_app_environment" "gateway" {
  name                       = "cae-${local.name}-${var.env}"
  location                   = var.location
  resource_group_name        = module.base.resource_group_name
  log_analytics_workspace_id = module.base.log_analytics_workspace_id
}

resource "azurerm_container_app" "gateway" {
  name                         = "ca-${local.name}-${var.env}"
  container_app_environment_id = azurerm_container_app_environment.gateway.id
  resource_group_name          = module.base.resource_group_name
  revision_mode                = "Single"

  identity {
    type         = "UserAssigned"
    identity_ids = [azurerm_user_assigned_identity.gateway.id]
  }

  registry {
    server   = azurerm_container_registry.acr.login_server
    identity = azurerm_user_assigned_identity.gateway.id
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
      image  = "${azurerm_container_registry.acr.login_server}/salesforce-assistant-gateway:${var.gateway_image_tag}"
      cpu    = 0.5
      memory = "1Gi"
      dynamic "env" {
        for_each = merge({
          AGENT_CLOUD               = "azure"
          AGENT_ENV                 = var.env
          AZURE_CLIENT_ID           = azurerm_user_assigned_identity.gateway.client_id
          FOUNDRY_PROJECT_ENDPOINT  = module.base.foundry_project_endpoint
          AGENT_MODEL_ID            = var.model_id
          AGENT_FAST_MODEL_ID       = var.fast_model_id
          AZURE_STORAGE_ACCOUNT_URL = module.base.storage_account_url
          AGENT_CONTAINER           = module.base.storage_container
          ENTRA_TENANT_ID           = var.entra_tenant_id
          ENTRA_AUDIENCE            = var.entra_audience
          ALLOWED_ORIGINS           = var.allowed_origins
          SF_LOGIN_URL              = var.sf_login_url
          SF_CLIENT_ID              = var.sf_client_id
          SF_REDIRECT_URI           = var.sf_redirect_uri
          SF_CLIENT_SECRET_ID       = var.sf_app_requires_secret ? "sf-user-app" : ""
          KEY_VAULT_URI             = module.base.key_vault_uri
          TOKEN_VAULT               = "azure"
          TOKEN_KEY_ID              = azurerm_key_vault_key.tokens.versionless_id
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
  type    = string
  default = "principal"
}

variable "fast_model_id" {
  type    = string
  default = "rapido"
}

variable "extra_env" {
  description = "Variables de entorno adicionales del gateway"
  type        = map(string)
  default     = {}
}

output "gateway_url" { value = "https://${azurerm_container_app.gateway.ingress[0].fqdn}" }
