# Supervisor de operaciones: aprueba o rechaza el horario propuesto con scripts/supervisor.py y su identidad federada.
variable "supervisor_members" {
  description = "Principales de los supervisores de operaciones (ej. principalSet://.../group/<id-grupo-entra>)"
  type        = list(string)
  default     = []
}

# Carpeta administrada: el rol permite listar, leer y escribir dentro (una condición por prefijo no autoriza listar)
resource "google_storage_managed_folder" "supervisor" {
  count         = length(var.supervisor_members) > 0 ? 1 : 0
  bucket        = module.base.bucket_name
  name          = "staffing/schedules/"
  force_destroy = false
}

resource "google_storage_managed_folder_iam_member" "supervisor" {
  for_each       = toset(var.supervisor_members)
  bucket         = module.base.bucket_name
  managed_folder = google_storage_managed_folder.supervisor[0].name
  role           = "roles/storage.objectUser"
  member         = each.value
}
