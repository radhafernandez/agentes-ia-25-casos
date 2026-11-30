#!/usr/bin/env python3
"""Alternativa AWS CDK (Python) para el caso 21-writing-assistant.

cdk synth -c env=dev -c model_id=<perfil> -c fast_model_id=<perfil> -c model_arns=<arn1>,<arn2> [-c review_model_id=<perfil>] [-c publish_target=wordpress]
cdk deploy -c env=dev ...   (construye la imagen ARM64 con Docker y la publica automáticamente)
"""

import sys
from pathlib import Path

import aws_cdk as cdk
from aws_cdk import aws_iam as iam
from aws_cdk import aws_secretsmanager as sm

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "platform" / "infra" / "cdk"))

from agent_base import AgentBase  # noqa: E402


class WritingAssistantStack(cdk.Stack):
    def __init__(self, scope, construct_id, *, env_name: str, model_id: str, fast_model_id: str, model_arns: list[str], **kwargs):
        super().__init__(scope, construct_id, **kwargs)
        base = AgentBase(
            self,
            "Agent",
            name="writing-assistant",
            env_name=env_name,
            agent_dir=str(ROOT),
            dockerfile="cases/21-writing-assistant/Dockerfile.aws",
            model_resource_arns=model_arns,
            environment={"AGENT_MODEL_ID": model_id, "AGENT_FAST_MODEL_ID": fast_model_id,
                         **({"AGENT_REVIEW_MODEL_ID": review} if (review := self.node.try_get_context("review_model_id")) else {})},
        )
        # Editor: aprueba y publica con scripts/editor.py y su identidad (el runtime no tiene el secreto de WordPress)
        statements = [
            iam.PolicyStatement(sid="ReadWriting", actions=["s3:GetObject"], resources=[base.bucket.arn_for_objects("writing/*")]),
            iam.PolicyStatement(sid="ListWriting", actions=["s3:ListBucket"], resources=[base.bucket.bucket_arn],
                                conditions={"StringLike": {"s3:prefix": ["writing/*"]}}),
            iam.PolicyStatement(sid="WriteEditorial", actions=["s3:PutObject"],
                                resources=[base.bucket.arn_for_objects(p) for p in ("writing/pieces/*", "writing/briefs/*", "writing/audit/*")]),
            iam.PolicyStatement(sid="Kms", actions=["kms:Decrypt", "kms:GenerateDataKey"], resources=[base.key.key_arn]),
        ]
        if self.node.try_get_context("publish_target") == "wordpress":
            wp = sm.Secret(self, "WordPressSecret", secret_name=f"writing-assistant/{env_name}/wordpress", encryption_key=base.key,
                           description="Credencial de WordPress (rol Autor o Editor, contraseña de aplicación)")
            statements.append(iam.PolicyStatement(sid="WordPressSecret", actions=["secretsmanager:GetSecretValue"], resources=[wp.secret_arn]))
            cdk.CfnOutput(self, "WordPressSecretArn", value=wp.secret_arn)
        editor = iam.ManagedPolicy(self, "EditorPolicy", managed_policy_name=f"writing-assistant-{env_name}-editor", statements=statements)
        cdk.CfnOutput(self, "EditorPolicyName", value=editor.managed_policy_name)
        cdk.CfnOutput(self, "RuntimeArn", value=base.runtime.agent_runtime_arn)
        cdk.CfnOutput(self, "BucketName", value=base.bucket.bucket_name)


app = cdk.App()
ctx = app.node.try_get_context
WritingAssistantStack(
    app,
    f"WritingAssistant-{ctx('env') or 'dev'}",
    env_name=ctx("env") or "dev",
    model_id=ctx("model_id") or "CONFIGURE_MODEL_ID",
    fast_model_id=ctx("fast_model_id") or "CONFIGURE_FAST_MODEL_ID",
    model_arns=(ctx("model_arns") or "arn:aws:bedrock:*::foundation-model/*").split(","),
    env=cdk.Environment(account=ctx("account"), region=ctx("region") or "us-east-1"),
)
app.synth()
