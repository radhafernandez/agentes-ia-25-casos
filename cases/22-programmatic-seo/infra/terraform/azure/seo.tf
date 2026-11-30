# Caso 22 en Azure: sitio estático (cuenta de almacenamiento con sitio web estático + Azure Front Door con WAF),
# escritura del agente en $web, Search Console (credencial en Key Vault), tareas programadas (Container Apps Jobs)
# y rol del dueño editorial.
# Valor del secreto: az keyvault secret set --vault-name <kv> --name seo-gsc --file gsc-reader.json

variable "site_domain" {
  description = "Dominio del sitio (ej. www.portal.example). Vacío: se usa el dominio *.azurefd.net"
  type        = string
  default     = ""
}

variable "gsc_site_url" {
  description = "Propiedad de Search Console. Vacío: CSV en seo/data/search_console.csv"
  type        = string
  default     = ""
}

variable "owner_group_object_ids" {
  description = "Grupos de Entra ID del dueño editorial (aprueban lotes y aplican propuestas)"
  type        = list(string)
  default     = []
}

variable "image_tag" {
  description = "Tag de la imagen del agente en el ACR (la usan las tareas)"
  type        = string
  default     = "v1"
}

locals {
  site_compact = "stseo${substr(var.env, 0, 4)}${substr(md5(var.subscription_id), 0, 10)}" # único por suscripción y ambiente
  seo_env = merge(
    { SITE_BUCKET = "$web", SITE_STORAGE_URL = azurerm_storage_account.site.primary_blob_endpoint, GSC_SITE_URL = var.gsc_site_url },
    var.gsc_site_url == "" ? {} : { GSC_CREDENTIALS_SECRET_ID = "seo-gsc", KEY_VAULT_URI = module.base.key_vault_uri },
  )
  job_env = merge({
    AGENT_CLOUD               = "azure"
    AGENT_ENV                 = var.env
    AZURE_CLIENT_ID           = module.base.agent_identity_client_id
    FOUNDRY_PROJECT_ENDPOINT  = module.base.foundry_project_endpoint
    AGENT_MODEL_ID            = "principal"
    AGENT_FAST_MODEL_ID       = "rapido"
    AZURE_STORAGE_ACCOUNT_URL = module.base.storage_account_url
    AGENT_CONTAINER           = module.base.storage_container
  }, local.seo_env)
  # Los cron de Container Apps van en UTC: diario a las 06:00 y lunes a las 07:00 en Santo Domingo
  jobs = {
    daily   = { action = "daily", cron = "0 10 * * *" }
    monitor = { action = "monitor", cron = "0 11 * * 1" }
  }
}

# ---------- Sitio: el endpoint web estático solo lo consume Front Door ----------
resource "azurerm_storage_account" "site" {
  # checkov:skip=CKV2_AZURE_40:Sin llaves compartidas; el agente escribe con su identidad (Entra ID)
  # checkov:skip=CKV2_AZURE_41:Sin SAS: no hay llaves compartidas
  # checkov:skip=CKV2_AZURE_38:Contenido regenerable desde el estado de las páginas; versiones y retención de 7 días
  name                            = local.site_compact
  location                        = var.location
  resource_group_name             = module.base.resource_group_name
  account_tier                    = "Standard"
  account_kind                    = "StorageV2"
  account_replication_type        = var.env == "prod" ? "ZRS" : "LRS"
  min_tls_version                 = "TLS1_2"
  https_traffic_only_enabled      = true
  allow_nested_items_to_be_public = false
  shared_access_key_enabled       = false
  public_network_access_enabled   = true # Front Door Standard llega al endpoint público; Premium permite Private Link

  blob_properties {
    versioning_enabled = true
    delete_retention_policy { days = 7 }
  }
}

resource "azurerm_storage_account_static_website" "site" {
  storage_account_id = azurerm_storage_account.site.id
  index_document     = "index.html"
  error_404_document = "404.html"
}

resource "azurerm_role_assignment" "site_writer" {
  scope                = "${azurerm_storage_account.site.id}/blobServices/default/containers/$web"
  role_definition_name = "Storage Blob Data Contributor"
  principal_id         = module.base.agent_identity_principal_id
  principal_type       = "ServicePrincipal"
  depends_on           = [azurerm_storage_account_static_website.site]
}

# ---------- Azure Front Door ----------
resource "azurerm_cdn_frontdoor_profile" "site" {
  name                = "afd-programmatic-seo-${var.env}"
  resource_group_name = module.base.resource_group_name
  sku_name            = "Standard_AzureFrontDoor"
}

resource "azurerm_cdn_frontdoor_endpoint" "site" {
  name                     = "programmatic-seo-${var.env}"
  cdn_frontdoor_profile_id = azurerm_cdn_frontdoor_profile.site.id
}

resource "azurerm_cdn_frontdoor_origin_group" "site" {
  name                     = "site"
  cdn_frontdoor_profile_id = azurerm_cdn_frontdoor_profile.site.id
  load_balancing {}
  health_probe {
    protocol            = "Https"
    path                = "/robots.txt"
    request_type        = "HEAD"
    interval_in_seconds = 120
  }
}

resource "azurerm_cdn_frontdoor_origin" "site" {
  name                           = "web"
  cdn_frontdoor_origin_group_id  = azurerm_cdn_frontdoor_origin_group.site.id
  enabled                        = true
  host_name                      = azurerm_storage_account.site.primary_web_host
  origin_host_header             = azurerm_storage_account.site.primary_web_host
  certificate_name_check_enabled = true
  https_port                     = 443
  http_port                      = 80
}

resource "azurerm_cdn_frontdoor_rule_set" "headers" {
  name                     = "seguridad"
  cdn_frontdoor_profile_id = azurerm_cdn_frontdoor_profile.site.id
}

resource "azurerm_cdn_frontdoor_rule" "headers" {
  name                      = "encabezados"
  cdn_frontdoor_rule_set_id = azurerm_cdn_frontdoor_rule_set.headers.id
  order                     = 1
  actions {
    response_header_action {
      header_action = "Overwrite"
      header_name   = "Strict-Transport-Security"
      value         = "max-age=31536000; includeSubDomains"
    }
    response_header_action {
      header_action = "Overwrite"
      header_name   = "X-Content-Type-Options"
      value         = "nosniff"
    }
    response_header_action {
      header_action = "Overwrite"
      header_name   = "X-Frame-Options"
      value         = "DENY"
    }
    response_header_action {
      header_action = "Overwrite"
      header_name   = "Content-Security-Policy"
      value         = "default-src 'none'; img-src 'self' data:; style-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
    }
  }
}

resource "azurerm_cdn_frontdoor_custom_domain" "site" {
  count                    = var.site_domain == "" ? 0 : 1
  name                     = replace(var.site_domain, ".", "-")
  cdn_frontdoor_profile_id = azurerm_cdn_frontdoor_profile.site.id
  host_name                = var.site_domain
  tls {
    certificate_type = "ManagedCertificate"
  }
}

resource "azurerm_cdn_frontdoor_route" "site" {
  name                            = "site"
  cdn_frontdoor_endpoint_id       = azurerm_cdn_frontdoor_endpoint.site.id
  cdn_frontdoor_origin_group_id   = azurerm_cdn_frontdoor_origin_group.site.id
  cdn_frontdoor_origin_ids        = [azurerm_cdn_frontdoor_origin.site.id]
  cdn_frontdoor_rule_set_ids      = [azurerm_cdn_frontdoor_rule_set.headers.id]
  cdn_frontdoor_custom_domain_ids = azurerm_cdn_frontdoor_custom_domain.site[*].id
  supported_protocols             = ["Http", "Https"]
  https_redirect_enabled          = true
  forwarding_protocol             = "HttpsOnly"
  patterns_to_match               = ["/*"]
  link_to_default_domain          = true
  cache {
    query_string_caching_behavior = "IgnoreQueryString"
    compression_enabled           = true
    content_types_to_compress     = ["text/html", "application/xml", "text/plain", "application/json"]
  }
}

resource "azurerm_cdn_frontdoor_custom_domain_association" "site" {
  count                          = var.site_domain == "" ? 0 : 1
  cdn_frontdoor_custom_domain_id = azurerm_cdn_frontdoor_custom_domain.site[0].id
  cdn_frontdoor_route_ids        = [azurerm_cdn_frontdoor_route.site.id]
}

# WAF: Standard admite reglas personalizadas (las administradas requieren Premium). Límite de tasa por IP.
resource "azurerm_cdn_frontdoor_firewall_policy" "site" {
  # checkov:skip=CKV_AZURE_234:Reglas administradas (DRS) solo en Premium; cambie sku_name a Premium en prod si la política lo exige
  # checkov:skip=CKV_AZURE_235:Igual que la anterior: la regla de Log4j es parte de las reglas administradas
  name                = "wafprogrammaticseo${var.env}"
  resource_group_name = module.base.resource_group_name
  sku_name            = azurerm_cdn_frontdoor_profile.site.sku_name
  enabled             = true
  mode                = "Prevention"

  custom_rule {
    name                           = "limiteportasa"
    enabled                        = true
    priority                       = 1
    type                           = "RateLimitRule"
    rate_limit_duration_in_minutes = 1
    rate_limit_threshold           = 600
    action                         = "Block"
    match_condition {
      match_variable = "RequestMethod"
      operator       = "Equal"
      match_values   = ["GET", "HEAD"]
    }
  }
}

resource "azurerm_cdn_frontdoor_security_policy" "site" {
  name                     = "waf"
  cdn_frontdoor_profile_id = azurerm_cdn_frontdoor_profile.site.id
  security_policies {
    firewall {
      cdn_frontdoor_firewall_policy_id = azurerm_cdn_frontdoor_firewall_policy.site.id
      association {
        patterns_to_match = ["/*"]
        domain {
          cdn_frontdoor_domain_id = azurerm_cdn_frontdoor_endpoint.site.id
        }
        dynamic "domain" {
          for_each = azurerm_cdn_frontdoor_custom_domain.site
          content {
            cdn_frontdoor_domain_id = domain.value.id
          }
        }
      }
    }
  }
}

# ---------- Tareas programadas ----------
module "daily" {
  source                       = "../../../../../platform/infra/terraform/modules/azure-agent-job"
  name                         = "seo"
  env                          = var.env
  job                          = "daily"
  location                     = var.location
  resource_group_name          = module.base.resource_group_name
  log_analytics_workspace_id   = module.base.log_analytics_workspace_id
  acr_id                       = azurerm_container_registry.acr.id
  acr_login_server             = azurerm_container_registry.acr.login_server
  image                        = "${azurerm_container_registry.acr.login_server}/programmatic-seo:${var.image_tag}"
  identity_id                  = module.base.agent_identity_id
  identity_principal_id        = module.base.agent_identity_principal_id
  command                      = ["python", "-m", "agentkit.jobs", "seo_agent", local.jobs.daily.action, "{}"]
  cron                         = local.jobs.daily.cron
  timeout_seconds              = 3600
  container_app_environment_id = ""
  create_acr_pull              = true
  environment                  = local.job_env
}

module "monitor" {
  source                       = "../../../../../platform/infra/terraform/modules/azure-agent-job"
  name                         = "seo"
  env                          = var.env
  job                          = "monitor"
  location                     = var.location
  resource_group_name          = module.base.resource_group_name
  log_analytics_workspace_id   = module.base.log_analytics_workspace_id
  acr_id                       = azurerm_container_registry.acr.id
  acr_login_server             = azurerm_container_registry.acr.login_server
  image                        = "${azurerm_container_registry.acr.login_server}/programmatic-seo:${var.image_tag}"
  identity_id                  = module.base.agent_identity_id
  identity_principal_id        = module.base.agent_identity_principal_id
  command                      = ["python", "-m", "agentkit.jobs", "seo_agent", local.jobs.monitor.action, "{}"]
  cron                         = local.jobs.monitor.cron
  container_app_environment_id = module.daily.environment_id
  create_acr_pull              = false
  environment                  = local.job_env
}

# ---------- Dueño editorial: lee seo/ y escribe decisiones (ABAC por ruta y por prefijo de listado) ----------
resource "azurerm_role_assignment" "owner" {
  for_each             = toset(var.owner_group_object_ids)
  scope                = "${module.base.storage_account_id}/blobServices/default/containers/${module.base.storage_container}"
  role_definition_name = "Storage Blob Data Contributor"
  principal_id         = each.value
  principal_type       = "Group"
  condition_version    = "2.0"
  condition            = "((!(ActionMatches{'Microsoft.Storage/storageAccounts/blobServices/containers/blobs/read'} AND NOT SubOperationMatches{'Blob.List'})) OR (@Resource[Microsoft.Storage/storageAccounts/blobServices/containers/blobs:path] StringStartsWith 'seo/')) AND ((!(ActionMatches{'Microsoft.Storage/storageAccounts/blobServices/containers/blobs/read'} AND SubOperationMatches{'Blob.List'})) OR (@Request[Microsoft.Storage/storageAccounts/blobServices/containers/blobs:prefix] StringStartsWith 'seo/')) AND ((!(ActionMatches{'Microsoft.Storage/storageAccounts/blobServices/containers/blobs/write'}) AND !(ActionMatches{'Microsoft.Storage/storageAccounts/blobServices/containers/blobs/add/action'}) AND !(ActionMatches{'Microsoft.Storage/storageAccounts/blobServices/containers/blobs/delete'})) OR (@Resource[Microsoft.Storage/storageAccounts/blobServices/containers/blobs:path] StringStartsWith 'seo/batches/' OR @Resource[Microsoft.Storage/storageAccounts/blobServices/containers/blobs:path] StringStartsWith 'seo/pages/' OR @Resource[Microsoft.Storage/storageAccounts/blobServices/containers/blobs:path] StringStartsWith 'seo/audit/'))"
}

output "site_storage_account" { value = azurerm_storage_account.site.name }
output "site_frontdoor_host" { value = azurerm_cdn_frontdoor_endpoint.site.host_name }
output "custom_domain_validation_token" { value = one(azurerm_cdn_frontdoor_custom_domain.site[*].validation_token) }
output "hosted_agent_extra_env" {
  description = "Variables para register_hosted_agent.py (--extra-env por cada una)"
  value       = local.seo_env
}
