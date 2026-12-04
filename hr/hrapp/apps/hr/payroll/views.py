"""/api/hr/payroll/* and /api/hr/payslips/* — thin views over payroll/services.py.

Permissions: hr.payroll.view (records of visible employees; HR role is view-only), hr.payroll.edit (record lines,
profiles), hr.payroll_admin.* (settings, cycles, periods: calculate / freeze / mark-paid), hr.bank_info.view (bank name
and the masked account in a profile), hr.bank_info.edit (change bank fields; reveal a full account number, audited). Payslips: the signed-in employee's own only, with hr.pages alone (see payslips()).
Audit detail carries ids and states only: never an amount or an account number.
"""

from __future__ import annotations

from django.http import HttpRequest, HttpResponse

from hrapp.apps.accounts.access import audit_change, forbidden, requires
from hrapp.apps.core.http import BodyError, answer, json_body, methods
from hrapp.apps.hr.access import HrError, hr_caller, refused

from . import services
from .models import PayCycle, PayrollPeriod


def _body(request: HttpRequest) -> dict:
    try:
        return json_body(request)
    except BodyError as exc:
        raise HrError(str(exc) or "bad json", "validation", 400)


# ------------------------------------------------------------------ records
@methods("GET")
@requires("hr.payroll.view")
def payroll_list(request):
    try:
        return answer({"items": services.list_rows(hr_caller(request), request.GET)})
    except HrError as exc:
        return refused(exc)


@methods("GET")
@requires("hr.payroll.view")
def payroll_export(request):
    try:
        text = services.export_csv(hr_caller(request), request.GET)
    except HrError as exc:
        return refused(exc)
    audit_change(request, request.person, "hr.payroll.export", rows=text.count("\n") - 1)
    response = HttpResponse(text, content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = 'attachment; filename="payroll.csv"'
    response["X-Content-Type-Options"] = "nosniff"
    return response


@methods("GET")
@requires("hr.payroll.view")
def employee_detail(request, ref: str):
    try:
        return answer(services.employee_detail(hr_caller(request), ref, request.GET, bank=request.person.can("hr.bank_info.view")))
    except HrError as exc:
        return refused(exc)


@methods("POST")
@requires("hr.payroll.edit")
def employee_profile(request, ref: str):
    try:
        out = services.save_profile(hr_caller(request), ref, _body(request), may_bank=request.person.can("hr.bank_info.edit"),
                                    actor=request.person.username or request.person.name or request.person.realm)
    except HrError as exc:
        return refused(exc)
    audit_change(request, request.person, "hr.payroll.profile", employee=out["id"])
    return answer(out)


@methods("GET")
@requires("hr.bank_info.edit")
def employee_bank(request, ref: str):
    """Reveal of the full account number (D2): hr.bank_info.edit and an audit row with the employee id only."""
    try:
        out = services.reveal_bank(hr_caller(request), ref)
    except HrError as exc:
        return refused(exc)
    audit_change(request, request.person, "hr.payroll.bank_reveal", employee=out["id"])
    return answer(out)


@methods("GET")
@requires("hr.payroll.view")
def records(request):
    try:
        caller = hr_caller(request)
        return answer({"items": [services.record_json(r) for r in services.records_in(caller, request.GET)]})
    except HrError as exc:
        return refused(exc)


@methods("GET", "POST")
@requires("hr.payroll.view")
def record(request, record_id: int):
    caller = hr_caller(request)
    try:
        if request.method == "GET":
            return answer(services.record_json(services.get_record(caller, record_id)))
        if not request.person.can("hr.payroll.edit"):
            return forbidden(request, "hr.payroll.edit")
        out = services.update_record(caller, record_id, _body(request))
    except HrError as exc:
        return refused(exc)
    audit_change(request, request.person, "hr.payroll.record", id=record_id, period=out["periodId"])
    return answer(out)


# ------------------------------------------------------------------ settings and cycles (payroll_admin)
@methods("GET", "POST")
@requires("hr.payroll_admin.view")
def settings(request):
    if request.method == "GET":
        return answer(services.settings_json(services.settings_row()))
    if not request.person.can("hr.payroll_admin.edit"):
        return forbidden(request, "hr.payroll_admin.edit")
    try:
        out = services.update_settings(_body(request))
    except HrError as exc:
        return refused(exc)
    audit_change(request, request.person, "hr.payroll.settings")
    return answer(out)


@methods("GET", "POST")
@requires("hr.payroll_admin.view")
def pay_cycles(request):
    if request.method == "GET":
        return answer({"items": [services.cycle_json(c) for c in PayCycle.objects.all()]})
    if not request.person.can("hr.payroll_admin.edit"):
        return forbidden(request, "hr.payroll_admin.edit")
    try:
        out = services.create_cycle(_body(request))
    except HrError as exc:
        return refused(exc)
    audit_change(request, request.person, "hr.payroll.cycle_created", id=out["id"])
    return answer(out, 201)


@methods("POST")
@requires("hr.payroll_admin.edit")
def pay_cycle(request, cycle_id: int):
    try:
        out = services.update_cycle(cycle_id, _body(request))
    except HrError as exc:
        return refused(exc)
    audit_change(request, request.person, "hr.payroll.cycle_updated", id=cycle_id)
    return answer(out)


@methods("POST")
@requires("hr.payroll_admin.edit")
def pay_cycle_delete(request, cycle_id: int):
    try:
        services.delete_cycle(cycle_id)
    except HrError as exc:
        return refused(exc)
    audit_change(request, request.person, "hr.payroll.cycle_deleted", id=cycle_id)
    return answer({"ok": True})


# ------------------------------------------------------------------ periods (the state machine)
@methods("GET", "POST")
@requires("hr.payroll_admin.view")
def periods(request):
    if request.method == "GET":
        return answer({"items": [services.period_json(p) for p in PayrollPeriod.objects.all()]})
    if not request.person.can("hr.payroll_admin.edit"):
        return forbidden(request, "hr.payroll_admin.edit")
    try:
        period = services.create_period(_body(request))
    except HrError as exc:
        return refused(exc)
    audit_change(request, request.person, "hr.payroll.period_created", id=period.id)
    return answer(services.period_json(period), 201)


@methods("POST")
@requires("hr.payroll_admin.edit")
def period_delete(request, period_id: int):
    """A mistyped open period removed (P8, 18.11), journaled: audit `hr.payroll.period_deleted` with its dates, status
    and counts — never an amount."""
    try:
        info = services.delete_period(period_id)
    except HrError as exc:
        return refused(exc)
    audit_change(request, request.person, "hr.payroll.period_deleted", **info)
    return answer({"ok": True, **info})


@methods("POST")
@requires("hr.payroll_admin.edit")
def period_action(request, period_id: int, action: str):
    try:
        period = services.transition(period_id, action)
    except HrError as exc:
        return refused(exc)
    audit_change(request, request.person, f"hr.payroll.period_{action.replace('-', '_')}", id=period_id, status=period.status)
    return answer(services.period_json(period))


# ------------------------------------------------------------------ payslips (own only)
@methods("GET")
@requires("hr.pages")
def payslips(request):
    """The caller's own payslips: SELF scope on purpose, whatever the role's scope (an HR user reads records, not
    others' payslips). Needs only hr.pages: the payroll section is closed to the Employee and Manager roles, yet
    everyone reads their own payslips (SECURITY_REQUIREMENTS.md §3.4 row 11, §3.5)."""
    try:
        return answer({"items": [services.payslip_json(s) for s in services.own_payslips(hr_caller(request), request.GET)]})
    except HrError as exc:
        return refused(exc)


@methods("GET")
@requires("hr.pages")
def payslip_years(request):
    return answer({"items": services.payslip_years(hr_caller(request))})


@methods("GET")
@requires("hr.pages")
def payslip(request, slip_id: int):
    try:
        return answer(services.payslip_json(services.own_payslip(hr_caller(request), slip_id)))
    except HrError as exc:
        return refused(exc)
