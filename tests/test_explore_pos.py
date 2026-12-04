"""Explore on the sales and stock systems (agentco/explore.py): BILLZ and iiko list the reads of their official APIs, and
an agent reads only those, through the connector's own calls (its key, pacing, errors). Fake APIs, no real key."""

from __future__ import annotations

import json
import re
from datetime import date
from types import SimpleNamespace

import httpx
import pytest

from agentco.runtime.connectors import load_python_tools
from test_contracts import MARKET, FakeApi
from test_iiko_connector import API_KEY, APP_ID, ORG1, ORG2, ORGS, SECRET, FakeIiko

BILLZ = "https://api-admin.billz.ai"
WRITES = re.compile(r"/(create|update|delete|remove|post|unpost|cancel|close|add|change|fire|finish|send|patch)\b")


# ------------------------------------------------------------------ BILLZ: GET only, its reports always name their shops

@pytest.fixture
def billz(monkeypatch):
    fake = FakeApi(BILLZ, {
        ("POST", "/v1/auth/login"): {"access_token": "tok-1", "refresh_token": "ref-1", "expires_in": 1296000},
        ("GET", "/v1/shop"): {"count": 2, "shops": [{"id": "s1", "name": "Chilonzor"}, {"id": "s2", "name": "Yunusobod"},
                                                    {"id": "s0", "name": "Old", "deleted_at": "2026-01-01"}]},
        ("GET", "/v1/general-report-table"): {"count": 1, "shop_stats_by_date": [
            {"date": "2026-10-01", "shop_id": "s1", "shop_name": "Chilonzor", "gross_sales": 1000000, "orders_count": 10}]},
        ("GET", "/v1/transaction-report-totals"): {"total_price": 1500000, "payments": [
            {"payment_type_id": "pt1", "payment_type_name": "Naqd", "sum": 900000},
            {"payment_type_id": "pt2", "payment_type_name": "Karta", "sum": 600000}]},
        ("GET", "/v2/order/o-1"): {"id": "o-1", "order_number": "1042", "products": [{"name": "Lavash", "measurement_value": 2}]},
        ("GET", "/v1/debt"): {"count": 1, "debts": [{"id": "d1", "amount": 300000, "status": "unpaid"}]},
    })
    monkeypatch.setattr(httpx, "request", fake.request)
    monkeypatch.setenv("BILLZ_SECRET_TOKEN", "secret-key")
    tools = load_python_tools("billz", "tools.py", "real", MARKET)
    mod = next(iter(tools.values())).__globals__
    monkeypatch.setattr(mod["time"], "sleep", lambda s: None)
    return SimpleNamespace(explore=tools["explore"], fake=fake, mod=mod)


def test_billz_lists_its_official_reads_and_a_read_reaches_the_api_as_a_get(billz):
    listed = billz.explore()
    ids = [e["id"] for e in listed["endpoints"]]
    assert listed["system"] == "BILLZ" and {"sales_by_period", "payment_totals", "profit_and_loss", "debts", "transfers",
                                            "stocktakings", "supplier_orders", "clients", "write_off_report"} <= set(ids)
    assert all(e["method"] == "GET" and not WRITES.search(e["path"]) for e in billz.mod["EXPLORE"])
    assert billz.fake.calls == []                                                    # the list costs no call

    out = billz.explore("sales_by_period", {"start_date": "2026-10-01", "end_date": "2026-10-07", "detalization": "day"})
    assert out["data"]["shop_stats_by_date"][0]["gross_sales"] == 1000000
    login, shops, report = billz.fake.calls
    assert login["path"] == "/v1/auth/login" and shops["path"] == "/v1/shop"
    assert report["method"] == "GET" and report["path"] == "/v1/general-report-table" and report["json"] is None
    assert report["params"] == {"start_date": "2026-10-01", "end_date": "2026-10-07", "detalization": "day",
                                "shop_ids": "s1,s2"}                                  # every shop the key sees, deleted left out
    assert report["headers"]["Authorization"] == "Bearer tok-1" and report["headers"]["platform-id"]


def test_billz_lists_become_its_comma_separated_ids_and_path_values_stay_values(billz):
    totals = billz.explore("payment_totals", {"start_date": "2026-10-01", "shop_ids": ["s2"], "order_types": ["SALE", "RETURN"]})
    assert [p["sum"] for p in totals["data"]["payments"]] == [900000, 600000]
    assert billz.fake.calls[-1]["params"] == {"start_date": "2026-10-01", "shop_ids": "s2", "order_types": "SALE,RETURN"}
    assert not any(c["path"] == "/v1/shop" for c in billz.fake.calls)                 # the shops were named: not asked
    assert billz.explore("sale", {"id": "o-1"})["data"]["order_number"] == "1042"
    assert billz.fake.calls[-1]["path"] == "/v2/order/o-1" and billz.fake.calls[-1]["params"] == {}
    billz.explore("debts", {"status": "unpaid"})
    assert billz.fake.calls[-1]["params"] == {"status": "unpaid"}                     # a list, not a report: all shops already
    sent = len(billz.fake.calls)
    assert "no endpoint 'delete_order'" in billz.explore("delete_order", {"id": "o-1"})["error"]
    assert "error" in billz.explore("sale", {"id": "../v1/auth/login"})
    assert "needs id" in billz.explore("sale", {})["error"]
    assert len(billz.fake.calls) == sent                                               # nothing refused was sent


def test_billz_errors_and_missing_keys_answer_as_errors(billz, monkeypatch):
    billz.fake.routes[("GET", "/v1/debt")] = (403, {"message": "route is not allowed for this key"})
    assert billz.explore("debts", {}) == {"error": "BILLZ answered 403: route is not allowed for this key"}
    monkeypatch.delenv("BILLZ_SECRET_TOKEN")
    assert billz.explore("debts", {})["needs"] == ["BILLZ_SECRET_TOKEN"] and billz.explore()["needs"] == ["BILLZ_SECRET_TOKEN"]


# ------------------------------------------------------------------ iiko: documented read POSTs, no guests or staff

@pytest.fixture
def iiko(monkeypatch):
    clock = {"now": 1_800_000_000.0}
    fake = FakeIiko(clock)
    monkeypatch.setattr(httpx, "request", fake.request)
    for k, v in (("IIKO_API_KEY", API_KEY), ("IIKO_APP_ID", APP_ID), ("IIKO_CLIENT_SECRET", SECRET)):
        monkeypatch.setenv(k, v)
    tools = load_python_tools("iiko", "tools.py", "real", MARKET)
    mod = next(iter(tools.values())).__globals__
    monkeypatch.setitem(mod, "time", SimpleNamespace(time=lambda: clock["now"], sleep=lambda s: None))
    monkeypatch.setitem(mod, "_today", lambda: date(2026, 10, 13))
    monkeypatch.setitem(mod, "_stamp", lambda: "2026-10-13T10:00:00+05:00")
    return SimpleNamespace(explore=tools["explore"], fake=fake, mod=mod)


def test_iiko_lists_only_documented_reads_and_a_read_posts_its_body(iiko):
    listed = iiko.explore()
    ids = [e["id"] for e in listed["endpoints"]]
    assert listed["system"] == "iiko" and {"olap_report", "olap_presets", "stock_balance", "incoming_invoices", "writeoffs",
                                           "stop_lists", "recipes", "suppliers", "balance_sheet"} <= set(ids)
    assert all(e["method"] == "POST" and not WRITES.search(e["path"]) for e in iiko.mod["EXPLORE"])
    assert not {"deliveries", "customers", "employees"} & set(ids)                   # guests and staff are not read here
    assert iiko.fake.calls == []

    iiko.fake.routes["/api/inventory/v1/writeoff_document/list"] = lambda body: [{"documentId": "w1", "sum": 120000}]
    out = iiko.explore("writeoffs", {"organizationId": ORG1, "from": "2026-10-01", "to": "2026-10-13"})
    assert out["data"] == [{"documentId": "w1", "sum": 120000}]
    call = iiko.fake.calls[-1]
    assert call["path"] == "/api/inventory/v1/writeoff_document/list"
    assert call["json"] == {"organizationId": ORG1, "from": "2026-10-01", "to": "2026-10-13"}
    assert call["headers"]["Authorization"].startswith("Bearer ")


def test_iiko_fills_in_the_restaurants_and_keeps_what_cannot_change(iiko):
    iiko.fake.routes["/api/1/stop_lists"] = lambda body: {"terminalGroupStopLists": []}
    iiko.explore("stop_lists")
    assert iiko.fake.paths("/api/1/stop_lists")[-1]["json"] == {"organizationIds": [ORG1, ORG2]}   # every restaurant the key sees
    iiko.explore("stop_lists", {"organizationIds": ORG2})
    assert iiko.fake.paths("/api/1/stop_lists")[-1]["json"] == {"organizationIds": [ORG2]}

    said = iiko.explore("writeoffs", {"from": "2026-10-01", "to": "2026-10-13"})["error"]     # two restaurants: which one?
    assert "needs organizationId" in said and ORG1 in said and "Yunusobod" in said
    assert not iiko.fake.paths("/api/inventory/v1/writeoff_document/list")

    iiko.explore("stock_balance", {"organizationId": ORG1, "limit": 5, "offset": 0})
    assert iiko.fake.paths("/api/inventory/v1/stock_balance/list")[-1]["json"] == {
        "balanceAt": "2026-10-13T10:00:00+05:00", "limit": 5, "offset": 0, "organizationId": ORG1}   # now, in the company's time

    out = iiko.explore("suppliers", {"type": ["employee", "client"]})
    assert iiko.fake.paths("/api/inventory/v1/counteragents/list")[-1]["json"] == {"limit": 100, "type": ["supplier"]}
    assert [c["name"] for c in out["data"]["counteragents"]] == ["Un Savdo"]                 # staff never reach the answer
    assert "+998901112233" not in json.dumps(out, ensure_ascii=False)


def test_iiko_one_restaurant_needs_no_id(iiko):
    iiko.fake.routes["/api/1/organizations"] = dict(ORGS, organizations=ORGS["organizations"][:1])
    iiko.fake.routes["/api/inventory/v1/incoming_inventory/list"] = lambda body: []
    iiko.explore("inventories", {"from": "2026-10-01", "to": "2026-10-13"})
    assert iiko.fake.paths("/api/inventory/v1/incoming_inventory/list")[-1]["json"]["organizationId"] == ORG1


def test_iiko_reports_never_show_guests_or_staff(iiko):
    body = {"reportType": "SALES", "groupByRowFields": ["DishName", "WaiterName"], "aggregateFields": ["DishDiscountSumInt"],
            "filters": [{"name": "OpenDate.Typed", "filterType": "DateRange", "periodType": "CUSTOM", "from": "2026-10-01",
                         "to": "2026-10-01", "includeLow": True, "includeHigh": True}]}
    said = iiko.explore("olap_report", body)["error"]
    assert "WaiterName" in said and "guests or staff" in said and not iiko.fake.paths("/api/reporting/v1/olap/get")
    filtered = dict(body, groupByRowFields=["DishName"], filters=body["filters"] + [
        {"name": "Delivery.CustomerPhone", "filterType": "IncludeValues", "values": ["+998901112233"]}])
    assert "Delivery.CustomerPhone" in iiko.explore("olap_report", filtered)["error"]
    out = iiko.explore("olap_report", dict(body, groupByRowFields=["DishName"]))
    assert out["data"]["data"] == [{"DishName": "Lavash", "DishDiscountSumInt": 800000}, {"DishName": "Choy", "DishDiscountSumInt": 200000},
                                   {"DishName": "Burger", "DishDiscountSumInt": 300000}]
    assert iiko.fake.paths("/api/reporting/v1/olap/get")[-1]["json"] == dict(body, groupByRowFields=["DishName"])

    iiko.fake.routes["/api/reporting/v1/olap/presets/get"] = lambda b: {"data": [
        {"DishName": "Lavash", "DishSumInt": 800000, "Delivery.CustomerPhone": "+998901112233", "OrderWaiter.Name": "Ali"}],
        "summary": []}
    out = iiko.explore("olap_preset", {"presetId": "p1", "dateFrom": "2026-10-01", "dateTo": "2026-10-02"})
    assert out["data"]["data"] == [{"DishName": "Lavash", "DishSumInt": 800000}]
    assert "Delivery.CustomerPhone" in out["data"]["left_out"] and "+998901112233" not in json.dumps(out)


def test_iiko_refuses_what_is_not_listed_and_errors_never_show_the_keys(iiko, monkeypatch):
    for wrong in ("deliveries", "create_order", "incoming_invoice_post"):
        assert "no endpoint" in iiko.explore(wrong, {})["error"]
    assert iiko.fake.calls == []
    iiko.fake.routes["/api/reporting/v1/olap/presets/list"] = (400, {"message": f"bad request for key {API_KEY}"})
    said = iiko.explore("olap_presets")["error"]
    assert "400" in said and API_KEY not in said and "***" in said
    iiko.fake.routes["/api/1/discounts"] = (403, {"errorDescription": "Forbidden"})
    assert "allow it for the key in iikoWeb" in iiko.explore("discounts")["error"]
    monkeypatch.delenv("IIKO_APP_ID")
    assert iiko.explore("discounts")["needs"] == ["IIKO_APP_ID"] and iiko.explore()["needs"] == ["IIKO_APP_ID"]


# ------------------------------------------------------------------ demo mode: nothing to explore

@pytest.mark.parametrize("system", ["billz", "iiko"])
def test_demo_mode_has_nothing_to_explore(system, monkeypatch):
    def no_calls(*a, **k):
        raise AssertionError("demo mode called the API")
    monkeypatch.setattr(httpx, "request", no_calls)
    demo = load_python_tools(system, "tools.py", "mock", MARKET)
    for endpoint in (None, "products"):
        answer = demo["explore"](endpoint, {})
        assert set(answer) == {"error"} and "demo mode" in answer["error"]
