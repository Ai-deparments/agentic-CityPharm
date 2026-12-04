"""Bank Statements: answers the bank contract (marketplace/capabilities). Made by `agentco make connector`.

BANK_STATEMENTS_MODE=mock   the contracts' demo answers, so departments work before the real system is connected.
BANK_STATEMENTS_MODE=real   the real API with BANK_STATEMENTS_TOKEN. Fill in every _real_* function from the vendor's API docs (map its fields
                  to the contract's answer), set modes: [mock, real] in connector.yaml, then run
                  ./bin/agentco check bank-statements --real with a real key. Nothing is stored.
"""

from __future__ import annotations

import os
import time
from typing import Any, Dict, Optional

from agentco import contracts

MODE = os.environ.get("BANK_STATEMENTS_MODE", "mock")
BASE = os.environ.get("BANK_STATEMENTS_URL", "https://api.example.com")
AUTH = "bearer"          # bearer: Authorization: Bearer <key> · header: X-Api-Key: <key> · query: ?token=<key>


class ApiError(RuntimeError):
    pass


def _missing() -> Optional[Dict[str, Any]]:
    if os.environ.get("BANK_STATEMENTS_TOKEN"):
        return None
    return {"error": "Bank statements (files → API later) is not connected yet: BANK_STATEMENTS_TOKEN is missing in .env", "needs": ["BANK_STATEMENTS_TOKEN"]}


def _call(method: str, path: str, params: Optional[Dict[str, Any]] = None, body: Any = None) -> Any:
    """One API call with the company's key: a growing pause and retry when the system answers 429, and errors that
    never carry the key."""
    import httpx
    token = os.environ.get("BANK_STATEMENTS_TOKEN", "")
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
            raise ApiError(f"Bank Statements did not answer ({type(exc).__name__})") from None
        if r.status_code != 429 or attempt == 3:
            break
        time.sleep(2 ** attempt)
    if r.status_code >= 400:
        said = r.text[:200]
        raise ApiError(f"Bank Statements answered {r.status_code}: {said.replace(token, '***') if token else said}")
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
        return {"error": f"Bank statements (files → API later): {tool} is not built for the real system yet"}


def _real_balances():
    # TODO from the Bank Statements API docs: call it with _call("GET", "/…") and map the fields to the contract's answer, e.g.
    # {"as_of": "2026-10-01T09:00:00+05:00", "accounts": [{"account": "2020 8000 **** 4411", "bank": "Demo Bank", "currency": "UZS", "balance": 186400000}, {"account": "2020 8400 **** 0917", "bank": "Demo Bank", "currency": "USD", "balance": 1285
    raise NotImplementedError


def balances():
    """Balance of every company account now (bank, account, currency)."""
    return _answer("bank", "balances", _real_balances)


def _real_transactions(date_from=None, date_to=None, direction=None):
    # TODO from the Bank Statements API docs: call it with _call("GET", "/…") and map the fields to the contract's answer, e.g.
    # {"date_from": "2026-09-24", "date_to": "2026-10-01", "transactions": [{"date": "2026-09-30", "amount": 41200000, "currency": "UZS", "direction": "in", "counterparty": "Payme (kartadan tushum)", "purpose": "Savdo tushumi 29.09"}, {"date": "2
    raise NotImplementedError


def transactions(date_from=None, date_to=None, direction=None):
    """Money in and out for a date range (default the last 7 days): date, amount, direction, counterparty, purpose."""
    return _answer("bank", "transactions", _real_transactions, date_from, date_to, direction)


TOOLS = {"balances": balances, "transactions": transactions}
