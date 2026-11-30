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

# Lectura por prefijo con carpetas administradas: una condición sobre el nombre del objeto no autoriza listar (la
# operación de listado se evalúa sobre el bucket); el rol en la carpeta administrada sí permite listar y leer dentro.
resource "google_storage_managed_folder" "invoker_read" {
  for_each      = length(var.invoker_members) > 0 ? toset(var.invoker_read_prefixes) : toset([])
  bucket        = module.base.bucket_name
  name          = endswith(each.value, "/") ? each.value : "${each.value}/"
  force_destroy = false
}

resource "google_storage_managed_folder_iam_member" "invoker_read" {
  for_each       = { for pair in setproduct(var.invoker_read_prefixes, var.invoker_members) : "${pair[0]} ${pair[1]}" => pair }
  bucket         = module.base.bucket_name
  managed_folder = google_storage_managed_folder.invoker_read[each.value[0]].name
  role           = "roles/storage.objectViewer"
  member         = each.value[1]
}
