"""Attendance: answers the attendance contract (marketplace/capabilities). Made by `agentco make connector`.

ATTENDANCE_MODE=mock   the contracts' demo answers, so departments work before the real system is connected.
ATTENDANCE_MODE=real   the real API with ATTENDANCE_TOKEN. Fill in every _real_* function from the vendor's API docs (map its fields
                  to the contract's answer), set modes: [mock, real] in connector.yaml, then run
                  ./bin/agentco check attendance --real with a real key. Nothing is stored.
"""

from __future__ import annotations

import os
import time
from typing import Any, Dict, Optional

from agentco import contracts

MODE = os.environ.get("ATTENDANCE_MODE", "mock")
BASE = os.environ.get("ATTENDANCE_URL", "https://api.example.com")
AUTH = "bearer"          # bearer: Authorization: Bearer <key> · header: X-Api-Key: <key> · query: ?token=<key>


class ApiError(RuntimeError):
    pass


def _missing() -> Optional[Dict[str, Any]]:
    if os.environ.get("ATTENDANCE_TOKEN"):
        return None
    return {"error": "Attendance devices is not connected yet: ATTENDANCE_TOKEN is missing in .env", "needs": ["ATTENDANCE_TOKEN"]}


def _call(method: str, path: str, params: Optional[Dict[str, Any]] = None, body: Any = None) -> Any:
    """One API call with the company's key: a growing pause and retry when the system answers 429, and errors that
    never carry the key."""
    import httpx
    token = os.environ.get("ATTENDANCE_TOKEN", "")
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
            raise ApiError(f"Attendance did not answer ({type(exc).__name__})") from None
        if r.status_code != 429 or attempt == 3:
            break
        time.sleep(2 ** attempt)
    if r.status_code >= 400:
        said = r.text[:200]
        raise ApiError(f"Attendance answered {r.status_code}: {said.replace(token, '***') if token else said}")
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
        return {"error": f"Attendance devices: {tool} is not built for the real system yet"}


def _real_attendance_day(date=None, branch=None):
    # TODO from the Attendance API docs: call it with _call("GET", "/…") and map the fields to the contract's answer, e.g.
    # {"date": "2026-10-01", "people": [{"employee": "Demo Xodim 1", "branch": "Chilonzor", "check_in": "08:52", "check_out": null, "status": "present", "late_minutes": 0}, {"employee": "Demo Xodim 2", "branch": "Chilonzor", "check_in": "09:24", 
    raise NotImplementedError


def attendance_day(date=None, branch=None):
    """Attendance for one day (default today): each employee's arrival, departure and status (present, late, absent, off)."""
    return _answer("attendance", "attendance_day", _real_attendance_day, date, branch)


def _real_attendance_period(date_from=None, date_to=None, branch=None, employee=None):
    raise NotImplementedError


def attendance_period(date_from=None, date_to=None, branch=None, employee=None):
    """Attendance over a period: per employee the days worked, late, absent and off, and the hours (optional question)."""
    return _answer("attendance", "attendance_period", _real_attendance_period, date_from, date_to, branch, employee)


def _real_work_schedules(employee=None, branch=None):
    raise NotImplementedError


def work_schedules(employee=None, branch=None):
    """Each employee's work schedule (optional question)."""
    return _answer("attendance", "work_schedules", _real_work_schedules, employee, branch)


TOOLS = {"attendance_day": attendance_day, "attendance_period": attendance_period, "work_schedules": work_schedules}
