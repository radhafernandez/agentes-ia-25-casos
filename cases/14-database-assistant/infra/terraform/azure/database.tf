# Azure Database for PostgreSQL Flexible Server solo con autenticación de Microsoft Entra (sin contraseñas).
# El agente usa un token de su identidad administrada; el administrador de Entra hace la carga inicial y los GRANT.
# Acceso: regla "Azure services" para el hosted agent y el job, más las IP de administración que defina.
# Para una base existente: create_database = false y db_host; cree el principal de la identidad con pgaadauth_create_principal.

data "azurerm_client_config" "current" {}

locals {
  db_server = "psql-dbassist-${var.env}-${substr(md5(var.subscription_id), 0, 6)}"
  db_host   = var.create_database ? azurerm_postgresql_flexible_server.db[0].fqdn : var.db_host
  db_user   = "id-database-assistant-${var.env}" # nombre de la identidad administrada del agente (módulo base)
}

resource "azurerm_postgresql_flexible_server" "db" {
  # checkov:skip=CKV2_AZURE_57: acceso público restringido por firewall y solo Entra; si el runtime del agente usa una VNet, cambie a delegated_subnet_id o private endpoint
  count                         = var.create_database ? 1 : 0
  name                          = local.db_server
  resource_group_name           = module.base.resource_group_name
  location                      = var.location
  version                       = var.db_version
  sku_name                      = var.db_sku
  storage_mb                    = 32768
  auto_grow_enabled             = true
  backup_retention_days         = 14
  geo_redundant_backup_enabled  = var.env == "prod"
  public_network_access_enabled = true

  authentication {
    active_directory_auth_enabled = true
    password_auth_enabled         = false
    tenant_id                     = data.azurerm_client_config.current.tenant_id
  }

  lifecycle {
    ignore_changes = [zone, high_availability[0].standby_availability_zone]
  }
}

resource "azurerm_postgresql_flexible_server_active_directory_administrator" "admin" {
  count               = var.create_database ? 1 : 0
  server_name         = azurerm_postgresql_flexible_server.db[0].name
  resource_group_name = module.base.resource_group_name
  tenant_id           = data.azurerm_client_config.current.tenant_id
  object_id           = var.db_admin_object_id != "" ? var.db_admin_object_id : data.azurerm_client_config.current.object_id
  principal_name      = var.db_admin_principal_name
  principal_type      = var.db_admin_principal_type
}

resource "azurerm_postgresql_flexible_server_database" "db" {
  count     = var.create_database ? 1 : 0
  name      = var.db_name
  server_id = azurerm_postgresql_flexible_server.db[0].id
  charset   = "UTF8"
  collation = "en_US.utf8"
}

resource "azurerm_postgresql_flexible_server_configuration" "params" {
  for_each = var.create_database ? {
    "azure.extensions"           = "PG_STAT_STATEMENTS,PGAUDIT"
    "pg_stat_statements.track"   = "top"
    "pgaudit.log"                = "ddl,role"
    "log_checkpoints"            = "on"
    "log_connections"            = "on"
    "log_disconnections"         = "on"
    "log_retention_days"         = "7"
    "connection_throttle.enable" = "on"
    "require_secure_transport"   = "on"
  } : {}
  name      = each.key
  server_id = azurerm_postgresql_flexible_server.db[0].id
  value     = each.value
}

resource "azurerm_postgresql_flexible_server_firewall_rule" "azure_services" {
  # checkov:skip=CKV2_AZURE_26: necesaria para el hosted agent y el job de Container Apps sin IP fija; la autenticación es solo Entra con token de la identidad
  count            = var.create_database ? 1 : 0
  name             = "AllowAzureServices"
  server_id        = azurerm_postgresql_flexible_server.db[0].id
  start_ip_address = "0.0.0.0"
  end_ip_address   = "0.0.0.0"
}

resource "azurerm_postgresql_flexible_server_firewall_rule" "admin" {
  for_each         = var.create_database ? toset(var.admin_ip_addresses) : toset([])
  name             = "admin-${replace(each.value, ".", "-")}"
  server_id        = azurerm_postgresql_flexible_server.db[0].id
  start_ip_address = each.value
  end_ip_address   = each.value
}

resource "azurerm_monitor_diagnostic_setting" "db" {
  count                      = var.create_database ? 1 : 0
  name                       = "to-log-analytics"
  target_resource_id         = azurerm_postgresql_flexible_server.db[0].id
  log_analytics_workspace_id = module.base.log_analytics_workspace_id

  enabled_log {
    category = "PostgreSQLLogs"
  }
  enabled_metric {
    category = "AllMetrics"
  }
}
