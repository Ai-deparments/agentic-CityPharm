"""Bitrix24: answers the crm contract (marketplace/capabilities). Made by `agentco make connector`.

BITRIX24_MODE=mock   the contracts' demo answers, so departments work before the real system is connected.
BITRIX24_MODE=real   the real API with BITRIX24_WEBHOOK_URL. Fill in every _real_* function from the vendor's API docs (map its fields
                  to the contract's answer), set modes: [mock, real] in connector.yaml, then run
                  ./bin/agentco check bitrix24 --real with a real key. Nothing is stored.
"""

from __future__ import annotations

import os
import time
from typing import Any, Dict, Optional

from agentco import contracts

MODE = os.environ.get("BITRIX24_MODE", "mock")
BASE = os.environ.get("BITRIX24_URL", "https://api.example.com")
AUTH = "bearer"          # bearer: Authorization: Bearer <key> · header: X-Api-Key: <key> · query: ?token=<key>


class ApiError(RuntimeError):
    pass


def _missing() -> Optional[Dict[str, Any]]:
    if os.environ.get("BITRIX24_WEBHOOK_URL"):
        return None
    return {"error": "Bitrix24 CRM is not connected yet: BITRIX24_WEBHOOK_URL is missing in .env", "needs": ["BITRIX24_WEBHOOK_URL"]}


def _call(method: str, path: str, params: Optional[Dict[str, Any]] = None, body: Any = None) -> Any:
    """One API call with the company's key: a growing pause and retry when the system answers 429, and errors that
    never carry the key."""
    import httpx
    token = os.environ.get("BITRIX24_WEBHOOK_URL", "")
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
            raise ApiError(f"Bitrix24 did not answer ({type(exc).__name__})") from None
        if r.status_code != 429 or attempt == 3:
            break
        time.sleep(2 ** attempt)
    if r.status_code >= 400:
        said = r.text[:200]
        raise ApiError(f"Bitrix24 answered {r.status_code}: {said.replace(token, '***') if token else said}")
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
        return {"error": f"Bitrix24 CRM: {tool} is not built for the real system yet"}


def _real_list_contacts(query=None, limit=None):
    # TODO from the Bitrix24 API docs: call it with _call("GET", "/…") and map the fields to the contract's answer, e.g.
    # {"total": 2, "contacts": [{"id": "demo-cust-1", "name": "Demo Mijoz 1", "phone": "+998 90 *** ** 12", "segment": "vip", "last_purchase": "2026-09-27", "total_spent": 4820000}, {"id": "demo-cust-2", "name": "Demo Mijoz 2", "phone": "+998 93 
    raise NotImplementedError


def list_contacts(query=None, limit=None):
    """Customers matching a name or a segment, with their last purchase and total spent; phones masked."""
    return _answer("crm", "list_contacts", _real_list_contacts, query, limit)


TOOLS = {"list_contacts": list_contacts}
