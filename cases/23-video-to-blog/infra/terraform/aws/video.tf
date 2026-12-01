# Caso 23 en AWS: Amazon Transcribe con diarización, vocabulario personalizado opcional, tareas programadas
# (procesamiento cada 15 minutos y reporte mensual), secreto de WordPress (lo lee solo el editor) y rol de editor.
# Antes del apply completo: make package-scheduler-aws
# Valor del secreto: aws secretsmanager put-secret-value --secret-id <arn> --secret-string file://<archivo>   (contenido: {"url":"https://...","user":"...","app_password":"..."})

variable "review_model_id" {
  description = "Perfil de inferencia del revisor de fidelidad: un modelo distinto del redactor (vacío: el modelo rápido)"
  type        = string
  default     = ""
}

variable "transcribe_vocabulary_phrases" {
  description = "Vocabulario de Transcribe (nombres de la serie, invitados frecuentes, productos). Frases de varias palabras con guiones: Logística-Caribe"
  type        = list(string)
  default     = []
}

variable "transcribe_language" {
  type    = string
  default = "es-US"
}

variable "publish_wordpress" {
  description = "Crea el secreto de WordPress para que el editor publique como borrador o pendiente"
  type        = bool
  default     = false
}

variable "schedule_timezone" {
  type    = string
  default = "America/Santo_Domingo"
}

data "aws_region" "current" {}
data "aws_caller_identity" "current" {}

locals {
  video_env = merge(
    { TRANSCRIBE_PROVIDER = "aws", TRANSCRIBE_KMS_KEY_ID = module.base.kms_key_arn },
    length(var.transcribe_vocabulary_phrases) > 0 ? { TRANSCRIBE_VOCABULARY = aws_transcribe_vocabulary.video[0].vocabulary_name } : {},
    var.review_model_id == "" ? {} : { AGENT_REVIEW_MODEL_ID = var.review_model_id },
  )
}

resource "aws_transcribe_vocabulary" "video" {
  count           = length(var.transcribe_vocabulary_phrases) > 0 ? 1 : 0
  vocabulary_name = "video-to-blog-${var.env}"
  language_code   = var.transcribe_language
  phrases         = var.transcribe_vocabulary_phrases
}

# Transcribe usa los permisos de quien inicia el trabajo (sesiones de acceso reenviado): el rol del runtime ya lee y
# escribe su bucket con la llave KMS del caso. Aquí solo se agregan las acciones de Transcribe, limitadas al prefijo video-.
data "aws_iam_policy_document" "runtime_transcribe" {
  statement {
    sid       = "TranscriptionJobs"
    actions   = ["transcribe:StartTranscriptionJob", "transcribe:GetTranscriptionJob"]
    resources = ["arn:aws:transcribe:${data.aws_region.current.region}:${data.aws_caller_identity.current.account_id}:transcription-job/video-*"]
  }
  dynamic "statement" {
    for_each = length(var.transcribe_vocabulary_phrases) > 0 ? [1] : []
    content {
      sid       = "UseVocabulary"
      actions   = ["transcribe:GetVocabulary"]
      resources = [aws_transcribe_vocabulary.video[0].arn]
    }
  }
}

resource "aws_iam_role_policy" "runtime_transcribe" {
  name   = "transcribe-video"
  role   = module.base.runtime_role_name
  policy = data.aws_iam_policy_document.runtime_transcribe.json
}

resource "aws_secretsmanager_secret" "wordpress" {
  # checkov:skip=CKV2_AWS_57:Contraseña de aplicación emitida por WordPress; se rota en WordPress (runbook)
  count                   = var.publish_wordpress ? 1 : 0
  name                    = "video-to-blog/${var.env}/wordpress"
  description             = "Credencial de WordPress (usuario con rol Autor o Editor y contraseña de aplicación)"
  kms_key_id              = module.base.kms_key_arn
  recovery_window_in_days = 7
}

# ---------- Tareas programadas ----------
module "process" {
  source              = "../../../../../platform/infra/terraform/modules/aws-agent-schedule"
  name                = "video"
  env                 = var.env
  job                 = "process"
  agent_runtime_arn   = aws_bedrockagentcore_agent_runtime.agent.agent_runtime_arn
  kms_key_arn         = module.base.kms_key_arn
  package_dir         = "${path.module}/../../../build/scheduler"
  payload             = { action = "process" }
  schedule_expression = "rate(15 minutes)"
  timezone            = var.schedule_timezone
}

module "report" {
  source              = "../../../../../platform/infra/terraform/modules/aws-agent-schedule"
  name                = "video"
  env                 = var.env
  job                 = "report"
  agent_runtime_arn   = aws_bedrockagentcore_agent_runtime.agent.agent_runtime_arn
  kms_key_arn         = module.base.kms_key_arn
  package_dir         = "${path.module}/../../../build/scheduler"
  payload             = { action = "report" }
  schedule_expression = "cron(0 7 1 * ? *)"
  timezone            = var.schedule_timezone
}

# ---------- Editor: revisa, registra validaciones de invitados, aprueba, publica y retira (scripts/editor.py) ----------
# Referencie esta política en el conjunto de permisos del grupo editorial (identity/aws-identity-center).
data "aws_iam_policy_document" "editor" {
  statement {
    sid       = "ReadVideo"
    actions   = ["s3:GetObject"]
    resources = ["${module.base.bucket_arn}/video/*"]
  }
  statement {
    sid       = "ListVideo"
    actions   = ["s3:ListBucket"]
    resources = [module.base.bucket_arn]
    condition {
      test     = "StringLike"
      variable = "s3:prefix"
      values   = ["video/*"]
    }
  }
  statement {
    sid       = "WriteDecisions"
    actions   = ["s3:PutObject"]
    resources = [for p in ["state", "drafts", "out", "audit", "guest-review"] : "${module.base.bucket_arn}/video/${p}/*"]
  }
  statement {
    sid       = "WithdrawConsent"
    actions   = ["s3:DeleteObject"]
    resources = [for p in ["out", "frames", "guest-review", "drafts", "transcripts", "audio"] : "${module.base.bucket_arn}/video/${p}/*"]
  }
  statement {
    sid       = "Kms"
    actions   = ["kms:Decrypt", "kms:GenerateDataKey"]
    resources = [module.base.kms_key_arn]
  }
  dynamic "statement" {
    for_each = var.publish_wordpress ? [1] : []
    content {
      sid       = "WordPressSecret"
      actions   = ["secretsmanager:GetSecretValue"]
      resources = [aws_secretsmanager_secret.wordpress[0].arn]
    }
  }
}

resource "aws_iam_policy" "editor" {
  name        = "video-to-blog-${var.env}-editor"
  description = "Editor del caso 23: validar citas con invitados, aprobar, publicar y retirar"
  policy      = data.aws_iam_policy_document.editor.json
}

output "editor_policy_name" { value = aws_iam_policy.editor.name }
output "wordpress_secret_arn" { value = one(aws_secretsmanager_secret.wordpress[*].arn) }
output "transcribe_vocabulary" { value = one(aws_transcribe_vocabulary.video[*].vocabulary_name) }
