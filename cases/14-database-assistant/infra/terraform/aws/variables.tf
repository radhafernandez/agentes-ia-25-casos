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

# ---------- red ----------
variable "vpc_id" {
  description = "VPC existente. Vacío = se crea una VPC privada con endpoints"
  type        = string
  default     = ""
}

variable "subnet_ids" {
  description = "Subredes privadas de la VPC existente (en zonas soportadas por AgentCore)"
  type        = list(string)
  default     = []
}

variable "vpc_cidr" {
  type    = string
  default = "10.40.0.0/20"
}

variable "zone_ids" {
  description = "IDs de zona soportados por AgentCore en modo VPC en la región (se usan las dos primeras disponibles)"
  type        = list(string)
  default     = ["use1-az1", "use1-az2", "use1-az4"]
}

# ---------- base de datos ----------
variable "create_database" {
  description = "Crear Aurora PostgreSQL de ejemplo. false = usar una base existente (db_host, db_resource_id, existing_db_cidr)"
  type        = bool
  default     = true
}

variable "db_name" {
  type    = string
  default = "distribuidora"
}

variable "db_user" {
  description = "Usuario de solo lectura del agente, con GRANT rds_iam (lo crea scripts/seed.py)"
  type        = string
  default     = "agent_ro"
}

variable "db_engine_version" {
  type    = string
  default = "16.6"
}

variable "db_min_acu" {
  type    = number
  default = 0.5
}

variable "db_max_acu" {
  type    = number
  default = 4
}

variable "deletion_protection" {
  type    = bool
  default = true
}

variable "db_host" {
  description = "Host de una base existente (réplica de lectura recomendada) cuando create_database = false"
  type        = string
  default     = ""
}

variable "db_resource_id" {
  description = "DbiResourceId o DbClusterResourceId de la base existente (para la política rds-db:connect)"
  type        = string
  default     = ""
}

variable "existing_db_cidr" {
  description = "CIDR de la base existente para la regla de salida del agente"
  type        = string
  default     = "10.0.0.0/8"
}
