"""Staff list: answers the staff contract (marketplace/capabilities/staff.yaml) from the platform's own staff list — the
people HR keeps on the Staff page (agentco/apps/staff, the `employees` table), their working hours over time
(`employee_hours`) and the branches in company.yaml (agentco/branches.py). It reads, and makes one change: someone's
working hours from a date (set_work_hours), only ever approved by a person (docs/staff.md).

REGISTRY_MODE=mock   the contract's demo answers, marked "demo": true; set_work_hours changes nothing.
REGISTRY_MODE=real   the company's own list: the engine binds this connector to the company's database and folder
                     (bind). Outside the running company (`agentco check registry --real`) there is none: "unavailable".

What an agent reads is built field by field: name, position, department, branch, dates, status, working hours, and
only WHETHER a Telegram account is bound and a phone is known. Never the phone, the Telegram account, or anything else
about a person (the owner's rule: personal data never leaks).

set_work_hours: the engine first asks it for a dry run, whose preview the approver reads (the person by name, branch
and position, the hours before → after, from which day, and that lateness is recounted when the day is past); the
approved call runs once (Engine.run_approved) and writes a row of the person's hours history, `changed_by` naming the
agent and the approval (agentco/runtime/acting.py), audited `staff.hours`. A change asked for from that day or a later
one whose day has passed by the time it is approved is refused, changing nothing (it would quietly recount lateness
already counted); a correction asked for a past day on purpose (its preview said so) still runs. The person is found by name only through
agentco/who.py: two people answering to it → nothing is changed and the agent is told who they are, to ask which.
"""

from __future__ import annotations

import os
from datetime import timedelta
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Optional

from agentco import contracts
from agentco.apps.staff import hours as H

MODE = os.environ.get("REGISTRY_MODE", "mock")
MAX_SHOWN = 300                                   # people in one answer; the counts cover everyone who matched
STORE: Any = None                                 # the company's database, once the engine binds it
COMPANY_DIR: Optional[Path] = None


def bind(store, company_dir=None) -> None:
    """The engine's call (runtime/connectors.py): the company's database and folder."""
    global STORE, COMPANY_DIR
    STORE = store
    folder = company_dir or os.environ.get("COMPANY_DIR")
    COMPANY_DIR = Path(folder) if folder else None


def _company() -> Dict[str, Any]:
    from agentco.switch import read_company
    if COMPANY_DIR is None or not (COMPANY_DIR / "company.yaml").is_file():
        return {}
    return read_company(COMPANY_DIR / "company.yaml")[1]


@lru_cache(maxsize=4)
def _catalog_names(folder: str, lang: str) -> Dict[str, List[str]]:
    """Department id → [its name in the company's language, then every other name it has]."""
    from agentco.catalog import DEFAULT_MARKETPLACE, load_catalog
    from agentco.schema import text_of
    cat = load_catalog(DEFAULT_MARKETPLACE, company_dir=Path(folder) if folder else None)
    out = {}
    for d in cat.departments.values():
        others = [d.name] if isinstance(d.name, str) else list(d.name.values())
        out[d.id] = [text_of(d.name, lang)] + [n for n in others if n != text_of(d.name, lang)]
    return out


def _departments(data: Dict[str, Any]) -> Dict[str, List[str]]:
    lang = str((data.get("company") or {}).get("language") or os.environ.get("COMPANY_LANGUAGE") or "uz")
    try:
        return _catalog_names(str(COMPANY_DIR or ""), lang)
    except Exception:  # noqa: BLE001 — without the catalog, a department is named by its id
        return {}


def _read(status: Optional[str]) -> List[Dict[str, Any]]:
    from agentco.apps.staff.models import Employee
    with STORE.using():
        return STORE.manager(Employee).for_agents(status)


def _history(ids: List[int]) -> Dict[int, List[Dict[str, Any]]]:
    from agentco.apps.staff.models import EmployeeHours
    with STORE.using():
        return STORE.manager(EmployeeHours).history(ids)


def _today():
    from agentco.runtime.clock import company_date
    return company_date()


def _shown_hours(history: List[Dict[str, Any]], today) -> Dict[str, Any]:
    """`hours` in force today (None = the company's) and `hours_next`: the first change ahead ({from, start, end,
    days_off}; start null = back to the company's), or None."""
    now = H.in_force(history, today)
    nxt = next(iter(H.ahead(history, today)), None)
    out: Dict[str, Any] = {"hours": now["hours"] if now else None, "hours_next": None}
    if nxt is not None:
        h = nxt["hours"] or {"start": None, "end": None, "days_off": None}
        out["hours_next"] = {"from": nxt["from"].isoformat(), **h}
    return out


def _unavailable() -> Optional[Dict[str, Any]]:
    if STORE is None:
        return {"error": "The staff list is in the running company's database: ask an agent of the company (this check "
                         "runs outside it)", "unavailable": True}
    return None


def _failed(exc: Exception) -> Dict[str, Any]:
    return {"error": f"The staff list cannot be read now ({type(exc).__name__})", "unavailable": True}


def _iso(value: Any) -> Optional[str]:
    return value.isoformat() if value is not None and hasattr(value, "isoformat") else (str(value) if value else None)


def _tally(values: List[Optional[str]], key: str) -> List[Dict[str, Any]]:
    seen: Dict[Optional[str], int] = {}
    for v in values:
        seen[v] = seen.get(v, 0) + 1
    return [{key: k, "employees": n} for k, n in sorted(seen.items(), key=lambda kv: (-kv[1], kv[0] or "~"))]


def list_employees(branch: Optional[str] = None, department: Optional[str] = None, status: Optional[str] = None,
                   query: Optional[str] = None) -> Dict[str, Any]:
    """The staff list (default: people working here now), with the number of people per branch and per department."""
    if MODE == "mock":
        return contracts.demo("staff", "list_employees")
    missing = _unavailable()
    if missing:
        return missing
    from agentco.branches import find, key, listed
    status = str(status or "active").strip().lower()
    if status not in ("active", "left", "all"):
        return {"error": "status is one of: active, left, all"}
    data = _company()
    places = listed(data)
    names = _departments(data)
    branch_id = dept_id = None
    if branch and str(branch).strip():
        found = find(places, branch)
        if found is None:
            return {"error": f"No branch '{branch}'", "branches": [b["name"] for b in places]}
        branch_id = found["id"]
    if department and str(department).strip():
        wanted = key(department)
        dept_id = next((d for d, n in names.items() if key(d) == wanted or any(key(x) == wanted for x in n)), None)
        if dept_id is None:
            return {"error": f"No department '{department}'"}
    try:
        rows = _read(status)
    except Exception as exc:  # noqa: BLE001 — the database away
        return _failed(exc)
    words = key(query) if query else ""
    place_name = {b["id"]: b["name"] for b in places}
    picked = [r for r in rows if not (branch_id and r["branch"] != branch_id) and not (dept_id and r["department"] != dept_id)
              and not (words and words not in key(r["full_name"]) and words not in key(r["position"]))]
    try:
        history = _history([r["id"] for r in picked[:MAX_SHOWN]])
    except Exception as exc:  # noqa: BLE001 — the database away
        return _failed(exc)
    today = _today()
    people = []
    for r in picked:
        people.append({"name": r["full_name"], "position": r["position"] or None,
                       "department": (names.get(r["department"]) or [r["department"]])[0] if r["department"] else None,
                       "branch": place_name.get(r["branch"], r["branch"]) if r["branch"] else None,
                       "start_date": _iso(r["start_date"]), "end_date": _iso(r["end_date"]), "status": r["status"],
                       "telegram_bound": bool(r["telegram_bound"]), "has_phone": bool(r["has_phone"]),
                       **_shown_hours(history.get(r["id"], []), today)})
    return {"employees": people[:MAX_SHOWN], "total": len(people), "shown": min(len(people), MAX_SHOWN),
            "counts": {"branches": _tally([p["branch"] for p in people], "branch"),
                       "departments": _tally([p["department"] for p in people], "department")},
            "note": "hours = the working hours in force today (null = the company's default hours: the attendance "
                    "work_schedules has them); hours_next = new hours from a later date (start null = back to the "
                    "company's); past days are counted with the hours in force then"}


def branches() -> Dict[str, Any]:
    """The company's branches: name, address, whether a position and radius are set, open or not, people working there."""
    if MODE == "mock":
        return contracts.demo("staff", "branches")
    missing = _unavailable()
    if missing:
        return missing
    from agentco.branches import listed
    try:
        rows = _read("active")
    except Exception as exc:  # noqa: BLE001
        return _failed(exc)
    working: Dict[str, int] = {}
    for r in rows:
        if r["branch"]:
            working[r["branch"]] = working.get(r["branch"], 0) + 1
    return {"branches": [{"id": b["id"], "name": b["name"], "address": b["address"] or None,
                          "has_position": b["lat"] is not None, "radius_m": int(b["radius_m"]), "active": bool(b["active"]),
                          "employees": working.get(b["id"], 0)} for b in listed(_company())]}


# ------------------------------------------------------------------ a change: someone's working hours from a date

def _t(key: str, **kw: Any) -> str:
    """What the approver reads (setup_text.MESSAGES): the preview in the company's language; the outcome of an approved
    call in the language of whoever approved it."""
    from agentco.runtime import acting
    from agentco.setup_text import MESSAGES
    lang = acting.language(os.environ.get("COMPANY_LANGUAGE", "uz"))
    words = MESSAGES[key]
    return (words.get(lang) or words["en"]).format(**kw)


def _said(hours: Optional[Dict[str, Any]], with_days: bool) -> str:
    """"09:00–18:00", "22:00–06:00 (next day)", "…, off: Sat, Sun" — or "the company's hours"."""
    if not hours:
        return _t("hours_company")
    text = H.span(hours) + (_t("hours_night") if hours["end"] < hours["start"] else "")
    if with_days:
        names = dict(zip(H.DAYS, _t("hours_days").split()))
        text += _t("hours_off", days=", ".join(names[d] for d in hours["days_off"])) if hours["days_off"] \
            else _t("hours_no_off")
    return text


def _company_days_off(data: Dict[str, Any]) -> List[str]:
    """The days off of the company's default hours (the attendance-checkin package's `default`), for someone who gets
    hours of their own without naming days off."""
    import yaml

    from agentco.catalog import DEFAULT_MARKETPLACE
    own = (((data.get("packages") or {}).get("attendance-checkin") or {}).get("config") or {}).get("default") or {}
    days = own.get("days_off") if isinstance(own, dict) else None
    if days is None:
        try:
            shipped = yaml.safe_load((DEFAULT_MARKETPLACE / "packages" / "attendance-checkin" / "package.yaml")
                                     .read_text(encoding="utf-8")) or {}
            days = ((shipped.get("config") or {}).get("default") or {}).get("days_off")
        except (OSError, yaml.YAMLError):
            days = None
    words = {**{d: d for d in H.DAYS}, "monday": "mon", "tuesday": "tue", "wednesday": "wed", "thursday": "thu",
             "friday": "fri", "saturday": "sat", "sunday": "sun", "dushanba": "mon", "seshanba": "tue",
             "chorshanba": "wed", "payshanba": "thu", "juma": "fri", "shanba": "sat", "yakshanba": "sun"}
    found = {words.get(str(d).strip().lower()) for d in (days if isinstance(days, list) else ["sun"])} - {None}
    return [d for d in H.DAYS if d in found]


def _day(value: Any, today) -> Any:
    from datetime import date
    if value in (None, ""):
        return today
    try:
        return date.fromisoformat(str(value).strip())
    except ValueError:
        return None


def set_work_hours(employee: str, start: str, end: str, days_off: Optional[List[str]] = None,
                   from_date: Optional[str] = None, dry_run: bool = False) -> Dict[str, Any]:
    """One working person's hours from a date (today by default) until any later dated change. Changes the staff
    list: the engine previews it (dry_run) and a person approves it; it runs once."""
    try:
        H.clean(start, end, days_off if days_off is not None else [])
    except ValueError as exc:
        return {"error": f"{exc}: send exact 24-hour times (\"9 to 5\" = start 09:00, end 17:00; \"10 to 7\" = 10:00, "
                         "19:00) and days off as mon … sun, or leave days_off out to keep theirs"}
    if MODE == "mock":
        if dry_run:
            return {"ok": True, "preview": _t("hours_preview", name=str(employee), where="", before=_t("hours_company"),
                                              after=f"{start}–{end}", day=str(from_date or "…")) + " [demo]"}
        return contracts.demo("staff", "set_work_hours")
    missing = _unavailable()
    if missing:
        return missing
    from agentco import who
    from agentco.branches import listed
    today = _today()
    when = _day(from_date, today)
    if when is None:
        return {"error": f"from_date is YYYY-MM-DD, not {from_date!r} (empty = today, {today.isoformat()})"}
    from agentco.runtime import acting
    asked = acting.asked_on()                     # an approved call: the day it was asked for
    if asked is not None and asked <= when < today:   # meant from then on, approved after that day: never quietly into
        return {"error": _t("hours_stale", asked=asked.strftime("%d.%m.%Y"), day=when.strftime("%d.%m.%Y")),  # the past
                "stale": True}
    first, last = H.window(today)
    if not first <= when <= last:
        return {"error": f"from_date may be from {first.isoformat()} (at most {H.BACK_DAYS} days back, a correction) "
                         f"to {last.isoformat()}; today is {today.isoformat()}"}
    data = _company()
    place_name = {b["id"]: b["name"] for b in listed(data)}
    try:
        rows = _read("active")
    except Exception as exc:  # noqa: BLE001
        return _failed(exc)
    found = who.find_people(rows, employee)
    if not found:
        return {"error": f"Nobody working here answers to '{employee}': check the name with list_employees "
                         "(people who left cannot be changed)"}
    if len(found) > 1:
        return {"error": f"{len(found)} people working here answer to '{employee}': nothing was changed. Ask which "
                         "one is meant (by branch or position), then call again with the full name",
                "candidates": [{"name": r["full_name"], "branch": place_name.get(r["branch"], r["branch"]),
                                "position": r["position"] or None} for r in found[:10]]}
    person = found[0]
    try:
        history = _history([person["id"]]).get(person["id"], [])
    except Exception as exc:  # noqa: BLE001
        return _failed(exc)
    row = H.in_force(history, when)
    before = row["hours"] if row else None
    days = days_off if days_off is not None else (before["days_off"] if before else _company_days_off(data))
    after = H.clean(start, end, days)
    name, branch = person["full_name"], place_name.get(person["branch"], person["branch"])
    if H.same(before, after):
        return {"error": f"{name} already has {H.span(after)} (days off: {', '.join(after['days_off']) or 'none'}) on "
                         f"{when.isoformat()}: nothing to change"}
    until = H.until(history, when)
    where = ", ".join(x for x in (branch, person["position"]) if x)
    differ = before is None or before["days_off"] != after["days_off"]
    preview = _t("hours_preview", name=name, where=f" ({where})" if where else "", before=_said(before, differ),
                 after=_said(after, differ), day=when.strftime("%d.%m.%Y"))
    if until:
        preview += _t("hours_until", until=until.strftime("%d.%m.%Y"),
                      next=(until + timedelta(days=1)).strftime("%d.%m.%Y"))
    if when < today:
        preview += _t("hours_recount", day=when.strftime("%d.%m.%Y"))
    if dry_run:
        return {"ok": True, "preview": preview, "pinned": {"from_date": when.isoformat()}}
    from agentco.apps.staff.models import EmployeeHours
    by = acting.by()
    try:
        with STORE.using():
            done = STORE.manager(EmployeeHours).set(person["id"], after, when, by)
    except Exception as exc:  # noqa: BLE001
        return _failed(exc)
    call = acting.current() or {}
    STORE.audit(call.get("agent") or "agent", "staff.hours", {
        "id": person["id"], "name": name, "from": when.isoformat(), "before": done["before"], "after": done["after"],
        "until": _iso(done["until"]), "recount": when < today, "by": by})
    return {"employee": name, "branch": branch, "position": person["position"] or None, "before": done["before"],
            "after": done["after"], "from": when.isoformat(), "until": _iso(done["until"]), "recount": when < today,
            "changed": bool(done["changed"]),
            "message": _t("hours_done", name=name, day=when.strftime("%d.%m.%Y"), after=_said(done["after"], True))}


TOOLS = {"list_employees": list_employees, "branches": branches, "set_work_hours": set_work_hours}
