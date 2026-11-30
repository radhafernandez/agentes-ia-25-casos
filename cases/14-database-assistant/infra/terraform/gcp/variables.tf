variable "project_id" { type = string }

variable "region" {
  type    = string
  default = "us-central1"
}

variable "env" {
  type    = string
  default = "dev"
}

variable "model_id" {
  description = "ID del modelo principal en Model Garden (ej. el Gemini Pro vigente o un Claude disponible en Agent Platform)"
  type        = string
}

variable "fast_model_id" {
  description = "ID del modelo rápido (ej. el Gemini Flash vigente)"
  type        = string
}

variable "extra_env" {
  description = "Variables de entorno adicionales del caso"
  type        = map(string)
  default     = {}
}

# ---------- base de datos ----------
variable "create_database" {
  description = "Crear Cloud SQL de ejemplo. false = usar una instancia existente (db_instance_connection_name)"
  type        = bool
  default     = true
}

variable "db_name" {
  type    = string
  default = "distribuidora"
}

variable "db_tier" {
  type    = string
  default = "db-custom-1-3840"
}

variable "deletion_protection" {
  type    = bool
  default = true
}

variable "db_instance_connection_name" {
  description = "<proyecto>:<región>:<instancia> de una instancia existente cuando create_database = false"
  type        = string
  default     = ""
}

variable "db_ip_type" {
  description = "public (conector con mTLS) o private (requiere PSC-I en el Agent Engine)"
  type        = string
  default     = "public"
}

variable "model_location" {
  description = "Región de los modelos si difiere de region (ej. global para modelos que solo se ofrecen en el endpoint global)"
  type        = string
  default     = ""
}
