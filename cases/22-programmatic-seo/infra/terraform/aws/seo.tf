# Caso 22 en AWS: sitio estático (S3 privado + CloudFront con OAC), escritura del agente en el sitio, Search Console,
# tareas programadas (ciclo diario y monitoreo semanal) y rol del dueño editorial.
# Antes del apply completo: make package-scheduler-aws

variable "site_domain" {
  description = "Dominio del sitio (ej. www.portal.example). Vacío: se usa el dominio *.cloudfront.net (solo pruebas)"
  type        = string
  default     = ""
}

variable "acm_certificate_arn" {
  description = "Certificado de ACM en us-east-1 para site_domain (obligatorio si site_domain no está vacío)"
  type        = string
  default     = ""
}

variable "waf_web_acl_arn" {
  description = "Web ACL de AWS WAF (alcance CLOUDFRONT) para el sitio; recomendado en prod"
  type        = string
  default     = ""
}

variable "cdn_log_bucket_domain" {
  description = "Bucket de logs estándar de CloudFront (ej. logs-123.s3.amazonaws.com); obligatorio en prod"
  type        = string
  default     = ""
}

variable "gsc_site_url" {
  description = "Propiedad de Search Console (ej. sc-domain:portal.example o https://www.portal.example/). Vacío: CSV"
  type        = string
  default     = ""
}

variable "schedule_timezone" {
  description = "Zona horaria de las tareas programadas"
  type        = string
  default     = "America/Santo_Domingo"
}

locals {
  site_name = "programmatic-seo-${var.env}-site-${data.aws_caller_identity.current.account_id}"
  seo_env = merge(
    { SITE_BUCKET = aws_s3_bucket.site.bucket, GSC_SITE_URL = var.gsc_site_url },
    var.gsc_site_url == "" ? {} : { GSC_CREDENTIALS_SECRET_ID = aws_secretsmanager_secret.gsc[0].arn },
  )
}

data "aws_caller_identity" "current" {}

check "dominio_con_certificado" {
  assert {
    condition     = var.site_domain == "" || var.acm_certificate_arn != ""
    error_message = "site_domain requiere acm_certificate_arn (certificado de ACM en us-east-1)."
  }
}

# ---------- Sitio: bucket privado, solo CloudFront lee ----------
resource "aws_s3_bucket" "site" {
  # checkov:skip=CKV_AWS_145:Contenido público por diseño (HTML publicado); SSE-S3 evita dar a CloudFront acceso a la llave KMS de los datos del agente
  bucket = local.site_name
}

resource "aws_s3_bucket_public_access_block" "site" {
  bucket                  = aws_s3_bucket.site.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_ownership_controls" "site" {
  bucket = aws_s3_bucket.site.id
  rule { object_ownership = "BucketOwnerEnforced" }
}

resource "aws_s3_bucket_versioning" "site" {
  bucket = aws_s3_bucket.site.id
  versioning_configuration { status = "Enabled" }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "site" {
  bucket = aws_s3_bucket.site.id
  rule {
    apply_server_side_encryption_by_default { sse_algorithm = "AES256" }
  }
}

resource "aws_s3_bucket_lifecycle_configuration" "site" {
  bucket = aws_s3_bucket.site.id
  rule {
    id     = "versiones-anteriores"
    status = "Enabled"
    filter {}
    noncurrent_version_expiration { noncurrent_days = 30 }
    abort_incomplete_multipart_upload { days_after_initiation = 1 }
  }
}

data "aws_iam_policy_document" "site" {
  statement {
    sid       = "CloudFrontRead"
    actions   = ["s3:GetObject"]
    resources = ["${aws_s3_bucket.site.arn}/*"]
    principals {
      type        = "Service"
      identifiers = ["cloudfront.amazonaws.com"]
    }
    condition {
      test     = "StringEquals"
      variable = "AWS:SourceArn"
      values   = [aws_cloudfront_distribution.site.arn]
    }
  }
  statement {
    sid       = "DenyInsecureTransport"
    effect    = "Deny"
    actions   = ["s3:*"]
    resources = [aws_s3_bucket.site.arn, "${aws_s3_bucket.site.arn}/*"]
    principals {
      type        = "*"
      identifiers = ["*"]
    }
    condition {
      test     = "Bool"
      variable = "aws:SecureTransport"
      values   = ["false"]
    }
  }
}

resource "aws_s3_bucket_policy" "site" {
  bucket     = aws_s3_bucket.site.id
  policy     = data.aws_iam_policy_document.site.json
  depends_on = [aws_s3_bucket_public_access_block.site]
}

# ---------- CloudFront ----------
resource "aws_cloudfront_origin_access_control" "site" {
  name                              = "programmatic-seo-${var.env}"
  origin_access_control_origin_type = "s3"
  signing_behavior                  = "always"
  signing_protocol                  = "sigv4"
}

# /ruta/ -> /ruta/index.html y /ruta -> 301 /ruta/ (S3 con OAC no resuelve documentos índice)
resource "aws_cloudfront_function" "index" {
  name    = "programmatic-seo-${var.env}-index"
  runtime = "cloudfront-js-2.0"
  publish = true
  code    = <<-EOT
    function handler(event) {
      var req = event.request;
      var uri = req.uri;
      if (uri.endsWith('/')) { req.uri = uri + 'index.html'; return req; }
      if (uri.split('/').pop().indexOf('.') === -1) {
        return { statusCode: 301, statusDescription: 'Moved Permanently', headers: { location: { value: uri + '/' } } };
      }
      return req;
    }
  EOT
}

resource "aws_cloudfront_cache_policy" "site" {
  name        = "programmatic-seo-${var.env}"
  default_ttl = 3600 # el ciclo diario reescribe páginas: una hora de caché sin invalidaciones
  max_ttl     = 86400
  min_ttl     = 0
  parameters_in_cache_key_and_forwarded_to_origin {
    enable_accept_encoding_brotli = true
    enable_accept_encoding_gzip   = true
    cookies_config { cookie_behavior = "none" }
    headers_config { header_behavior = "none" }
    query_strings_config { query_string_behavior = "none" }
  }
}

resource "aws_cloudfront_response_headers_policy" "site" {
  # checkov:skip=CKV_AWS_259:HSTS de un año con subdominios; preload es una decisión del dueño del dominio (lista de navegadores)
  name = "programmatic-seo-${var.env}"
  security_headers_config {
    strict_transport_security {
      access_control_max_age_sec = 31536000
      include_subdomains         = true
      preload                    = false
      override                   = true
    }
    content_type_options { override = true }
    frame_options {
      frame_option = "DENY"
      override     = true
    }
    referrer_policy {
      referrer_policy = "strict-origin-when-cross-origin"
      override        = true
    }
    content_security_policy {
      content_security_policy = "default-src 'none'; img-src 'self' data:; style-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
      override                = true
    }
  }
}

resource "aws_cloudfront_distribution" "site" {
  # checkov:skip=CKV_AWS_374:Sitio público para buscadores y compradores de cualquier país: sin restricción geográfica
  # checkov:skip=CKV_AWS_310:Un solo origen; la disponibilidad la da S3 (sin origen secundario)
  # checkov:skip=CKV_AWS_68:WAF opcional por variable waf_web_acl_arn (recomendado en prod)
  # checkov:skip=CKV2_AWS_47:La Web ACL se administra fuera del caso (waf_web_acl_arn) e incluye las reglas administradas
  # checkov:skip=CKV_AWS_86:Logs por variable cdn_log_bucket_domain (obligatoria en prod)
  # checkov:skip=CKV_AWS_174:Con certificado propio se exige TLSv1.2_2021; el certificado por defecto solo en pruebas
  # checkov:skip=CKV2_AWS_42:Certificado propio por variable acm_certificate_arn (obligatorio con dominio)
  enabled             = true
  is_ipv6_enabled     = true
  comment             = "Programmatic SEO (${var.env})"
  default_root_object = "index.html"
  price_class         = "PriceClass_100"
  aliases             = var.site_domain == "" ? [] : [var.site_domain]
  web_acl_id          = var.waf_web_acl_arn == "" ? null : var.waf_web_acl_arn

  origin {
    domain_name              = aws_s3_bucket.site.bucket_regional_domain_name
    origin_id                = "site"
    origin_access_control_id = aws_cloudfront_origin_access_control.site.id
  }

  default_cache_behavior {
    target_origin_id           = "site"
    viewer_protocol_policy     = "redirect-to-https"
    allowed_methods            = ["GET", "HEAD"]
    cached_methods             = ["GET", "HEAD"]
    compress                   = true
    cache_policy_id            = aws_cloudfront_cache_policy.site.id
    response_headers_policy_id = aws_cloudfront_response_headers_policy.site.id
    function_association {
      event_type   = "viewer-request"
      function_arn = aws_cloudfront_function.index.arn
    }
  }

  custom_error_response {
    error_code            = 403 # S3 responde 403 a lo que no existe cuando no hay ListBucket
    response_code         = 404
    response_page_path    = "/404.html"
    error_caching_min_ttl = 60
  }

  dynamic "logging_config" {
    for_each = var.cdn_log_bucket_domain == "" ? [] : [1]
    content {
      bucket          = var.cdn_log_bucket_domain
      include_cookies = false
      prefix          = "programmatic-seo/${var.env}/"
    }
  }

  restrictions {
    geo_restriction { restriction_type = "none" }
  }

  viewer_certificate {
    cloudfront_default_certificate = var.acm_certificate_arn == ""
    acm_certificate_arn            = var.acm_certificate_arn == "" ? null : var.acm_certificate_arn
    ssl_support_method             = var.acm_certificate_arn == "" ? null : "sni-only"
    minimum_protocol_version       = var.acm_certificate_arn == "" ? "TLSv1" : "TLSv1.2_2021"
  }
}

# ---------- El agente escribe el sitio (y nada más fuera de su bucket) ----------
data "aws_iam_policy_document" "site_writer" {
  statement {
    sid       = "WriteSite"
    actions   = ["s3:PutObject", "s3:GetObject", "s3:DeleteObject"]
    resources = ["${aws_s3_bucket.site.arn}/*"]
  }
  statement {
    sid       = "ListSite"
    actions   = ["s3:ListBucket"]
    resources = [aws_s3_bucket.site.arn]
  }
  dynamic "statement" {
    for_each = var.gsc_site_url == "" ? [] : [1]
    content {
      sid       = "SearchConsoleSecret"
      actions   = ["secretsmanager:GetSecretValue"]
      resources = [aws_secretsmanager_secret.gsc[0].arn]
    }
  }
}

resource "aws_iam_role_policy" "site_writer" {
  name   = "seo-site-writer"
  role   = module.base.runtime_role_name
  policy = data.aws_iam_policy_document.site_writer.json
}

# JSON de una cuenta de servicio de Google con acceso de solo lectura a la propiedad (sin valor en el estado):
# aws secretsmanager put-secret-value --secret-id <arn> --secret-string file://gsc-reader.json
resource "aws_secretsmanager_secret" "gsc" {
  # checkov:skip=CKV2_AWS_57:Llave emitida por Google Cloud; se rota en IAM de Google y se actualiza con put-secret-value (runbook)
  count                   = var.gsc_site_url == "" ? 0 : 1
  name                    = "programmatic-seo/${var.env}/search-console"
  description             = "Cuenta de servicio de Google de solo lectura para Search Console"
  kms_key_id              = module.base.kms_key_arn
  recovery_window_in_days = 7
}

# ---------- Tareas programadas ----------
module "daily" {
  source              = "../../../../../platform/infra/terraform/modules/aws-agent-schedule"
  name                = "seo"
  env                 = var.env
  job                 = "daily"
  agent_runtime_arn   = aws_bedrockagentcore_agent_runtime.agent.agent_runtime_arn
  kms_key_arn         = module.base.kms_key_arn
  package_dir         = "${path.module}/../../../build/scheduler"
  payload             = { action = "daily" }
  schedule_expression = "cron(0 6 * * ? *)"
  timezone            = var.schedule_timezone
}

module "monitor" {
  source              = "../../../../../platform/infra/terraform/modules/aws-agent-schedule"
  name                = "seo"
  env                 = var.env
  job                 = "monitor"
  agent_runtime_arn   = aws_bedrockagentcore_agent_runtime.agent.agent_runtime_arn
  kms_key_arn         = module.base.kms_key_arn
  package_dir         = "${path.module}/../../../build/scheduler"
  payload             = { action = "monitor" }
  schedule_expression = "cron(0 7 ? * MON *)"
  timezone            = var.schedule_timezone
}

# ---------- Dueño editorial: aprueba lotes y aplica propuestas con scripts/owner.py y su identidad ----------
# Referencie esta política en el conjunto de permisos del grupo dueño (identity/aws-identity-center).
data "aws_iam_policy_document" "owner" {
  statement {
    sid       = "ReadSeo"
    actions   = ["s3:GetObject"]
    resources = ["${module.base.bucket_arn}/seo/*"]
  }
  statement {
    sid       = "ListSeo"
    actions   = ["s3:ListBucket"]
    resources = [module.base.bucket_arn]
    condition {
      test     = "StringLike"
      variable = "s3:prefix"
      values   = ["seo/*"]
    }
  }
  statement {
    sid       = "WriteDecisions"
    actions   = ["s3:PutObject"]
    resources = ["${module.base.bucket_arn}/seo/batches/*", "${module.base.bucket_arn}/seo/pages/*", "${module.base.bucket_arn}/seo/audit/*"]
  }
  statement {
    sid       = "Kms"
    actions   = ["kms:Decrypt", "kms:GenerateDataKey"]
    resources = [module.base.kms_key_arn]
  }
}

resource "aws_iam_policy" "owner" {
  name        = "programmatic-seo-${var.env}-owner"
  description = "Dueño editorial del caso 22: aprobar lotes por muestreo y aplicar propuestas de monitoreo"
  policy      = data.aws_iam_policy_document.owner.json
}

output "site_bucket" { value = aws_s3_bucket.site.bucket }
output "site_cdn_domain" { value = aws_cloudfront_distribution.site.domain_name }
output "site_distribution_id" { value = aws_cloudfront_distribution.site.id }
output "gsc_secret_arn" { value = one(aws_secretsmanager_secret.gsc[*].arn) }
output "owner_policy_name" { value = aws_iam_policy.owner.name }
