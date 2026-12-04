"""/api/hr/attendance/* — thin views over attendance.services (CONTRACTS.md §3).

    GET  attendance/records?employee=<id|legacy|me>&from&to&kind&status&location       hr.attendance.view (scope)
    GET  attendance/summary?employee=                                                    hr.attendance.view
    GET  attendance/employees?scope=team|all&from&to&day&kind&status&location            hr.attendance.view
    POST attendance/records/<id>/paid-time        {paidMin, note}                        own: .view · others: .edit
    POST attendance/employees/<id>/approve        {from, to}                             hr.attendance.edit, not oneself
    GET  attendance/clock · POST attendance/clock/in {location, device} · POST attendance/clock/out {note}   own, .view
    GET/POST attendance/settings                                                         hr.attendance_admin.view/.edit
    GET  attendance/locations · POST attendance/locations · POST attendance/locations/<id> · .../<id>/remove
    POST attendance/qr  {locationId?, qrEvery?, qrUnit?}                                 hr.attendance_admin.edit
    GET  attendance/photos/<session>/<in|out>   the selfie of a mark (scope: HR anyone they see, a person their own)   .view
    GET  attendance/shift?office=<name>         «Smena»: who is at work now, by branch (shift.py)                    .view
"""

from __future__ import annotations

from django.http import HttpRequest, HttpResponse

from hrapp.apps.accounts.access import audit_change, requires
from hrapp.apps.core.http import BodyError, answer, json_body, methods
from hrapp.apps.hr.access import HrError, hr_caller, refused

from hrapp.apps.hr import files

from . import checkin, services, shift as shift_module


def _body(request: HttpRequest) -> dict:
    try:
        return json_body(request)
    except BodyError:
        raise HrError("bad json", "validation", 400) from None


def _may_edit(request: HttpRequest) -> bool:
    return bool(request.person.can("hr.attendance.edit"))


@methods("GET")
@requires("hr.attendance.view")
def records(request: HttpRequest) -> HttpResponse:
    try:
        return answer({"items": services.list_records(hr_caller(request), request.GET.get("employee"), request.GET)})
    except HrError as exc:
        return refused(exc)


@methods("GET")
@requires("hr.attendance.view")
def summary(request: HttpRequest) -> HttpResponse:
    try:
        return answer(services.weekly_summary(hr_caller(request), request.GET.get("employee")))
    except HrError as exc:
        return refused(exc)


@methods("GET")
@requires("hr.attendance.view")
def employees(request: HttpRequest) -> HttpResponse:
    try:
        return answer({"items": services.employee_rows(hr_caller(request), request.GET)})
    except HrError as exc:
        return refused(exc)


@methods("POST")
@requires("hr.attendance.view")                 # SELF write: one's own record with .view; another's needs .edit (checked inside)
def paid_time(request: HttpRequest, record_id: str) -> HttpResponse:
    caller = hr_caller(request)
    try:
        record = services.update_paid_time(caller, _may_edit(request), record_id, _body(request), caller.user_id)
    except HrError as exc:
        return refused(exc)
    audit_change(request, request.person, "hr.attendance.paid_time", id=record["id"])      # ids only: minutes are personal
    return answer(record)


@methods("POST")
@requires("hr.attendance.edit")
def approve(request: HttpRequest, employee_id: str) -> HttpResponse:
    caller = hr_caller(request)
    try:
        body = _body(request)
        count = services.approve_records(caller, True, employee_id, body, caller.user_id)
    except HrError as exc:
        return refused(exc)
    audit_change(request, request.person, "hr.attendance.approved", employee=employee_id, count=count,
                 **{"from": body.get("from"), "to": body.get("to")})
    return answer({"approved": count})


@methods("GET")
@requires("hr.attendance.view")
def clock(request: HttpRequest) -> HttpResponse:
    return answer(services.clock_state(hr_caller(request)))


@methods("POST")
@requires("hr.attendance.view")                 # SELF write: one's own clock-in needs only .view (CONTRACTS §3)
def clock_in(request: HttpRequest) -> HttpResponse:
    try:
        state = services.clock_in(hr_caller(request), _body(request))
    except HrError as exc:
        return refused(exc)
    audit_change(request, request.person, "hr.attendance.clock_in")
    return answer(state)


@methods("POST")
@requires("hr.attendance.view")                 # SELF write, as clock_in
def clock_out(request: HttpRequest) -> HttpResponse:
    try:
        done = services.clock_out(hr_caller(request), _body(request))
    except HrError as exc:
        return refused(exc)
    audit_change(request, request.person, "hr.attendance.clock_out", id=done["record"]["id"])
    return answer(done)


@methods("GET", "POST")
@requires("hr.attendance_admin.view")
def settings(request: HttpRequest) -> HttpResponse:
    if request.method == "GET":
        return answer(services.settings_json(services.settings()))
    if not request.person.can("hr.attendance_admin.edit"):
        return refused(HrError("forbidden", "forbidden", 403))
    try:
        done = services.update_settings(_body(request))
    except HrError as exc:
        return refused(exc)
    audit_change(request, request.person, "hr.attendance.settings", id=done["id"])
    return answer(done)


@methods("GET", "POST")
@requires("hr.attendance_admin.view")
def locations(request: HttpRequest) -> HttpResponse:
    if request.method == "GET":
        return answer({"items": services.list_locations()})
    if not request.person.can("hr.attendance_admin.edit"):
        return refused(HrError("forbidden", "forbidden", 403))
    try:
        done = services.create_location(_body(request))
    except HrError as exc:
        return refused(exc)
    audit_change(request, request.person, "hr.attendance.location_added", id=done["id"], name=done["name"])
    return answer(done, 201)


@methods("POST")
@requires("hr.attendance_admin.edit")
def location(request: HttpRequest, location_id: str, action: str = "") -> HttpResponse:
    try:
        if action == "remove":
            services.remove_location(location_id)
            audit_change(request, request.person, "hr.attendance.location_removed", id=location_id)
            return answer({"ok": True})
        done = services.update_location(location_id, _body(request))
    except HrError as exc:
        return refused(exc)
    audit_change(request, request.person, "hr.attendance.location_changed", id=done["id"], name=done["name"])
    return answer(done)


@methods("POST")
@requires("hr.attendance_admin.edit")
def qr(request: HttpRequest) -> HttpResponse:
    try:
        done = services.issue_qr(_body(request))
    except HrError as exc:
        return refused(exc)
    audit_change(request, request.person, "hr.attendance.qr_issued", location=done["locationId"], expires=done["expiresAt"])
    return answer(done)


@methods("GET")
@requires("hr.attendance.view")
def photo(request: HttpRequest, session_id: str, side: str) -> HttpResponse:
    from .models import AttendanceSession
    try:
        if side not in ("in", "out") or not session_id.isdigit():
            raise HrError("not found", "not_found", 404)
        row = AttendanceSession.objects.filter(id=int(session_id), employee__in=hr_caller(request).visible()).first()
        if row is None:
            raise HrError("not found", "not_found", 404)
        return files.attachment(checkin.photo_path(row, side), f"belgi-{row.id}-{side}.jpg", "image/jpeg", inline=True)
    except HrError as exc:
        return refused(exc)


@methods("GET")
@requires("hr.attendance.view")
def shift(request: HttpRequest) -> HttpResponse:
    try:
        return answer(shift_module.shift(hr_caller(request), (request.GET.get("office") or "").strip() or None))
    except HrError as exc:
        return refused(exc)
