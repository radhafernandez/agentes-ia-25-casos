# Caso 22 en Google Cloud: sitio estático (bucket + Cloud CDN detrás de un balanceador HTTPS externo), escritura del
# agente en el sitio, Search Console con la cuenta de servicio del agente (sin llaves), tareas programadas y rol del
# dueño editorial.

variable "site_domain" {
  description = "Dominio del sitio (ej. www.portal.example). Vacío: solo el bucket, sin balanceador ni certificado"
  type        = string
  default     = ""
}

variable "gsc_site_url" {
  description = "Propiedad de Search Console. Agregue la cuenta de servicio del agente como usuario de la propiedad"
  type        = string
  default     = ""
}

variable "owner_members" {
  description = "Principales del dueño editorial (ej. principalSet://.../group/<id-grupo-entra>)"
  type        = list(string)
  default     = []
}

variable "schedule_timezone" {
  type    = string
  default = "America/Santo_Domingo"
}

locals {
  cdn      = var.site_domain != ""
  seo_env  = { SITE_BUCKET = google_storage_bucket.site.name, GSC_SITE_URL = var.gsc_site_url }
  site_web = "programmatic-seo-${var.env}"
}

resource "google_project_service" "seo" {
  for_each           = toset(["compute.googleapis.com", "searchconsole.googleapis.com"])
  service            = each.value
  disable_on_destroy = false
}

# ---------- Sitio ----------
resource "google_storage_bucket" "site" {
  # checkov:skip=CKV_GCP_114:El sitio es público por diseño; los datos del agente viven en otro bucket con prevención de acceso público
  name                        = "${var.project_id}-${local.site_web}-site"
  location                    = var.region
  uniform_bucket_level_access = true
  public_access_prevention    = "inherited"
  force_destroy               = false

  versioning { enabled = true }
  encryption { default_kms_key_name = module.base.kms_key_id }
  website {
    main_page_suffix = "index.html"
    not_found_page   = "404.html"
  }
  lifecycle_rule {
    condition {
      num_newer_versions = 5
      with_state         = "ARCHIVED"
    }
    action { type = "Delete" }
  }
}

# Lectura pública del HTML publicado (el backend bucket de Cloud CDN sirve objetos públicos)
resource "google_storage_bucket_iam_member" "site_public" {
  # checkov:skip=CKV_GCP_28:Sitio web público; el bucket solo contiene páginas publicadas
  bucket = google_storage_bucket.site.name
  role   = "roles/storage.objectViewer"
  member = "allUsers"
}

resource "google_storage_bucket_iam_member" "site_writer" {
  bucket = google_storage_bucket.site.name
  role   = "roles/storage.objectUser"
  member = "serviceAccount:${module.base.agent_service_account}"
}

# ---------- Cloud CDN + balanceador HTTPS (solo con dominio) ----------
resource "google_compute_backend_bucket" "site" {
  count       = local.cdn ? 1 : 0
  name        = "${local.site_web}-backend"
  bucket_name = google_storage_bucket.site.name
  enable_cdn  = true
  cdn_policy {
    cache_mode        = "FORCE_CACHE_ALL"
    default_ttl       = 3600 # el ciclo diario reescribe páginas: una hora de caché sin invalidaciones
    max_ttl           = 86400
    client_ttl        = 3600
    serve_while_stale = 86400
  }
  compression_mode = "AUTOMATIC"
  custom_response_headers = [
    "Strict-Transport-Security: max-age=31536000; includeSubDomains",
    "X-Content-Type-Options: nosniff",
    "X-Frame-Options: DENY",
    "Referrer-Policy: strict-origin-when-cross-origin",
    "Content-Security-Policy: default-src 'none'; img-src 'self' data:; style-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'",
  ]
  depends_on = [google_project_service.seo]
}

resource "google_compute_global_address" "site" {
  count = local.cdn ? 1 : 0
  name  = "${local.site_web}-ip"
}

resource "google_compute_managed_ssl_certificate" "site" {
  count = local.cdn ? 1 : 0
  name  = "${local.site_web}-cert"
  managed { domains = [var.site_domain] }
}

resource "google_compute_ssl_policy" "site" {
  count           = local.cdn ? 1 : 0
  name            = "${local.site_web}-tls"
  profile         = "MODERN"
  min_tls_version = "TLS_1_2"
}

resource "google_compute_url_map" "site" {
  count           = local.cdn ? 1 : 0
  name            = "${local.site_web}-https"
  default_service = google_compute_backend_bucket.site[0].id
}

resource "google_compute_target_https_proxy" "site" {
  count            = local.cdn ? 1 : 0
  name             = "${local.site_web}-https"
  url_map          = google_compute_url_map.site[0].id
  ssl_certificates = [google_compute_managed_ssl_certificate.site[0].id]
  ssl_policy       = google_compute_ssl_policy.site[0].id
}

resource "google_compute_global_forwarding_rule" "https" {
  count                 = local.cdn ? 1 : 0
  name                  = "${local.site_web}-https"
  target                = google_compute_target_https_proxy.site[0].id
  ip_address            = google_compute_global_address.site[0].address
  port_range            = "443"
  load_balancing_scheme = "EXTERNAL_MANAGED"
}

# HTTP solo redirige a HTTPS
resource "google_compute_url_map" "redirect" {
  count = local.cdn ? 1 : 0
  name  = "${local.site_web}-http"
  default_url_redirect {
    https_redirect         = true
    redirect_response_code = "MOVED_PERMANENTLY_DEFAULT"
    strip_query            = false
  }
}

resource "google_compute_target_http_proxy" "redirect" {
  count   = local.cdn ? 1 : 0
  name    = "${local.site_web}-http"
  url_map = google_compute_url_map.redirect[0].id
}

resource "google_compute_global_forwarding_rule" "http" {
  count                 = local.cdn ? 1 : 0
  name                  = "${local.site_web}-http"
  target                = google_compute_target_http_proxy.redirect[0].id
  ip_address            = google_compute_global_address.site[0].address
  port_range            = "80"
  load_balancing_scheme = "EXTERNAL_MANAGED"
}

# ---------- Tareas programadas (mensajes al agente; usan las herramientas daily_cycle y monitor_pages) ----------
module "daily" {
  source              = "../../../../../platform/infra/terraform/modules/gcp-agent-schedule"
  name                = "seo"
  env                 = var.env
  job                 = "daily"
  region              = var.region
  reasoning_engine_id = google_vertex_ai_reasoning_engine.agent.id
  service_account     = module.base.agent_service_account
  message             = "Ejecuta daily_cycle y devuelve el resultado sin comentarios. No apruebes lotes."
  schedule            = "0 6 * * *"
  time_zone           = var.schedule_timezone
}

module "monitor" {
  source              = "../../../../../platform/infra/terraform/modules/gcp-agent-schedule"
  name                = "seo"
  env                 = var.env
  job                 = "monitor"
  region              = var.region
  reasoning_engine_id = google_vertex_ai_reasoning_engine.agent.id
  service_account     = module.base.agent_service_account
  message             = "Ejecuta monitor_pages y devuelve las propuestas sin aplicarlas."
  schedule            = "0 7 * * 1"
  time_zone           = var.schedule_timezone
}

# ---------- Dueño editorial: carpeta administrada seo/ (listar, leer y escribir dentro) ----------
resource "google_storage_managed_folder" "owner" {
  count         = length(var.owner_members) > 0 ? 1 : 0
  bucket        = module.base.bucket_name
  name          = "seo/"
  force_destroy = false
}

resource "google_storage_managed_folder_iam_member" "owner" {
  for_each       = toset(var.owner_members)
  bucket         = module.base.bucket_name
  managed_folder = google_storage_managed_folder.owner[0].name
  role           = "roles/storage.objectUser"
  member         = each.value
}

output "site_bucket" { value = google_storage_bucket.site.name }
output "site_ip" { value = one(google_compute_global_address.site[*].address) }
output "agent_service_account_for_search_console" { value = module.base.agent_service_account }
