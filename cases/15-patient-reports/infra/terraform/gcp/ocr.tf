# OCR de informes de laboratorio escaneados con Document AI (procesador con CMEK en ubicación multirregión).

module "ocr" {
  source     = "../../../../../platform/infra/terraform/modules/gcp-docai-ocr"
  name       = "reports"
  env        = var.env
  location   = var.docai_location
  depends_on = [module.base]
}

variable "docai_location" {
  type    = string
  default = "us"
}
