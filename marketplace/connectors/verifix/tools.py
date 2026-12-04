"""Verifix (attendance): answers the attendance contract (marketplace/capabilities). Only reads.

VERIFIX_MODE=mock   the contract's demo answer, so departments work before Verifix is connected.
VERIFIX_MODE=real   Verifix Public API v1.0, built from its official Postman documentation
                    (https://documenter.getpostman.com/view/23097602/2s83ziN3VR, read 13.10.2026); check it with
                    ./bin/agentco check verifix --real on the first client.
  - sign-in: an OAuth2 client of the company (Verifix → Administration → Settings → External systems → OAuth2 clients
    for the server: client credentials, the organization, a role that may read): VERIFIX_CLIENT_ID + VERIFIX_CLIENT_SECRET.
    POST /security/oauth/token {grant_type: client_credentials, client_id, client_secret, scope: read} → a Bearer
    access_token for expires_in seconds (3 hours), kept in memory and taken again when it ends or is refused.
  - every call: POST /b/vhr/api/v1/<method> with the headers project_code: vhr, limit and cursor (paging: the answer's
    meta.next_cursor goes into the next request; -1 = that was the last page).
  - attendance_day: core/timesheet$export (each employee's day: kind of day W/R/A/H/N, the schedule's start, first
    arrival, last departure; ≤100 a page) + core/track$list (the day's marks: track_type I = arrival, O = departure, C/M/N
    = present, T = out for a break; ≤1000 a page) + core/request$list and core/request_kind$list (absences of a whole day
    or more: vacation, sick leave, trips, remote work) + core/location$list (branches: the locations employees are
    attached to and where they marked). People with marks but no schedule that day: core/employee$list, names only.
  - Verifix gives every time in the organization's timezone: shown as given, "HH:MM".
  - explore (agentco/explore.py): the Public API's other reads (EXPLORE below), one page a call.
Nothing is stored.
"""

from __future__ import annotations

import os
import threading
import time
from datetime import date, datetime
from typing import Any, Dict, List, Optional, Tuple

from agentco import contracts

MODE = os.environ.get("VERIFIX_MODE", "mock")
HOST = os.environ.get("VERIFIX_URL", "https://app.verifix.com").rstrip("/")
API = "/b/vhr/api/v1/"
TOKEN = "/security/oauth/token"
MAX_PAGES = 30
ARRIVED = {"I", "C", "M", "N", "T", "P"}                 # every mark but a departure shows the person was there
APPROVED = {"A", "C"}                                    # approved by the manager / by HR (in force)
WHOLE_DAYS = {"F", "M"}                                  # a whole day, several days (P = a part of a day)
DAY_KINDS = {"R": "day off", "A": "extra day off", "H": "holiday", "N": "non-working day"}


class VerifixError(RuntimeError):
    pass


_session: Dict[str, Any] = {"token": None, "until": 0.0}
_cache: Dict[str, Tuple[float, Any]] = {}
_lock = threading.Lock()


def _today() -> date:
    from agentco.runtime.clock import company_date
    return company_date()


def _now() -> datetime:
    from agentco.runtime.clock import company_now
    return company_now()


def _missing() -> Optional[Dict[str, Any]]:
    needs = [v for v in ("VERIFIX_CLIENT_ID", "VERIFIX_CLIENT_SECRET") if not os.environ.get(v)]
    if not needs:
        return None
    return {"error": f"Verifix is not connected yet: {', '.join(needs)} (an OAuth2 client from Verifix → Administration → "
                     "Settings → External systems → OAuth2 clients for the server) missing in .env", "needs": needs}


def _clean(text: str) -> str:
    """An error never carries the client's id, secret or token."""
    for secret in (os.environ.get("VERIFIX_CLIENT_SECRET"), os.environ.get("VERIFIX_CLIENT_ID"), _session.get("token")):
        if secret:
            text = text.replace(secret, "***")
    return text


def _json(r) -> Any:
    try:
        return r.json()
    except ValueError:
        return None


def _why(r) -> str:
    data = _json(r)
    if isinstance(data, dict):
        said = data.get("message") or data.get("error_description") or data.get("error") or ""
        if data.get("error_code"):
            said = f"{data['error_code']} {said}".strip()
    else:
        said = (r.text or "")[:200]
    return _clean(str(said or f"HTTP {r.status_code}"))[:300]


def _send(method: str, url: str, body: Any, headers: Dict[str, str]):
    import httpx
    r = None
    for attempt in range(4):
        try:
            r = httpx.request(method, url, json=body, headers=headers, timeout=60)
        except httpx.HTTPError as exc:
            raise VerifixError(f"Verifix did not answer ({type(exc).__name__})") from None
        if r.status_code != 429 or attempt == 3:
            return r
        time.sleep(2 ** attempt)                                     # a growing pause after "too many requests"
    return r


def _token() -> None:
    r = _send("POST", HOST + TOKEN, {"grant_type": "client_credentials", "client_id": os.environ.get("VERIFIX_CLIENT_ID", ""),
                                     "client_secret": os.environ.get("VERIFIX_CLIENT_SECRET", ""), "scope": "read"},
              {"Accept": "application/json"})
    data = _json(r)
    data = data if isinstance(data, dict) else {}
    if r.status_code >= 400 or not data.get("access_token"):
        raise VerifixError(f"Verifix refused the OAuth2 client ({_why(r)}): check VERIFIX_CLIENT_ID and "
                           "VERIFIX_CLIENT_SECRET, and that the client is for this organization")
    _session.update(token=str(data["access_token"]), until=time.time() + int(data.get("expires_in") or 3600) - 300)


def _call(method: str, body: Dict[str, Any], cursor: Any = None, limit: Optional[int] = None) -> Any:
    headers = {"Accept": "application/json", "project_code": "vhr"}
    if limit:
        headers["limit"] = str(limit)
    if cursor not in (None, ""):
        headers["cursor"] = str(cursor)
    with _lock:
        if not _session["token"] or time.time() > _session["until"]:
            _token()
        r = _send("POST", HOST + API + method, body, dict(headers, Authorization=f"Bearer {_session['token']}"))
        if r.status_code == 401:                                     # the token ended early or was revoked: once more
            _session.update(token=None)
            _token()
            r = _send("POST", HOST + API + method, body, dict(headers, Authorization=f"Bearer {_session['token']}"))
    if r.status_code == 403:
        raise VerifixError(f"Verifix does not let this OAuth2 client read {method} ({_why(r)}): give the client's role "
                           "that form (Verifix → Settings → Administration → Roles)")
    if r.status_code >= 400:
        raise VerifixError(f"Verifix answered {r.status_code} to {method}: {_why(r)}")
    return _json(r)


def _list(method: str, body: Dict[str, Any], limit: int, pages: int = MAX_PAGES) -> Tuple[List[Dict[str, Any]], bool]:
    """Every page of a list (at most `pages`), and whether that was all of it."""
    out: List[Dict[str, Any]] = []
    cursor = None
    for _ in range(pages):
        data = _call(method, body, cursor, limit)
        rows = data.get("data") if isinstance(data, dict) else data
        rows = [x for x in rows if isinstance(x, dict)] if isinstance(rows, list) else []
        out += rows
        following = (data.get("meta") or {}).get("next_cursor") if isinstance(data, dict) else None
        if not rows or len(rows) < limit or following in (None, "", -1, "-1") or str(following) == str(cursor):
            return out, True
        cursor = following
    return out, False


def _kept(key: str, read):
    """A list that rarely changes (locations, kinds of absence), read again every 10 minutes."""
    hit = _cache.get(key)
    if hit and time.time() < hit[0]:
        return hit[1]
    value = read()
    _cache[key] = (time.time() + 600, value)
    return value


def _when(value: Any) -> Optional[datetime]:
    if not value:
        return None
    text = str(value).strip()
    for shape in ("%d.%m.%Y %H:%M:%S", "%Y-%m-%d %H:%M:%S", "%d.%m.%Y %H:%M", "%Y-%m-%d %H:%M"):
        try:
            return datetime.strptime(text, shape)
        except ValueError:
            continue
    return None


def _hm(moment: Optional[datetime], day: date) -> Optional[str]:
    if moment is None:
        return None
    return moment.strftime("%H:%M") if moment.date() == day else moment.strftime("%Y-%m-%d %H:%M")


def _locations() -> Tuple[Dict[str, str], Dict[str, List[str]]]:
    def read():
        rows, _ = _list("core/location$list", {"location_ids": []}, 500, pages=10)
        names = {str(x.get("location_id")): str(x.get("name") or x.get("location_id")) for x in rows}
        attached: Dict[str, List[str]] = {}
        for x in rows:
            for emp in x.get("employee_ids") or []:
                attached.setdefault(str(emp), []).append(names[str(x.get("location_id"))])
        return names, attached
    return _kept("locations", read)


def _absence_kinds() -> Dict[str, str]:
    def read():
        rows, _ = _list("core/request_kind$list", {"request_kind_ids": []}, 500, pages=5)
        return {str(x.get("request_kind_id")): str(x.get("name") or "") for x in rows}
    return _kept("request_kinds", read)


def _absences(day_text: str) -> Dict[str, Dict[str, Any]]:
    """Per staff id: an absence request that covers the whole day (approved or still waiting), with its kind's name."""
    rows, _ = _list("core/request$list", {"request_begin_date": day_text, "request_end_date": day_text, "request_ids": []}, 500,
                    pages=10)
    kinds = _absence_kinds() if rows else {}
    out: Dict[str, Dict[str, Any]] = {}
    for x in rows:
        status = str(x.get("status") or "")
        if str(x.get("request_type") or "") not in WHOLE_DAYS or status == "D":     # D = refused
            continue
        staff = str(x.get("staff_id"))
        if out.get(staff, {}).get("approved"):
            continue
        out[staff] = {"approved": status in APPROVED, "kind": kinds.get(str(x.get("request_kind_id"))) or "absence request"}
    return out


def _names(employee_ids: List[str]) -> Dict[str, str]:
    """Names of people who marked but have no schedule that day (only their names are read)."""
    ids = [int(e) for e in employee_ids if str(e).isdigit()]
    if not ids:
        return {}
    rows, _ = _list("core/employee$list", {"employee_ids": ids, "statuses": [], "npins": []}, 500, pages=2)
    return {str(x.get("employee_id")): " ".join(str(x.get(k)) for k in ("last_name", "first_name") if x.get(k)) or str(x.get("employee_id"))
            for x in rows}


def _real_attendance_day(day_asked=None, branch=None) -> Dict[str, Any]:
    day = date.fromisoformat(day_asked) if day_asked else _today()
    text = day.strftime("%d.%m.%Y")
    sheet, sheet_whole = _list("core/timesheet$export", {"period_begin_date": text, "period_end_date": text,
                                                         "division_ids": [], "employee_ids": []}, 100)
    marks, marks_whole = _list("core/track$list", {"begin_datetime": f"{text} 00:00:00", "end_datetime": f"{text} 23:59:59"}, 1000)
    absences = _absences(text)
    places, attached = _locations()
    by_person: Dict[str, List[Tuple[datetime, str, Optional[str]]]] = {}
    for m in marks:
        moment = _when(m.get("track_datetime"))
        if moment is not None:
            by_person.setdefault(str(m.get("employee_id")), []).append(
                (moment, str(m.get("track_type") or ""), places.get(str(m.get("location_id"))) if m.get("location_id") else None))
    for seen in by_person.values():
        seen.sort(key=lambda s: s[0])
    now = _now()
    people: List[Dict[str, Any]] = []
    done = set()
    sheet.sort(key=lambda r: not any(d.get("date") == text for d in r.get("days") or []))   # a day row first
    scheduled = {str(r.get("employee_id")) for r in sheet}
    rows = [(str(r.get("employee_id")), r) for r in sheet] + [(e, None) for e in by_person if e not in scheduled]
    names = _names([e for e, row in rows if row is None])
    for emp, row in rows:
        if emp in done:
            continue
        today_row = next((d for d in (row or {}).get("days") or [] if d.get("date") == text), None)
        seen = by_person.get(emp, [])
        if row is not None and today_row is None and not seen:
            continue                                                 # no schedule that day and no marks: not expected
        done.add(emp)
        today_row = today_row or {}
        first = next((s for s in seen if s[1] in ARRIVED), None)
        arrived = _when(today_row.get("input_time")) or (first[0] if first else None)
        if seen:
            left = seen[-1][0] if seen[-1][1] == "O" else None       # still in (or on a break) unless the last mark is a departure
        else:
            left = _when(today_row.get("output_time"))
        kind = str(today_row.get("day_kind") or "")
        start = _when(today_row.get("begin_time"))
        place = (first[2] if first else None) or (places.get(str(today_row.get("input_location_id")))
                                                  if today_row.get("input_location_id") else None)
        place = place or (", ".join(attached[emp]) if attached.get(emp) else None)
        person: Dict[str, Any] = {
            "employee": (row or {}).get("employee_name") or names.get(emp) or f"#{emp}", "branch": place,
            "division": (row or {}).get("division_name") or None, "job": (row or {}).get("job_name") or None,
            "check_in": _hm(arrived, day), "check_out": _hm(left, day), "shift_start": _hm(start, day)}
        absence = absences.get(str((row or {}).get("staff_id")))
        if arrived is not None:
            late = int((arrived - start).total_seconds() // 60) if kind == "W" and start else None
            person.update(status="late" if late and late > 0 else "present",
                          late_minutes=max(late, 0) if late is not None else None)
        elif absence and absence["approved"]:
            person.update(status="off", late_minutes=None, reason=absence["kind"])
        elif kind and kind != "W":
            person.update(status="off", late_minutes=None, reason=DAY_KINDS.get(kind, kind))
        else:
            person.update(status="absent", late_minutes=None)
            if absence:
                person["reason"] = f"{absence['kind']} (requested, not approved yet)"
            if day == now.date() and start and now < start:
                person["shift_started"] = False                      # the shift begins later today: not late yet
        people.append(person)
    if branch:
        wanted = branch.strip().casefold()
        people = [p for p in people if wanted in (p["branch"] or "").casefold() or wanted in (p["division"] or "").casefold()]
    order = {"late": 0, "absent": 1, "present": 2, "off": 3}
    people.sort(key=lambda p: (order[p["status"]], p["employee"]))
    count = {s: sum(1 for p in people if p["status"] == s) for s in order}
    waiting = sum(1 for p in people if p.get("shift_started") is False)
    answer: Dict[str, Any] = {
        "date": day.isoformat(), "people": people,
        "summary": {"present": count["present"], "late": count["late"], "absent": count["absent"], "off": count["off"],
                    **({"absent_shift_not_started": waiting} if waiting else {})},
        "note": "From Verifix: check_in = first arrival, check_out = last departure (null = still at work or no departure "
                "mark); late_minutes = minutes after the schedule's start (shift_start), without any grace period Verifix may "
                "allow; off = a day off by the schedule or an approved absence (reason); absent = a working day without "
                "an arrival" + ("; shift_started false = their shift begins later today" if waiting else "")}
    if not (sheet_whole and marks_whole):
        answer["partial"] = "Verifix has more employees or marks than were read; ask for one branch"
    return answer


def _answer(capability: str, tool: str, real, *args: Any) -> Any:
    if MODE == "mock":
        return contracts.demo(capability, tool)
    if _missing():
        return _missing()
    try:
        return real(*args)
    except VerifixError as exc:
        return {"error": _clean(str(exc))}
    except ValueError as exc:                                         # a date that is not YYYY-MM-DD
        return {"error": f"Verifix: {exc}"}


def attendance_day(date=None, branch=None):
    """Attendance for one day (default today): each employee's arrival, departure and status (present, late, absent, off)."""
    return _answer("attendance", "attendance_day", _real_attendance_day, date, branch)


# What an agent may read when attendance_day does not reach it (agentco/explore.py): the Public API's reads from its
# official Postman documentation (read 14.10.2026). Verifix reads with POST: only …$list, …$export, …$info and rep/…
# methods are listed, never $create, $update, $delete, $save, $set_…, $attach_…, $edit. One page a call: `limit` and
# `cursor` go into the headers as for every Verifix call, the answer's meta.next_cursor is the next page's cursor.
# Identity documents and ID numbers, family, photos, medical data and pay amounts are left out of every answer.
PAGE_PARAMS = {"limit": "≤ 50 (default 20)", "cursor": "meta.next_cursor"}
PAGING = ("one page a call: limit = rows a page; for the next page pass the answer's meta.next_cursor as cursor (-1 = that "
          "was the last page). Dates DD.MM.YYYY or YYYY-MM-DD; [ids] = a list of ids")
PERIOD = "DD.MM.YYYY"
EXPLORE = [
    {"id": "employees", "method": "POST", "path": "core/employee$list",
     "about": "employees: name, phone, job_id, division_id, schedule_id, hiring and dismissal dates, status W working / D "
              "dismissed / U not hired yet (documents and ID numbers are left out)",
     "params": {"employee_ids": "[employee ids]", "statuses": "[W, D, U]", **PAGE_PARAMS},
     "body": {"employee_ids": [], "statuses": [], "npins": []}},
    {"id": "divisions", "method": "POST", "path": "core/division$list",
     "about": "divisions (departments, shops): name, parent_id, main location, group, opened and closed dates",
     "params": {"division_ids": "[ids]", **PAGE_PARAMS}, "body": {"division_ids": []}},
    {"id": "division_groups", "method": "POST", "path": "core/division_group$list", "about": "groups of divisions",
     "params": {"division_group_ids": "[ids]", **PAGE_PARAMS}, "body": {"division_group_ids": []}},
    {"id": "jobs", "method": "POST", "path": "core/job$list", "about": "jobs (positions): name, job group",
     "params": {"job_ids": "[ids]", **PAGE_PARAMS}, "body": {"job_ids": []}},
    {"id": "locations", "method": "POST", "path": "core/location$list",
     "about": "locations (branches, offices) where people mark: name, address, the employees and divisions attached",
     "params": {"location_ids": "[ids]", **PAGE_PARAMS}, "body": {"location_ids": []}},
    {"id": "schedules", "method": "POST", "path": "core/schedule$list",
     "about": "work schedules; with a year, each day: day_kind W work / R rest / H holiday / N non-working, begin, end, "
              "break, plan_time minutes",
     "params": {"schedule_ids": "[ids]", "year": "e.g. 2026 (without it, no days)", **PAGE_PARAMS}, "body": {"schedule_ids": []}},
    {"id": "calendars", "method": "POST", "path": "core/calendar$list",
     "about": "production calendars: holidays and moved days off of a year",
     "params": {"calendar_ids": "[ids]", "year": "e.g. 2026 (default this year)", **PAGE_PARAMS}, "body": {"calendar_ids": []}},
    {"id": "time_kinds", "method": "POST", "path": "core/time_kind$list",
     "about": "kinds of time (work, overtime, vacation, sick leave …) with their letter codes, as used in timesheets",
     "params": {"time_kind_ids": "[ids]", **PAGE_PARAMS}, "body": {"time_kind_ids": []}},
    {"id": "marks", "method": "POST", "path": "core/track$list",
     "about": "marks (arrivals and departures) in a period: track_type I arrival, O departure, C/M present, T out for a "
              "break, N back from a break; mark_type how (face, finger, card, QR …); location_id; time as Verifix gives it",
     "params": {"begin_datetime": "DD.MM.YYYY HH:MM:SS, required",
                "end_datetime": "same, required", "employee_ids": "[employee ids]", **PAGE_PARAMS}},
    {"id": "mark", "method": "POST", "path": "core/track$track_info",
     "about": "one mark in detail: who, device, location, kind, whether it counted", "params": {"track_id": "a mark's id"},
     "pages": False},
    {"id": "last_mark", "method": "POST", "path": "core/track$search_last_track",
     "about": "one employee's last mark of a day", "params": {"employee_id": "id", "track_date": PERIOD}, "pages": False},
    {"id": "timesheet", "method": "POST", "path": "core/timesheet$export",
     "about": "each employee's days in a period: day_kind, schedule begin and end, input_time (first arrival), "
              "output_time (last departure), planned and done marks, fact minutes per time kind",
     "params": {"period_begin_date": PERIOD + ", required", "period_end_date": PERIOD + ", required",
                "division_ids": "[ids]", "employee_ids": "[ids]", **PAGE_PARAMS},
     "body": {"division_ids": [], "employee_ids": []}},
    {"id": "absences", "method": "POST", "path": "core/request$list",
     "about": "absence requests (vacation, sick leave, trips, remote work …) overlapping a period: request_kind_id, "
              "staff_id, begin and end, request_type P part of a day / F a day / M several days, status N waiting / A "
              "approved by the manager / C approved / D refused",
     "params": {"request_begin_date": PERIOD, "request_end_date": PERIOD, "request_ids": "[ids]", **PAGE_PARAMS},
     "body": {"request_ids": []}},
    {"id": "absence_kinds", "method": "POST", "path": "core/request_kind$list",
     "about": "kinds of absence: name, yearly day limits, carryover", "params": {"request_kind_ids": "[ids]", **PAGE_PARAMS},
     "body": {"request_kind_ids": []}},
    {"id": "schedule_changes", "method": "POST", "path": "core/plan_change$list",
     "about": "requests to change or swap working days: who (staff_id), which days, status N/A/C/D",
     "params": {"change_ids": "[ids]", **PAGE_PARAMS}, "body": {"change_ids": []}},
    {"id": "mark_requests", "method": "POST", "path": "core/track_request$list",
     "about": "requests to add a missed mark: employee, kind, time, location, status N waiting / A / C / D refused",
     "params": {"request_ids": "[ids]", **PAGE_PARAMS}, "body": {"request_ids": []}},
    {"id": "overtime", "method": "POST", "path": "core/overtime_request$list",
     "about": "overtime requests: employee, date, overtime minutes, status N/A/C/D",
     "params": {"request_begin_date": PERIOD, "request_end_date": PERIOD, "request_ids": "[ids]", **PAGE_PARAMS},
     "body": {"request_ids": []}},
    {"id": "at_work_now", "method": "POST", "path": "rep/currently_working_employees$list",
     "about": "who is at work in one location now (an arrival without a departure), with their last mark",
     "params": {"location_id": "a location's id (locations), required", "report_date": PERIOD + ", required"},
     "pages": False},
    {"id": "terminal_people", "method": "POST", "path": "core/device$employee_statuses",
     "about": "which employees are loaded on each terminal (device), with their photo and card: whether they can mark there",
     "params": {"employee_ids": "[ids]", "location_ids": "[ids]", "device_ids": "[ids]", **PAGE_PARAMS},
     "body": {"employee_ids": [], "location_ids": [], "device_ids": []}},
    {"id": "shifts", "method": "POST", "path": "shift/shift$list",
     "about": "shifts (the shift-management module): employee, date, begin and end, workplace, job, status",
     "params": {"shift_date_begin": PERIOD, "shift_date_end": PERIOD, "employee_ids": "[ids]", "workplace_ids": "[ids]",
                "statuses": "[O, T, C, B]", **PAGE_PARAMS},
     "body": {"shift_ids": [], "workplace_ids": [], "job_ids": [], "group_ids": [], "employee_ids": [], "statuses": []}},
    {"id": "shift_groups", "method": "POST", "path": "shift/shift_group$list", "about": "kinds of shifts: begin, end, break",
     "params": {"group_ids": "[ids]", **PAGE_PARAMS}, "body": {"group_ids": []}},
    {"id": "timebooks", "method": "POST", "path": "pro/timebook$list",
     "about": "official monthly timesheets (the Pro module): division, period, posted, each person's plan and fact days and hours",
     "params": {"timebook_begin_date": PERIOD, "timebook_end_date": PERIOD, "division_id": "id", **PAGE_PARAMS},
     "body": {"timebook_ids": []}},
    {"id": "timebook_days", "method": "POST", "path": "pro/timebook$list_details",
     "about": "one official timesheet day by day (the Pro module)", "params": {"timebook_id": "id (timebooks)", **PAGE_PARAMS}},
    {"id": "vacations", "method": "POST", "path": "pro/vacation$list",
     "about": "vacation orders (the Pro module): who, from, to (pay amounts left out)",
     "params": {"journal_begin_date": PERIOD, "journal_end_date": PERIOD, **PAGE_PARAMS}, "body": {"journal_ids": []}},
    {"id": "sick_leaves", "method": "POST", "path": "pro/sick_leave$list",
     "about": "sick-leave documents (the Pro module): who, from, to, reason (pay amounts left out)",
     "params": {"journal_begin_date": PERIOD, "journal_end_date": PERIOD, **PAGE_PARAMS}, "body": {"journal_ids": []}},
    {"id": "business_trips", "method": "POST", "path": "pro/business_trip$list",
     "about": "business trips (the Pro module): who, from, to, where, reason (pay amounts left out)",
     "params": {"journal_begin_date": PERIOD, "journal_end_date": PERIOD, **PAGE_PARAMS}, "body": {"journal_ids": []}},
    {"id": "organization", "method": "POST", "path": "core/filial$info",
     "about": "the organization itself: name, region, contacts", "pages": False},
]
EXPLORE_PAGE = 20
PRIVATE = {"tin", "iapa", "npin", "npins", "card_number", "birthday", "photo_sha", "identification_photos", "nationality_id",
           "citizenship_id", "citizenship_name", "last_medical_check_date", "next_medical_check_date", "medical_status",
           "person_familty_members", "person_family_members", "person_langs", "person_expiences", "person_experiences",
           "person_work_places", "person_edu_stages", "charges", "indicators"}
PRIVATE_START = ("passport_", "payroll_")
PERSON_ONLY = {"address", "fields"}                    # a person's home address and own fields; a location's address stays


def _private(data: Any) -> Any:
    """An answer without identity documents, ID numbers, family, photos, medical data and pay (never needed to say who
    was at work)."""
    if isinstance(data, list):
        return [_private(x) for x in data]
    if not isinstance(data, dict):
        return data
    person = "first_name" in data or "last_name" in data
    return {k: _private(v) for k, v in data.items()
            if k not in PRIVATE and not k.startswith(PRIVATE_START) and not (person and k in PERSON_ONLY)}


def _verifix_day(name: str, text: str) -> str:
    """Verifix's DD.MM.YYYY [HH:MM:SS] from a YYYY-MM-DD [HH:MM[:SS]]; a day where a moment is asked = the whole day."""
    try:
        if len(text) == 10 and text[4] == "-":
            text = date.fromisoformat(text).strftime("%d.%m.%Y")
        elif len(text) in (16, 19) and text[4] == "-":
            return datetime.fromisoformat(text.replace("T", " ")).strftime("%d.%m.%Y %H:%M:%S")
    except ValueError:
        return text
    if name.endswith("_datetime") and len(text) == 10:
        return text + (" 23:59:59" if name.startswith("end") else " 00:00:00")
    return text


def _verifix_value(name: str, value: Any) -> Any:
    """A value as Verifix takes it: dates as Verifix writes them, id filters as lists."""
    if isinstance(value, str):
        value = _verifix_day(name, value.strip())
    if name.endswith(("_ids", "_pins", "statuses")) and not isinstance(value, list):
        return [value]
    return value


def _explore_fetch(method: str, path: str, params: Dict[str, Any]) -> Any:
    """One page of one listed read, through the connector's own call (token, project_code, cursor and limit headers)."""
    entry = next((e for e in EXPLORE if e["path"] == path), {})
    rest = dict(params)
    cursor = rest.pop("cursor", None)
    asked = rest.pop("limit", None)
    try:
        limit = max(1, min(int(asked or EXPLORE_PAGE), 50))         # within what one answer shows (agentco/explore.py)
    except (TypeError, ValueError):
        raise VerifixError("limit must be a number") from None
    body = dict(entry.get("body") or {})
    body.update({k: _verifix_value(k, v) for k, v in rest.items()})
    paged = entry.get("pages", True)
    return _private(_call(path, body, cursor if paged else None, limit if paged else None))


def explore(endpoint=None, params=None):
    """Read what attendance_day does not give, from EXPLORE only (agentco/explore.py)."""
    from agentco import explore as ex
    if MODE != "mock" and _missing():
        return _missing()
    try:
        answer = ex.run("Verifix", EXPLORE, _explore_fetch, endpoint, params, MODE)
    except VerifixError as exc:
        return {"error": _clean(str(exc))}
    if not endpoint and "endpoints" in answer:
        answer["paging"] = PAGING
    return answer


TOOLS = {"attendance_day": attendance_day, "explore": explore}
