"""Regos: answers the pos, stock contracts (marketplace/capabilities). Made by `agentco make connector`.

REGOS_MODE=mock   the contracts' demo answers, so departments work before the real system is connected.
REGOS_MODE=real   the real API with REGOS_INTEGRATION_KEY. Fill in every _real_* function from the vendor's API docs (map its fields
                  to the contract's answer), set modes: [mock, real] in connector.yaml, then run
                  ./bin/agentco check regos --real with a real key. Nothing is stored.
"""

from __future__ import annotations

import os
import time
from typing import Any, Dict, Optional

from agentco import contracts

MODE = os.environ.get("REGOS_MODE", "mock")
BASE = os.environ.get("REGOS_URL", "https://integration.regos.uz/gateway/out")
AUTH = "header"          # bearer: Authorization: Bearer <key> · header: X-Api-Key: <key> · query: ?token=<key>


class ApiError(RuntimeError):
    pass


def _missing() -> Optional[Dict[str, Any]]:
    if os.environ.get("REGOS_INTEGRATION_KEY"):
        return None
    return {"error": "Regos is not connected yet: REGOS_INTEGRATION_KEY is missing in .env", "needs": ["REGOS_INTEGRATION_KEY"]}


def _call(method: str, path: str, params: Optional[Dict[str, Any]] = None, body: Any = None) -> Any:
    """One API call with the company's key: a growing pause and retry when the system answers 429, and errors that
    never carry the key."""
    import httpx
    token = os.environ.get("REGOS_INTEGRATION_KEY", "")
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
            raise ApiError(f"Regos did not answer ({type(exc).__name__})") from None
        if r.status_code != 429 or attempt == 3:
            break
        time.sleep(2 ** attempt)
    if r.status_code >= 400:
        said = r.text[:200]
        raise ApiError(f"Regos answered {r.status_code}: {said.replace(token, '***') if token else said}")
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
        return {"error": f"Regos: {tool} is not built for the real system yet"}


def _preview(capability: str, tool: str, args: Dict[str, Any]) -> Dict[str, Any]:
    """What a change would do, for the person who approves it. Refuse here what must never be asked for (over a limit,
    a missing field) once the real calls are built: a refusal never reaches an approver."""
    if MODE != "mock" and _missing():
        return _missing()
    said = ", ".join(f"{k}: {v}" for k, v in args.items() if v not in (None, "", []))
    return {"ok": True, "preview": f"Regos — {tool} ({said})" + (" [demo]" if MODE == "mock" else "")}


def _real_list_branches():
    # TODO from the Regos API docs: call it with _call("GET", "/…") and map the fields to the contract's answer, e.g.
    # {"branches": [{"id": "demo-1", "name": "Chilonzor", "address": "Chilonzor 9"}, {"id": "demo-2", "name": "Yunusobod", "address": "Amir Temur 108"}]}
    raise NotImplementedError


def list_branches():
    """List the branches (shops, restaurants, warehouses that sell)"""
    return _answer("pos", "list_branches", _real_list_branches)


def _real_sales_summary(date_from=None, date_to=None, branch_id=None):
    # TODO from the Regos API docs: call it with _call("GET", "/…") and map the fields to the contract's answer, e.g.
    # {"date_from": "2026-10-01", "date_to": "2026-10-01", "branches": [{"branch_id": "demo-1", "branch": "Chilonzor", "revenue": {"UZS": 18450000}, "units": 214, "receipts": 131, "returns": 2, "average_receipt": 140840, "gross_profit": 5210000, 
    raise NotImplementedError


def sales_summary(date_from=None, date_to=None, branch_id=None):
    """Sales per branch for a date range (default today) — revenue by currency, units, receipts, returns and top products where the system has them"""
    return _answer("pos", "sales_summary", _real_sales_summary, date_from, date_to, branch_id)


def _real_product_search(query):
    # TODO from the Regos API docs: call it with _call("GET", "/…") and map the fields to the contract's answer, e.g.
    # {"products": [{"id": "demo-p1", "name": "Lavash klassik", "sku": "LV-001", "price": 32000, "currency": "UZS", "stock": null}, {"id": "demo-p2", "name": "Lavash sirli", "sku": "LV-002", "price": 36000, "currency": "UZS", "stock": null}]}
    raise NotImplementedError


def product_search(query):
    """Find products by name, SKU, barcode or brand, with price and stock where the system has them"""
    return _answer("pos", "product_search", _real_product_search, query)


def _real_stock_levels(branch_id=None, query=None):
    # TODO from the Regos API docs: call it with _call("GET", "/…") and map the fields to the contract's answer, e.g.
    # {"as_of": "2026-10-01T09:00:00+05:00", "rows": [{"branch_id": "demo-1", "product_id": "demo-p1", "product": "Lavash klassik (xamir)", "sellable": 120, "reserved": 0, "in_transit": 40}, {"branch_id": "demo-2", "product_id": "demo-p1", "produ
    raise NotImplementedError


def stock_levels(branch_id=None, query=None):
    """Stock per product and branch; null means the system does not report that number (unknown, not zero)"""
    return _answer("stock", "stock_levels", _real_stock_levels, branch_id, query)


def _real_slow_movers(days=None, branch_id=None, min_on_hand=None, max_sold=None):
    # TODO from the Regos API docs: call it with _call("GET", "/…") and map the fields to the contract's answer, e.g.
    # {"days": 60, "slow_movers": [{"branch_id": "demo-1", "product": "Sous achchiq (1 l)", "on_hand": 46, "sold": 3, "days_of_stock": 920}, {"branch_id": "demo-2", "product": "Salfetka (qadoq)", "on_hand": 30, "sold": 0, "days_of_stock": null}]}
    raise NotImplementedError


def slow_movers(days=None, branch_id=None, min_on_hand=None, max_sold=None):
    """Products with stock but few sales in the last N days (default 60), with days of stock left; only those with at least min_on_hand on hand and at most max_sold sold (max_sold 0 = nothing sold)"""
    return _answer("stock", "slow_movers", _real_slow_movers, days, branch_id, min_on_hand, max_sold)


def _real_purchase_documents(status=None):
    # TODO from the Regos API docs: call it with _call("GET", "/…") and map the fields to the contract's answer, e.g.
    # {"documents": [{"id": "demo-po-17", "type": "purchase", "status": "partially_received", "created": "2026-09-26", "supplier": "Demo Un Savdo", "branch_id": "demo-1", "ordered": 60, "received": 40, "lines": [{"product": "Un (50 kg)", "ordered
    raise NotImplementedError


def purchase_documents(status=None):
    """Orders to suppliers and transfers between branches, with what was ordered and what arrived"""
    return _answer("stock", "purchase_documents", _real_purchase_documents, status)


TOOLS = {"list_branches": list_branches, "sales_summary": sales_summary, "product_search": product_search, "stock_levels": stock_levels, "slow_movers": slow_movers, "purchase_documents": purchase_documents}
