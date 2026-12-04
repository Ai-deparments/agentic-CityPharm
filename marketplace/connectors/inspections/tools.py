"""Inspections: answers the inspection contract (marketplace/capabilities). Made by `agentco make connector`.

INSPECTIONS_MODE=mock   the contracts' demo answers, so departments work before the real system is connected.
INSPECTIONS_MODE=real   the real API with INSPECTIONS_TOKEN. Fill in every _real_* function from the vendor's API docs (map its fields
                  to the contract's answer), set modes: [mock, real] in connector.yaml, then run
                  ./bin/agentco check inspections --real with a real key. Nothing is stored.
"""

from __future__ import annotations

import os
import time
from typing import Any, Dict, Optional

from agentco import contracts

MODE = os.environ.get("INSPECTIONS_MODE", "mock")
BASE = os.environ.get("INSPECTIONS_URL", "https://api.example.com")
AUTH = "bearer"          # bearer: Authorization: Bearer <key> · header: X-Api-Key: <key> · query: ?token=<key>


class ApiError(RuntimeError):
    pass


def _missing() -> Optional[Dict[str, Any]]:
    if os.environ.get("INSPECTIONS_TOKEN"):
        return None
    return {"error": "Inspections engine (checklists, defects, acts) is not connected yet: INSPECTIONS_TOKEN is missing in .env", "needs": ["INSPECTIONS_TOKEN"]}


def _call(method: str, path: str, params: Optional[Dict[str, Any]] = None, body: Any = None) -> Any:
    """One API call with the company's key: a growing pause and retry when the system answers 429, and errors that
    never carry the key."""
    import httpx
    token = os.environ.get("INSPECTIONS_TOKEN", "")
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
            raise ApiError(f"Inspections did not answer ({type(exc).__name__})") from None
        if r.status_code != 429 or attempt == 3:
            break
        time.sleep(2 ** attempt)
    if r.status_code >= 400:
        said = r.text[:200]
        raise ApiError(f"Inspections answered {r.status_code}: {said.replace(token, '***') if token else said}")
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
        return {"error": f"Inspections engine (checklists, defects, acts): {tool} is not built for the real system yet"}


def _preview(capability: str, tool: str, args: Dict[str, Any]) -> Dict[str, Any]:
    """What a change would do, for the person who approves it. Refuse here what must never be asked for (over a limit,
    a missing field) once the real calls are built: a refusal never reaches an approver."""
    if MODE != "mock" and _missing():
        return _missing()
    said = ", ".join(f"{k}: {v}" for k, v in args.items() if v not in (None, "", []))
    return {"ok": True, "preview": f"Inspections engine (checklists, defects, acts) — {tool} ({said})" + (" [demo]" if MODE == "mock" else "")}


def _real_list_checklists():
    # TODO from the Inspections API docs: call it with _call("GET", "/…") and map the fields to the contract's answer, e.g.
    # {"checklists": [{"id": "demo-cl-hygiene", "name": "Gigiyena", "points": 24}, {"id": "demo-cl-storage", "name": "Mahsulot saqlash", "points": 16}]}
    raise NotImplementedError


def list_checklists():
    """The inspection checklists (hygiene, service, storage…) and how many points each has."""
    return _answer("inspection", "list_checklists", _real_list_checklists)


def _real_start_inspection(location, checklist):
    # TODO from the Inspections API docs: make the change with _call("POST", "/…") and answer like the contract, e.g.
    # {"inspection_id": "demo-insp-31", "location": "Chilonzor", "checklist": "demo-cl-hygiene"}
    raise NotImplementedError


def start_inspection(location, checklist, dry_run=False):
    """Start an inspection of a branch with a checklist. Changes the outside system: the engine previews it (dry_run) and a person approves."""
    if dry_run:
        return _preview("inspection", "start_inspection", {"location": location, "checklist": checklist})
    return _answer("inspection", "start_inspection", _real_start_inspection, location, checklist)


def _real_record_defect(inspection_id, text, deadline=None):
    # TODO from the Inspections API docs: make the change with _call("POST", "/…") and answer like the contract, e.g.
    # {"defect_id": "demo-def-88", "deadline": "2026-10-04"}
    raise NotImplementedError


def record_defect(inspection_id, text, deadline=None, dry_run=False):
    """Record a defect found in an inspection, with a deadline to fix it. Changes the outside system: the engine previews it (dry_run) and a person approves."""
    if dry_run:
        return _preview("inspection", "record_defect", {"inspection_id": inspection_id, "text": text, "deadline": deadline})
    return _answer("inspection", "record_defect", _real_record_defect, inspection_id, text, deadline)


def _real_open_defects(location=None):
    # TODO from the Inspections API docs: call it with _call("GET", "/…") and map the fields to the contract's answer, e.g.
    # {"defects": [{"id": "demo-def-81", "location": "Chilonzor", "text": "Muzlatkich harorati +8°C (me'yor +2…+6)", "deadline": "2026-09-29", "days_open": 4, "overdue": true}, {"id": "demo-def-88", "location": "Yunusobod", "text": "Qo'l yuvish j
    raise NotImplementedError


def open_defects(location=None):
    """Defects not fixed yet, with their deadline and how long they have been open."""
    return _answer("inspection", "open_defects", _real_open_defects, location)


TOOLS = {"list_checklists": list_checklists, "start_inspection": start_inspection, "record_defect": record_defect, "open_defects": open_defects}
