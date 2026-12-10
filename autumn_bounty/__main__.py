"""Run the local renderer with demo data, or supply a private config file."""

import argparse
import json
import secrets
from contextlib import suppress
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from .app import MAX_BODY, App
from .store import LocalStore
from .workbook import DEFAULT_YIELD, catalog, shifted, shop_day


def seed(store):
  today = shop_day().isoformat()

  def add(kind, index, day=today, **fields):
    key = f"demo-{kind}-{index}"
    store.add(
      kind,
      f"{day}#{key}",
      {
        "id": key,
        "kind": kind,
        "day": day,
        "made": today,
        "at": datetime.now(UTC).isoformat(),
        **fields,
      },
    )

  examples = (
    ("chocolate", [24, 12, 12], [6, 3, 5]),
    ("vanilla", [24, 12, 12], [6, 4, 1]),
    ("red-velvet", [12, 8, 8], [6, 0, 0]),
    ("gingerbread", [12, 8, 8], [0, 0, 0]),
    ("lemon", [12, 8, 8], [4, 0, 0]),
  )
  flavors = {flavor["id"]: flavor for flavor in catalog(store, today)}
  existing = {record["id"]: record for record in store.read("flavor", today, today)}
  for index, (key, par, sold) in enumerate(examples):
    flavor = flavors[key]
    previous = existing.get(f"demo-flavor-{index}")
    if previous and previous["flavor"]["yield"] == [24, 12, 8]:
      # Upgrade the demo fixture without taking precedence over user edits.
      add(
        "flavor",
        f"{index}-default-yields",
        by="Autumn",
        at=previous["at"],
        flavor={**previous["flavor"], "yield": list(DEFAULT_YIELD)},
      )
    add(
      "flavor",
      index,
      by="Autumn",
      flavor={**flavor, "par": par, "yield": list(DEFAULT_YIELD)},
    )
    add(
      "counts",
      index,
      by="Autumn",
      flavorId=key,
      name=flavor["name"],
      opening=[None] * 3,
      special=[0] * 3,
    )
    if any(sold):
      add("sale", index, by="Jamie", flavorId=key, name=flavor["name"], qty=sold)
  add(
    "order",
    0,
    by="Morgan",
    taken=today,
    due=shifted(today, 1),
    reference="Winter birthday",
    notes="Pack the minis separately.",
    items=[
      {
        "flavorId": "chocolate",
        "name": "Chocolate",
        "size": 0,
        "qty": 6,
        "fulfillment": "stock",
      },
      {"flavorId": "vanilla", "name": "8-inch vanilla cake", "qty": 1, "kind": "cake"},
    ],
  )
  add(
    "order",
    1,
    shifted(today, 2),
    by="Jamie",
    taken=today,
    due=shifted(today, 3),
    reference="Office celebration",
    notes="",
    items=[
      {
        "flavorId": "vanilla",
        "name": "Vanilla",
        "size": 2,
        "qty": 36,
        "fulfillment": "bake",
      }
    ],
  )


def main():
  parser = argparse.ArgumentParser(description=__doc__)
  parser.add_argument("--port", type=int, default=8765)
  parser.add_argument("--config", type=Path)
  parser.add_argument("--database", type=Path)
  args = parser.parse_args()
  origin = f"http://127.0.0.1:{args.port}"
  app_dir = Path(__file__).parent / "instance"
  demo = args.config is None
  if demo:
    # Loopback-only and intentionally separate from any private inventory.
    app_dir.mkdir(exist_ok=True)
    key_path = app_dir / "demo-session.key"
    if not key_path.exists():
      key_path.write_text(secrets.token_hex(32), encoding="ascii")
    config = {
      "session_key": key_path.read_text(encoding="ascii"),
      "staff_password": "demo-staff",
      "admin_password": "demo-autumn",
    }
  else:
    config = json.loads(args.config.read_text(encoding="utf-8-sig"))
  database = args.database or app_dir / ("demo.sqlite3" if demo else "private.sqlite3")
  store = LocalStore(database)
  if demo:
    seed(store)
  app = App(store, {**config, "origin": origin}, local=True, demo=demo)

  class Handler(BaseHTTPRequestHandler):
    def respond(self):
      try:
        length = int(self.headers.get("Content-Length", "0"))
      except ValueError:
        length = -1
      if not 0 <= length <= MAX_BODY:
        self.send_error(413)
        return
      location = urlsplit(self.path)
      response = app.handle(
        self.command,
        location.path,
        parse_qs(location.query),
        {key.lower(): value for key, value in self.headers.items()},
        self.rfile.read(length),
      )
      self.send_response(response.status)
      for key, value in response.headers.items():
        self.send_header(key, value)
      self.send_header("Content-Length", str(len(response.body)))
      self.end_headers()
      if self.command != "HEAD":
        self.wfile.write(response.body)

    do_GET = respond
    do_HEAD = respond
    do_POST = respond

  print(f"Autumn’s Bounty · {origin}" + ("/preview" if demo else ""), flush=True)
  with (
    ThreadingHTTPServer(("127.0.0.1", args.port), Handler) as server,
    suppress(KeyboardInterrupt),
  ):
    server.serve_forever()


if __name__ == "__main__":
  main()
