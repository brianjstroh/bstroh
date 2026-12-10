"""Indexed, append-only records shared by the local and hosted versions."""

import json
import sqlite3
from contextlib import closing, suppress
from pathlib import Path


class LocalStore:
  def __init__(self, path):
    self.path = Path(path)
    self.path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path)) as db, db:
      db.execute("""
        CREATE TABLE IF NOT EXISTS records (
          kind TEXT, key TEXT, body TEXT, PRIMARY KEY (kind, key)
        )
      """)

  def add(self, kind, key, record):
    with closing(sqlite3.connect(self.path)) as db, db:
      db.execute(
        "INSERT OR IGNORE INTO records VALUES (?, ?, ?)",
        (kind, key, json.dumps(record)),
      )

  def read(self, kind, start, end):
    with closing(sqlite3.connect(self.path)) as db:
      return [
        json.loads(body)
        for (body,) in db.execute(
          "SELECT body FROM records WHERE kind = ? AND key BETWEEN ? AND ?",
          (kind, start, end + "~"),
        )
      ]


class DynamoStore:
  def __init__(self, table_name):
    import boto3

    self.table = boto3.resource("dynamodb").Table(table_name)

  def add(self, kind, key, record):
    with suppress(self.table.meta.client.exceptions.ConditionalCheckFailedException):
      self.table.put_item(
        Item={"kind": kind, "recordKey": key, "body": json.dumps(record)},
        ConditionExpression="attribute_not_exists(recordKey)",
      )

  def read(self, kind, start, end):
    from boto3.dynamodb.conditions import Key

    sort_key = Key("recordKey")
    upper_bound = end + "~"
    # An empty start means all history through end. DynamoDB rejects empty keys.
    date_range = (
      sort_key.between(start, upper_bound) if start else sort_key.lte(upper_bound)
    )
    query = {
      "KeyConditionExpression": Key("kind").eq(kind) & date_range,
      "ConsistentRead": True,
    }
    records = []
    while True:
      page = self.table.query(**query)
      records.extend(json.loads(item["body"]) for item in page["Items"])
      if "LastEvaluatedKey" not in page:
        return records
      query["ExclusiveStartKey"] = page["LastEvaluatedKey"]
