# Gateway web del chatbot: Lambda (imagen de contenedor) con URL de función pública. La identidad del cliente
# llega como JWT del sitio o la app y la verifica la aplicación. En producción, ponga CloudFront con AWS WAF delante.

data "aws_caller_identity" "me" {}

locals {
  gateway_name = "support-chatbot-${var.env}-gateway"
}

resource "aws_secretsmanager_secret" "app" {
  # checkov:skip=CKV2_AWS_57:El secreto JWT lo emite el IdP o el sitio; se rota con su procedimiento (README)
  name                    = "support-chatbot/${var.env}/app"
  description             = "jwt_secret (si el sitio firma con HS256) y backend_api_key"
  kms_key_id              = module.base.kms_key_arn
  recovery_window_in_days = 7
}

# Valor inicial de marcador: cárguelo con aws secretsmanager put-secret-value (ver README)
resource "aws_secretsmanager_secret_version" "app" {
  secret_id     = aws_secretsmanager_secret.app.id
  secret_string = jsonencode({ jwt_secret = "CAMBIAR", backend_api_key = "" })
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
    resources = [module.base.bucket_arn, "${module.base.bucket_arn}/support/*"]
  }
  statement {
    sid       = "Kms"
    actions   = ["kms:Decrypt", "kms:GenerateDataKey"]
    resources = [module.base.kms_key_arn]
  }
  statement {
    sid       = "AppSecret"
    actions   = ["secretsmanager:GetSecretValue"]
    resources = [aws_secretsmanager_secret.app.arn]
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
      SUPPORT_SECRET_ARN        = aws_secretsmanager_secret.app.arn
      ALLOWED_ORIGINS           = var.allowed_origins
      BACKEND_URL               = var.backend_url
      JWT_JWKS_URL              = var.jwt_jwks_url
      JWT_ISSUER                = var.jwt_issuer
      JWT_AUDIENCE              = var.jwt_audience
      HANDOFF_WEBHOOK           = var.handoff_webhook
    }, var.extra_env)
  }
  depends_on = [aws_cloudwatch_log_group.gateway, aws_iam_role_policy.gateway]
}

resource "aws_lambda_function_url" "gateway" {
  # checkov:skip=CKV_AWS_258:Endpoint público de chat para clientes; la identidad se verifica con JWT en la aplicación y se protege con WAF en CloudFront
  function_name      = aws_lambda_function.gateway.function_name
  authorization_type = "NONE"
}

variable "gateway_concurrency" {
  description = "Concurrencia reservada del gateway (limita costo y abuso)"
  type        = number
  default     = 20
}

output "chat_url" { value = trimsuffix(aws_lambda_function_url.gateway.function_url, "/") }
output "app_secret_arn" { value = aws_secretsmanager_secret.app.arn }

variable "allowed_origins" {
  description = "Orígenes permitidos para CORS (sitio web de la empresa), separados por coma"
  type        = string
  default     = ""
}

variable "backend_url" {
  description = "API de pedidos y casos (vacío: datos de demostración en el almacenamiento)"
  type        = string
  default     = ""
}

variable "jwt_jwks_url" {
  description = "JWKS del proveedor de identidad para validar JWT RS256 (vacío: HS256 con jwt-secret)"
  type        = string
  default     = ""
}

variable "jwt_issuer" {
  description = "Emisor (iss) esperado en los JWT del IdP cuando se usa jwt_jwks_url (vacío: no se valida; configúrelo en producción)"
  type        = string
  default     = ""
}

variable "jwt_audience" {
  description = "Audiencia (aud) esperada en los JWT (vacío: no se valida; configúrela en producción)"
  type        = string
  default     = ""
}

variable "handoff_webhook" {
  description = "Webhook del centro de contacto para traspasos (Amazon Connect, CCAI, Dynamics 365 Contact Center, Zendesk)"
  type        = string
  default     = ""
}
