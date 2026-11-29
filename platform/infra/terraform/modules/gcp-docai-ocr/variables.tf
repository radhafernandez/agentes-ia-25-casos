variable "name" { type = string }
variable "env" { type = string }
variable "location" {
  description = "us o eu"
  type        = string
  default     = "us"
}
