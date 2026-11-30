# Acceso de personas al agente. Modelo completo y pasos: docs/identidad.md.
# Con Workforce Identity Federation (platform/infra/terraform/identity/gcp-workforce-entra), los usuarios de Entra ID
# entran sin cuentas de Google y se autorizan por grupo:
#   principalSet://iam.googleapis.com/locations/global/workforcePools/<pool>/group/<id-objeto-del-grupo-de-entra>
# También acepta group:, user: o domain: de Cloud Identity.

variable "invoker_members" {
  description = "Principales que pueden consultar el agente (roles/aiplatform.user en el proyecto)"
  type        = list(string)
  default     = []
}

variable "invoker_read_prefixes" {
  description = "Prefijos del bucket que esos principales pueden leer (ej. salidas para descargar). Vacío: solo consultar"
  type        = list(string)
  default     = []
}

# roles/aiplatform.user aplica a todo Agent Platform del proyecto: use un proyecto por caso y ambiente en producción
resource "google_project_iam_member" "invoker" {
  for_each = toset(var.invoker_members)
  project  = var.project_id
  role     = "roles/aiplatform.user"
  member   = each.value
}

# Workforce Identity Federation: los usuarios federados consumen cuota del proyecto (gcloud config set billing/quota_project)
resource "google_project_iam_member" "invoker_quota" {
  for_each = toset(var.invoker_members)
  project  = var.project_id
  role     = "roles/serviceusage.serviceUsageConsumer"
  member   = each.value
}

resource "google_storage_bucket_iam_member" "invoker_read" {
  for_each = length(var.invoker_read_prefixes) > 0 ? toset(var.invoker_members) : toset([])
  bucket   = module.base.bucket_name
  role     = "roles/storage.objectViewer"
  member   = each.value
  condition {
    title      = "solo-salidas"
    expression = join(" || ", [for p in var.invoker_read_prefixes : "resource.name.startsWith(\"projects/_/buckets/${module.base.bucket_name}/objects/${p}\")"])
  }
}
