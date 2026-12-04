"""/api/hr/payroll/sheet* — the month's payroll sheet (sheet.py): read, own columns, bonuses from the row, closing the
month, and the archive's edit requests that finance decides.

Who: reading takes hr.payroll.view (HR, within its scope) or hr.payroll_finance.view (finance, read-only); every change
of an open month, closing it, asking to change a closed one and changing it once approved take hr.payroll.edit; the
default KPI percent takes hr.payroll_admin.edit; approving or rejecting a request takes hr.payroll_finance.edit, never
by the one who asked. Anyone else gets 403 (an employee included). Audit rows carry ids and counts, never amounts.
"""

from __future__ import annotations

from urllib.parse import quote

from django.http import HttpRequest, HttpResponse

from hrapp.apps.accounts.access import audit_change, forbidden, requires
from hrapp.apps.core.http import answer, methods
from hrapp.apps.hr.access import HrError, hr_caller, refused

from . import sheet, sheet_export
from .views_v2 import _actor, _body

READ = ("hr.payroll.view", "hr.payroll_finance.view")


def _may_read(request: HttpRequest):
    p = request.person
    if not any(p.can(k) for k in READ):
        return forbidden(request, READ[0])
    return None


def _run(fn):
    try:
        return fn()
    except HrError as exc:
        return refused(exc)


def _filters(request: HttpRequest) -> dict:
    return {k: request.GET.get(k, "") for k in sheet.FILTERS}


@methods("GET")
@requires(None)
def sheet_view(request):
    if (r := _may_read(request)) is not None:
        return r
    return _run(lambda: answer(sheet.sheet(hr_caller(request), sheet.parse_month(request.GET.get("month") or _this_month()), _filters(request))))


@methods("GET")
@requires(None)
def export(request):
    """The month's sheet as .xlsx, with the page's filters and the caller's scope (owner 20.11). Reads only."""
    if (r := _may_read(request)) is not None:
        return r

    def run():
        month = sheet.parse_month(request.GET.get("month") or _this_month())
        body, name, rows = sheet_export.build(hr_caller(request), month, _filters(request), request.GET.get("lang") or "uz")
        audit_change(request, request.person, "hr.payroll.sheet_export", month=month.strftime("%Y-%m"), rows=rows)
        resp = HttpResponse(body, content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        resp["Content-Disposition"] = f"attachment; filename=\"ish-haqi.xlsx\"; filename*=UTF-8''{quote(name)}"
        return resp

    return _run(run)


def _this_month() -> str:
    return sheet._today().strftime("%Y-%m")


@methods("POST")
@requires("hr.payroll.edit")
def config(request):
    def go():
        body = _body(request)
        out = sheet.save_config(body, _actor(request), request.person.can("hr.payroll_admin.edit"))
        audit_change(request, request.person, "hr.payroll.sheet_config", changed=sorted(k for k in body if k in ("hidden", "customColumns", "order", "kpiPercent")))
        return answer(out)
    return _run(go)


@methods("POST")
@requires("hr.payroll.edit")
def formula_check(request):
    def go():
        body = _body(request)
        month = sheet.parse_month(body["month"]) if body.get("month") else None
        return answer(sheet.check_formula(body.get("formula"), body.get("customColumns"), month, body.get("column")))
    return _run(go)


@methods("POST")
@requires("hr.payroll.edit")
def bonus(request):
    def go():
        body = _body(request)
        out = sheet.add_bonus(hr_caller(request), sheet.parse_month(body.get("month")), body, _actor(request))
        audit_change(request, request.person, "hr.payroll.sheet_bonus", bonus=out["id"], employee=body.get("employeeId"))
        return answer(out, 201)
    return _run(go)


@methods("POST")
@requires("hr.payroll.edit")
def bonus_cancel(request, bonus_id: int):
    def go():
        out = sheet.cancel_bonus(hr_caller(request), bonus_id, _actor(request))
        audit_change(request, request.person, "hr.payroll.sheet_bonus_cancel", bonus=bonus_id)
        return answer(out)
    return _run(go)


@methods("POST")
@requires("hr.payroll.edit")
def cell(request):
    def go():
        body = _body(request)
        out = sheet.set_cell(hr_caller(request), sheet.parse_month(body.get("month")), body, _actor(request))
        audit_change(request, request.person, "hr.payroll.sheet_cell", employee=body.get("employeeId"), column=str(body.get("column"))[:40])
        return answer(out)
    return _run(go)


@methods("POST")
@requires("hr.payroll.edit")
def cards_import(request):
    def go():
        body = _body(request)
        out = sheet.import_cards(hr_caller(request), sheet.parse_month(body.get("month")), body.get("items"), _actor(request))
        audit_change(request, request.person, "hr.payroll.sheet_cards", rows=out["imported"])
        return answer(out)
    return _run(go)


@methods("GET")
@requires("hr.payroll.edit")
def close_preview(request):
    return _run(lambda: answer(sheet.close_preview(sheet.parse_month(request.GET.get("month") or _this_month()))))


@methods("POST")
@requires("hr.payroll.edit")
def close(request):
    def go():
        body = _body(request)
        out = sheet.close_month(sheet.parse_month(body.get("month")), body, _actor(request))
        audit_change(request, request.person, "hr.payroll.sheet_close", month=out["month"], rows=out["count"])
        return answer(out)
    return _run(go)


@methods("GET")
@requires(None)
def months(request):
    if (r := _may_read(request)) is not None:
        return r
    return _run(lambda: answer({"items": sheet.months_list(with_open=request.GET.get("open") == "1")}))


@methods("GET", "POST")
@requires(None)
def requests(request):
    if request.method == "GET":
        if (r := _may_read(request)) is not None:
            return r
        month = request.GET.get("month")
        return _run(lambda: answer({"items": sheet.requests_list(sheet.parse_month(month) if month else None, request.GET.get("status") or None)}))
    if not request.person.can("hr.payroll.edit"):
        return forbidden(request, "hr.payroll.edit")

    def go():
        body = _body(request)
        out = sheet.request_edit(sheet.parse_month(body.get("month")), body, _actor(request))
        audit_change(request, request.person, "hr.payroll.sheet_edit_request", request_id=out["id"], month=out["month"])
        return answer(out, 201)
    return _run(go)


@methods("POST")
@requires("hr.payroll_finance.edit")
def decide(request, request_id: int):
    def go():
        out = sheet.decide(request_id, _body(request), _actor(request))
        audit_change(request, request.person, "hr.payroll.sheet_edit_decision", request_id=request_id, status=out["status"])
        return answer(out)
    return _run(go)


@methods("POST")
@requires("hr.payroll.edit")
def finish(request):
    def go():
        body = _body(request)
        out = sheet.finish_edit(sheet.parse_month(body.get("month")), _actor(request))
        audit_change(request, request.person, "hr.payroll.sheet_edit_finish", request_id=out["id"])
        return answer(out)
    return _run(go)


@methods("GET")
@requires(None)
def changes(request):
    if (r := _may_read(request)) is not None:
        return r
    month = request.GET.get("month")
    return _run(lambda: answer({"items": sheet.changes_list(sheet.parse_month(month) if month else None)}))
