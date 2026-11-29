#!/usr/bin/env python3
"""Alternativa AWS CDK (Python) para el caso 14-database-assistant.

Crea VPC privada con endpoints, Aurora PostgreSQL Serverless v2 con autenticación IAM y Data API, y el runtime de
AgentCore en modo VPC. Equivale a infra/terraform/aws.

cdk synth -c env=dev -c model_id=<perfil> -c fast_model_id=<perfil> -c model_arns=<arn1>,<arn2> [-c azs=us-east-1a,us-east-1b]
cdk deploy -c env=dev ...   (construye la imagen ARM64 con Docker y la publica automáticamente)
Use en -c azs zonas cuyo ID esté soportado por AgentCore en modo VPC (en us-east-1: use1-az1, use1-az2, use1-az4).
"""

import sys
from pathlib import Path

import aws_cdk as cdk
from aws_cdk import Duration, RemovalPolicy
from aws_cdk import aws_bedrockagentcore as agentcore
from aws_cdk import aws_ec2 as ec2
from aws_cdk import aws_kms as kms
from aws_cdk import aws_rds as rds

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "platform" / "infra" / "cdk"))

from agent_base import AgentBase  # noqa: E402
from agent_schedule import add_schedule  # noqa: E402

DB_NAME, DB_USER = "distribuidora", "agent_ro"


class DatabaseAssistantStack(cdk.Stack):
    def __init__(self, scope, construct_id, *, env_name: str, model_id: str, fast_model_id: str, model_arns: list[str], **kwargs):
        super().__init__(scope, construct_id, **kwargs)
        is_prod = env_name == "prod"
        azs = self.node.try_get_context("azs")
        isolated = ec2.SubnetSelection(subnet_type=ec2.SubnetType.PRIVATE_ISOLATED)

        vpc = ec2.Vpc(
            self, "Vpc", ip_addresses=ec2.IpAddresses.cidr("10.40.0.0/20"), nat_gateways=0,
            availability_zones=azs.split(",") if azs else None, max_azs=None if azs else 2,
            subnet_configuration=[ec2.SubnetConfiguration(name="private", subnet_type=ec2.SubnetType.PRIVATE_ISOLATED, cidr_mask=24)],
            flow_logs={"all": ec2.FlowLogOptions(traffic_type=ec2.FlowLogTrafficType.ALL)},
        )
        endpoints_sg = ec2.SecurityGroup(self, "EndpointsSg", vpc=vpc, allow_all_outbound=False, description="VPC endpoints de interfaz")
        for name, svc in {"Bedrock": ec2.InterfaceVpcEndpointAwsService.BEDROCK_RUNTIME, "Logs": ec2.InterfaceVpcEndpointAwsService.CLOUDWATCH_LOGS,
                          "Monitoring": ec2.InterfaceVpcEndpointAwsService.CLOUDWATCH_MONITORING, "Xray": ec2.InterfaceVpcEndpointAwsService.XRAY,
                          "Ecr": ec2.InterfaceVpcEndpointAwsService.ECR, "EcrDocker": ec2.InterfaceVpcEndpointAwsService.ECR_DOCKER,
                          "Sts": ec2.InterfaceVpcEndpointAwsService.STS}.items():
            vpc.add_interface_endpoint(name, service=svc, subnets=isolated, security_groups=[endpoints_sg], private_dns_enabled=True)
        vpc.add_gateway_endpoint("S3", service=ec2.GatewayVpcEndpointAwsService.S3)

        agent_sg = ec2.SecurityGroup(self, "AgentSg", vpc=vpc, allow_all_outbound=False, description="Runtime del agente")
        agent_sg.add_egress_rule(ec2.Peer.any_ipv4(), ec2.Port.tcp(443), "HTTPS a endpoints y S3 (subred aislada, sin internet)")
        endpoints_sg.add_ingress_rule(agent_sg, ec2.Port.tcp(443), "HTTPS desde el agente")

        db_key = kms.Key(self, "DbKey", alias=f"alias/database-assistant-{env_name}-db", enable_key_rotation=True)
        cluster = rds.DatabaseCluster(
            self, "Db",
            engine=rds.DatabaseClusterEngine.aurora_postgres(version=rds.AuroraPostgresEngineVersion.VER_16_6),
            writer=rds.ClusterInstance.serverless_v2("writer", enable_performance_insights=True, performance_insight_encryption_key=db_key,
                                                     auto_minor_version_upgrade=True),
            serverless_v2_min_capacity=0.5, serverless_v2_max_capacity=4,
            vpc=vpc, vpc_subnets=isolated, default_database_name=DB_NAME,
            credentials=rds.Credentials.from_generated_secret("dbadmin", encryption_key=db_key),
            iam_authentication=True, enable_data_api=True, storage_encrypted=True, storage_encryption_key=db_key,
            backup=rds.BackupProps(retention=Duration.days(14)), cloudwatch_logs_exports=["postgresql"],
            monitoring_interval=Duration.seconds(60), deletion_protection=is_prod,
            removal_policy=RemovalPolicy.SNAPSHOT,
            parameters={"log_min_duration_statement": "1000", "log_statement": "ddl", "rds.force_ssl": "1", "pg_stat_statements.track": "top"},
        )
        cluster.connections.allow_default_port_from(agent_sg, "PostgreSQL desde el agente")

        base = AgentBase(
            self,
            "Agent",
            name="database-assistant",
            env_name=env_name,
            agent_dir=str(ROOT),
            dockerfile="cases/14-database-assistant/Dockerfile.aws",
            model_resource_arns=model_arns,
            environment={"AGENT_MODEL_ID": model_id, "AGENT_FAST_MODEL_ID": fast_model_id, "AGENT_DB": "aws",
                         "DB_HOST": cluster.cluster_read_endpoint.hostname, "DB_PORT": "5432", "DB_NAME": DB_NAME, "DB_USER": DB_USER},
            network_configuration=agentcore.RuntimeNetworkConfiguration.using_vpc(self, vpc=vpc, vpc_subnets=isolated, security_groups=[agent_sg]),
        )
        cluster.grant_connect(base.runtime.role, DB_USER)  # rds-db:connect solo como agent_ro

        pkg = Path(__file__).resolve().parents[2] / "build" / "scheduler"
        add_schedule(self, "PerfReview", base, payload={"action": "performance_review", "top": 20}, cron="cron(0 5 ? * MON *)", package_dir=pkg)
        cdk.CfnOutput(self, "RuntimeArn", value=base.runtime.agent_runtime_arn)
        cdk.CfnOutput(self, "BucketName", value=base.bucket.bucket_name)
        cdk.CfnOutput(self, "DbClusterArn", value=cluster.cluster_arn)
        cdk.CfnOutput(self, "DbSecretArn", value=cluster.secret.secret_arn)
        cdk.CfnOutput(self, "DbReaderEndpoint", value=cluster.cluster_read_endpoint.hostname)


app = cdk.App()
ctx = app.node.try_get_context
DatabaseAssistantStack(
    app,
    f"DatabaseAssistant-{ctx('env') or 'dev'}",
    env_name=ctx("env") or "dev",
    model_id=ctx("model_id") or "CONFIGURE_MODEL_ID",
    fast_model_id=ctx("fast_model_id") or "CONFIGURE_FAST_MODEL_ID",
    model_arns=(ctx("model_arns") or "arn:aws:bedrock:*::foundation-model/*").split(","),
    env=cdk.Environment(account=ctx("account"), region=ctx("region") or "us-east-1"),
)
app.synth()
