# Gateway de Slack en Azure Container Apps (réplica mínima 1). Los secretos se leen de Key Vault con la
# identidad del agente; créelos antes de aplicar (ver README). La aplicación verifica la firma de Slack.

resource "azurerm_container_app_environment" "gateway" {
  name                       = "cae-ai-slackbot-${var.env}"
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
  name                         = "ca-ai-slackbot-${var.env}"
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
    name                = "slack-bot-token"
    identity            = module.base.agent_identity_id
    key_vault_secret_id = "${module.base.key_vault_uri}secrets/slack-bot-token"
  }

  secret {
    name                = "slack-signing-secret"
    identity            = module.base.agent_identity_id
    key_vault_secret_id = "${module.base.key_vault_uri}secrets/slack-signing-secret"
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
      image  = "${azurerm_container_registry.acr.login_server}/ai-slackbot-gateway:${var.gateway_image_tag}"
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
        name        = "SLACK_BOT_TOKEN"
        secret_name = "slack-bot-token"
      }
      env {
        name        = "SLACK_SIGNING_SECRET"
        secret_name = "slack-signing-secret"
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

output "slack_events_url" { value = "https://${azurerm_container_app.gateway.ingress[0].fqdn}/slack/events" }
