# Gateway del asistente (Teams, Copilot Studio o web): Lambda (imagen de contenedor) con URL de función. Cada solicitud
# /api/* trae un token de Microsoft Entra ID emitido para el recurso de Snowflake; la aplicación lo valida con el JWKS
# público del inquilino y lo reenvía a Cortex Agents, donde Snowflake aplica el usuario, el rol y el acceso por fila.
# El gateway no llama modelos ni guarda secretos de Snowflake. En producción, ponga CloudFront con AWS WAF delante.

locals {
  gateway_name = "snowflake-sales-${var.env}-gateway"
}

resource "aws_iam_role" "gateway" {
  name = local.gateway_name
  assume_role_policy = jsonencode({
    Version   = "2012-10-17"
    Statement = [{ Effect = "Allow", Action = "sts:AssumeRole", Principal = { Service = "lambda.amazonaws.com" } }]
  })
}

resource "aws_cloudwatch_log_group" "gateway" {
  name              = "/aws/lambda/${local.gateway_name}"
  retention_in_days = 365
  kms_key_id        = module.base.kms_key_arn
}

resource "aws_sqs_queue" "gateway_dlq" {
  name              = "${local.gateway_name}-dlq"
  kms_master_key_id = module.base.kms_key_arn
}

data "aws_iam_policy_document" "gateway" {
  statement {
    sid       = "ListSnow"
    actions   = ["s3:ListBucket"]
    resources = [module.base.bucket_arn]
    condition {
      test     = "StringLike"
      variable = "s3:prefix"
      values   = ["snow/*"]
    }
  }
  statement {
    sid       = "ReadSnow"
    actions   = ["s3:GetObject"]
    resources = ["${module.base.bucket_arn}/snow/*"]
  }
  statement {
    sid       = "WriteSnow"
    actions   = ["s3:PutObject"]
    resources = [for p in ["requests", "audit", "feedback", "actions"] : "${module.base.bucket_arn}/snow/${p}/*"]
  }
  statement {
    sid       = "Kms"
    actions   = ["kms:Decrypt", "kms:GenerateDataKey"]
    resources = [module.base.kms_key_arn]
  }
  statement {
    sid       = "TeamsWebhooks"
    actions   = ["secretsmanager:GetSecretValue"]
    resources = [aws_secretsmanager_secret.teams_webhooks.arn]
  }
  statement {
    sid       = "Logs"
    actions   = ["logs:CreateLogStream", "logs:PutLogEvents"]
    resources = ["${aws_cloudwatch_log_group.gateway.arn}:*"]
  }
  statement {
    sid       = "Dlq"
    actions   = ["sqs:SendMessage"]
    resources = [aws_sqs_queue.gateway_dlq.arn]
  }
  statement {
    sid       = "XRay"
    actions   = ["xray:PutTraceSegments", "xray:PutTelemetryRecords"]
    resources = ["*"] # X-Ray no admite permisos a nivel de recurso
  }
}

resource "aws_iam_role_policy" "gateway" {
  role   = aws_iam_role.gateway.id
  policy = data.aws_iam_policy_document.gateway.json
}

resource "aws_lambda_function" "gateway" {
  function_name                  = local.gateway_name
  role                           = aws_iam_role.gateway.arn
  package_type                   = "Image"
  image_uri                      = "${module.base.ecr_repository_url}:gateway-${var.image_tag}"
  architectures                  = ["arm64"]
  timeout                        = 120
  memory_size                    = 512
  reserved_concurrent_executions = var.gateway_concurrency
  kms_key_arn                    = module.base.kms_key_arn
  dead_letter_config { target_arn = aws_sqs_queue.gateway_dlq.arn }
  tracing_config { mode = "Active" }
  environment {
    variables = {
      AGENT_CLOUD              = "aws"
      AGENT_ENV                = var.env
      AGENT_BUCKET             = module.base.bucket_name
      ENTRA_TENANT_ID          = var.entra_tenant_id
      ENTRA_AUDIENCE           = var.snowflake_app_id_uri
      SNOWFLAKE_SCOPE          = var.snowflake_scope
      SNOWFLAKE_ACCOUNT_URL    = local.snowflake_account_url
      ALLOWED_ORIGINS          = var.allowed_origins
      TEAMS_WEBHOOKS_SECRET_ID = aws_secretsmanager_secret.teams_webhooks.arn
    }
  }
  depends_on = [aws_cloudwatch_log_group.gateway, aws_iam_role_policy.gateway]
}

resource "aws_lambda_function_url" "gateway" {
  # checkov:skip=CKV_AWS_258:Teams y la web no firman con SigV4; cada solicitud /api/* exige un JWT de Entra ID validado en la aplicación (y otra vez en Snowflake) y se protege con WAF en CloudFront
  function_name      = aws_lambda_function.gateway.function_name
  authorization_type = "NONE"
}

variable "gateway_concurrency" {
  description = "Concurrencia reservada del gateway (limita costo y abuso)"
  type        = number
  default     = 10
}

output "gateway_url" { value = trimsuffix(aws_lambda_function_url.gateway.function_url, "/") }
