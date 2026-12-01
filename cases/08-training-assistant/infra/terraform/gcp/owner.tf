# Dueño del contenido: publica cursos con scripts/owner.py usando su identidad federada (el agente no puede).
variable "owner_members" {
  description = "Principales que publican cursos (ej. principalSet://.../group/<id-grupo-entra>)"
  type        = list(string)
  default     = []
}

# Carpeta administrada: el rol permite listar, leer y escribir dentro (una condición por prefijo no autoriza listar)
resource "google_storage_managed_folder" "owner" {
  count         = length(var.owner_members) > 0 ? 1 : 0
  bucket        = module.base.bucket_name
  name          = "training/courses/"
  force_destroy = false
}

resource "google_storage_managed_folder_iam_member" "owner" {
  for_each       = toset(var.owner_members)
  bucket         = module.base.bucket_name
  managed_folder = google_storage_managed_folder.owner[0].name
  role           = "roles/storage.objectUser"
  member         = each.value
}
