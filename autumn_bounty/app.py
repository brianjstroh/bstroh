"""Inventory and order API. The local server and Lambda run the same application."""

import base64
import hmac
import json
import mimetypes
import re
import time
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from http import HTTPStatus
from http.cookies import CookieError, SimpleCookie
from pathlib import Path

from .workbook import (
  DEFAULT_YIELD,
  SIZES,
  catalog,
  flavor_name,
  shifted,
  shop_day,
  workbook,
)

COOKIE = "autumn_bounty"
SESSION_SECONDS = 90 * 24 * 60 * 60
MIN_PASSWORD_LENGTH = 8
MAX_PASSWORD_LENGTH = 512
MAX_BODY = 32_000
STATIC = Path(__file__).with_name("static")
STATIC_ROUTES = {
  "/": "index.html",
  "/admin": "index.html",
  "/app.css": "app.css",
  "/app.js": "app.js",
  "/idas-logo.svg": "idas-logo.svg",
  "/preview": "preview.html",
}
REQUEST_ID = re.compile(r"[a-f0-9]{32}")


class Invalid(ValueError):
  pass


@dataclass
class Response:
  status: int
  body: bytes
  headers: dict = field(default_factory=dict)


def json_response(payload, status=HTTPStatus.OK, **headers):
  return Response(
    status,
    json.dumps(payload).encode(),
    {"Content-Type": "application/json; charset=utf-8", **headers},
  )


def cleaned(value, max_length, label, *, required=True):
  if not isinstance(value, str):
    raise Invalid(f"Enter {label}.")
  value = " ".join(value.split())
  if len(value) > max_length or (required and not value):
    raise Invalid(f"Check {label}. The limit is {max_length} characters.")
  return value


def number(value, label, *, low=0, high=9999):
  if type(value) is not int or not low <= value <= high:
    raise Invalid(f"Enter a whole number from {low} to {high} for {label}.")
  return value


def triplet(payload, key, *, optional=False):
  values = payload.get(key)
  if not isinstance(values, list) or len(values) != len(SIZES):
    raise Invalid(f"Enter {key} counts for the three cupcake sizes.")
  return [
    None if optional and value is None else number(value, f"{size.lower()} {key}")
    for size, value in zip(SIZES, values, strict=True)
  ]


def iso_day(value, label):
  try:
    parsed = date.fromisoformat(value)
    if parsed.isoformat() == value and 2000 <= parsed.year <= 2100:
      return value
  except (TypeError, ValueError):
    pass
  raise Invalid(f"Choose a valid {label}.")


class App:
  def __init__(self, store, config, *, local=False, demo=False, password_writer=None):
    self.store = store
    self.local = local
    self.demo = demo
    self._config = config
    self._password_writer = password_writer
    self.origin = config["origin"]
    self.key = config["session_key"].encode()
    staff = config["staff_password"]
    admin = config["admin_password"]
    if not demo and (
      len(self.key) < 32
      or not all(
        MIN_PASSWORD_LENGTH <= len(value) <= MAX_PASSWORD_LENGTH
        for value in (staff, admin)
      )
      or staff == admin
    ):
      raise ValueError(
        "Set distinct passwords of at least 8 characters and a valid session key."
      )
    self._password_key = self.key
    self.staff_digest = self.password_digest(staff)
    self.admin_digest = self.password_digest(admin)
    # Changing either password revokes remembered sessions after the restart.
    self.key = hmac.digest(self.key, self.staff_digest + self.admin_digest, "sha256")

  def password_digest(self, password):
    return hmac.digest(self._password_key, password.encode(), "sha256")

  def cookie(self, value, age):
    secure = "" if self.local else "; Secure"
    return f"{COOKIE}={value}; Path=/; Max-Age={age}; HttpOnly; SameSite=Lax{secure}"

  def token(self, user):
    raw = {**user, "expires": int(time.time()) + SESSION_SECONDS}
    value = base64.urlsafe_b64encode(json.dumps(raw).encode()).decode()
    return value + "." + hmac.digest(self.key, value.encode(), "sha256").hex()

  def user(self, headers):
    try:
      cookie = SimpleCookie(headers.get("cookie", ""))
      value, signature = cookie[COOKIE].value.split(".")
      expected = hmac.digest(self.key, value.encode(), "sha256").hex()
      if hmac.compare_digest(signature, expected):
        payload = json.loads(base64.urlsafe_b64decode(value))
        if payload["expires"] > time.time():
          return {"name": payload["name"], "role": payload["role"]}
    except (CookieError, KeyError, ValueError):
      pass
    return None

  def handle(self, method, path, query, headers, body):
    today = shop_day().isoformat()
    try:
      response = self.route(method, path, query, headers, body, today)
    except Invalid as error:
      response = json_response({"error": str(error)}, HTTPStatus.BAD_REQUEST)
    response.headers.update(
      {
        "Cache-Control": "no-store",
        "X-Content-Type-Options": "nosniff",
        "Referrer-Policy": "same-origin",
        "Content-Security-Policy": (
          "default-src 'self'; base-uri 'none'; form-action 'self'; "
          "frame-ancestors 'self'; object-src 'none'"
        ),
      }
    )
    return response

  def route(self, method, path, query, headers, body, today):
    if (
      method in ("GET", "HEAD")
      and path in STATIC_ROUTES
      and (path != "/preview" or self.demo)
    ):
      filename = STATIC / STATIC_ROUTES[path]
      content_type = mimetypes.guess_type(filename.name)[0]
      return Response(
        200,
        filename.read_bytes(),
        {
          "Content-Type": f"{content_type}; charset=utf-8",
        },
      )
    user = self.user(headers)
    if method == "GET" and path == "/api/session":
      return json_response({"user": user, "today": today, "demo": self.demo})
    if method == "GET" and path == "/api/workbook":
      if not user:
        return json_response({"error": "Please sign in."}, HTTPStatus.UNAUTHORIZED)
      day = iso_day(query.get("day", [today])[0], "workbook date")
      return json_response(workbook(self.store, day, today))
    if method != "POST" or not path.startswith("/api/"):
      return json_response(
        {"error": "This page could not be found."}, HTTPStatus.NOT_FOUND
      )
    if headers.get("origin") != self.origin:
      return json_response({"error": "Open the app from its home address."}, 403)
    if headers.get("content-type", "").split(";")[0] != "application/json":
      return json_response({"error": "Use a JSON request."}, 415)
    if len(body) > MAX_BODY:
      return json_response({"error": "This submission is too large."}, 413)
    try:
      payload = json.loads(body)
    except ValueError as error:
      raise Invalid("This submission could not be read.") from error
    if not isinstance(payload, dict):
      raise Invalid("This submission could not be read.")
    if path == "/api/login":
      return self.login(payload)
    if path == "/api/logout":
      return json_response({}, **{"Set-Cookie": self.cookie("", 0)})
    if not user:
      return json_response({"error": "Please sign in."}, 401)
    kind = path.removeprefix("/api/")
    if kind in ("flavor", "counts", "void", "passwords") and user["role"] != "admin":
      return json_response({"error": "This action requires Autumn’s sign-in."}, 403)
    if kind not in ("sale", "order", "flavor", "counts", "void", "passwords"):
      return json_response({"error": "This action could not be found."}, 404)
    key = payload.get("id")
    if not isinstance(key, str) or not REQUEST_ID.fullmatch(key):
      raise Invalid("Refresh the app and try saving again.")
    if kind == "passwords":
      return self.update_passwords(user, payload, key)
    index_day, details = self.entry(kind, payload, key, today)
    entry = {
      "id": key,
      "kind": kind,
      "day": index_day,
      "made": today,
      "by": user["name"],
      "at": datetime.now(UTC).isoformat(timespec="microseconds"),
      **details,
    }
    self.store.add(kind, f"{index_day}#{key}", entry)
    return json_response({"saved": True})

  def login(self, payload):
    name = cleaned(payload.get("name"), 48, "your name")
    password = payload.get("password")
    if not isinstance(password, str) or len(password) > MAX_PASSWORD_LENGTH:
      raise Invalid("Enter the team or Autumn password.")
    digest = self.password_digest(password)
    admin = hmac.compare_digest(digest, self.admin_digest)
    staff = hmac.compare_digest(digest, self.staff_digest)
    if not admin and not staff:
      return json_response({"error": "Check your password and try again."}, 401)
    user = {"name": "Autumn" if admin else name, "role": "admin" if admin else "staff"}
    return json_response(
      {"user": user},
      **{
        "Set-Cookie": self.cookie(self.token(user), SESSION_SECONDS),
      },
    )

  def update_passwords(self, user, payload, request_id):
    if self._password_writer is None:
      return json_response(
        {"error": "Password updates are available in production."}, 403
      )
    current = payload.get("current_password")
    if (
      not isinstance(current, str)
      or len(current) > MAX_PASSWORD_LENGTH
      or not hmac.compare_digest(self.password_digest(current), self.admin_digest)
    ):
      return json_response({"error": "The current admin password is incorrect."}, 403)

    changes = {}
    for key in ("staff_password", "admin_password"):
      new = payload.get(key, "")
      if new == "":
        continue
      if (
        not isinstance(new, str)
        or not MIN_PASSWORD_LENGTH <= len(new) <= MAX_PASSWORD_LENGTH
      ):
        raise Invalid("New passwords must be 8 to 512 characters.")
      if new != self._config[key]:
        changes[key] = new
    if not changes:
      raise Invalid("Enter a different password for at least one role.")
    updated = {**self._config, **changes}
    if updated["staff_password"] == updated["admin_password"]:
      raise Invalid("Staff and admin passwords must be different.")

    new_app = App(self.store, updated, local=self.local, demo=self.demo)
    self._password_writer(request_id, changes)
    return json_response(
      {"saved": True},
      **{"Set-Cookie": new_app.cookie(new_app.token(user), SESSION_SECONDS)},
    )

  def entry(self, kind, payload, key, today):
    if kind == "void":
      target = payload.get("target")
      day = iso_day(payload.get("day"), "entry date")
      entry_kind = payload.get("targetKind")
      if entry_kind not in ("sale", "order") or not any(
        record["id"] == target for record in self.store.read(entry_kind, day, day)
      ):
        raise Invalid("Choose a sales entry or order to void.")
      return day, {
        "target": target,
        "targetKind": entry_kind,
        "reason": cleaned(payload.get("reason"), 160, "a reason"),
      }
    if kind == "order":
      return self.order(payload, today)
    day = (
      today if kind in ("flavor", "sale") else iso_day(payload.get("day"), "bake date")
    )
    flavors = {flavor["id"]: flavor for flavor in catalog(self.store, day)}
    flavor_id = payload.get("flavorId")
    if not isinstance(flavor_id, str):
      raise Invalid("Choose a flavor.")
    flavor = flavors.get(flavor_id)
    if kind == "flavor":
      active = payload.get("active", True)
      if type(active) is not bool or (flavor_id and not flavor):
        raise Invalid("Choose an existing flavor or add a new one.")
      name = flavor_name(cleaned(payload.get("name"), 60, "a flavor name"))
      if any(
        item["name"].casefold() == name.casefold()
        and item["id"] != (flavor_id or key)
        and item["active"]
        and active
        for item in flavors.values()
      ):
        raise Invalid("A flavor with that name already exists.")
      return day, {
        "flavor": {
          "id": flavor_id or key,
          "name": name,
          "active": active,
          "par": triplet(payload, "par"),
          "yield": (
            list(DEFAULT_YIELD)
            if not flavor_id and "yield" not in payload
            else triplet(payload, "yield")
          ),
        }
      }
    if not flavor or (kind == "sale" and not flavor["active"]):
      raise Invalid("Choose an available flavor.")
    details = {"flavorId": flavor_id, "name": flavor["name"]}
    if kind == "sale":
      quantities = triplet(payload, "qty")
      if not any(quantities):
        raise Invalid("Enter at least one sold quantity.")
      return day, {**details, "qty": quantities}
    batches = payload.get("restockBatches")
    if batches is not None and (
      type(batches) not in (int, float) or not 0 <= batches <= 9999 or batches * 2 % 1
    ):
      raise Invalid(
        "Enter restock batches in half-batch increments, or leave it blank."
      )
    return day, {
      **details,
      "opening": triplet(payload, "opening", optional=True),
      "special": triplet(payload, "special"),
      "restockBatches": batches,
    }

  def order(self, payload, today):
    bake = iso_day(payload.get("bake"), "bake date")
    due = iso_day(payload.get("due"), "pickup date")
    if not today <= bake <= due <= shifted(today, 365):
      raise Invalid(
        "Choose a bake date from today through pickup, within the next year."
      )
    flavors = {flavor["id"]: flavor for flavor in catalog(self.store, today)}
    lines = payload.get("items")
    if not isinstance(lines, list) or not 1 <= len(lines) <= 30:
      raise Invalid("Add between one and 30 order items.")
    items = []
    for line in lines:
      if not isinstance(line, dict):
        raise Invalid("Check the order items.")
      qty = number(line.get("qty"), "order quantity", low=1)
      flavor_id = line.get("flavorId")
      cake = line.get("kind") == "cake"
      flavor = flavors.get(flavor_id) if isinstance(flavor_id, str) else None
      if cake or flavor_id == "":
        name = cleaned(line.get("name"), 100, "a description for the custom item")
        if cake and flavor_id != "" and (not flavor or not flavor["active"]):
          raise Invalid(
            "Choose an available flavor for the cake or leave it unassigned."
          )
        items.append(
          {
            "flavorId": flavor_id,
            "name": name,
            "qty": qty,
            "kind": "cake" if cake else "other",
          }
        )
        continue
      if not flavor or not flavor["active"]:
        raise Invalid("Choose an available flavor for each cupcake item.")
      size = number(line.get("size"), "order size", high=len(SIZES) - 1)
      fulfillment = line.get("fulfillment", "stock")
      if fulfillment not in ("stock", "bake"):
        raise Invalid("Choose whether the cupcakes come from stock or need baking.")
      items.append(
        {
          "flavorId": flavor_id,
          "name": flavor["name"],
          "size": size,
          "qty": qty,
          "fulfillment": fulfillment,
        }
      )
    return bake, {
      "taken": today,
      "due": due,
      "items": items,
      "reference": cleaned(payload.get("reference"), 80, "an order reference"),
      "notes": cleaned(payload.get("notes", ""), 500, "order notes", required=False),
    }
