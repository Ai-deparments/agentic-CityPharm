"""iiko (restaurant POS): it answers the pos and stock contracts (marketplace/capabilities).

IIKO_MODE=mock   the contracts' demo answers, marked "demo": true, so departments work before iiko is connected.
IIKO_MODE=real   the iikoCloud API (https://api-ru.iiko.services/docs), built from its OpenAPI file
                 (https://api-ru.iiko.services/api-docs/docs) on 2026-10-13. Check it with ./bin/agentco check iiko --real
                 on the first restaurant before relying on it.
  - sign-in (v2): POST /api/v2/access_token {appId, clientSecret, apiKey} → a JWT for one hour, no refresh token: a new
    one five minutes before it ends, and once more after a 401. appId + clientSecret are the platform's own app on iiko's
    Developer Portal (IIKO_APP_ID, IIKO_CLIENT_SECRET); apiKey is the restaurant's key from iikoWeb → Integrations → API
    keys (IIKO_API_KEY), which decides the restaurants it sees. The v1 apiLogin sign-in is not used (deprecated).
  - branches: POST /api/1/organizations (returnAdditionalInfo: the address and the currency)
  - sales: POST /api/reporting/v1/olap/get, reportType SALES, with the DateRange filter on OpenDate.Typed the spec
    requires; a CUSTOM period covers at most 31 days, so longer periods are split. The spec says the field names change
    between versions, so they are read first from POST /api/reporting/v1/olap/columns/get (once an hour).
  - stock: POST /api/inventory/v1/stock_balance/list per organization (1000 rows a page, offset paging)
  - products: POST /api/nomenclature/v2/product/list (filters: name / productArticle "like", productId "in")
  - purchases: the API has no supplier orders. What it has: incoming invoices (goods received) and internal transfers,
    /api/inventory/v1/incoming_invoice/list and /internal_transfer/list, with names from /stores/list,
    /counteragents/list (suppliers only) and the products list.
  - 429 is documented: retried with a growing pause (Retry-After when iiko gives one). Calls go one after another, as
    iiko asks of integrations.
Read-only: nothing is created or changed in iiko, and nothing is stored here. Money is in whole units of the restaurant's
currency; quantities are in each product's own unit; null means iiko does not report it (unknown, not zero).
"""

from __future__ import annotations

import base64
import json
import os
import re
import threading
import time
from datetime import date, timedelta
from typing import Any, Dict, List, Optional, Tuple

from agentco import contracts

MODE = os.environ.get("IIKO_MODE", "mock")
BASE = os.environ.get("IIKO_API_URL", "https://api-ru.iiko.services").rstrip("/")
KEYS = ("IIKO_API_KEY", "IIKO_APP_ID", "IIKO_CLIENT_SECRET")
OLAP_DAYS = 31            # a CUSTOM DateRange of the OLAP report: at most 31 days, both ends included (OpenAPI)
MAX_DAYS = 366            # the longest period one question may ask for (12 report calls)
PAGE = 1000               # stock_balance/list, product/list and stores/list: at most 1000 rows a page
MAX_PAGES = 10            # per organization: 10 000 stock rows
MAX_ROWS = 500            # stock rows in one answer
DOC_DAYS = 30             # purchase_documents: documents of the last 30 days
TIMEOUT = 60              # the Timeout header (seconds, iiko's default 15): reports and balances are computed on the restaurant's server
CURRENCY = "UZS"          # only when iiko names no currency for a restaurant


class IikoError(RuntimeError):
    pass


_session: Dict[str, Any] = {"token": None, "until": 0.0}
_cache: Dict[str, Any] = {"orgs": None, "orgs_until": 0.0, "columns": None, "columns_until": 0.0}
_lock = threading.RLock()


def _today() -> date:
    """The company's today (company.yaml `company.timezone`), never the server's or UTC."""
    from agentco.runtime.clock import company_date
    return company_date()


def _stamp() -> str:
    """Now in the company's time with its offset (RFC 3339): the moment a stock balance is read at."""
    from agentco.runtime.clock import company_stamp
    return company_stamp()


# ------------------------------------------------------------------ the API: keys, token, calls

def _missing() -> Optional[Dict[str, Any]]:
    gone = [k for k in KEYS if not os.environ.get(k)]
    if not gone:
        return None
    return {"error": f"iiko is not connected yet: {', '.join(gone)} missing in .env (IIKO_API_KEY from iikoWeb → "
                     "Integrations → API keys; IIKO_APP_ID and IIKO_CLIENT_SECRET from us)", "needs": gone}


def _clean(text: str) -> str:
    """An error as people may read it: never a key, the app's secret or the token."""
    for secret in [os.environ.get(k) for k in KEYS] + [_session["token"]]:
        if secret:
            text = text.replace(secret, "***")
    return text


def _body(r) -> Any:
    try:
        return r.json()
    except ValueError:
        return None


def _why(r) -> str:
    data = _body(r)
    said = None
    if isinstance(data, dict):        # iikoTransport: errorDescription + error; the inventory/reporting API: message
        said = data.get("errorDescription") or data.get("message") or data.get("error") or data.get("title")
    return _clean(str(said or f"HTTP {r.status_code}"))[:300]


def _pause(r, attempt: int) -> float:
    try:
        return min(max(float(r.headers.get("Retry-After")), 1.0), 30.0)
    except (TypeError, ValueError):
        return float(2 ** attempt)


def _send(path: str, body: Dict[str, Any], token: Optional[str] = None):
    import httpx
    headers = {"Accept": "application/json", "Content-Type": "application/json", "Timeout": str(TIMEOUT)}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    r = None
    for attempt in range(5):
        try:
            r = httpx.request("POST", BASE + path, json=body, headers=headers, timeout=TIMEOUT + 30)
        except httpx.HTTPError as exc:
            raise IikoError(f"iiko did not answer ({type(exc).__name__})") from None
        if r.status_code != 429 or attempt == 4:
            return r
        time.sleep(_pause(r, attempt))                       # 429: iiko asks for a pause
    return r


def _expires(token: str) -> float:
    """When the JWT ends: its exp claim (iiko: one hour); an hour from now when it cannot be read."""
    now = time.time()
    try:
        part = token.split(".")[1]
        exp = float(json.loads(base64.urlsafe_b64decode(part + "=" * (-len(part) % 4)))["exp"])
    except Exception:  # noqa: BLE001 — an opaque token is fine: iiko says one hour
        exp = now + 3600
    exp = min(exp, now + 3600)
    return exp if exp > now + 600 else now + 3600            # a clock far off: trust iiko's hour


def _token() -> None:
    r = _send("/api/v2/access_token", {"appId": os.environ.get("IIKO_APP_ID", ""),
                                       "clientSecret": os.environ.get("IIKO_CLIENT_SECRET", ""),
                                       "apiKey": os.environ.get("IIKO_API_KEY", "")})
    data = _body(r)
    token = data.get("token") if isinstance(data, dict) else None
    if r.status_code >= 400 or not token:
        raise IikoError(f"iiko refused the keys ({r.status_code}: {_why(r)}): check IIKO_API_KEY (iikoWeb → Integrations → "
                        "API keys) and IIKO_APP_ID / IIKO_CLIENT_SECRET (the platform's app on iiko's Developer Portal)")
    _session.update(token=token, until=_expires(token) - 300)


def _refusal(path: str, r) -> str:
    code, why = r.status_code, _why(r)
    if code == 403:
        return f"iiko: this API key may not use {path} (403: {why}); allow it for the key in iikoWeb → Integrations → API keys"
    if code == 429:
        return "iiko is busy (429, five tries): ask again in a minute"
    if code == 502:
        return f"the restaurant's iiko server answered with a technical error (502: {why})"
    if code == 504:
        return "the restaurant's iiko server did not answer in time (504): ask for a shorter period or one branch"
    return f"iiko answered {code} on {path}: {why}"


def _call(path: str, body: Dict[str, Any]) -> Any:
    with _lock:                                              # one call at a time, as iiko asks
        if not _session["token"] or time.time() > _session["until"]:
            _token()
        r = _send(path, body, _session["token"])
        if r.status_code == 401:                             # the token ended or was revoked: one fresh sign-in
            _session.update(token=None, until=0.0)
            _token()
            r = _send(path, body, _session["token"])
    if r.status_code >= 400:
        raise IikoError(_refusal(path, r))
    data = _body(r)
    if data is None:
        raise IikoError(f"iiko answered {path} with something that is not JSON")
    return data


def _dict(data: Any) -> Dict[str, Any]:
    return data if isinstance(data, dict) else {}


def _list(data: Any, *keys: str) -> List[Dict[str, Any]]:
    if isinstance(data, dict):
        data = next((data[k] for k in keys if isinstance(data.get(k), list)), [])
    return [x for x in data if isinstance(x, dict)] if isinstance(data, list) else []


def _num(value: Any) -> Optional[float]:
    if value is None or isinstance(value, bool):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        try:
            return float(str(value).replace(" ", "").replace(" ", "").replace(",", "."))
        except ValueError:
            return None


def _qty(value: float) -> float:
    return int(value) if float(value).is_integer() else round(value, 3)


# ------------------------------------------------------------------ restaurants

def _orgs() -> List[Dict[str, Any]]:
    """The restaurants (iiko organizations) the API key sees, read once every 10 minutes."""
    if _cache["orgs"] is None or time.time() > _cache["orgs_until"]:
        data = _call("/api/1/organizations", {"returnAdditionalInfo": True, "includeDisabled": False})
        orgs = [{"id": str(o["id"]), "name": o.get("name") or str(o["id"]), "address": o.get("restaurantAddress") or None,
                 "currency": o.get("currencyIsoName") or None} for o in _list(data, "organizations") if o.get("id")]
        _cache.update(orgs=orgs, orgs_until=time.time() + 600)
    if not _cache["orgs"]:
        raise IikoError("iiko shows this API key no restaurants: choose them for the key in iikoWeb → Integrations → API keys")
    return _cache["orgs"]


def _chosen(branch_id: Optional[str]) -> List[Dict[str, Any]]:
    orgs = _orgs()
    if not branch_id:
        return orgs
    mine = [o for o in orgs if o["id"] == branch_id or o["name"].casefold() == str(branch_id).casefold()]
    if not mine:
        raise IikoError(f"iiko has no restaurant '{branch_id}' for this key. Restaurants: "
                        + ", ".join(f"{o['name']} ({o['id']})" for o in orgs))
    return mine


def _currency(org: Optional[Dict[str, Any]] = None) -> str:
    if org and org.get("currency"):
        return org["currency"]
    return next((o["currency"] for o in (_cache["orgs"] or []) if o.get("currency")), CURRENCY)


# ------------------------------------------------------------------ the OLAP sales report

def _columns() -> Dict[str, Dict[str, Any]]:
    """The SALES report's fields on this restaurant's iiko, as olap/columns/get names them (read once an hour)."""
    if _cache["columns"] is None or time.time() > _cache["columns_until"]:
        data = _call("/api/reporting/v1/olap/columns/get", {"reportType": "SALES"})
        _cache.update(columns=_parse_columns(data), columns_until=time.time() + 3600)
    return _cache["columns"]


def _parse_columns(data: Any) -> Dict[str, Dict[str, Any]]:
    """OpenAPI: a list of {name, canGroup, canAggregate, canFilter}. iikoServer's own shape, {FieldName: {groupingAllowed,
    aggregationAllowed, filteringAllowed}}, is read too."""
    if isinstance(data, dict):
        rows = next((data[k] for k in ("columns", "items", "data") if isinstance(data.get(k), list)), None)
        if rows is None:
            return {k: {"group": v.get("groupingAllowed", v.get("canGroup")), "aggregate": v.get("aggregationAllowed", v.get("canAggregate")),
                        "filter": v.get("filteringAllowed", v.get("canFilter"))} for k, v in data.items() if isinstance(v, dict)}
        data = rows
    return {str(c["name"]): {"group": c.get("canGroup"), "aggregate": c.get("canAggregate"), "filter": c.get("canFilter")}
            for c in (data if isinstance(data, list) else []) if isinstance(c, dict) and c.get("name")}


def _field(cols: Dict[str, Dict[str, Any]], use: str, *names: str, core: bool = False) -> Optional[str]:
    """The first of `names` this iiko has and allows for `use` (group, aggregate, filter). With no field list at all, only
    the usual names of the fields every sales report has (core)."""
    if not cols:
        return names[0] if core else None
    return next((n for n in names if n in cols and cols[n].get(use) is not False), None)


def _sales_fields() -> Dict[str, Optional[str]]:
    cols = _columns()
    f = {"dept": _field(cols, "group", "Department", core=True),             # the restaurant (торговое предприятие)
         "dept_id": _field(cols, "group", "Department.Id"),
         "day": _field(cols, "group", "OpenDate.Typed", core=True),           # the business day
         "revenue": _field(cols, "aggregate", "DishDiscountSumInt", "DishSumInt", core=True),   # after discounts, else before
         "receipts": _field(cols, "aggregate", "UniqOrderId.OrdersCount", core=True),
         "units": _field(cols, "aggregate", "DishAmountInt", core=True),
         "cost": _field(cols, "aggregate", "ProductCostBase.ProductCost"),
         "dish": _field(cols, "group", "DishName", core=True),
         "dish_id": _field(cols, "group", "DishId"),
         "sku": _field(cols, "group", "DishCode"),
         "category": _field(cols, "group", "DishCategory", "DishGroup"),
         "deleted": "OrderDeleted" if _field(cols, "filter", "OrderDeleted") else None,
         "written_off": "DeletedWithWriteoff" if _field(cols, "filter", "DeletedWithWriteoff") else None}
    if not f["dept"] or not f["revenue"]:
        raise IikoError("iiko's sales report here has no " + ("Department" if not f["dept"] else "DishDiscountSumInt / DishSumInt")
                        + " field (olap/columns/get): tell us, the report has to be mapped for this iiko version")
    return f


def _chunks(d_from: date, d_to: date) -> List[Tuple[date, date]]:
    """The period in pieces of at most 31 days (both ends included), as the OLAP report takes them."""
    out, start = [], d_from
    while start <= d_to:
        end = min(start + timedelta(days=OLAP_DAYS - 1), d_to)
        out.append((start, end))
        start = end + timedelta(days=1)
    return out


def _olap(f: Dict[str, Optional[str]], group: List[Optional[str]], aggregate: List[Optional[str]], d_from: date, d_to: date) -> List[Dict[str, Any]]:
    """Rows of the SALES report for the period, one call per 31 days; deleted orders and dishes left out where this iiko
    has those filters (iikoServer OLAP v2 docs: OrderDeleted, DeletedWithWriteoff)."""
    extra = []
    if f["deleted"]:
        extra.append({"name": "OrderDeleted", "filterType": "IncludeValues", "values": ["NOT_DELETED"]})
    if f["written_off"]:
        extra.append({"name": "DeletedWithWriteoff", "filterType": "ExcludeValues",
                      "values": ["DELETED_WITH_WRITEOFF", "DELETED_WITHOUT_WRITEOFF"]})
    rows: List[Dict[str, Any]] = []
    for start, end in _chunks(d_from, d_to):
        body = {"reportType": "SALES", "buildSummary": False, "groupByRowFields": [g for g in group if g],
                "aggregateFields": [a for a in aggregate if a],
                "filters": [{"name": "OpenDate.Typed", "filterType": "DateRange", "periodType": "CUSTOM", "from": start.isoformat(),
                             "to": end.isoformat(), "includeLow": True, "includeHigh": True}] + extra}
        rows += _list(_call("/api/reporting/v1/olap/get", body), "data")
    return rows


def _branch_of(row: Dict[str, Any], f: Dict[str, Optional[str]], orgs: List[Dict[str, Any]]) -> Tuple[str, str, Optional[Dict[str, Any]]]:
    """The report's restaurant (department) as one of the key's organizations: by id, else by name. A department that
    matches none keeps its own id or name."""
    did = str(row.get(f["dept_id"]) or "") if f["dept_id"] else ""
    name = str(row.get(f["dept"]) or "").strip()
    for o in orgs:
        if did and o["id"] == did:
            return o["id"], o["name"], o
    for o in orgs:
        if name and o["name"].casefold() == name.casefold():
            return o["id"], o["name"], o
    return did or name or "?", name or did or "?", None


def _dates(date_from: Optional[str], date_to: Optional[str]) -> Tuple[date, date]:
    try:
        d_to = date.fromisoformat(str(date_to)[:10]) if date_to else _today()
        d_from = date.fromisoformat(str(date_from)[:10]) if date_from else d_to
    except ValueError:
        raise IikoError("dates are YYYY-MM-DD") from None
    if d_from > d_to:
        raise IikoError("date_from is after date_to")
    if (d_to - d_from).days >= MAX_DAYS:
        raise IikoError(f"at most {MAX_DAYS} days at a time: ask for a shorter period")
    return d_from, d_to


def _wanted(branch_id: Optional[str], orgs: List[Dict[str, Any]]) -> Optional[set]:
    if not branch_id:
        return None
    ids = {o["id"] for o in orgs if o["id"] == branch_id or o["name"].casefold() == str(branch_id).casefold()}
    return ids or {str(branch_id)}


def _real_sales_summary(date_from=None, date_to=None, branch_id=None):
    d_from, d_to = _dates(date_from, date_to)
    orgs, f = _orgs(), _sales_fields()
    wanted = _wanted(branch_id, orgs)
    branches: Dict[str, Dict[str, Any]] = {}
    for r in _olap(f, [f["dept_id"], f["dept"], f["day"]], [f["revenue"], f["receipts"], f["units"], f["cost"]], d_from, d_to):
        bid, name, org = _branch_of(r, f, orgs)
        if wanted and bid not in wanted and name != branch_id:
            continue
        b = branches.setdefault(bid, {"branch_id": bid, "branch": name, "currency": _currency(org), "revenue": 0.0,
                                      "receipts": 0, "receipts_known": bool(f["receipts"]), "units": 0.0, "cost": 0.0, "days": {}})
        revenue, receipts = _num(r.get(f["revenue"])) or 0.0, int(_num(r.get(f["receipts"])) or 0) if f["receipts"] else 0
        b["revenue"] += revenue
        b["receipts"] += receipts
        b["units"] += (_num(r.get(f["units"])) or 0.0) if f["units"] else 0.0
        b["cost"] += (_num(r.get(f["cost"])) or 0.0) if f["cost"] else 0.0
        day = str(r.get(f["day"]) or "")[:10] if f["day"] else ""
        if day:
            d = b["days"].setdefault(day, {"date": day, "revenue": 0.0, "receipts": 0})
            d["revenue"] += revenue
            d["receipts"] += receipts
    if wanted and not branches and not any(o["id"] in wanted for o in orgs):
        _chosen(branch_id)                                   # an unknown branch: the refusal names the real ones
    top: Dict[str, List[Dict[str, Any]]] = {}
    if f["dish"] and f["units"] and branches:
        for r in _olap(f, [f["dept_id"], f["dept"], f["dish"]], [f["units"], f["revenue"]], d_from, d_to):
            bid, _, _ = _branch_of(r, f, orgs)
            if bid in branches:
                top.setdefault(bid, []).append({"product": str(r.get(f["dish"]) or "?"), "units": _num(r.get(f["units"])) or 0.0,
                                                "revenue": _num(r.get(f["revenue"])) or 0.0})
    out = []
    for bid, b in branches.items():
        best = _merge_top(top.get(bid, []))[:5]
        cost_known = bool(f["cost"]) and b["cost"] > 0
        receipts = b["receipts"] if b["receipts_known"] else None
        out.append({"branch_id": bid, "branch": b["branch"], "revenue": {b["currency"]: round(b["revenue"])},
                    "units": _qty(b["units"]) if f["units"] else None, "receipts": receipts, "returns": None,
                    "average_receipt": round(b["revenue"] / receipts) if receipts else None,
                    "gross_profit": round(b["revenue"] - b["cost"]) if cost_known else None,
                    "top_products": [{"product": x["product"], "units": _qty(x["units"]),
                                      "revenue": {b["currency"]: round(x["revenue"])}} for x in best],
                    **({"by_day": [{"date": d["date"], "revenue": {b["currency"]: round(d["revenue"])},
                                    "receipts": d["receipts"] if b["receipts_known"] else None}
                                   for d in sorted(b["days"].values(), key=lambda d: d["date"])]} if d_from != d_to else {})})
    out.sort(key=lambda x: -sum(x["revenue"].values()))
    after = "after discounts" if f["revenue"] == "DishDiscountSumInt" else "BEFORE discounts (this iiko has no DishDiscountSumInt)"
    return {"date_from": d_from.isoformat(), "date_to": d_to.isoformat(), "branches": out,
            "note": f"iiko OLAP sales report: revenue = what guests paid, {after}; receipts = orders; average_receipt = "
                    "revenue / receipts; gross_profit = revenue - cost of what was sold (null where iiko has no cost); "
                    "returns are not reported (null); a restaurant missing here sold nothing in the period"}


def _merge_top(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    merged: Dict[str, Dict[str, Any]] = {}
    for x in rows:                                           # the same dish from several 31-day pieces
        m = merged.setdefault(x["product"], {"product": x["product"], "units": 0.0, "revenue": 0.0})
        m["units"] += x["units"]
        m["revenue"] += x["revenue"]
    return sorted(merged.values(), key=lambda x: (-x["units"], -x["revenue"]))


GROUPS = ("product", "category")


def _has(text: Optional[str], *values: Any) -> bool:
    t = (text or "").strip().casefold()
    return not t or any(t in str(v).casefold() for v in values if v)


def _real_product_sales(date_from=None, date_to=None, branch_id=None, group_by="product", query=None, limit=50):
    group_by = group_by or "product"
    if group_by in ("supplier", "brand"):
        raise IikoError(f"iiko's sales report has no {group_by} per dish: ask by product or category")
    if group_by not in GROUPS:
        raise IikoError("group_by must be one of: product, category")
    limit = max(1, min(int(limit or 50), 500))
    d_from, d_to = _dates(date_from, date_to)
    orgs, f = _orgs(), _sales_fields()
    key = f["dish"] if group_by == "product" else f["category"]
    if not key or not f["units"]:
        raise IikoError(f"iiko's sales report here has no {'dish' if group_by == 'product' else 'dish category'} field: ask by product")
    wanted = _wanted(branch_id, orgs)
    sku = f["sku"] if group_by == "product" else None
    group = [key, sku] + ([f["dept_id"], f["dept"]] if wanted else [])
    groups: Dict[Tuple[str, Optional[str]], Dict[str, Any]] = {}
    currency = _currency(None)
    for r in _olap(f, group, [f["units"], f["revenue"], f["cost"]], d_from, d_to):
        if wanted:
            bid, name, org = _branch_of(r, f, orgs)
            if bid not in wanted and name != branch_id:
                continue
            currency = _currency(org)
        name, code = str(r.get(key) or "?"), (str(r.get(sku)) if sku and r.get(sku) not in (None, "") else None)
        if not _has(query, name, code):
            continue
        g = groups.setdefault((name, code), {"name": name, "sku": code, "units": 0.0, "net": 0.0, "cost": 0.0})
        g["units"] += _num(r.get(f["units"])) or 0.0
        g["net"] += _num(r.get(f["revenue"])) or 0.0
        g["cost"] += (_num(r.get(f["cost"])) or 0.0) if f["cost"] else 0.0
    ranked = sorted(groups.values(), key=lambda g: -g["net"])
    rows = [{"name": g["name"], "sku": g["sku"], "supplier": None, "category": g["name"] if group_by == "category" else None,
             "brand": None, "units": _qty(g["units"]), "returned": None, "net_sales": {currency: round(g["net"])},
             "gross_profit": round(g["net"] - g["cost"]) if f["cost"] and g["cost"] > 0 else None, "stock_left": None}
            for g in ranked[:limit]]
    return {"date_from": d_from.isoformat(), "date_to": d_to.isoformat(), "group_by": group_by, "rows": rows,
            "total_rows": len(ranked),
            "note": "iiko OLAP sales report: units = dishes sold; net_sales = after discounts; gross_profit = net sales - "
                    "cost of what was sold; returns and stock are not in this report (null): stock:slow_movers has stock"}


# ------------------------------------------------------------------ products and stock

def _find_products(query: str, limit: int) -> List[Dict[str, Any]]:
    """Products (not deleted) whose name, article or code contains the words, from iiko's nomenclature."""
    q = str(query or "").strip()
    found: Dict[str, Dict[str, Any]] = {}
    for field in ("name", "productArticle") + (("code",) if q.isdigit() else ()):
        if len(found) >= limit:
            break
        data = _call("/api/nomenclature/v2/product/list", {"filters": [{"field": field, "op": "like", "value": q},
                                                                        {"field": "isDeleted", "op": "eq", "value": False}],
                                                            "limit": min(limit, PAGE), "offset": 0})
        for p in _list(data, "items"):
            pid = str(p.get("productId") or p.get("id") or "")
            if pid and pid not in found:
                found[pid] = p
    return list(found.values())[:limit]


def _products_by_id(ids: List[str]) -> Dict[str, Dict[str, Any]]:
    out: Dict[str, Dict[str, Any]] = {}
    ids = list(dict.fromkeys(i for i in ids if i))
    for i in range(0, len(ids), 200):
        data = _call("/api/nomenclature/v2/product/list", {"filters": [{"field": "productId", "op": "in", "values": ids[i:i + 200]}],
                                                            "limit": PAGE, "offset": 0})
        for p in _list(data, "items"):
            out[str(p.get("productId") or p.get("id") or "")] = p
    return out


def _balances(org_id: str, at: str, product_ids: Optional[List[str]] = None, details: bool = True,
              rows_wanted: int = MAX_PAGES * PAGE) -> Tuple[List[Dict[str, Any]], bool]:
    """One restaurant's non-zero stock balances per store and product at a moment, page by page; and whether that was all."""
    rows: List[Dict[str, Any]] = []
    for _ in range(MAX_PAGES):
        body: Dict[str, Any] = {"organizationId": org_id, "balanceAt": at, "limit": PAGE, "offset": len(rows),
                                "shouldIncludeDetails": details}
        if product_ids:
            body["productIds"] = product_ids[:1000]
        data = _dict(_call("/api/inventory/v1/stock_balance/list", body))
        items = _list(data, "items")
        rows += items
        total = data.get("totalCount")
        if len(items) < PAGE or (isinstance(total, int) and len(rows) >= total):
            return rows, True
        if len(rows) >= rows_wanted:
            return rows, False
    return rows, False


def _real_list_branches():
    return {"branches": [{"id": o["id"], "name": o["name"], "address": o["address"], "currency": o["currency"]} for o in _orgs()]}


def _real_product_search(query):
    products = _find_products(query, 20)
    ids = [str(p.get("productId") or p.get("id")) for p in products]
    stock: Optional[Dict[str, float]] = {}
    why = None
    if ids:
        try:
            at = _stamp()
            for o in _orgs():
                for i in _balances(o["id"], at, ids, details=False)[0]:
                    pid = str(i.get("productId") or "")
                    stock[pid] = stock.get(pid, 0.0) + (_num(i.get("quantity")) or 0.0)
        except IikoError as exc:                             # the products still answer; their stock is unknown
            stock, why = None, str(exc)
    currency = next((o["currency"] for o in _cache["orgs"] or [] if o.get("currency")), None)   # unknown = null, never guessed
    out = []
    for p, pid in zip(products, ids):
        price = _num(p.get("defaultSalePrice"))
        price = price if price and price > 0 else None       # 0 = no sale price set: unknown, not free
        if stock is None:
            have = None
        elif pid in stock:
            have = _qty(stock[pid])
        else:                                                # the balance list is sparse: goods not in it have none
            have = 0 if p.get("type") in ("GOODS", "PREPARED") else None
        out.append({"id": pid, "name": p.get("name") or "?", "sku": p.get("productArticle") or None, "code": p.get("code") or None,
                    "kind": p.get("type"), "price": price, "currency": currency if price is not None else None, "stock": have})
    answer: Dict[str, Any] = {"products": out, "note": "price = iiko's default sale price; stock = all restaurants and stores "
                                                         "together, in the product's own unit (null for dishes, which iiko "
                                                         "does not keep in stock)"}
    if why:
        answer["stock_unavailable"] = why
    return answer


def _real_stock_levels(branch_id=None, query=None):
    at = _stamp()
    orgs = _chosen(branch_id)
    ids = None
    if query:
        ids = [str(p.get("productId") or p.get("id")) for p in _find_products(query, 1000)]
        if not ids:
            return {"as_of": at, "rows": [], "note": f"no product in iiko's nomenclature has '{query}' in its name or article"}
    rows: List[Dict[str, Any]] = []
    complete = True
    for o in orgs:
        items, done = _balances(o["id"], at, ids, rows_wanted=MAX_ROWS)
        complete = complete and done
        for i in items:
            d = i.get("details") if isinstance(i.get("details"), dict) else {}
            cost = _num(i.get("costSum"))
            qty = _num(i.get("quantity"))
            rows.append({"branch_id": o["id"], "branch": o["name"], "store_id": i.get("storeId"), "store": d.get("storeName"),
                         "product_id": i.get("productId"), "product": d.get("productName") or "?", "unit": d.get("amountUnitName"),
                         "sellable": _qty(qty) if qty is not None else None, "reserved": None, "in_transit": None,
                         "cost_sum": round(cost) if cost is not None else None})
    more = not complete or len(rows) > MAX_ROWS
    answer = {"as_of": at, "rows": rows[:MAX_ROWS], "truncated": more,
              "note": "iiko stock balance per store, in each product's own unit; a negative number = iiko's books show more "
                      "used than received; reserved and in transit are not reported (null); cost_sum = what the stock cost"}
    if more:
        answer["partial"] = f"only the first {MAX_ROWS} rows: ask with a product name or for one branch"
    return answer


def _real_slow_movers(days=None, branch_id=None, min_on_hand=None, max_sold=None):
    """Stock on hand now against what was sold in the last `days` days (the OLAP report, by dish id where iiko has it).
    A product iiko sells as it is (a bottle, a packaged good) is matched to its own sales; an ingredient is used up in
    dishes, never sold by itself, so products that are not on the menu and sold nothing are left out and counted."""
    days = max(1, min(int(days or 60), MAX_DAYS))
    today, at = _today(), _stamp()
    orgs = _chosen(branch_id)
    stock: Dict[Tuple[str, str], Dict[str, Any]] = {}
    complete = True
    for o in orgs:
        items, done = _balances(o["id"], at)
        complete = complete and done
        for i in items:
            pid, qty = str(i.get("productId") or ""), _num(i.get("quantity"))
            if not pid or qty is None:
                continue
            d = i.get("details") if isinstance(i.get("details"), dict) else {}
            s = stock.setdefault((o["id"], pid), {"branch_id": o["id"], "branch": o["name"], "product_id": pid,
                                                  "product": d.get("productName") or "?", "unit": d.get("amountUnitName"),
                                                  "on_hand": 0.0, "cost": 0.0, "stores": set()})
            s["on_hand"] += qty
            s["cost"] += _num(i.get("costSum")) or 0.0
            if d.get("storeName"):
                s["stores"].add(d["storeName"])
    f = _sales_fields()
    by = f["dish_id"] or f["dish"]
    if not by or not f["units"]:
        raise IikoError("iiko's sales report here has no dish field: slow movers cannot be matched to sales")
    sold: Dict[Tuple[str, str], float] = {}
    for r in _olap(f, [f["dept_id"], f["dept"], by], [f["units"]], today - timedelta(days=days - 1), today):
        bid, _, _ = _branch_of(r, f, orgs)
        key = str(r.get(by) or "")
        key = key if by == f["dish_id"] else key.casefold()
        sold[(bid, key)] = sold.get((bid, key), 0.0) + (_num(r.get(f["units"])) or 0.0)
    candidates = [s for s in stock.values() if s["on_hand"] > 0]
    try:
        info = _products_by_id([s["product_id"] for s in candidates])
        menu_known = True
    except IikoError:
        info, menu_known = {}, False
    out, left_out = [], 0
    for s in candidates:
        key = s["product_id"] if by == f["dish_id"] else s["product"].casefold()
        got = max(sold.get((s["branch_id"], key), 0.0), 0.0)
        p = info.get(s["product_id"]) or {}
        if not got and p and p.get("defaultIncludedInMenu") is not True:
            left_out += 1                                    # an ingredient: used in dishes, not sold by itself
            continue
        days_of_stock = round(s["on_hand"] / (got / days)) if got else None
        if (days_of_stock is None or days_of_stock > 60) and \
                (min_on_hand is None or s["on_hand"] >= float(min_on_hand)) and (max_sold is None or got <= float(max_sold)):
            price = _num(p.get("defaultSalePrice"))
            out.append(dict(s, sold=got, days_of_stock=days_of_stock, price=price if price and price > 0 else None))
    out.sort(key=lambda x: (x["days_of_stock"] is not None, -x["cost"], -(x["days_of_stock"] or 0)))
    lines = [{"branch_id": x["branch_id"], "branch": x["branch"], "product_id": x["product_id"], "product": x["product"],
              "unit": x["unit"], "stores": sorted(x["stores"]), "on_hand": _qty(x["on_hand"]), "sold": _qty(x["sold"]),
              "days_of_stock": x["days_of_stock"], "stock_supply_sum": round(x["cost"]),
              "supply_price": round(x["cost"] / x["on_hand"]) if x["cost"] else None, "retail_price": x["price"]}
             for x in out[:100]]
    answer = {"days": days, "slow_movers": lines, "total": len(out), "never_sold": sum(1 for x in out if x["days_of_stock"] is None),
              "ingredients_left_out": left_out, "stock_supply_sum_total": round(sum(x["cost"] for x in out)),
              "note": "stock now against sales in the period (iiko OLAP, by dish); never sold first, then by the money in "
                      "stock; ingredients (not on the menu, sold nothing) are left out: they are used in dishes, not sold"}
    if not menu_known:
        answer["note"] += "; iiko's product list did not answer, so ingredients could not be told apart and are included"
    if not complete:
        answer["partial"] = f"iiko has more stock rows than were read ({MAX_PAGES * PAGE} per restaurant); ask per branch"
    return answer


# ------------------------------------------------------------------ documents

def _paged(path: str, body: Dict[str, Any], key: str, size: int) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    for _ in range(MAX_PAGES):
        items = _list(_call(path, dict(body, limit=size, offset=len(rows))), key)
        rows += items
        if len(items) < size:
            break
    return rows


def _real_purchase_documents(status=None):
    """iiko's API has no orders to suppliers: what arrived (incoming invoices) and what moved between stores (internal
    transfers) in the last 30 days. ordered = null (unknown); received = the quantity of a processed document."""
    today = _today()
    period = {"from": (today - timedelta(days=DOC_DAYS - 1)).isoformat(), "to": (today + timedelta(days=1)).isoformat(),
              "returnFullDetails": True}
    raw = []
    for o in _orgs():
        for kind, path in (("purchase", "/api/inventory/v1/incoming_invoice/list"),
                           ("transfer", "/api/inventory/v1/internal_transfer/list")):
            for doc in _list(_call(path, dict(period, organizationId=o["id"])), "items", "documents"):
                if not doc.get("deleted"):
                    raw.append((kind, o, doc))
    if not raw:
        return {"documents": [], "note": f"no incoming invoices or internal transfers in iiko in the last {DOC_DAYS} days"}
    missing_names = []

    def names_of(what: str, read) -> Dict[str, Any]:
        try:
            return read()
        except IikoError:                                    # the documents still answer, with ids instead of names
            missing_names.append(what)
            return {}
    stores = names_of("stores", lambda: {str(s.get("id")): s.get("name") for s in
                                         _paged("/api/inventory/v1/stores/list", {}, "stores", PAGE)})
    suppliers = names_of("suppliers", lambda: {str(c.get("id")): c.get("name") for c in       # suppliers only, never employees or guests
                                               _paged("/api/inventory/v1/counteragents/list", {"type": ["supplier"]}, "counteragents", 500)
                                               if c.get("supplier") is not False and c.get("name")}) \
        if any(kind == "purchase" for kind, _, _ in raw) else {}
    names = names_of("products", lambda: {pid: p.get("name") for pid, p in _products_by_id(
        [str(i.get("product") or "") for _, _, doc in raw for i in doc.get("items") or [] if isinstance(i, dict)]).items()})
    docs = []
    for kind, o, doc in raw:
        state = "received" if doc.get("processed") else "draft"
        if status and state != status:
            continue
        lines = []
        for i in doc.get("items") or []:
            if not isinstance(i, dict):
                continue
            qty = _num(i.get("amount"))
            lines.append({"product": names.get(str(i.get("product") or "")) or str(i.get("product") or "?"),
                          "ordered": None, "received": _qty(qty) if qty is not None and state == "received" else None,
                          "quantity": _qty(qty) if qty is not None else None,
                          **({"store": stores.get(str(i.get("store")))} if kind == "purchase" and i.get("store") else {})})
        total = _num(doc.get("sum"))
        d = {"id": str(doc.get("documentId") or ""), "number": doc.get("number"), "type": kind, "status": state,
             "created": str(doc.get("date") or doc.get("dateCreated") or "")[:10], "branch_id": o["id"], "branch": o["name"],
             "supplier": (suppliers.get(str(doc.get("counteragent"))) if doc.get("counteragent") else None) if kind == "purchase" else None,
             "ordered": None, "received": None, "sum": {_currency(o): round(total)} if total is not None else None, "lines": lines}
        if kind == "transfer":
            d.update(from_store=stores.get(str(doc.get("storeFrom"))), to_store=stores.get(str(doc.get("storeTo"))))
        docs.append(d)
    docs.sort(key=lambda d: d["created"], reverse=True)
    answer = {"documents": docs[:50], "total": len(docs),
              "note": f"iiko's API has no orders to suppliers: purchases = incoming invoices (goods received) and transfers = "
                      f"internal transfers between stores, of the last {DOC_DAYS} days; status received = processed in iiko, "
                      "draft = saved but not processed; ordered is unknown (null); quantities are in each product's own unit"}
    if missing_names:
        answer["names_unavailable"] = f"iiko did not give the names of: {', '.join(missing_names)} (ids are shown instead)"
    return answer


# ------------------------------------------------------------------ tools

def _answer(capability: str, tool: str, real, *args: Any) -> Any:
    if MODE == "mock":
        return contracts.demo(capability, tool)
    if _missing():
        return _missing()
    try:
        return real(*args)
    except IikoError as exc:
        return {"error": _clean(str(exc))}


def list_branches():
    """List the branches (shops, restaurants, warehouses that sell)"""
    return _answer("pos", "list_branches", _real_list_branches)


def sales_summary(date_from=None, date_to=None, branch_id=None):
    """Sales per branch for a date range (default today) — revenue by currency, units, receipts, returns and top products where the system has them"""
    return _answer("pos", "sales_summary", _real_sales_summary, date_from, date_to, branch_id)


def product_search(query):
    """Find products by name, SKU, barcode or brand, with price and stock where the system has them"""
    return _answer("pos", "product_search", _real_product_search, query)


def product_sales(date_from=None, date_to=None, branch_id=None, group_by="product", query=None, limit=50):
    """Sales per product or category for a date range (default today), best first"""
    return _answer("pos", "product_sales", _real_product_sales, date_from, date_to, branch_id, group_by, query, limit)


def stock_levels(branch_id=None, query=None):
    """Stock per product and branch; null means the system does not report that number (unknown, not zero)"""
    return _answer("stock", "stock_levels", _real_stock_levels, branch_id, query)


def slow_movers(days=None, branch_id=None, min_on_hand=None, max_sold=None):
    """Products with stock but few sales in the last N days (default 60), with days of stock left"""
    return _answer("stock", "slow_movers", _real_slow_movers, days, branch_id, min_on_hand, max_sold)


def purchase_documents(status=None):
    """Goods received from suppliers (incoming invoices) and transfers between stores of the last 30 days"""
    return _answer("stock", "purchase_documents", _real_purchase_documents, status)


# What an agent may read when the questions above do not reach it (agentco/explore.py): iikoCloud's documented reads
# (api-ru.iiko.services/api-docs/docs, checked 2026-10-14), POST with a JSON body as every iikoCloud call; never a method
# that creates, changes, posts, unposts, closes or deletes. "org": "all" fills organizationIds with every restaurant the
# key sees, "one" fills organizationId when the key sees one restaurant; "body" are defaults, "fixed" cannot be changed.
# Guests and staff are not read (connector.yaml: personal_data false): no deliveries, customers or employees, suppliers
# only among counteragents, and OLAP fields about guests or staff are refused (left out of a saved report's rows).
_DOCS = {"organizationId": "restaurant id (optional when the key sees one)", "from": "YYYY-MM-DD", "to": "YYYY-MM-DD",
         "storeIds": "[store ids]", "returnFullDetails": "true = with the lines"}
_FILTERS = {"filters": '[{"field": "name", "op": "like", "value": "…"}] (AND)', "limit": "≤ 1000", "offset": "0, 100 …"}
_DATE_FILTER = ('[{"name": "OpenDate.Typed", "filterType": "DateRange", "periodType": "CUSTOM", "from": "YYYY-MM-DD", '
                '"to": "YYYY-MM-DD", "includeLow": true, "includeHigh": true}] (a date filter is required; CUSTOM ≤ 31 days; '
                'TRANSACTIONS: DateTime.DateTyped)')
EXPLORE = [
    # restaurants
    {"id": "organizations", "method": "POST", "path": "/api/1/organizations",
     "about": "restaurants (organizations) the key sees: address, currency, iiko version",
     "params": {"returnAdditionalInfo": "true = address, currency, version", "includeDisabled": "true|false"}},
    {"id": "terminal_groups", "method": "POST", "path": "/api/1/terminal_groups", "org": "all",
     "about": "each restaurant's groups of cash terminals", "params": {"organizationIds": "[ids]; empty = all", "includeDisabled": "true|false"}},
    {"id": "stores", "method": "POST", "path": "/api/inventory/v1/stores/list", "body": {"limit": 100},
     "about": "stores (warehouses: kitchen, bar …)", "params": {"limit": "≤ 1000", "offset": "0 …"}},
    # reports
    {"id": "olap_columns", "method": "POST", "path": "/api/reporting/v1/olap/columns/get",
     "about": "the fields an OLAP report can group, sum and filter by (they change between iiko versions: read them first)",
     "params": {"reportType": "SALES|TRANSACTIONS|DELIVERIES"}},
    {"id": "olap_report", "method": "POST", "path": "/api/reporting/v1/olap/get",
     "about": "any sales, transactions or deliveries report: rows grouped by fields, with sums (fields about guests or staff are refused)",
     "params": {"reportType": "SALES|TRANSACTIONS|DELIVERIES", "groupByRowFields": "[field names from olap_columns]",
                "aggregateFields": "[fields to sum] (required)", "filters": _DATE_FILTER, "buildSummary": "true = totals"}},
    {"id": "olap_presets", "method": "POST", "path": "/api/reporting/v1/olap/presets/list",
     "about": "the reports the restaurant saved in iikoOffice (ids and names)"},
    {"id": "olap_preset", "method": "POST", "path": "/api/reporting/v1/olap/presets/get", "about": "one saved report's rows for a period",
     "params": {"presetId": "from olap_presets", "dateFrom": "YYYY-MM-DD", "dateTo": "YYYY-MM-DD (not included)"}},
    {"id": "income_plan", "method": "POST", "path": "/api/reporting/v1/income-plan/list", "org": "one",
     "about": "a restaurant's planned income per day",
     "params": {"organizationId": "restaurant id", "dateFrom": "YYYY-MM-DD", "dateTo": "YYYY-MM-DD (included)"}},
    # stock and documents
    {"id": "stock_balance", "method": "POST", "path": "/api/inventory/v1/stock_balance/list", "org": "one",
     "body": {"balanceAt": lambda: _stamp(), "limit": 100},
     "about": "non-zero stock per store and product at a moment, with its cost",
     "params": {"organizationId": "restaurant id", "balanceAt": "RFC 3339 (default now)", "storeIds": "[ids]", "productIds": "[ids]",
                "productGroupIds": "[ids]", "shouldIncludeDetails": "true = names and units", "limit": "≤ 1000", "offset": "0 …"}},
    {"id": "incoming_invoices", "method": "POST", "path": "/api/inventory/v1/incoming_invoice/list", "org": "one",
     "about": "goods received from suppliers (incoming invoices)", "params": _DOCS},
    {"id": "incoming_invoice", "method": "POST", "path": "/api/inventory/v1/incoming_invoice/get", "org": "one",
     "about": "one incoming invoice in full", "params": {"organizationId": "restaurant id", "documentId": "its id"}},
    {"id": "returned_invoices", "method": "POST", "path": "/api/inventory/v1/returned_invoice/list", "org": "one",
     "about": "goods returned to suppliers", "params": _DOCS},
    {"id": "outgoing_invoices", "method": "POST", "path": "/api/inventory/v1/outgoing_invoice/list", "org": "one",
     "about": "goods sold or sent out by invoice", "params": _DOCS},
    {"id": "internal_transfers", "method": "POST", "path": "/api/inventory/v1/internal_transfer/list", "org": "one",
     "about": "moves between stores", "params": _DOCS},
    {"id": "writeoffs", "method": "POST", "path": "/api/inventory/v1/writeoff_document/list", "org": "one",
     "about": "write-offs (spoilage, staff meals …) with their accounts and cost", "params": _DOCS},
    {"id": "inventories", "method": "POST", "path": "/api/inventory/v1/incoming_inventory/list", "org": "one",
     "about": "stock counts and their differences", "params": _DOCS},
    {"id": "production_documents", "method": "POST", "path": "/api/inventory/v1/production_document/list", "org": "one",
     "about": "production (semi-finished items made)", "params": _DOCS},
    {"id": "sales_documents", "method": "POST", "path": "/api/inventory/v1/sales_document/list", "org": "one",
     "about": "sales documents (stock written off by sales)", "params": _DOCS},
    {"id": "suppliers", "method": "POST", "path": "/api/inventory/v1/counteragents/list", "body": {"limit": 100},
     "fixed": {"type": ["supplier"]}, "about": "suppliers (never staff or guests)",
     "params": {"isDeleted": "true|false", "limit": "≤ 500", "offset": "0 …"}},
    {"id": "supplier_prices", "method": "POST", "path": "/api/inventory/v1/counteragents/pricelist/list",
     "about": "one supplier's current price list", "params": {"counteragentId": "supplier id"}},
    # menu
    {"id": "products", "method": "POST", "path": "/api/nomenclature/v2/product/list", "body": {"limit": 100, "offset": 0},
     "about": "the nomenclature: dishes, goods, semi-finished items, services, modifiers",
     "params": {**_FILTERS, "filters": '[{"field": "name", "op": "like", "value": "…"}, {"field": "type", "op": "in", '
                                       '"values": ["DISH"]}] (AND)'}},
    {"id": "product_groups", "method": "POST", "path": "/api/nomenclature/v2/group/list",
     "body": {"filters": [], "limit": 100, "offset": 0}, "about": "product groups (menu and stock folders)", "params": _FILTERS},
    {"id": "product_categories", "method": "POST", "path": "/api/nomenclature/v1/nomenclature/category/list",
     "about": "product categories", "params": {"ids": "[ids]", "includeDeleted": "true|false", "limit": "rows", "offset": "0 …"}},
    {"id": "recipes", "method": "POST", "path": "/api/nomenclature/v2/assembly-chart/list",
     "about": "a product's recipes (assembly charts) over time: ingredients and amounts",
     "params": {"productId": "product id", "dateFrom": "YYYY-MM-DD", "dateTo": "YYYY-MM-DD",
                "includePreparedCharts": "true = down to store items"}},
    {"id": "recipe_breakdown", "method": "POST", "path": "/api/nomenclature/v2/assembly-chart/prepared",
     "about": "a dish broken down to the store items written off for it on a date (food cost)",
     "params": {"productId": "product id", "dateFrom": "YYYY-MM-DD", "organizationId": "restaurant id"}},
    {"id": "stop_lists", "method": "POST", "path": "/api/1/stop_lists", "org": "all", "about": "dishes out of stock now (stop lists)",
     "params": {"organizationIds": "[ids]; empty = all", "terminalGroupsIds": "[ids]"}},
    # dictionaries and money
    {"id": "discounts", "method": "POST", "path": "/api/1/discounts", "org": "all", "about": "discounts and surcharges set up"},
    {"id": "payment_types", "method": "POST", "path": "/api/1/payment_types", "org": "all", "about": "payment types (cash, card …)"},
    {"id": "removal_types", "method": "POST", "path": "/api/1/removal_types", "org": "all",
     "about": "reasons for deleting dishes from orders"},
    {"id": "accounts", "method": "POST", "path": "/api/finance/v1/account/list", "body": {"filters": [], "limit": 100, "offset": 0},
     "about": "financial accounts (cash desks, bank, the chart of accounts)", "params": _FILTERS},
    {"id": "balance_sheet", "method": "POST", "path": "/api/finance/v1/balance-sheet/list", "about": "every account's balance on a date",
     "params": {"balanceAt": "YYYY-MM-DD", "organizationIds": "[ids]"}},
    {"id": "account_transactions", "method": "POST", "path": "/api/finance/v1/account_transactions/list", "org": "one",
     "about": "one account's transactions for a period",
     "params": {"accountId": "from accounts", "organizationId": "restaurant id", "from": "YYYY-MM-DD", "to": "YYYY-MM-DD"}},
]
_BY_PATH = {e["path"]: e for e in EXPLORE}
OLAP_GET, OLAP_PRESET = "/api/reporting/v1/olap/get", "/api/reporting/v1/olap/presets/get"
COUNTERAGENTS = "/api/inventory/v1/counteragents/list"
PERSONAL = re.compile(r"customer|client|guest|phone|mail|address|card|waiter|cashier|employee|courier|user|author", re.I)


def _names(value: Any) -> List[str]:
    return [value] if isinstance(value, str) else [str(v) for v in value] if isinstance(value, list) else []


def _scrub(data: Any, gone: set) -> Any:
    """A saved report's rows without the fields about guests or staff."""
    if isinstance(data, dict):
        out = {}
        for k, v in data.items():
            if PERSONAL.search(str(k)):
                gone.add(str(k))
                continue
            out[k] = _scrub(v, gone)
        return out
    return [_scrub(v, gone) for v in data] if isinstance(data, list) else data


def _explore_fetch(method: str, path: str, params: Dict[str, Any]) -> Any:
    """explore's call: the entry's defaults, the agent's params, then what cannot be changed; the restaurants filled in."""
    entry = _BY_PATH[path]
    body = {k: v() if callable(v) else v for k, v in (entry.get("body") or {}).items()}
    body.update(params)
    body.update(entry.get("fixed") or {})
    for k, v in list(body.items()):
        if k.endswith("Ids") and isinstance(v, str):
            body[k] = [x.strip() for x in v.split(",") if x.strip()]
    if entry.get("org") == "all" and not body.get("organizationIds"):
        body["organizationIds"] = [o["id"] for o in _orgs()]
    elif entry.get("org") == "one" and not body.get("organizationId"):
        orgs = _orgs()
        if len(orgs) > 1:
            raise IikoError("this needs organizationId, one of: " + ", ".join(f"{o['name']} ({o['id']})" for o in orgs))
        body["organizationId"] = orgs[0]["id"]
    if path == OLAP_GET:
        asked = (_names(body.get("groupByRowFields")) + _names(body.get("groupByColFields")) + _names(body.get("aggregateFields"))
                 + [str(f.get("name")) for f in body.get("filters") or [] if isinstance(f, dict)])
        personal = sorted({n for n in asked if PERSONAL.search(n)})
        if personal:
            raise IikoError(f"iiko: {', '.join(personal)} would show guests or staff, which is not read here; leave them out")
    data = _call(path, body)
    if path == COUNTERAGENTS and isinstance(data, dict) and isinstance(data.get("counteragents"), list):
        data["counteragents"] = [c for c in data["counteragents"]          # suppliers only, as asked: never staff
                                 if isinstance(c, dict) and c.get("supplier") is not False and not c.get("employee")]
    if path == OLAP_PRESET:
        gone: set = set()
        data = _scrub(data, gone)
        if gone and isinstance(data, dict):
            data["left_out"] = f"fields about guests or staff: {', '.join(sorted(gone))}"
    return data


def explore(endpoint=None, params=None):
    """Read what the questions above do not give, from EXPLORE only (agentco/explore.py)."""
    from agentco import explore as ex
    if MODE != "mock" and _missing():
        return _missing()
    try:
        return ex.run("iiko", EXPLORE, _explore_fetch, endpoint, params, MODE)
    except IikoError as exc:
        return {"error": _clean(str(exc))}


TOOLS = {"list_branches": list_branches, "sales_summary": sales_summary, "product_search": product_search,
         "product_sales": product_sales, "stock_levels": stock_levels, "slow_movers": slow_movers,
         "purchase_documents": purchase_documents, "explore": explore}
