"""Bakery counts, date rules and production board calculations."""

import re
from collections import defaultdict
from datetime import UTC, date, datetime, timedelta
from fractions import Fraction
from math import ceil
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

SIZES = ("Minis", "Kids", "Gourmet")
DEFAULT_YIELD = (144, 72, 36)
LEGACY_CAKE = re.compile(r"\bcakes?\b(?!\s+pops?\b)", re.IGNORECASE)
FLAVORS = {
  "chocolate": "Chocolate",
  "red-velvet": "Red Velvet",
  "vanilla": "Vanilla",
  "peanut-butter": "Peanut Butter",
  "carrot": "Carrot",
  "lemon": "Lemon",
  "lemon-poppy": "Lemon Poppy",
  "confetti": "Funfetti",
  "gingerbread": "Gingerbread",
  "eggnog": "Eggnog",
  "gluten-free-chocolate": "GF Chocolate",
  "gluten-free-vanilla": "GF Vanilla",
  "gluten-free-gingerbread": "GF Gingerbread",
  "gluten-free-strawberry": "GF Strawberry",
  "all-free-chocolate": "AF Chocolate",
  "all-free-lemon": "AF Lemon",
  "all-free-carrot": "AF Carrot",
  "all-free-peanut-butter": "AF Peanut Butter",
  "pup": "Pup Cupcakes",
}


def shop_day():
  now = datetime.now(UTC)
  try:
    return now.astimezone(ZoneInfo("America/Los_Angeles")).date()
  except ZoneInfoNotFoundError:
    # Windows Python may lack the IANA database. Current US Pacific DST starts
    # on the second Sunday in March and ends on the first Sunday in November.
    march = datetime(now.year, 3, 8, 10, tzinfo=UTC)
    november = datetime(now.year, 11, 1, 9, tzinfo=UTC)
    start = march + timedelta(days=(6 - march.weekday()) % 7)
    end = november + timedelta(days=(6 - november.weekday()) % 7)
    return (now - timedelta(hours=7 if start <= now < end else 8)).date()


def shifted(day, days):
  return (date.fromisoformat(day) + timedelta(days=days)).isoformat()


def flavor_name(name):
  if name.casefold() == "confetti":
    return FLAVORS["confetti"]
  name = re.sub(r"^All[- ]Free\b", "AF", name, flags=re.IGNORECASE)
  return re.sub(r"^Gluten[- ]Free\b", "GF", name, flags=re.IGNORECASE)


def display_record(record):
  kind = record["kind"]
  if kind in ("sale", "counts"):
    return {**record, "name": flavor_name(record["name"])}
  if kind == "flavor":
    flavor = record["flavor"]
    return {**record, "flavor": {**flavor, "name": flavor_name(flavor["name"])}}
  if kind == "order":
    return {
      **record,
      "items": [
        {**item, "name": flavor_name(item["name"])} if "size" in item else item
        for item in record["items"]
      ],
    }
  return record


def catalog(store, day):
  flavors = {
    key: {
      "id": key,
      "name": name,
      "active": True,
      "par": [0] * 3,
      "yield": list(DEFAULT_YIELD),
    }
    for key, name in FLAVORS.items()
  }
  for record in ordered(store.read("flavor", "", day)):
    flavor = display_record(record)["flavor"]
    flavors[flavor["id"]] = flavor
  return list(flavors.values())


def ordered(records):
  return sorted(records, key=lambda record: (record["at"], record["id"]))


def workbook(store, day, today):
  flavors = catalog(store, day)
  sales = store.read("sale", day, day)
  counts = [
    {key: value for key, value in record.items() if key != "redmond"}
    for record in store.read("counts", day, day)
  ]
  board_orders = store.read("order", day, day)
  audit = store.read("flavor", day, day) + sales + counts + board_orders
  # The maximum order lead time is one year. Orders are indexed by bake day.
  due_by = shifted(day, 3)
  order_start = shifted(day, -365)
  orders = store.read("order", order_start, shifted(day, 365))
  voids = store.read("void", order_start, shifted(day, 365))
  removed = {record["target"] for record in voids}
  audit += [order for order in orders if order["taken"] == day]
  audit += [record for record in voids if day in (record["made"], record["day"])]
  unique = {record["id"]: record for record in audit}
  daily = {record["flavorId"]: record for record in ordered(counts)}
  board, stock = bake_plan(flavors, sales, daily, board_orders, removed)
  return {
    "day": day,
    "today": today,
    "flavors": flavors,
    "defaultYield": DEFAULT_YIELD,
    "board": board,
    "stock": stock,
    "taken": [
      display_record(order)
      for order in reversed(ordered(orders))
      if order["taken"] == day and order["id"] not in removed
    ],
    "upcoming": sorted(
      (
        display_record(order)
        for order in orders
        if day <= order["due"] <= due_by and order["id"] not in removed
      ),
      key=lambda order: (order["due"], order["at"]),
    ),
    "history": [
      {**display_record(record), "voided": record["id"] in removed}
      for record in reversed(ordered(unique.values()))
    ],
    "counts": {key: display_record(record) for key, record in daily.items()},
  }


def batch_fraction(quantities, yields):
  if any(qty and not value for qty, value in zip(quantities, yields, strict=True)):
    return None
  return sum(
    Fraction(qty, value) for qty, value in zip(quantities, yields, strict=True) if qty
  )


def stock_status(par, on_hand, restock):
  if any(
    target and 2 * qty <= target for target, qty in zip(par, on_hand, strict=True)
  ):
    return "low"
  if any(restock):
    return "short"
  return "ready" if any(par) else "unset"


def bake_plan(flavors, sales, daily, orders, removed):
  sold = defaultdict(lambda: [0, 0, 0])
  special = defaultdict(lambda: [0, 0, 0])
  cakes = defaultdict(list)
  other = []
  for entry in sales:
    if entry["id"] not in removed:
      for index, qty in enumerate(entry["qty"]):
        sold[entry["flavorId"]][index] += qty
  for order in orders:
    if order["id"] in removed:
      continue
    for item in order["items"]:
      is_cake = item.get("kind") == "cake" or (
        "kind" not in item and not item["flavorId"] and LEGACY_CAKE.search(item["name"])
      )
      if is_cake:
        cakes[item["flavorId"]].append(
          {
            **item,
            "reference": order["reference"],
            "notes": order["notes"],
          }
        )
      elif item["flavorId"]:
        if item.get("fulfillment") != "stock":
          special[item["flavorId"]][item["size"]] += item["qty"]
      else:
        other.append({**item, "reference": order["reference"], "notes": order["notes"]})

  rows = []
  stock = {}
  for flavor in flavors:
    key = flavor["id"]
    count = daily.get(key, {})
    opening = count.get("opening", [None] * 3)
    extras = count.get("special", [0] * 3)
    override = count.get("restockBatches")
    par = flavor["par"] if flavor["active"] else [0] * 3
    on_hand = [
      (target if start is None else start) - number
      for target, start, number in zip(par, opening, sold[key], strict=True)
    ]
    restock = [max(0, target - qty) for target, qty in zip(par, on_hand, strict=True)]
    yields = flavor["yield"]
    restock_fraction = batch_fraction(restock, yields)
    stock[key] = {
      "status": stock_status(par, on_hand, restock),
      "automaticBatches": None
      if restock_fraction is None
      else ceil(2 * restock_fraction) / 2,
    }
    ordered_qty = [
      quantity + extra for quantity, extra in zip(special[key], extras, strict=True)
    ]
    bake_restock = [0] * 3 if override == 0 else restock
    quantities = [a + b for a, b in zip(bake_restock, ordered_qty, strict=True)]
    if not any(quantities) and not override and not cakes[key]:
      continue
    order_fraction = batch_fraction(ordered_qty, yields)
    planned_restock = restock_fraction if override is None else Fraction(override)
    batches = (
      None
      if planned_restock is None or order_fraction is None
      else (ceil(2 * (planned_restock + order_fraction)) / 2)
    )
    rows.append(
      {
        "name": flavor["name"],
        "qty": quantities,
        "restock": bake_restock,
        "special": ordered_qty,
        "cakes": cakes[key],
        "restockOverride": override,
        "batches": batches,
      }
    )
  return {"rows": rows, "cakes": cakes[""], "other": other}, stock
