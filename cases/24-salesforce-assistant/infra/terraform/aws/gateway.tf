# Gateway del asistente (Teams, Slack o web): Lambda (imagen de contenedor) con URL de función. Cada solicitud /api/*
# trae un token de Microsoft Entra ID que la aplicación valida con el JWKS público del inquilino; las llamadas a
# Salesforce usan el token OAuth del usuario (bóveda cifrada con la llave tokens, que solo este rol puede usar).
# En producción, ponga CloudFront con AWS WAF delante (límite de tasa por IP y reglas administradas).

locals {
  gateway_name = "salesforce-assistant-${var.env}-gateway"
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
    sid       = "ListSales"
    actions   = ["s3:ListBucket"]
    resources = [module.base.bucket_arn]
    condition {
      test     = "StringLike"
      variable = "s3:prefix"
      values   = ["sf/*"]
    }
  }
  statement {
    sid       = "ReadSales"
    actions   = ["s3:GetObject"]
    resources = ["${module.base.bucket_arn}/sf/*"]
  }
  statement {
    sid       = "WriteSales"
    actions   = ["s3:PutObject", "s3:DeleteObject"]
    resources = [for p in ["proposals", "audit", "tokens", "oauth-state"] : "${module.base.bucket_arn}/sf/${p}/*"]
  }
  statement {
    sid       = "Kms"
    actions   = ["kms:Decrypt", "kms:GenerateDataKey"]
    resources = [module.base.kms_key_arn]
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
  dynamic "statement" {
    for_each = var.sf_app_requires_secret ? [1] : []
    content {
      sid       = "UserAppSecret"
      actions   = ["secretsmanager:GetSecretValue"]
      resources = [aws_secretsmanager_secret.sf_client[0].arn]
    }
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
      ENTRA_TENANT_ID           = var.entra_tenant_id
      ENTRA_AUDIENCE            = var.entra_audience
      ALLOWED_ORIGINS           = var.allowed_origins
      SF_LOGIN_URL              = var.sf_login_url
      SF_CLIENT_ID              = var.sf_client_id
      SF_REDIRECT_URI           = var.sf_redirect_uri
      SF_CLIENT_SECRET_ID       = var.sf_app_requires_secret ? aws_secretsmanager_secret.sf_client[0].arn : ""
      TOKEN_VAULT               = "aws"
      TOKEN_KMS_KEY_ID          = aws_kms_key.tokens.arn
    }, var.extra_env)
  }
  depends_on = [aws_cloudwatch_log_group.gateway, aws_iam_role_policy.gateway]
}

resource "aws_lambda_function_url" "gateway" {
  # checkov:skip=CKV_AWS_258:Teams y la web no firman con SigV4; cada solicitud /api/* exige un JWT de Entra ID validado en la aplicación y se protege con WAF en CloudFront
  function_name      = aws_lambda_function.gateway.function_name
  authorization_type = "NONE"
}

variable "gateway_concurrency" {
  description = "Concurrencia reservada del gateway (limita costo y abuso)"
  type        = number
  default     = 10
}

output "gateway_url" { value = trimsuffix(aws_lambda_function_url.gateway.function_url, "/") }
