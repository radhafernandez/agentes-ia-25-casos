# Base común para un agente en Azure: grupo de recursos, observabilidad, Key Vault,
# almacenamiento sin claves compartidas, identidad administrada, recurso de Foundry
# (AIServices con proyectos), proyecto de Foundry e implementaciones de modelos.

terraform {
  required_version = ">= 1.7"
  required_providers {
    azurerm = { source = "hashicorp/azurerm", version = ">= 4.40, < 6.0" }
  }
}

data "azurerm_client_config" "current" {}

locals {
  prefix = "${var.name}-${var.env}"
  # Key Vault, Storage, el subdominio de Foundry y el ACR de cada caso tienen nombres globales: el sufijo (determinista
  # por suscripción y grupo de recursos) evita choques entre lectores de la guía y entre dev, staging y prod.
  suffix  = substr(sha1("/subscriptions/${data.azurerm_client_config.current.subscription_id}/resourceGroups/rg-${local.prefix}"), 0, 6)
  compact = "${substr(replace(var.name, "-", ""), 0, 14)}${substr(var.env, 0, 1)}${local.suffix}"
  tags    = merge({ project = var.name, env = var.env, managed_by = "terraform" }, var.tags)
}

resource "azurerm_resource_group" "this" {
  name     = "rg-${local.prefix}"
  location = var.location
  tags     = local.tags
}

# ---------- Observabilidad ----------
resource "azurerm_log_analytics_workspace" "this" {
  name                = "log-${local.prefix}"
  location            = azurerm_resource_group.this.location
  resource_group_name = azurerm_resource_group.this.name
  sku                 = "PerGB2018"
  retention_in_days   = var.log_retention_days
  tags                = local.tags
}

resource "azurerm_application_insights" "this" {
  name                = "appi-${local.prefix}"
  location            = azurerm_resource_group.this.location
  resource_group_name = azurerm_resource_group.this.name
  workspace_id        = azurerm_log_analytics_workspace.this.id
  application_type    = "other"
  tags                = local.tags
}

# ---------- Identidad del agente ----------
resource "azurerm_user_assigned_identity" "agent" {
  name                = "id-${local.prefix}"
  location            = azurerm_resource_group.this.location
  resource_group_name = azurerm_resource_group.this.name
  tags                = local.tags
}

# ---------- Secretos ----------
resource "azurerm_key_vault" "this" {
  name                          = "kv${local.compact}"
  location                      = azurerm_resource_group.this.location
  resource_group_name           = azurerm_resource_group.this.name
  tenant_id                     = data.azurerm_client_config.current.tenant_id
  sku_name                      = "standard"
  rbac_authorization_enabled    = true
  purge_protection_enabled      = var.env == "prod"
  soft_delete_retention_days    = 30
  public_network_access_enabled = var.public_network_access
  tags                          = local.tags
}

resource "azurerm_role_assignment" "agent_kv" {
  scope                = azurerm_key_vault.this.id
  role_definition_name = "Key Vault Secrets User"
  principal_id         = azurerm_user_assigned_identity.agent.principal_id
}

# ---------- Almacenamiento ----------
resource "azurerm_storage_account" "data" {
  name                            = "st${local.compact}"
  location                        = azurerm_resource_group.this.location
  resource_group_name             = azurerm_resource_group.this.name
  account_tier                    = "Standard"
  account_replication_type        = var.env == "prod" ? "ZRS" : "LRS"
  min_tls_version                 = "TLS1_2"
  allow_nested_items_to_be_public = false
  shared_access_key_enabled       = false
  https_traffic_only_enabled      = true
  public_network_access_enabled   = var.public_network_access
  tags                            = local.tags

  blob_properties {
    versioning_enabled = true
    delete_retention_policy { days = 30 }
  }
}

resource "azurerm_storage_container" "data" {
  name                  = "agent-data"
  storage_account_id    = azurerm_storage_account.data.id
  container_access_type = "private"
}

resource "azurerm_role_assignment" "agent_blob" {
  scope                = azurerm_storage_account.data.id
  role_definition_name = "Storage Blob Data Contributor"
  principal_id         = azurerm_user_assigned_identity.agent.principal_id
}

# ---------- Microsoft Foundry ----------
resource "azurerm_cognitive_account" "foundry" {
  name                          = "aif-${local.prefix}"
  location                      = azurerm_resource_group.this.location
  resource_group_name           = azurerm_resource_group.this.name
  kind                          = "AIServices"
  sku_name                      = "S0"
  custom_subdomain_name         = "aif-${local.prefix}-${local.suffix}"
  project_management_enabled    = true
  local_auth_enabled            = false
  public_network_access_enabled = var.public_network_access
  tags                          = local.tags

  identity { type = "SystemAssigned" }
}

resource "azurerm_cognitive_account_project" "this" {
  name                 = "proj-${local.prefix}"
  cognitive_account_id = azurerm_cognitive_account.foundry.id
  location             = azurerm_resource_group.this.location
  display_name         = "Agente ${local.prefix}"
  description          = "Proyecto de Foundry del caso ${var.name}"
  tags                 = local.tags

  identity { type = "SystemAssigned" }
}

resource "azurerm_cognitive_deployment" "models" {
  for_each             = var.model_deployments
  name                 = each.key
  cognitive_account_id = azurerm_cognitive_account.foundry.id

  model {
    format  = each.value.format
    name    = each.value.name
    version = each.value.version
  }

  sku {
    name     = each.value.sku
    capacity = each.value.capacity
  }
}

resource "azurerm_role_assignment" "agent_foundry" {
  for_each             = toset(["Azure AI User", "Cognitive Services OpenAI User"])
  scope                = azurerm_cognitive_account.foundry.id
  role_definition_name = each.value
  principal_id         = azurerm_user_assigned_identity.agent.principal_id
}

resource "azurerm_monitor_diagnostic_setting" "foundry" {
  name                       = "diag-${local.prefix}"
  target_resource_id         = azurerm_cognitive_account.foundry.id
  log_analytics_workspace_id = azurerm_log_analytics_workspace.this.id

  enabled_log { category_group = "allLogs" }
  enabled_metric { category = "AllMetrics" }
}
