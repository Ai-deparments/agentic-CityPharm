"""BILLZ (sales and stock): it answers the pos and stock contracts (marketplace/capabilities).

BILLZ_MODE=mock   fictional demo data (ported from an earlier internal project): a camera store with two branches and
                  deliberate edge cases (missing prices, unknown stock buckets, zero-stock days, partial deliveries, a
                  branch transfer).
BILLZ_MODE=real   BILLZ 2.0 public API (https://docs.billz.io/) with BILLZ_SECRET_TOKEN, the integration key from BILLZ
                  (Settings → Integrations). Built from the docs and the OpenAPI file (checked 01.10.2026); verify with a
                  real key (./bin/agentco check billz) before relying on it.
                  - login: POST /v1/auth/login {secret_token} → a Bearer token for 15 days, refreshed with POST /v2/auth/refresh
                  - branches GET /v1/shop · products, prices and stock per shop GET /v2/products
                  - sales per shop and day GET /v1/general-report-table · stock and sales per product over a period
                    GET /v1/report-product-performance-table · sales per product GET /v1/product-general-table · who
                    bought what GET /v1/customer-purchases-table (all four are open to the integration key)
                  - supplier orders GET /v2/supplier-order
                  - BILLZ allows 2 requests a second: calls are paced, and a 429 is retried with a growing pause.

Every tool returns plain JSON-able data; money is in whole units of its currency. Nothing is stored.
"""

from __future__ import annotations

import functools
import hashlib
import os
import threading
import time
from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

MODE = os.environ.get("BILLZ_MODE", "mock")
BASE = os.environ.get("BILLZ_API_URL", "https://api-admin.billz.ai")
PLATFORM_ID = "7d4a4c38-dd84-4902-b744-0488b80a4c01"     # BILLZ's fixed platform id for integrations (OpenAPI: PlatformId)
MAX_PAGES = 5


class BillzError(RuntimeError):
    pass


# ------------------------------------------------------------------ mock data (from retail-taminot)

BRANCHES = [{"id": "br-chl", "name": "Branch 1"}, {"id": "br-yun", "name": "Branch 2"}]


def _p(id, name, brand, category, sku, price_minor, currency="UZS"):
    return {"id": id, "name": name, "brand": brand, "category": category, "sku": sku,
            "price": None if price_minor is None else price_minor / 100, "currency": currency if price_minor is not None else None}


PRODUCTS = [
    _p("p-1001", "Canon EOS R6 Mark II Body", "Canon", "Kameralar", "CAN-R6M2-BODY", 32_900_000_00),
    _p("p-1002", "Sony A7 IV Kit 28-70mm", "Sony", "Kameralar", "SON-A7IV-K2870", 31_500_000_00),
    _p("p-1010", "Sony A7 IV Body", "Sony", "Kameralar", "SON-A7IV-BODY", 28_400_000_00),
    _p("p-1003", "Sigma 24-70mm f/2.8 DG DN Art (Sony E)", "Sigma", "Obyektivlar", "SIG-2470-DGDN-E", 13_200_000_00),
    _p("p-1004", "Sigma 24-70mm F2.8 DG DN | Art (L-Mount)", "Sigma", "Obyektivlar", "SIG-2470-DGDN-L", 13_200_000_00),
    _p("p-1005", "DJI RS 4 Gimbal", "DJI", "Stabilizatorlar", "DJI-RS4", 6_450_000_00),
    _p("p-1006", "SanDisk Extreme PRO 128GB SDXC 200MB/s", "SanDisk", "Xotira kartalari", "SDSDXXD-128G", 420_000_00),
    _p("p-1007", "Godox V1 (Canon)", "Godox", "Chiroqlar", "GDX-V1-C", None),
    _p("p-1008", "Canon RF 50mm f/1.8 STM", "Canon", "Obyektivlar", "CAN-RF50-18", 2_750_000_00),
    _p("p-1009", "Nikon Z6 III Body", "Nikon", "Kameralar", "NIK-Z6III-BODY", 2_799_00, "USD"),
    _p("p-1011", "Manfrotto shtativ", None, None, None, None),
    _p("p-1012", "Fujifilm X-T50 Body", "Fujifilm", "Kameralar", "FUJ-XT50-BODY", 19_900_000_00),
]
_BY_ID = {p["id"]: p for p in PRODUCTS}
BUCKETS = ("sellable", "reserved", "in_transit", "returned", "defective", "in_service")
STOCK = {
    "br-chl": {"p-1001": (2, 1, 0, 0, 0, None), "p-1002": (3, 0, 1, 0, 0, 0), "p-1010": (1, 0, 0, 0, 0, 0),
               "p-1003": (6, 0, 0, 0, 1, 0), "p-1004": (1, 0, 0, 0, 0, 0), "p-1005": (4, 1, 0, 1, 0, 1),
               "p-1006": (35, 5, 20, 0, 0, None), "p-1007": (0, 0, None, None, None, None), "p-1008": (5, 0, 0, 0, 0, 0),
               "p-1009": (1, 1, 0, 0, 0, 0), "p-1011": (None, None, None, None, None, None), "p-1012": (2, 0, 0, 0, 0, 0)},
    "br-yun": {"p-1001": (0, 0, 0, 0, 0, 0), "p-1002": (1, 1, 0, 0, 0, 0), "p-1003": (0, 0, 0, 0, 0, 0),
               "p-1004": (2, 0, 0, 0, 0, 0), "p-1005": (2, 0, 0, 0, 1, None), "p-1006": (12, 0, 0, 0, 0, 0),
               "p-1007": (3, 0, 0, 0, 0, 0), "p-1008": (2, 0, 1, 0, 0, 0), "p-1012": (0, 0, 0, 0, 0, 0)},
}
ZERO_STOCK = {("br-chl", "p-1007"): range(0, 60), ("br-yun", "p-1001"): range(0, 9),
              ("br-yun", "p-1003"): range(0, 12), ("br-chl", "p-1001"): range(20, 24)}
BASE_RATE = {"p-1001": 0.35, "p-1002": 0.3, "p-1010": 0.01, "p-1003": 0.25, "p-1004": 0.1, "p-1005": 0.03,
             "p-1006": 1.6, "p-1007": 0.3, "p-1008": 0.2, "p-1009": 0.03, "p-1012": 0.5}
NEW_PRODUCTS = {"p-1012": 3}
DOCUMENTS = [
    {"id": "DOC-PO-0931", "type": "purchase", "supplier": "Demo Supplier A", "branch_id": "br-chl", "status": "partially_received", "days_ago": 6,
     "lines": [("p-1003", 4, 2), ("p-1004", 2, 0), ("p-1006", 20, 20)]},
    {"id": "DOC-PO-0925", "type": "purchase", "supplier": "Demo Supplier B", "branch_id": "br-yun", "status": "received", "days_ago": 14,
     "lines": [("p-1008", 3, 3)]},
    {"id": "DOC-PO-0940", "type": "purchase", "supplier": "Demo Supplier C", "branch_id": "br-chl", "status": "sent", "days_ago": 1,
     "lines": [("p-1005", 3, None)]},
    {"id": "DOC-TR-0012", "type": "transfer", "supplier": None, "branch_id": "br-yun", "status": "received", "days_ago": 3,
     "lines": [("p-1004", 1, 1)]},
]


def _noise(*parts: str) -> float:
    return hashlib.sha256("|".join(parts).encode()).digest()[0] / 255.0


def _today() -> date:
    """The company's today (company.yaml `company.timezone`), never the server's or UTC: "yesterday" at 01:00 in
    Tashkent is still the day before in Tashkent."""
    from agentco.runtime.clock import company_date
    return company_date()


def _stamp() -> str:
    from agentco.runtime.clock import company_stamp
    return company_stamp()


def _sales_rows(branch_id: str, days: int) -> List[Dict[str, Any]]:
    out = []
    today = _today()
    for pid, rate in BASE_RATE.items():
        if pid not in STOCK.get(branch_id, {}):
            continue
        phase = _noise(branch_id, pid)
        for ago in range(min(days, NEW_PRODUCTS.get(pid, days))):
            zero = ago in ZERO_STOCK.get((branch_id, pid), ())
            qty = 0 if zero else int((ago + 1) * rate + phase) - int(ago * rate + phase)
            price = _BY_ID[pid]["price"]
            out.append({"day": (today - timedelta(days=ago)).isoformat(), "product_id": pid, "branch_id": branch_id,
                        "qty_sold": qty, "in_stock": not zero,
                        "revenue": None if price is None else qty * price, "currency": _BY_ID[pid]["currency"]})
    return out


# ------------------------------------------------------------------ the real API

_session: Dict[str, Any] = {"access": None, "refresh": None, "until": 0.0, "last": 0.0}
_lock = threading.Lock()


def _missing() -> Optional[Dict[str, Any]]:
    if os.environ.get("BILLZ_SECRET_TOKEN"):
        return None
    return {"error": "BILLZ is not connected yet: BILLZ_SECRET_TOKEN (the integration key from BILLZ → Settings → "
                     "Integrations) is missing in .env", "needs": ["BILLZ_SECRET_TOKEN"]}


def _send(method: str, path: str, params: Optional[Dict[str, Any]] = None, body: Optional[Dict[str, Any]] = None,
          auth: bool = True):
    import httpx
    headers = {"platform-id": PLATFORM_ID, "Accept": "application/json"}
    if auth:
        headers["Authorization"] = f"Bearer {_session['access']}"
    params = {k: v for k, v in (params or {}).items() if v not in (None, "")}
    r = None
    for attempt in range(5):
        pause = 0.55 - (time.time() - _session["last"])        # 2 requests a second
        if pause > 0:
            time.sleep(pause)
        _session["last"] = time.time()
        try:
            r = httpx.request(method, BASE + path, params=params, json=body, headers=headers, timeout=60)
        except httpx.HTTPError as exc:
            raise BillzError(f"BILLZ did not answer ({type(exc).__name__})") from None
        if r.status_code != 429 or attempt == 4:
            return r
        time.sleep(2 ** attempt)                                   # BILLZ asks for a growing pause after a 429
    return r


def _body(r) -> Dict[str, Any]:
    try:
        data = r.json()
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {"items": data}


def _why(r) -> str:
    data = _body(r)
    return str(data.get("message") or data.get("error") or f"HTTP {r.status_code}")[:300]


def _token() -> None:
    """A Bearer token: refreshed while the refresh token lives (30 days), else a new login with the integration key."""
    r = None
    if _session["refresh"]:
        r = _send("POST", "/v2/auth/refresh", body={"refresh_token": _session["refresh"]}, auth=False)
    if r is None or r.status_code >= 400:
        r = _send("POST", "/v1/auth/login", body={"secret_token": os.environ.get("BILLZ_SECRET_TOKEN", "")}, auth=False)
    data = _body(r)
    data = data.get("data") if isinstance(data.get("data"), dict) else data
    if r.status_code >= 400 or not data.get("access_token"):
        raise BillzError(f"BILLZ refused the integration key ({_why(r)}): check BILLZ_SECRET_TOKEN")
    _session.update(access=data["access_token"], refresh=data.get("refresh_token"),
                    until=time.time() + int(data.get("expires_in") or 3600) - 300)


def _call(method: str, path: str, params: Optional[Dict[str, Any]] = None, body: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    with _lock:
        if not _session["access"] or time.time() > _session["until"]:
            _token()
        r = _send(method, path, params, body)
        if r.status_code == 401:                                   # the token was revoked: one fresh login
            _session.update(access=None, refresh=None)
            _token()
            r = _send(method, path, params, body)
    if r.status_code >= 400:
        raise BillzError(f"BILLZ answered {r.status_code}: {_why(r)}")
    return _body(r)


def _table(path: str, params: Dict[str, Any], key: str, pages: int = MAX_PAGES) -> Tuple[List[Dict[str, Any]], bool]:
    """Every page of a list (at most `pages`), and whether that was all of it."""
    out: List[Dict[str, Any]] = []
    for page in range(1, pages + 1):
        data = _call("GET", path, dict(params, page=page))
        rows = data.get(key) or []
        out += rows
        if len(rows) < int(params.get("limit") or 100) or len(out) >= int(data.get("count") or 0):
            return out, True
    return out, False


def _rows(path: str, params: Dict[str, Any], key: str, pages: int = MAX_PAGES) -> List[Dict[str, Any]]:
    return _table(path, params, key, pages)[0]


def _first_list(data: Dict[str, Any]) -> List[Dict[str, Any]]:
    return next((v for v in data.values() if isinstance(v, list)), [])


def _dates(date_from: Optional[str], date_to: Optional[str]):
    d_to = date.fromisoformat(date_to) if date_to else _today()
    d_from = date.fromisoformat(date_from) if date_from else d_to
    if d_from > d_to:
        raise ValueError("date_from is after date_to")
    return d_from, d_to


_shops: Dict[str, Any] = {"ids": None, "until": 0.0}


def _shop_ids(branch_id: Optional[str]) -> str:
    """The shops a report is about, always named: BILLZ answers some reports asked without shop_ids with "shop_ids are not
    found". All = every shop the key may see (read once every 10 minutes)."""
    if branch_id:
        return branch_id
    if not _shops["ids"] or time.time() > _shops["until"]:
        shops = _call("GET", "/v1/shop", {"limit": 100, "page": 1, "only_allowed": "true"}).get("shops") or []
        _shops.update(ids=",".join(str(s["id"]) for s in shops if s.get("id") and not s.get("deleted_at")), until=time.time() + 600)
    if not _shops["ids"]:
        raise BillzError("BILLZ shows this key no shops: give the integration key access to the shops (BILLZ → Settings → Integrations)")
    return _shops["ids"]


def _real_sales(date_from, date_to, branch_id) -> Dict[str, Any]:
    d_from, d_to = _dates(date_from, date_to)
    common = {"start_date": d_from.isoformat(), "end_date": d_to.isoformat(), "currency": "UZS", "shop_ids": _shop_ids(branch_id)}
    days = _rows("/v1/general-report-table", dict(common, detalization="day", limit=1000), "shop_stats_by_date")
    shops: Dict[str, Dict[str, Any]] = {}
    for r in days:
        s = shops.setdefault(r.get("shop_id") or "?", {"branch_id": r.get("shop_id") or "?", "branch": r.get("shop_name") or "?",
                                                       "gross": 0.0, "net": 0.0, "profit": 0.0, "receipts": 0, "returns": 0, "units": 0.0,
                                                       "cheques": 0.0, "cheques_known": True})
        s["gross"] += float(r.get("gross_sales") or 0)
        s["net"] += float(r.get("net_gross_sales") or 0)
        s["profit"] += float(r.get("gross_profit") or 0)
        s["receipts"] += int(r.get("orders_count") or 0)
        s["returns"] += int(r.get("returns_count") or 0)
        s["units"] += float(r.get("products_sold") or 0)
        if r.get("average_cheque") is None:                 # BILLZ's own average receipt, weighted by each day's receipts
            s["cheques_known"] = False
        else:
            s["cheques"] += float(r["average_cheque"]) * int(r.get("orders_count") or 0)
    top: Dict[str, List[Dict[str, Any]]] = {}
    for r in _rows("/v1/report-product-performance-table", dict(common, limit=1000), "table_data"):
        units = float(r.get("sold_amount") or 0) - float(r.get("returned_amount") or 0)   # this report's fields (not sold_measurement_value)
        if units > 0:
            top.setdefault(r.get("shop_id") or "?", []).append(dict(r, units=units))
    branches = []
    for sid, s in shops.items():
        best = sorted(top.get(sid, []), key=lambda x: -float(x.get("sold_sales_sum") or 0))[:5]
        branches.append({"branch_id": s["branch_id"], "branch": s["branch"], "revenue": {"UZS": round(s["gross"])},
                         "net_revenue": {"UZS": round(s["net"])}, "units": s["units"], "receipts": s["receipts"],
                         "returns": s["returns"], "average_receipt": _average(s),
                         "gross_profit": round(s["profit"]),
                         "top_products": [{"product": b.get("name") or "?", "units": b["units"]} for b in best]})
    return {"date_from": d_from.isoformat(), "date_to": d_to.isoformat(), "branches": branches,
            "note": "revenue = gross sales; net_revenue = after discounts and returns; average_receipt = BILLZ's own (BILLZ)"}


def _average(s: Dict[str, Any]) -> Optional[float]:
    """BILLZ's average receipt for the period: its daily figures weighted by receipts; net sales / receipts if it gave none."""
    if not s["receipts"]:
        return None
    return round((s["cheques"] if s["cheques_known"] else s["net"]) / s["receipts"])


def _product(p: Dict[str, Any]) -> Dict[str, Any]:
    prices = p.get("shop_prices") or []
    stock = [s.get("active_measurement_value") for s in p.get("shop_measurement_values") or [] if s.get("active_measurement_value") is not None]
    return {"id": str(p.get("id") or ""), "name": p.get("name") or "?", "sku": p.get("sku"), "barcode": p.get("barcode"),
            "brand": p.get("brand_name"), "price": prices[0].get("retail_price") if prices else None,
            "currency": prices[0].get("retail_currency") if prices else None, "stock": sum(stock) if stock else None}


def _real_stock(branch_id, query) -> Dict[str, Any]:
    rows, more = [], False
    for page in range(1, MAX_PAGES + 1):
        data = _call("GET", "/v2/products", {"search": query, "limit": 100, "page": page})
        products = data.get("products") or []
        for p in products:
            for s in p.get("shop_measurement_values") or []:
                if branch_id and s.get("shop_id") != branch_id:
                    continue
                rows.append({"branch_id": s.get("shop_id") or "?", "branch": s.get("shop_name"), "product_id": str(p.get("id") or ""),
                             "product": p.get("name") or "?", "sku": p.get("sku"), "sellable": s.get("active_measurement_value"),
                             "reserved": None, "in_transit": None})                  # not in this list: unknown, not zero
        more = len(products) == 100 and page == MAX_PAGES
        if len(products) < 100:
            break
    return {"as_of": _stamp(), "rows": rows, "truncated": more,
            **({"note": f"only the first {MAX_PAGES * 100} products: ask with a product name to narrow it"} if more else {})}


def _keep(on_hand: float, sold: float, min_on_hand, max_sold) -> bool:
    return (min_on_hand is None or on_hand >= float(min_on_hand)) and (max_sold is None or sold <= float(max_sold))


def _real_slow(days: int, branch_id, min_on_hand=None, max_sold=None) -> Dict[str, Any]:
    """One line per product and branch: its sizes and colours (BILLZ's variants) together, as people count them. The
    period's report gives stock at its start and end, sales and arrivals; the stock report gives the supplier and the
    last arrival of the lines shown."""
    today, shops = _today(), _shop_ids(branch_id)
    rows, complete = _table("/v1/report-product-performance-table", {"start_date": (today - timedelta(days=days)).isoformat(),
                            "end_date": today.isoformat(), "currency": "UZS", "shop_ids": shops, "limit": 1000},
                            "table_data", pages=40)
    groups: Dict[Tuple[str, str], Dict[str, Any]] = {}
    for r in rows:
        shop, name = r.get("shop_id") or "?", r.get("name") or "?"
        g = groups.setdefault((shop, r.get("sku") or name), {
            "branch_id": shop, "branch": r.get("shop_name"), "product": name, "sku": r.get("sku") or None, "ids": set(),
            "on_hand": 0.0, "sold": 0.0, "start": 0.0, "arrived": 0.0, "supply": 0.0, "retail": 0.0})
        g["ids"].add(r.get("product_id"))
        g["on_hand"] += float(r.get("stock_amount_end") or 0)
        g["sold"] += float(r.get("sold_amount") or 0) - float(r.get("returned_amount") or 0)
        g["start"] += float(r.get("stock_amount_begin") or 0)
        g["arrived"] += float(r.get("import_amount") or 0)
        g["supply"] += float(r.get("stock_supply_sum_end") or 0)
        g["retail"] += float(r.get("stock_retail_sum_end") or 0)
    out = []
    for g in groups.values():
        on_hand, sold = g["on_hand"], max(g["sold"], 0.0)
        if on_hand <= 0:
            continue
        days_of_stock = round(on_hand / (sold / days)) if sold else None
        if (days_of_stock is None or days_of_stock > 60) and _keep(on_hand, sold, min_on_hand, max_sold):
            out.append(dict(g, sold=sold, days_of_stock=days_of_stock))
    out.sort(key=lambda x: (x["days_of_stock"] is not None, -x["supply"], -(x["days_of_stock"] or 0)))
    shown = out[:100]
    arrivals = _arrivals(shops, today) if shown else {}
    lines = []
    for g in shown:
        seen = [arrivals[(g["branch_id"], pid)] for pid in g["ids"] if (g["branch_id"], pid) in arrivals]
        lines.append({"branch_id": g["branch_id"], "branch": g["branch"], "product": g["product"], "sku": g["sku"],
                      "variants": len(g["ids"]), "supplier": ", ".join(sorted({x for s in seen for x in s["suppliers"]})) or None,
                      "last_arrival": max((s["last"] for s in seen if s["last"]), default=None),
                      "on_hand": g["on_hand"], "sold": g["sold"], "days_of_stock": g["days_of_stock"], "on_hand_at_start": g["start"],
                      "arrived": g["arrived"], "supply_price": round(g["supply"] / g["on_hand"]), "retail_price": round(g["retail"] / g["on_hand"]),
                      "stock_supply_sum": round(g["supply"])})
    answer = {"days": days, "slow_movers": lines, "total": len(out),
              "never_sold": sum(1 for x in out if x["days_of_stock"] is None),
              "stock_supply_sum_total": round(sum(x["supply"] for x in out)),
              "note": "never sold first, then by the money in stock; one line per product and branch (variants = its sizes and "
                      "colours together); on_hand_at_start > 0 = it was already there when the period began; last_arrival = "
                      "its last import; prices = the stock's cost and retail value per unit"}
    if not complete:
        answer["partial"] = "BILLZ has more products than were read (40 000 rows); ask per branch for the rest"
    return answer


def _arrivals(shops: str, today: date) -> Dict[Tuple[str, str], Dict[str, Any]]:
    """Per branch and product (variant) in stock: its suppliers and its last import date, from the stock report."""
    out: Dict[Tuple[str, str], Dict[str, Any]] = {}
    for r in _rows("/v1/stock-report-table", {"report_date": today.isoformat(), "shop_ids": shops, "currency": "UZS",
                                              "limit": 1000}, "rows", pages=40):
        a = out.setdefault((r.get("shop_id") or "?", r.get("product_id")), {"suppliers": set(), "last": None})
        if r.get("supplier_name"):
            a["suppliers"].add(r["supplier_name"])
        last = (_local_time(r.get("last_import")) or "")[:10] or None
        if last and (a["last"] is None or last > a["last"]):
            a["last"] = last
    return out


GROUPS = ("product", "supplier", "category", "brand")


def _limit(value, default: int) -> int:
    return max(1, min(int(value or default), 500))


def _has(text: Optional[str], *values: Any) -> bool:
    t = (text or "").strip().lower()
    return not t or any(t in str(v).lower() for v in values if v)


def _category(r: Dict[str, Any]) -> Optional[str]:
    cats = r.get("product_categories") or []
    names = [c.get("name") for c in cats if isinstance(c, dict) and c.get("name")]
    return names[0] if names else next(iter(r.get("level_1") or []), None)


def _grouped(rows: List[Dict[str, Any]], group_by: str, query: Optional[str], limit: int) -> Tuple[List[Dict[str, Any]], int]:
    """Rows summed per product (name and SKU), supplier, category or brand; best net sales first."""
    groups: Dict[Any, Dict[str, Any]] = {}
    for r in rows:
        if not _has(query, r["name"], r["sku"], r["supplier"], r["category"], r["brand"]):
            continue
        key = (r["name"], r["sku"]) if group_by == "product" else r[group_by]
        g = groups.get(key)
        if g is None:
            g = groups[key] = dict(r, units=0.0, returned=0.0, net=0.0, gross_profit=0.0, stock_left=0.0)
            if group_by != "product":
                g.update(name=r[group_by] or "?", sku=None, supplier=None, category=None, brand=None)
                g[group_by] = r[group_by]
        for k in ("units", "returned", "net", "gross_profit"):
            g[k] += r[k]
        g["stock_left"] = None if g["stock_left"] is None or r["stock_left"] is None else g["stock_left"] + r["stock_left"]
    out = sorted(groups.values(), key=lambda g: -g["net"])
    return [{"name": g["name"], "sku": g["sku"], "supplier": g["supplier"], "category": g["category"], "brand": g["brand"],
             "units": g["units"], "returned": g["returned"], "net_sales": {"UZS": round(g["net"])},
             "gross_profit": round(g["gross_profit"]), "stock_left": g["stock_left"]} for g in out[:limit]], len(out)


def _real_product_sales(date_from, date_to, branch_id, group_by, query, limit) -> Dict[str, Any]:
    d_from, d_to = _dates(date_from, date_to)
    params = {"start_date": d_from.isoformat(), "end_date": d_to.isoformat(), "currency": "UZS", "limit": 1000,
              "shop_ids": _shop_ids(branch_id)}
    if not branch_id:
        params["group_without_shops"] = "true"
    raw, complete = _table("/v1/product-general-table", params, "products_stats_by_date", pages=20)
    rows = [{"name": r.get("product_name") or "?", "sku": r.get("product_sku") or None, "supplier": r.get("product_suppliers") or None,
             "category": _category(r), "brand": r.get("product_brand_name") or None,
             "units": float(r.get("sold_measurement_value") or 0), "returned": float(r.get("returned_measurement_value") or 0),
             "net": float(r.get("net_sales") or 0), "gross_profit": float(r.get("net_profit") or 0),
             "stock_left": None} for r in raw]                  # its left_end_date is 0 for every product: stock is in slow_movers
    out, total = _grouped(rows, group_by, query, limit)
    answer = {"date_from": d_from.isoformat(), "date_to": d_to.isoformat(), "group_by": group_by, "rows": out, "total_rows": total,
              "note": "units = sold; net_sales = after discounts and returns; gross_profit = net sales - their supply price; "
                      "stock and unsold products: stock:slow_movers (BILLZ)"}
    if not complete:
        answer["partial"] = "BILLZ has more rows than were read (20 000); ask for a shorter period or one branch"
    return answer


def _local_time(value: Any) -> Optional[str]:
    """A BILLZ time as the company's local time, "YYYY-MM-DD HH:MM"."""
    if not value:
        return None
    try:
        moment = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return str(value)[:16]
    if moment.tzinfo:
        from agentco.runtime.clock import local
        moment = local(moment)
    return moment.strftime("%Y-%m-%d %H:%M")


def _who_bought(lines: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Totals per customer and per seller, so an answer states BILLZ's sums instead of adding lines up itself."""
    def add(table, key, base, x):
        t = table.setdefault(key, dict(base, receipts=set(), lines=0, units=0.0, amount={}))
        t["lines"] += 1
        t["units"] += float(x["units"] or 0)
        if x["receipt"]:
            t["receipts"].add(x["receipt"])
        for cur, n in x["amount"].items():
            t["amount"][cur] = t["amount"].get(cur, 0) + n
    people: Dict[Any, Dict[str, Any]] = {}
    sellers: Dict[Any, Dict[str, Any]] = {}
    for x in lines:
        add(people, (x["customer"], x["phone"]), {"customer": x["customer"], "phone": x["phone"]}, x)
        add(sellers, x["seller"], {"seller": x["seller"] or "?"}, x)
    def rows(table):
        out = [dict(t, receipts=len(t["receipts"]) or None) for t in table.values()]
        return sorted(out, key=lambda t: -sum(t["amount"].values()))
    total: Dict[str, float] = {}
    for x in lines:
        for cur, n in x["amount"].items():
            total[cur] = total.get(cur, 0) + n
    return {"customers": rows(people), "sellers": rows(sellers), "total_amount": total}


def _real_purchases(date_from, date_to, branch_id, customer, product, limit) -> Dict[str, Any]:
    d_from, d_to = _dates(date_from, date_to)
    raw, complete = _table("/v1/customer-purchases-table", {"start_date": d_from.isoformat(), "end_date": d_to.isoformat(),
                           "shop_ids": _shop_ids(branch_id), "currency": "UZS", "with_customers": "true", "limit": 1000},
                           "purchases", pages=10)
    out = []
    for r in raw:
        phones = [p for p in (r.get("phone_numbers") or []) if p]
        if not _has(customer, r.get("customer_name"), *phones) or not _has(product, r.get("product_name"), r.get("product_sku")):
            continue
        out.append({"time": _local_time(r.get("created_at")), "branch": r.get("shop_name") or None, "receipt": r.get("order_number") or None,
                    "customer": r.get("customer_name") or "?", "phone": phones[0] if phones else None,
                    "product": r.get("product_name") or "?", "sku": r.get("product_sku") or None,
                    "units": r.get("sold_measurement_value"), "returned": r.get("returned_measurement_value"),
                    "amount": {"UZS": round(float(r.get("net_sales") or 0))}, "seller": r.get("seller_name") or None})
    out.sort(key=lambda x: x["time"] or "", reverse=True)
    answer = {"date_from": d_from.isoformat(), "date_to": d_to.isoformat(), "purchases": out[:limit], "total_purchases": len(out),
              **_who_bought(out),
              "note": "purchases = one line per product sold to a named customer; customers and sellers = their totals "
                      "(receipts, lines, units, amount after discounts and returns) over all of them"}
    if not complete:
        answer["partial"] = "BILLZ has more purchases than were read (10 000); ask for a shorter period"
    return answer


def _real_documents(status) -> Dict[str, Any]:
    docs = []
    for o in _first_list(_call("GET", "/v2/supplier-order", {"limit": 50, "page": 1})):
        ordered, received = o.get("total_measurement_value"), o.get("total_accepted_measurement_value")
        state = ("received" if o.get("is_finished") else "partially_received" if received and ordered and received < ordered
                 else str(o.get("status_id") or "open"))
        supplier = o.get("supplier")
        docs.append({"id": str(o.get("id") or ""), "number": o.get("name"), "type": "purchase", "status": state,
                     "created": str(o.get("created_at") or "")[:10],
                     "supplier": supplier.get("name") if isinstance(supplier, dict) else supplier,
                     "branch_id": o.get("shop_id"), "ordered": ordered, "received": received})
    return {"documents": [d for d in docs if not status or d["status"] == status]}


def _real(fn, *args) -> Dict[str, Any]:
    if _missing():
        return _missing()  # type: ignore[return-value]
    try:
        return fn(*args)
    except BillzError as exc:
        return {"error": str(exc)}


def _branches(branch_id: Optional[str]) -> List[str]:
    ids = [b["id"] for b in BRANCHES]
    if branch_id:
        if branch_id not in ids:
            raise ValueError(f"Unknown branch '{branch_id}'. Branches: {', '.join(ids)}")
        return [branch_id]
    return ids


# ------------------------------------------------------------------ tools

def list_branches() -> Dict[str, Any]:
    if MODE != "mock":
        return _real(lambda: {"branches": [{"id": str(s.get("id")), "name": s.get("name") or str(s.get("id")), "address": s.get("address") or None}
                                           for s in _call("GET", "/v1/shop", {"limit": 100, "page": 1, "only_allowed": "true"}).get("shops") or []
                                           if not s.get("deleted_at")]})
    return {"branches": BRANCHES}


def sales_summary(date_from: Optional[str] = None, date_to: Optional[str] = None, branch_id: Optional[str] = None) -> Dict[str, Any]:
    """Units and revenue per branch for a date range (default: today)."""
    if MODE != "mock":
        return _real(_real_sales, date_from, date_to, branch_id)
    d_from, d_to = _dates(date_from, date_to)
    days = (_today() - d_from).days + 1
    result = {"date_from": d_from.isoformat(), "date_to": d_to.isoformat(), "currency_note": "revenue is split by currency", "branches": []}
    for bid in _branches(branch_id):
        rows = [r for r in _sales_rows(bid, max(days, 1)) if d_from.isoformat() <= r["day"] <= d_to.isoformat()]
        revenue: Dict[str, float] = {}
        for r in rows:
            if r["revenue"] is not None:
                revenue[r["currency"]] = revenue.get(r["currency"], 0) + r["revenue"]
        top = sorted(((r["product_id"], r["qty_sold"]) for r in rows if r["qty_sold"]), key=lambda x: -x[1])[:5]
        result["branches"].append({"branch_id": bid, "branch": next(b["name"] for b in BRANCHES if b["id"] == bid),
                                   "units": sum(r["qty_sold"] or 0 for r in rows), "revenue": revenue,
                                   "top_products": [{"product": _BY_ID[p]["name"], "units": q} for p, q in top],
                                   "products_without_price": sorted({_BY_ID[r["product_id"]]["name"] for r in rows if r["revenue"] is None and r["qty_sold"]})})
    return result


def stock_levels(branch_id: Optional[str] = None, query: Optional[str] = None) -> Dict[str, Any]:
    """Stock per product and branch. null = BILLZ does not report that bucket (unknown, not zero)."""
    if MODE != "mock":
        return _real(_real_stock, branch_id, query)
    q = (query or "").lower()
    rows = []
    for bid in _branches(branch_id):
        for pid, vals in STOCK[bid].items():
            p = _BY_ID[pid]
            if q and q not in p["name"].lower() and q not in (p["sku"] or "").lower():
                continue
            rows.append({"branch_id": bid, "product_id": pid, "product": p["name"], **dict(zip(BUCKETS, vals))})
    return {"as_of": _stamp(), "rows": rows}


def product_search(query: str) -> Dict[str, Any]:
    if MODE != "mock":
        return _real(lambda: {"products": [_product(p) for p in _call("GET", "/v2/products", {"search": query, "limit": 20, "page": 1}).get("products") or []]})
    q = query.lower()
    return {"products": [p for p in PRODUCTS if q in p["name"].lower() or q in (p["sku"] or "").lower() or q in (p["brand"] or "").lower()]}


def slow_movers(days: int = 60, branch_id: Optional[str] = None, min_on_hand: Optional[float] = None,
                max_sold: Optional[float] = None) -> Dict[str, Any]:
    """Products with stock but few sales in the last `days` (zero-stock days are excluded from demand)."""
    if MODE != "mock":
        return _real(_real_slow, int(days or 60), branch_id, min_on_hand, max_sold)
    out = []
    for bid in _branches(branch_id):
        rows = _sales_rows(bid, days)
        for pid, vals in STOCK[bid].items():
            on_hand = vals[0]
            if not on_hand:
                continue
            mine = [r for r in rows if r["product_id"] == pid and r["in_stock"]]
            sold = sum(r["qty_sold"] or 0 for r in mine)
            per_day = sold / len(mine) if mine else 0
            days_of_stock = round(on_hand / per_day) if per_day else None
            if (days_of_stock is None or days_of_stock > 60) and _keep(on_hand, sold, min_on_hand, max_sold):
                out.append({"branch_id": bid, "product": _BY_ID[pid]["name"], "on_hand": on_hand, "sold": sold,
                            "in_stock_days": len(mine), "days_of_stock": days_of_stock})
    return {"days": days, "slow_movers": out}


def product_sales(date_from: Optional[str] = None, date_to: Optional[str] = None, branch_id: Optional[str] = None,
                  group_by: str = "product", query: Optional[str] = None, limit: int = 50) -> Dict[str, Any]:
    """Sales per product, supplier, category or brand for a date range (default: today), best first."""
    group_by = group_by or "product"
    if group_by not in GROUPS:
        return {"error": f"group_by must be one of: {', '.join(GROUPS)}"}
    if MODE != "mock":
        return _real(_real_product_sales, date_from, date_to, branch_id, group_by, query, _limit(limit, 50))
    d_from, d_to = _dates(date_from, date_to)
    rows = []
    for bid in _branches(branch_id):
        for r in _sales_rows(bid, max((_today() - d_from).days + 1, 1)):
            if d_from.isoformat() <= r["day"] <= d_to.isoformat() and r["currency"] in ("UZS", None):
                p = _BY_ID[r["product_id"]]
                rows.append({"name": p["name"], "sku": p["sku"], "supplier": None, "category": p["category"], "brand": p["brand"],
                             "units": float(r["qty_sold"] or 0), "returned": 0.0, "net": float(r["revenue"] or 0),
                             "gross_profit": round(float(r["revenue"] or 0) * 0.25), "stock_left": None})
    out, total = _grouped(rows, group_by, query, _limit(limit, 50))
    return {"date_from": d_from.isoformat(), "date_to": d_to.isoformat(), "group_by": group_by, "rows": out, "total_rows": total}


def customer_purchases(date_from: Optional[str] = None, date_to: Optional[str] = None, branch_id: Optional[str] = None,
                       customer: Optional[str] = None, product: Optional[str] = None, limit: int = 100) -> Dict[str, Any]:
    """Who bought what for a date range (default: today): customer, product, units, amount, seller."""
    if MODE != "mock":
        return _real(_real_purchases, date_from, date_to, branch_id, customer, product, _limit(limit, 100))
    d_from, d_to = _dates(date_from, date_to)
    names = ["Demo mijoz 1", "Demo mijoz 2", "Demo mijoz 3"]
    out = []
    for bid in _branches(branch_id):
        for i, r in enumerate(x for x in _sales_rows(bid, max((_today() - d_from).days + 1, 1)) if x["qty_sold"] and x["revenue"]):
            p, who = _BY_ID[r["product_id"]], names[i % len(names)]
            if d_from.isoformat() <= r["day"] <= d_to.isoformat() and _has(customer, who) and _has(product, p["name"], p["sku"]):
                out.append({"time": f"{r['day']} 12:00", "branch": next(b["name"] for b in BRANCHES if b["id"] == bid), "receipt": None,
                            "customer": who, "phone": None, "product": p["name"], "sku": p["sku"], "units": r["qty_sold"],
                            "returned": 0, "amount": {r["currency"]: r["revenue"]}, "seller": None})
    return {"date_from": d_from.isoformat(), "date_to": d_to.isoformat(), "purchases": out[:_limit(limit, 100)], "total_purchases": len(out),
            **_who_bought(out)}


def purchase_documents(status: Optional[str] = None) -> Dict[str, Any]:
    """Supplier orders and branch transfers. Transfers are never purchases."""
    if MODE != "mock":
        return _real(_real_documents, status)
    today = _today()
    docs = []
    for d in DOCUMENTS:
        if status and d["status"] != status:
            continue
        docs.append({"id": d["id"], "type": d["type"], "supplier": d["supplier"], "branch_id": d["branch_id"], "status": d["status"],
                     "created": (today - timedelta(days=d["days_ago"])).isoformat(),
                     "lines": [{"product": _BY_ID[p]["name"], "ordered": o, "received": r} for p, o, r in d["lines"]]})
    return {"documents": docs}


def create_intake_draft(document_id: str, lines: List[Dict[str, Any]], dry_run: bool = False) -> Dict[str, Any]:
    """WRITE: prepare an intake (prixod) from a supplier order. Demo mode only returns the draft; nothing is written."""
    if MODE != "mock":
        return {"error": "Intakes are not prepared in real BILLZ yet: do it in BILLZ (Imports → from the supplier order)."}
    if not any(d["id"] == document_id for d in DOCUMENTS):
        return {"error": f"Unknown document '{document_id}'. Documents: {', '.join(d['id'] for d in DOCUMENTS)}"}
    if dry_run:
        return {"ok": True, "preview": f"Prepare an intake draft for {document_id} with {len(lines)} line(s) in BILLZ (demo)."}
    return {"draft_id": f"mock-intake-{document_id}", "document_id": document_id, "lines": lines, "written": False,
            "note": "mock mode: nothing was written to BILLZ"}


# What an agent may read when the questions above do not reach it (agentco/explore.py): the BILLZ 2.0 public API's
# reads (docs.billz.io/openapi.yaml, checked 2026-10-14), GET only, each in the integration key's route list
# (docs.billz.io/reference/permissions). Reports name their shops: without shop_ids every shop the key sees is asked
# (_shop_ids; the entries marked all_shops), as BILLZ refuses some reports without them. Lists of ids are
# comma-separated; money is in whole units.
_PERIOD = {"start_date": "YYYY-MM-DD", "end_date": "YYYY-MM-DD"}
_SHOPS = {"shop_ids": "comma-separated; empty = all shops"}
_PAGED = {"limit": "rows a page", "page": "1, 2 …"}
_DETAIL = {"detalization": "day|week|month|year"}
EXPLORE = [
    # reports
    {"id": "sales_by_period", "method": "GET", "path": "/v1/general-report-table", "all_shops": True,
     "about": "sales per shop and day/week/month/year: gross, discounts, net, profit, receipts, returns, average receipt",
     "params": {**_PERIOD, **_SHOPS, "detalization": "day|week|month|year (required)", "currency": "UZS|USD", **_PAGED}},
    {"id": "sales_totals", "method": "GET", "path": "/v1/general-report", "all_shops": True,
     "about": "a period's totals and each shop's: sales, discounts, returns, profit, receipts, goods imported",
     "params": {**_PERIOD, **_SHOPS, "currency": "UZS|USD"}},
    {"id": "product_sales", "method": "GET", "path": "/v1/product-general-table", "all_shops": True,
     "about": "sales per product: sold, returned, net sales, profit, stock left",
     "params": {**_PERIOD, **_SHOPS, **_DETAIL, "group_without_shops": "true = one row a product",
                "sort_field": "e.g. net_sales", "sort_direction": "asc|desc", **_PAGED}},
    {"id": "product_performance", "method": "GET", "path": "/v1/report-product-performance-table", "all_shops": True,
     "about": "per product over a period: stock at start and end, imported, sold, returned, with sums",
     "params": {**_PERIOD, **_SHOPS, "group_without_shop": "true", "group_with_supplier": "true",
                "order_by": "+field or -field (default +product_name)", **_PAGED}},
    {"id": "stock_report", "method": "GET", "path": "/v1/stock-report-table", "all_shops": True,
     "about": "stock per product at the end of a day: quantity, supply and retail value, supplier, last import",
     "params": {"report_date": "YYYY-MM-DD", **_SHOPS, "currency": "UZS|USD", **_PAGED}},
    {"id": "supplier_sales", "method": "GET", "path": "/v1/product-sells-by-suppliers-table", "all_shops": True,
     "about": "sales per supplier's goods",
     "params": {**_PERIOD, **_SHOPS, "all_suppliers": "1 = every supplier", "supplier_ids": "comma-separated", **_DETAIL,
                "group_without_shops": "true", **_PAGED}},
    {"id": "seller_sales", "method": "GET", "path": "/v1/seller-general-table", "all_shops": True,
     "about": "sales per seller: receipts, net sales, profit, returns, average receipt",
     "params": {**_PERIOD, **_SHOPS, "detalization": "day|week|month|year (required)", "hide_sellers_without_sales": "true",
                "group_without_shops": "true", **_PAGED}},
    {"id": "customer_report", "method": "GET", "path": "/v1/customer-general-table", "all_shops": True,
     "about": "per customer over a period: purchases and amounts", "params": {**_PERIOD, **_SHOPS, **_PAGED}},
    {"id": "customer_purchases", "method": "GET", "path": "/v1/customer-purchases-table", "all_shops": True,
     "about": "who bought what: one line per product sold",
     "params": {**_PERIOD, **_SHOPS, "with_customers": "true = only sales with a customer", **_PAGED}},
    {"id": "transactions", "method": "GET", "path": "/v1/transaction-report-table", "all_shops": True,
     "about": "each receipt: time, shop, seller, cashier, customer, type, sums and payments",
     "params": {**_PERIOD, **_SHOPS, "order_types": "SALE,RETURN,EXCHANGE", "payment_type_ids": "comma-separated",
                "seller_ids": "comma-separated", **_PAGED}},
    {"id": "payment_totals", "method": "GET", "path": "/v1/transaction-report-totals", "all_shops": True,
     "about": "a period's totals with the sum per payment type (cash, card …)",
     "params": {**_PERIOD, **_SHOPS, "order_types": "SALE,RETURN,EXCHANGE", "payment_type_ids": "comma-separated"}},
    {"id": "write_off_report", "method": "GET", "path": "/v1/write-off-report-table", "all_shops": True,
     "about": "write-offs line by line: product, reason, shop, who, when", "params": {**_PERIOD, **_SHOPS, **_PAGED}},
    {"id": "import_report", "method": "GET", "path": "/v1/import-report-table", "all_shops": True,
     "about": "goods received (imports) line by line",
     "params": {**_PERIOD, **_SHOPS, "import_type": "import|supplier_order", **_PAGED}},
    {"id": "profit_and_loss", "method": "GET", "path": "/v1/profit-and-lose", "all_shops": True,
     "about": "income, expense and profit per account (the key needs BILLZ's Profit and loss right)",
     "params": {**_PERIOD, **_SHOPS, "currency": "UZS|USD"}},
    {"id": "supplier_returns", "method": "GET", "path": "/v1/supplier-order-return-report-table", "all_shops": True,
     "about": "goods returned to suppliers", "params": {**_PERIOD, **_SHOPS, "limit": "required", "page": "required"}},
    {"id": "stocktaking_result", "method": "GET", "path": "/v1/stocktaking-summary-table",
     "about": "the result of one finished stock count: shortages and surpluses",
     "params": {"stocktaking_guid": "its id (from stocktakings)", **_PAGED}},
    # what the company has
    {"id": "company", "method": "GET", "path": "/v1/company", "about": "the company: name, legal details, time zone, shops"},
    {"id": "shops", "method": "GET", "path": "/v1/shop", "about": "shops (branches)", "params": {"name": "text", **_PAGED}},
    {"id": "users", "method": "GET", "path": "/v1/user", "about": "staff and sellers: name, role, shops",
     "params": {"search": "text", "shop_ids": "comma-separated", "show_sellers": "true", **_PAGED}},
    {"id": "suppliers", "method": "GET", "path": "/v1/supplier", "about": "suppliers", "params": {"search": "text", **_PAGED}},
    {"id": "categories", "method": "GET", "path": "/v2/category", "about": "product categories",
     "params": {"search": "text", "parent_id": "a category id", "top_level": "true", **_PAGED}},
    {"id": "brands", "method": "GET", "path": "/v2/brand", "about": "brands", "params": {"search": "text", **_PAGED}},
    {"id": "products", "method": "GET", "path": "/v2/products", "about": "products with prices and stock per shop",
     "params": {"search": "text", "fields": "name,sku,barcode,category,brand", "include_empty_stocks": "true",
                "last_updated_date": "yyyy-mm-dd hh:mm:ss (UTC)", **_PAGED}},
    {"id": "sale", "method": "GET", "path": "/v2/order/{id}", "about": "one sale (receipt) in full: lines, payments, customer, seller",
     "params": {"id": "its id (from transactions: order_id)"}},
    {"id": "clients", "method": "GET", "path": "/v1/client", "about": "customers: name, phone, balance",
     "params": {"search": "text", "phone_number": "exact phone", **_PAGED}},
    {"id": "client", "method": "GET", "path": "/v1/customer/{id}", "about": "one customer in full", "params": {"id": "customer id"}},
    {"id": "debts", "method": "GET", "path": "/v1/debt", "about": "customers' debts: amount, paid, due date, status",
     "params": {"status": "fully_paid|unpaid|overdue|partial_paid", **_PERIOD, "customer_id": "id", "shop_ids": "comma-separated",
                "with_transactions": "true", **_PAGED}},
    {"id": "debt_totals", "method": "GET", "path": "/v1/debt-stats", "about": "debts in total: owed, paid, debtors, overdue",
     "params": {"status": "fully_paid|unpaid|overdue|partial_paid", **_PERIOD, "shop_ids": "comma-separated"}},
    {"id": "supplier_orders", "method": "GET", "path": "/v2/supplier-order",
     "about": "orders to suppliers: supplier, shop, ordered, accepted, payment status",
     "params": {"search": "text", "supplier_ids": "comma-separated", "shop_ids": "comma-separated",
                "payment_status": "paid|not_paid|partially_paid", **_PERIOD, **_PAGED}},
    {"id": "supplier_order_items", "method": "GET", "path": "/v2/supplier-order-products/{id}",
     "about": "the products of one supplier order", "params": {"id": "the order's id", "search": "text", **_PAGED}},
    {"id": "imports", "method": "GET", "path": "/v2/import", "about": "goods received (imports): supplier, shops, sums, status",
     "params": {"search": "text", **_PERIOD, "shops": "shop ids, comma-separated", "supplier_id": "id", **_PAGED}},
    {"id": "transfers", "method": "GET", "path": "/v2/transfer", "about": "transfers between shops",
     "params": {"departure_shops": "comma-separated", "arrival_shops": "comma-separated", "start_date": "YYYY-MM-DD HH:MM:SS",
                "end_date": "YYYY-MM-DD HH:MM:SS", **_PAGED}},
    {"id": "transfer_items", "method": "GET", "path": "/v2/transfer-items/{id}", "about": "the products of one transfer",
     "params": {"id": "the transfer's id", "search": "text", **_PAGED}},
    {"id": "stocktakings", "method": "GET", "path": "/v2/stocktaking", "about": "stock counts: shop, shortage, surplus, difference, status",
     "params": {"shop_ids": "comma-separated", "type": "full|partial", "start_created_date": "YYYY-MM-DD",
                "end_created_date": "YYYY-MM-DD", **_PAGED}},
    {"id": "cash_boxes", "method": "GET", "path": "/v1/cash-box", "about": "cash boxes (tills) of the shops",
     "params": {"shop_ids": "comma-separated", **_PAGED}},
    {"id": "payment_types", "method": "GET", "path": "/v1/company-payment-type", "about": "payment types", "params": _PAGED},
    {"id": "currency_rates", "method": "GET", "path": "/v2/company-currency-rates", "about": "exchange rates the company set",
     "params": {"currency": "USD|EUR", **_PERIOD, **_PAGED}},
]
_ALL_SHOPS = {e["path"] for e in EXPLORE if e.get("all_shops")}


def _explore_fetch(method: str, path: str, params: Dict[str, Any]) -> Dict[str, Any]:
    """explore's call: lists as BILLZ's comma-separated ids; a report without shop_ids asks every shop the key sees."""
    query = {k: ",".join(str(x) for x in v) if isinstance(v, (list, tuple)) else v for k, v in params.items()}
    if path in _ALL_SHOPS and not query.get("shop_ids"):
        query["shop_ids"] = _shop_ids(None)
    return _call(method, path, query)


def explore(endpoint=None, params=None):
    """Read what the questions above do not give, from EXPLORE only (agentco/explore.py)."""
    from agentco import explore as ex
    if MODE != "mock" and _missing():
        return _missing()
    try:
        return ex.run("BILLZ", EXPLORE, _explore_fetch, endpoint, params, MODE)
    except BillzError as exc:
        return {"error": str(exc)}


def _marked(fn):
    """Demo answers say so ("demo": true), so an agent never presents them as the company's own numbers."""
    @functools.wraps(fn)
    def tool(*args, **kwargs):
        out = fn(*args, **kwargs)
        return dict(out, demo=True) if MODE == "mock" and isinstance(out, dict) and not out.get("error") else out
    return tool


TOOLS = {f.__name__: _marked(f) for f in (list_branches, sales_summary, stock_levels, product_search, product_sales, customer_purchases,
                                          slow_movers, purchase_documents, create_intake_draft, explore)}
