"""Odoo: the company's books, its cash and bank, and its projects. It answers the accounting, bank and erp contracts
(marketplace/capabilities).

ODOO_MODE=mock   the contracts' demo answers, so departments work before Odoo is connected.
ODOO_MODE=real   Odoo's external API with a user's API key (Odoo → that user → Preferences → Account Security → New API
                 Key): ODOO_URL (https://company.odoo.com) and ODOO_API_KEY are all it needs on Odoo 19 and later.
                 ODOO_DB only when the server has several databases (else the first part of an odoo.com address, or the
                 one the server lists); ODOO_LOGIN only on Odoo 18 and older, whose API signs in with a login as well.
                 Built from Odoo's external API docs (checked 12.10.2026); verify with ./bin/agentco check odoo --real.
                 - Odoo 19 and later: the JSON-2 API, POST /json/2/<model>/<method> with the key as a bearer token.
                   Older Odoo: JSON-RPC, POST /jsonrpc (common.authenticate, then object.execute_kw), deprecated in
                   19 and removed in Odoo 22 / Online 21.1. Which one is chosen from the version Odoo reports
                   (common.version). On Odoo Online the external API needs a Custom plan (not One App Free or Standard).
                 - accounting: journal_export from posted journal items (account.move.line); profit_and_loss from the
                   income and expense accounts (account.account: account_type from Odoo 16, internal_group before);
                   expenses from the Expenses app (hr.expense)
                 - bank: balances and transactions of the Bank and Cash journals, from their accounts' posted items
                 - erp: projects (project.project) with their tasks
                 Fields that differ between Odoo versions are looked up first (fields_get), so 14 to 19 work alike.

                 - explore (agentco/explore.py): what the questions do not reach, through Odoo's read methods on the
                   business models only, without secrets or employees' private fields (see EXPLORE below)

Only reads: nothing in Odoo is changed and nothing is stored here. Money in whole units of the company's currency (a
journal kept in another currency: in that one).
"""

from __future__ import annotations

import itertools
import json
import os
import re
import threading
import time
from datetime import date, datetime, timedelta, timezone
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple

from agentco import contracts

MODE = os.environ.get("ODOO_MODE", "mock")
ENV = ("ODOO_URL", "ODOO_API_KEY")       # all it needs; ODOO_DB and ODOO_LOGIN only where Odoo asks for them
PAGE = 1000               # records per request
MAX_LINES = 5000          # journal items one answer lists at most (it says so when there are more)
MAX_SUM = 50000           # journal items added up here when Odoo cannot sum them itself (no read_group)
REVENUE = ("income", "income_other")                  # account.account account_type (Odoo 16+)
COST = ("expense_direct_cost",)
EXPENSE = ("expense", "expense_depreciation")
TASK_CLOSED = ("1_done", "1_canceled")                # project.task state (Odoo 17+)
TASK_STATE = {"01_in_progress": "in_progress", "02_changes_requested": "changes_requested", "03_approved": "approved",
              "04_waiting_normal": "waiting", "1_done": "done", "1_canceled": "canceled"}
APP = {"accounting": "Invoicing or Accounting", "bank": "Invoicing or Accounting", "erp": "Project"}


class OdooError(RuntimeError):
    def __init__(self, message: str, kind: str = "error"):
        super().__init__(message)
        self.kind = kind          # error · access (the user lacks a right) · missing (that app is not installed)


_state: Dict[str, Any] = {"protocol": None, "version": "", "db": None, "uid": None, "fields": {}, "currency": None,
                          "described": {}}
_lock = threading.RLock()
_ids = itertools.count(1)


# ------------------------------------------------------------------ the API

def _env(name: str) -> str:
    return os.environ.get(name, "").strip()


def _missing() -> Optional[Dict[str, Any]]:
    need = [v for v in ENV if not _env(v)]
    if not need:
        return None
    return {"error": f"Odoo is not connected yet: {', '.join(need)} missing in .env", "needs": need}


def _scrub(text: str) -> str:
    key = _env("ODOO_API_KEY")
    return text.replace(key, "***") if key else text


def _post(path: str, body: Any, headers: Dict[str, str]):
    """One POST to Odoo: a growing pause and retry when it answers 429 or 503 (busy); errors never carry the key."""
    import httpx
    r = None
    for attempt in range(4):
        try:
            r = httpx.request("POST", _env("ODOO_URL").rstrip("/") + path, json=body,
                              headers={"Content-Type": "application/json", "Accept": "application/json", **headers}, timeout=60)
        except httpx.HTTPError as exc:
            raise OdooError(f"Odoo did not answer at {_env('ODOO_URL')} ({type(exc).__name__})") from None
        if r.status_code not in (429, 503) or attempt == 3:
            break
        time.sleep(2 ** attempt)
    return r


def _body(r) -> Any:
    try:
        return r.json()
    except ValueError:
        return None


def _error(name: str, message: str) -> OdooError:
    lines = [x for x in (message or "").strip().splitlines() if x.strip()]
    said = _scrub(lines[0] if lines else "error")[:300]
    if "AccessError" in name or "AccessDenied" in name:
        return OdooError(said, "access")
    if "KeyError" in name or (said.startswith("Object ") and "doesn't exist" in said):    # no such model: no such app
        return OdooError(said, "missing")
    return OdooError(f"Odoo: {said}")


def _jsonrpc(service: str, method: str, *args: Any) -> Any:
    r = _post("/jsonrpc", {"jsonrpc": "2.0", "method": "call", "id": next(_ids),
                           "params": {"service": service, "method": method, "args": list(args)}}, {})
    data = _body(r)
    if r.status_code >= 400 or not isinstance(data, dict):
        raise OdooError(f"Odoo answered {r.status_code} at /jsonrpc: check ODOO_URL")
    if data.get("error"):
        err = data["error"].get("data") or {}
        raise _error(str(err.get("name") or ""), str(err.get("message") or data["error"].get("message") or ""))
    return data.get("result")


def _json2(model: str, method: str, body: Dict[str, Any]) -> Tuple[bool, Any]:
    """(found, result); found is False when this Odoo has no JSON-2 API (before 19)."""
    db = _db(needed=False)
    r = _post(f"/json/2/{model}/{method}", body,
              {"Authorization": f"bearer {_env('ODOO_API_KEY')}", **({"X-Odoo-Database": db} if db else {})})
    data = _body(r)
    if r.status_code == 200:
        return True, data
    said = isinstance(data, dict) and bool(data.get("name") or data.get("message"))
    if r.status_code in (404, 405) and not said:
        return False, None
    if r.status_code == 401:
        raise OdooError("Odoo refused the API key: check ODOO_API_KEY (and ODOO_DB, when the server has several databases)")
    name, message = (str(data.get("name") or ""), str(data.get("message") or "")) if said else ("", f"HTTP {r.status_code}")
    if r.status_code == 403:
        raise OdooError(_scrub(message)[:300], "access")
    if r.status_code == 404:
        raise OdooError(_scrub(message)[:300], "missing")
    raise _error(name, message)


def _protocol() -> str:
    """json2 for Odoo 19 and later, jsonrpc before, from the version Odoo reports; json2 too once /jsonrpc is gone."""
    if not _state["protocol"]:
        r = _post("/jsonrpc", {"jsonrpc": "2.0", "method": "call", "id": next(_ids),
                               "params": {"service": "common", "method": "version", "args": []}}, {})
        if r.status_code in (301, 302, 303, 307, 308):
            raise OdooError(f"Odoo answers at another address ({r.headers.get('location') or '?'}): put that one in ODOO_URL")
        data = _body(r)
        info = data.get("result") if isinstance(data, dict) else None
        if isinstance(info, dict):
            _state["protocol"], _state["version"] = ("json2" if _major(info) >= 19 else "jsonrpc"), str(info.get("server_version") or "")
        elif _json2("res.users", "context_get", {})[0]:
            _state["protocol"] = "json2"
        else:
            raise OdooError(f"{_env('ODOO_URL')} does not answer like Odoo (HTTP {r.status_code}): check ODOO_URL")
    return _state["protocol"]


def _major(info: Dict[str, Any]) -> int:
    first = (info.get("server_version_info") or [0])[0]
    digits = "".join(ch for ch in str(first) if ch.isdigit())          # 18, or 'saas~18' on Odoo Online
    return int(digits) if digits else 0


def _db(needed: bool) -> str:
    """The database: ODOO_DB, else the first part of an odoo.com address, else (when it is needed) the only one the
    server lists. JSON-2 does without one on a server with a single database; JSON-RPC always names it."""
    if _env("ODOO_DB"):
        return _env("ODOO_DB")
    if _state["db"] is None:
        host = _env("ODOO_URL").split("://", 1)[-1].split("/", 1)[0].split(":", 1)[0].lower()
        _state["db"] = host.split(".", 1)[0] if host.endswith(".odoo.com") and host.count(".") == 2 else ""
    if needed and not _state["db"]:
        try:
            names = _jsonrpc("db", "list")
        except OdooError:
            names = None
        if not (isinstance(names, list) and len(names) == 1):
            raise OdooError("This Odoo has several databases, or does not list them: fill in ODOO_DB (the database name)")
        _state["db"] = str(names[0])
    return _state["db"]


def _uid() -> int:
    if not _state["uid"]:
        if not _env("ODOO_LOGIN"):
            raise OdooError(f"This Odoo ({_state['version'] or 'before 19'}) signs in with a login as well as the key: fill in "
                            "ODOO_LOGIN, the login of the user who made the key")
        uid = _jsonrpc("common", "authenticate", _db(needed=True), _env("ODOO_LOGIN"), _env("ODOO_API_KEY"), {})
        if not uid:
            raise OdooError("Odoo refused the login: check ODOO_DB, ODOO_LOGIN and ODOO_API_KEY (an API key of that user)")
        _state["uid"] = uid
    return _state["uid"]


def _call(model: str, method: str, ids: Optional[List[int]] = None, **kwargs: Any) -> Any:
    """One ORM method, by its argument names: JSON-2 where Odoo has it, else JSON-RPC's execute_kw."""
    with _lock:
        if _protocol() == "json2":
            return _json2(model, method, dict(kwargs, **({"ids": ids} if ids is not None else {})))[1]
        return _jsonrpc("object", "execute_kw", _db(needed=True), _uid(), _env("ODOO_API_KEY"), model, method,
                        [ids] if ids is not None else [], kwargs)


def _fields(model: str) -> set:
    if model not in _state["fields"]:
        _state["fields"][model] = set(_call(model, "fields_get", attributes=["type"]) or {})
    return _state["fields"][model]


def _have(model: str, wanted: Iterable[str]) -> List[str]:
    there = _fields(model)
    return [f for f in wanted if f in there]


def _rows(model: str, domain: list, fields: List[str], order: str = "id", limit: int = MAX_LINES) -> Tuple[List[Dict[str, Any]], bool]:
    """The matching records a page at a time, at most `limit`: (rows, whether there were more)."""
    out: List[Dict[str, Any]] = []
    while True:
        size = min(PAGE, limit + 1 - len(out))
        page = _call(model, "search_read", domain=domain, fields=fields, order=order, offset=len(out), limit=size) or []
        out += page
        if len(page) < size or len(out) > limit:
            return out[:limit], len(out) > limit


def _grouped(model: str, domain: list, by: str, field: Optional[str]) -> Dict[int, float]:
    """{id of `by`: the sum of `field`, or the count without one}: Odoo adds up (read_group), else it is done here."""
    try:
        groups = _call(model, "read_group", domain=domain, fields=[f"{field}:sum" if field else by], groupby=[by], lazy=False) or []
        return {g[by][0]: float(g.get(field) or 0) if field else float(g.get("__count") or 0) for g in groups if g.get(by)}
    except OdooError as exc:
        if exc.kind != "error":
            raise
    rows, more = _rows(model, domain, [by] + ([field] if field else []), limit=MAX_SUM)
    if more:
        raise OdooError(f"Odoo did not add these up and there are over {MAX_SUM} records to add up here: ask for less")
    out: Dict[int, float] = {}
    for r in rows:
        if r.get(by):
            out[r[by][0]] = out.get(r[by][0], 0.0) + (float(r.get(field) or 0) if field else 1.0)
    return out


def _name(value: Any) -> Optional[str]:
    """A many2one's display name ([id, name]); None when empty."""
    return str(value[1]) if isinstance(value, (list, tuple)) and len(value) > 1 and value[1] else None


def _id(value: Any) -> Optional[int]:
    return value[0] if isinstance(value, (list, tuple)) and value else None


def _text(*values: Any) -> Optional[str]:
    return next((v.strip() for v in values if isinstance(v, str) and v.strip()), None)


def _money(value: Any) -> float:
    r = round(float(value or 0), 2)
    return int(r) if r == int(r) else r


def _today() -> date:
    from agentco.runtime.clock import company_today
    return date.fromisoformat(company_today())


def _now() -> str:
    from agentco.runtime.clock import company_tz
    return datetime.now(company_tz() or timezone.utc).isoformat(timespec="seconds")


def _period(period: str) -> Tuple[date, date]:
    """'2026-09' → that month; '2026-09-01..2026-09-15'; '2026-09-15' → that day."""
    p = str(period or "").strip()
    try:
        if ".." in p:
            a, b = p.split("..", 1)
            d_from, d_to = date.fromisoformat(a.strip()), date.fromisoformat(b.strip())
        elif len(p) == 7:
            d_from = date.fromisoformat(p + "-01")
            d_to = (d_from.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
        else:
            d_from = d_to = date.fromisoformat(p)
    except ValueError:
        raise ValueError(f"period must be YYYY-MM or YYYY-MM-DD..YYYY-MM-DD, not '{period}'") from None
    if d_from > d_to:
        raise ValueError("the period starts after it ends")
    return d_from, d_to


def _between(d_from: date, d_to: date) -> list:
    return [["date", ">=", d_from.isoformat()], ["date", "<=", d_to.isoformat()]]


def _currency() -> str:
    """The currency of the company of the key's user: the books are kept in it."""
    if not _state["currency"]:
        uid = _uid() if _protocol() == "jsonrpc" else (_call("res.users", "context_get") or {}).get("uid")
        users = (_call("res.users", "search_read", domain=[["id", "=", uid]], fields=["company_id"], limit=1) or []) if uid else []
        company = _id(users[0].get("company_id")) if users else None
        rows = _call("res.company", "search_read", domain=[["id", "=", company]] if company else [], fields=["currency_id"], limit=1) or []
        currency = _name(rows[0].get("currency_id")) if rows else None
        if not currency:
            raise OdooError("Odoo did not say the company's currency (res.company)")
        _state["currency"] = currency
    return _state["currency"]


def _answer(capability: str, tool: str, real: Callable[..., Any], *args: Any) -> Any:
    if MODE == "mock":
        return contracts.demo(capability, tool)
    if _missing():
        return _missing()
    try:
        return real(*args)
    except OdooError as exc:
        if exc.kind == "access":
            user = f"the Odoo user {_env('ODOO_LOGIN')}" if _env("ODOO_LOGIN") else "the Odoo user of this API key"
            return {"needs_access": f"{user} may not read this ({exc}): give it the rights of the "
                                    f"{APP.get(capability, 'needed')} app, read only is enough"}
        if exc.kind == "missing":
            app = "Expenses" if tool == "expenses" else APP.get(capability, "needed")
            return {"error": f"This Odoo has no {app} app, so it has none of this data", "unavailable": True}
        return {"error": str(exc)}
    except ValueError as exc:
        return {"error": str(exc)}
    except (KeyError, TypeError, IndexError, AttributeError) as exc:      # an answer shaped unlike every Odoo we know
        return {"error": _scrub(f"Odoo answered in a shape this connector does not know ({type(exc).__name__}: {exc})")[:300]}


# ------------------------------------------------------------------ accounting

def _codes(ids: Iterable[Optional[int]]) -> Dict[int, str]:
    wanted = sorted({i for i in ids if i})
    if not wanted:
        return {}
    rows, _ = _rows("account.account", [["id", "in", wanted]], ["code", "name"], limit=len(wanted))
    return {r["id"]: str(r.get("code") or r.get("name") or r["id"]) for r in rows}


def _side(codes: List[str]) -> str:
    seen = list(dict.fromkeys(codes))
    if not seen:
        return "—"
    return ", ".join(seen) if len(seen) <= 3 else f"{', '.join(seen[:3])} +{len(seen) - 3}"


def _real_journal(period: str) -> Dict[str, Any]:
    d_from, d_to = _period(period)
    lines, more = _rows("account.move.line", [["parent_state", "=", "posted"]] + _between(d_from, d_to),
                        _have("account.move.line", ["move_id", "date", "account_id", "debit", "credit", "name"]),
                        order="date asc, move_id asc, id asc")
    code = _codes(_id(x.get("account_id")) for x in lines)
    currency = _currency()
    moves: Dict[Any, List[Dict[str, Any]]] = {}
    for x in lines:
        moves.setdefault(_id(x.get("move_id")), []).append(x)
    entries = []
    for items in moves.values():                     # each debit line against the entry's credit side
        credit = _side([code.get(_id(x.get("account_id")), "?") for x in items if (x.get("credit") or 0) > 0])
        for x in items:
            if (x.get("debit") or 0) <= 0:
                continue
            move, said = _name(x.get("move_id")) or "", _text(x.get("name"))
            entries.append({"date": str(x.get("date") or "")[:10], "debit": code.get(_id(x.get("account_id")), "?"),
                            "credit": credit, "amount": _money(x["debit"]), "currency": currency,
                            "description": (f"{move}: {said}" if said and said != move else move) or None})
    out: Dict[str, Any] = {"period": period, "entries": entries}
    if more:
        out["note"] = f"Only the first {MAX_LINES} journal items of the period are here: ask for a shorter period"
    return out


def _real_pnl(period: str) -> Dict[str, Any]:
    d_from, d_to = _period(period)
    if "account_type" in _fields("account.account"):                 # Odoo 16 and later
        accounts, _ = _rows("account.account", [["account_type", "in", list(REVENUE + COST + EXPENSE)]], ["name", "account_type"])
        kind = {a["id"]: "revenue" if a["account_type"] in REVENUE else "cost" if a["account_type"] in COST else "expense"
                for a in accounts}
        with_cost = True
    else:                                                            # before 16: cost of sales is one more expense
        accounts, _ = _rows("account.account", [["internal_group", "in", ["income", "expense"]]], ["name", "internal_group"])
        kind = {a["id"]: "revenue" if a["internal_group"] == "income" else "expense" for a in accounts}
        with_cost = False
    names = {a["id"]: str(a.get("name") or a["id"]) for a in accounts}
    sums = _grouped("account.move.line", [["parent_state", "=", "posted"], ["account_id", "in", sorted(kind)]] + _between(d_from, d_to),
                    "account_id", "balance") if kind else {}
    revenue = -sum(v for k, v in sums.items() if kind.get(k) == "revenue")        # income sits on the credit side
    cost = sum(v for k, v in sums.items() if kind.get(k) == "cost")
    spent: Dict[str, float] = {}
    for k, v in sums.items():
        if kind.get(k) == "expense" and round(v, 2):
            spent[names[k]] = spent.get(names[k], 0.0) + v
    return {"period": period, "currency": _currency(), "revenue": _money(revenue),
            "cost_of_sales": _money(cost) if with_cost else None,
            "expenses": [{"category": n, "amount": _money(v)} for n, v in sorted(spent.items(), key=lambda kv: -kv[1])],
            "net_profit": _money(revenue - cost - sum(spent.values())),
            "note": "From posted journal entries only (drafts are left out), in the company's currency"}


def _real_expenses(period: str, category: Optional[str]) -> Dict[str, Any]:
    d_from, d_to = _period(period)
    have = _fields("hr.expense")
    amount = ("total_amount" if "total_amount_currency" in have           # Odoo 17+: total_amount is the company's currency
              else "total_amount_company" if "total_amount_company" in have else "total_amount")
    domain = _between(d_from, d_to) + ([["state", "!=", "refused"]] if "state" in have else [])
    rows, more = _rows("hr.expense", domain, _have("hr.expense", ["date", "name", "product_id", "account_id", "employee_id", "state", amount]),
                       order="date desc, id desc", limit=500)
    want = str(category or "").strip().lower()
    out = []
    for r in rows:
        what, said = _name(r.get("product_id")) or _name(r.get("account_id")) or "—", _text(r.get("name"))
        if want and want not in what.lower() and want not in (said or "").lower():
            continue
        out.append({"date": str(r.get("date") or "")[:10], "category": what, "amount": _money(r.get(amount)), "description": said,
                    "employee": _name(r.get("employee_id")), "status": _text(r.get("state"))})
    result: Dict[str, Any] = {"period": period, "currency": _currency(), "total": _money(sum(x["amount"] for x in out)), "expenses": out}
    if more:
        result["note"] = "Only the latest 500 expenses of the period are here: ask for a shorter period"
    return result


def journal_export(period):
    """Journal entries for a period (debit, credit, amount, description)."""
    return _answer("accounting", "journal_export", _real_journal, period)


def profit_and_loss(period):
    """Profit and loss for a period: revenue, cost of sales, expenses by category, net profit."""
    return _answer("accounting", "profit_and_loss", _real_pnl, period)


def expenses(period, category=None):
    """Expenses recorded for a period, one by one."""
    return _answer("accounting", "expenses", _real_expenses, period, category)


# ------------------------------------------------------------------ bank

def _journals() -> List[Dict[str, Any]]:
    """The Bank and Cash journals, each with the account its money sits on."""
    rows, _ = _rows("account.journal", [["type", "in", ["bank", "cash"]]],
                    _have("account.journal", ["name", "type", "currency_id", "default_account_id", "bank_account_id", "bank_id"]),
                    order="sequence, id", limit=200)
    return [j for j in rows if _id(j.get("default_account_id"))]


def _other_currency(journal: Dict[str, Any], currency: str) -> Optional[str]:
    mine = _name(journal.get("currency_id"))
    return mine if mine and mine != currency else None


def _mask(number: Optional[str]) -> Optional[str]:
    digits = "".join(ch for ch in str(number or "") if ch.isdigit())
    if len(digits) < 8:
        return f"**** {digits[-4:]}" if len(digits) >= 4 else None
    return f"{digits[:4]} {digits[4:8]} **** {digits[-4:]}"


def _real_balances() -> Dict[str, Any]:
    journals, currency = _journals(), _currency()
    posted = [["parent_state", "=", "posted"]]
    ids = sorted({_id(j["default_account_id"]) for j in journals})
    abroad = sorted({_id(j["default_account_id"]) for j in journals if _other_currency(j, currency)})
    own = _grouped("account.move.line", [["account_id", "in", ids]] + posted, "account_id", "balance") if ids else {}
    other = _grouped("account.move.line", [["account_id", "in", abroad]] + posted, "account_id", "amount_currency") if abroad else {}
    accounts = []
    for j in journals:
        acc, foreign = _id(j["default_account_id"]), _other_currency(j, currency)
        accounts.append({"account": _mask(_name(j.get("bank_account_id"))) or str(j.get("name") or acc),
                         "bank": _name(j.get("bank_id")), "currency": foreign or currency,
                         "balance": _money((other if foreign else own).get(acc, 0.0)),
                         "journal": j.get("name"), "kind": j.get("type")})
    return {"as_of": _now(), "accounts": accounts}


def _real_transactions(date_from, date_to, direction) -> Dict[str, Any]:
    d_to = date.fromisoformat(date_to) if date_to else _today()
    d_from = date.fromisoformat(date_from) if date_from else d_to - timedelta(days=7)
    if d_from > d_to:
        raise ValueError("date_from is after date_to")
    if direction not in (None, "", "in", "out"):
        raise ValueError("direction is in or out")
    journals, currency = _journals(), _currency()
    by_account = {_id(j["default_account_id"]): j for j in journals}
    result: Dict[str, Any] = {"date_from": d_from.isoformat(), "date_to": d_to.isoformat(), "transactions": []}
    if not by_account:
        result["note"] = "This Odoo has no Bank or Cash journal"
        return result
    domain = [["account_id", "in", sorted(by_account)], ["parent_state", "=", "posted"]] + _between(d_from, d_to)
    domain += [["debit", ">", 0]] if direction == "in" else [["credit", ">", 0]] if direction == "out" else []
    lines, more = _rows("account.move.line", domain,
                        _have("account.move.line", ["date", "balance", "amount_currency", "account_id", "partner_id", "name", "ref", "move_id"]),
                        order="date desc, id desc")
    for x in lines:
        journal = by_account.get(_id(x.get("account_id")), {})
        foreign = _other_currency(journal, currency)
        value = float((x.get("amount_currency") if foreign else x.get("balance")) or 0)
        if not round(value, 2):
            continue
        result["transactions"].append({"date": str(x.get("date") or "")[:10], "amount": _money(abs(value)), "currency": foreign or currency,
                                       "direction": "in" if value > 0 else "out", "counterparty": _name(x.get("partner_id")),
                                       "purpose": _text(x.get("name"), x.get("ref")) or _name(x.get("move_id")),
                                       "account": journal.get("name")})
    if more:
        result["note"] = f"Only the latest {MAX_LINES} movements are here: ask for a shorter period"
    return result


def balances():
    """Balance of every Bank and Cash journal now."""
    return _answer("bank", "balances", _real_balances)


def transactions(date_from=None, date_to=None, direction=None):
    """Money in and out of the Bank and Cash journals for a date range (default the last 7 days)."""
    return _answer("bank", "transactions", _real_transactions, date_from, date_to, direction)


# ------------------------------------------------------------------ erp (projects)

def _closed_tasks() -> list:
    have = _fields("project.task")
    if "state" in have:                                              # Odoo 17+
        return [["state", "in", list(TASK_CLOSED)]]
    if "is_closed" in have:
        return [["is_closed", "=", True]]
    return [["stage_id.fold", "=", True]]


def _real_projects(stage) -> Dict[str, Any]:
    projects, _ = _rows("project.project", [], _have("project.project", ["name", "partner_id", "date", "stage_id", "last_update_status"]),
                        order="id desc", limit=200)
    ids = [p["id"] for p in projects]
    total = _grouped("project.task", [["project_id", "in", ids]], "project_id", None) if ids else {}
    closed = _grouped("project.task", [["project_id", "in", ids]] + _closed_tasks(), "project_id", None) if ids else {}
    today, want = _today().isoformat(), str(stage or "").strip().lower()
    out = []
    for p in projects:
        n, done = int(total.get(p["id"], 0)), int(closed.get(p["id"], 0))
        progress = round(100 * done / n) if n else None
        status = _text(p.get("last_update_status"))
        named = _name(p.get("stage_id")) or (status if status and status != "to_define" else None) or ("done" if progress == 100 else "open")
        if (want and want not in named.lower()) or (not want and status == "done"):    # no stage asked: the open ones
            continue
        due = str(p["date"])[:10] if p.get("date") else None
        out.append({"id": str(p["id"]), "name": _text(p.get("name")) or str(p["id"]), "stage": named, "customer": _name(p.get("partner_id")),
                    "due": due, "progress_pct": progress, "overdue": (due < today and progress != 100) if due else None})
    return {"objects": out}


def _real_project(id) -> Dict[str, Any]:
    key = str(id or "").strip()
    rows, _ = _rows("project.project", [["id", "=", int(key)]] if key.isdigit() else [["name", "ilike", key]],
                    _have("project.project", ["name", "date", "stage_id", "last_update_status"]), limit=1)
    if not rows:
        return {"error": f"Odoo has no project '{key}'", "unavailable": True}
    p = rows[0]
    tasks, _ = _rows("project.task", [["project_id", "=", p["id"]]],
                     _have("project.task", ["name", "stage_id", "state", "date_deadline", "user_ids", "user_id"]),
                     order="date_deadline asc, id asc", limit=200)
    people = sorted({u for t in tasks for u in (t.get("user_ids") or []) if isinstance(u, int)})
    names = {u["id"]: u.get("name") for u in _rows("res.users", [["id", "in", people]], ["name"], limit=len(people))[0]} if people else {}
    status = _text(p.get("last_update_status"))
    return {"id": str(p["id"]), "name": _text(p.get("name")) or str(p["id"]),
            "stage": _name(p.get("stage_id")) or (status if status and status != "to_define" else None) or "open",
            "due": str(p["date"])[:10] if p.get("date") else None,
            "tasks": [{"name": _text(t.get("name")) or str(t["id"]),
                       "status": _name(t.get("stage_id")) or TASK_STATE.get(str(t.get("state")), "open"),
                       "due": str(t["date_deadline"])[:10] if t.get("date_deadline") else None,
                       "owner": ", ".join(names[u] for u in (t.get("user_ids") or []) if names.get(u)) or _name(t.get("user_id"))}
                      for t in tasks]}


def list_objects(stage=None):
    """Projects (sites, orders) with their stage, deadline and progress; filter by stage."""
    return _answer("erp", "list_objects", _real_projects, stage)


def get_object(id):
    """One project's details: stage, deadline, tasks with their status, and what is late."""
    return _answer("erp", "get_object", _real_project, id)


# ------------------------------------------------------------------ explore

# What an agent may read when the questions above do not reach it (agentco/explore.py): the same external API, only its
# read methods (search_read, read_group, fields_get, search_count; formatted_read_group where read_group is gone, Odoo
# 19+) on the business models below. Never ir.*, res.users, settings, attachments, mail, bank or payment records.
# Never read here, whatever is asked: fields that hold secrets (password, API key, token, TOTP, OAuth, sign-up links:
# an invoice's portal access_token too), an employee's private fields (home address, private phone and e-mail,
# birthday, identity, passport, visa and work-permit numbers, marital status, children, emergency contact, bank
# account, badge, PIN, wage, country-specific ids), and private addresses (res.partner type private, Odoo 16 and
# older). Bank account numbers show only their first and last digits (2020 8000 **** 1234), and cannot be searched.
MODELS = ["account.move", "account.move.line", "account.account", "account.journal", "account.payment",
          "account.bank.statement", "account.bank.statement.line", "account.analytic.account", "account.analytic.line",
          "account.tax", "account.payment.term", "hr.expense", "hr.expense.sheet", "hr.employee", "hr.department",
          "project.project", "project.task", "project.milestone", "res.partner", "res.partner.category", "res.currency",
          "res.currency.rate", "product.product", "product.template", "product.category", "uom.uom", "sale.order",
          "sale.order.line", "purchase.order", "purchase.order.line", "stock.quant", "stock.picking", "stock.move",
          "stock.move.line", "stock.warehouse", "stock.location", "crm.lead", "crm.stage", "crm.team", "pos.order",
          "pos.order.line", "pos.session"]
READS = ("fields_get", "search_read", "read_group", "search_count")
_DOMAIN = ('[[field, operator, value], …]; operators = != > >= < <= in, not in, like, ilike, =like, child_of; '
           '"|" before two terms for or; e.g. [["move_type","=","out_invoice"],["invoice_date",">=","2026-10-01"]]')
EXPLORE = [
    {"id": "fields", "method": "POST", "path": "/{model}/fields_get",
     "about": "the fields of one model: name, type, the model a link points to, the values of a choice, the label",
     "choices": {"model": MODELS}, "params": {"model": "one of the choices", "search": "part of a field's name or label",
                                              "offset": "0, 50 …"}},
    {"id": "search_read", "method": "POST", "path": "/{model}/search_read",
     "about": "records of one model: invoices and bills (account.move), journal items (account.move.line), payments, "
              "expenses, orders, stock, leads, partners …",
     "choices": {"model": MODELS},
     "params": {"model": "one of the choices", "domain": _DOMAIN, "fields": '["name","amount_total"] (default: the stored plain fields)',
                "limit": "≤ 100 (default 20)", "offset": "0, 20 …", "order": "e.g. date desc, id desc"}},
    {"id": "read_group", "method": "POST", "path": "/{model}/read_group",
     "about": "totals grouped by one or more fields: sums and counts per partner, account, month …",
     "choices": {"model": MODELS},
     "params": {"model": "one of the choices", "domain": _DOMAIN, "fields": '["amount_total:sum"] (sum, avg, min, max, count, count_distinct)',
                "groupby": '["partner_id"] or ["invoice_date:month"] (day, week, month, quarter, year)',
                "limit": "≤ 100 (default 50)", "offset": "0, 50 …", "orderby": "e.g. amount_total desc"}},
    {"id": "search_count", "method": "POST", "path": "/{model}/search_count", "about": "how many records match",
     "choices": {"model": MODELS}, "params": {"model": "one of the choices", "domain": _DOMAIN}},
]
EXPLORE_LIMIT = 100
OPERATORS = ("=", "!=", ">", ">=", "<", "<=", "=?", "like", "not like", "ilike", "not ilike", "=like", "=ilike", "in",
             "not in", "child_of", "parent_of")
AGGREGATES = ("sum", "avg", "min", "max", "count", "count_distinct", "bool_and", "bool_or")
PLAIN = ("char", "text", "integer", "float", "monetary", "boolean", "date", "datetime", "selection", "many2one")
FIELD = re.compile(r"^[A-Za-z_]\w{0,80}$")
FIELD_PATH = re.compile(r"^[A-Za-z_]\w{0,80}(?:\.[A-Za-z_]\w{0,80}){0,4}$")
SPEC = re.compile(r"^([A-Za-z_]\w{0,80})(?::(\w+)(?:\(([A-Za-z_]\w{0,80})\))?)?$")      # field, field:sum, alias:sum(field)
GROUP = re.compile(r"^([A-Za-z_]\w{0,80})(?::(day|week|month|quarter|year))?$")
ORDER = re.compile(r"^([A-Za-z_][\w.]{0,120})(?:\s+(?:asc|desc))?(?:\s+nulls\s+(?:first|last))?$", re.I)
SECRET = re.compile(r"password|passwd|api_?key|token|secret|totp|oauth|signup|credential|private_key", re.I)
BANK_NUMBERS = ("acc_number", "sanitized_acc_number", "bank_acc_number", "account_number")   # masked
BANK_LINKS = ("partner_bank_id", "bank_account_id")                                         # their names masked
EMPLOYEE_PRIVATE = ("private_", "emergency_", "spouse_", "visa_", "permit_", "work_permit", "passport", "l10n_", "study_",
                    "distance_home", "km_home", "id_card", "driving_licen")
EMPLOYEE_NAMES = ("birthday", "place_of_birth", "country_of_birth", "identification_id", "ssnid", "sinid", "marital",
                  "children", "gender", "sex", "certificate", "pin", "barcode", "address_home_id", "bank_account_id",
                  "additional_note", "wage", "contract_wage", "hourly_wage", "has_work_permit")


def _private(name: str) -> bool:
    """An employee's private field (by its name, so it holds before Odoo is asked)."""
    return name in EMPLOYEE_NAMES or name.startswith(EMPLOYEE_PRIVATE)


def _hidden(model: str, name: str) -> bool:
    """A field of `model` that is never read here."""
    return bool(SECRET.search(name)) or (model == "hr.employee" and _private(name))


def _unsearchable(model: str, path: str) -> bool:
    """A field (or a path through links) never searched, sorted or added up here: the hidden ones, bank account numbers
    (a search would tell them digit by digit), and anything private behind a link (employee_id.private_email)."""
    first, *rest = path.split(".")
    return (_hidden(model, first) or first in BANK_NUMBERS + BANK_LINKS
            or any(SECRET.search(s) or _private(s) or s in BANK_NUMBERS + BANK_LINKS for s in rest))


def _x_described(model: str) -> Dict[str, Dict[str, Any]]:
    """fields_get of a model, without its hidden fields."""
    if model not in _state["described"]:
        got = _call(model, "fields_get", attributes=["string", "type", "relation", "store", "selection"]) or {}
        _state["described"][model] = {k: v if isinstance(v, dict) else {} for k, v in got.items() if not _hidden(model, k)}
    return _state["described"][model]


def _x_list(value: Any, name: str) -> List[Any]:
    if value in (None, ""):
        return []
    if isinstance(value, str):
        text = value.strip()
        if text.startswith("["):
            try:
                value = json.loads(text)
            except ValueError:
                raise ValueError(f"{name} is not a valid JSON list") from None
        else:
            value = [x.strip() for x in text.split(",") if x.strip()]
    if not isinstance(value, list):
        raise ValueError(f"{name} is a list")
    return value


def _x_int(value: Any, name: str, low: int, high: int) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError):
        raise ValueError(f"{name} is a whole number") from None
    if number < low:
        raise ValueError(f"{name} is at least {low}")
    return min(number, high)


def _x_scalar(value: Any) -> bool:
    return value is None or isinstance(value, (str, int, float, bool))


def _x_domain(model: str, raw: Any) -> list:
    """Odoo's domain, checked: terms [field, operator, value] with plain values and "&", "|", "!" between them."""
    domain = _x_list(raw, "domain") if not isinstance(raw, list) else raw
    if len(domain) > 60:
        raise ValueError("domain: at most 60 terms")
    out: list = []
    for term in domain:
        if term in ("&", "|", "!"):
            out.append(term)
            continue
        if not (isinstance(term, (list, tuple)) and len(term) == 3):
            raise ValueError(f"domain: each term is [field, operator, value] or \"|\", \"&\", \"!\", not {json.dumps(term, default=str)[:80]}")
        field, op, value = term
        if not isinstance(field, str) or not FIELD_PATH.match(field):
            raise ValueError(f"domain: '{str(field)[:80]}' is not a field name")
        if not isinstance(op, str) or op.lower() not in OPERATORS:
            raise ValueError(f"domain: operator '{str(op)[:20]}' is not one of {', '.join(OPERATORS)}")
        if _unsearchable(model, field):
            raise ValueError(f"domain: {field} is private or secret and is not searched here")
        if not (_x_scalar(value) or (isinstance(value, list) and len(value) <= 1000 and all(_x_scalar(v) for v in value))):
            raise ValueError(f"domain: the value of {field} is a text, a number, true/false, null or a list of them")
        out.append([field, op.lower(), value])
    if model == "res.partner" and "type" in _x_described(model):     # private addresses (Odoo 16 and older)
        out = [["type", "!=", "private"]] + out
    return out


def _x_order(model: str, raw: Any) -> Optional[str]:
    if raw in (None, ""):
        return None
    parts = [p.strip() for p in str(raw).split(",") if p.strip()]
    for p in parts:
        m = ORDER.match(p)
        if not m:
            raise ValueError(f"order: '{p[:80]}' is not a field with asc or desc")
        if _unsearchable(model, m.group(1)):
            raise ValueError(f"order: {m.group(1)} is private or secret and is not sorted on here")
    return ", ".join(parts)


def _x_names(model: str, raw: Any) -> List[str]:
    names = [str(x).strip() for x in _x_list(raw, "fields")]
    for n in names:
        if not FIELD.match(n):
            raise ValueError(f"fields: '{n[:80]}' is not a field name")
    hidden = [n for n in names if _hidden(model, n)]
    if hidden:
        raise ValueError(f"fields: {', '.join(hidden)} {'is' if len(hidden) == 1 else 'are'} private or secret and not read here")
    return names


def _x_clean(model: str, rows: Any) -> Any:
    """What Odoo answered, without hidden fields, bank account numbers masked, group domains left out."""
    if not isinstance(rows, list):
        return rows
    out = []
    for row in rows:
        if not isinstance(row, dict):
            out.append(row)
            continue
        clean: Dict[str, Any] = {}
        for k, v in row.items():
            base = str(k).split(":", 1)[0]
            if k in ("__domain", "__context", "__extra_domain") or _hidden(model, base):
                continue
            if base in BANK_NUMBERS and isinstance(v, str) and v:
                v = _mask(v) or "****"
            elif base in BANK_LINKS and isinstance(v, (list, tuple)) and len(v) > 1:
                v = [v[0], _mask(str(v[1])) or "****"]
            clean[k] = v
        out.append(clean)
    return out


def _x_left(params: Dict[str, Any], takes: str) -> None:
    if params:
        raise ValueError(f"unknown parameter {', '.join(sorted(map(str, params)))}: this endpoint takes {takes}")


def _x_fields(model: str, p: Dict[str, Any]) -> Dict[str, Any]:
    want = str(p.pop("search", "") or "").strip().lower()
    offset = _x_int(p.pop("offset", 0), "offset", 0, 10 ** 6)
    _x_left(p, "model, search, offset")
    lines = []
    for name, d in sorted(_x_described(model).items()):
        label = str(d.get("string") or "")
        if want and want not in name.lower() and want not in label.lower():
            continue
        kind = str(d.get("type") or "?") + (f" → {d['relation']}" if d.get("relation") else "")
        choices = [str(c[0]) for c in d.get("selection") or [] if isinstance(c, (list, tuple)) and c]
        kind += f" [{'|'.join(choices[:10])}{'|…' if len(choices) > 10 else ''}]" if choices else ""
        lines.append(f"{name}: {kind}{' (computed)' if d.get('store') is False else ''}{f' — {label}' if label else ''}")
    from agentco.explore import MAX_ITEMS
    page = lines[offset:offset + MAX_ITEMS]
    out: Dict[str, Any] = {"model": model, "fields": page, "total": len(lines)}
    if offset + len(page) < len(lines):
        out["next"] = f"offset {offset + len(page)}, or search for a part of a name"
    return out


def _x_search_read(model: str, p: Dict[str, Any]) -> Dict[str, Any]:
    names = _x_names(model, p.pop("fields", None))
    limit = _x_int(p.pop("limit", 20), "limit", 1, EXPLORE_LIMIT)
    offset = _x_int(p.pop("offset", 0), "offset", 0, 10 ** 9)
    order = _x_order(model, p.pop("order", None))
    raw = p.pop("domain", None)
    _x_left(p, "model, domain, fields, limit, offset, order")
    domain = _x_domain(model, raw)
    fields = names or [k for k, d in _x_described(model).items() if d.get("type") in PLAIN and d.get("store") is not False]
    rows = _call(model, "search_read", domain=domain, fields=fields, limit=limit, offset=offset,
                 **({"order": order} if order else {})) or []
    return {"model": model, "records": _x_clean(model, rows), "returned": len(rows), "limit": limit, "offset": offset}


def _x_read_group(model: str, p: Dict[str, Any]) -> Dict[str, Any]:
    raw = p.pop("domain", None)
    specs = [str(x).strip() for x in _x_list(p.pop("fields", None), "fields")]
    totals = []
    for s in specs:
        m = SPEC.match(s)
        if not m or (m.group(2) and m.group(2) not in AGGREGATES) or (m.group(3) and not m.group(2)):
            raise ValueError(f"fields: '{s[:80]}' is not field, field:sum or name:sum(field) ({', '.join(AGGREGATES)})")
        field = m.group(3) or m.group(1)
        if _unsearchable(model, field):
            raise ValueError(f"fields: {field} is private or secret and is not added up here")
        totals.append(f"{field}:{m.group(2) or 'sum'}")
    groupby = [str(x).strip() for x in _x_list(p.pop("groupby", None), "groupby")]
    if not 1 <= len(groupby) <= 3:
        raise ValueError('groupby: one to three fields, e.g. ["partner_id"] or ["invoice_date:month"]')
    for g in groupby:
        m = GROUP.match(g)
        if not m:
            raise ValueError(f"groupby: '{g[:80]}' is not field or field:month (day, week, month, quarter, year)")
        if _hidden(model, m.group(1)):
            raise ValueError(f"groupby: {m.group(1)} is private or secret and is not grouped on here")
    limit = _x_int(p.pop("limit", 50), "limit", 1, EXPLORE_LIMIT)
    offset = _x_int(p.pop("offset", 0), "offset", 0, 10 ** 9)
    order = _x_order(model, p.pop("orderby", None) if "orderby" in p else p.pop("order", None))
    _x_left(p, "model, domain, fields, groupby, limit, offset, orderby")
    domain = _x_domain(model, raw)
    try:
        groups = _call(model, "read_group", domain=domain, fields=specs, groupby=groupby, offset=offset, limit=limit,
                       lazy=False, **({"orderby": order} if order else {}))
    except OdooError as exc:                       # Odoo 19+ may have dropped read_group: its successor, also a read
        if exc.kind != "error" or _state["protocol"] != "json2":
            raise
        groups = _call(model, "formatted_read_group", domain=domain, groupby=groupby, aggregates=totals + ["__count"],
                       offset=offset, limit=limit, **({"order": order} if order else {}))
    groups = groups or []
    return {"model": model, "groups": _x_clean(model, groups), "returned": len(groups)}


def _x_search_count(model: str, p: Dict[str, Any]) -> Dict[str, Any]:
    raw = p.pop("domain", None)
    _x_left(p, "model, domain")
    domain = _x_domain(model, raw)
    return {"model": model, "count": _call(model, "search_count", domain=domain)}


def _explore_fetch(method: str, path: str, params: Dict[str, Any]) -> Any:
    """One explore call as Odoo's own: only a read method, only a business model, only checked arguments."""
    model, _, call = str(path).strip("/").partition("/")
    if method != "POST" or model not in MODELS or call not in READS:
        raise ValueError(f"Odoo is only read here: {', '.join(READS)} on its business models")
    p = dict(params or {})
    with _lock:
        return {"fields_get": _x_fields, "search_read": _x_search_read, "read_group": _x_read_group,
                "search_count": _x_search_count}[call](model, p)


def explore(endpoint=None, params=None):
    """Read what the questions above do not give, from EXPLORE only (agentco/explore.py)."""
    from agentco import explore as ex
    if MODE != "mock" and _missing():
        return _missing()
    try:
        return ex.run("Odoo", EXPLORE, _explore_fetch, endpoint, params, MODE)
    except OdooError as exc:
        if exc.kind == "access":
            user = f"the Odoo user {_env('ODOO_LOGIN')}" if _env("ODOO_LOGIN") else "the Odoo user of this API key"
            return {"needs_access": f"{user} may not read this ({exc}): give it read rights to that app"}
        if exc.kind == "missing":
            return {"error": f"This Odoo does not have that ({exc}): its app is not installed", "unavailable": True}
        return {"error": str(exc)}
    except ValueError as exc:
        return {"error": _scrub(str(exc))}
    except (KeyError, TypeError, IndexError, AttributeError) as exc:      # an answer shaped unlike every Odoo we know
        return {"error": _scrub(f"Odoo answered in a shape this connector does not know ({type(exc).__name__}: {exc})")[:300]}


TOOLS = {"journal_export": journal_export, "profit_and_loss": profit_and_loss, "expenses": expenses,
         "balances": balances, "transactions": transactions, "list_objects": list_objects, "get_object": get_object,
         "explore": explore}
