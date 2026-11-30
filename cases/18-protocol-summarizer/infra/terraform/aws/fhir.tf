# Precalificación (opcional, requiere aprobación de ética): lectura del almacén HealthLake de la HCE. Solo lectura y
# búsqueda; el agente nunca escribe en la HCE. Vacío = precalificación deshabilitada.

data "aws_iam_policy_document" "fhir_read" {
  count = var.fhir_datastore_arn == "" ? 0 : 1
  statement {
    sid       = "FhirReadOnly"
    actions   = ["healthlake:ReadResource", "healthlake:SearchWithGet", "healthlake:SearchWithPost"]
    resources = [var.fhir_datastore_arn]
  }
}

resource "aws_iam_role_policy" "fhir_read" {
  count  = var.fhir_datastore_arn == "" ? 0 : 1
  name   = "healthlake-read"
  role   = module.base.runtime_role_name
  policy = data.aws_iam_policy_document.fhir_read[0].json
}
