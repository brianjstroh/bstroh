"""Isolated hosting for Ida's bakery workbook."""

from pathlib import Path
from shutil import copytree, ignore_patterns
from tempfile import TemporaryDirectory

import boto3
from aws_cdk import App, Duration, Environment, RemovalPolicy, Stack
from aws_cdk import aws_apigatewayv2 as api
from aws_cdk import aws_apigatewayv2_integrations as integrations
from aws_cdk import aws_certificatemanager as acm
from aws_cdk import aws_dynamodb as dynamodb
from aws_cdk import aws_iam as iam
from aws_cdk import aws_lambda as lambda_
from aws_cdk import aws_logs as logs
from aws_cdk import aws_route53 as route53
from aws_cdk import aws_route53_targets as targets
from aws_cdk import aws_secretsmanager as secretsmanager
from constructs import Construct


class AutumnBountyStack(Stack):
  def __init__(
    self,
    scope: Construct,
    construct_id: str,
    *,
    env: Environment,
    zone: route53.IHostedZone | None = None,
  ) -> None:
    super().__init__(scope, construct_id, env=env)
    if zone is None:
      zone = route53.HostedZone.from_lookup(
        self, "BstrohZone", domain_name="bstroh.com"
      )
    subdomain = "idas"
    hostname = f"{subdomain}.bstroh.com"
    secret = secretsmanager.Secret.from_secret_name_v2(
      self, "Login", "autumn-bounty/login"
    )
    table = dynamodb.Table(
      self,
      "Workbook",
      partition_key=dynamodb.Attribute(name="kind", type=dynamodb.AttributeType.STRING),
      sort_key=dynamodb.Attribute(name="recordKey", type=dynamodb.AttributeType.STRING),
      billing_mode=dynamodb.BillingMode.PAY_PER_REQUEST,
      point_in_time_recovery_specification=dynamodb.PointInTimeRecoverySpecification(
        point_in_time_recovery_enabled=True,
      ),
      deletion_protection=True,
      removal_policy=RemovalPolicy.RETAIN,
    )
    source = Path(__file__).resolve().parent
    with TemporaryDirectory(prefix="autumn-bounty-") as asset:
      copytree(
        source,
        Path(asset) / source.name,
        ignore=ignore_patterns(
          "instance",
          "infra.py",
          "__pycache__",
          "*.pyc",
        ),
      )
      app = lambda_.Function(
        self,
        "App",
        runtime=lambda_.Runtime.PYTHON_3_13,
        handler="autumn_bounty.lambda_handler.handler",
        code=lambda_.Code.from_asset(asset),
        timeout=Duration.seconds(15),
        memory_size=256,
        log_group=logs.LogGroup(
          self, "AppLogs", retention=logs.RetentionDays.ONE_MONTH
        ),
        environment={
          "BOUNTY_TABLE": table.table_name,
          "BOUNTY_SECRET": secret.secret_name,
          "BOUNTY_ORIGIN": f"https://{hostname}",
        },
      )
    secret.grant_read(app)
    app.add_to_role_policy(
      iam.PolicyStatement(
        actions=[
          "secretsmanager:PutSecretValue",
          "secretsmanager:UpdateSecretVersionStage",
        ],
        resources=[f"{secret.secret_arn}-??????"],
      )
    )
    table.grant(app, "dynamodb:Query", "dynamodb:PutItem")
    certificate = acm.Certificate(
      self,
      "Certificate",
      domain_name=hostname,
      validation=acm.CertificateValidation.from_dns(zone),
    )
    domain = api.DomainName(
      self, "Domain", domain_name=hostname, certificate=certificate
    )
    integration = integrations.HttpLambdaIntegration("WorkbookIntegration", app)
    gateway = api.HttpApi(
      self,
      "WorkbookApi",
      default_integration=integration,
      default_domain_mapping=api.DomainMappingOptions(domain_name=domain),
      disable_execute_api_endpoint=True,
    )
    gateway.add_routes(
      path="/api/login", methods=[api.HttpMethod.POST], integration=integration
    )
    stage = gateway.default_stage
    assert stage is not None
    stage_node = stage.node.default_child
    assert isinstance(stage_node, api.CfnStage)
    stage_node.default_route_settings = api.CfnStage.RouteSettingsProperty(
      throttling_burst_limit=35,
      throttling_rate_limit=15,
    )
    stage_node.route_settings = {
      "POST /api/login": {"ThrottlingBurstLimit": 10, "ThrottlingRateLimit": 2},
    }
    route53.ARecord(
      self,
      "Dns",
      zone=zone,
      record_name=subdomain,
      target=route53.RecordTarget.from_alias(
        targets.ApiGatewayv2DomainProperties(
          domain.regional_domain_name, domain.regional_hosted_zone_id
        )
      ),
    )


def main() -> None:
  app = App()
  account = str(boto3.client("sts").get_caller_identity()["Account"])
  AutumnBountyStack(
    app, "AutumnBounty", env=Environment(account=account, region="us-east-1")
  )
  app.synth()


if __name__ == "__main__":
  main()
