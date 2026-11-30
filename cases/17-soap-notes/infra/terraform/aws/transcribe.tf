# Amazon Transcribe (es-US, identificación de hablantes). El trabajo usa las credenciales del runtime para leer el audio
# y escribir la salida cifrada en soap/raw/aws/. El runtime puede borrar solo el audio (retención).
# AWS HealthScribe genera notas clínicas, pero solo en inglés de EE. UU.; para consultas en español se usa Transcribe.

data "aws_caller_identity" "current" {}

data "aws_iam_policy_document" "soap_runtime" {
  statement {
    sid       = "TranscriptionJobs"
    actions   = ["transcribe:StartTranscriptionJob", "transcribe:GetTranscriptionJob"]
    resources = ["arn:aws:transcribe:${var.region}:${data.aws_caller_identity.current.account_id}:transcription-job/soap-*"]
  }
  statement {
    sid       = "DeleteAudioOnly"
    actions   = ["s3:DeleteObject", "s3:DeleteObjectVersion"]
    resources = ["${module.base.bucket_arn}/soap/audio/*"]
  }
}

resource "aws_iam_role_policy" "soap_runtime" {
  name   = "soap-transcribe-audio"
  role   = module.base.runtime_role_name
  policy = data.aws_iam_policy_document.soap_runtime.json
}
