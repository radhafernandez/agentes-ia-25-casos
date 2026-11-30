variable "organization_id" {
  description = "Id numérico de la organización de Google Cloud (gcloud organizations list)"
  type        = string
}

variable "entra_tenant_id" {
  description = "Id del inquilino de Microsoft Entra ID"
  type        = string
}

variable "entra_group_object_ids" {
  description = "Grupos de seguridad de Entra ID que pueden iniciar sesión en Google Cloud (ids de objeto)"
  type        = list(string)
}

variable "pool_id" {
  description = "Id del workforce pool (4 a 61 caracteres, minúsculas, dígitos y guiones)"
  type        = string
  default     = "entra-personal"
}

variable "provider_id" {
  type    = string
  default = "entra-oidc"
}

variable "app_display_name" {
  description = "Nombre de la aplicación en Entra ID"
  type        = string
  default     = "Google Cloud (Workforce Identity Federation)"
}

variable "session_duration" {
  description = "Duración de la sesión federada (máximo 43200s)"
  type        = string
  default     = "28800s"
}
