"""Cctv: answers the cctv contract (marketplace/capabilities). Made by `agentco make connector`.

CCTV_MODE=mock   the contracts' demo answers, so departments work before the real system is connected.
CCTV_MODE=real   the real API with CCTV_TOKEN. Fill in every _real_* function from the vendor's API docs (map its fields
                  to the contract's answer), set modes: [mock, real] in connector.yaml, then run
                  ./bin/agentco check cctv --real with a real key. Nothing is stored.
"""

from __future__ import annotations

import os
import time
from typing import Any, Dict, Optional

from agentco import contracts

MODE = os.environ.get("CCTV_MODE", "mock")
BASE = os.environ.get("CCTV_URL", "https://api.example.com")
AUTH = "bearer"          # bearer: Authorization: Bearer <key> · header: X-Api-Key: <key> · query: ?token=<key>


class ApiError(RuntimeError):
    pass


def _missing() -> Optional[Dict[str, Any]]:
    if os.environ.get("CCTV_TOKEN"):
        return None
    return {"error": "CCTV / NVR is not connected yet: CCTV_TOKEN is missing in .env", "needs": ["CCTV_TOKEN"]}


def _call(method: str, path: str, params: Optional[Dict[str, Any]] = None, body: Any = None) -> Any:
    """One API call with the company's key: a growing pause and retry when the system answers 429, and errors that
    never carry the key."""
    import httpx
    token = os.environ.get("CCTV_TOKEN", "")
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
            raise ApiError(f"Cctv did not answer ({type(exc).__name__})") from None
        if r.status_code != 429 or attempt == 3:
            break
        time.sleep(2 ** attempt)
    if r.status_code >= 400:
        said = r.text[:200]
        raise ApiError(f"Cctv answered {r.status_code}: {said.replace(token, '***') if token else said}")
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
        return {"error": f"CCTV / NVR: {tool} is not built for the real system yet"}


def _real_camera_status(branch=None):
    # TODO from the Cctv API docs: call it with _call("GET", "/…") and map the fields to the contract's answer, e.g.
    # {"cameras": [{"id": "demo-cam-1", "name": "Kassa zali", "branch": "Chilonzor", "online": true, "last_seen": "2026-10-01T09:00:00+05:00"}, {"id": "demo-cam-2", "name": "Ombor", "branch": "Chilonzor", "online": false, "last_seen": "2026-09-30
    raise NotImplementedError


def camera_status(branch=None):
    """Every camera: online or offline, and when it was last seen."""
    return _answer("cctv", "camera_status", _real_camera_status, branch)


TOOLS = {"camera_status": camera_status}
