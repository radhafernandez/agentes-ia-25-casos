# Caso 18 en Google Cloud: base común + Agent Engine (Reasoning Engine) desde código fuente.
# Antes de aplicar: make package-gcp (genera dist/gcp-source.tar.gz).

terraform {
  required_version = ">= 1.7"
  required_providers {
    google      = { source = "hashicorp/google", version = ">= 7.0, < 9.0" }
    google-beta = { source = "hashicorp/google-beta", version = ">= 7.0, < 9.0" }
  }
  # backend "gcs" {
  #   bucket = "<bucket-de-estado-terraform>"
  #   prefix = "agentes/protocol-summarizer"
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
  name       = "protocol-summarizer"
  env        = var.env

  extra_apis        = ["documentai.googleapis.com"]
  extra_agent_roles = ["roles/documentai.apiUser"]
}

resource "google_vertex_ai_reasoning_engine" "agent" {
  display_name = "protocol-summarizer-${var.env}"
  description  = "Protocol Summarizer (${var.env})"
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
        entrypoint_module = "protocol_agent.runtimes.gcp_agent_engine"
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
        name  = "FHIR_SOURCE"
        value = var.fhir_store_id == "" ? "disabled" : "gcp"
      }
      env {
        name  = "FHIR_BASE_URL"
        value = var.fhir_store_id == "" ? "" : "https://healthcare.googleapis.com/v1/${var.fhir_store_id}/fhir"
      }
      env {
        name  = "AGENT_OCR"
        value = "documentai"
      }
      env {
        name  = "DOCAI_LOCATION"
        value = module.ocr.location
      }
      env {
        name  = "DOCAI_PROCESSOR_ID"
        value = module.ocr.processor_id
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
