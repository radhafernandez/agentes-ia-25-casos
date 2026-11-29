# AWS HealthLake (FHIR R4) cifrado con la llave del caso. El runtime solo puede leer, buscar y crear recursos en este
# almacén (la firma escribe DocumentReference; la confirmación de laboratorios, Observation). Requiere BAA con AWS para PHI.
# Para un almacén existente: create_datastore = false y fhir_datastore_arn / fhir_base_url.

resource "awscc_healthlake_fhir_datastore" "this" {
  count                  = var.create_datastore ? 1 : 0
  datastore_name         = "patient-reports-${var.env}"
  datastore_type_version = "R4"

  sse_configuration = {
    kms_encryption_config = {
      cmk_type   = "CUSTOMER_MANAGED_KMS_KEY"
      kms_key_id = module.base.kms_key_arn
    }
  }

  tags = [{ key = "case", value = "15-patient-reports" }, { key = "env", value = var.env }]
}

locals {
  fhir_arn      = var.create_datastore ? awscc_healthlake_fhir_datastore.this[0].datastore_arn : var.fhir_datastore_arn
  fhir_base_url = var.create_datastore ? trimsuffix(awscc_healthlake_fhir_datastore.this[0].datastore_endpoint, "/") : var.fhir_base_url
}

data "aws_iam_policy_document" "fhir" {
  statement {
    sid       = "FhirPatientScoped"
    actions   = ["healthlake:ReadResource", "healthlake:SearchWithGet", "healthlake:SearchWithPost", "healthlake:CreateResource"]
    resources = [local.fhir_arn]
  }
}

resource "aws_iam_role_policy" "fhir" {
  name   = "healthlake-fhir"
  role   = module.base.runtime_role_name
  policy = data.aws_iam_policy_document.fhir.json
}
