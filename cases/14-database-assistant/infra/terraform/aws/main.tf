# Caso 14 en AWS: base común + red privada + Aurora PostgreSQL + AgentCore Runtime en modo VPC.
# Orden: 1) terraform apply -target=module.base  2) make build-aws push-aws  3) terraform apply  4) scripts/seed.py rds-data

terraform {
  required_version = ">= 1.7"
  required_providers {
    aws = { source = "hashicorp/aws", version = ">= 6.18, < 7.0" }
  }
  # Estado remoto: cree el bucket una vez y descomente.
  # backend "s3" {
  #   bucket       = "<bucket-de-estado-terraform>"
  #   key          = "agentes/database-assistant/terraform.tfstate"
  #   region       = "us-east-1"
  #   use_lockfile = true
  #   encrypt      = true
  # }
}

provider "aws" {
  region = var.region
  default_tags { tags = { case = "14-database-assistant" } }
}

module "base" {
  source              = "../../../../../platform/infra/terraform/modules/aws-agent-base"
  name                = "database-assistant"
  env                 = var.env
  model_resource_arns = var.model_resource_arns
}

resource "aws_bedrockagentcore_agent_runtime" "agent" {
  agent_runtime_name = "database_assistant_${var.env}"
  description        = "Database Assistant for PostgreSQL (${var.env})"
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
    AGENT_DB                  = "aws"
    DB_HOST                   = local.db_host
    DB_PORT                   = "5432"
    DB_NAME                   = var.db_name
    DB_USER                   = var.db_user
  }, var.extra_env)

  # El runtime corre dentro de la VPC para llegar a la base privada (network.tf)
  network_configuration {
    network_mode = "VPC"
    network_mode_config {
      subnets         = local.subnet_ids
      security_groups = [aws_security_group.agent.id]
    }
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
