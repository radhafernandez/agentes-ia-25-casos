# OCR de informes de laboratorio escaneados con Amazon Textract (lectura asíncrona desde el bucket del caso).

data "aws_iam_policy_document" "textract" {
  statement {
    sid       = "TextractAsync"
    actions   = ["textract:StartDocumentTextDetection", "textract:GetDocumentTextDetection"]
    resources = ["*"] # Textract no admite permisos a nivel de recurso para estas acciones
  }
}

resource "aws_iam_role_policy" "textract" {
  name   = "textract-ocr"
  role   = module.base.runtime_role_name
  policy = data.aws_iam_policy_document.textract.json
}
