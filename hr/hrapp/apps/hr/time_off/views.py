"""/api/hr/time-off/* — thin views over time_off.services (CONTRACTS.md §3). GET reads, POST writes with a JSON body.
Permissions: `hr.time_off.view` reads within the caller's scope and allows SELF writes (own request, own cancel);
`hr.time_off.edit` decides others' requests (TEAM/ALL scope: outside it the object is a 404); `hr.time_off_admin.*`
owns types, policies and holidays. Every write is audited with ids only."""

from __future__ import annotations

from functools import wraps

from hrapp.apps.accounts.access import audit_change, requires
from hrapp.apps.core.http import BodyError, answer, json_body, methods
from hrapp.apps.hr.access import HrError, hr_caller, refused

from . import services
from .models import Holiday, LeavePolicy, LeaveType, RequestStatus


def _body(request) -> dict:
    try:
        return json_body(request)
    except BodyError:
        raise HrError("bad json", "validation", 400) from None


def handles(view):
    """HrError and BodyError become the client's JSON refusal; anything else stays a 500 in the server's log."""
    @wraps(view)
    def inner(request, *args, **kwargs):
        try:
            return view(request, *args, **kwargs)
        except (HrError, BodyError) as exc:
            return refused(exc if isinstance(exc, HrError) else HrError("bad json", "validation", 400))
    return inner


def _can_edit(request) -> bool:
    return request.person.can("hr.time_off.edit")


# ---------------------------------------------------------------- requests
@methods("GET")
@requires("hr.time_off.view")
@handles
def requests(request):
    caller = hr_caller(request)
    return answer({"items": services.list_requests(caller, request.GET)})


@methods("POST")
@requires("hr.time_off.view")                      # SELF write: one's own request needs only .view (SR-AUTHZ-13)
@handles
def create_request(request):
    caller, body = hr_caller(request), _body(request)
    if body.get("employeeId") and not _can_edit(request):
        own = caller.employee is not None and str(body["employeeId"]) in {str(caller.employee.id), caller.employee.legacy_id or ""}
        if not own:
            raise HrError("not found", "not_found", 404)
    if body.get("approveNow") and body.get("employeeId"):
        # HR enters someone's leave itself (03.12, «Taʼtil qoʻshish»): made and approved in one step — only with
        # .edit for someone the caller decides for (never oneself: services.decide refuses it), else nothing is kept.
        if not _can_edit(request):
            raise HrError("not found", "not_found", 404)
        from django.db import transaction
        with transaction.atomic():
            row = services.create_request(caller, body, caller.user_id)
            row = services.decide(caller, row.id, RequestStatus.APPROVED, {"comment": body.get("note") or ""}, caller.user_id)
        audit_change(request, request.person, "hr.time_off.requested", id=row.id, employee=row.employee_id, type=row.leave_type_id)
        audit_change(request, request.person, "hr.time_off.approved", id=row.id, employee=row.employee_id)
        return answer(services.request_json(row), 201)
    row = services.create_request(caller, body, caller.user_id)
    audit_change(request, request.person, "hr.time_off.requested", id=row.id, employee=row.employee_id, type=row.leave_type_id)
    return answer(services.request_json(row), 201)


@methods("GET")
@requires("hr.time_off.view")
@handles
def request_detail(request, request_id: int):
    caller = hr_caller(request)
    return answer(services.request_json(services.visible_request(caller, request_id)))


@methods("POST")
@requires("hr.time_off.view")
@handles
def update_request(request, request_id: int):
    caller = hr_caller(request)
    row = services.update_request(caller, request_id, _body(request), _can_edit(request))
    audit_change(request, request.person, "hr.time_off.updated", id=row.id)
    return answer(services.request_json(row))


def _decision(to: str, event: str):
    @methods("POST")
    @requires("hr.time_off.edit")                  # TEAM/ALL on a target that is not the caller (SR-AUTHZ-12)
    @handles
    def view(request, request_id: int):
        caller = hr_caller(request)
        row = services.decide(caller, request_id, to, _body(request), caller.user_id)
        audit_change(request, request.person, event, id=row.id, employee=row.employee_id)
        return answer(services.request_json(row))
    view.__name__ = event.rsplit(".", 1)[-1]
    return view


approve = _decision(RequestStatus.APPROVED, "hr.time_off.approved")
reject = _decision(RequestStatus.REJECTED, "hr.time_off.rejected")


@methods("POST")
@requires("hr.time_off.view")                      # SELF write: cancelling one's own request
@handles
def cancel(request, request_id: int):
    caller = hr_caller(request)
    row = services.cancel(caller, request_id, _body(request), caller.user_id, _can_edit(request))
    audit_change(request, request.person, "hr.time_off.cancelled", id=row.id, employee=row.employee_id)
    return answer(services.request_json(row))


@methods("POST")
@requires("hr.time_off.view")
@handles
def delete_request(request, request_id: int):
    caller = hr_caller(request)
    services.delete_request(caller, request_id, _can_edit(request))
    audit_change(request, request.person, "hr.time_off.deleted", id=request_id)
    return answer({"ok": True})


def _bulk(to: str, event: str):
    @methods("POST")
    @requires("hr.time_off.edit")
    @handles
    def view(request):
        from django.db import transaction
        caller, body = hr_caller(request), _body(request)
        ids = body.get("ids") or []
        if not isinstance(ids, list) or not 1 <= len(ids) <= 100 or not all(str(i).isdigit() for i in ids):
            raise HrError("ids: 1–100 request ids", "validation", 400, {"ids": "range"})
        updated = []
        with transaction.atomic():                 # all or nothing (OQ-time-off-14)
            for rid in ids:
                row = services.decide(caller, int(rid), to, body, caller.user_id)
                audit_change(request, request.person, event, id=row.id, employee=row.employee_id)
                updated.append(services.request_json(row))
        return answer({"updated": updated})
    view.__name__ = "bulk_" + event.rsplit(".", 1)[-1]
    return view


bulk_approve = _bulk(RequestStatus.APPROVED, "hr.time_off.approved")
bulk_reject = _bulk(RequestStatus.REJECTED, "hr.time_off.rejected")


@methods("GET")
@requires("hr.time_off.view")
@handles
def request_history(request, request_id: int):
    return answer({"items": services.history(hr_caller(request), request_id)})


@methods("GET")
@requires("hr.time_off.view")
@handles
def calendar(request):
    return answer(services.calendar(hr_caller(request), request.GET))


# ---------------------------------------------------------------- balances
@methods("GET")
@requires("hr.time_off.view")
@handles
def balances(request):
    year = request.GET.get("year")
    return answer({"items": services.list_balances(hr_caller(request), request.GET.get("employeeId"),
                                                   int(year) if year and year.isdigit() else None)})


@methods("GET")
@requires("hr.time_off.view")
@handles
def balance_events(request):
    return answer({"items": services.list_balance_history(hr_caller(request), request.GET)})


# ---------------------------------------------------------------- settings (section time_off_admin)
@methods("GET")
@requires("hr.time_off.view")
@handles
def types(request):
    return answer({"items": services.list_types(include_disabled=request.GET.get("enabled") != "true")})


@methods("POST")
@requires("hr.time_off_admin.edit")
@handles
def create_type(request):
    row = services.save_type(_body(request))
    audit_change(request, request.person, "hr.time_off.type_created", id=row.id)
    return answer(services.type_json(row), 201)


@methods("POST")
@requires("hr.time_off_admin.edit")
@handles
def update_type(request, type_id: str):
    row = services.save_type(_body(request), services.by_id(LeaveType, type_id))
    audit_change(request, request.person, "hr.time_off.type_updated", id=row.id)
    return answer(services.type_json(row))


@methods("POST")
@requires("hr.time_off_admin.edit")
@handles
def delete_type(request, type_id: str):
    row = services.by_id(LeaveType, type_id)
    services.delete_type(row)
    audit_change(request, request.person, "hr.time_off.type_deleted", id=row.id)
    return answer({"ok": True})


@methods("GET")
@requires("hr.time_off.view")
@handles
def policies(request):
    return answer({"items": services.list_policies(request.GET.get("typeId"))})


@methods("POST")
@requires("hr.time_off_admin.edit")
@handles
def create_policy(request):
    row = services.save_policy(_body(request))
    audit_change(request, request.person, "hr.time_off.policy_created", id=row.id)
    return answer(services.policy_json(row), 201)


@methods("POST")
@requires("hr.time_off_admin.edit")
@handles
def update_policy(request, policy_id: str):
    row = services.save_policy(_body(request), services.by_id(LeavePolicy, policy_id))
    audit_change(request, request.person, "hr.time_off.policy_updated", id=row.id)
    return answer(services.policy_json(row))


@methods("POST")
@requires("hr.time_off_admin.edit")
@handles
def delete_policy(request, policy_id: str):
    from django.utils import timezone
    row = services.by_id(LeavePolicy, policy_id)
    row.deleted_at = timezone.now()
    row.save()
    audit_change(request, request.person, "hr.time_off.policy_deleted", id=row.id)
    return answer({"ok": True})


@methods("GET")
@requires("hr.time_off.view")
@handles
def holidays(request):
    year = request.GET.get("year")
    return answer({"items": services.list_holidays(int(year) if year and year.isdigit() else None)})


@methods("POST")
@requires("hr.time_off_admin.edit")
@handles
def create_holiday(request):
    row = services.save_holiday(_body(request))
    audit_change(request, request.person, "hr.time_off.holiday_created", id=row.id)
    return answer(services.holiday_json(row), 201)


@methods("POST")
@requires("hr.time_off_admin.edit")
@handles
def update_holiday(request, holiday_id: str):
    row = services.save_holiday(_body(request), services.by_id(Holiday, holiday_id, live=False))
    audit_change(request, request.person, "hr.time_off.holiday_updated", id=row.id)
    return answer(services.holiday_json(row))


@methods("POST")
@requires("hr.time_off_admin.edit")
@handles
def delete_holiday(request, holiday_id: str):
    row = services.by_id(Holiday, holiday_id, live=False)
    row.delete()
    audit_change(request, request.person, "hr.time_off.holiday_deleted", id=holiday_id)
    return answer({"ok": True})
