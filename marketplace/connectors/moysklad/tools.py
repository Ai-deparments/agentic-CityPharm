"""MoySklad: answers the pos, stock contracts (marketplace/capabilities). Made by `agentco make connector`, then the
real calls filled in from the JSON API 1.2 docs (https://dev.moysklad.ru/doc/api/remap/1.2/, checked 01.10.2026):
stores GET /entity/store · stock GET /report/stock/all (filter=store=…) · sales GET /report/sales/plotseries and
GET /report/profit/byproduct · products GET /entity/assortment · supplier orders GET /entity/purchaseorder.
Money comes in kopecks and is returned in whole units; at most 45 requests per 3 seconds (a 429 is retried).

MOYSKLAD_MODE=mock   the contracts' demo answers, so departments work before the real system is connected.
MOYSKLAD_MODE=real   the real API with MOYSKLAD_TOKEN. Fill in every _real_* function from the vendor's API docs (map its fields
                  to the contract's answer), set modes: [mock, real] in connector.yaml, then run
                  ./bin/agentco check moysklad --real with a real key. Nothing is stored.
"""

from __future__ import annotations

import os
import time
from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from agentco import contracts

MODE = os.environ.get("MOYSKLAD_MODE", "mock")
BASE = os.environ.get("MOYSKLAD_URL", "https://api.moysklad.ru/api/remap/1.2")
AUTH = "bearer"          # bearer: Authorization: Bearer <key> · header: X-Api-Key: <key> · query: ?token=<key>


class ApiError(RuntimeError):
    pass



def _today() -> date:
    """The company's today (company.yaml `company.timezone`), never the server's or UTC."""
    from agentco.runtime.clock import company_date
    return company_date()


def _stamp() -> str:
    from agentco.runtime.clock import company_stamp
    return company_stamp()

def _missing() -> Optional[Dict[str, Any]]:
    if os.environ.get("MOYSKLAD_TOKEN"):
        return None
    return {"error": "MoySklad is not connected yet: MOYSKLAD_TOKEN is missing in .env", "needs": ["MOYSKLAD_TOKEN"]}


def _call(method: str, path: str, params: Optional[Dict[str, Any]] = None, body: Any = None) -> Any:
    """One API call with the company's key: a growing pause and retry when the system answers 429, and errors that
    never carry the key."""
    import httpx
    token = os.environ.get("MOYSKLAD_TOKEN", "")
    headers = {"Accept": "application/json"}
    params = {k: v for k, v in (params or {}).items() if v is not None}
    if AUTH == "bearer":
        headers["Authorization"] = f"Bearer {token}"
    elif AUTH == "header":
        headers["X-Api-Key"] = token
    else:
        params["token"] = token
    r = None
    for attempt in range(4):
        try:
            r = httpx.request(method, BASE.rstrip("/") + path, params=params, json=body, headers=headers, timeout=60)
        except httpx.HTTPError as exc:
            raise ApiError(f"MoySklad did not answer ({type(exc).__name__})") from None
        if r.status_code != 429 or attempt == 3:
            break
        time.sleep(2 ** attempt)
    if r.status_code >= 400:
        said = r.text[:200]
        raise ApiError(f"MoySklad answered {r.status_code}: {said.replace(token, '***') if token else said}")
    return r.json()


def _answer(capability: str, tool: str, real, *args: Any) -> Any:
    if MODE == "mock":
        return contracts.demo(capability, tool)
    if _missing():
        return _missing()
    try:
        return real(*args)
    except ApiError as exc:
        return {"error": str(exc)}
    except NotImplementedError:
        return {"error": f"MoySklad: {tool} is not built for the real system yet"}


STORES_AT_ONCE = 20          # a report per store: bounded so one question stays a handful of requests


def _dates(date_from: Optional[str], date_to: Optional[str]):
    d_to = date.fromisoformat(date_to) if date_to else _today()
    d_from = date.fromisoformat(date_from) if date_from else d_to
    if d_from > d_to:
        raise ApiError("date_from is after date_to")
    return d_from, d_to


def _href(kind: str, id_: str) -> str:
    return f"{BASE.rstrip('/')}/entity/{kind}/{id_}"


def _id(row: Dict[str, Any]) -> Optional[str]:
    href = ((row.get("meta") or row.get("assortment", {}).get("meta") or {}).get("href") or "").split("?")[0]
    return href.rsplit("/", 1)[-1] or None


def _money(v: Any) -> float:
    return round(float(v or 0) / 100, 2)                     # MoySklad keeps money in kopecks


def _stores() -> Dict[str, str]:
    return {r["id"]: r.get("name") or r["id"] for r in _call("GET", "/entity/store", {"limit": 100}).get("rows") or []
            if not r.get("archived")}


def _currency() -> str:
    rows = _call("GET", "/entity/currency", {"limit": 100}).get("rows") or []
    return next((r.get("isoCode") or r.get("name") for r in rows if r.get("default")), "UZS")


def _chosen(branch_id: Optional[str]) -> Dict[str, str]:
    stores = _stores()
    if branch_id:
        if branch_id not in stores:
            raise ApiError(f"no store {branch_id}; stores: {', '.join(stores)}")
        return {branch_id: stores[branch_id]}
    return dict(list(stores.items())[:STORES_AT_ONCE])


def _real_list_branches():
    rows = _call("GET", "/entity/store", {"limit": 100}).get("rows") or []
    return {"branches": [{"id": r["id"], "name": r.get("name") or r["id"], "address": r.get("address") or None}
                         for r in rows if not r.get("archived")]}


def _real_sales_summary(date_from=None, date_to=None, branch_id=None):
    d_from, d_to = _dates(date_from, date_to)
    period = {"momentFrom": f"{d_from} 00:00:00", "momentTo": f"{d_to} 23:59:59"}
    cur, branches = _currency(), []
    for sid, name in _chosen(branch_id).items():
        store = f"store={_href('store', sid)}"
        series = _call("GET", "/report/sales/plotseries", dict(period, interval="day", filter=store)).get("series") or []
        rows = _call("GET", "/report/profit/byproduct", dict(period, filter=store, limit=1000)).get("rows") or []
        revenue = sum(float(x.get("sum") or 0) for x in series) / 100
        receipts = sum(int(x.get("quantity") or 0) for x in series)
        top = sorted(rows, key=lambda r: -float(r.get("sellSum") or 0))[:5]
        branches.append({"branch_id": sid, "branch": name, "revenue": {cur: round(revenue, 2)},
                         "units": sum(float(r.get("sellQuantity") or 0) for r in rows), "receipts": receipts, "returns": None,
                         "returned_units": sum(float(r.get("returnQuantity") or 0) for r in rows),
                         "average_receipt": round(revenue / receipts, 2) if receipts else None,
                         "gross_profit": _money(sum(float(r.get("profit") or 0) for r in rows)),
                         "top_products": [{"product": (r.get("assortment") or {}).get("name") or "?", "units": r.get("sellQuantity")}
                                          for r in top]})
    return {"date_from": d_from.isoformat(), "date_to": d_to.isoformat(), "branches": branches}


def _real_product_search(query):
    cur = _currency()
    out = []
    for r in _call("GET", "/entity/assortment", {"search": query, "limit": 20}).get("rows") or []:
        price = next((p for p in r.get("salePrices") or [] if p.get("value")), None)
        out.append({"id": r.get("id") or _id(r) or "", "name": r.get("name") or "?", "sku": r.get("article") or r.get("code"),
                    "price": _money(price["value"]) if price else None, "currency": cur if price else None, "stock": r.get("stock")})
    return {"products": out}


def _real_stock_levels(branch_id=None, query=None):
    rows, cut = [], False
    for sid, name in _chosen(branch_id).items():
        flt = f"store={_href('store', sid)}" + (f";search={query}" if query else "")
        got = _call("GET", "/report/stock/all", {"filter": flt, "limit": 1000}).get("rows") or []
        cut = cut or len(got) == 1000
        for r in got:
            rows.append({"branch_id": sid, "branch": name, "product_id": _id(r), "product": r.get("name") or "?",
                         "sku": r.get("article") or r.get("code"), "sellable": r.get("quantity"), "on_hand": r.get("stock"),
                         "reserved": r.get("reserve"), "in_transit": r.get("inTransit")})
    return {"as_of": _stamp(), "rows": rows, "truncated": cut}


def _real_slow_movers(days=None, branch_id=None, min_on_hand=None, max_sold=None):
    days = int(days or 60)
    since = f"{_today() - timedelta(days=days)} 00:00:00"
    out: List[Dict[str, Any]] = []
    for sid, name in _chosen(branch_id).items():
        store = f"store={_href('store', sid)}"
        stock = _call("GET", "/report/stock/all", {"filter": store + ";stockMode=positiveOnly", "limit": 1000}).get("rows") or []
        sold = {_id(r): float(r.get("sellQuantity") or 0) for r in
                _call("GET", "/report/profit/byproduct", {"momentFrom": since, "filter": store, "limit": 1000}).get("rows") or []}
        for r in stock:
            on_hand, got = float(r.get("stock") or 0), sold.get(_id(r), 0.0)
            days_of_stock = round(on_hand / (got / days)) if got else None
            if on_hand > 0 and (days_of_stock is None or days_of_stock > 60) and \
                    (min_on_hand is None or on_hand >= float(min_on_hand)) and (max_sold is None or got <= float(max_sold)):
                out.append({"branch_id": sid, "branch": name, "product": r.get("name") or "?", "on_hand": on_hand, "sold": got,
                            "days_of_stock": days_of_stock})
    out.sort(key=lambda x: -(x["days_of_stock"] if x["days_of_stock"] is not None else 10 ** 9))
    return {"days": days, "slow_movers": out[:100], "total": len(out)}


def _real_purchase_documents(status=None):
    docs = []
    for o in _call("GET", "/entity/purchaseorder", {"limit": 50, "order": "moment,desc", "expand": "agent,store,state"}).get("rows") or []:
        total, received = _money(o.get("sum")), _money(o.get("shippedSum"))
        state = ((o.get("state") or {}).get("name") or
                 ("received" if total and received >= total else "partially_received" if received else "open"))
        docs.append({"id": o.get("id") or "", "number": o.get("name"), "type": "purchase", "status": state,
                     "created": str(o.get("moment") or "")[:10], "supplier": (o.get("agent") or {}).get("name"),
                     "branch_id": (o.get("store") or {}).get("id"), "ordered": None, "received": None,
                     "ordered_sum": total, "received_sum": received})
    return {"documents": [d for d in docs if not status or d["status"] == status]}


def list_branches():
    """List the branches (shops, restaurants, warehouses that sell)"""
    return _answer("pos", "list_branches", _real_list_branches)


def sales_summary(date_from=None, date_to=None, branch_id=None):
    """Sales per branch for a date range (default today) — revenue by currency, units, receipts, returns and top products where the system has them"""
    return _answer("pos", "sales_summary", _real_sales_summary, date_from, date_to, branch_id)


def product_search(query):
    """Find products by name, SKU, barcode or brand, with price and stock where the system has them"""
    return _answer("pos", "product_search", _real_product_search, query)


def stock_levels(branch_id=None, query=None):
    """Stock per product and branch; null means the system does not report that number (unknown, not zero)"""
    return _answer("stock", "stock_levels", _real_stock_levels, branch_id, query)


def slow_movers(days=None, branch_id=None, min_on_hand=None, max_sold=None):
    """Products with stock but few sales in the last N days (default 60), with days of stock left"""
    return _answer("stock", "slow_movers", _real_slow_movers, days, branch_id, min_on_hand, max_sold)

def purchase_documents(status=None):
    """Orders to suppliers and transfers between branches, with what was ordered and what arrived"""
    return _answer("stock", "purchase_documents", _real_purchase_documents, status)


# What an agent may read when the questions above do not reach it (agentco/explore.py): MoySklad JSON API 1.2's read
# endpoints (dev.moysklad.ru), GET only. Money in its answers is in kopecks (÷ 100).
ENTITIES = ["product", "service", "bundle", "variant", "assortment", "productfolder", "counterparty", "organization", "employee",
            "store", "customerorder", "demand", "salesreturn", "invoiceout", "paymentin", "cashin", "retaildemand", "retailsalesreturn",
            "retailshift", "retailstore", "purchaseorder", "supply", "purchasereturn", "invoicein", "paymentout", "cashout", "move",
            "loss", "enter", "inventory", "processing", "contract", "project", "currency"]
EXPLORE = [
    {"id": "list", "method": "GET", "path": "/entity/{type}",
     "about": "a list of one kind: products, counterparties, orders, shipments (demand), receipts (supply), payments, retail sales …",
     "choices": {"type": ENTITIES},
     "params": {"type": "one of the choices", "filter": "e.g. moment>=2026-10-01 00:00:00;agent=<href>", "search": "text",
                "order": "moment,desc", "limit": "≤ 100", "offset": "0, 100 …", "expand": "agent,positions"}},
    {"id": "one", "method": "GET", "path": "/entity/{type}/{id}", "about": "one record of a kind, all its fields",
     "choices": {"type": ENTITIES}, "params": {"type": "one of the choices", "id": "its id", "expand": "positions,agent"}},
    {"id": "positions", "method": "GET", "path": "/entity/{type}/{id}/positions", "about": "the lines (products, quantities, prices) of one document",
     "choices": {"type": ["customerorder", "demand", "salesreturn", "invoiceout", "retaildemand", "purchaseorder", "supply",
                          "purchasereturn", "invoicein", "move", "loss", "enter", "inventory"]},
     "params": {"type": "the document's kind", "id": "its id", "expand": "assortment", "limit": "≤ 100"}},
    {"id": "stock", "method": "GET", "path": "/report/stock/all", "about": "stock of every product: on hand, reserved, in transit, cost",
     "params": {"filter": "e.g. store=<href>;stockMode=positiveOnly", "limit": "≤ 100", "offset": "0 …"}},
    {"id": "stock_by_store", "method": "GET", "path": "/report/stock/bystore", "about": "stock per warehouse", "params": {"limit": "≤ 100"}},
    {"id": "profit_by_product", "method": "GET", "path": "/report/profit/byproduct", "about": "sales, cost and profit per product for a period",
     "params": {"momentFrom": "YYYY-MM-DD HH:MM:SS", "momentTo": "YYYY-MM-DD HH:MM:SS", "limit": "≤ 100"}},
    {"id": "profit_by_counterparty", "method": "GET", "path": "/report/profit/bycounterparty", "about": "sales and profit per customer",
     "params": {"momentFrom": "…", "momentTo": "…", "limit": "≤ 100"}},
    {"id": "profit_by_employee", "method": "GET", "path": "/report/profit/byemployee", "about": "sales and profit per employee",
     "params": {"momentFrom": "…", "momentTo": "…", "limit": "≤ 100"}},
    {"id": "sales_series", "method": "GET", "path": "/report/sales/plotseries", "about": "sales by day/month",
     "params": {"momentFrom": "…", "momentTo": "…", "interval": "hour|day|month"}},
    {"id": "money_series", "method": "GET", "path": "/report/money/plotseries", "about": "money in and out by day/month",
     "params": {"momentFrom": "…", "momentTo": "…", "interval": "day|month"}},
    {"id": "money_by_account", "method": "GET", "path": "/report/money/byaccount", "about": "money on each cash desk and bank account now"},
    {"id": "counterparty_report", "method": "GET", "path": "/report/counterparty", "about": "each customer's sales, returns, balance, last sale",
     "params": {"limit": "≤ 100"}},
    {"id": "turnover", "method": "GET", "path": "/report/turnover/all", "about": "stock turnover per product: start, in, out, end",
     "params": {"momentFrom": "…", "momentTo": "…", "limit": "≤ 100"}},
    {"id": "dashboard", "method": "GET", "path": "/report/dashboard/{period}", "about": "the day's/week's/month's totals: sales, orders, money",
     "choices": {"period": ["day", "week", "month"]}, "params": {"period": "day|week|month"}},
]


def explore(endpoint=None, params=None):
    """Read what the questions above do not give, from EXPLORE only (agentco/explore.py)."""
    from agentco import explore as ex
    if MODE != "mock" and _missing():
        return _missing()
    try:
        return ex.run("MoySklad", EXPLORE, lambda method, path, query: _call(method, path, query), endpoint, params, MODE)
    except ApiError as exc:
        return {"error": str(exc)}


TOOLS = {"list_branches": list_branches, "sales_summary": sales_summary, "product_search": product_search, "stock_levels": stock_levels,
         "slow_movers": slow_movers, "purchase_documents": purchase_documents, "explore": explore}
