"""The iiko connector's real mode against a fake iikoCloud API (shapes from iiko's OpenAPI spec, 2026-10-13): the v2
sign-in and its one-hour token, the OLAP sales report split into 31-day pieces, stock balances page by page, and every
answer in its contract's shape. No real key is needed."""

from __future__ import annotations

import base64
import json
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest

from agentco import contracts
from agentco.runtime.connectors import load_python_tools

ROOT = Path(__file__).resolve().parent.parent
MARKET = ROOT / "marketplace"
BASE = "https://api-ru.iiko.services"
API_KEY, APP_ID, SECRET = "rest-api-key-123", "6f1c2d3e-0000-4000-8000-000000000001", "app-secret-456"
ORG1, ORG2 = "11111111-1111-4111-8111-111111111111", "22222222-2222-4222-8222-222222222222"

ORGS = {"correlationId": "c1", "organizations": [
    {"responseType": "Extended", "id": ORG1, "name": "Chilonzor", "restaurantAddress": "Chilonzor 9", "currencyIsoName": "UZS"},
    {"responseType": "Extended", "id": ORG2, "name": "Yunusobod", "restaurantAddress": None, "currencyIsoName": "UZS"}]}

COLUMNS = [{"name": n, "displayName": n, "type": t, "canGroup": g, "canAggregate": a, "canFilter": f, "tags": []} for n, t, g, a, f in [
    ("Department", "STRING", True, False, True), ("Department.Id", "ID", True, False, True),
    ("OpenDate.Typed", "DATE", True, False, True), ("DishName", "STRING", True, False, True), ("DishId", "ID", True, False, True),
    ("DishCode", "STRING", True, False, True), ("DishCategory", "STRING", True, False, True),
    ("DishDiscountSumInt", "MONEY", False, True, True), ("DishSumInt", "MONEY", False, True, True),
    ("UniqOrderId.OrdersCount", "INTEGER", False, True, False), ("DishAmountInt", "AMOUNT", False, True, True),
    ("ProductCostBase.ProductCost", "MONEY", False, True, False), ("OrderDeleted", "ENUM", True, False, True),
    ("DeletedWithWriteoff", "ENUM", True, False, True)]]


def _line(dept_id, dept, day, dish, dish_id, code, category, amount, money, cost, orders):
    return {"Department.Id": dept_id, "Department": dept, "OpenDate.Typed": day, "DishName": dish, "DishId": dish_id,
            "DishCode": code, "DishCategory": category, "DishAmountInt": amount, "DishDiscountSumInt": money,
            "ProductCostBase.ProductCost": cost, "UniqOrderId.OrdersCount": orders}


SALES = [   # the second restaurant's department id is iiko's own, not the organization's: it is matched by its name
    _line(ORG1, "Chilonzor", "2026-10-01", "Lavash", "p-lavash", "L-1", "Taomlar", 20, 800000, 300000, 8),
    _line(ORG1, "Chilonzor", "2026-10-01", "Choy", "p-tea", "C-1", "Ichimliklar", 5, 200000, 100000, 2),
    _line(ORG1, "Chilonzor", "2026-10-02", "Choy", "p-tea", "C-1", "Ichimliklar", 25, 500000.4, 200000, 5),
    _line("rms-dept-2", "Yunusobod", "2026-10-01", "Burger", "p-burger", "B-1", "Taomlar", 6, 300000, 0, 3),
    _line(ORG1, "Chilonzor", "2026-09-14", "Suv 0.5", "p-water", "W-1", "Ichimliklar", 3, 15000, 6000, 3),
    _line(ORG1, "Chilonzor", "2026-09-20", "Bulochka", "p-bun", "BN-1", "Non", 300, 600000, 90000, 100),
    _line("rms-dept-2", "Yunusobod", "2026-10-05", "Suv 0.5", "p-water", "W-1", "Ichimliklar", 1, 5000, 2000, 1),
]


def _stock(org, store_id, store, pid, name, unit, qty, cost):
    return {"organizationId": org, "storeId": store_id, "productId": pid, "quantity": qty, "costSum": cost,
            "details": {"productName": name, "storeName": store, "amountUnitName": unit, "storeParentId": org}}


STOCK = {ORG1: [_stock(ORG1, "st-bar", "Bar", "p-water", "Suv 0.5", "dona", 40, 200000),
                _stock(ORG1, "st-kitchen", "Oshxona", "p-flour", "Un", "kg", 50, 500000),
                _stock(ORG1, "st-bar", "Bar", "p-cola", "Cola 1 l", "dona", 24, 120000),
                _stock(ORG1, "st-kitchen", "Oshxona", "p-bun", "Bulochka", "dona", 100, 100000),
                _stock(ORG1, "st-kitchen", "Oshxona", "p-salt", "Tuz", "kg", -2, 0)],
         ORG2: [_stock(ORG2, "st-bar2", "Bar 2", "p-water", "Suv 0.5", "dona", 10, 50000)]}

PRODUCTS = [
    {"productId": "p-water", "name": "Suv 0.5", "productArticle": "W-1", "code": "101", "type": "GOODS", "defaultIncludedInMenu": True, "defaultSalePrice": 5000},
    {"productId": "p-flour", "name": "Un", "productArticle": "U-1", "code": "102", "type": "GOODS", "defaultIncludedInMenu": False, "defaultSalePrice": 0},
    {"productId": "p-cola", "name": "Cola 1 l", "productArticle": "K-1", "code": "103", "type": "GOODS", "defaultIncludedInMenu": True, "defaultSalePrice": 12000},
    {"productId": "p-bun", "name": "Bulochka", "productArticle": "BN-1", "code": "104", "type": "PREPARED", "defaultIncludedInMenu": True},
    {"productId": "p-lavash", "name": "Lavash", "productArticle": "L-1", "code": "201", "type": "DISH", "defaultIncludedInMenu": True, "defaultSalePrice": 32000},
]


def _jwt(exp: float, n: int) -> str:
    claims = base64.urlsafe_b64encode(json.dumps({"exp": int(exp), "n": n}).encode()).decode().rstrip("=")
    return f"eyJhbGciOiJIUzI1NiJ9.{claims}.signature"


def seq(*answers):
    """Answers in order; the last one repeats."""
    left = list(answers)
    return lambda body: left.pop(0) if len(left) > 1 else left[0]


class FakeIiko:
    """iikoCloud as its OpenAPI spec describes it: every method is a POST with a JSON body; a tiny OLAP engine that only
    knows the fields columns/get lists."""

    def __init__(self, clock):
        self.clock, self.calls, self.tokens = clock, [], 0
        self.routes = {
            "/api/v2/access_token": self.access_token,
            "/api/1/organizations": ORGS,
            "/api/reporting/v1/olap/columns/get": COLUMNS,
            "/api/reporting/v1/olap/get": self.olap,
            "/api/inventory/v1/stock_balance/list": self.balances,
            "/api/nomenclature/v2/product/list": self.products,
            "/api/inventory/v1/incoming_invoice/list": lambda b: INVOICES if b["organizationId"] == ORG1 else [],
            "/api/inventory/v1/internal_transfer/list": lambda b: TRANSFERS if b["organizationId"] == ORG1 else [],
            "/api/inventory/v1/stores/list": {"stores": [{"id": "st-kitchen", "name": "Oshxona"}, {"id": "st-bar", "name": "Bar"}]},
            "/api/inventory/v1/counteragents/list": {"totalCount": 2, "counteragents": [
                {"id": "ca-1", "name": "Un Savdo", "supplier": True},
                {"id": "emp-1", "name": "Ali Valiyev", "supplier": False, "employee": True, "cellPhone": "+998901112233"}]},
        }

    def request(self, method, url, params=None, json=None, headers=None, timeout=None):
        assert method == "POST" and url.startswith(BASE)
        path = url[len(BASE):]
        self.calls.append({"path": path, "json": json, "headers": dict(headers or {})})
        answer = self.routes[path]
        answer = answer(json) if callable(answer) else answer
        code, body = answer if isinstance(answer, tuple) else (200, answer)
        return httpx.Response(code, json=body)

    def paths(self, path):
        return [c for c in self.calls if c["path"] == path]

    def access_token(self, body):
        if body != {"appId": APP_ID, "clientSecret": SECRET, "apiKey": API_KEY}:
            return 401, {"correlationId": "c", "errorDescription": f"Unknown apiKey {body.get('apiKey')}", "error": "UNAUTHORIZED"}
        self.tokens += 1
        return {"correlationId": "c", "token": _jwt(self.clock["now"] + 3600, self.tokens)}

    def olap(self, body):
        when, = [f for f in body["filters"] if f["name"] == "OpenDate.Typed"]
        assert when["filterType"] == "DateRange" and when["periodType"] == "CUSTOM" and when["includeHigh"] is True
        assert (date.fromisoformat(when["to"]) - date.fromisoformat(when["from"])).days < 31      # 31 days, both ends included
        known = {c["name"] for c in COLUMNS}
        group, aggregate = body["groupByRowFields"], body["aggregateFields"]
        assert set(group) | set(aggregate) | {f["name"] for f in body["filters"]} <= known
        out = {}
        for line in SALES:
            if when["from"] <= line["OpenDate.Typed"] <= when["to"]:
                key = tuple(line[g] for g in group)
                row = out.setdefault(key, dict(zip(group, key), **{a: 0 for a in aggregate}))
                for a in aggregate:
                    row[a] += line[a]
        return {"data": list(out.values()), "summary": []}

    def balances(self, body):
        rows = STOCK[body["organizationId"]]
        if body.get("productIds"):
            rows = [r for r in rows if r["productId"] in body["productIds"]]
        if not body.get("shouldIncludeDetails"):
            rows = [dict(r, details=None) for r in rows]
        page = rows[body["offset"]:body["offset"] + body["limit"]]
        return {"balanceAt": body["balanceAt"], "currencyCode": "UZS", "generatedAt": "2026-10-13T05:00:00Z", "items": page,
                "limit": body["limit"], "offset": body["offset"], "organizationId": body["organizationId"], "totalCount": len(rows)}

    def products(self, body):
        rows = PRODUCTS
        for f in body["filters"]:
            if f["op"] == "like":
                rows = [p for p in rows if f["value"].casefold() in str(p.get(f["field"]) or "").casefold()]
            elif f["op"] == "in":
                rows = [p for p in rows if p[f["field"]] in f["values"]]
            elif f["op"] == "eq" and f["field"] == "isDeleted":
                rows = [p for p in rows if bool(p.get("isDeleted")) == f["value"]]
        return {"items": rows, "limit": body["limit"], "offset": body["offset"], "totalCount": len(rows)}


INVOICES = [
    {"documentId": "inv-1", "number": "17", "date": "2026-10-10T09:00:00.000+05:00", "counteragent": "ca-1", "processed": True,
     "deleted": False, "sum": 750000, "items": [{"num": 1, "product": "p-flour", "amount": 50, "store": "st-kitchen", "sum": 500000},
                                               {"num": 2, "product": "p-cola", "amount": 24, "store": "st-bar", "sum": 250000}]},
    {"documentId": "inv-2", "number": "18", "date": "2026-10-12T10:00:00.000+05:00", "counteragent": "ca-1", "processed": False,
     "deleted": False, "sum": 200000, "items": [{"num": 1, "product": "p-water", "amount": 40, "store": "st-bar", "sum": 200000}]},
    {"documentId": "inv-0", "number": "16", "date": "2026-10-01T10:00:00.000+05:00", "processed": True, "deleted": True, "items": []},
]
TRANSFERS = [{"documentId": "tr-1", "number": "5", "date": "2026-10-11T12:00:00.000+05:00", "processed": True, "deleted": False,
              "storeFrom": "st-kitchen", "storeTo": "st-bar", "sum": 50000, "items": [{"num": 1, "product": "p-water", "amount": 10}]}]


@pytest.fixture
def iiko(monkeypatch):
    clock = {"now": 1_800_000_000.0}
    fake = FakeIiko(clock)
    monkeypatch.setattr(httpx, "request", fake.request)
    for k, v in (("IIKO_API_KEY", API_KEY), ("IIKO_APP_ID", APP_ID), ("IIKO_CLIENT_SECRET", SECRET)):
        monkeypatch.setenv(k, v)
    tools = load_python_tools("iiko", "tools.py", "real", MARKET)
    mod = next(iter(tools.values())).__globals__
    slept = []
    monkeypatch.setitem(mod, "time", SimpleNamespace(time=lambda: clock["now"], sleep=slept.append))
    monkeypatch.setitem(mod, "_today", lambda: date(2026, 10, 13))                  # the company's day, never UTC
    monkeypatch.setitem(mod, "_stamp", lambda: "2026-10-13T10:00:00+05:00")
    return SimpleNamespace(tools=tools, fake=fake, mod=mod, clock=clock, slept=slept)


def test_v2_sign_in_one_token_an_hour_renewed_before_it_ends_and_after_a_401(iiko):
    t, fake = iiko.tools, iiko.fake
    assert t["list_branches"]() == {"branches": [{"id": ORG1, "name": "Chilonzor", "address": "Chilonzor 9", "currency": "UZS"},
                                                 {"id": ORG2, "name": "Yunusobod", "address": None, "currency": "UZS"}]}
    sign_in, orgs = fake.calls[0], fake.calls[1]
    assert sign_in["path"] == "/api/v2/access_token" and sign_in["json"] == {"appId": APP_ID, "clientSecret": SECRET, "apiKey": API_KEY}
    assert "Authorization" not in sign_in["headers"]
    assert orgs["json"] == {"returnAdditionalInfo": True, "includeDisabled": False}
    assert orgs["headers"]["Authorization"] == "Bearer " + _jwt(iiko.clock["now"] + 3600, 1) and orgs["headers"]["Timeout"] == "60"
    iiko.mod["_cache"]["orgs"] = None
    t["list_branches"]()
    assert fake.tokens == 1                                                          # the token is kept for the hour
    iiko.clock["now"] += 3301                                                        # five minutes before it ends: a new one
    iiko.mod["_cache"]["orgs"] = None
    t["list_branches"]()
    assert fake.tokens == 2
    fake.routes["/api/1/organizations"] = seq((401, {"errorDescription": "token expired"}), ORGS)
    iiko.mod["_cache"]["orgs"] = None
    assert t["list_branches"]()["branches"][0]["name"] == "Chilonzor"                  # revoked: one fresh sign-in, asked again
    assert fake.tokens == 3


def test_sales_per_restaurant_and_day_from_the_olap_report(iiko):
    t, fake = iiko.tools, iiko.fake
    sales = t["sales_summary"]("2026-10-01", "2026-10-02")
    assert contracts.check_answer("pos", "sales_summary", sales) == []
    chl, yun = sales["branches"]
    assert (chl["branch_id"], chl["revenue"], chl["receipts"], chl["units"]) == (ORG1, {"UZS": 1500000}, 15, 50)
    assert (chl["average_receipt"], chl["gross_profit"], chl["returns"]) == (100000, 900000, None)     # returns: not reported
    assert [(p["product"], p["units"]) for p in chl["top_products"]] == [("Choy", 30), ("Lavash", 20)]
    assert chl["by_day"] == [{"date": "2026-10-01", "revenue": {"UZS": 1000000}, "receipts": 10},
                             {"date": "2026-10-02", "revenue": {"UZS": 500000}, "receipts": 5}]
    assert (yun["branch_id"], yun["branch"], yun["revenue"]) == (ORG2, "Yunusobod", {"UZS": 300000})   # matched by its name
    assert yun["gross_profit"] is None                                               # no cost in iiko: unknown, not the revenue
    assert len(fake.paths("/api/reporting/v1/olap/columns/get")) == 1                # field names read first, once
    totals, top = [c["json"] for c in fake.paths("/api/reporting/v1/olap/get")]
    assert totals["reportType"] == "SALES" and totals["buildSummary"] is False
    assert totals["groupByRowFields"] == ["Department.Id", "Department", "OpenDate.Typed"]
    assert totals["aggregateFields"] == ["DishDiscountSumInt", "UniqOrderId.OrdersCount", "DishAmountInt", "ProductCostBase.ProductCost"]
    assert {"name": "OrderDeleted", "filterType": "IncludeValues", "values": ["NOT_DELETED"]} in totals["filters"]
    assert top["groupByRowFields"] == ["Department.Id", "Department", "DishName"]
    one, = t["sales_summary"]("2026-10-01", "2026-10-02", branch_id=ORG2)["branches"]
    assert one["branch"] == "Yunusobod"
    assert "no restaurant 'Sergeli'" in t["sales_summary"]("2026-10-01", branch_id="Sergeli")["error"]
    assert "after" in t["sales_summary"]("2026-10-02", "2026-10-01")["error"]


def test_a_long_period_is_asked_31_days_at_a_time(iiko):
    t, fake = iiko.tools, iiko.fake
    sales = t["sales_summary"]("2026-08-01", "2026-10-13")
    asked = [(c["json"]["filters"][0]["from"], c["json"]["filters"][0]["to"]) for c in fake.paths("/api/reporting/v1/olap/get")]
    pieces = [("2026-08-01", "2026-08-31"), ("2026-09-01", "2026-10-01"), ("2026-10-02", "2026-10-13")]
    assert asked == pieces + pieces                                                  # the totals, then the top dishes
    chl = sales["branches"][0]
    assert chl["revenue"] == {"UZS": 2115000} and chl["receipts"] == 118                      # every piece added up
    assert [p["product"] for p in chl["top_products"]][:1] == ["Bulochka"]
    today = t["sales_summary"]()
    assert (today["date_from"], today["date_to"]) == ("2026-10-13", "2026-10-13")             # the company's today
    assert "at most 366 days" in t["sales_summary"]("2025-01-01", "2026-10-13")["error"]


def test_429_waits_and_asks_again(iiko):
    iiko.fake.routes["/api/reporting/v1/olap/get"] = seq((429, {"message": "Too many requests"}), {"data": [], "summary": []})
    assert iiko.tools["sales_summary"]("2026-10-01")["branches"] == []
    assert iiko.slept == [1.0]


def test_product_sales_per_dish_and_category(iiko):
    t = iiko.tools
    by_dish = t["product_sales"]("2026-10-01", "2026-10-02")
    assert contracts.check_answer("pos", "product_sales", by_dish) == []
    assert [(r["name"], r["sku"], r["units"], r["net_sales"], r["gross_profit"]) for r in by_dish["rows"]] == [
        ("Lavash", "L-1", 20, {"UZS": 800000}, 500000), ("Choy", "C-1", 30, {"UZS": 700000}, 400000),
        ("Burger", "B-1", 6, {"UZS": 300000}, None)]
    assert [r["name"] for r in t["product_sales"]("2026-10-01", "2026-10-02", query="c-1")["rows"]] == ["Choy"]
    assert [r["name"] for r in t["product_sales"]("2026-10-01", "2026-10-02", branch_id=ORG2)["rows"]] == ["Burger"]
    by_cat = t["product_sales"]("2026-10-01", "2026-10-02", group_by="category")
    assert [(r["name"], r["net_sales"]) for r in by_cat["rows"]] == [("Taomlar", {"UZS": 1100000}), ("Ichimliklar", {"UZS": 700000})]
    assert "no supplier" in t["product_sales"](group_by="supplier")["error"]


def test_products_with_price_and_stock_of_every_restaurant(iiko):
    t, fake = iiko.tools, iiko.fake
    found = t["product_search"]("suv")
    assert contracts.check_answer("pos", "product_search", found) == []
    assert found["products"] == [{"id": "p-water", "name": "Suv 0.5", "sku": "W-1", "code": "101", "kind": "GOODS", "price": 5000,
                                  "currency": "UZS", "stock": 50}]                    # 40 + 10, both restaurants
    search = fake.paths("/api/nomenclature/v2/product/list")[0]["json"]
    assert search["filters"] == [{"field": "name", "op": "like", "value": "suv"}, {"field": "isDeleted", "op": "eq", "value": False}]
    lavash, = t["product_search"]("lavash")["products"]
    assert lavash["stock"] is None and lavash["price"] == 32000                     # a dish is not kept in stock: unknown
    flour, = t["product_search"]("U-1")["products"]                                 # by article
    assert flour["price"] is None and flour["currency"] is None and flour["stock"] == 50     # no sale price: null, not 0


def test_stock_per_store_with_unknowns_as_null(iiko):
    t, fake = iiko.tools, iiko.fake
    stock = t["stock_levels"](query="suv")
    assert contracts.check_answer("stock", "stock_levels", stock) == []
    assert stock["as_of"] == "2026-10-13T10:00:00+05:00" and stock["truncated"] is False
    assert stock["rows"] == [
        {"branch_id": ORG1, "branch": "Chilonzor", "store_id": "st-bar", "store": "Bar", "product_id": "p-water", "product": "Suv 0.5",
         "unit": "dona", "sellable": 40, "reserved": None, "in_transit": None, "cost_sum": 200000},
        {"branch_id": ORG2, "branch": "Yunusobod", "store_id": "st-bar2", "store": "Bar 2", "product_id": "p-water", "product": "Suv 0.5",
         "unit": "dona", "sellable": 10, "reserved": None, "in_transit": None, "cost_sum": 50000}]
    asked = fake.paths("/api/inventory/v1/stock_balance/list")[0]["json"]
    assert asked == {"organizationId": ORG1, "balanceAt": "2026-10-13T10:00:00+05:00", "limit": 1000, "offset": 0,
                     "shouldIncludeDetails": True, "productIds": ["p-water"]}
    assert [r["product"] for r in t["stock_levels"](branch_id=ORG2)["rows"]] == ["Suv 0.5"]
    assert t["stock_levels"](query="nothing-like-it")["rows"] == []
    assert "no restaurant" in t["stock_levels"](branch_id="nope")["error"]


def test_slow_movers_read_every_page_and_leave_ingredients_out(iiko, monkeypatch):
    t, fake = iiko.tools, iiko.fake
    monkeypatch.setitem(iiko.mod, "PAGE", 2)                                         # small pages, so paging shows
    slow = t["slow_movers"](30)
    assert contracts.check_answer("stock", "slow_movers", slow) == []
    offsets = [c["json"]["offset"] for c in fake.paths("/api/inventory/v1/stock_balance/list") if c["json"]["organizationId"] == ORG1]
    assert offsets == [0, 2, 4]                                                      # 5 rows, 2 a page
    asked, = [c["json"] for c in fake.paths("/api/reporting/v1/olap/get")]
    assert (asked["filters"][0]["from"], asked["filters"][0]["to"]) == ("2026-09-14", "2026-10-13")   # 30 days to today
    assert asked["groupByRowFields"] == ["Department.Id", "Department", "DishId"]
    assert [(x["branch_id"], x["product"], x["on_hand"], x["sold"], x["days_of_stock"]) for x in slow["slow_movers"]] == [
        (ORG1, "Cola 1 l", 24, 0, None),                                             # on the menu, never sold: first
        (ORG1, "Suv 0.5", 40, 3, 400), (ORG2, "Suv 0.5", 10, 1, 300)]               # then by the money in stock
    cola = slow["slow_movers"][0]
    assert (cola["stock_supply_sum"], cola["supply_price"], cola["retail_price"], cola["stores"]) == (120000, 5000, 12000, ["Bar"])
    assert (slow["total"], slow["never_sold"], slow["ingredients_left_out"], slow["stock_supply_sum_total"]) == (3, 1, 1, 370000)
    assert [x["product"] for x in t["slow_movers"](30, max_sold=0)["slow_movers"]] == ["Cola 1 l"]
    assert [(x["branch_id"], x["product"]) for x in t["slow_movers"](30, min_on_hand=30)["slow_movers"]] == [(ORG1, "Suv 0.5")]


def test_purchase_documents_are_what_arrived_and_what_moved(iiko):
    t, fake = iiko.tools, iiko.fake
    docs = t["purchase_documents"]()
    assert contracts.check_answer("stock", "purchase_documents", docs) == []
    assert [(d["id"], d["type"], d["status"], d["created"]) for d in docs["documents"]] == [
        ("inv-2", "purchase", "draft", "2026-10-12"), ("tr-1", "transfer", "received", "2026-10-11"),
        ("inv-1", "purchase", "received", "2026-10-10")]                            # the deleted one is left out
    inv = docs["documents"][2]
    assert (inv["supplier"], inv["branch_id"], inv["ordered"], inv["sum"]) == ("Un Savdo", ORG1, None, {"UZS": 750000})
    assert inv["lines"][0] == {"product": "Un", "ordered": None, "received": 50, "quantity": 50, "store": "Oshxona"}
    tr = docs["documents"][1]
    assert (tr["from_store"], tr["to_store"], tr["supplier"]) == ("Oshxona", "Bar", None)
    assert docs["documents"][0]["lines"][0]["received"] is None                     # not processed: nothing counted as arrived
    period = fake.paths("/api/inventory/v1/incoming_invoice/list")[0]["json"]
    assert period == {"from": "2026-09-14", "to": "2026-10-14", "returnFullDetails": True, "organizationId": ORG1}
    assert fake.paths("/api/inventory/v1/counteragents/list")[0]["json"]["type"] == ["supplier"]
    assert "Ali" not in json.dumps(docs) and "+998" not in json.dumps(docs)       # suppliers' names only
    assert [d["id"] for d in t["purchase_documents"]("draft")["documents"]] == ["inv-2"]


def test_errors_never_show_the_keys(iiko, monkeypatch):
    t, fake = iiko.tools, iiko.fake
    fake.routes["/api/reporting/v1/olap/get"] = (400, {"message": f"bad request for key {API_KEY} / {SECRET}"})
    said = t["sales_summary"]("2026-10-01")["error"]
    assert "400" in said and API_KEY not in said and SECRET not in said and "***" in said
    fake.routes["/api/inventory/v1/stock_balance/list"] = (403, {"message": "Forbidden"})
    assert "allow it for the key in iikoWeb" in t["stock_levels"]()["error"]
    monkeypatch.setenv("IIKO_API_KEY", "wrong-key")
    iiko.mod["_session"].update(token=None, until=0.0)
    iiko.mod["_cache"]["orgs"] = None
    said = t["list_branches"]()["error"]
    assert "refused the keys (401: Unknown apiKey ***)" in said and "wrong-key" not in said and SECRET not in said
    monkeypatch.delenv("IIKO_CLIENT_SECRET")
    assert t["list_branches"]()["needs"] == ["IIKO_CLIENT_SECRET"]


def test_demo_mode_answers_the_contracts_and_says_so():
    demo = load_python_tools("iiko", "tools.py", "mock", MARKET)
    for cap, name in (("pos", "list_branches"), ("pos", "sales_summary"), ("pos", "product_sales"), ("stock", "stock_levels"),
                      ("stock", "slow_movers"), ("stock", "purchase_documents")):
        answer = demo[name](**contracts.tool(cap, name).sample)
        assert answer["demo"] is True and contracts.check_answer(cap, name, answer) == []
