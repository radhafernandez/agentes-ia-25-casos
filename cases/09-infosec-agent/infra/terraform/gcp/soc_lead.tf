# Líder del SOC: aprueba o rechaza la contención propuesta con scripts/soc_lead.py y su identidad federada.
variable "soc_lead_members" {
  description = "Principales de los líderes del SOC (ej. principalSet://.../group/<id-grupo-entra>)"
  type        = list(string)
  default     = []
}

# Carpeta administrada: el rol permite listar, leer y escribir dentro (una condición por prefijo no autoriza listar)
resource "google_storage_managed_folder" "soc_lead" {
  count         = length(var.soc_lead_members) > 0 ? 1 : 0
  bucket        = module.base.bucket_name
  name          = "security/incidents/"
  force_destroy = false
}

resource "google_storage_managed_folder_iam_member" "soc_lead" {
  for_each       = toset(var.soc_lead_members)
  bucket         = module.base.bucket_name
  managed_folder = google_storage_managed_folder.soc_lead[0].name
  role           = "roles/storage.objectUser"
  member         = each.value
}
