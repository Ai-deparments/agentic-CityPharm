"""Dahua: answers the cctv, attendance contracts (marketplace/capabilities). Made by `agentco make connector`.

DAHUA_MODE=mock   the contracts' demo answers, so departments work before the real system is connected.
DAHUA_MODE=real   the real API with DAHUA_TOKEN. Fill in every _real_* function from the vendor's API docs (map its fields
                  to the contract's answer), set modes: [mock, real] in connector.yaml, then run
                  ./bin/agentco check dahua --real with a real key. Nothing is stored.
"""

from __future__ import annotations

import os
import time
from typing import Any, Dict, Optional

from agentco import contracts

MODE = os.environ.get("DAHUA_MODE", "mock")
BASE = os.environ.get("DAHUA_URL", "https://dahua.example")
AUTH = "bearer"          # bearer: Authorization: Bearer <key> · header: X-Api-Key: <key> · query: ?token=<key>


class ApiError(RuntimeError):
    pass


def _missing() -> Optional[Dict[str, Any]]:
    if os.environ.get("DAHUA_TOKEN"):
        return None
    return {"error": "Dahua is not connected yet: DAHUA_TOKEN is missing in .env", "needs": ["DAHUA_TOKEN"]}


def _call(method: str, path: str, params: Optional[Dict[str, Any]] = None, body: Any = None) -> Any:
    """One API call with the company's key: a growing pause and retry when the system answers 429, and errors that
    never carry the key."""
    import httpx
    token = os.environ.get("DAHUA_TOKEN", "")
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
            raise ApiError(f"Dahua did not answer ({type(exc).__name__})") from None
        if r.status_code != 429 or attempt == 3:
            break
        time.sleep(2 ** attempt)
    if r.status_code >= 400:
        said = r.text[:200]
        raise ApiError(f"Dahua answered {r.status_code}: {said.replace(token, '***') if token else said}")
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
        return {"error": f"Dahua: {tool} is not built for the real system yet"}


def _preview(capability: str, tool: str, args: Dict[str, Any]) -> Dict[str, Any]:
    """What a change would do, for the person who approves it. Refuse here what must never be asked for (over a limit,
    a missing field) once the real calls are built: a refusal never reaches an approver."""
    if MODE != "mock" and _missing():
        return _missing()
    said = ", ".join(f"{k}: {v}" for k, v in args.items() if v not in (None, "", []))
    return {"ok": True, "preview": f"Dahua — {tool} ({said})" + (" [demo]" if MODE == "mock" else "")}


def _real_camera_status(branch=None):
    # TODO from the Dahua API docs: call it with _call("GET", "/…") and map the fields to the contract's answer, e.g.
    # {"cameras": [{"id": "demo-cam-1", "name": "Kassa zali", "branch": "Chilonzor", "online": true, "last_seen": "2026-10-01T09:00:00+05:00"}, {"id": "demo-cam-2", "name": "Ombor", "branch": "Chilonzor", "online": false, "last_seen": "2026-09-30
    raise NotImplementedError


def camera_status(branch=None):
    """Every camera: online or offline, and when it was last seen."""
    return _answer("cctv", "camera_status", _real_camera_status, branch)


def _real_attendance_day(date=None, branch=None):
    # TODO from the Dahua API docs: call it with _call("GET", "/…") and map the fields to the contract's answer, e.g.
    # {"date": "2026-10-01", "people": [{"employee": "Demo Xodim 1", "branch": "Chilonzor", "check_in": "08:52", "check_out": null, "status": "present", "late_minutes": 0}, {"employee": "Demo Xodim 2", "branch": "Chilonzor", "check_in": "09:24", 
    raise NotImplementedError


def attendance_day(date=None, branch=None):
    """Attendance for one day (default today): each employee's arrival, departure and status (present, late, absent, off)."""
    return _answer("attendance", "attendance_day", _real_attendance_day, date, branch)


TOOLS = {"camera_status": camera_status, "attendance_day": attendance_day}
