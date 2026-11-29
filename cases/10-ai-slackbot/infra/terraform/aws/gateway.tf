# Gateway de Slack: Lambda (imagen de contenedor) con URL de función. Slack firma cada solicitud y la
# aplicación verifica la firma; por eso la URL no usa autenticación IAM (Slack no puede firmar con SigV4).

data "aws_caller_identity" "me" {}

locals {
  gateway_name = "ai-slackbot-${var.env}-gateway"
  gateway_arn  = "arn:aws:lambda:${var.region}:${data.aws_caller_identity.me.account_id}:function:${local.gateway_name}"
}

resource "aws_secretsmanager_secret" "slack" {
  # checkov:skip=CKV2_AWS_57:Los tokens de Slack se rotan desde la configuración de la app de Slack (procedimiento en el README)
  name                    = "ai-slackbot/${var.env}/slack"
  description             = "bot_token y signing_secret de la app de Slack"
  kms_key_id              = module.base.kms_key_arn
  recovery_window_in_days = 7
}

# Valor inicial de marcador: cárguelo con aws secretsmanager put-secret-value (ver README)
resource "aws_secretsmanager_secret_version" "slack" {
  secret_id     = aws_secretsmanager_secret.slack.id
  secret_string = jsonencode({ bot_token = "CAMBIAR", signing_secret = "CAMBIAR" })
  lifecycle {
    ignore_changes = [secret_string]
  }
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
    sid       = "Models"
    actions   = ["bedrock:InvokeModel", "bedrock:InvokeModelWithResponseStream", "bedrock:Converse"]
    resources = var.model_resource_arns
  }
  statement {
    sid       = "Guardrail"
    actions   = ["bedrock:ApplyGuardrail"]
    resources = ["arn:aws:bedrock:${var.region}:${data.aws_caller_identity.me.account_id}:guardrail/${module.base.guardrail_id}"]
  }
  statement {
    sid       = "Data"
    actions   = ["s3:GetObject", "s3:PutObject", "s3:ListBucket"]
    resources = [module.base.bucket_arn, "${module.base.bucket_arn}/slackbot/*"]
  }
  statement {
    sid       = "Kms"
    actions   = ["kms:Decrypt", "kms:GenerateDataKey"]
    resources = [module.base.kms_key_arn]
  }
  statement {
    sid       = "SlackSecret"
    actions   = ["secretsmanager:GetSecretValue"]
    resources = [aws_secretsmanager_secret.slack.arn]
  }
  statement {
    sid       = "LazyListeners"
    actions   = ["lambda:InvokeFunction", "lambda:GetFunction"]
    resources = [local.gateway_arn]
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
  memory_size                    = 1024
  reserved_concurrent_executions = var.gateway_concurrency
  kms_key_arn                    = module.base.kms_key_arn
  dead_letter_config { target_arn = aws_sqs_queue.gateway_dlq.arn }
  tracing_config { mode = "Active" }
  environment {
    variables = merge({
      AGENT_CLOUD               = "aws"
      AGENT_ENV                 = var.env
      AGENT_MODEL_ID            = var.model_id
      AGENT_FAST_MODEL_ID       = var.fast_model_id
      AGENT_BUCKET              = module.base.bucket_name
      BEDROCK_GUARDRAIL_ID      = module.base.guardrail_id
      BEDROCK_GUARDRAIL_VERSION = module.base.guardrail_version
      SLACK_SECRET_ARN          = aws_secretsmanager_secret.slack.arn
    }, var.extra_env)
  }
  depends_on = [aws_cloudwatch_log_group.gateway, aws_iam_role_policy.gateway]
}

resource "aws_lambda_function_url" "gateway" {
  # checkov:skip=CKV_AWS_258:Slack no firma con SigV4; la aplicación verifica X-Slack-Signature en cada solicitud
  function_name      = aws_lambda_function.gateway.function_name
  authorization_type = "NONE"
}

variable "gateway_concurrency" {
  description = "Concurrencia reservada del gateway (también limita el costo ante picos)"
  type        = number
  default     = 20
}

output "slack_events_url" { value = "${trimsuffix(aws_lambda_function_url.gateway.function_url, "/")}/slack/events" }
output "slack_secret_arn" { value = aws_secretsmanager_secret.slack.arn }
