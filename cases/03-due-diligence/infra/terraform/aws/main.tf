# Caso 3 en AWS: base común + AgentCore Runtime con la imagen del agente.
# Orden: 1) terraform apply -target=module.base  2) make build-aws push-aws  3) terraform apply

terraform {
  required_version = ">= 1.7"
  required_providers {
    aws = { source = "hashicorp/aws", version = ">= 6.18, < 7.0" }
  }
  # Estado remoto: cree el bucket una vez y descomente.
  # backend "s3" {
  #   bucket       = "<bucket-de-estado-terraform>"
  #   key          = "agentes/due-diligence/terraform.tfstate"
  #   region       = "us-east-1"
  #   use_lockfile = true
  #   encrypt      = true
  # }
}

provider "aws" {
  region = var.region
  default_tags { tags = { case = "03-due-diligence" } }
}

module "base" {
  source              = "../../../../../platform/infra/terraform/modules/aws-agent-base"
  name                = "due-diligence"
  env                 = var.env
  model_resource_arns = var.model_resource_arns
}

resource "aws_bedrockagentcore_agent_runtime" "agent" {
  agent_runtime_name = "due_diligence_${var.env}"
  description        = "Due Diligence Assistant (${var.env})"
  role_arn           = module.base.runtime_role_arn

  agent_runtime_artifact {
    container_configuration {
      container_uri = "${module.base.ecr_repository_url}:${var.image_tag}"
    }
  }

  environment_variables = merge({
    AGENT_CLOUD               = "aws"
    AGENT_ENV                 = var.env
    AGENT_MODEL_ID            = var.model_id
    AGENT_FAST_MODEL_ID       = var.fast_model_id
    AGENT_BUCKET              = module.base.bucket_name
    BEDROCK_GUARDRAIL_ID      = module.base.guardrail_id
    BEDROCK_GUARDRAIL_VERSION = module.base.guardrail_version
    DD_OCR                    = "textract"
  }, var.extra_env)

  network_configuration {
    network_mode = "PUBLIC"
  }

  # Para que solo usuarios autenticados invoquen el agente (SSO corporativo vía OIDC):
  dynamic "authorizer_configuration" {
    for_each = var.oidc_discovery_url == "" ? [] : [1]
    content {
      custom_jwt_authorizer {
        discovery_url    = var.oidc_discovery_url
        allowed_audience = length(var.oidc_allowed_audience) > 0 ? var.oidc_allowed_audience : null
        allowed_clients  = length(var.oidc_allowed_clients) > 0 ? var.oidc_allowed_clients : null
      }
    }
  }
}

# OCR de PDFs escaneados con Amazon Textract (lectura asíncrona desde el bucket del caso)
data "aws_iam_policy_document" "textract" {
  statement {
    sid       = "TextractAsync"
    actions   = ["textract:StartDocumentTextDetection", "textract:GetDocumentTextDetection"]
    resources = ["*"] # Textract no admite permisos a nivel de recurso para estas acciones
  }
}

resource "aws_iam_role_policy" "textract" {
  name   = "textract-ocr"
  role   = element(split("/", module.base.runtime_role_arn), length(split("/", module.base.runtime_role_arn)) - 1)
  policy = data.aws_iam_policy_document.textract.json
}
