#!/usr/bin/env python3
"""Alternativa AWS CDK (Python) para el caso 15-patient-reports.

Crea el runtime de AgentCore, un almacén AWS HealthLake (FHIR R4) cifrado con la llave del caso, permisos FHIR acotados,
OCR con Textract y el lote nocturno de resúmenes previos a consulta. Equivale a infra/terraform/aws.

cdk synth -c env=dev -c model_id=<perfil> -c fast_model_id=<perfil> -c model_arns=<arn1>,<arn2> [-c practitioners=dr-medina,dr-otro]
"""

import sys
from pathlib import Path

import aws_cdk as cdk
from aws_cdk import aws_healthlake as healthlake
from aws_cdk import aws_iam as iam

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "platform" / "infra" / "cdk"))

from agent_base import AgentBase  # noqa: E402
from agent_schedule import add_schedule  # noqa: E402


class PatientReportsStack(cdk.Stack):
    def __init__(self, scope, construct_id, *, env_name: str, model_id: str, fast_model_id: str, model_arns: list[str], **kwargs):
        super().__init__(scope, construct_id, **kwargs)
        practitioners = (self.node.try_get_context("practitioners") or "dr-medina").split(",")
        # El almacén necesita la llave antes que el runtime: se crea después de AgentBase y su endpoint se agrega al entorno.
        base = AgentBase(
            self,
            "Agent",
            name="patient-reports",
            env_name=env_name,
            agent_dir=str(ROOT),
            dockerfile="cases/15-patient-reports/Dockerfile.aws",
            model_resource_arns=model_arns,
            environment={"AGENT_MODEL_ID": model_id, "AGENT_FAST_MODEL_ID": fast_model_id, "AGENT_OCR": "textract", "FHIR_SOURCE": "aws"},
        )
        store = healthlake.CfnFHIRDatastore(
            self, "Fhir", datastore_name=f"patient-reports-{env_name}", datastore_type_version="R4",
            sse_configuration=healthlake.CfnFHIRDatastore.SseConfigurationProperty(
                kms_encryption_config=healthlake.CfnFHIRDatastore.KmsEncryptionConfigProperty(
                    cmk_type="CUSTOMER_MANAGED_KMS_KEY", kms_key_id=base.key.key_arn)),
        )
        base.runtime.node.default_child.add_property_override("EnvironmentVariables.FHIR_BASE_URL", store.attr_datastore_endpoint)
        base.runtime.add_to_role_policy(iam.PolicyStatement(
            actions=["healthlake:ReadResource", "healthlake:SearchWithGet", "healthlake:SearchWithPost", "healthlake:CreateResource"],
            resources=[store.attr_datastore_arn]))
        base.runtime.add_to_role_policy(
            iam.PolicyStatement(actions=["textract:StartDocumentTextDetection", "textract:GetDocumentTextDetection"], resources=["*"])
        )
        pkg = Path(__file__).resolve().parents[2] / "build" / "scheduler"
        add_schedule(self, "Previsit", base, payload={"action": "previsit_batch", "practitioner_ids": practitioners},
                     cron="cron(0 23 * * ? *)", package_dir=pkg)
        # Rol clínico: el médico usa scripts/clinician.py con su identidad para firmar o rechazar reportes y confirmar laboratorios (no es acción del agente)
        clinician = iam.ManagedPolicy(self, "ClinicianPolicy", managed_policy_name=f"patient-reports-{env_name}-clinician", statements=[
            iam.PolicyStatement(sid="ReadCase", actions=["s3:GetObject"], resources=[base.bucket.arn_for_objects("reports/*"), base.bucket.arn_for_objects("config/profesionales.json")]),
            iam.PolicyStatement(sid="ListCase", actions=["s3:ListBucket"], resources=[base.bucket.bucket_arn], conditions={"StringLike": {"s3:prefix": ["reports/*"]}}),
            iam.PolicyStatement(sid="WriteDecisions", actions=["s3:PutObject"], resources=[base.bucket.arn_for_objects('reports/*')]),
            iam.PolicyStatement(sid="Kms", actions=["kms:Decrypt", "kms:GenerateDataKey"], resources=[base.key.key_arn]),
            iam.PolicyStatement(sid="FhirWrite", actions=["healthlake:ReadResource", "healthlake:CreateResource"], resources=[store.attr_datastore_arn]),
        ])
        cdk.CfnOutput(self, "ClinicianPolicyName", value=clinician.managed_policy_name)
        cdk.CfnOutput(self, "RuntimeArn", value=base.runtime.agent_runtime_arn)
        cdk.CfnOutput(self, "BucketName", value=base.bucket.bucket_name)
        cdk.CfnOutput(self, "FhirBaseUrl", value=store.attr_datastore_endpoint)


app = cdk.App()
ctx = app.node.try_get_context
PatientReportsStack(
    app,
    f"PatientReports-{ctx('env') or 'dev'}",
    env_name=ctx("env") or "dev",
    model_id=ctx("model_id") or "CONFIGURE_MODEL_ID",
    fast_model_id=ctx("fast_model_id") or "CONFIGURE_FAST_MODEL_ID",
    model_arns=(ctx("model_arns") or "arn:aws:bedrock:*::foundation-model/*").split(","),
    env=cdk.Environment(account=ctx("account"), region=ctx("region") or "us-east-1"),
)
app.synth()
