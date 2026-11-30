"""Construct común de AWS CDK (Python) para los 25 casos.

Crea cifrado KMS, bucket S3 seguro, guardrail de Bedrock, log group y el runtime de
Amazon Bedrock AgentCore construido desde el Dockerfile del caso. Equivale al módulo
Terraform platform/infra/terraform/modules/aws-agent-base más el runtime y access.tf.

Acceso de usuarios (docs/identidad.md), por contexto de CDK en cualquier caso:
  -c invoker_read_prefixes=salidas/,reviews/      política <prefijo>-invoke con lectura de esos prefijos
  -c oidc_discovery_url=https://login.microsoftonline.com/<tenant>/v2.0/.well-known/openid-configuration
  -c oidc_allowed_audience=<client-id>            autorizador JWT de Entra ID (deshabilita SigV4 en el runtime)
"""

from __future__ import annotations

from aws_cdk import CfnOutput, Duration, RemovalPolicy, Stack, Tags
from aws_cdk import aws_bedrock as bedrock
from aws_cdk import aws_bedrockagentcore as agentcore
from aws_cdk import aws_ecr_assets as ecr_assets
from aws_cdk import aws_iam as iam
from aws_cdk import aws_kms as kms
from aws_cdk import aws_logs as logs
from aws_cdk import aws_s3 as s3
from constructs import Construct


class AgentBase(Construct):
    def __init__(
        self,
        scope: Construct,
        construct_id: str,
        *,
        name: str,
        env_name: str,
        agent_dir: str,
        dockerfile: str | None = None,
        model_resource_arns: list[str],
        environment: dict[str, str] | None = None,
        network_configuration: agentcore.RuntimeNetworkConfiguration | None = None,
    ) -> None:
        super().__init__(scope, construct_id)
        prefix = f"{name}-{env_name}"
        is_prod = env_name == "prod"
        removal = RemovalPolicy.RETAIN if is_prod else RemovalPolicy.DESTROY
        Tags.of(self).add("project", name)
        Tags.of(self).add("env", env_name)

        self.key = kms.Key(self, "Key", alias=f"alias/{prefix}", enable_key_rotation=True, removal_policy=removal)

        self.bucket = s3.Bucket(
            self,
            "Data",
            encryption=s3.BucketEncryption.KMS,
            encryption_key=self.key,
            bucket_key_enabled=True,
            block_public_access=s3.BlockPublicAccess.BLOCK_ALL,
            enforce_ssl=True,
            versioned=True,
            removal_policy=removal,
            auto_delete_objects=not is_prod,
            lifecycle_rules=[s3.LifecycleRule(noncurrent_version_expiration=Duration.days(90))],
        )

        self.log_group = logs.LogGroup(
            self, "Logs", log_group_name=f"/agents/{prefix}", retention=logs.RetentionDays.ONE_YEAR,
            encryption_key=self.key, removal_policy=removal,
        )

        self.guardrail = bedrock.CfnGuardrail(
            self,
            "Guardrail",
            name=prefix,
            blocked_input_messaging="La solicitud no puede procesarse por política de seguridad.",
            blocked_outputs_messaging="La respuesta fue bloqueada por política de seguridad.",
            kms_key_arn=self.key.key_arn,
            content_policy_config=bedrock.CfnGuardrail.ContentPolicyConfigProperty(
                filters_config=[
                    bedrock.CfnGuardrail.ContentFilterConfigProperty(type="PROMPT_ATTACK", input_strength="HIGH", output_strength="NONE"),
                    bedrock.CfnGuardrail.ContentFilterConfigProperty(type="HATE", input_strength="MEDIUM", output_strength="MEDIUM"),
                    bedrock.CfnGuardrail.ContentFilterConfigProperty(type="MISCONDUCT", input_strength="MEDIUM", output_strength="MEDIUM"),
                ]
            ),
            sensitive_information_policy_config=bedrock.CfnGuardrail.SensitiveInformationPolicyConfigProperty(
                pii_entities_config=[
                    bedrock.CfnGuardrail.PiiEntityConfigProperty(type=t, action="ANONYMIZE")
                    for t in ["EMAIL", "PHONE", "CREDIT_DEBIT_CARD_NUMBER", "US_SOCIAL_SECURITY_NUMBER"]
                ]
            ),
        )
        self.guardrail_version = bedrock.CfnGuardrailVersion(
            self, "GuardrailVersion", guardrail_identifier=self.guardrail.attr_guardrail_id
        )

        env_vars = {
            "AGENT_CLOUD": "aws",
            "AGENT_ENV": env_name,
            "AWS_REGION": Stack.of(self).region,
            "AGENT_BUCKET": self.bucket.bucket_name,
            "BEDROCK_GUARDRAIL_ID": self.guardrail.attr_guardrail_id,
            "BEDROCK_GUARDRAIL_VERSION": self.guardrail_version.attr_version,
        }
        env_vars.update(environment or {})

        ctx = self.node.try_get_context
        split = lambda v: [x.strip() for x in (v or "").split(",") if x.strip()]  # noqa: E731
        discovery, audience, clients = ctx("oidc_discovery_url") or "", split(ctx("oidc_allowed_audience")), split(ctx("oidc_allowed_clients"))
        if discovery and not (audience or clients):
            raise ValueError("Con oidc_discovery_url indique oidc_allowed_audience (Entra ID) u oidc_allowed_clients")
        self.jwt_enabled = bool(discovery)
        authorizer = agentcore.RuntimeAuthorizerConfiguration.using_jwt(discovery, allowed_clients=clients or None,
                                                                         allowed_audience=audience or None) if discovery else None

        self.runtime = agentcore.Runtime(
            self,
            "Runtime",
            runtime_name=prefix.replace("-", "_"),
            description=f"Agente {prefix}",
            agent_runtime_artifact=agentcore.AgentRuntimeArtifact.from_asset(
                agent_dir, file=dockerfile, platform=ecr_assets.Platform.LINUX_ARM64,
                exclude=["**/.git", "**/node_modules", "**/cdk.out", "**/.venv", "**/dist", "**/__pycache__"],
            ),
            network_configuration=network_configuration or agentcore.RuntimeNetworkConfiguration.using_public_network(),
            environment_variables=env_vars,
            tracing_enabled=True,
            authorizer_configuration=authorizer,
        )
        self.runtime.add_to_role_policy(
            iam.PolicyStatement(
                actions=["bedrock:InvokeModel", "bedrock:InvokeModelWithResponseStream", "bedrock:Converse", "bedrock:ConverseStream"],
                resources=model_resource_arns,
            )
        )
        self.runtime.add_to_role_policy(
            iam.PolicyStatement(actions=["bedrock:ApplyGuardrail"], resources=[self.guardrail.attr_guardrail_arn])
        )
        self.bucket.grant_read_write(self.runtime.role)
        self.key.grant_encrypt_decrypt(self.runtime.role)

        # Política administrada que referencia el conjunto de permisos de IAM Identity Center (ruta A)
        arn = self.runtime.agent_runtime_arn
        statements = [iam.PolicyStatement(sid="InvokeAgent", actions=["bedrock-agentcore:InvokeAgentRuntime"], resources=[arn, f"{arn}/*"])]
        prefixes = split(ctx("invoker_read_prefixes"))
        if prefixes:
            statements += [
                iam.PolicyStatement(sid="ReadOutputs", actions=["s3:GetObject"], resources=[self.bucket.arn_for_objects(f"{p}*") for p in prefixes]),
                iam.PolicyStatement(sid="ListOutputs", actions=["s3:ListBucket"], resources=[self.bucket.bucket_arn],
                                    conditions={"StringLike": {"s3:prefix": [f"{p}*" for p in prefixes]}}),
                iam.PolicyStatement(sid="DecryptOutputs", actions=["kms:Decrypt"], resources=[self.key.key_arn]),
            ]
        self.invoke_policy = iam.ManagedPolicy(self, "InvokePolicy", managed_policy_name=f"{prefix}-invoke", statements=statements,
                                               description=f"Invocar el agente {prefix} (IAM Identity Center o roles)")
        CfnOutput(self, "InvokePolicyName", value=self.invoke_policy.managed_policy_name)
