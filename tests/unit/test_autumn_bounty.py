"""Check how the bakery workbook carries staff entries onto the production board."""

import json
from http.cookies import SimpleCookie
from unittest.mock import Mock
from uuid import uuid4

import boto3
import pytest
from boto3.dynamodb.conditions import Key

from autumn_bounty.app import COOKIE, App
from autumn_bounty.store import DynamoStore, LocalStore
from autumn_bounty.workbook import catalog, shifted

ORIGIN = "http://127.0.0.1:8765"
CONFIG = {
  "origin": ORIGIN,
  "session_key": "test-key-only" * 5,
  "staff_password": "test staff sign-in only",
  "admin_password": "test admin sign-in only",
}


def test_hosted_catalog_queries_without_an_empty_sort_key(monkeypatch):
  resource = Mock()
  table = resource.Table.return_value
  table.query.return_value = {"Items": []}
  monkeypatch.setattr(boto3, "resource", lambda service: resource)
  store = DynamoStore("Workbook")
  day = "2026-12-10"

  assert catalog(store, day)
  table.query.assert_called_once_with(
    KeyConditionExpression=Key("kind").eq("flavor") & Key("recordKey").lte(day + "~"),
    ConsistentRead=True,
  )


@pytest.fixture
def client(tmp_path):
  store = LocalStore(tmp_path / "bakery.db")
  config = CONFIG.copy()

  def update_passwords(_request_id, changes):
    config.update(changes)

  def call(path, data=None, cookie="", origin=ORIGIN):
    app = App(store, config.copy(), local=True, password_writer=update_passwords)
    response = app.handle(
      "POST" if data is not None else "GET",
      f"/api/{path.partition('?')[0]}",
      {"day": [path.partition("=")[2]]} if "?" in path else {},
      {"origin": origin, "content-type": "application/json", "cookie": cookie},
      json.dumps(data).encode() if data is not None else b"",
    )
    return response, json.loads(response.body)

  return call


def login(client, role, name):
  response, result = client(
    "login", {"name": name, "password": CONFIG[role + "_password"]}
  )
  cookie = SimpleCookie(response.headers["Set-Cookie"])[COOKIE]
  assert cookie["httponly"]
  assert int(cookie["max-age"]) == 90 * 86400
  return cookie.OutputString().split(";", 1)[0], result["user"]


def record(client, path, cookie, **fields):
  return client(path, {"id": uuid4().hex, **fields}, cookie)


def test_admin_can_update_passwords_and_keep_a_valid_session(client):
  staff, _ = login(client, "staff", "Jamie")
  admin, _ = login(client, "admin", "Autumn")
  fields = {
    "current_password": CONFIG["admin_password"],
    "staff_password": "Staff789",
    "admin_password": "Admin789",
  }
  assert record(client, "passwords", staff, **fields)[0].status == 403
  assert (
    record(client, "passwords", admin, **{**fields, "current_password": "Wrong789"})[
      0
    ].status
    == 403
  )
  assert (
    record(client, "passwords", admin, **{**fields, "staff_password": "short"})[
      0
    ].status
    == 400
  )
  assert (
    record(client, "passwords", admin, **{**fields, "staff_password": "Admin789"})[
      0
    ].status
    == 400
  )

  response, body = record(client, "passwords", admin, **fields)
  assert response.status == 200
  assert body == {"saved": True}
  replacement = response.headers["Set-Cookie"].split(";", 1)[0]
  assert client("session", cookie=replacement)[1]["user"]["role"] == "admin"
  assert client("session", cookie=admin)[1]["user"] is None
  assert client("session", cookie=staff)[1]["user"] is None
  for role, name in (("staff", "Jamie"), ("admin", "Autumn")):
    key = role + "_password"
    assert client("login", {"name": name, "password": CONFIG[key]})[0].status == 401
    assert (
      client("login", {"name": name, "password": fields[key]})[1]["user"]["role"]
      == role
    )


def test_board_combines_restock_cupcake_orders_and_cakes(client):
  staff, _ = login(client, "staff", "Jamie")
  admin, _ = login(client, "admin", "Different name")
  today = client("session")[1]["today"]
  chocolate = {"flavorId": "chocolate"}
  fields = {**chocolate, "name": "Chocolate", "par": [12, 8, 16], "yield": [24, 12, 12]}
  assert record(client, "flavor", staff, **fields)[0].status == 403
  assert record(client, "flavor", admin, **fields)[0].status == 200

  assert (
    record(
      client,
      "counts",
      admin,
      **chocolate,
      day=today,
      opening=[14, None, 14],
      special=[0, 2, 0],
      redmond=[3, 0, 0],
    )[0].status
    == 200
  )
  sale = {"id": uuid4().hex, **chocolate, "qty": [4, 0, 1]}
  assert client("sale", sale, staff, origin="https://example.com")[0].status == 403
  assert client("sale", sale, staff)[0].status == 200
  assert client("sale", sale, staff)[0].status == 200

  order_id = uuid4().hex
  assert (
    client(
      "order",
      {
        "id": order_id,
        "bake": today,
        "due": shifted(today, 1),
        "reference": "Birthday",
        "notes": "Box separately.",
        "items": [
          {**chocolate, "size": 0, "qty": 3, "fulfillment": "bake"},
          {**chocolate, "kind": "cake", "name": "8-inch cake", "qty": 1},
          {"flavorId": "", "name": "Cake pops", "qty": 2},
        ],
      },
      staff,
    )[0].status
    == 200
  )

  data = client("workbook", cookie=staff)[1]
  assert data["board"]["rows"] == [
    {
      "name": "Chocolate",
      "qty": [5, 2, 3],
      "restock": [2, 0, 3],
      "special": [3, 2, 0],
      "cakes": [
        {
          **chocolate,
          "kind": "cake",
          "name": "8-inch cake",
          "qty": 1,
          "reference": "Birthday",
          "notes": "Box separately.",
        }
      ],
      "restockOverride": None,
      "batches": 1,
    }
  ]
  assert data["board"]["other"][0]["name"] == "Cake pops"
  assert "redmond" not in data["counts"]["chocolate"]
  assert data["taken"][0]["id"] == data["upcoming"][0]["id"] == order_id
  assert [item["by"] for item in data["history"] if item["kind"] == "sale"] == ["Jamie"]
  assert (
    record(
      client,
      "void",
      admin,
      day=today,
      target=order_id,
      targetKind="order",
      reason="Cancelled",
    )[0].status
    == 200
  )
  data = client("workbook", cookie=staff)[1]
  assert not data["taken"] and not data["upcoming"] and not data["board"]["other"]
  assert next(item for item in data["history"] if item["id"] == order_id)["voided"]


def test_stock_colors_and_daily_batch_override(client):
  staff, _ = login(client, "staff", "Jamie")
  admin, _ = login(client, "admin", "Autumn")
  today = client("session")[1]["today"]
  flavor = {"flavorId": "lemon"}
  assert (
    record(
      client,
      "flavor",
      admin,
      **flavor,
      name="Lemon",
      par=[12, 0, 0],
      **{"yield": [12, 0, 0]},
    )[0].status
    == 200
  )

  def stock():
    return client("workbook", cookie=staff)[1]["stock"]["lemon"]

  assert stock() == {"status": "ready", "automaticBatches": 0}
  assert record(client, "sale", staff, **flavor, qty=[4, 0, 0])[0].status == 200
  assert stock() == {"status": "short", "automaticBatches": 0.5}
  assert record(client, "sale", staff, **flavor, qty=[4, 0, 0])[0].status == 200
  assert stock() == {"status": "low", "automaticBatches": 1}
  daily = {**flavor, "day": today, "opening": [None] * 3, "special": [3, 0, 0]}
  assert record(client, "counts", admin, **daily, restockBatches=0.3)[0].status == 400
  assert record(client, "counts", admin, **daily, restockBatches=1.5)[0].status == 200
  board = client("workbook", cookie=staff)[1]["board"]
  assert board["rows"][0]["batches"] == 2
  assert board["rows"][0]["qty"] == [11, 0, 0]
  assert record(client, "counts", admin, **daily, restockBatches=0)[0].status == 200
  board = client("workbook", cookie=staff)[1]["board"]
  assert board["rows"][0]["batches"] == 0.5
  assert board["rows"][0]["qty"] == [3, 0, 0]
  assert record(client, "counts", admin, **daily, restockBatches=None)[0].status == 200
  board = client("workbook", cookie=staff)[1]["board"]
  assert board["rows"][0]["batches"] == 1


def test_only_separate_bake_cupcake_orders_add_production(client):
  staff, _ = login(client, "staff", "Jamie")
  today = client("session")[1]["today"]
  assert (
    record(
      client,
      "order",
      staff,
      bake=today,
      due=today,
      reference="Pickup",
      items=[
        {"flavorId": "vanilla", "size": 2, "qty": 6},
        {"flavorId": "vanilla", "size": 2, "qty": 36, "fulfillment": "bake"},
      ],
    )[0].status
    == 200
  )
  data = client("workbook", cookie=staff)[1]
  assert [item["fulfillment"] for item in data["taken"][0]["items"]] == [
    "stock",
    "bake",
  ]
  assert data["board"]["rows"][0]["qty"] == [0, 0, 36]
  assert data["board"]["rows"][0]["batches"] == 1


def test_future_order_survives_archiving_and_audit_stays_attributed(client):
  assert client("workbook")[0].status == 401
  admin, user = login(client, "admin", "Autumn")
  staff, _ = login(client, "staff", "Morgan")
  assert user == {"name": "Autumn", "role": "admin"}
  today = client("session")[1]["today"]
  tomorrow = shifted(today, 1)
  item = {"flavorId": "vanilla", "size": 1, "qty": 8, "fulfillment": "bake"}
  assert (
    record(
      client,
      "order",
      staff,
      bake=tomorrow,
      due=tomorrow,
      reference="Weekend",
      items=[item],
    )[0].status
    == 200
  )
  assert (
    record(
      client,
      "flavor",
      admin,
      flavorId="vanilla",
      name="Vanilla",
      par=[0, 0, 0],
      active=False,
      **{"yield": [24, 12, 8]},
    )[0].status
    == 200
  )
  assert (
    record(client, "sale", staff, flavorId="vanilla", qty=[0, 1, 0])[0].status == 400
  )
  assert client("workbook", cookie=staff)[1]["board"]["rows"] == []
  data = client(f"workbook?day={tomorrow}", cookie=staff)[1]
  assert data["board"]["rows"][0]["qty"] == [0, 8, 0]
  assert data["board"]["rows"][0]["batches"] == 1
  assert data["upcoming"][0]["by"] == "Morgan"


def test_new_flavor_can_retry_the_same_save(client):
  admin, _ = login(client, "admin", "Autumn")
  payload = {
    "id": uuid4().hex,
    "flavorId": "",
    "name": "Maple",
    "par": [12, 0, 0],
    "yield": [24, 0, 0],
  }
  assert client("flavor", payload, admin)[0].status == 200
  assert client("flavor", payload, admin)[0].status == 200
  assert client("flavor", {**payload, "id": uuid4().hex}, admin)[0].status == 400
  history = client("workbook", cookie=admin)[1]["history"]
  assert [event["flavor"]["name"] for event in history] == ["Maple"]


def test_default_batch_yields_preserve_flavor_overrides(client):
  admin, _ = login(client, "admin", "Autumn")
  data = client("workbook", cookie=admin)[1]
  assert data["defaultYield"] == [144, 72, 36]
  assert all(flavor["yield"] == [144, 72, 36] for flavor in data["flavors"])
  assert (
    record(client, "flavor", admin, flavorId="", name="Maple", par=[0, 0, 0])[0].status
    == 200
  )
  assert (
    record(
      client,
      "flavor",
      admin,
      flavorId="lemon",
      name="Lemon",
      par=[0, 0, 0],
      **{"yield": [100, 50, 25]},
    )[0].status
    == 200
  )
  yields = {
    flavor["name"]: flavor["yield"]
    for flavor in client("workbook", cookie=admin)[1]["flavors"]
  }
  assert yields["Maple"] == [144, 72, 36]
  assert yields["Lemon"] == [100, 50, 25]


def test_flavor_labels_use_current_names_with_the_same_ids(client):
  staff, _ = login(client, "staff", "Jamie")
  admin, _ = login(client, "admin", "Autumn")
  for flavor_id, label in {
    "all-free-chocolate": "AF Chocolate",
    "gluten-free-vanilla": "GF Vanilla",
    "confetti": "Funfetti",
  }.items():
    assert (
      record(client, "sale", staff, flavorId=flavor_id, qty=[1, 0, 0])[0].status == 200
    )
    data = client("workbook", cookie=staff)[1]
    assert (
      next(flavor for flavor in data["flavors"] if flavor["id"] == flavor_id)["name"]
      == label
    )
    assert (
      next(row for row in data["history"] if row.get("flavorId") == flavor_id)["name"]
      == label
    )
  response, _ = record(
    client,
    "flavor",
    admin,
    flavorId="",
    name="All Free Chocolate",
    par=[0, 0, 0],
  )
  assert response.status == 400
