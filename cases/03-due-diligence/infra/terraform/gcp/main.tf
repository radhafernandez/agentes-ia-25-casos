# Caso 3 en Google Cloud: base común + Agent Engine (Reasoning Engine) desde código fuente.
# Antes de aplicar: make package-gcp (genera dist/gcp-source.tar.gz).

terraform {
  required_version = ">= 1.7"
  required_providers {
    google      = { source = "hashicorp/google", version = ">= 7.0, < 9.0" }
    google-beta = { source = "hashicorp/google-beta", version = ">= 7.0, < 9.0" }
  }
  # backend "gcs" {
  #   bucket = "<bucket-de-estado-terraform>"
  #   prefix = "agentes/due-diligence"
  # }
}

provider "google" {
  project = var.project_id
  region  = var.region
}

provider "google-beta" {
  project = var.project_id
  region  = var.region
}

module "base" {
  source     = "../../../../../platform/infra/terraform/modules/gcp-agent-base"
  project_id = var.project_id
  region     = var.region
  name       = "due-diligence"
  env        = var.env

  extra_apis        = ["documentai.googleapis.com"]
  extra_agent_roles = ["roles/documentai.apiUser"]
}

# OCR para PDFs escaneados del data room. Document AI usa ubicaciones multirregión (us, eu), así que
# la clave CMEK se crea en esa misma ubicación (la del módulo base es regional).
data "google_project" "this" {}

resource "google_kms_key_ring" "docai" {
  name     = "due-diligence-docai-${var.env}"
  location = var.docai_location
}

resource "google_kms_crypto_key" "docai" {
  name            = "docai"
  key_ring        = google_kms_key_ring.docai.id
  rotation_period = "7776000s"
  lifecycle {
    prevent_destroy = true
  }
}

# Agente de servicio de Document AI (Document AI Core Service Agent)
resource "google_kms_crypto_key_iam_member" "docai" {
  crypto_key_id = google_kms_crypto_key.docai.id
  role          = "roles/cloudkms.cryptoKeyEncrypterDecrypter"
  member        = "serviceAccount:service-${data.google_project.this.number}@gcp-sa-prod-dai-core.iam.gserviceaccount.com"
  depends_on    = [module.base]
}

resource "google_document_ai_processor" "ocr" {
  location     = var.docai_location
  display_name = "due-diligence-ocr-${var.env}"
  type         = "OCR_PROCESSOR"
  kms_key_name = google_kms_crypto_key.docai.id
  depends_on   = [google_kms_crypto_key_iam_member.docai]
}

resource "google_vertex_ai_reasoning_engine" "agent" {
  display_name = "due-diligence-${var.env}"
  description  = "Due Diligence Assistant (${var.env})"
  region       = var.region

  encryption_spec {
    kms_key_name = module.base.kms_key_id
  }

  spec {
    agent_framework = "google-adk"
    service_account = module.base.agent_service_account

    source_code_spec {
      inline_source {
        source_archive = filebase64("${path.module}/../../../dist/gcp-source.tar.gz")
      }
      python_spec {
        entrypoint_module = "dd_agent.runtimes.gcp_agent_engine"
        entrypoint_object = "root_agent"
        requirements_file = "requirements.txt"
        version           = "3.12"
      }
    }

    deployment_spec {
      min_instances = var.env == "prod" ? 1 : 0
      max_instances = 5
      env {
        name  = "AGENT_CLOUD"
        value = "gcp"
      }
      env {
        name  = "AGENT_ENV"
        value = var.env
      }
      env {
        name  = "AGENT_MODEL_ID"
        value = var.model_id
      }
      env {
        name  = "AGENT_FAST_MODEL_ID"
        value = var.fast_model_id
      }
      env {
        name  = "AGENT_BUCKET"
        value = module.base.bucket_name
      }
      env {
        name  = "AGENT_MODEL_LOCATION" # GOOGLE_CLOUD_LOCATION la reserva Agent Engine
        value = var.model_location == "" ? var.region : var.model_location
      }
      env {
        name  = "DD_OCR"
        value = "documentai"
      }
      env {
        name  = "DOCAI_LOCATION"
        value = var.docai_location
      }
      env {
        name  = "DOCAI_PROCESSOR_ID"
        value = google_document_ai_processor.ocr.name
      }
      dynamic "env" {
        for_each = var.extra_env
        content {
          name  = env.key
          value = env.value
        }
      }
    }
  }
}
