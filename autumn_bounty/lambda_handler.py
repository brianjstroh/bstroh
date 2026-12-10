"""AWS HTTP API v2 adapter for the Autumn's Bounty application."""

import base64
import json
import logging
import os
from functools import cache
from urllib.parse import parse_qs

from botocore.exceptions import ClientError

from .app import App, Invalid
from .store import DynamoStore


@cache
def aws_resources():
  import boto3

  return boto3.client("secretsmanager"), DynamoStore(os.environ["BOUNTY_TABLE"])


def write_password_version(client, name, expected, version, config):
  stage = f"bounty-update-{version}"
  client.put_secret_value(
    SecretId=name,
    ClientRequestToken=version,
    SecretString=json.dumps(config),
    VersionStages=[stage],
  )
  try:
    client.update_secret_version_stage(
      SecretId=name,
      VersionStage="AWSCURRENT",
      MoveToVersionId=version,
      RemoveFromVersionId=expected,
    )
  except client.exceptions.InvalidParameterException as error:
    raise Invalid(
      "The passwords changed during this update. Sign in again and retry."
    ) from error
  finally:
    try:
      client.update_secret_version_stage(
        SecretId=name,
        VersionStage=stage,
        RemoveFromVersionId=version,
      )
    except ClientError:
      logging.getLogger(__name__).warning(
        "Could not remove the password update staging label."
      )


def application():
  client, store = aws_resources()
  name = os.environ["BOUNTY_SECRET"]
  secret = client.get_secret_value(SecretId=name)
  config = json.loads(secret["SecretString"])

  def update(request_id, changes):
    write_password_version(
      client, name, secret["VersionId"], request_id, {**config, **changes}
    )

  return App(
    store, {**config, "origin": os.environ["BOUNTY_ORIGIN"]}, password_writer=update
  )


def handler(event, _context):
  headers = {key.lower(): value for key, value in (event.get("headers") or {}).items()}
  if event.get("cookies"):
    headers["cookie"] = "; ".join(event["cookies"])
  body = event.get("body") or ""
  body = base64.b64decode(body) if event.get("isBase64Encoded") else body.encode()
  method = event["requestContext"]["http"]["method"]
  response = application().handle(
    method,
    event["rawPath"],
    parse_qs(event.get("rawQueryString", "")),
    headers,
    body,
  )
  result = {
    "statusCode": response.status,
    "headers": response.headers,
    "body": "" if method == "HEAD" else response.body.decode(),
  }
  if cookie := response.headers.pop("Set-Cookie", None):
    result["cookies"] = [cookie]
  return result
