"""Payroll v2 services (2026-11-17): the fines catalog, fine/bonus events, corrections of closed months, advances and
debts, sales imported from Excel/CSV, the KPI / seniority / lateness rules, a period's summary, the archive of closed
months and its Excel export. Views stay thin (views_v2.py).

Rules held here (each also in the models and, for closed months, in the database's triggers):
  * a FROZEN or PAID period is read-only: nothing of its money changes (409 `state`); a correction is a signed line
    of the next open period, never an edit of the closed one;
  * every per-person read and write is within the caller's scope (404 outside it, never 403);
  * nobody fines, rewards, lends to, corrects or imports sales for themselves; a manager only their direct reports;
  * a catalog fine or bonus whose `allowed_roles` is set is applied (and cancelled) only by an account holding one of
    those roles; a typed fine or bonus (not from the catalog) and a correction only with hr.payroll_admin.edit;
  * every write to a period's money locks the period first (as the freeze does) and makes a calculated period stale:
    it is frozen only after a recalculation (0007_payroll_fix);
  * amounts in and out are integer minor units; percents are Decimals; nothing is a float.
"""

from __future__ import annotations

import re
import secrets
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any, Dict, Iterable, List, Optional, Tuple

from django.db import transaction
from django.db.models import Count, Q, Sum

from hrapp import sheets
from hrapp.apps.hr.access import HrCaller, HrError
from hrapp.apps.hr.core.models import EmployeeProfile
from hrapp.runtime.clock import company_date

from . import calc
from .models import (AdjustmentKind, AdjustmentSource, AdjustmentStatus, AdjustmentType, Advance, AdvanceKind,
                     AdvanceStatus, ComponentKind, ComponentMethod, KpiTier, LatenessRule, LatenessUnit, PayrollAdjustment,
                     PayrollComponent, PayrollPeriod, PayrollRecord, PeriodStatus, SalesFigure, SalesImport, SeniorityRepeat,
                     SeniorityRule)
from .services import (_amount, _int, employee_in_scope, line_v2_json, lock_open_period, mark_stale, not_for_self, parse_date,
                       period_json, plain_cell, require_paid)

CLOSED = (PeriodStatus.FROZEN, PeriodStatus.PAID)
OPEN = (PeriodStatus.DRAFT, PeriodStatus.CALCULATED)
SALES_KEY = "sales_percent"
MAX_ROWS = 50_000


# ------------------------------------------------------------------ input helpers
def _text(value: Any, field: str, limit: int = 500, required: bool = False) -> str:
    if value is None:
        value = ""
    if not isinstance(value, str):
        raise HrError(f"{field}: text expected", "validation", 400, {field: "text"})
    value = " ".join(value.split()) if limit <= 200 else value.strip()
    if required and not value:
        raise HrError(f"{field}: required", "validation", 400, {field: "required"})
    if len(value) > limit:
        raise HrError(f"{field}: too long", "validation", 400, {field: "length"})
    return value


def _percent(value: Any, field: str, places: str = "0.0001") -> Decimal:
    if isinstance(value, bool) or value is None or isinstance(value, float):
        raise HrError(f"{field}: a percent as text or a whole number expected", "validation", 400, {field: "number"})
    try:
        d = Decimal(str(value).strip().replace(",", "."))
    except (InvalidOperation, ValueError):
        raise HrError(f"{field}: number expected", "validation", 400, {field: "number"})
    if not d.is_finite() or not Decimal(0) <= d <= Decimal(100) or d != d.quantize(Decimal(places)):
        raise HrError(f"{field}: 0–100 with at most {len(places) - 2} decimals", "validation", 400, {field: "range"})
    return d


def _money(value: Any, field: str, low: int = 0) -> int:
    n = _amount(value, field)
    if n < low:
        raise HrError(f"{field}: out of range", "validation", 400, {field: "range"})
    return n


def _month(value: Any, field: str) -> date:
    text = str(value or "").strip()
    try:
        return date.fromisoformat(text + "-01" if len(text) == 7 else text).replace(day=1)
    except ValueError:
        raise HrError(f"{field}: YYYY-MM expected", "validation", 400, {field: "month"})


def _id(value: Any, field: str) -> int:
    return _int(value, field, 1, 2 ** 62)


def _bool(value: Any, field: str) -> bool:
    if isinstance(value, bool):
        return value
    raise HrError(f"{field}: true or false expected", "validation", 400, {field: "boolean"})


def _pct_text(d: Decimal) -> str:
    return format(Decimal(d).normalize(), "f")


# Who may fine, reward, lend to or correct `emp`: the HR rule for every decision (HrCaller.decides_for) — never
# oneself; scope ALL anyone; a manager (TEAM) their direct reports only; SELF nobody.
_not_self = not_for_self


def _employee(caller: HrCaller, value: Any, field: str = "employeeId") -> EmployeeProfile:
    if value is None or value == "":
        raise HrError(f"{field}: required", "validation", 400, {field: "required"})
    return employee_in_scope(caller, str(value))


def _period(period_id: Any, field: str = "periodId") -> PayrollPeriod:
    p = PayrollPeriod.objects.filter(id=_id(period_id, field)).first()
    if p is None:
        raise HrError("not found", "not_found", 404)
    return p


def _open_period(period_id: Any, field: str = "periodId") -> PayrollPeriod:
    p = _period(period_id, field)
    if p.immutable:
        raise HrError(f"period is {p.status}: closed months are read-only, add a correction to the next open period", "state", 409)
    return p


# ------------------------------------------------------------------ the fines (and bonuses) catalog
def type_json(t: AdjustmentType, used: Optional[int] = None) -> dict:
    return {"id": t.id, "key": t.key, "kind": t.kind, "labelUz": t.label, "labelRu": t.label_ru, "method": t.method,
            "amount": t.amount, "percent": _pct_text(t.percent), "allowedRoles": list(t.allowed_roles or []), "active": t.active,
            "usedCount": used if used is not None else t.events.count()}


def list_types() -> List[dict]:
    return [type_json(t, t.used) for t in AdjustmentType.objects.annotate(used=Count("events")).order_by("position", "id")]


def list_people(caller: HrCaller) -> List[dict]:
    """The people the caller may pick for an event, an advance or a correction (their scope, current staff only):
    a new hire is here before their first calculation; someone INACTIVE only while an open period still pays their
    last days (a last working day on or after its start: third round, 18.11)."""
    gone = Q(status="INACTIVE")
    open_from = PayrollPeriod.objects.filter(status__in=OPEN).order_by("period_start").values_list("period_start", flat=True).first()
    if open_from is not None:
        gone &= ~Q(payroll_profile__last_working_date__gte=open_from)
    qs = (caller.visible().exclude(gone).select_related("department")
          .order_by("first_name", "last_name", "id"))
    return [{"id": e.id, "name": e.full_name, "employeeNo": e.legacy_id or str(e.id),
             "department": e.department.name if e.department_id else ""} for e in qs[:5000]]


def role_keys() -> Dict[str, str]:
    from hrapp.apps.accounts.models import Role
    return dict(Role.objects.order_by("name").values_list("key", "name"))


def list_roles() -> List[dict]:
    return [{"key": k, "name": n} for k, n in role_keys().items()]


def save_type(body: dict, type_id: Optional[int] = None) -> dict:
    t = AdjustmentType() if type_id is None else AdjustmentType.objects.filter(id=type_id).first()
    if t is None:
        raise HrError("not found", "not_found", 404)
    if type_id is None or "kind" in body:
        kind = body.get("kind", "FINE")
        if kind not in ("FINE", "BONUS"):
            raise HrError("kind: FINE or BONUS", "validation", 400, {"kind": "choice"})
        t.kind = kind
    if type_id is None or "labelUz" in body:
        t.label = _text(body.get("labelUz"), "labelUz", 200, required=True)
    if "labelRu" in body:
        t.label_ru = _text(body.get("labelRu"), "labelRu", 200)
    if type_id is None or "method" in body:
        method = body.get("method", "FIXED")
        if method not in ("FIXED", "PERCENT"):
            raise HrError("method: FIXED or PERCENT", "validation", 400, {"method": "choice"})
        t.method = method
    if "amount" in body:
        t.amount = _money(body["amount"], "amount")
    if "percent" in body:
        t.percent = _percent(body["percent"], "percent")
    if t.method == ComponentMethod.PERCENT and not t.percent:
        raise HrError("percent: required for PERCENT", "validation", 400, {"percent": "required"})
    if "allowedRoles" in body:
        roles = body["allowedRoles"]
        known = role_keys()
        if not isinstance(roles, list) or len(roles) > 50 or not all(isinstance(r, str) and r in known for r in roles):
            raise HrError("allowedRoles: known role keys expected", "validation", 400, {"allowedRoles": "unknown"})
        t.allowed_roles = sorted(set(roles))
    if "active" in body:
        t.active = _bool(body["active"], "active")
    if type_id is None:
        key = body.get("key")
        t.key = _text(key, "key", 60) if key else f"{t.kind.lower()}-{secrets.token_hex(4)}"
        if AdjustmentType.objects.filter(key=t.key).exists():
            raise HrError("key exists", "conflict", 409, {"key": "exists"})
        t.position = (AdjustmentType.objects.order_by("-position").values_list("position", flat=True).first() or 0) + 1
    t.save()
    return type_json(t)


def delete_type(type_id: int) -> dict:
    """A type no event uses is removed; one in use is only switched off (its events keep naming it)."""
    t = AdjustmentType.objects.filter(id=type_id).first()
    if t is None:
        raise HrError("not found", "not_found", 404)
    if t.events.exists():
        t.active = False
        t.save(update_fields=["active", "updated_at"])
        return {"ok": True, "deactivated": True}
    t.delete()
    return {"ok": True, "deactivated": False}


# ------------------------------------------------------------------ fine, bonus and correction events
def adjustment_json(a: PayrollAdjustment) -> dict:
    emp, p = a.employee, a.period
    return {"id": a.id, "employeeId": emp.id, "employeeName": emp.full_name, "employeeNo": emp.legacy_id or str(emp.id),
            "periodId": p.id, "periodStart": p.period_start.isoformat(), "periodEnd": p.period_end.isoformat(), "periodStatus": p.status,
            "kind": a.kind, "typeId": a.type_id, "typeLabel": a.type.label if a.type_id else "", "typeLabelRu": a.type.label_ru if a.type_id else "",
            "reason": a.reason, "reasonRu": a.reason_ru, "method": a.method, "amount": a.amount, "percent": _pct_text(a.percent),
            "effectiveAmount": a.effective_amount, "source": a.source, "status": a.status,
            "occurredOn": a.occurred_on.isoformat() if a.occurred_on else None, "note": a.note, "detail": a.detail or {},
            "correctsPeriodId": a.corrects_period_id,
            "correctsPeriod": a.corrects_period.period_start.strftime("%Y-%m") if a.corrects_period_id else None,
            "createdBy": a.created_by, "createdAt": a.created_at.isoformat(),
            "editable": not p.immutable and a.status == AdjustmentStatus.ACTIVE}


def _adjustments(caller: HrCaller):
    return (PayrollAdjustment.objects.filter(employee__in=caller.visible())
            .select_related("employee", "period", "type", "corrects_period").order_by("-period__period_start", "employee__first_name", "employee__last_name", "id"))


def list_adjustments(caller: HrCaller, params) -> List[dict]:
    qs = _adjustments(caller)
    if params.get("period"):
        qs = qs.filter(period_id=_id(params["period"], "period"))
    if params.get("employee"):
        qs = qs.filter(employee=employee_in_scope(caller, str(params["employee"])))
    if params.get("kind"):
        if params["kind"] not in AdjustmentKind.values:
            raise HrError("kind", "validation", 400, {"kind": "choice"})
        qs = qs.filter(kind=params["kind"])
    return [adjustment_json(a) for a in qs[:2000]]


def _admin(caller: HrCaller, may_admin: Optional[bool]) -> bool:
    """hr.payroll_admin.edit as the view read it; called without a view (tests, the terminal), only the operator."""
    return caller.is_operator if may_admin is None else bool(may_admin)


def create_adjustment(caller: HrCaller, body: dict, roles: Iterable[str] = (), actor: str = "", may_admin: Optional[bool] = None) -> dict:
    """A fine or a bonus for one person in one open period: from the catalog (its amount or percent; the roles it
    names) or typed (kind, amount, reason; only with hr.payroll_admin.edit = `may_admin`, so the catalog's role limits
    are not walked around). Not for someone the calculation does not pay (409 `not_paid`). A calculated period becomes
    stale: recalculate it to see the event on the payslip (it is not frozen before)."""
    emp = _employee(caller, body.get("employeeId"))
    _not_self(caller, emp)
    typed = body.get("typeId") in (None, "")
    if typed and not _admin(caller, may_admin):
        raise HrError("a fine or bonus not from the catalog needs hr.payroll_admin.edit: choose one from the catalog",
                      "forbidden", 403, {"typeId": "required"})
    with transaction.atomic():
        period = lock_open_period(body.get("periodId"))
        require_paid(emp, period)
        mark_stale("adjustment", Q(id=period.id))
        a = PayrollAdjustment(employee=emp, period=period, source=AdjustmentSource.MANUAL, created_by=actor[:120])
        if body.get("typeId") not in (None, ""):
            t = AdjustmentType.objects.filter(id=_id(body["typeId"], "typeId"), active=True).first()
            if t is None:
                raise HrError("typeId: unknown or switched off", "validation", 400, {"typeId": "unknown"})
            if t.allowed_roles and not (set(roles) & set(t.allowed_roles)):
                raise HrError("your role may not apply this one", "forbidden", 403)
            a.type, a.kind, a.method, a.amount, a.percent = t, t.kind, t.method, t.amount, t.percent
            if t.method == ComponentMethod.FIXED and not t.amount:              # a catalog entry with the amount left open
                a.amount = _money(body.get("amount"), "amount", 1)
            a.reason = _text(body.get("reason"), "reason", 500) or t.label
            a.reason_ru = t.label_ru if not body.get("reason") else ""
        else:
            kind = body.get("kind")
            if kind not in ("FINE", "BONUS"):
                raise HrError("kind: FINE or BONUS", "validation", 400, {"kind": "choice"})
            a.kind, a.method = kind, ComponentMethod.FIXED
            a.amount = _money(body.get("amount"), "amount", 1)
            a.reason = _text(body.get("reason"), "reason", 500, required=True)
        if body.get("occurredOn"):
            a.occurred_on = parse_date(body["occurredOn"], "occurredOn")
        a.note = _text(body.get("note"), "note", 1000)
        a.save()
    return adjustment_json(a)


def may_cancel(a: PayrollAdjustment, roles: Iterable[str], may_admin: bool) -> bool:
    """Cancelling takes the rights of making it: a correction or a typed fine/bonus hr.payroll_admin.edit; a catalog
    entry with `allowed_roles` one of those roles; the lateness fine (made by the rule) and an open catalog entry
    hr.payroll.edit, which the view checked."""
    if a.kind == AdjustmentKind.CORRECTION:
        return may_admin
    if a.type_id is not None:
        allowed = a.type.allowed_roles or []
        return not allowed or bool(set(roles) & set(allowed))
    if a.source == AdjustmentSource.ATTENDANCE:
        return True
    return may_admin


def cancel_adjustment(caller: HrCaller, adj_id: int, roles: Iterable[str] = (), may_admin: Optional[bool] = None) -> dict:
    a = _adjustments(caller).filter(id=adj_id).first()
    if a is None:
        raise HrError("not found", "not_found", 404)
    _not_self(caller, a.employee)
    if not may_cancel(a, roles, _admin(caller, may_admin)):
        raise HrError("cancelling takes the rights of making it: hr.payroll_admin.edit or the role this one names", "forbidden", 403)
    with transaction.atomic():
        lock_open_period(a.period_id)                           # a freeze in flight finishes first, then this is refused
        mark_stale("adjustment", Q(id=a.period_id))
        a = PayrollAdjustment.objects.select_for_update(of=("self",)).get(id=a.id)
        a.status = AdjustmentStatus.CANCELLED
        a.save(update_fields=["status", "updated_at"])
    return adjustment_json(PayrollAdjustment.objects.select_related("employee", "period", "type", "corrects_period").get(id=a.id))


def next_open_period(after: PayrollPeriod) -> Optional[PayrollPeriod]:
    return PayrollPeriod.objects.filter(period_start__gt=after.period_end, status__in=OPEN).order_by("period_start").first()


def create_correction(caller: HrCaller, body: dict, actor: str = "") -> dict:
    """A correction of a closed month: a signed amount, with why, put in the next open period after it (never into the
    closed one). 409 when there is no open period after it yet: create it first."""
    emp = _employee(caller, body.get("employeeId"))
    _not_self(caller, emp)
    corrects = _period(body.get("correctsPeriodId"), "correctsPeriodId")
    if not corrects.immutable:
        raise HrError("only a FROZEN or PAID period is corrected; an open one is simply recalculated", "state", 409)
    amount = _amount(body.get("amount"), "amount")
    if amount == 0:
        raise HrError("amount: not zero", "validation", 400, {"amount": "range"})
    reason = _text(body.get("reason"), "reason", 500, required=True)
    require_paid(emp)
    with transaction.atomic():
        target = next_open_period(corrects)
        if target is None:
            raise HrError("no open period after the corrected one: create the next period first", "state", 409)
        target = lock_open_period(target.id)                    # refused if a freeze closed it meanwhile: send it again
        require_paid(emp, target)
        mark_stale("correction", Q(id=target.id))
        a = PayrollAdjustment.objects.create(employee=emp, period=target, kind=AdjustmentKind.CORRECTION, method=ComponentMethod.FIXED,
                                             amount=amount, reason=reason, corrects_period=corrects, source=AdjustmentSource.MANUAL,
                                             created_by=actor[:120])
    return adjustment_json(a)


# ------------------------------------------------------------------ advances and debts
def advance_json(a: Advance) -> dict:
    reps = sorted(a.repayments.all(), key=lambda r: r.period.period_start)
    repaid = sum(r.amount for r in reps)
    emp = a.employee
    return {"id": a.id, "employeeId": emp.id, "employeeName": emp.full_name, "employeeNo": emp.legacy_id or str(emp.id),
            "kind": a.kind, "label": a.label, "principal": a.principal, "installment": a.installment,
            "startMonth": a.start_month.strftime("%Y-%m"), "issuedOn": a.issued_on.isoformat(), "status": a.status,
            "repaid": repaid, "balance": a.principal - repaid,
            "repayments": [{"periodId": r.period_id, "periodStart": r.period.period_start.isoformat(),
                            "periodEnd": r.period.period_end.isoformat(), "periodStatus": r.period.status, "amount": r.amount} for r in reps],
            "createdAt": a.created_at.isoformat()}


def _advances(caller: HrCaller):
    return (Advance.objects.filter(employee__in=caller.visible()).select_related("employee")
            .prefetch_related("repayments__period").order_by("-issued_on", "-id"))


def list_advances(caller: HrCaller, params) -> List[dict]:
    qs = _advances(caller)
    if params.get("status"):
        if params["status"] not in AdvanceStatus.values:
            raise HrError("status", "validation", 400, {"status": "choice"})
        qs = qs.filter(status=params["status"])
    if params.get("employee"):
        qs = qs.filter(employee=employee_in_scope(caller, str(params["employee"])))
    return [advance_json(a) for a in qs[:2000]]


def create_advance(caller: HrCaller, body: dict, actor: str = "") -> dict:
    emp = _employee(caller, body.get("employeeId"))
    _not_self(caller, emp)
    kind = body.get("kind", "ADVANCE")
    if kind not in AdvanceKind.values:
        raise HrError("kind: ADVANCE or DEBT", "validation", 400, {"kind": "choice"})
    principal = _money(body.get("principal"), "principal", 1)
    installment = _money(body.get("installment"), "installment", 1)
    start = _month(body.get("startMonth"), "startMonth")
    require_paid(emp)
    with transaction.atomic():
        mark_stale("advance", Q(period_end__gte=start))          # the periods first, then the advance: the calculation's order
        a = Advance.objects.create(employee=emp, kind=kind, label=_text(body.get("label"), "label", 200), principal=principal,
                                   installment=min(installment, principal), start_month=start,
                                   issued_on=parse_date(body["issuedOn"], "issuedOn") if body.get("issuedOn") else company_date(),
                                   created_by=actor[:120])
    return advance_json(_advances(caller).get(id=a.id))


def _advance(caller: HrCaller, adv_id: int) -> Advance:
    a = _advances(caller).filter(id=adv_id).first()
    if a is None:
        raise HrError("not found", "not_found", 404)
    _not_self(caller, a.employee)
    return a


def update_advance(caller: HrCaller, adv_id: int, body: dict) -> dict:
    """The label, the monthly instalment and (while nothing of it was repaid in a closed month) the first month."""
    a = _advance(caller, adv_id)
    if a.status == AdvanceStatus.CANCELLED:
        raise HrError("cancelled", "state", 409)
    month = _month(body["startMonth"], "startMonth") if "startMonth" in body else a.start_month
    with transaction.atomic():
        mark_stale("advance", Q(period_end__gte=min(month, a.start_month)))
        a = Advance.objects.select_for_update().get(id=a.id)
        if a.status == AdvanceStatus.CANCELLED:
            raise HrError("cancelled", "state", 409)
        if "label" in body:
            a.label = _text(body.get("label"), "label", 200)
        if "installment" in body:
            a.installment = min(_money(body["installment"], "installment", 1), a.principal)
        if "startMonth" in body:
            if month != a.start_month and a.repayments.filter(period__status__in=CLOSED).exists():
                raise HrError("repaid in a closed month already: the first month stays", "state", 409)
            a.start_month = month
        a.save()
    return advance_json(_advances(caller).get(id=a.id))


def cancel_advance(caller: HrCaller, adv_id: int) -> dict:
    """Stops future instalments; what closed months took stays (their repayments are history). An open period drops
    its instalment at its next calculation."""
    a = _advance(caller, adv_id)
    with transaction.atomic():
        mark_stale("advance", Q(period_end__gte=a.start_month))
        a = Advance.objects.select_for_update().get(id=a.id)
        a.status = AdvanceStatus.CANCELLED
        a.save(update_fields=["status", "updated_at"])
    return advance_json(_advances(caller).get(id=a.id))


# ------------------------------------------------------------------ sales from Excel / CSV
SALES_FIELDS = {"fields": {
    "seller": {"guess": ["seller", "sotuvchi", "sotuvchi ismi", "продавец", "xodim", "сотрудник", "employee", "kassir", "кассир",
                         "menejer", "менеджер", "manager", "fio", "фио", "ism", "имя", "staff", "name"]},
    "amount": {"guess": ["amount", "summa", "сумма", "sotuv", "sotuv summasi", "продажи", "savdo", "jami", "итого", "total", "выручка",
                         "revenue", "tushum", "sales"]},
    "date": {"guess": ["date", "sana", "дата", "kun", "день", "month", "oy", "месяц", "period", "davr"]},
}}


# The only word an amount may carry is the currency (18.11, P7): "15 000 so'm", "UZS 1,250.50", "15 000 000 сум.".
# Any other word ("15 mln", "150k", "1,5 млн") is a unit the file does not spell out: the row is shown, never guessed.
_CURRENCY = r"(?:uzs|so['’‘ʻʼ`]?m|sum|сум|сўм)\.?"
_CURRENCY_BEFORE = re.compile(r"^" + _CURRENCY + r"(?=[\s\d+\-(.,]|$)", re.IGNORECASE)
_CURRENCY_AFTER = re.compile(r"(?<=[\s\d.,)])" + _CURRENCY + r"$", re.IGNORECASE)
_MONEY_SPACE = re.compile(r"[\s\u00a0\u202f\u2009'’`ʼ]")          # the spaces and apostrophes people group digits with
_NOTHING = {"-", "—", "–"}                                           # a lone dash in an amount cell: nothing sold


class Ambiguous(ValueError):
    """An amount whose separators can be read two ways (or none): the row is shown, never guessed."""


class Unreadable(Ambiguous):
    """A non-empty amount that is not a number with, at most, the currency around it (a unit word, a letter, a phone
    number): the row is shown (`badRows`, reason `unreadable`), never read as a smaller number or skipped (P7)."""


def _grouped(digits: str, sep: str) -> bool:
    return re.fullmatch(r"\d{1,3}(?:" + re.escape(sep) + r"\d{3})+", digits) is not None


def sales_decimal(value: Any) -> Optional[Decimal]:
    """A so'm amount as the file wrote it, exactly (Decimal, never a float; 0007_payroll_fix, not sheets.number, whose
    "150.000" is 150). A number cell is taken as it is. In text, a separator before exactly three digits groups
    thousands ("150.000", "150,000", "1.250.000", "1 250 000" = 150 000 / 1 250 000); one before one or two digits is the
    decimal mark ("12500,5", "1,250.50"); with both, the last is the decimal mark and the other must group properly.
    Anything else with separators ("0.500", "1500.000", "1.25.000", "12.3456") raises Ambiguous. The only word allowed
    is the currency (UZS, so'm, сум, сўм, with or without a dot); any other text ("15 mln", "150k", "1e6", "abc", a
    phone number) raises Unreadable (18.11, P7). None = an empty cell (or a lone dash): the row is skipped."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, int):
        return Decimal(value)
    if isinstance(value, float):
        return Decimal(repr(value)) if value == value and value not in (float("inf"), float("-inf")) else None
    if isinstance(value, Decimal):
        return value if value.is_finite() else None
    raw = str(value).strip().replace("\u2212", "-")
    if not raw or raw in _NOTHING:
        return None
    s = _CURRENCY_AFTER.sub("", _CURRENCY_BEFORE.sub("", raw).strip()).strip()
    negative = s.startswith("(") and s.endswith(")")
    if negative:
        s = s[1:-1].strip()
    if s.startswith(("-", "+")):
        negative, s = negative != s.startswith("-"), s[1:].strip()
    s = _CURRENCY_AFTER.sub("", _CURRENCY_BEFORE.sub("", s).strip()).strip()     # "-UZS 1 500", "(1 500 so'm)"
    if not s or not re.fullmatch(r"[\d.,\s\u00a0\u202f\u2009'’`ʼ]+", s) or not re.search(r"\d", s):
        raise Unreadable(raw)
    groups = [g for g in _MONEY_SPACE.split(re.split(r"[.,]", s)[0]) if g]
    if len(groups) > 1 and (not 1 <= len(groups[0]) <= 3 or any(len(g) != 3 for g in groups[1:])):
        raise Unreadable(raw)                                     # "998 90 123 45 67": not thousands grouped by spaces
    s = _MONEY_SPACE.sub("", s)
    if "," in s and "." in s:
        mark = "," if s.rfind(",") > s.rfind(".") else "."
        group = "." if mark == "," else ","
        whole, _, frac = s.rpartition(mark)
        if group in frac or mark in whole or not 1 <= len(frac) <= 2 or not _grouped(whole, group):
            raise Ambiguous(s)
        text = whole.replace(group, "") + "." + frac
    elif "," in s or "." in s:
        sep = "," if "," in s else "."
        if s.count(sep) > 1:
            if not _grouped(s, sep):
                raise Ambiguous(s)
            text = s.replace(sep, "")
        else:
            whole, _, frac = s.partition(sep)
            if len(frac) == 3 and _grouped(s, sep) and not whole.startswith("0"):
                text = whole + frac                                   # "150.000" = 150 000
            elif 1 <= len(frac) <= 2:
                text = (whole or "0") + "." + frac                    # "12500,5", ".50"
            else:
                raise Ambiguous(s)
    else:
        text = s
    d = Decimal(text)
    return -d if negative else d


def _employee_index(caller: HrCaller) -> Dict[str, List[EmployeeProfile]]:
    index: Dict[str, List[EmployeeProfile]] = {}
    for emp in caller.visible().only("id", "first_name", "last_name", "legacy_id", "work_email"):
        for k in {sheets.key(emp.full_name), sheets.key(emp.legacy_id), sheets.key(emp.work_email)} - {""}:
            index.setdefault(k, []).append(emp)
    return index


def import_sales(caller: HrCaller, uploaded, fields, actor: str = "") -> dict:
    """Read a sales file (.xlsx / .csv): the header row and the columns guessed as the Spreadsheets page does
    (hrapp/sheets.py), the seller matched to an employee by name, employee number or e-mail (one match only), the
    sum per seller per month (a date column, else the month given). `dryRun` shows it all and saves nothing; a save
    replaces those sellers' figures of those months — never of a closed month.
    0007_payroll_fix: an amount that can be read two ways (18.11: or carries a word other than the currency) is a
    `badRows` row (and a save is refused while there is one); the caller's own sales and, for a manager, those of anyone but a direct report are `refused` (shown, never
    saved: nobody sets their own pay); the periods paying those months are locked before the save, and a calculated
    one becomes stale."""
    from hrapp.files import FileError, read_tables
    if uploaded is None:
        raise HrError("send the file as multipart field `file`", "validation", 400, {"file": "required"})
    name = str(getattr(uploaded, "name", "") or "sales.csv")[:200]
    try:
        tables = read_tables(uploaded.read(), name)
    except FileError as exc:
        raise HrError(f"file: {exc.code}", "validation", 400, {"file": exc.code})
    except Exception:                                               # a broken file is a 400, never a traceback
        raise HrError("file: cannot be read", "validation", 400, {"file": "file.bad"})
    if not tables:
        raise HrError("file: no sheet", "validation", 400, {"file": "empty"})
    wanted = str(fields.get("sheet") or "").strip()
    table = next((t for t in tables if t.name == wanted), None) if wanted else tables[0]
    if table is None:
        raise HrError("sheet: not in the file", "validation", 400, {"sheet": "unknown"})
    rows = table.rows[: MAX_ROWS + 1]
    if fields.get("headerRow"):
        at = _int(fields.get("headerRow"), "headerRow", 1, 1000) - 1
    else:
        at = sheets.header_row(rows)
    names = sheets.headers(rows, at)
    preview = sheets.preview_rows(rows, at + 1)
    guess = sheets.guess(SALES_FIELDS, names)
    mapping = dict(guess)
    if fields.get("mapping"):
        import json
        try:
            given = json.loads(fields["mapping"]) if isinstance(fields["mapping"], str) else fields["mapping"]
        except ValueError:
            raise HrError("mapping: JSON expected", "validation", 400, {"mapping": "json"})
        if not isinstance(given, dict):
            raise HrError("mapping: object expected", "validation", 400, {"mapping": "object"})
        for f in ("seller", "amount", "date"):
            col = given.get(f)
            if col in (None, ""):
                if f in given:
                    mapping.pop(f, None)
                continue
            if col not in names:
                raise HrError(f"mapping.{f}: not a column of the file", "validation", 400, {f"mapping.{f}": "unknown"})
            mapping[f] = col
    month_given = _month(fields["month"], "month") if fields.get("month") else None
    dry = str(fields.get("dryRun", "1")).lower() not in ("0", "false", "no")
    answer = {"file": name, "sheets": [t.name for t in tables], "sheet": table.name, "headerRow": at + 1, "headers": names,
              "samples": preview.get("samples", {}), "guess": guess, "mapping": mapping, "months": [], "closedMonths": [],
              "rows": 0, "matched": [], "unmatched": [], "refused": [], "badRows": [], "saved": False, "importId": None}
    if "seller" not in mapping or "amount" not in mapping:
        return answer                                   # the page asks which columns are the seller and the amount
    if "date" not in mapping and month_given is None:
        raise HrError("month: required when the file has no date column", "validation", 400, {"month": "required"})
    col = {f: names.index(c) for f, c in mapping.items()}
    sums: Dict[Tuple[str, date], List[Any]] = {}
    seen_rows = 0
    bad: List[dict] = []
    for number, r in enumerate(rows[at + 1:], start=at + 2):
        cell = lambda f: r[col[f]] if f in col and col[f] < len(r) else None    # noqa: E731
        seller = sheets.text(cell("seller"))
        if not seller:
            continue
        try:
            amount = sales_decimal(cell("amount"))
        except Ambiguous as exc:
            bad.append({"row": number, "seller": plain_cell(seller)[:120], "value": plain_cell(cell("amount"))[:60],
                        "reason": "unreadable" if isinstance(exc, Unreadable) else "ambiguous"})
            continue
        if amount is None:
            continue
        month = month_given
        if "date" in col:
            d = sheets.day(cell("date"))
            month = d.replace(day=1) if d else month_given
        if month is None:
            continue
        seen_rows += 1
        entry = sums.setdefault((seller, month), [Decimal(0), 0])
        entry[0] += amount
        entry[1] += 1
    if seen_rows > MAX_ROWS:
        raise HrError(f"file: more than {MAX_ROWS} rows", "validation", 400, {"file": "rows"})
    index = _employee_index(caller)
    per: Dict[Tuple[int, date], List[Any]] = {}
    refused: Dict[Tuple[int, date], List[Any]] = {}
    who: Dict[int, EmployeeProfile] = {}
    unmatched: Dict[str, List[Any]] = {}
    for (seller, month), (total, n) in sums.items():
        found = index.get(sheets.key(seller), [])
        if len({e.id for e in found}) != 1:
            u = unmatched.setdefault(seller, [Decimal(0), 0])
            u[0] += total
            u[1] += n
            continue
        emp = found[0]
        who[emp.id] = emp
        mine = caller.employee is not None and caller.employee.id == emp.id
        if mine or not caller.decides_for(emp):                     # 018: nobody sets their own pay; a manager their reports'
            e = refused.setdefault((emp.id, month), [Decimal(0), 0, "self" if mine else "not_direct"])
        else:
            e = per.setdefault((emp.id, month), [Decimal(0), 0])
        e[0] += total
        e[1] += n
    months = sorted({m for (_, m) in per} | {m for (_, m) in sums})
    closed = [m for m in months if calc.month_closed(m)]

    def person(eid: int, m: date, total: Decimal, n: int) -> dict:
        return {"employeeId": eid, "name": who[eid].full_name, "employeeNo": who[eid].legacy_id or str(eid),
                "month": m.strftime("%Y-%m"), "amount": max(0, calc.money(total * 100)), "rows": n}

    by_name = lambda kv: (kv[0][1], who[kv[0][0]].full_name)        # noqa: E731
    answer.update(months=[m.strftime("%Y-%m") for m in months], closedMonths=[m.strftime("%Y-%m") for m in closed], rows=seen_rows,
                  matched=[person(eid, m, total, n) for (eid, m), (total, n) in sorted(per.items(), key=by_name)],
                  refused=[dict(person(eid, m, total, n), reason=why) for (eid, m), (total, n, why) in sorted(refused.items(), key=by_name)],
                  unmatched=[{"seller": plain_cell(s)[:120], "amount": calc.money(t * 100), "rows": n} for s, (t, n) in sorted(unmatched.items())],
                  badRows=bad[:200], badRowsCount=len(bad))
    if dry:
        return answer
    if bad:
        raise HrError(f"{len(bad)} row(s) with an amount that cannot be read exactly (e.g. row {bad[0]['row']}): fix the file and send it again",
                      "validation", 400, {"file": "bad_rows"})
    with transaction.atomic():
        paying = Q(pk__in=[])
        for m in {m for (_, m) in per}:
            last = calc.month_end(m)
            paying |= Q(period_start__lte=last, period_end__gte=last)
        mark_stale("sales", paying)          # the open periods paying these months, locked: a freeze in flight goes first
        closed = [m for m in months if calc.month_closed(m)]                 # read again under the lock
        imp = SalesImport.objects.create(file_name=name, sheet=table.name, mapping=mapping, months=answer["months"], rows=seen_rows,
                                         matched=len(per), unmatched=len(unmatched), created_by=actor[:120])
        for (eid, month), (total, n) in per.items():
            if month in closed:
                continue
            SalesFigure.objects.update_or_create(employee_id=eid, month=month, defaults=dict(
                amount=max(0, calc.money(total * 100)), rows=n, source=imp))
    answer.update(saved=True, importId=imp.id, closedMonths=[m.strftime("%Y-%m") for m in closed])
    return answer


def list_sales(caller: HrCaller, params) -> List[dict]:
    qs = SalesFigure.objects.filter(employee__in=caller.visible()).select_related("employee").order_by("month", "employee__first_name", "employee__last_name")
    if params.get("month"):
        qs = qs.filter(month=_month(params["month"], "month"))
    return [{"employeeId": f.employee_id, "name": f.employee.full_name, "employeeNo": f.employee.legacy_id or str(f.employee_id),
             "month": f.month.strftime("%Y-%m"), "amount": f.amount, "importId": f.source_id, "rows": f.rows} for f in qs[:5000]]


# ------------------------------------------------------------------ rules: sales percent, KPI tiers, seniority, lateness
def sales_component() -> Optional[PayrollComponent]:
    return PayrollComponent.objects.filter(method=ComponentMethod.SALES_PERCENT).order_by("position", "id").first()


def lateness_rule() -> LatenessRule:
    return LatenessRule.objects.order_by("id").first() or LatenessRule.objects.create()


def rules_json() -> dict:
    c = sales_component()
    rule = lateness_rule()
    return {
        "sales": None if c is None else {"key": c.key, "enabled": c.enabled, "percent": _pct_text(c.percent), "labelUz": c.label,
                                         "labelRu": c.label_ru},
        "kpiTiers": [] if c is None else [{"id": t.id, "minSales": t.min_sales, "percent": _pct_text(t.percent)}
                                          for t in KpiTier.objects.filter(component=c).order_by("min_sales")],
        "seniority": [{"id": r.id, "months": r.months, "amount": r.amount, "repeat": r.repeat, "label": r.label, "labelRu": r.label_ru}
                      for r in SeniorityRule.objects.filter(active=True).order_by("months", "id")],
        "lateness": {"enabled": rule.enabled, "unit": rule.unit, "amount": rule.amount, "graceMinutes": rule.grace_minutes,
                     "monthlyCap": rule.monthly_cap, "labelUz": rule.label, "labelRu": rule.label_ru},
    }


def save_rules(body: dict) -> dict:
    """Any of `sales`, `kpiTiers`, `seniority`, `lateness`; a list given replaces the one kept. They apply to the
    next calculation of an open period (a calculated one becomes stale); a closed month keeps what it was paid by."""
    with transaction.atomic():
        if any(k in body for k in ("sales", "kpiTiers", "seniority", "lateness")):
            mark_stale("rules")
        if "sales" in body:
            s = body["sales"]
            if not isinstance(s, dict):
                raise HrError("sales: object expected", "validation", 400, {"sales": "object"})
            c = sales_component()
            if c is None:
                key = _text(s.get("key"), "sales.key", 60) or SALES_KEY
                if PayrollComponent.objects.filter(key=key).exists():
                    raise HrError("sales.key exists", "conflict", 409, {"sales.key": "exists"})
                c = PayrollComponent(key=key, kind=ComponentKind.EARNING, method=ComponentMethod.SALES_PERCENT, taxable=True,
                                     position=(PayrollComponent.objects.order_by("-position").values_list("position", flat=True).first() or 0) + 1)
            c.enabled = _bool(s.get("enabled", True), "sales.enabled")
            c.percent = _percent(s.get("percent"), "sales.percent", "0.01")
            c.label = _text(s.get("labelUz"), "sales.labelUz", 200) or "Sotuvdan foiz"
            c.label_ru = _text(s.get("labelRu"), "sales.labelRu", 200) or "Процент с продаж"
            c.save()
        if "kpiTiers" in body:
            tiers = body["kpiTiers"]
            c = sales_component()
            if not isinstance(tiers, list) or len(tiers) > 20:
                raise HrError("kpiTiers: list expected", "validation", 400, {"kpiTiers": "list"})
            if tiers and c is None:
                raise HrError("kpiTiers: set the sales percent first", "validation", 400, {"kpiTiers": "no_sales"})
            rows, seen = [], set()
            for i, t in enumerate(tiers):
                if not isinstance(t, dict):
                    raise HrError("kpiTiers: objects expected", "validation", 400, {"kpiTiers": "list"})
                minimum = _money(t.get("minSales"), f"kpiTiers.{i}.minSales", 1)
                if minimum in seen:
                    raise HrError("kpiTiers: the same threshold twice", "validation", 400, {f"kpiTiers.{i}.minSales": "duplicate"})
                seen.add(minimum)
                rows.append(KpiTier(component=c, min_sales=minimum, percent=_percent(t.get("percent"), f"kpiTiers.{i}.percent")))
            if c is not None:
                KpiTier.objects.filter(component=c).delete()
                KpiTier.objects.bulk_create(rows)
        if "seniority" in body:
            rules = body["seniority"]
            if not isinstance(rules, list) or len(rules) > 30:
                raise HrError("seniority: list expected", "validation", 400, {"seniority": "list"})
            rows, seen = [], set()
            for i, r in enumerate(rules):
                if not isinstance(r, dict):
                    raise HrError("seniority: objects expected", "validation", 400, {"seniority": "list"})
                repeat = r.get("repeat", "MONTHLY")
                if repeat not in SeniorityRepeat.values:
                    raise HrError("repeat: MONTHLY or ONCE", "validation", 400, {f"seniority.{i}.repeat": "choice"})
                months = _int(r.get("months"), f"seniority.{i}.months", 1, 600)
                if (months, repeat) in seen:
                    raise HrError("seniority: the same rule twice", "validation", 400, {f"seniority.{i}.months": "duplicate"})
                seen.add((months, repeat))
                rows.append(SeniorityRule(months=months, amount=_money(r.get("amount"), f"seniority.{i}.amount", 1), repeat=repeat,
                                          label=_text(r.get("label"), f"seniority.{i}.label", 200),
                                          label_ru=_text(r.get("labelRu"), f"seniority.{i}.labelRu", 200)))
            SeniorityRule.objects.all().delete()
            SeniorityRule.objects.bulk_create(rows)
        if "lateness" in body:
            lr = body["lateness"]
            if not isinstance(lr, dict):
                raise HrError("lateness: object expected", "validation", 400, {"lateness": "object"})
            rule = lateness_rule()
            if "enabled" in lr:
                rule.enabled = _bool(lr["enabled"], "lateness.enabled")
            if "unit" in lr:
                if lr["unit"] not in LatenessUnit.values:
                    raise HrError("lateness.unit: MINUTE, HOUR or DAY", "validation", 400, {"lateness.unit": "choice"})
                rule.unit = lr["unit"]
            if "amount" in lr:
                rule.amount = _money(lr["amount"], "lateness.amount")
            if "graceMinutes" in lr:
                rule.grace_minutes = _int(lr["graceMinutes"], "lateness.graceMinutes", 0, 600)
            if "monthlyCap" in lr:
                rule.monthly_cap = _money(lr["monthlyCap"], "lateness.monthlyCap")
            if "labelUz" in lr:
                rule.label = _text(lr["labelUz"], "lateness.labelUz", 200) or "Kechikish jarimasi"
            if "labelRu" in lr:
                rule.label_ru = _text(lr["labelRu"], "lateness.labelRu", 200) or "Штраф за опоздание"
            if rule.enabled and not rule.amount:
                raise HrError("lateness.amount: required when on", "validation", 400, {"lateness.amount": "required"})
            rule.save()
    return rules_json()


# ------------------------------------------------------------------ a period's summary, the archive
def _row(r: PayrollRecord) -> dict:
    emp = r.employee
    lines = sorted(r.lines.all(), key=lambda l: (l.position, l.id))
    return {"recordId": r.id, "employeeId": emp.id, "name": emp.full_name, "employeeNo": emp.legacy_id or str(emp.id),
            "department": emp.department.name if emp.department_id else "", "base": r.base_salary, "actual": r.actual,
            "gross": r.gross, "totalDeductions": r.total_deductions, "net": r.net, "lines": [line_v2_json(l) for l in lines],
            "baseReason": r.base_reason, "baseReasonRu": r.base_reason_ru or r.base_reason}


def _records(caller: HrCaller, period: PayrollPeriod):
    return list(PayrollRecord.objects.filter(period=period, employee__in=caller.visible())
                .select_related("employee", "employee__department").prefetch_related("lines").order_by("employee__first_name", "employee__last_name", "id"))


def _totals(records: List[PayrollRecord]) -> dict:
    by: Dict[str, int] = {"BASE": 0}
    for r in records:
        by["BASE"] += r.actual
        for l in r.lines.all():
            by[l.category] = by.get(l.category, 0) + l.amount
    return {"employees": len(records), "gross": sum(r.gross for r in records), "deductions": sum(r.total_deductions for r in records),
            "net": sum(r.net for r in records), "byCategory": by}


def period_summary(caller: HrCaller, period_id: int) -> dict:
    period = _period(period_id, "period")
    records = _records(caller, period)
    warnings = []
    if period.status != PeriodStatus.DRAFT:
        c = sales_component()
        months = calc.sales_months(period.period_start, period.period_end)
        if c is not None and c.enabled and months and not SalesFigure.objects.filter(month__in=months).exists():
            warnings.append({"code": "no_sales_import", "count": 1})
        no_base = sum(1 for r in records if not r.base_salary and not any(l.category == "COMMISSION" for l in r.lines.all()))
        if no_base:
            warnings.append({"code": "no_base_salary", "count": no_base})
        negative = sum(1 for r in records if r.net < 0)
        if negative:
            warnings.append({"code": "negative_net", "count": negative})
        capped = 0
        for a in (Advance.objects.filter(employee__in=[r.employee_id for r in records], status__in=[AdvanceStatus.OPEN, AdvanceStatus.CLOSED],
                                         start_month__lte=period.period_end).prefetch_related("repayments")):
            here = sum(x.amount for x in a.repayments.all() if x.period_id == period.id)
            before = a.principal - sum(x.amount for x in a.repayments.all() if x.period_id != period.id)
            if min(a.installment, max(0, before)) > here:
                capped += 1
        if capped:
            warnings.append({"code": "open_advances_capped", "count": capped})
    return {"period": period_json(period), "totals": _totals(records), "warnings": warnings, "records": [_row(r) for r in records]}


def _archive_period(caller: HrCaller, period_id: int) -> PayrollPeriod:
    p = _period(period_id, "period")
    if not p.immutable:
        raise HrError("not found", "not_found", 404)                # the archive holds closed months only
    return p


def archive_list(caller: HrCaller) -> List[dict]:
    out = []
    visible = caller.visible()
    for p in PayrollPeriod.objects.filter(status__in=CLOSED).order_by("-period_start"):
        agg = PayrollRecord.objects.filter(period=p, employee__in=visible).aggregate(
            employees=Count("id"), gross=Sum("gross"), deductions=Sum("total_deductions"), net=Sum("net"))
        out.append({**period_json(p), "employees": agg["employees"] or 0, "gross": agg["gross"] or 0,
                    "deductions": agg["deductions"] or 0, "net": agg["net"] or 0})
    return out


def archive_detail(caller: HrCaller, period_id: int) -> dict:
    p = _archive_period(caller, period_id)
    records = _records(caller, p)
    return {"period": period_json(p), "totals": _totals(records), "records": [_row(r) for r in records]}


def _som(minor: int) -> Decimal:
    return Decimal(int(minor)) / 100


def archive_xlsx(caller: HrCaller, period_id: int) -> Tuple[bytes, str, int]:
    """The closed month as an Excel file: one sheet per person's totals, one with every line and its reason (Uzbek and
    Russian). Amounts in so'm as exact numbers; text cells safe from formula injection."""
    from hrapp import xlsx
    p = _archive_period(caller, period_id)
    records = _records(caller, p)
    month = p.period_start.strftime("%Y-%m")
    people = xlsx.Sheet(
        "Hisob-kitob · Расчёт",
        ["Xodim / Сотрудник", "Tabel № / Таб. №", "Boʻlim / Отдел", "Oklad / Оклад", "Hisoblangan oklad / Начисленный оклад",
         "Jami hisoblangan / Начислено", "Ushlab qolingan / Удержано", "Qoʻlga / К выплате"],
        [[plain_cell(r.employee.full_name), plain_cell(r.employee.legacy_id or str(r.employee_id)),
          plain_cell(r.employee.department.name if r.employee.department_id else ""), _som(r.base_salary), _som(r.actual),
          _som(r.gross), _som(r.total_deductions), _som(r.net)] for r in records],
        total=["Jami / Итого", "", "", "", _som(sum(r.actual for r in records)), _som(sum(r.gross for r in records)),
               _som(sum(r.total_deductions for r in records)), _som(sum(r.net for r in records))])
    detail_rows = []
    for r in records:
        if r.actual or r.base_salary:
            detail_rows.append([plain_cell(r.employee.full_name), "BASE", "Asosiy maosh", "Основной оклад", f"{r.worked_days} ish kuni",
                                f"Рабочих дней: {r.worked_days}", _som(r.actual)])
        for l in sorted(r.lines.all(), key=lambda l: (l.position, l.id)):
            detail_rows.append([plain_cell(r.employee.full_name), l.category, plain_cell(l.label), plain_cell(l.label_ru or l.label),
                                plain_cell(l.reason), plain_cell(l.reason_ru or l.reason), _som(l.amount)])
    lines = xlsx.Sheet("Qatorlar · Строки",
                       ["Xodim / Сотрудник", "Turi / Тип", "Nomi", "Название", "Sabab", "Причина", "Summa / Сумма"], detail_rows)
    return xlsx.build([people, lines]), f"payroll-{month}.xlsx", len(records)
