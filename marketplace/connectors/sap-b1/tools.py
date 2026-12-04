"""Sap B1: answers the accounting contract (marketplace/capabilities). Made by `agentco make connector`.

SAP_B1_MODE=mock   the contracts' demo answers, so departments work before the real system is connected.
SAP_B1_MODE=real   the real API with SAPB1_PASSWORD. Fill in every _real_* function from the vendor's API docs (map its fields
                  to the contract's answer), set modes: [mock, real] in connector.yaml, then run
                  ./bin/agentco check sap-b1 --real with a real key. Nothing is stored.
"""

from __future__ import annotations

import os
import time
from typing import Any, Dict, Optional

from agentco import contracts

MODE = os.environ.get("SAP_B1_MODE", "mock")
BASE = os.environ.get("SAP_B1_URL", "https://sap-server:50000/b1s/v2")
AUTH = "header"          # bearer: Authorization: Bearer <key> · header: X-Api-Key: <key> · query: ?token=<key>


class ApiError(RuntimeError):
    pass


def _missing() -> Optional[Dict[str, Any]]:
    if os.environ.get("SAPB1_PASSWORD"):
        return None
    return {"error": "Sap B1 is not connected yet: SAPB1_PASSWORD is missing in .env", "needs": ["SAPB1_PASSWORD"]}


def _call(method: str, path: str, params: Optional[Dict[str, Any]] = None, body: Any = None) -> Any:
    """One API call with the company's key: a growing pause and retry when the system answers 429, and errors that
    never carry the key."""
    import httpx
    token = os.environ.get("SAPB1_PASSWORD", "")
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
            raise ApiError(f"Sap B1 did not answer ({type(exc).__name__})") from None
        if r.status_code != 429 or attempt == 3:
            break
        time.sleep(2 ** attempt)
    if r.status_code >= 400:
        said = r.text[:200]
        raise ApiError(f"Sap B1 answered {r.status_code}: {said.replace(token, '***') if token else said}")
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
        return {"error": f"Sap B1: {tool} is not built for the real system yet"}


def _preview(capability: str, tool: str, args: Dict[str, Any]) -> Dict[str, Any]:
    """What a change would do, for the person who approves it. Refuse here what must never be asked for (over a limit,
    a missing field) once the real calls are built: a refusal never reaches an approver."""
    if MODE != "mock" and _missing():
        return _missing()
    said = ", ".join(f"{k}: {v}" for k, v in args.items() if v not in (None, "", []))
    return {"ok": True, "preview": f"Sap B1 — {tool} ({said})" + (" [demo]" if MODE == "mock" else "")}


def _real_journal_export(period):
    # TODO from the Sap B1 API docs: call it with _call("GET", "/…") and map the fields to the contract's answer, e.g.
    # {"period": "2026-09", "entries": [{"date": "2026-09-30", "debit": "9410", "credit": "2910", "amount": 18600000, "currency": "UZS", "description": "Un sotib olindi, hisob-faktura 118"}, {"date": "2026-09-30", "debit": "5110", "credit": "4010
    raise NotImplementedError


def journal_export(period):
    """Journal entries for a period (debit, credit, amount, description)."""
    return _answer("accounting", "journal_export", _real_journal_export, period)


TOOLS = {"journal_export": journal_export}
