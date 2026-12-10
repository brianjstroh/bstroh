"""AWS HTTP API v2 adapter for the Autumn's Bounty application."""

import base64
import json
import os
from functools import cache
from urllib.parse import parse_qs

from .app import App
from .store import DynamoStore


@cache
def application():
  import boto3

  secret = boto3.client("secretsmanager").get_secret_value(
    SecretId=os.environ["BOUNTY_SECRET"],
  )
  config = json.loads(secret["SecretString"])
  config["origin"] = os.environ["BOUNTY_ORIGIN"]
  return App(DynamoStore(os.environ["BOUNTY_TABLE"]), config)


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
