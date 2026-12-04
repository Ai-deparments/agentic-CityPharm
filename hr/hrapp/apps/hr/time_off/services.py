"""Time-off business rules: the request state machine, the balance ledger and its cache, and the JSON shapes the UI's
`features/time-off/api/time-off-api.ts` reads. Views stay thin and call these."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any, Optional

from django.db import transaction
from django.db.models import Q, Sum
from django.utils import timezone

from hrapp.apps.hr.access import HrCaller, HrError
from hrapp.apps.hr.core.models import EmployeeProfile, Office
from hrapp.apps.hr.tuzilma import manba
from hrapp.runtime.clock import company_date

from .models import (AccrualFrequency, AssignDate, BalanceEvent, BalanceEventType, DurationAllowed, Holiday, LeaveBalance,
                     LeavePolicy, LeaveRequest, LeaveRequestEvent, LeaveType, LeaveUnit, RequestStatus)

# PENDING → APPROVED | REJECTED | CANCELLED; APPROVED → CANCELLED (DOMAIN_MODEL §3). Anything else is a 409 `state`.
TRANSITIONS = {
    RequestStatus.PENDING: {RequestStatus.APPROVED, RequestStatus.REJECTED, RequestStatus.CANCELLED},
    RequestStatus.APPROVED: {RequestStatus.CANCELLED},
    RequestStatus.REJECTED: set(),
    RequestStatus.CANCELLED: set(),
}
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
ASSIGN_DATE_LABEL = {AssignDate.JOIN: "Upon join date", AssignDate.PROBATION: "After probation", AssignDate.YEAR_START: "Start of the year"}
ACCRUAL_LABEL = {AccrualFrequency.YEARLY: "Yearly", AccrualFrequency.MONTHLY: "Monthly"}
DURATION_LABEL = {DurationAllowed.HOURLY: "hourly", DurationAllowed.HALF_DAY: "half_day", DurationAllowed.FULL_DAY: "full_day"}
EVENT_LABEL = {BalanceEventType.TAKE_TIME_OFF: "Take Time Off", BalanceEventType.ACCRUAL: "Accrual",
               BalanceEventType.CARRY_OVER: "Carry Over", BalanceEventType.ADJUSTMENT: "Adjustment"}


def _rev(mapping: dict) -> dict:
    return {v: k for k, v in mapping.items()}


# ---------------------------------------------------------------- parsing
def parse_date(value: Any, field: str) -> date:
    try:
        return date.fromisoformat(str(value))
    except (TypeError, ValueError):
        raise HrError(f"{field}: a date yyyy-mm-dd is needed", "validation", 400, {field: "invalid"}) from None


def inclusive_days(start: date, end: date) -> Decimal:
    """What the UI's `inclusiveDays` shows: calendar days from `start` to `end`, both included."""
    return Decimal((end - start).days + 1)


def num(value: Any, field: str, default: Optional[Decimal] = None) -> Decimal:
    if value is None and default is not None:
        return default
    try:
        return Decimal(str(value))
    except Exception:
        raise HrError(f"{field}: a number is needed", "validation", 400, {field: "invalid"}) from None


def enum_in(value: Any, labels: dict, field: str, default: str) -> str:
    """Accepts either the UI label ("Upon join date") or the enum value ("UPON_JOIN_DATE")."""
    if value in (None, ""):
        return default
    if value in labels:
        return value
    key = _rev(labels).get(value)
    if key is None:
        raise HrError(f"{field}: unknown value", "validation", 400, {field: "invalid"})
    return key


def dec(value: Decimal) -> float | int:
    f = float(value)
    return int(f) if f.is_integer() else f


def _emp_ref(profile: Optional[EmployeeProfile]) -> Any:
    if profile is None:
        return None
    return profile.legacy_id or profile.id


# ---------------------------------------------------------------- shapes the UI reads
def request_json(r: LeaveRequest, mark: Optional[dict] = None) -> dict:
    """A request; `source` odoo (an hr.leave: read-only here, decided in Odoo) | manual — tuzilma/manba.py."""
    m = mark if mark is not None else manba.mark("leave", r.id)
    return {
        "id": r.id, "legacyId": r.legacy_id,
        "employeeId": _emp_ref(r.employee), "employeePk": r.employee_id, "employeeName": r.employee.full_name,
        "typeId": r.leave_type.legacy_id or r.leave_type_id, "typePk": r.leave_type_id,
        "from": r.date_from.isoformat(), "to": r.date_to.isoformat(), "totalDays": dec(r.total_days),
        "attachmentName": r.attachment_name, "status": r.status, "note": r.note,
        "assigneeId": _emp_ref(r.assignee), "createdAt": r.created_at.date().isoformat() if r.created_at else None,
        "decidedById": r.decided_by_id, "decidedAt": r.decided_at.isoformat() if r.decided_at else None,
        "decisionComment": r.decision_comment,
        "source": m["source"], "locked": m["locked"], "odooArchived": m["odooArchived"],
    }


def event_json(e: LeaveRequestEvent) -> dict:
    return {"id": e.id, "requestId": e.request_id, "from": e.from_status, "to": e.to_status, "byId": e.by_id,
            "at": e.at.isoformat() if e.at else None, "comment": e.comment}


def type_json(t: LeaveType, mark: Optional[dict] = None) -> dict:
    m = mark if mark is not None else manba.mark("leave_type", t.id)
    return {"id": t.id, "legacyId": t.legacy_id, "name": t.name, "color": t.color, "paid": t.paid,
            "unit": t.unit.lower(), "enabled": t.enabled, "requiresApproval": t.requires_approval,
            "source": m["source"], "locked": m["locked"], "odooArchived": m["odooArchived"]}


def _request_rows(rows) -> list[dict]:
    rows = list(rows)
    marks = manba.marks("leave", [r.id for r in rows])
    return [request_json(r, marks[r.id]) for r in rows]


def policy_json(p: LeavePolicy) -> dict:
    return {"id": p.id, "legacyId": p.legacy_id, "name": p.name, "typeId": p.leave_type.legacy_id or p.leave_type_id,
            "typePk": p.leave_type_id, "description": p.description, "eligibility": p.eligibility,
            "assignDate": ASSIGN_DATE_LABEL[p.assign_date], "accrualFrequency": ACCRUAL_LABEL[p.accrual_frequency],
            "entitlement": dec(p.entitlement_days), "maxCarryOver": dec(p.max_carry_over_days),
            "maxBalance": dec(p.max_balance_days) if p.max_balance_days is not None else None,
            "carryOverMonth": MONTHS[p.carry_over_month - 1], "carryOverDay": p.carry_over_day,
            "durationAllowed": DURATION_LABEL[p.duration_allowed]}


def holiday_json(h: Holiday) -> dict:
    return {"id": h.id, "legacyId": h.legacy_id, "name": h.name, "from": h.date_from.isoformat(), "to": h.date_to.isoformat(),
            "officeId": h.office_id}


def balance_json(b: LeaveBalance) -> dict:
    return {"id": b.id, "legacyId": b.legacy_id, "employeeId": _emp_ref(b.employee), "typeId": b.leave_type.legacy_id or b.leave_type_id,
            "typePk": b.leave_type_id, "periodYear": b.period_year, "days": dec(b.days), "entitled": dec(b.entitled_days),
            "used": dec(b.used_days), "pending": dec(b.pending_days), "description": b.description}


def balance_event_json(e: BalanceEvent) -> dict:
    return {"id": e.id, "legacyId": e.legacy_id, "employeeId": _emp_ref(e.employee), "date": e.event_date.isoformat(),
            "event": EVENT_LABEL[e.event], "typeId": e.leave_type.legacy_id or e.leave_type_id, "typePk": e.leave_type_id,
            "changedByName": e.changed_by.full_name if e.changed_by else "Office", "changedById": _emp_ref(e.changed_by),
            "changeDays": dec(e.change_days), "requestId": e.request_id, "note": e.note}


# ---------------------------------------------------------------- lookups within scope
def visible_employee(caller: HrCaller, ref: Any) -> EmployeeProfile:
    """An employee by id or legacy id, only within the caller's scope (else 404: the blueprint rule)."""
    qs = caller.visible()
    found = qs.filter(id=ref).first() if str(ref).isdigit() else qs.filter(legacy_id=str(ref)).first()
    if found is None:
        raise HrError("not found", "not_found", 404)
    return found


def self_employee(caller: HrCaller) -> EmployeeProfile:
    if caller.employee is None:
        raise HrError("this account is not linked to an employee", "forbidden", 403)
    return caller.employee


def leave_type(ref: Any) -> LeaveType:
    qs = LeaveType.objects.filter(deleted_at__isnull=True)
    found = qs.filter(id=ref).first() if str(ref).isdigit() else qs.filter(legacy_id=str(ref)).first()
    if found is None:
        raise HrError("typeId: unknown leave type", "validation", 400, {"typeId": "unknown"})
    return found


def _own(caller: HrCaller, employee: EmployeeProfile) -> bool:
    return caller.employee is not None and employee.id == caller.employee.id


def _others(caller: HrCaller, row: "LeaveRequest", can_edit: bool) -> None:
    """A request that is not the caller's own is changed only with `.edit` and only for someone the caller decides for
    (HR: anyone in scope; a manager: a direct report). Otherwise it is as if it were not there."""
    if not _own(caller, row.employee) and not (can_edit and caller.decides_for(row.employee)):
        raise HrError("not found", "not_found", 404)


def visible_request(caller: HrCaller, request_id: int) -> LeaveRequest:
    found = (LeaveRequest.objects.select_related("employee", "leave_type", "assignee")
             .filter(id=request_id, employee__in=caller.visible()).first())
    if found is None:
        raise HrError("not found", "not_found", 404)
    return found


# ---------------------------------------------------------------- balances
def recompute_balance(employee: EmployeeProfile, lt: LeaveType, year: int) -> LeaveBalance:
    events = BalanceEvent.objects.filter(employee=employee, leave_type=lt, period_year=year)
    total = events.aggregate(s=Sum("change_days"))["s"] or Decimal(0)
    entitled = events.filter(event__in=[BalanceEventType.ACCRUAL, BalanceEventType.CARRY_OVER]).aggregate(s=Sum("change_days"))["s"] or Decimal(0)
    used = -(events.filter(event=BalanceEventType.TAKE_TIME_OFF).aggregate(s=Sum("change_days"))["s"] or Decimal(0))
    pending = (LeaveRequest.objects.filter(employee=employee, leave_type=lt, status=RequestStatus.PENDING, date_from__year=year)
               .aggregate(s=Sum("total_days"))["s"] or Decimal(0))
    policy = LeavePolicy.objects.filter(leave_type=lt, deleted_at__isnull=True).order_by("id").first()
    balance, _ = LeaveBalance.objects.update_or_create(
        employee=employee, leave_type=lt, period_year=year,
        defaults={"days": total, "entitled_days": entitled, "used_days": used, "pending_days": pending,
                  "description": policy.description if policy else ""})
    return balance


def post_event(employee: EmployeeProfile, lt: LeaveType, event: str, change: Decimal, on: date, *, changed_by=None,
               request: Optional[LeaveRequest] = None, note: str = "", legacy_id: Optional[str] = None) -> BalanceEvent:
    row = BalanceEvent.objects.create(employee=employee, leave_type=lt, event_date=on, event=event, change_days=change,
                                      changed_by=changed_by, request=request, note=note, period_year=on.year, legacy_id=legacy_id)
    recompute_balance(employee, lt, on.year)
    return row


def list_balances(caller: HrCaller, employee_ref: Any = None, year: Optional[int] = None) -> list[dict]:
    employee = visible_employee(caller, employee_ref) if employee_ref else self_employee(caller)
    qs = LeaveBalance.objects.select_related("employee", "leave_type").filter(employee=employee)
    if year:
        qs = qs.filter(period_year=year)
    return [balance_json(b) for b in qs.order_by("leave_type__sort_order", "leave_type_id")]


def list_balance_history(caller: HrCaller, params) -> list[dict]:
    employee = visible_employee(caller, params.get("employeeId")) if params.get("employeeId") else self_employee(caller)
    qs = BalanceEvent.objects.select_related("employee", "leave_type", "changed_by").filter(employee=employee)
    if params.get("from"):
        qs = qs.filter(event_date__gte=parse_date(params["from"], "from"))
    if params.get("to"):
        qs = qs.filter(event_date__lte=parse_date(params["to"], "to"))
    if params.get("typeId"):
        qs = qs.filter(leave_type=leave_type(params["typeId"]))
    return [balance_event_json(e) for e in qs.order_by("-event_date", "-id")]


# ---------------------------------------------------------------- requests
def list_requests(caller: HrCaller, params) -> list[dict]:
    scope = (params.get("scope") or "my").lower()
    qs = LeaveRequest.objects.select_related("employee", "leave_type", "assignee").filter(employee__in=caller.visible())
    if scope == "my":
        qs = qs.filter(employee=caller.employee) if caller.employee else qs.none()
    elif scope == "team" and caller.employee is not None:
        qs = qs.filter(employee_id__in=caller.employee.team_ids() | {caller.employee.id})
    if params.get("employeeId"):
        qs = qs.filter(employee=visible_employee(caller, params["employeeId"]))
    if params.get("from"):
        qs = qs.filter(date_to__gte=parse_date(params["from"], "from"))
    if params.get("to"):
        qs = qs.filter(date_from__lte=parse_date(params["to"], "to"))
    if params.get("typeId"):
        qs = qs.filter(leave_type=leave_type(params["typeId"]))
    if params.get("status"):
        qs = qs.filter(status=params["status"].upper())
    if params.get("q"):
        needle = params["q"].strip()
        qs = qs.filter(Q(employee__first_name__icontains=needle) | Q(employee__last_name__icontains=needle)
                       | Q(employee__work_email__icontains=needle))
    return _request_rows(qs.order_by("-date_from", "-id")[:500])


def _dates(body: dict, current: Optional[LeaveRequest] = None) -> tuple[date, date]:
    start = parse_date(body["from"], "from") if body.get("from") else (current.date_from if current else None)
    end = parse_date(body["to"], "to") if body.get("to") else (current.date_to if current else None)
    if start is None or end is None:
        raise HrError("from and to are needed", "validation", 400, {"from": "required", "to": "required"})
    if end < start:
        raise HrError("to must not be before from", "validation", 400, {"to": "before_from"})
    return start, end


def _check_overlap(employee: EmployeeProfile, start: date, end: date, exclude: Optional[int] = None) -> None:
    qs = LeaveRequest.objects.filter(employee=employee, status__in=[RequestStatus.PENDING, RequestStatus.APPROVED],
                                     date_from__lte=end, date_to__gte=start)
    if exclude:
        qs = qs.exclude(id=exclude)
    if qs.exists():
        raise HrError("another request already covers these days", "conflict", 409, {"from": "overlap"})


@transaction.atomic
def create_request(caller: HrCaller, body: dict, user_id: Optional[int]) -> LeaveRequest:
    """Own request with `.view` (SELF write, SR-AUTHZ-13); for someone else the view checked `.edit` and we check scope."""
    employee = visible_employee(caller, body["employeeId"]) if body.get("employeeId") else self_employee(caller)
    if not _own(caller, employee) and not caller.decides_for(employee):      # for someone else: only whom one decides for
        raise HrError("not found", "not_found", 404)
    lt = leave_type(body.get("typeId"))
    if not lt.enabled:
        raise HrError("this leave type is disabled", "validation", 400, {"typeId": "disabled"})
    start, end = _dates(body)
    note = str(body.get("note") or "")[:500]
    _check_overlap(employee, start, end)
    assignee = visible_employee(caller, body["assigneeId"]) if body.get("assigneeId") else None
    row = LeaveRequest.objects.create(employee=employee, leave_type=lt, date_from=start, date_to=end,
                                      total_days=inclusive_days(start, end), note=note,
                                      attachment_name=(str(body["attachmentName"])[:200] if body.get("attachmentName") else None),
                                      assignee=assignee)
    LeaveRequestEvent.objects.create(request=row, from_status="", to_status=RequestStatus.PENDING, by_id=user_id)
    recompute_balance(employee, lt, start.year)
    return row


@transaction.atomic
def update_request(caller: HrCaller, request_id: int, body: dict, can_edit: bool) -> LeaveRequest:
    row = visible_request(caller, request_id)
    manba.guard("leave", row.id, ["*"])                # a leave from Odoo is changed and decided in Odoo
    if row.status != RequestStatus.PENDING:
        raise HrError("only a pending request can be changed", "state", 409)
    _others(caller, row, can_edit)
    start, end = _dates(body, row)
    _check_overlap(row.employee, start, end, exclude=row.id)
    before = (row.leave_type, row.date_from.year)
    if body.get("typeId"):
        row.leave_type = leave_type(body["typeId"])
    if "note" in body:
        row.note = str(body.get("note") or "")[:500]
    if "attachmentName" in body:
        row.attachment_name = str(body["attachmentName"])[:200] if body["attachmentName"] else None
    if "assigneeId" in body:
        row.assignee = visible_employee(caller, body["assigneeId"]) if body["assigneeId"] else None
    row.date_from, row.date_to, row.total_days = start, end, inclusive_days(start, end)
    row.save()
    recompute_balance(row.employee, row.leave_type, start.year)
    if before != (row.leave_type, start.year):         # the type or the year changed: the old card's pending days too
        recompute_balance(row.employee, *before)
    return row


def _transition(row: LeaveRequest, to: str, user_id: Optional[int], comment: str) -> None:
    if to not in TRANSITIONS.get(row.status, set()):
        raise HrError(f"a {row.status.lower()} request cannot become {to.lower()}", "state", 409)
    before = row.status
    row.status, row.decided_by_id, row.decided_at, row.decision_comment = to, user_id, timezone.now(), comment[:500]
    row.save()
    LeaveRequestEvent.objects.create(request=row, from_status=before, to_status=to, by_id=user_id, comment=comment[:500])


def _decider(caller: HrCaller) -> Optional[EmployeeProfile]:
    return caller.employee


@transaction.atomic
def decide(caller: HrCaller, request_id: int, to: str, body: dict, user_id: Optional[int]) -> LeaveRequest:
    """Approve or reject: needs `.edit` (the view checked) on a visible requester who is not the caller (SR-AUTHZ-12)."""
    row = visible_request(caller, request_id)
    manba.guard("leave", row.id, ["*"])
    if caller.employee is not None and row.employee_id == caller.employee.id:
        raise HrError("you cannot decide your own request", "forbidden", 403)
    if not caller.decides_for(row.employee):                 # a manager: direct reports only; further down is HR's
        raise HrError("not found", "not_found", 404)
    comment = str(body.get("comment") or body.get("reason") or body.get("note") or "").strip()
    if to == RequestStatus.REJECTED and not comment:
        raise HrError("a reason is needed", "validation", 400, {"reason": "required"})
    _transition(row, to, user_id, comment)
    if to == RequestStatus.APPROVED:
        post_event(row.employee, row.leave_type, BalanceEventType.TAKE_TIME_OFF, -row.total_days, row.date_from,
                   changed_by=_decider(caller), request=row, note=comment)
    else:
        recompute_balance(row.employee, row.leave_type, row.date_from.year)
    return row


@transaction.atomic
def cancel(caller: HrCaller, request_id: int, body: dict, user_id: Optional[int], can_edit: bool) -> LeaveRequest:
    """The owner cancels their own PENDING, or APPROVED while it has not started; HR (`.edit`) any within scope."""
    row = visible_request(caller, request_id)
    manba.guard("leave", row.id, ["*"])
    own = caller.employee is not None and row.employee_id == caller.employee.id
    _others(caller, row, can_edit)
    if own and not can_edit and row.status == RequestStatus.APPROVED and row.date_from <= company_date():
        raise HrError("a leave that has started can only be cancelled by HR", "state", 409)
    was = row.status
    _transition(row, RequestStatus.CANCELLED, user_id, str(body.get("reason") or body.get("comment") or ""))
    if was == RequestStatus.APPROVED:
        post_event(row.employee, row.leave_type, BalanceEventType.ADJUSTMENT, row.total_days, row.date_from,
                   changed_by=_decider(caller), request=row, note="cancelled")
    else:
        recompute_balance(row.employee, row.leave_type, row.date_from.year)
    return row


@transaction.atomic
def delete_request(caller: HrCaller, request_id: int, can_edit: bool) -> None:
    """The UI's "delete": a PENDING request of one's own (or any pending within scope with `.edit`) is removed."""
    row = visible_request(caller, request_id)
    manba.guard("leave", row.id, ["*"])
    if row.status != RequestStatus.PENDING:
        raise HrError("only a pending request can be deleted", "state", 409)
    _others(caller, row, can_edit)
    employee, lt, year = row.employee, row.leave_type, row.date_from.year
    row.delete()
    recompute_balance(employee, lt, year)


def history(caller: HrCaller, request_id: int) -> list[dict]:
    row = visible_request(caller, request_id)
    return [event_json(e) for e in row.events.all()]


def calendar(caller: HrCaller, params) -> dict:
    """A month of the team's approved and pending leaves plus the holidays in it (the calendar view)."""
    try:
        year, month = int(params.get("year") or company_date().year), int(params.get("month") or company_date().month)
        first = date(year, month, 1)
    except ValueError:
        raise HrError("year and month are needed", "validation", 400) from None
    last = date(year + (month == 12), (month % 12) + 1, 1)
    rows = (LeaveRequest.objects.select_related("employee", "leave_type", "assignee")
            .filter(employee__in=caller.visible(), status__in=[RequestStatus.PENDING, RequestStatus.APPROVED],
                    date_from__lt=last, date_to__gte=first))
    holidays = Holiday.objects.filter(date_from__lt=last, date_to__gte=first)
    return {"year": year, "month": month, "items": _request_rows(rows), "holidays": [holiday_json(h) for h in holidays]}


# ---------------------------------------------------------------- settings: types, policies, holidays
def list_types(include_disabled: bool = True) -> list[dict]:
    qs = LeaveType.objects.filter(deleted_at__isnull=True)
    if not include_disabled:
        qs = qs.filter(enabled=True)
    qs = list(qs)
    marks = manba.marks("leave_type", [t.id for t in qs])
    return [type_json(t, marks[t.id]) for t in qs]


def save_type(body: dict, row: Optional[LeaveType] = None) -> LeaveType:
    if row is not None:                                 # what Odoo owns on a type from it (name, paid, unit) is Odoo's
        manba.guard("leave_type", row.id, {k for k, cur in (("name", row.name), ("paid", row.paid), ("unit", row.unit.lower()))
                                           if k in body and str(body[k]).strip().lower() != str(cur).strip().lower()})
    row = row or LeaveType(sort_order=LeaveType.objects.count())
    if "name" in body or row.pk is None:
        name = str(body.get("name") or "").strip()
        if not 1 <= len(name) <= 60:
            raise HrError("name: 1–60 characters", "validation", 400, {"name": "length"})
        if LeaveType.objects.filter(name__iexact=name, deleted_at__isnull=True).exclude(pk=row.pk).exists():
            raise HrError("a leave type with this name exists", "conflict", 409, {"name": "taken"})
        row.name = name
    for key, attr in (("paid", "paid"), ("enabled", "enabled"), ("requiresApproval", "requires_approval")):
        if key in body:
            setattr(row, attr, bool(body[key]))
    if "color" in body:
        row.color = str(body["color"] or "")[:16]
    if "unit" in body:
        unit = str(body["unit"] or "days").upper()
        if unit not in LeaveUnit.values:
            raise HrError("unit: days or hours", "validation", 400, {"unit": "invalid"})
        row.unit = unit
    row.save()
    return row


def delete_type(row: LeaveType) -> None:
    """Soft delete (OQ-time-off-13): its policies go with it; requests keep their type. One from Odoo: archive there."""
    manba.guard_delete("leave_type", row.id)
    now = timezone.now()
    LeavePolicy.objects.filter(leave_type=row, deleted_at__isnull=True).update(deleted_at=now)
    row.deleted_at, row.enabled = now, False
    row.save()


def list_policies(type_ref: Any = None) -> list[dict]:
    qs = LeavePolicy.objects.select_related("leave_type").filter(deleted_at__isnull=True)
    if type_ref:
        qs = qs.filter(leave_type=leave_type(type_ref))
    return [policy_json(p) for p in qs]


def save_policy(body: dict, row: Optional[LeavePolicy] = None) -> LeavePolicy:
    row = row or LeavePolicy()
    if "name" in body or row.pk is None:
        name = str(body.get("name") or "").strip()
        if not 1 <= len(name) <= 80:
            raise HrError("name: 1–80 characters", "validation", 400, {"name": "length"})
        row.name = name
    if "typeId" in body or row.pk is None:
        row.leave_type = leave_type(body.get("typeId"))
    for key, attr in (("description", "description"), ("eligibility", "eligibility")):
        if key in body:
            setattr(row, attr, str(body[key] or "")[:500])
    if "assignDate" in body:
        row.assign_date = enum_in(body["assignDate"], ASSIGN_DATE_LABEL, "assignDate", AssignDate.JOIN)
    if "accrualFrequency" in body:
        row.accrual_frequency = enum_in(body["accrualFrequency"], ACCRUAL_LABEL, "accrualFrequency", AccrualFrequency.YEARLY)
    if "durationAllowed" in body:
        row.duration_allowed = enum_in(body["durationAllowed"], DURATION_LABEL, "durationAllowed", DurationAllowed.FULL_DAY)
    if "entitlement" in body:
        row.entitlement_days = num(body["entitlement"], "entitlement")
        if row.entitlement_days < 0 or row.entitlement_days > 366:
            raise HrError("entitlement: 0–366 days", "validation", 400, {"entitlement": "range"})
    if "maxCarryOver" in body:
        row.max_carry_over_days = num(body["maxCarryOver"], "maxCarryOver")
        if row.max_carry_over_days < 0:
            raise HrError("maxCarryOver: 0 or more", "validation", 400, {"maxCarryOver": "range"})
    if "maxBalance" in body:
        row.max_balance_days = None if body["maxBalance"] in (None, "") else num(body["maxBalance"], "maxBalance")
    if "carryOverMonth" in body:
        value = body["carryOverMonth"]
        row.carry_over_month = MONTHS.index(value) + 1 if value in MONTHS else int(num(value, "carryOverMonth"))
        if not 1 <= row.carry_over_month <= 12:
            raise HrError("carryOverMonth: Jan–Dec", "validation", 400, {"carryOverMonth": "range"})
    if "carryOverDay" in body:
        row.carry_over_day = int(num(body["carryOverDay"], "carryOverDay"))
        if not 1 <= row.carry_over_day <= 31:
            raise HrError("carryOverDay: 1–31", "validation", 400, {"carryOverDay": "range"})
    row.save()
    return row


def list_holidays(year: Optional[int] = None) -> list[dict]:
    qs = Holiday.objects.all()
    if year:
        qs = qs.filter(date_from__year=year)
    return [holiday_json(h) for h in qs.order_by("date_from")]


def save_holiday(body: dict, row: Optional[Holiday] = None) -> Holiday:
    row = row or Holiday()
    if "name" in body or row.pk is None:
        name = str(body.get("name") or "").strip()
        if not 1 <= len(name) <= 120:
            raise HrError("name: 1–120 characters", "validation", 400, {"name": "length"})
        row.name = name
    start = parse_date(body["from"], "from") if body.get("from") else row.date_from
    end = parse_date(body["to"], "to") if body.get("to") else (row.date_to or start)
    if start is None:
        raise HrError("from is needed", "validation", 400, {"from": "required"})
    if end < start:
        raise HrError("to must not be before from", "validation", 400, {"to": "before_from"})
    row.date_from, row.date_to = start, end
    if "officeId" in body:
        office = body["officeId"] or None
        if office is not None and not (str(office).isdigit() and Office.objects.filter(id=office).exists()):
            raise HrError("officeId: unknown office", "validation", 400, {"officeId": "unknown"})
        row.office_id = office
    row.save()
    return row


def by_id(model, ref: Any, *, live: bool = True):
    qs = model.objects.all()
    if live and hasattr(model, "deleted_at"):
        qs = qs.filter(deleted_at__isnull=True)
    found = qs.filter(id=ref).first() if str(ref).isdigit() else qs.filter(legacy_id=str(ref)).first()
    if found is None:
        raise HrError("not found", "not_found", 404)
    return found
