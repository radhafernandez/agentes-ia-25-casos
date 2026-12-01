# Rol clínico: el médico firman o rechazan reportes y confirman laboratorios con scripts/clinician.py y su identidad federada.
# La firma no es herramienta ni acción del agente. Cargue config/profesionales.json (identidad -> Practitioner).
variable "clinician_members" {
  description = "Principales del equipo clínico que firma (ej. principalSet://.../group/<id-grupo-entra>)"
  type        = list(string)
  default     = []
}

# Carpetas administradas: reports/ (leer, listar y escribir) y config/ (leer el mapa de profesionales)
resource "google_storage_managed_folder" "clinician" {
  for_each      = length(var.clinician_members) > 0 ? { "reports/" = "roles/storage.objectUser", "config/" = "roles/storage.objectViewer" } : {}
  bucket        = module.base.bucket_name
  name          = each.key
  force_destroy = false
}

resource "google_storage_managed_folder_iam_member" "clinician" {
  for_each       = { for pair in setproduct(["reports/", "config/"], var.clinician_members) : "${pair[0]} ${pair[1]}" => pair }
  bucket         = module.base.bucket_name
  managed_folder = google_storage_managed_folder.clinician[each.value[0]].name
  role           = each.value[0] == "config/" ? "roles/storage.objectViewer" : "roles/storage.objectUser"
  member         = each.value[1]
}

# Crear recursos FHIR y ejecutar el paquete de la confirmación, sin actualizar ni borrar
resource "google_project_iam_custom_role" "clinician" {
  count       = length(var.clinician_members) > 0 ? 1 : 0
  role_id     = "patientReportsClinician${title(var.env)}"
  title       = "Caso 15: rol clínico (${var.env})"
  permissions = ["healthcare.fhirResources.create", "healthcare.fhirResources.get", "healthcare.fhirStores.executeBundle", "healthcare.fhirStores.get"]
}

resource "google_healthcare_fhir_store_iam_member" "clinician" {
  for_each      = toset(var.clinician_members)
  fhir_store_id = google_healthcare_fhir_store.this.id
  role          = google_project_iam_custom_role.clinician[0].id
  member        = each.value
}
