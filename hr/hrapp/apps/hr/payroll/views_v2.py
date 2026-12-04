"""/api/hr/payroll/* payroll v2 routes (2026-11-17) and /api/hr/finance/mcp — thin views over v2.py and finance_mcp.py.

Permissions: hr.payroll.view reads (within the caller's scope), hr.payroll.edit adds fine/bonus events from the
catalog, advances and sales; hr.payroll_admin.view/.edit the catalog, the rules, typed fines and bonuses, corrections of
closed months and the finance token. Cancelling an event takes the rights of making it (v2.may_cancel). The finance MCP
takes no session: its own bearer token (finance_mcp.py). Audit rows carry ids and counts, never amounts; refused MCP
calls are written at most REFUSALS_PER_MINUTE a minute per address, the rest counted in one row.
"""

from __future__ import annotations

import json
import re
import threading
import time
from urllib.parse import quote

from django.http import HttpRequest, HttpResponse
from django.views.decorators.csrf import csrf_exempt

from hrapp.apps.accounts.access import audit_change, forbidden, requires
from hrapp.apps.core.http import BodyError, answer, json_body, methods
from hrapp.apps.core.middleware import accepts_upload
from hrapp.apps.hr.access import HrError, hr_caller, refused

from . import finance_mcp, v2

SALES_UPLOAD_LIMIT = 10 * 1024 * 1024 + 64 * 1024          # 10 MB of file + the form around it (the page says 10 MB)
XLSX_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _body(request: HttpRequest) -> dict:
    try:
        body = json_body(request)
    except BodyError as exc:
        raise HrError(str(exc) or "bad json", "validation", 400)
    if not isinstance(body, dict):
        raise HrError("object expected", "validation", 400)
    return body


def _actor(request: HttpRequest) -> str:
    p = request.person
    return p.username or p.name or p.realm


def _run(fn):
    try:
        return fn()
    except HrError as exc:
        return refused(exc)


# ------------------------------------------------------------------ catalog and roles
@methods("GET", "POST")
@requires("hr.payroll.view")
def adjustment_types(request):
    if request.method == "GET":
        return answer({"items": v2.list_types()})
    if not request.person.can("hr.payroll_admin.edit"):
        return forbidden(request, "hr.payroll_admin.edit")

    def go():
        out = v2.save_type(_body(request))
        audit_change(request, request.person, "hr.payroll.adjustment_type_created", id=out["id"])
        return answer(out, 201)
    return _run(go)


@methods("POST")
@requires("hr.payroll_admin.edit")
def adjustment_type(request, type_id: int):
    def go():
        out = v2.save_type(_body(request), type_id)
        audit_change(request, request.person, "hr.payroll.adjustment_type_updated", id=type_id)
        return answer(out)
    return _run(go)


@methods("POST")
@requires("hr.payroll_admin.edit")
def adjustment_type_delete(request, type_id: int):
    def go():
        out = v2.delete_type(type_id)
        audit_change(request, request.person, "hr.payroll.adjustment_type_deleted", id=type_id, deactivated=out["deactivated"])
        return answer(out)
    return _run(go)


@methods("GET")
@requires("hr.payroll.view")
def people(request):
    return answer({"items": v2.list_people(hr_caller(request))})


@methods("GET")
@requires("hr.payroll_admin.view")
def roles(request):
    return answer({"items": v2.list_roles()})


# ------------------------------------------------------------------ events and corrections
@methods("GET", "POST")
@requires("hr.payroll.view")
def adjustments(request):
    caller = hr_caller(request)
    if request.method == "GET":
        return _run(lambda: answer({"items": v2.list_adjustments(caller, request.GET)}))
    if not request.person.can("hr.payroll.edit"):
        return forbidden(request, "hr.payroll.edit")

    def go():
        out = v2.create_adjustment(caller, _body(request), roles=request.person.roles, actor=_actor(request),
                                   may_admin=request.person.can("hr.payroll_admin.edit"))
        audit_change(request, request.person, "hr.payroll.adjustment_created", id=out["id"], employee=out["employeeId"],
                     period=out["periodId"], kind=out["kind"])
        return answer(out, 201)
    return _run(go)


@methods("POST")
@requires("hr.payroll.edit")
def adjustment_cancel(request, adj_id: int):
    def go():
        out = v2.cancel_adjustment(hr_caller(request), adj_id, roles=request.person.roles,
                                   may_admin=request.person.can("hr.payroll_admin.edit"))
        audit_change(request, request.person, "hr.payroll.adjustment_cancelled", id=adj_id, employee=out["employeeId"], period=out["periodId"])
        return answer(out)
    return _run(go)


@methods("POST")
@requires("hr.payroll_admin.edit")
def corrections(request):
    def go():
        out = v2.create_correction(hr_caller(request), _body(request), actor=_actor(request))
        audit_change(request, request.person, "hr.payroll.correction_created", id=out["id"], employee=out["employeeId"],
                     period=out["periodId"], corrects=out["correctsPeriodId"])
        return answer(out, 201)
    return _run(go)


# ------------------------------------------------------------------ advances and debts
@methods("GET", "POST")
@requires("hr.payroll.view")
def advances(request):
    caller = hr_caller(request)
    if request.method == "GET":
        return _run(lambda: answer({"items": v2.list_advances(caller, request.GET)}))
    if not request.person.can("hr.payroll.edit"):
        return forbidden(request, "hr.payroll.edit")

    def go():
        out = v2.create_advance(caller, _body(request), actor=_actor(request))
        audit_change(request, request.person, "hr.payroll.advance_created", id=out["id"], employee=out["employeeId"], kind=out["kind"])
        return answer(out, 201)
    return _run(go)


@methods("POST")
@requires("hr.payroll.edit")
def advance(request, adv_id: int):
    def go():
        out = v2.update_advance(hr_caller(request), adv_id, _body(request))
        audit_change(request, request.person, "hr.payroll.advance_updated", id=adv_id, employee=out["employeeId"])
        return answer(out)
    return _run(go)


@methods("POST")
@requires("hr.payroll.edit")
def advance_cancel(request, adv_id: int):
    def go():
        out = v2.cancel_advance(hr_caller(request), adv_id)
        audit_change(request, request.person, "hr.payroll.advance_cancelled", id=adv_id, employee=out["employeeId"])
        return answer(out)
    return _run(go)


# ------------------------------------------------------------------ sales
@methods("POST")
@requires("hr.payroll.edit")
@accepts_upload(SALES_UPLOAD_LIMIT)
def sales_import(request):
    def go():
        out = v2.import_sales(hr_caller(request), request.FILES.get("file"), request.POST, actor=_actor(request))
        if out["saved"]:
            audit_change(request, request.person, "hr.payroll.sales_imported", id=out["importId"], rows=out["rows"],
                         matched=len(out["matched"]), unmatched=len(out["unmatched"]), refused=len(out["refused"]), months=out["months"])
        return answer(out)
    return _run(go)


@methods("GET")
@requires("hr.payroll.view")
def sales(request):
    return _run(lambda: answer({"items": v2.list_sales(hr_caller(request), request.GET)}))


# ------------------------------------------------------------------ rules
@methods("GET", "POST")
@requires("hr.payroll_admin.view")
def rules(request):
    if request.method == "GET":
        return answer(v2.rules_json())
    if not request.person.can("hr.payroll_admin.edit"):
        return forbidden(request, "hr.payroll_admin.edit")

    def go():
        body = _body(request)
        out = v2.save_rules(body)
        audit_change(request, request.person, "hr.payroll.rules", changed=sorted(k for k in body if k in ("sales", "kpiTiers", "seniority", "lateness")))
        return answer(out)
    return _run(go)


# ------------------------------------------------------------------ a period's summary, the archive
@methods("GET")
@requires("hr.payroll.view")
def period_summary(request, period_id: int):
    return _run(lambda: answer(v2.period_summary(hr_caller(request), period_id)))


@methods("GET")
@requires("hr.payroll.view")
def archive(request):
    return _run(lambda: answer({"items": v2.archive_list(hr_caller(request))}))


@methods("GET")
@requires("hr.payroll.view")
def archive_detail(request, period_id: int):
    return _run(lambda: answer(v2.archive_detail(hr_caller(request), period_id)))


@methods("GET")
@requires("hr.payroll.view")
def archive_export(request, period_id: int):
    try:
        data, name, rows = v2.archive_xlsx(hr_caller(request), period_id)
    except HrError as exc:
        return refused(exc)
    audit_change(request, request.person, "hr.payroll.archive_export", period=period_id, rows=rows)
    response = HttpResponse(data, content_type=XLSX_TYPE)
    response["Content-Disposition"] = f"attachment; filename*=UTF-8''{quote(name)}"
    response["X-Content-Type-Options"] = "nosniff"
    return response


# ------------------------------------------------------------------ the finance MCP: its settings, then the endpoint
def _mcp_url(request: HttpRequest) -> str:
    return request.build_absolute_uri(finance_mcp.PATH)


@methods("GET")
@requires("hr.payroll_admin.view")
def finance_mcp_state(request):
    return answer(finance_mcp.state(_mcp_url(request)))


@methods("POST")
@requires("hr.payroll_admin.edit")
def finance_mcp_token(request):
    """Generate, set or clear the token (HR_FINANCE_MCP_TOKEN in the company's .env). A generated token is in this
    answer once; afterwards only its fingerprint is ever shown."""
    try:
        token, done = finance_mcp.set_token(_body(request))
    except HrError as exc:
        return refused(exc)
    except ValueError as exc:
        if str(exc) == "no_company":
            return answer({"error": "no company folder to keep the token in", "code": "state"}, 409)
        return answer({"error": f"token: {finance_mcp.MIN_TOKEN}–{finance_mcp.MAX_TOKEN} printable characters, no spaces or quotes",
                       "code": "validation", "fields": {"token": "format"}}, 400)
    out = finance_mcp.state(_mcp_url(request))
    audit_change(request, request.person, f"hr.payroll.finance_token_{done}", fingerprint=out["fingerprint"])
    if token:
        out["token"] = token
    return answer(out)


def _mcp_audit(request: HttpRequest, kind: str, **detail) -> None:
    import sys
    from hrapp.apps.accounts.managers import audit
    from hrapp.apps.accounts.models import WebUser
    try:
        audit(kind, WebUser.objects.db, **dict(detail, user="finance-mcp", ip=getattr(request, "client_ip", None)))
    except Exception as exc:  # noqa: BLE001
        sys.stderr.write(f"hr finance mcp: audit {kind} not written: {exc}\n")


REFUSALS_PER_MINUTE = 5
_refusals: dict = {}                                    # address -> [minute, written, not written]
_refusals_lock = threading.Lock()


def _minute() -> int:
    return int(time.time() // 60)


def _refusal_audit(request: HttpRequest, **detail) -> None:
    """A refused call is written to the journal at most REFUSALS_PER_MINUTE times a minute per address; the ones over
    it are counted, and the count is written once (`hr.finance_mcp.refused_more`) with that address's next refusal.
    Someone knocking with wrong tokens fills nothing; nobody gets in either way (finance_mcp.check)."""
    ip = str(getattr(request, "client_ip", None) or "-")
    minute = _minute()
    with _refusals_lock:
        slot = _refusals.get(ip)
        missed = 0
        if slot is None or slot[0] != minute:
            missed = slot[2] if slot else 0
            if len(_refusals) >= 1000:                   # forget the addresses of earlier minutes
                for key in [k for k, v in _refusals.items() if v[0] != minute]:
                    del _refusals[key]
            slot = _refusals[ip] = [minute, 0, 0]
        write = slot[1] < REFUSALS_PER_MINUTE
        slot[1 if write else 2] += 1
    if missed:
        _mcp_audit(request, "hr.finance_mcp.refused_more", count=missed)
    if write:
        _mcp_audit(request, "hr.finance_mcp.refused", **detail)


@csrf_exempt                    # no session and no cookie: the bearer token is the whole of its sign-in
def finance_mcp_endpoint(request):
    if request.method != "POST":
        response = answer({"error": "POST a JSON-RPC message"}, 405)
        response["Allow"] = "POST"
        return response
    ok, print_ = finance_mcp.check(request.META.get("HTTP_AUTHORIZATION", ""))
    if not ok:
        _refusal_audit(request, reason="token" if print_ else "no_token", fingerprint=print_)
        response = answer({"jsonrpc": "2.0", "id": None, "error": {"code": -32001, "message": "unauthorized"}}, 401)
        response["WWW-Authenticate"] = 'Bearer realm="hr-finance"'
        return response
    try:
        message = json.loads(request.body or b"null")
    except ValueError:
        _mcp_audit(request, "hr.finance_mcp.invalid", fingerprint=print_)
        return answer({"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "parse error"}}, 400)
    reply, audit = finance_mcp.handle(message, actor=f"moliya-mcp:{print_ or '-'}")
    tool = re.sub(r"[^a-z0-9_]", "_", str(audit.get("tool") or "call").lower())[:40]
    _mcp_audit(request, f"hr.finance_mcp.{tool}", fingerprint=print_, **audit)
    if reply is None:
        return HttpResponse(status=202)
    return answer(reply)
