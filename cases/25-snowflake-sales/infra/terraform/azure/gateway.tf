# Gateway del asistente en Azure Container Apps, con su propia identidad administrada (distinta de la del agente). Cada
# solicitud /api/* trae un token de Entra ID para el recurso de Snowflake: la aplicación lo valida y lo reenvía a
# Cortex Agents, donde Snowflake aplica el usuario, el rol y el acceso por fila. No llama modelos ni guarda secretos de
# Snowflake. En producción, ponga Azure Front Door con WAF delante (límite de tasa y reglas administradas).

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

# Preguntas, auditoría, comentarios y acciones bajo snow/ (ABAC: ruta para leer y escribir, prefijo para listar)
resource "azurerm_role_assignment" "gateway_storage" {
  scope                = "${module.base.storage_account_id}/blobServices/default/containers/${module.base.storage_container}"
  role_definition_name = "Storage Blob Data Contributor"
  principal_id         = azurerm_user_assigned_identity.gateway.principal_id
  principal_type       = "ServicePrincipal"
  condition_version    = "2.0"
  condition            = "((!(ActionMatches{'Microsoft.Storage/storageAccounts/blobServices/containers/blobs/read'} AND NOT SubOperationMatches{'Blob.List'}) AND !(ActionMatches{'Microsoft.Storage/storageAccounts/blobServices/containers/blobs/write'}) AND !(ActionMatches{'Microsoft.Storage/storageAccounts/blobServices/containers/blobs/add/action'}) AND !(ActionMatches{'Microsoft.Storage/storageAccounts/blobServices/containers/blobs/delete'})) OR (@Resource[Microsoft.Storage/storageAccounts/blobServices/containers/blobs:path] StringStartsWith 'snow/')) AND ((!(ActionMatches{'Microsoft.Storage/storageAccounts/blobServices/containers/blobs/read'} AND SubOperationMatches{'Blob.List'})) OR (@Request[Microsoft.Storage/storageAccounts/blobServices/containers/blobs:prefix] StringStartsWith 'snow/'))"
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
      image  = "${azurerm_container_registry.acr.login_server}/snowflake-sales-gateway:${var.gateway_image_tag}"
      cpu    = 0.5
      memory = "1Gi"
      dynamic "env" {
        for_each = {
          AGENT_CLOUD               = "azure"
          AGENT_ENV                 = var.env
          AZURE_CLIENT_ID           = azurerm_user_assigned_identity.gateway.client_id
          AZURE_STORAGE_ACCOUNT_URL = module.base.storage_account_url
          AGENT_CONTAINER           = module.base.storage_container
          ENTRA_TENANT_ID           = var.entra_tenant_id
          ENTRA_AUDIENCE            = var.snowflake_app_id_uri
          SNOWFLAKE_SCOPE           = var.snowflake_scope
          SNOWFLAKE_ACCOUNT_URL     = local.snowflake_account_url
          ALLOWED_ORIGINS           = var.allowed_origins
          KEY_VAULT_URI             = module.gateway_vault.uri
          TEAMS_WEBHOOKS_SECRET_ID  = "teams-webhooks"
        }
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

output "gateway_url" { value = "https://${azurerm_container_app.gateway.ingress[0].fqdn}" }
