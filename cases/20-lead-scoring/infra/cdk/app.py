#!/usr/bin/env python3
"""Alternativa AWS CDK (Python) para el caso 20-lead-scoring. Equivale a infra/terraform/aws.

Runtime de AgentCore, secretos de integración sin valor (se cargan con la CLI), variables del caso y tareas:
leads nuevos cada 15 minutos, reentrenamiento mensual (candidato) y monitoreo diario.

cdk synth -c env=dev -c model_id=<perfil> -c fast_model_id=<perfil> -c model_arns=<arn1>,<arn2> \\
  [-c crm_provider=hubspot|salesforce|dynamics] [-c dynamics_url=https://<org>.crm.dynamics.com] \\
  [-c enrichment_provider=http -c enrichment_url=<url>] [-c alert_webhook_url=<url>]
Antes de cdk deploy: make package-scheduler-aws
"""

import sys
from pathlib import Path

import aws_cdk as cdk
from aws_cdk import RemovalPolicy
from aws_cdk import aws_iam as iam
from aws_cdk import aws_secretsmanager as sm

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "platform" / "infra" / "cdk"))

from agent_base import AgentBase  # noqa: E402
from agent_schedule import add_schedule  # noqa: E402

CRM_SECRET = {"hubspot": "HUBSPOT_TOKEN", "salesforce": "SALESFORCE_CREDENTIALS", "dynamics": "DYNAMICS_CREDENTIALS"}


class LeadScoringStack(cdk.Stack):
    def __init__(self, scope, construct_id, *, env_name: str, model_id: str, fast_model_id: str, model_arns: list[str], **kwargs):
        super().__init__(scope, construct_id, **kwargs)
        ctx = self.node.try_get_context
        crm, enrichment = ctx("crm_provider") or "local", ctx("enrichment_provider") or "local"
        if crm not in ("local", *CRM_SECRET) or enrichment not in ("local", "http"):
            raise ValueError("crm_provider: local|hubspot|salesforce|dynamics; enrichment_provider: local|http")
        base = AgentBase(
            self,
            "Agent",
            name="lead-scoring",
            env_name=env_name,
            agent_dir=str(ROOT),
            dockerfile="cases/20-lead-scoring/Dockerfile.aws",
            model_resource_arns=model_arns,
            environment={"AGENT_MODEL_ID": model_id, "AGENT_FAST_MODEL_ID": fast_model_id, "CRM_PROVIDER": crm,
                         "DYNAMICS_URL": ctx("dynamics_url") or "", "ENRICHMENT_PROVIDER": enrichment,
                         "ENRICHMENT_URL": ctx("enrichment_url") or "", "ALERT_WEBHOOK_URL": ctx("alert_webhook_url") or ""},
        )
        cfn = base.runtime.node.default_child
        secrets = {}
        if crm != "local":
            secrets[CRM_SECRET[crm]] = sm.Secret(self, "CrmSecret", secret_name=f"lead-scoring/{env_name}/crm", encryption_key=base.key,
                                                 description=f"Credencial del CRM ({crm}); valor con put-secret-value")
        if enrichment == "http":
            secrets["ENRICHMENT_API_KEY"] = sm.Secret(self, "EnrichmentSecret", secret_name=f"lead-scoring/{env_name}/enrichment",
                                                      encryption_key=base.key, description="Llave del proveedor firmográfico")
        for name, secret in secrets.items():
            secret.apply_removal_policy(RemovalPolicy.RETAIN if env_name == "prod" else RemovalPolicy.DESTROY)
            secret.grant_read(base.runtime.role)
            cfn.add_property_override(f"EnvironmentVariables.{name}_SECRET_ID", secret.secret_arn)
            cdk.CfnOutput(self, f"{name.title().replace('_', '')}SecretArn", value=secret.secret_arn)
        # Dueño del modelo: publica con scripts/promote_model.py y su propia identidad (el agente no puede)
        owner = iam.ManagedPolicy(self, "ModelOwnerPolicy", managed_policy_name=f"lead-scoring-{env_name}-model-owner", statements=[
            iam.PolicyStatement(sid="ReadModels", actions=["s3:GetObject"],
                                resources=[base.bucket.arn_for_objects("leads/models/*"), base.bucket.arn_for_objects("leads/reports/*")]),
            iam.PolicyStatement(sid="ListModels", actions=["s3:ListBucket"], resources=[base.bucket.bucket_arn],
                                conditions={"StringLike": {"s3:prefix": ["leads/models/*", "leads/reports/*"]}}),
            iam.PolicyStatement(sid="PublishModel", actions=["s3:PutObject"],
                                resources=[base.bucket.arn_for_objects("leads/models/current.json"), base.bucket.arn_for_objects("leads/models/history/*"),
                                           base.bucket.arn_for_objects("leads/audit/*")]),
            iam.PolicyStatement(sid="Kms", actions=["kms:Decrypt", "kms:GenerateDataKey"], resources=[base.key.key_arn])])
        cdk.CfnOutput(self, "ModelOwnerPolicyName", value=owner.managed_policy_name)
        pkg = Path(__file__).resolve().parents[2] / "build" / "scheduler"
        add_schedule(self, "ScorePending", base, payload={"action": "score_pending"}, cron="rate(15 minutes)", package_dir=pkg)
        add_schedule(self, "Train", base, payload={"action": "train"}, cron="cron(0 3 1 * ? *)", package_dir=pkg)
        add_schedule(self, "Monitor", base, payload={"action": "monitor"}, cron="cron(0 11 * * ? *)", package_dir=pkg)
        cdk.CfnOutput(self, "RuntimeArn", value=base.runtime.agent_runtime_arn)
        cdk.CfnOutput(self, "BucketName", value=base.bucket.bucket_name)


app = cdk.App()
ctx = app.node.try_get_context
LeadScoringStack(
    app,
    f"LeadScoring-{ctx('env') or 'dev'}",
    env_name=ctx("env") or "dev",
    model_id=ctx("model_id") or "CONFIGURE_MODEL_ID",
    fast_model_id=ctx("fast_model_id") or "CONFIGURE_FAST_MODEL_ID",
    model_arns=(ctx("model_arns") or "arn:aws:bedrock:*::foundation-model/*").split(","),
    env=cdk.Environment(account=ctx("account"), region=ctx("region") or "us-east-1"),
)
app.synth()
