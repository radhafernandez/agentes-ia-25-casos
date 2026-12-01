#!/usr/bin/env python3
"""Alternativa AWS CDK (Python) para el caso 23-video-to-blog.

Incluye Amazon Transcribe con diarización (vocabulario opcional), el ciclo de procesamiento cada 15 minutos, el reporte
mensual, el secreto de WordPress (solo lo lee el editor) y la política del editor. Equivale a infra/terraform/aws.

cdk synth -c env=dev -c model_id=<perfil> -c fast_model_id=<perfil> -c model_arns=<arn1>,<arn2> \
  [-c review_model_id=<perfil>] [-c vocabulary=Logística-Caribe,Conversaciones-de-Negocio] [-c publish_wordpress=true]
Antes de cdk deploy: make package-scheduler-aws. Las reglas de EventBridge van en UTC.
cdk deploy -c env=dev ...   (construye la imagen ARM64 con Docker y la publica automáticamente)
"""

import sys
from pathlib import Path

import aws_cdk as cdk
from aws_cdk import RemovalPolicy
from aws_cdk import aws_iam as iam
from aws_cdk import aws_secretsmanager as sm
from aws_cdk import aws_transcribe as transcribe

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "platform" / "infra" / "cdk"))

from agent_base import AgentBase  # noqa: E402
from agent_schedule import add_schedule  # noqa: E402


class VideoToBlogStack(cdk.Stack):
    def __init__(self, scope, construct_id, *, env_name: str, model_id: str, fast_model_id: str, model_arns: list[str], **kwargs):
        super().__init__(scope, construct_id, **kwargs)
        ctx = self.node.try_get_context
        phrases = [p for p in (ctx("vocabulary") or "").split(",") if p]
        env = {"AGENT_MODEL_ID": model_id, "AGENT_FAST_MODEL_ID": fast_model_id, "TRANSCRIBE_PROVIDER": "aws"}
        if ctx("review_model_id"):
            env["AGENT_REVIEW_MODEL_ID"] = ctx("review_model_id")
        if phrases:
            vocab = transcribe.CfnVocabulary(self, "Vocabulary", vocabulary_name=f"video-to-blog-{env_name}", language_code="es-US", phrases=phrases)
            env["TRANSCRIBE_VOCABULARY"] = vocab.vocabulary_name
        base = AgentBase(
            self,
            "Agent",
            name="video-to-blog",
            env_name=env_name,
            agent_dir=str(ROOT),
            dockerfile="cases/23-video-to-blog/Dockerfile.aws",
            model_resource_arns=model_arns,
            environment=env,
        )
        base.runtime.node.default_child.add_property_override("EnvironmentVariables.TRANSCRIBE_KMS_KEY_ID", base.key.key_arn)
        # Transcribe usa los permisos de quien inicia el trabajo: el rol del runtime ya lee y escribe su bucket con la llave
        base.runtime.role.add_to_principal_policy(iam.PolicyStatement(
            actions=["transcribe:StartTranscriptionJob", "transcribe:GetTranscriptionJob"],
            resources=[f"arn:aws:transcribe:{self.region}:{self.account}:transcription-job/video-*"]))
        if phrases:
            base.runtime.role.add_to_principal_policy(iam.PolicyStatement(
                actions=["transcribe:GetVocabulary"], resources=[f"arn:aws:transcribe:{self.region}:{self.account}:vocabulary/video-to-blog-{env_name}"]))

        pkg = Path(__file__).resolve().parents[2] / "build" / "scheduler"
        add_schedule(self, "Process", base, payload={"action": "process"}, cron="rate(15 minutes)", package_dir=pkg)
        add_schedule(self, "Report", base, payload={"action": "report"}, cron="cron(0 11 1 * ? *)", package_dir=pkg)

        b = base.bucket
        statements = [
            iam.PolicyStatement(sid="ReadVideo", actions=["s3:GetObject"], resources=[b.arn_for_objects("video/*")]),
            iam.PolicyStatement(sid="ListVideo", actions=["s3:ListBucket"], resources=[b.bucket_arn], conditions={"StringLike": {"s3:prefix": ["video/*"]}}),
            iam.PolicyStatement(sid="WriteDecisions", actions=["s3:PutObject"],
                                resources=[b.arn_for_objects(f"video/{p}/*") for p in ("state", "drafts", "out", "audit", "guest-review")]),
            iam.PolicyStatement(sid="WithdrawConsent", actions=["s3:DeleteObject"],
                                resources=[b.arn_for_objects(f"video/{p}/*") for p in ("out", "frames", "guest-review", "drafts", "transcripts", "audio")]),
            iam.PolicyStatement(sid="Kms", actions=["kms:Decrypt", "kms:GenerateDataKey"], resources=[base.key.key_arn]),
        ]
        if ctx("publish_wordpress") == "true":
            secret = sm.Secret(self, "WordPress", secret_name=f"video-to-blog/{env_name}/wordpress", encryption_key=base.key,
                               description="Credencial de WordPress; valor con put-secret-value; solo la lee el editor")
            secret.apply_removal_policy(RemovalPolicy.RETAIN if env_name == "prod" else RemovalPolicy.DESTROY)
            statements.append(iam.PolicyStatement(sid="WordPressSecret", actions=["secretsmanager:GetSecretValue"], resources=[secret.secret_arn]))
            cdk.CfnOutput(self, "WordPressSecretArn", value=secret.secret_arn)
        editor = iam.ManagedPolicy(self, "EditorPolicy", managed_policy_name=f"video-to-blog-{env_name}-editor", statements=statements)
        cdk.CfnOutput(self, "EditorPolicyName", value=editor.managed_policy_name)
        cdk.CfnOutput(self, "RuntimeArn", value=base.runtime.agent_runtime_arn)
        cdk.CfnOutput(self, "BucketName", value=base.bucket.bucket_name)


app = cdk.App()
ctx = app.node.try_get_context
VideoToBlogStack(
    app,
    f"VideoToBlog-{ctx('env') or 'dev'}",
    env_name=ctx("env") or "dev",
    model_id=ctx("model_id") or "CONFIGURE_MODEL_ID",
    fast_model_id=ctx("fast_model_id") or "CONFIGURE_FAST_MODEL_ID",
    model_arns=(ctx("model_arns") or "arn:aws:bedrock:*::foundation-model/*").split(","),
    env=cdk.Environment(account=ctx("account"), region=ctx("region") or "us-east-1"),
)
app.synth()
