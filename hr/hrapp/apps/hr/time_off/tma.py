"""/api/hr/tma/leave* — leave in the HR bot's Mini App (03.12). Who is asking is attendance/tma.py's (the signed
Telegram initData, matched to the staff list); the rules are services.py's, the same as the cabinet's.

    GET  tma/leave                     the types one may ask for, one's balances this year, one's requests
    POST tma/leave                     {typeId, from, to, note} — a new request of one's OWN (never anyone else's)
    POST tma/leave/<id>/cancel         one's own pending request (or approved, before it starts)
    GET  tma/hr/leave?status=PENDING   HR: the requests they decide (their scope; a manager: direct reports)
    POST tma/hr/leave/<id>/<approve|reject>   {note} — a reason is needed to reject

An employee's calls act as SELF on their own record whatever their web roles (a HR person asking for their own leave
is an employee here too); the HR calls need the Mini App's «hr» role and HrCaller.decides_for.
"""

from __future__ import annotations

from typing import Any, Dict, List

from django.http import HttpRequest

from hrapp.apps.core.http import methods
from hrapp.apps.hr.access import HrCaller, HrError
from hrapp.apps.hr.attendance.tma import TmaCaller, owner_telegram, tma_view
from hrapp.apps.hr.core.models import Scope
from hrapp.runtime.clock import company_date

from . import services
from .models import LeaveBalance, LeaveRequest, LeaveType, RequestStatus

FIELDS = ("typeId", "from", "to", "note")


def _self(who: TmaCaller) -> HrCaller:
    """Only the person themself: SELF on their own record, never the HR scope their web account may have."""
    return HrCaller(who.hr.user_id, who.employee, Scope.SELF, False)


def _row(r: LeaveRequest, today) -> Dict[str, Any]:
    return {"id": r.id, "typeId": r.leave_type_id, "type": r.leave_type.name, "color": r.leave_type.color,
            "from": r.date_from.isoformat(), "to": r.date_to.isoformat(), "days": services.dec(r.total_days),
            "status": r.status, "note": r.note, "decisionComment": r.decision_comment,
            "createdAt": r.created_at.isoformat() if r.created_at else None,
            "canCancel": r.status == RequestStatus.PENDING or (r.status == RequestStatus.APPROVED and r.date_from > today)}


def _hr_row(r: LeaveRequest, today) -> Dict[str, Any]:
    out = _row(r, today)
    p = r.employee
    out.update({"employeeId": p.id, "employee": p.full_name, "job": p.job_title.name if p.job_title_id else "",
                "office": p.office.name if p.office_id else ""})
    return out


@methods("GET", "POST")
@tma_view()
def leave(request: HttpRequest, who: TmaCaller, body: dict) -> dict:
    caller = _self(who)
    if request.method == "POST":
        clean = {k: body.get(k) for k in FIELDS if body.get(k) not in (None, "")}       # never an employeeId
        if not clean.get("typeId"):
            raise HrError("Taʼtil turini tanlang.", "validation", 400, {"typeId": "required"})
        row = services.create_request(caller, clean, who.hr.user_id)
        return {"request": _row(row, company_date())}
    today = company_date()
    types = [{"id": t.id, "name": t.name, "color": t.color, "paid": t.paid}
             for t in LeaveType.objects.filter(deleted_at__isnull=True, enabled=True).order_by("sort_order", "id")]
    balances: List[Dict[str, Any]] = []
    for b in (LeaveBalance.objects.filter(employee=who.employee, period_year=today.year)
              .select_related("leave_type").order_by("leave_type__sort_order", "leave_type_id")):
        if b.leave_type.deleted_at is None:
            balances.append({"typeId": b.leave_type_id, "type": b.leave_type.name, "color": b.leave_type.color,
                             "days": services.dec(b.days), "entitled": services.dec(b.entitled_days),
                             "used": services.dec(b.used_days), "pending": services.dec(b.pending_days)})
    rows = (LeaveRequest.objects.filter(employee=who.employee).select_related("leave_type")
            .order_by("-date_from", "-id")[:40])
    return {"types": types, "balances": balances, "requests": [_row(r, today) for r in rows], "today": today.isoformat()}


@methods("POST")
@tma_view()
def cancel(request: HttpRequest, who: TmaCaller, body: dict, request_id: int) -> dict:
    row = services.cancel(_self(who), request_id, {"reason": str(body.get("reason") or "")[:300]}, who.hr.user_id, False)
    return {"request": _row(row, company_date())}


def _may_decide(who: TmaCaller) -> None:
    """The Mini App's «hr» role is the attendance editor's; deciding leave needs hr.time_off.edit too (or the owner)."""
    if owner_telegram() == who.telegram_id:
        return
    user = who.employee.web_user if who.employee.web_user_id else None
    if user is None or user.status != "active" or not user.principal().can("hr.time_off.edit"):
        raise HrError("Taʼtil soʻrovlarini hal qilish huquqingiz yoʻq.", "forbidden", 403)


@methods("GET")
@tma_view(hr_only=True)
def hr_leave(request: HttpRequest, who: TmaCaller, body: dict) -> dict:
    _may_decide(who)
    status = (request.GET.get("status") or "PENDING").upper()
    qs = (LeaveRequest.objects.filter(employee__in=who.hr.visible()).exclude(employee=who.employee)
          .select_related("leave_type", "employee", "employee__job_title", "employee__office"))
    if status != "ALL":
        if status not in RequestStatus.values:
            raise HrError("unknown status", "validation", 400, {"status": "invalid"})
        qs = qs.filter(status=status)
    today = company_date()
    rows = [r for r in qs.order_by("date_from", "id")[:200] if who.hr.decides_for(r.employee)]
    return {"items": [_hr_row(r, today) for r in rows]}


@methods("POST")
@tma_view(hr_only=True)
def hr_decide(request: HttpRequest, who: TmaCaller, body: dict, request_id: int, action: str) -> dict:
    if action not in ("approve", "reject"):
        raise HrError("not found", "not_found", 404)
    _may_decide(who)
    to = RequestStatus.APPROVED if action == "approve" else RequestStatus.REJECTED
    note = str(body.get("note") or "").strip()[:500]
    if to == RequestStatus.REJECTED and not note:
        raise HrError("Rad etish sababini yozing.", "validation", 400, {"note": "required"})
    row = services.decide(who.hr, request_id, to, {"comment": note}, who.hr.user_id)
    row = LeaveRequest.objects.select_related("leave_type", "employee", "employee__job_title", "employee__office").get(id=row.id)
    return {"request": _hr_row(row, company_date())}
