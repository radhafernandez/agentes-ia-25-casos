# Caso 16 en AWS: base común + Transcribe Call Analytics + AgentCore Runtime con la imagen del agente.
# Orden: 1) terraform apply -target=module.base  2) make build-aws push-aws  3) terraform apply

terraform {
  required_version = ">= 1.7"
  required_providers {
    aws = { source = "hashicorp/aws", version = ">= 6.18, < 7.0" }
  }
  # Estado remoto: cree el bucket una vez y descomente.
  # backend "s3" {
  #   bucket       = "<bucket-de-estado-terraform>"
  #   key          = "agentes/call-center-qa/terraform.tfstate"
  #   region       = "us-east-1"
  #   use_lockfile = true
  #   encrypt      = true
  # }
}

provider "aws" {
  region = var.region
  default_tags { tags = { case = "16-call-center-qa" } }
}

module "base" {
  source              = "../../../../../platform/infra/terraform/modules/aws-agent-base"
  name                = "call-center-qa"
  env                 = var.env
  model_resource_arns = var.model_resource_arns
}

resource "aws_bedrockagentcore_agent_runtime" "agent" {
  agent_runtime_name = "call_center_qa_${var.env}"
  description        = "Call Center QA Agent (${var.env})"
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
    QA_TRANSCRIBE             = "aws"
    QA_LANGUAGE               = var.qa_language
    QA_AUDIO_URI_PREFIX       = "s3://${module.base.bucket_name}"
    QA_RAW_URI_PREFIX         = "s3://${module.base.bucket_name}"
    TRANSCRIBE_ROLE_ARN       = aws_iam_role.transcribe.arn
    TRANSCRIBE_KMS_KEY_ID     = module.base.kms_key_arn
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
