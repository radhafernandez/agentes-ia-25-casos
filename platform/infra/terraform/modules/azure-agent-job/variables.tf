variable "name" { type = string }
variable "env" { type = string }
variable "job" { type = string }
variable "location" { type = string }
variable "resource_group_name" { type = string }
variable "log_analytics_workspace_id" { type = string }
variable "acr_id" { type = string }
variable "acr_login_server" { type = string }
variable "image" { type = string }
variable "identity_id" { type = string }
variable "identity_principal_id" { type = string }
variable "command" {
  description = "Ej. [\"python\", \"-m\", \"agentkit.jobs\", \"filings_agent\", \"batch_extract\"]"
  type        = list(string)
}
variable "environment" {
  description = "Variables de entorno del contenedor (incluya AZURE_CLIENT_ID de la identidad)"
  type        = map(string)
}
variable "cron" {
  description = "Cron en UTC"
  type        = string
}
variable "timeout_seconds" {
  type    = number
  default = 1800
}
variable "container_app_environment_id" {
  description = "Entorno existente (de otro trabajo del caso); vacío para crearlo"
  type        = string
  default     = ""
}
variable "create_acr_pull" {
  description = "false en el segundo trabajo del caso (la asignación AcrPull ya existe)"
  type        = bool
  default     = true
}
