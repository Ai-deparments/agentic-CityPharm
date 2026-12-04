"""Custom ERP: answers the erp contract (marketplace/capabilities). Made by `agentco make connector`.

Custom ERP_MODE=mock   the contracts' demo answers, so departments work before the real system is connected.
Custom ERP_MODE=real   the real API with ERP_TOKEN. Fill in every _real_* function from the vendor's API docs (map its fields
                  to the contract's answer), set modes: [mock, real] in connector.yaml, then run
                  ./bin/agentco check custom-erp --real with a real key. Nothing is stored.
"""

from __future__ import annotations

import os
import time
from typing import Any, Dict, Optional

from agentco import contracts

MODE = os.environ.get("Custom ERP_MODE", "mock")
BASE = os.environ.get("Custom ERP_URL", "https://api.example.com")
AUTH = "bearer"          # bearer: Authorization: Bearer <key> · header: X-Api-Key: <key> · query: ?token=<key>


class ApiError(RuntimeError):
    pass


def _missing() -> Optional[Dict[str, Any]]:
    if os.environ.get("ERP_TOKEN"):
        return None
    return {"error": "Custom ERP is not connected yet: ERP_TOKEN is missing in .env", "needs": ["ERP_TOKEN"]}


def _call(method: str, path: str, params: Optional[Dict[str, Any]] = None, body: Any = None) -> Any:
    """One API call with the company's key: a growing pause and retry when the system answers 429, and errors that
    never carry the key."""
    import httpx
    token = os.environ.get("ERP_TOKEN", "")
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
            raise ApiError(f"Custom ERP did not answer ({type(exc).__name__})") from None
        if r.status_code != 429 or attempt == 3:
            break
        time.sleep(2 ** attempt)
    if r.status_code >= 400:
        said = r.text[:200]
        raise ApiError(f"Custom ERP answered {r.status_code}: {said.replace(token, '***') if token else said}")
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
        return {"error": f"Custom ERP: {tool} is not built for the real system yet"}


def _real_list_objects(stage=None):
    # TODO from the Custom ERP API docs: call it with _call("GET", "/…") and map the fields to the contract's answer, e.g.
    # {"objects": [{"id": "demo-obj-7", "name": "Quyosh stansiyasi 50 kVt — Demo Zavod", "stage": "installation", "customer": "Demo Zavod", "due": "2026-10-20", "progress_pct": 62, "overdue": false}, {"id": "demo-obj-9", "name": "Ombor tomi 30 kV
    raise NotImplementedError


def list_objects(stage=None):
    """Projects (sites, orders) with their stage, deadline and progress; filter by stage."""
    return _answer("erp", "list_objects", _real_list_objects, stage)


def _real_get_object(id):
    # TODO from the Custom ERP API docs: call it with _call("GET", "/…") and map the fields to the contract's answer, e.g.
    # {"id": "demo-obj-7", "name": "Quyosh stansiyasi 50 kVt — Demo Zavod", "stage": "installation", "due": "2026-10-20", "tasks": [{"name": "Panellarni o'rnatish", "status": "in_progress", "due": "2026-10-10", "owner": "Montaj brigadasi 2"}, {"n
    raise NotImplementedError


def get_object(id):
    """One project's details: stage, deadline, tasks with their status, and what is late."""
    return _answer("erp", "get_object", _real_get_object, id)


TOOLS = {"list_objects": list_objects, "get_object": get_object}
