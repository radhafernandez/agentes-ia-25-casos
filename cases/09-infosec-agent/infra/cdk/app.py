#!/usr/bin/env python3
"""Alternativa AWS CDK (Python) para el caso 09-infosec-agent.

cdk synth -c env=dev -c model_id=<perfil> -c fast_model_id=<perfil> -c model_arns=<arn1>,<arn2>
cdk deploy -c env=dev ...   (construye la imagen ARM64 con Docker y la publica automáticamente)
"""

import sys
from pathlib import Path

import aws_cdk as cdk
from aws_cdk import aws_events as events
from aws_cdk import aws_iam as iam
from aws_cdk import aws_kinesisfirehose as firehose

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "platform" / "infra" / "cdk"))

from agent_base import AgentBase  # noqa: E402
from agent_schedule import add_schedule  # noqa: E402


class InfosecAgentStack(cdk.Stack):
    def __init__(self, scope, construct_id, *, env_name: str, model_id: str, fast_model_id: str, model_arns: list[str], **kwargs):
        super().__init__(scope, construct_id, **kwargs)
        base = AgentBase(
            self,
            "Agent",
            name="infosec-agent",
            env_name=env_name,
            agent_dir=str(ROOT),
            dockerfile="cases/09-infosec-agent/Dockerfile.aws",
            model_resource_arns=model_arns,
            environment={"AGENT_MODEL_ID": model_id, "AGENT_FAST_MODEL_ID": fast_model_id},
        )
        # GuardDuty -> EventBridge -> Firehose -> S3 (security/alerts/raw/guardduty/)
        role = iam.Role(self, "FirehoseRole", assumed_by=iam.ServicePrincipal("firehose.amazonaws.com"))
        base.bucket.grant_put(role, "security/alerts/*")
        base.key.grant_encrypt_decrypt(role)
        stream = firehose.CfnDeliveryStream(
            self, "GuardDutyStream", delivery_stream_type="DirectPut",
            delivery_stream_encryption_configuration_input=firehose.CfnDeliveryStream.DeliveryStreamEncryptionConfigurationInputProperty(
                key_type="CUSTOMER_MANAGED_CMK", key_arn=base.key.key_arn),
            extended_s3_destination_configuration=firehose.CfnDeliveryStream.ExtendedS3DestinationConfigurationProperty(
                bucket_arn=base.bucket.bucket_arn, role_arn=role.role_arn,
                prefix="security/alerts/raw/guardduty/!{timestamp:yyyy}/!{timestamp:MM}/!{timestamp:dd}/",
                error_output_prefix="security/alerts/errors/guardduty/!{firehose:error-output-type}/",
                buffering_hints=firehose.CfnDeliveryStream.BufferingHintsProperty(interval_in_seconds=300, size_in_m_bs=5),
                encryption_configuration=firehose.CfnDeliveryStream.EncryptionConfigurationProperty(
                    kms_encryption_config=firehose.CfnDeliveryStream.KMSEncryptionConfigProperty(awskms_key_arn=base.key.key_arn)),
                processing_configuration=firehose.CfnDeliveryStream.ProcessingConfigurationProperty(
                    enabled=True, processors=[firehose.CfnDeliveryStream.ProcessorProperty(type="AppendDelimiterToRecord")]),
            ),
        )
        stream.node.add_dependency(role)
        events_role = iam.Role(self, "EventsRole", assumed_by=iam.ServicePrincipal("events.amazonaws.com"))
        events_role.add_to_policy(iam.PolicyStatement(actions=["firehose:PutRecord", "firehose:PutRecordBatch"], resources=[stream.attr_arn]))
        rule = events.Rule(self, "GuardDutyRule", event_pattern=events.EventPattern(source=["aws.guardduty"], detail_type=["GuardDuty Finding"]))
        rule.node.default_child.targets = [events.CfnRule.TargetProperty(id="firehose", arn=stream.attr_arn, role_arn=events_role.role_arn)]
        pkg = Path(__file__).resolve().parents[2] / "build" / "scheduler"
        add_schedule(self, "Triage", base, payload={"action": "triage", "hours": 48}, cron="rate(1 hour)", package_dir=pkg)
        add_schedule(self, "Vulns", base, payload={"action": "vulns", "refresh": True}, cron="cron(0 10 * * ? *)", package_dir=pkg)
        # Líder del SOC: aprueba o rechaza la contención con scripts/soc_lead.py y su identidad (el agente no puede)
        lead = iam.ManagedPolicy(self, "SocLeadPolicy", managed_policy_name=f"infosec-agent-{env_name}-soc-lead", statements=[
            iam.PolicyStatement(sid="ReadIncidents", actions=["s3:GetObject"], resources=[base.bucket.arn_for_objects("security/incidents/*")]),
            iam.PolicyStatement(sid="ListIncidents", actions=["s3:ListBucket"], resources=[base.bucket.bucket_arn],
                                conditions={"StringLike": {"s3:prefix": ["security/incidents/*"]}}),
            iam.PolicyStatement(sid="Decide", actions=["s3:PutObject"], resources=[base.bucket.arn_for_objects("security/incidents/*/aprobacion.json")]),
            iam.PolicyStatement(sid="Kms", actions=["kms:Decrypt", "kms:GenerateDataKey"], resources=[base.key.key_arn]),
        ])
        cdk.CfnOutput(self, "SocLeadPolicyName", value=lead.managed_policy_name)
        cdk.CfnOutput(self, "RuntimeArn", value=base.runtime.agent_runtime_arn)
        cdk.CfnOutput(self, "BucketName", value=base.bucket.bucket_name)


app = cdk.App()
ctx = app.node.try_get_context
InfosecAgentStack(
    app,
    f"InfosecAgent-{ctx('env') or 'dev'}",
    env_name=ctx("env") or "dev",
    model_id=ctx("model_id") or "CONFIGURE_MODEL_ID",
    fast_model_id=ctx("fast_model_id") or "CONFIGURE_FAST_MODEL_ID",
    model_arns=(ctx("model_arns") or "arn:aws:bedrock:*::foundation-model/*").split(","),
    env=cdk.Environment(account=ctx("account"), region=ctx("region") or "us-east-1"),
)
app.synth()
