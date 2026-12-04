"""The Staff page (docs/staff.md, agentco/apps/pages/services/staff.py): the company's own staff list, its branches, an
Excel or CSV import, and the one-time links that bind each person's Telegram account. staff.view to read,
staff.manage to change — the roles a person holds too (`staff.roles`) and their working hours from a date
(`staff.hours`: the hours, the date, before and after); every change audited (`staff.*`: who and from where, the
person's id and name — never a phone, an invite's link or a file's rows).

    GET  /api/staff
    POST /api/staff/{add,change,leave,back,invite,unbind,hours_cancel}       JSON
    POST /api/staff/branches/{add,change,remove}                             JSON
    POST /api/staff/import/{preview,apply}                                   a file as the body: ?name, ?sheet, ?header_row,
                                                                             ?columns (JSON: field → column name)
"""

from __future__ import annotations

import json
from typing import Any, Dict, Optional

from django.http import HttpRequest, HttpResponse

from agentco import service
from agentco.apps.accounts.access import audit_change, requires
from agentco.apps.core.http import BodyError, answer, json_body, lang_of, methods
from agentco.apps.core.middleware import accepts_upload
from agentco.apps.core.site import current
from agentco.apps.pages.services.staff import IMPORT_MB, StaffError


def _refused(exc: Exception) -> HttpResponse:
    if isinstance(exc, StaffError):
        return answer({"error": str(exc), "code": exc.code}, exc.status)
    return answer({"error": str(exc), "code": getattr(exc, "code", "")}, 503)


@methods("GET")
@requires("staff.view")
def overview(request: HttpRequest) -> HttpResponse:
    try:
        return answer(current().staff.overview(lang_of(request)))
    except (StaffError, service.ServiceError) as exc:
        return _refused(exc)


def _who(row: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    return {"id": (row or {}).get("id"), "name": (row or {}).get("full_name")}


def _hours(done: Dict[str, Any]) -> Dict[str, Any]:
    """staff.hours: from when, the hours before and after (None = the company's), until when — no personal data."""
    h = done["hours"]
    return {"from": h["from"], "before": h.get("before"), "after": h.get("after"), "until": h.get("until"),
            "recount": h.get("recount", False)}


@methods("POST")
@requires("staff.manage")
def change(request: HttpRequest, action: str) -> HttpResponse:
    """add · change · leave · back · invite · unbind (pages/urls.py lists them)."""
    try:
        body = json_body(request)
    except BodyError:
        return answer({"error": "bad json"}, 400)
    lang, person = lang_of(request), request.person
    by = f"web:{person.username or person.realm}"                   # who changed someone's hours: names only
    try:
        page = current().staff
        if action in ("add", "change"):                   # a role that opens agents or approvals needs people.manage too
            done = getattr(page, action)(body, lang, may_grant_access=person.can("people.manage"), by=by)
        elif action == "hours_cancel":
            done = page.hours_cancel(body, lang, by=by)
        else:
            done = getattr(page, action)(body, lang)
        row = done.get("employee")
        if action == "add":
            audit_change(request, person, "staff.added", **_who(row), branch=row.get("branch"),
                         department=row.get("department"), roles=row.get("roles") or None)
            if done.get("hours"):
                audit_change(request, person, "staff.hours", **_who(row), **_hours(done))
        elif action == "change":
            own = {"roles", "schedule"}                             # each with its own record
            fields = [f for f in done["changed"] if f not in own]
            if fields or not own & set(done["changed"]):
                audit_change(request, person, "staff.changed", **_who(row), fields=fields)
            if "roles" in done["changed"]:                          # what they may do
                audit_change(request, person, "staff.roles", **_who(row), roles=row.get("roles") or [],
                             was=done["roles_before"])
            if "schedule" in done["changed"]:                       # the hours their lateness is counted by
                audit_change(request, person, "staff.hours", **_who(row), **_hours(done))
        elif action == "hours_cancel":
            audit_change(request, person, "staff.hours", **_who(row), cancelled=done["hours"]["from"],
                         was=done["hours"]["cancelled"])
        elif action == "leave":
            audit_change(request, person, "staff.left", **_who(row), end_date=str(row.get("end_date")),
                         unbound=done["was_bound"])
        elif action == "back":
            audit_change(request, person, "staff.back", **_who(row))
        elif action == "invite":
            audit_change(request, person, "staff.invited", **_who(row), expires=done["expires"])   # never the link
        else:
            audit_change(request, person, "staff.unbound", **_who(row))
        done["page"] = page.overview(lang)
        return answer(done)
    except (StaffError, service.ServiceError) as exc:
        return _refused(exc)


@methods("POST")
@requires("staff.manage")
def branch(request: HttpRequest, action: str) -> HttpResponse:
    """add · change · remove a branch (company.yaml `branches:`)."""
    try:
        body = json_body(request)
    except BodyError:
        return answer({"error": "bad json"}, 400)
    lang = lang_of(request)
    try:
        page = current().staff
        done = getattr(page, f"branch_{action}")(body, lang)
        b = done["branch"]
        audit_change(request, request.person, f"staff.branch_{'added' if action == 'add' else 'changed' if action == 'change' else 'removed'}",
                     branch=b.get("id"), name=b.get("name"), has_position=b.get("lat") is not None,
                     radius_m=b.get("radius_m"), active=b.get("active"))
        done["page"] = page.overview(lang)
        return answer(done)
    except (StaffError, service.ServiceError) as exc:
        return _refused(exc)


@methods("POST")
@requires("staff.manage")
@accepts_upload(IMPORT_MB * 2 ** 20)
def upload(request: HttpRequest, action: str) -> HttpResponse:
    """A staff file as the request's body: preview (what importing would do; nothing kept) or apply (import it)."""
    lang, one = lang_of(request), request.GET.get
    columns: Optional[Dict[str, Any]] = None
    if one("columns"):
        try:
            columns = json.loads(one("columns"))
        except ValueError:
            columns = None
        if not isinstance(columns, dict):
            return answer({"error": "columns: a JSON object (field → column name)"}, 400)
    try:
        page = current().staff
        if action == "preview":
            return answer(page.import_preview(one("name", ""), request.body, one("sheet") or None, one("header_row") or None,
                                              columns, lang))
        done = page.import_apply(one("name", ""), request.body, one("sheet") or None, one("header_row") or None, columns, lang)
        audit_change(request, request.person, "staff.imported", file=done["file"], bytes=len(request.body),
                     added=done["added"], updated=done["updated"], skipped=done["skipped"],
                     branches_added=done["new_branches"])
        done["page"] = page.overview(lang)
        return answer(done)
    except (StaffError, service.ServiceError) as exc:
        return _refused(exc)
