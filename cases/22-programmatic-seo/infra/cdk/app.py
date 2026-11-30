#!/usr/bin/env python3
"""Alternativa AWS CDK (Python) para el caso 22-programmatic-seo. Equivale a infra/terraform/aws.

Runtime de AgentCore, sitio estático (S3 privado + CloudFront con OAC, función de índice, encabezados de seguridad),
escritura del agente en el sitio, secreto de Search Console sin valor, ciclo diario y monitoreo semanal, y política
del dueño editorial.

cdk synth -c env=dev -c model_id=<perfil> -c fast_model_id=<perfil> -c model_arns=<arn1>,<arn2> \\
  [-c site_domain=www.portal.example -c acm_certificate_arn=<arn en us-east-1>] [-c waf_web_acl_arn=<arn>] \\
  [-c gsc_site_url=sc-domain:portal.example]
Antes de cdk deploy: make package-scheduler-aws. Las reglas de EventBridge van en UTC (10:00 = 06:00 en Santo Domingo).
"""

import sys
from pathlib import Path

import aws_cdk as cdk
from aws_cdk import Duration, RemovalPolicy
from aws_cdk import aws_certificatemanager as acm
from aws_cdk import aws_cloudfront as cf
from aws_cdk import aws_cloudfront_origins as origins
from aws_cdk import aws_iam as iam
from aws_cdk import aws_s3 as s3
from aws_cdk import aws_secretsmanager as sm

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "platform" / "infra" / "cdk"))

from agent_base import AgentBase  # noqa: E402
from agent_schedule import add_schedule  # noqa: E402

INDEX_FN = """function handler(event) {
  var req = event.request;
  var uri = req.uri;
  if (uri.endsWith('/')) { req.uri = uri + 'index.html'; return req; }
  if (uri.split('/').pop().indexOf('.') === -1) {
    return { statusCode: 301, statusDescription: 'Moved Permanently', headers: { location: { value: uri + '/' } } };
  }
  return req;
}"""
CSP = "default-src 'none'; img-src 'self' data:; style-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"


class ProgrammaticSeoStack(cdk.Stack):
    def __init__(self, scope, construct_id, *, env_name: str, model_id: str, fast_model_id: str, model_arns: list[str], **kwargs):
        super().__init__(scope, construct_id, **kwargs)
        ctx = self.node.try_get_context
        domain, cert_arn, gsc = ctx("site_domain") or "", ctx("acm_certificate_arn") or "", ctx("gsc_site_url") or ""
        if domain and not cert_arn:
            raise ValueError("site_domain requiere acm_certificate_arn (certificado de ACM en us-east-1)")
        keep = RemovalPolicy.RETAIN if env_name == "prod" else RemovalPolicy.DESTROY

        site = s3.Bucket(self, "Site", block_public_access=s3.BlockPublicAccess.BLOCK_ALL, encryption=s3.BucketEncryption.S3_MANAGED,
                         enforce_ssl=True, versioned=True, object_ownership=s3.ObjectOwnership.BUCKET_OWNER_ENFORCED,
                         lifecycle_rules=[s3.LifecycleRule(noncurrent_version_expiration=Duration.days(30),
                                                           abort_incomplete_multipart_upload_after=Duration.days(1))],
                         removal_policy=keep, auto_delete_objects=env_name != "prod")
        headers = cf.ResponseHeadersPolicy(self, "Headers", security_headers_behavior=cf.ResponseSecurityHeadersBehavior(
            strict_transport_security=cf.ResponseHeadersStrictTransportSecurity(access_control_max_age=Duration.days(365),
                                                                                include_subdomains=True, override=True),
            content_type_options=cf.ResponseHeadersContentTypeOptions(override=True),
            frame_options=cf.ResponseHeadersFrameOptions(frame_option=cf.HeadersFrameOption.DENY, override=True),
            referrer_policy=cf.ResponseHeadersReferrerPolicy(referrer_policy=cf.HeadersReferrerPolicy.STRICT_ORIGIN_WHEN_CROSS_ORIGIN, override=True),
            content_security_policy=cf.ResponseHeadersContentSecurityPolicy(content_security_policy=CSP, override=True)))
        cache = cf.CachePolicy(self, "Cache", default_ttl=Duration.hours(1), max_ttl=Duration.days(1), min_ttl=Duration.seconds(0),
                               enable_accept_encoding_brotli=True, enable_accept_encoding_gzip=True)
        index_fn = cf.Function(self, "IndexFn", code=cf.FunctionCode.from_inline(INDEX_FN), runtime=cf.FunctionRuntime.JS_2_0)
        dist = cf.Distribution(
            self, "Cdn", default_root_object="index.html", price_class=cf.PriceClass.PRICE_CLASS_100,
            domain_names=[domain] if domain else None,
            certificate=acm.Certificate.from_certificate_arn(self, "Cert", cert_arn) if cert_arn else None,
            minimum_protocol_version=cf.SecurityPolicyProtocol.TLS_V1_2_2021 if cert_arn else None,
            web_acl_id=ctx("waf_web_acl_arn") or None,
            error_responses=[cf.ErrorResponse(http_status=403, response_http_status=404, response_page_path="/404.html", ttl=Duration.minutes(1))],
            default_behavior=cf.BehaviorOptions(
                origin=origins.S3BucketOrigin.with_origin_access_control(site),
                viewer_protocol_policy=cf.ViewerProtocolPolicy.REDIRECT_TO_HTTPS, allowed_methods=cf.AllowedMethods.ALLOW_GET_HEAD,
                compress=True, cache_policy=cache, response_headers_policy=headers,
                function_associations=[cf.FunctionAssociation(function=index_fn, event_type=cf.FunctionEventType.VIEWER_REQUEST)]))

        env = {"AGENT_MODEL_ID": model_id, "AGENT_FAST_MODEL_ID": fast_model_id, "SITE_BUCKET": site.bucket_name, "GSC_SITE_URL": gsc}
        base = AgentBase(self, "Agent", name="programmatic-seo", env_name=env_name, agent_dir=str(ROOT),
                         dockerfile="cases/22-programmatic-seo/Dockerfile.aws", model_resource_arns=model_arns, environment=env)
        site.grant_read_write(base.runtime.role)
        site.grant_delete(base.runtime.role)
        if gsc:
            secret = sm.Secret(self, "GscSecret", secret_name=f"programmatic-seo/{env_name}/search-console", encryption_key=base.key,
                               description="Cuenta de servicio de Google de solo lectura para Search Console; valor con put-secret-value")
            secret.apply_removal_policy(keep)
            secret.grant_read(base.runtime.role)
            base.runtime.node.default_child.add_property_override("EnvironmentVariables.GSC_CREDENTIALS_SECRET_ID", secret.secret_arn)
            cdk.CfnOutput(self, "GscSecretArn", value=secret.secret_arn)

        pkg = Path(__file__).resolve().parents[2] / "build" / "scheduler"
        add_schedule(self, "Daily", base, payload={"action": "daily"}, cron="cron(0 10 * * ? *)", package_dir=pkg)
        add_schedule(self, "Monitor", base, payload={"action": "monitor"}, cron="cron(0 11 ? * MON *)", package_dir=pkg)

        # Dueño editorial: aprueba lotes y aplica propuestas con scripts/owner.py y su identidad (el agente no puede)
        owner = iam.ManagedPolicy(self, "OwnerPolicy", managed_policy_name=f"programmatic-seo-{env_name}-owner", statements=[
            iam.PolicyStatement(sid="ReadSeo", actions=["s3:GetObject"], resources=[base.bucket.arn_for_objects("seo/*")]),
            iam.PolicyStatement(sid="ListSeo", actions=["s3:ListBucket"], resources=[base.bucket.bucket_arn],
                                conditions={"StringLike": {"s3:prefix": ["seo/*"]}}),
            iam.PolicyStatement(sid="WriteDecisions", actions=["s3:PutObject"],
                                resources=[base.bucket.arn_for_objects(p) for p in ("seo/batches/*", "seo/pages/*", "seo/audit/*")]),
            iam.PolicyStatement(sid="Kms", actions=["kms:Decrypt", "kms:GenerateDataKey"], resources=[base.key.key_arn])])

        cdk.CfnOutput(self, "OwnerPolicyName", value=owner.managed_policy_name)
        cdk.CfnOutput(self, "SiteBucket", value=site.bucket_name)
        cdk.CfnOutput(self, "SiteCdnDomain", value=dist.distribution_domain_name)
        cdk.CfnOutput(self, "RuntimeArn", value=base.runtime.agent_runtime_arn)
        cdk.CfnOutput(self, "BucketName", value=base.bucket.bucket_name)


app = cdk.App()
ctx = app.node.try_get_context
ProgrammaticSeoStack(
    app,
    f"ProgrammaticSeo-{ctx('env') or 'dev'}",
    env_name=ctx("env") or "dev",
    model_id=ctx("model_id") or "CONFIGURE_MODEL_ID",
    fast_model_id=ctx("fast_model_id") or "CONFIGURE_FAST_MODEL_ID",
    model_arns=(ctx("model_arns") or "arn:aws:bedrock:*::foundation-model/*").split(","),
    env=cdk.Environment(account=ctx("account"), region=ctx("region") or "us-east-1"),
)
app.synth()
