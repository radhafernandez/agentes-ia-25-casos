variable "region" {
  type    = string
  default = "us-east-1"
}

variable "env" {
  type    = string
  default = "dev"
}

variable "image_tag" {
  description = "Tag de la imagen publicada en ECR (make push-aws)"
  type        = string
  default     = "local"
}

variable "model_id" {
  description = "Perfil de inferencia del modelo principal (aws bedrock list-inference-profiles)"
  type        = string
}

variable "fast_model_id" {
  description = "Perfil de inferencia del modelo rápido para extracción"
  type        = string
}

variable "model_resource_arns" {
  description = "ARNs de los perfiles de inferencia y modelos fundacionales que el agente puede invocar"
  type        = list(string)
}

variable "extra_env" {
  description = "Variables de entorno adicionales del caso (ver .env.example)"
  type        = map(string)
  default     = {}
}

variable "oidc_discovery_url" {
  description = "URL de descubrimiento OIDC del IdP corporativo (Entra ID, Okta, Cognito). Vacío = autenticación IAM"
  type        = string
  default     = ""
}

variable "oidc_allowed_clients" {
  type    = list(string)
  default = []
}

# ---------- FHIR ----------
variable "create_datastore" {
  description = "Crear un almacén HealthLake. false = usar uno existente (fhir_datastore_arn y fhir_base_url)"
  type        = bool
  default     = true
}

variable "fhir_datastore_arn" {
  type    = string
  default = ""
}

variable "fhir_base_url" {
  description = "https://healthlake.<región>.amazonaws.com/datastore/<id>/r4"
  type        = string
  default     = ""
}

variable "previsit_practitioners" {
  description = "IDs FHIR de los profesionales cuya agenda recibe resumen previo cada noche"
  type        = list(string)
  default     = ["dr-medina"]
}
