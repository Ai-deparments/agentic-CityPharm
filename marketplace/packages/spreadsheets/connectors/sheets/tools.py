"""Spreadsheets: answers the sales (pos) and stock contracts (marketplace/capabilities) from the company's own Excel or
CSV files, or its Google Sheets, instead of demo data. Comes with the `spreadsheets` package; the monitor's Data →
Spreadsheets page sets which file, sheet and columns hold what (docs/data.md), and agentco/sheets.py types them.

SHEETS_MODE=mock   the contracts' demo answers.
SHEETS_MODE=real   the tables the package's settings map (SHEETS_CONFIG, from company.yaml `packages: spreadsheets:
                   config: tables:`), each from its source:
                   - `file: savdo.xlsx`: a file in <company>/sheets/, read when asked and again only when it changes;
                   - `source: {google: <address or id>, range: "Sotuv!A1:F"}`: a Google sheet shared with the company's
                     service account (GOOGLE_SERVICE_ACCOUNT_JSON in .env), read through the Sheets API and kept a
                     minute (gsheets.py).
                   Nothing is copied. A question whose table is not set answers {"error": …, "unavailable": true}.
"""

from __future__ import annotations

import functools
import json
import os
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from agentco import contracts, sheets
from agentco.runtime.clock import company_now, local
from agentco.setup_text import text

MODE = os.environ.get("SHEETS_MODE", "mock")
TABLES = sheets.tables_of(json.loads(os.environ.get("SHEETS_CONFIG") or "{}"))
LANG = "uz" if os.environ.get("COMPANY_LANGUAGE") == "uz" else "en"
CURRENCY = os.environ.get("COMPANY_CURRENCY") or "UZS"
LIMIT = 500                                          # stock rows in one answer; more → "truncated" and how to narrow it
FOUND = 30                                           # products in one search
SLOW_DAYS = 60                                       # stock that lasts longer than this at the current speed is slow
ALL = {"en": "All branches", "uz": "Barcha filiallar"}
CAPABILITY = {"list_branches": "pos", "sales_summary": "pos", "product_search": "pos",
              "stock_levels": "stock", "slow_movers": "stock", "purchase_documents": "stock"}
NOT_THERE = ("sheet.not_set", "sheet.needs", "sheet.no_quantity")   # the data is not in the spreadsheets at all


# gsheets.py next to this file, loaded once per process (agentco/sheets.py google_at): the pos and stock copies of this
# connector share its token and the rows it read (Google allows 60 reads a minute).
GOOGLE = sheets.google_at(Path(__file__).resolve().with_name("gsheets.py"))


def _company() -> Path:
    return Path(os.environ.get("COMPANY_DIR") or ".")


def _has(kind: str) -> bool:
    return bool(TABLES.get(kind))


def _table(kind: str, needed_by: str = "") -> sheets.Loaded:
    if not TABLES.get(kind):
        raise sheets.SheetError("sheet.needs" if needed_by else "sheet.not_set", kind=kind)
    if GOOGLE.source(TABLES[kind]) is not None:                     # a Google sheet; else a file, as before
        return GOOGLE.load(TABLES[kind], kind)
    return sheets.load(_company(), TABLES[kind], kind)


def _when(t: sheets.Loaded) -> str:
    return local(datetime.fromtimestamp(t.updated, timezone.utc)).isoformat(sep=" ", timespec="minutes")


def _source(t: sheets.Loaded) -> Dict[str, Any]:
    """Where an answer came from, for the agent to say so: the file, its sheet and when it was last saved; for a Google
    sheet its name, address, sheet and range, and when it was read (Google saves every change at once)."""
    if t.origin:
        return {**t.origin, "updated": _when(t), "rows": len(t.rows)}
    return {"file": t.file, "sheet": t.sheet, "updated": _when(t), "rows": len(t.rows)}


def _round(n: Optional[float]) -> Optional[float]:
    if n is None:
        return None
    n = round(float(n), 2)
    return int(n) if n.is_integer() else n


def _today() -> date:
    return company_now().date()


def _dates(date_from: Optional[str], date_to: Optional[str]) -> Tuple[date, date]:
    d_to = sheets.day(date_to) if date_to else _today()
    d_from = sheets.day(date_from) if date_from else d_to
    if d_from is None or d_to is None:
        raise ValueError(f"dates are YYYY-MM-DD: {date_from!r} … {date_to!r}")
    if d_from > d_to:
        raise ValueError("date_from is after date_to")
    return d_from, d_to


def _branch(r: Dict[str, Any]) -> Tuple[str, str]:
    """(branch_id, branch) of a row: the branch's own name, or "all" when the sheet has no branches."""
    return (r["branch"], r["branch"]) if r.get("branch") else ("all", ALL[LANG])


def _in_branch(t: sheets.Loaded, branch_id: Optional[str]) -> List[Dict[str, Any]]:
    if not branch_id or branch_id == "all" or "branch" not in t.mapped:
        return t.rows
    wanted = sheets.key(branch_id)
    rows = [r for r in t.rows if sheets.key(r.get("branch")) == wanted]
    if not rows:
        names = sorted({r["branch"] for r in t.rows if r.get("branch")}, key=str.casefold)
        raise ValueError(text("sheet.unknown_branch", LANG, branch=branch_id, branches=", ".join(names[:30])))
    return rows


def _matches(r: Dict[str, Any], q: str, name: str = "product") -> bool:
    return not q or q in sheets.key(r.get(name)) or bool(r.get("sku") and q in sheets.key(r["sku"]))


def _product_key(r: Dict[str, Any], by_sku: bool) -> str:
    return sheets.key(r["sku"]) if by_sku and r.get("sku") else sheets.key(r.get("product"))


def _answer(fn):
    """Mock: the contract's demo answer, marked. Real: the spreadsheets; a table that is not set is "unavailable" (the
    data is not there), anything else wrong with a file or a Google sheet is an error the agent can pass on, with what
    to do (for a Google sheet not shared yet: the service account's e-mail to share it with)."""
    @functools.wraps(fn)
    def tool(*args, **kwargs):
        if MODE == "mock":
            return contracts.demo(CAPABILITY[fn.__name__], fn.__name__)
        try:
            out = fn(*args, **kwargs)
            source = out.get("source") if isinstance(out, dict) else None
            if isinstance(source, dict) and source.get("updated") and "as_of" not in out:
                out["as_of"] = source["updated"]          # figures as of the file's last save: old ones are said so
            return out
        except GOOGLE.GoogleError as exc:
            return GOOGLE.answer(exc, LANG)
        except sheets.SheetError as exc:
            out: Dict[str, Any] = {"error": sheets.message(exc, LANG)}
            if exc.code in NOT_THERE:
                out["unavailable"] = True
            return out
        except ValueError as exc:
            return {"error": str(exc)}
    return tool


# ------------------------------------------------------------------ sales (pos)
@_answer
def list_branches() -> Dict[str, Any]:
    """The branches the sales and stock tables name; one "all" branch when they name none."""
    names: Dict[str, str] = {}
    tables = [_table(kind) for kind in ("sales", "stock") if _has(kind)] or [_table("sales")]
    for t in tables:
        if "branch" in t.mapped:
            for r in t.rows:
                if r.get("branch"):
                    names.setdefault(sheets.key(r["branch"]), r["branch"])
    if not names:
        return {"branches": [{"id": "all", "name": ALL[LANG], "address": None}]}
    return {"branches": [{"id": n, "name": n, "address": None} for n in sorted(names.values(), key=str.casefold)]}


@_answer
def sales_summary(date_from: Optional[str] = None, date_to: Optional[str] = None, branch_id: Optional[str] = None) -> Dict[str, Any]:
    """Sales per branch for a date range (default today, in the company's time): revenue by currency, units and
    receipts when the sheet has those columns, and the five best products."""
    t = _table("sales")
    d_from, d_to = _dates(date_from, date_to)
    period = [r for r in _in_branch(t, branch_id) if d_from <= r["date"] <= d_to]
    groups: Dict[str, List[Dict[str, Any]]] = {}
    for r in period:
        groups.setdefault(_branch(r)[0], []).append(r)
    counted = "quantity" in t.mapped
    branches = []
    for bid in sorted(groups, key=str.casefold):
        rows = groups[bid]
        revenue: Dict[str, float] = {}
        products: Dict[str, Dict[str, Any]] = {}
        for r in rows:
            cur = str(r.get("currency") or CURRENCY).upper()
            revenue[cur] = revenue.get(cur, 0) + r["revenue"]
            p = products.setdefault(sheets.key(r["product"]), {"product": r["product"], "units": 0.0, "revenue": 0.0})
            p["units"] += r.get("quantity") or 0
            p["revenue"] += r["revenue"]
        receipts = len({r["receipt"] for r in rows if r.get("receipt")}) if "receipt" in t.mapped else None
        total = next(iter(revenue.values())) if len(revenue) == 1 else None
        best = sorted(products.values(), key=lambda p: -(p["units"] if counted else p["revenue"]))[:5]
        branches.append({"branch_id": bid, "branch": _branch(rows[0])[1], "revenue": {c: _round(v) for c, v in revenue.items()},
                         "units": _round(sum(r.get("quantity") or 0 for r in rows)) if counted else None,
                         "receipts": receipts, "returns": None,
                         "average_receipt": _round(total / receipts) if receipts and total is not None else None,
                         "gross_profit": None,
                         "top_products": [{"product": p["product"], "units": _round(p["units"]) if counted else None,
                                           "revenue": _round(p["revenue"])} for p in best]})
    out: Dict[str, Any] = {"date_from": d_from.isoformat(), "date_to": d_to.isoformat(), "branches": branches, "source": _source(t)}
    days = [r["date"] for r in t.rows]
    if days:
        out["data_from"], out["data_until"] = min(days).isoformat(), max(days).isoformat()
        if not period:
            out["note"] = text("sheet.no_rows", LANG, date_from=out["date_from"], date_to=out["date_to"],
                               first=out["data_from"], last=out["data_until"], updated=_when(t))
    return out


@_answer
def product_search(query: str) -> Dict[str, Any]:
    """Products by name or code: from the price list when one is set, else from the sales table (the price is then the
    last sale's amount divided by its quantity). Stock is the stock table's total over all branches, when it is set."""
    q = sheets.key(query)
    stock: Optional[Dict[str, float]] = None
    by_sku = False
    if _has("stock"):
        s = _table("stock")
        by_sku = "sku" in s.mapped
        stock = {}
        for r in s.rows:
            for k in {sheets.key(r["product"]), sheets.key(r.get("sku"))} - {""}:
                stock[k] = stock.get(k, 0) + r["quantity"]

    def on_hand(r: Dict[str, Any]) -> Optional[float]:
        if stock is None:
            return None
        k = sheets.key(r.get("sku")) if by_sku and r.get("sku") else sheets.key(r["product"])
        return _round(stock.get(k))

    if _has("products"):
        t = _table("products")
        found = [{"id": r.get("sku") or r["product"], "name": r["product"], "sku": r.get("sku"), "price": _round(r.get("price")),
                  "currency": str(r.get("currency") or CURRENCY).upper() if r.get("price") is not None else None, "stock": on_hand(r)}
                 for r in t.rows if _matches(r, q)]
        note = None
    else:
        t = _table("sales")
        latest: Dict[str, Dict[str, Any]] = {}
        for r in t.rows:
            if _matches(r, q):
                k = sheets.key(r["product"])
                if k not in latest or r["date"] >= latest[k]["date"]:
                    latest[k] = r
        found = [{"id": r.get("sku") or r["product"], "name": r["product"], "sku": r.get("sku"),
                  "price": _round(r["revenue"] / r["quantity"]) if r.get("quantity") else None,
                  "currency": str(r.get("currency") or CURRENCY).upper() if r.get("quantity") else None, "stock": on_hand(r)}
                 for r in sorted(latest.values(), key=lambda r: r["product"].casefold())]
        note = text("sheet.price_from_sales", LANG)
    out: Dict[str, Any] = {"products": found[:FOUND], "source": _source(t)}
    if note:
        out["price_note"] = note
    if len(found) > FOUND:
        out["truncated"] = True
        out["note"] = text("sheet.truncated", LANG, n=FOUND)
    return out


# ------------------------------------------------------------------ stock
@_answer
def stock_levels(branch_id: Optional[str] = None, query: Optional[str] = None) -> Dict[str, Any]:
    """Stock per product and branch, as the stock table has it (reserved and in transit only when it has those)."""
    t = _table("stock")
    q = sheets.key(query)
    rows = [r for r in _in_branch(t, branch_id) if _matches(r, q)]
    dates = [r["date"] for r in t.rows if r.get("date")]
    out: Dict[str, Any] = {"as_of": max(dates).isoformat() if dates else _when(t),
                           "rows": [{"branch_id": _branch(r)[0], "branch": _branch(r)[1], "product": r["product"],
                                     "product_id": r.get("sku"), "sellable": _round(r["quantity"]),
                                     "reserved": _round(r.get("reserved")), "in_transit": _round(r.get("in_transit"))} for r in rows[:LIMIT]],
                           "truncated": len(rows) > LIMIT, "source": _source(t)}
    if len(rows) > LIMIT:
        out["note"] = text("sheet.truncated", LANG, n=LIMIT)
    return out


@_answer
def slow_movers(days: int = SLOW_DAYS, branch_id: Optional[str] = None, min_on_hand: Optional[float] = None,
                max_sold: Optional[float] = None) -> Dict[str, Any]:
    """Products with stock but few sales in the last `days` of the sales table (it may end before today), with how many
    days the stock lasts at that speed; nothing sold = null, listed first."""
    days = int(days or SLOW_DAYS)
    if days < 1:
        raise ValueError("days must be at least 1")
    stock = _table("stock")
    sales = _table("sales", needed_by="slow_movers")
    if "quantity" not in sales.mapped:
        raise sheets.SheetError("sheet.no_quantity")
    last = max((r["date"] for r in sales.rows), default=_today())
    end = min(_today(), last)
    start = end - timedelta(days=days - 1)
    by_branch = "branch" in stock.mapped and "branch" in sales.mapped
    by_sku = "sku" in stock.mapped and "sku" in sales.mapped
    sold: Dict[Tuple[str, str], float] = {}
    for r in sales.rows:
        if start <= r["date"] <= end:
            k = (sheets.key(r.get("branch")) if by_branch else "", _product_key(r, by_sku))
            sold[k] = sold.get(k, 0) + (r.get("quantity") or 0)
    slow = []
    for r in _in_branch(stock, branch_id):
        if not r["quantity"] or r["quantity"] <= 0:
            continue
        n = sold.get((sheets.key(r.get("branch")) if by_branch else "", _product_key(r, by_sku)), 0)
        lasts = round(r["quantity"] / (n / days)) if n > 0 else None
        if (lasts is None or lasts > SLOW_DAYS) and (min_on_hand is None or r["quantity"] >= float(min_on_hand)) \
                and (max_sold is None or n <= float(max_sold)):
            slow.append({"branch_id": _branch(r)[0], "branch": _branch(r)[1], "product": r["product"], "on_hand": _round(r["quantity"]),
                         "sold": _round(n), "days_of_stock": lasts})
    slow.sort(key=lambda x: -(x["days_of_stock"] if x["days_of_stock"] is not None else 10 ** 9))
    return {"days": days, "slow_movers": slow[:100], "total": len(slow), "period": {"from": start.isoformat(), "to": end.isoformat()},
            "source": _source(stock), "sales_source": _source(sales)}


@_answer
def purchase_documents(status: Optional[str] = None) -> Dict[str, Any]:
    """Orders to suppliers from the purchase orders table, one document per order number with its lines. The status is
    the sheet's own when it has one, else from the quantities: received, partially_received or open."""
    t = _table("purchases", needed_by="purchase_documents")
    docs: Dict[str, Dict[str, Any]] = {}
    for r in t.rows:
        d = docs.setdefault(r["document"], {"id": r["document"], "type": "purchase", "status": None, "created": None,
                                            "supplier": None, "branch_id": None, "ordered": None, "received": None, "lines": []})
        if r.get("date") and (d["created"] is None or r["date"].isoformat() < d["created"]):
            d["created"] = r["date"].isoformat()
        for name, value in (("supplier", r.get("supplier")), ("branch_id", r.get("branch")), ("status", r.get("status"))):
            d[name] = d[name] or value
        for name in ("ordered", "received"):
            if r.get(name) is not None:
                d[name] = (d[name] or 0) + r[name]
        if r.get("product"):
            d["lines"].append({"product": r["product"], "ordered": _round(r.get("ordered")), "received": _round(r.get("received"))})
    out = []
    for d in docs.values():
        if not d["status"]:
            got, want = d["received"], d["ordered"]
            d["status"] = ("received" if got is not None and want and got >= want else
                           "partially_received" if got else "open")
        d["created"] = d["created"] or ""
        d["ordered"], d["received"] = _round(d["ordered"]), _round(d["received"])
        if not status or sheets.key(d["status"]) == sheets.key(status):
            out.append(d)
    out.sort(key=lambda d: d["created"], reverse=True)
    return {"documents": out[:100], "source": _source(t)}


TOOLS = {f.__name__: f for f in (list_branches, sales_summary, product_search, stock_levels, slow_movers, purchase_documents)}
