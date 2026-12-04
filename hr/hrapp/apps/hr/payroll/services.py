"""Payroll business logic: scope, masking, the period state machine, calculation, serialization. Views stay thin.

Amounts in and out are minor units; the frontend's api/*.ts divides by 100 for display. Nothing here logs an amount or
an account number.
"""

from __future__ import annotations

import csv
import io
from contextlib import contextmanager
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any, Iterable, Iterator, Optional

from django.db import OperationalError, connection, transaction
from django.db.models import Q
from django.utils import timezone

from hrapp.apps.hr.access import HrCaller, HrError
from hrapp.apps.hr.core.models import EmployeeProfile, EmploymentType
from hrapp.runtime.clock import company_date

from .models import (AdjustmentSource, AdjustmentStatus, Advance, AdvanceRepayment, AdvanceStatus, ComponentKind, ComponentMethod,
                     Eligibility, LatenessRule, LineCategory, PayCycle, PayrollAdjustment, PayrollComponent, PayrollPeriod, OvertimeType,
                     PayrollProfile, PayrollRecord, PayrollRecordLine, PayrollSettings, Payslip, PayslipLine, PayslipStatus, PeriodStatus,
                     RepeatUnit, SalaryBasis, SalaryChange, is_deduction)

TRANSITIONS = {
    "calculate": (PeriodStatus.DRAFT, PeriodStatus.CALCULATED),
    "recalculate": (PeriodStatus.CALCULATED, PeriodStatus.CALCULATED),
    "freeze": (PeriodStatus.CALCULATED, PeriodStatus.FROZEN),
    "mark-paid": (PeriodStatus.FROZEN, PeriodStatus.PAID),
}

MINUTES_PER_DAY = 8 * 60

# What made a calculated period stale (0007_payroll_fix; 18.11, second round: employee, cycle, attendance, inputs): the
# page names each, in Uzbek and Russian. `inputs` = the freeze recalculated the period and got other money: something
# the calculation reads changed by a way that named nothing (decision 018, "second round").
STALE_REASONS = ("adjustment", "correction", "advance", "sales", "manual", "salary", "rules", "employee", "cycle", "attendance",
                 "inputs")
# The first salary ever set for someone applies from the start unless a day is given (no salary before it to keep).
SINCE_ALWAYS = date(2000, 1, 1)
# pg_advisory_xact_lock key: periods are created one at a time, so two overlapping ones never pass the check together.
PERIOD_CREATE_LOCK = 0x68725F706179  # "hr_pay"
# How long a page's write waits for a calculation or a freeze holding the period (then 409 `busy`, "try again"):
# never a page hanging for as long as a big calculation runs.
LOCK_WAIT_MS = 15_000


# ------------------------------------------------------------------ helpers
def mask_account(number: str) -> str:
    """`**** 1234` — the only form of an account number a list or detail answer carries."""
    digits = "".join(ch for ch in (number or "") if ch.isalnum())
    return f"**** {digits[-4:]}" if len(digits) >= 4 else ("****" if digits else "")


def parse_date(value: Any, field: str) -> date:
    try:
        return date.fromisoformat(str(value))
    except (TypeError, ValueError):
        raise HrError(f"{field}: YYYY-MM-DD expected", "validation", 400, {field: "date"})


def month_end(day: date) -> date:
    nxt = date(day.year + (day.month // 12), day.month % 12 + 1, 1)
    return nxt - timedelta(days=1)


def _is_id(ref: Any) -> bool:
    text = str(ref)
    return text.isascii() and text.isdigit() and len(text) <= 18


def employee_in_scope(caller: HrCaller, ref: str) -> EmployeeProfile:
    """An employee by numeric id or legacy id, within the caller's scope — else 404 (never 403)."""
    qs = caller.visible()
    found = qs.filter(id=int(ref)).first() if _is_id(ref) else qs.filter(legacy_id=str(ref)).first()
    if found is None:
        raise HrError("not found", "not_found", 404)
    return found


def _int(value: Any, field: str, low: int = -10**9, high: int = 10**9) -> int:
    """A whole number within [low, high] — else 400 naming the field (never echoing the value)."""
    if isinstance(value, bool) or not isinstance(value, (int, str)):
        raise HrError(f"{field}: whole number expected", "validation", 400, {field: "number"})
    try:
        n = int(value)
    except ValueError:
        raise HrError(f"{field}: whole number expected", "validation", 400, {field: "number"})
    if not low <= n <= high:
        raise HrError(f"{field}: out of range", "validation", 400, {field: "range"})
    return n


def _decimal(value: Any, field: str, low: str, high: str) -> Decimal:
    try:
        d = Decimal(str(value))
    except (InvalidOperation, ValueError):
        raise HrError(f"{field}: number expected", "validation", 400, {field: "number"})
    if not d.is_finite() or not Decimal(low) <= d <= Decimal(high):
        raise HrError(f"{field}: out of range", "validation", 400, {field: "range"})
    return d.quantize(Decimal("0.01"))


def _items(value: Any, field: str, limit: int = 200) -> list[dict]:
    """A JSON list of objects (None = empty) — else 400."""
    value = [] if value is None else value
    if not isinstance(value, list) or len(value) > limit or not all(isinstance(v, dict) for v in value):
        raise HrError(f"{field}: list of objects expected", "validation", 400, {field: "list"})
    return value


def settings_row() -> PayrollSettings:
    row = PayrollSettings.objects.order_by("id").first()
    return row or PayrollSettings.objects.create()


# ------------------------------------------------------------------ serialization
def employee_ref(emp: EmployeeProfile) -> dict:
    return {"id": emp.id, "legacyId": emp.legacy_id, "name": emp.full_name, "email": emp.work_email,
            "department": emp.department.name if emp.department_id else "",
            "jobTitle": emp.job_title.name if emp.job_title_id else "", "status": emp.status,
            "employmentType": emp.employment_type, "avatarUrl": emp.avatar_url,
            "employeeNo": emp.legacy_id or str(emp.id), "office": emp.office.name if emp.office_id else "",
            # the page always formats a date: without a hire date, the day the HR record was made stands in
            "joinDate": (emp.hired_at or emp.created_at.date()).isoformat()}


def line_json(line: PayrollRecordLine) -> dict:
    out = {"label": line.label, "amount": line.amount}
    if line.category == LineCategory.OVERTIME:
        out.update(minutes=line.minutes, type=line.overtime_type or "Regular")
    return out


def line_v2_json(line: PayrollRecordLine) -> dict:
    """Every line with its category and why (payroll v2): what the payslip explains, in both languages."""
    return {"id": line.id, "category": line.category, "label": line.label, "labelRu": line.label_ru or line.label,
            "reason": line.reason, "reasonRu": line.reason_ru or line.reason, "amount": line.amount}


def record_json(record: PayrollRecord, lines: Optional[Iterable[PayrollRecordLine]] = None) -> dict:
    lines = list(lines if lines is not None else record.lines.all())
    by = lambda cat: [line_json(l) for l in lines if l.category == cat]  # noqa: E731
    return {
        "id": record.id, "legacyId": record.legacy_id, "employeeId": record.employee_id, "periodId": record.period_id,
        "periodStart": record.period.period_start.isoformat(), "periodEnd": record.period.period_end.isoformat(),
        "status": record.period.status, "currency": record.currency,
        "salary": record.base_salary, "actual": record.actual, "gross": record.gross,
        "totalDeductions": record.total_deductions, "net": record.net,
        "recurringItems": by(LineCategory.RECURRING), "oneOffItems": by(LineCategory.ONE_OFF),
        "offsetItems": by(LineCategory.OFFSET), "overtimeEntries": by(LineCategory.OVERTIME),
        "deductions": by(LineCategory.DEDUCTION),
        "lines": [line_v2_json(l) for l in sorted(lines, key=lambda l: (l.position, l.id or 0))],
        "attendance": {"deficitMinutes": record.deficit_minutes, "actualMinutes": record.actual_minutes},
        "workedDays": record.worked_days, "carryOverMinutes": record.carry_over_minutes,
        "baseReason": record.base_reason, "baseReasonRu": record.base_reason_ru or record.base_reason,
    }


NO_BANK = {"bankName": "", "branch": "", "swift": None, "accountName": "", "accountNumber": "", "iban": None}


def profile_json(profile: Optional[PayrollProfile], emp: EmployeeProfile, reveal: bool = False, bank: bool = True) -> dict:
    """The payroll profile. `bank` False (the caller lacks hr.bank_info.view): no bank detail at all. The account
    number is masked unless `reveal` (services.reveal_bank only)."""
    if profile is None:
        return {"id": emp.id, "baseSalary": 0, "salaryInForce": 0, "currency": "UZS", "bank": dict(NO_BANK), "bankVisible": bank,
                "dependents": [], "lastWorkingDate": None}
    from .calc import salary_on
    return {
        "id": emp.id, "baseSalary": profile.base_salary, "salaryInForce": salary_on(emp, profile, company_date()),
        "currency": profile.currency, "bankVisible": bank,
        "bank": dict(NO_BANK) if not bank else {
            "bankName": profile.bank_name, "branch": profile.bank_branch, "swift": profile.bank_swift or None,
            "accountName": profile.account_name,
            "accountNumber": profile.account_number if reveal else mask_account(profile.account_number),
            "iban": (profile.iban if reveal else mask_account(profile.iban)) or None},
        "dependents": list(profile.dependents or []),
        "lastWorkingDate": profile.last_working_date.isoformat() if profile.last_working_date else None,
    }


def settings_json(row: PayrollSettings) -> dict:
    return {
        "id": "general", "currency": row.currency,
        "salaryBasis": "fixed-day" if row.salary_basis == SalaryBasis.FIXED_DAY else "calendar-day",
        "workingDays": row.working_days, "overtimeMultiplier": f"{row.overtime_multiplier.normalize():f}",
        "overtimeRounding": str(row.overtime_rounding_minutes),
        "components": [{"key": c.key, "label": c.label, "enabled": c.enabled, "taxable": c.taxable, "kind": c.kind,
                        "method": c.method, "amount": c.amount, "percent": f"{c.percent.normalize():f}"}
                       for c in PayrollComponent.objects.all()],
    }


def cycle_json(c: PayCycle) -> dict:
    return {"id": c.id, "legacyId": c.legacy_id, "name": c.name, "description": c.description, "repeatEvery": c.repeat_every,
            "repeatUnit": c.repeat_unit.capitalize(), "cutOffDate": c.cut_off_date.isoformat(),
            "personInChargeId": c.person_in_charge_id,
            "personInChargeLegacyId": c.person_in_charge.legacy_id if c.person_in_charge_id else None, "reviewDaysBefore": c.review_days_before,
            "criteria": c.criteria.lower().replace("_", "-"), "createdAt": c.created_at.date().isoformat()}


def period_json(p: PayrollPeriod) -> dict:
    return {"id": p.id, "legacyId": p.legacy_id, "payCycleId": p.pay_cycle_id, "periodStart": p.period_start.isoformat(),
            "periodEnd": p.period_end.isoformat(), "payDate": p.pay_date.isoformat() if p.pay_date else None,
            "status": p.status, "records": p.records.count(), "closed": p.immutable,
            "calculatedAt": p.calculated_at.isoformat() if p.calculated_at else None,
            "frozenAt": p.frozen_at.isoformat() if p.frozen_at else None, "paidAt": p.paid_at.isoformat() if p.paid_at else None,
            "stale": p.stale, "staleSince": p.stale_since.isoformat() if p.stale_since else None,
            "staleReasons": list(p.stale_reasons or [])}


# ------------------------------------------------------------------ locks and staleness (0007_payroll_fix)
@contextmanager
def bounded_wait() -> Iterator[None]:
    """A page's write waits at most LOCK_WAIT_MS for a period a calculation or a freeze holds, then gets 409 `busy`
    ("a calculation is running, try again") instead of hanging (18.11, second round). Only the lock taken inside is
    bounded: the transaction's later statements wait as before. Call it inside the writer's transaction."""
    with connection.cursor() as cursor:
        cursor.execute(f"SET LOCAL lock_timeout = '{int(LOCK_WAIT_MS)}ms'")
    try:
        yield
    except OperationalError as exc:
        if getattr(exc.__cause__, "sqlstate", None) == "55P03":         # lock_not_available
            raise HrError("a payroll calculation or freeze is running: try again in a minute", "busy", 409)
        raise
    with connection.cursor() as cursor:
        cursor.execute("SET LOCAL lock_timeout = DEFAULT")


def lock_open_period(period_id: Any, field: str = "periodId") -> PayrollPeriod:
    """The period row locked FOR UPDATE for the rest of the caller's transaction, refused (409 `state`) when it is
    closed. Every writer of a period's money takes this lock first — as the freeze does — so a write and a freeze never
    pass each other: the one that comes second sees what the first committed. Waits at most LOCK_WAIT_MS (409 `busy`)."""
    with bounded_wait():
        period = PayrollPeriod.objects.select_for_update().filter(id=_int(period_id, field, 1, 2**62)).first()
    if period is None:
        raise HrError("not found", "not_found", 404)
    if period.immutable:
        raise HrError(f"period is {period.status}: closed months are read-only, add a correction to the next open period", "state", 409)
    return period


def mark_stale(reason: str, where: Optional[Q] = None, wait: bool = True) -> list[int]:
    """Every CALCULATED period matching `where` (all of them without it) becomes stale: something its calculation read
    has changed, so it must be recalculated before it is frozen. Every OPEN period matching is locked FOR UPDATE, in id
    order (the order of every other writer), before the caller writes: a freeze or a calculation in flight finishes
    first (the period it froze is no longer open; the DRAFT it calculated is CALCULATED now, and is marked), and one
    that starts later waits for the caller's change. A DRAFT is calculated anyway; a closed period never changes. Call
    it inside the writer's transaction, before the write. The wait is bounded (409 `busy`).

    `wait=False` (attendance: a clock-in never waits for payroll) skips a period a calculation or a freeze holds right
    now; the freeze's own recalculation (`drift`) still finds what that change moved."""
    assert reason in STALE_REASONS, reason
    qs = PayrollPeriod.objects.select_for_update(skip_locked=not wait).filter(status__in=(PeriodStatus.DRAFT, PeriodStatus.CALCULATED))
    if where is not None:
        qs = qs.filter(where)
    now = timezone.now()
    marked = []
    with transaction.atomic():
        with bounded_wait():
            periods = list(qs.order_by("id"))
        for p in periods:
            if p.status != PeriodStatus.CALCULATED:
                continue
            reasons = sorted(set(p.stale_reasons or []) | {reason})
            if p.stale_since is None or reasons != list(p.stale_reasons or []):
                p.stale_since = p.stale_since or now
                p.stale_reasons = reasons
                p.save(update_fields=["stale_since", "stale_reasons"])
            marked.append(p.id)
    return marked


def employee_changed(since: Optional[date] = None) -> list[int]:
    """Something the calculation reads about a person changed (a new person, status, employment type, hire date, last
    working day — the base is paid from the hire date up to the last working day): the calculated periods ending on or
    after `since` (all without it) become stale, reason `employee`. Called by the employees module and the profile,
    inside the writer's transaction, before the write."""
    return mark_stale("employee", Q(period_end__gte=since) if since else None)


def payroll_reads_attendance() -> bool:
    """Whether a calculation reads the attendance module now: the automatic lateness fine is on, or the module offers
    worked minutes (then the base is paid by them)."""
    rule = LatenessRule.objects.order_by("id").first()
    if rule is not None and rule.enabled and rule.amount > 0:
        return True
    try:
        from hrapp.apps.hr.attendance import services as att
    except Exception:  # noqa: BLE001
        return False
    return hasattr(att, "worked_minutes")


def attendance_changed(first: Optional[date] = None, last: Optional[date] = None) -> list[int]:
    """Attendance of the days first..last (every day without them: `late_after` changed) was written: the calculated
    periods holding those days become stale, reason `attendance` — only while payroll reads attendance at all. Never
    waits for a calculation (a clock-in is never held up by payroll): the freeze's recalculation is the backstop."""
    if not payroll_reads_attendance():
        return []
    where = None
    if first is not None:
        where = Q(period_start__lte=last or first, period_end__gte=first)
    return mark_stale("attendance", where, wait=False)


def not_for_self(caller: HrCaller, emp: EmployeeProfile) -> None:
    """Nobody changes their own pay (decision 018): never oneself; scope ALL anyone; a manager (TEAM) their direct
    reports only; SELF nobody."""
    if caller.employee is not None and caller.employee.id == emp.id:
        raise HrError("not for yourself", "forbidden", 403)
    if not caller.decides_for(emp):
        raise HrError("only for your direct reports", "forbidden", 403)


def _slip_line(l: PayslipLine) -> dict:
    return {"label": l.label, "amount": l.amount, "labelRu": l.label_ru or l.label, "reason": l.reason,
            "reasonRu": l.reason_ru or l.reason, "category": l.category}


def payslip_json(slip: Payslip) -> dict:
    lines = list(slip.lines.all())
    return {
        "id": slip.id, "legacyId": slip.legacy_id, "employeeId": slip.employee_id,
        "periodStart": slip.period_start.isoformat(), "periodEnd": slip.period_end.isoformat(),
        "payDate": slip.pay_date.isoformat(), "status": slip.status, "currency": slip.currency,
        "earnings": [_slip_line(l) for l in lines if l.kind == ComponentKind.EARNING],
        "deductions": [_slip_line(l) for l in lines if l.kind == ComponentKind.DEDUCTION],
        "grossPay": slip.gross, "totalDeductions": slip.total_deductions, "netPay": slip.net,
        "workedDays": slip.worked_days, "overtimeMinutes": slip.overtime_minutes,
        "bank": {"bankName": slip.bank_name, "accountNumber": slip.account_masked},
    }


# ------------------------------------------------------------------ reads
def _range(params) -> tuple[date, date]:
    start = parse_date(params.get("from") or "2000-01-01", "from").replace(day=1)
    end = parse_date(params.get("to") or "2100-01-01", "to")
    if end < start:
        raise HrError("to before from", "validation", 400, {"to": "range"})
    return start, end


def records_in(caller: HrCaller, params, employee: Optional[EmployeeProfile] = None):
    start, end = _range(params)
    qs = (PayrollRecord.objects.filter(employee__in=caller.visible(), period__period_start__gte=start, period__period_start__lte=end)
          .select_related("period", "employee", "employee__department", "employee__job_title", "employee__office")
          .prefetch_related("lines").order_by("period__period_start"))
    if employee is not None:
        qs = qs.filter(employee=employee)
    if params.get("period"):
        qs = qs.filter(period_id=_int(params["period"], "period", 1, 2**62))
    return qs


def _totals(records: list[PayrollRecord]) -> dict:
    total = {"periods": len(records), "salary": 0, "actual": 0, "recurring": 0, "oneOff": 0, "offset": 0, "overtime": 0,
             "commission": 0, "kpi": 0, "seniority": 0, "bonus": 0, "correction": 0, "fines": 0, "advances": 0, "net": 0}
    cat = {LineCategory.RECURRING: "recurring", LineCategory.ONE_OFF: "oneOff", LineCategory.OFFSET: "offset", LineCategory.OVERTIME: "overtime",
           LineCategory.COMMISSION: "commission", LineCategory.KPI: "kpi", LineCategory.SENIORITY: "seniority", LineCategory.BONUS: "bonus",
           LineCategory.CORRECTION: "correction", LineCategory.FINE: "fines", LineCategory.ADVANCE: "advances", LineCategory.DEBT: "advances"}
    for r in records:
        total["salary"] += r.base_salary
        total["actual"] += r.actual
        total["net"] += r.net
        for line in r.lines.all():
            key = cat.get(line.category)
            if key:
                total[key] += line.amount
    # total compensation: the base actually paid, every earning and the signed offsets and corrections (as before v2,
    # plus the v2 earnings: commission, KPI, seniority, bonuses)
    total["totalComp"] = sum(total[k] for k in ("actual", "recurring", "oneOff", "offset", "overtime", "commission", "kpi", "seniority",
                                                 "bonus", "correction"))
    return total


def list_rows(caller: HrCaller, params) -> list[dict]:
    """The Employee Payroll table: one aggregated row per visible employee with records in the range."""
    query = (params.get("query") or "").strip().lower()
    department = (params.get("department") or "").strip()
    grouped: dict[int, list[PayrollRecord]] = {}
    for r in records_in(caller, params):
        grouped.setdefault(r.employee_id, []).append(r)
    rows = []
    for emp_id, recs in grouped.items():
        emp = recs[0].employee
        if department and (emp.department.name if emp.department_id else "") != department:
            continue
        if query and query not in f"{emp.full_name} {emp.work_email} {emp.legacy_id or ''}".lower():
            continue
        rows.append({**employee_ref(emp), "employeeId": emp.id, "employeeNo": emp.legacy_id or str(emp.id), **_totals(recs)})
    rows.sort(key=lambda r: r["name"])
    return rows


def employee_detail(caller: HrCaller, ref: str, params, bank: bool = False) -> dict:
    emp = employee_in_scope(caller, ref)
    recs = list(records_in(caller, params, emp))
    start, end = _range(params)

    def with_period(cat):
        return [{**line_json(l), "period": f"{r.period.period_start.isoformat()}..{r.period.period_end.isoformat()}", "recordId": r.id}
                for r in recs for l in r.lines.all() if l.category == cat]

    profile = PayrollProfile.objects.filter(employee=emp).first()
    return {
        "employee": employee_ref(emp), "range": {"from": start.isoformat(), "to": end.isoformat()}, "totals": _totals(recs),
        "records": [record_json(r) for r in recs],
        "recurringItems": with_period(LineCategory.RECURRING), "oneOffItems": with_period(LineCategory.ONE_OFF),
        "offsetItems": with_period(LineCategory.OFFSET), "overtimeEntries": with_period(LineCategory.OVERTIME),
        "attendance": [{"periodStart": r.period.period_start.isoformat(), "periodEnd": r.period.period_end.isoformat(),
                        "deficitMinutes": r.deficit_minutes, "actualMinutes": r.actual_minutes} for r in recs],
        "carryOverMinutes": sum(r.carry_over_minutes for r in recs),
        "profile": profile_json(profile, emp, bank=bank),
    }


def reveal_bank(caller: HrCaller, ref: str) -> dict:
    """The full account number — the view requires hr.bank_info.edit and audits the reveal (D2)."""
    emp = employee_in_scope(caller, ref)
    return profile_json(PayrollProfile.objects.filter(employee=emp).first(), emp, reveal=True)


BANK_FIELDS = (("bankName", "bank_name"), ("branch", "bank_branch"), ("swift", "bank_swift"), ("accountName", "account_name"),
               ("accountNumber", "account_number"), ("iban", "iban"))
RELATIONSHIPS = ("Spouse", "Child", "Parent")


def _closed_paid_until(emp: EmployeeProfile) -> Optional[date]:
    """The last day of the last closed (FROZEN / PAID) period that paid `emp`, or None."""
    return (PayrollRecord.objects.filter(employee=emp, period__status__in=(PeriodStatus.FROZEN, PeriodStatus.PAID))
            .order_by("-period__period_end").values_list("period__period_end", flat=True).first())


def save_profile(caller: HrCaller, ref: str, body: dict, may_bank: bool = False, actor: str = "") -> dict:
    """Base salary, dependents, last working date (hr.payroll.edit); bank fields only with hr.bank_info.edit
    (`may_bank`) — otherwise a body carrying `bank` is refused, 403. A change of the base salary is kept as a
    SalaryChange row (from, to, from which day — `salaryEffectiveFrom`, default today; the first salary ever, from the
    start (or, for someone a closed month paid already, from the day after it) — why — `salaryReason` — and who), so a
    salary never changes silently. A month is paid by the calendar days each salary was in force (calc.base_pay, 18.11),
    so the calculated periods ending on or after that day become stale. A change is compared with the salary the
    history has in force that day, not with the profile's last number (P6): the same amount brought forward is a change.
    A day inside a month a closed period paid this person is refused (409 `closed_month`): that month never changes, its
    difference is a correction in the next open month (P5). Never for oneself, and a manager only for a direct report
    (403)."""
    emp = employee_in_scope(caller, ref)
    not_for_self(caller, emp)                                     # nobody raises their own salary (decision 018)
    bank = body.get("bank")
    if bank is not None and not may_bank:
        raise HrError("bank details need hr.bank_info.edit", "forbidden", 403)
    if bank is not None and not isinstance(bank, dict):
        raise HrError("bank: object expected", "validation", 400, {"bank": "object"})
    profile, _ = PayrollProfile.objects.get_or_create(employee=emp, defaults={"account_name": emp.full_name})
    salary_change = None
    if "baseSalary" in body:
        from . import calc
        old_salary = profile.base_salary
        new_salary = _amount(body["baseSalary"], "baseSalary")
        if new_salary < 0:
            raise HrError("baseSalary: out of range", "validation", 400, {"baseSalary": "range"})
        history = calc._changes(emp)
        paid_until = _closed_paid_until(emp)
        if body.get("salaryEffectiveFrom"):
            effective = parse_date(body["salaryEffectiveFrom"], "salaryEffectiveFrom")
            if paid_until is not None and effective <= paid_until:
                raise HrError(f"salaryEffectiveFrom: {effective.isoformat()} is in a closed month (paid until {paid_until.isoformat()}): "
                              f"date the change from {(paid_until + timedelta(days=1)).isoformat()} or later, and add a correction "
                              "for the closed month's difference", "closed_month", 409,
                              {"salaryEffectiveFrom": "closed_month", "paidUntil": paid_until.isoformat()})
        elif not history and not old_salary:
            # the first salary: there was none before it to keep — from the start, or after what closed months paid
            effective = SINCE_ALWAYS if paid_until is None else paid_until + timedelta(days=1)
        else:
            effective = company_date()
            if paid_until is not None and effective <= paid_until:
                effective = paid_until + timedelta(days=1)
        # what the history pays that day (a change dated ahead may already sit in the profile): P6
        in_force = calc._in_force(history, profile, effective)       # no history: the profile's (= old_salary)
        if new_salary != in_force:
            # "from" is the salary the history pays the day before
            before = calc._in_force(history, None, effective - timedelta(days=1)) if history else old_salary
            salary_change = SalaryChange(employee=emp, old_amount=before, new_amount=new_salary, effective_from=effective,
                                         reason=str(body.get("salaryReason") or "").strip()[:500], changed_by=actor[:120])
        profile.base_salary = new_salary
    for key, field in BANK_FIELDS:
        value = (bank or {}).get(key)
        if value is None or "*" in str(value):                    # a masked value sent back changes nothing
            continue
        if not isinstance(value, str) or len(value) > 120:
            raise HrError(f"bank.{key}: text expected", "validation", 400, {f"bank.{key}": "text"})
        setattr(profile, field, value.strip())
    if "dependents" in body:
        profile.dependents = [
            {"name": str(d.get("name", "")).strip()[:120],
             "relationship": d.get("relationship") if d.get("relationship") in RELATIONSHIPS else "Child"}
            for d in _items(body["dependents"], "dependents", 20)]
    last_moved = None
    if "lastWorkingDate" in body:
        before_last = profile.last_working_date
        profile.last_working_date = parse_date(body["lastWorkingDate"], "lastWorkingDate") if body["lastWorkingDate"] else None
        if profile.last_working_date != before_last:               # the last month is paid up to it (18.11, P4)
            days = [d for d in (before_last, profile.last_working_date) if d is not None]
            last_moved = min(days)
    with transaction.atomic():
        if salary_change is not None:
            # a month is paid by the days each salary was in force: those ending on or after the change are stale
            mark_stale("salary", Q(period_end__gte=salary_change.effective_from))
        if last_moved is not None:
            employee_changed(last_moved)
        profile.save()
        if salary_change is not None:
            salary_change.save()
    return profile_json(profile, emp, bank=may_bank)


def _amount(value: Any, field: str) -> int:
    if isinstance(value, bool) or (isinstance(value, float) and not value.is_integer()):
        raise HrError(f"{field}: integer minor units expected", "validation", 400, {field: "amount"})
    try:
        n = int(value)
    except (TypeError, ValueError, OverflowError):
        raise HrError(f"{field}: integer minor units expected", "validation", 400, {field: "amount"})
    if abs(n) > 10**15:
        raise HrError(f"{field}: out of range", "validation", 400, {field: "amount"})
    return n


# ------------------------------------------------------------------ settings, components, cycles
def update_settings(body: dict) -> dict:
    row = settings_row()
    if "currency" in body:
        cur = str(body["currency"]).upper()
        if len(cur) != 3 or not cur.isascii() or not cur.isalpha():
            raise HrError("currency: ISO code", "validation", 400, {"currency": "iso"})
        row.currency = cur
    if "salaryBasis" in body:
        if body["salaryBasis"] not in ("fixed-day", "calendar-day"):
            raise HrError("salaryBasis", "validation", 400, {"salaryBasis": "choice"})
        row.salary_basis = SalaryBasis.CALENDAR_DAY if body["salaryBasis"] == "calendar-day" else SalaryBasis.FIXED_DAY
    if "workingDays" in body:
        row.working_days = _int(body["workingDays"], "workingDays", 1, 31)
    if "overtimeMultiplier" in body:
        row.overtime_multiplier = _decimal(body["overtimeMultiplier"], "overtimeMultiplier", "0", "10")
    if "overtimeRounding" in body:
        row.overtime_rounding_minutes = _int(body["overtimeRounding"], "overtimeRounding", 0, 240)
    with transaction.atomic():
        mark_stale("rules")                                       # every calculated period read the old settings
        row.save()
        for item in _items(body.get("components"), "components", 50):
            key = str(item.get("key", "")).strip()
            if not key or len(key) > 60:
                continue
            comp, _ = PayrollComponent.objects.get_or_create(key=key, defaults={"label": str(item.get("label") or key)[:200]})
            if "label" in item:
                comp.label = str(item["label"]).strip()[:200] or comp.label
            for name in ("enabled", "taxable"):
                if name in item:
                    if not isinstance(item[name], bool):
                        raise HrError(f"components.{name}: true or false", "validation", 400, {f"components.{name}": "boolean"})
                    setattr(comp, name, item[name])
            if "kind" in item and item["kind"] in ComponentKind.values:
                comp.kind = item["kind"]
            if "method" in item and item["method"] in ComponentMethod.values and item["method"] != comp.method:
                # the percent of own sales is one component, kept on Payroll → Rules: a second one here would pay it twice
                if ComponentMethod.SALES_PERCENT in (item["method"], comp.method):
                    raise HrError("components.method: the sales percent is set on Payroll → Rules", "validation", 400,
                                  {"components.method": "sales_percent"})
                comp.method = item["method"]
            if "amount" in item:
                comp.amount = max(0, _amount(item["amount"], "components.amount"))
            if "percent" in item:
                comp.percent = _decimal(item["percent"], "components.percent", "0", "100")
            comp.save()
    return settings_json(row)


def _cycle_fields(body: dict, cycle: PayCycle) -> None:
    name = str(body.get("name", cycle.name or "")).strip()
    if not name:
        raise HrError("name required", "validation", 400, {"name": "required"})
    cycle.name = name
    cycle.description = str(body.get("description", cycle.description or ""))
    cycle.name = name[:200]
    cycle.repeat_every = _int(body.get("repeatEvery", cycle.repeat_every or 1), "repeatEvery", 1, 365)
    unit = str(body.get("repeatUnit", cycle.repeat_unit or "Monthly")).upper()
    if unit not in RepeatUnit.values:
        raise HrError("repeatUnit", "validation", 400, {"repeatUnit": "choice"})
    cycle.repeat_unit = unit
    if "cutOffDate" in body or cycle.cut_off_date is None:
        cycle.cut_off_date = parse_date(body.get("cutOffDate"), "cutOffDate")
    if "personInChargeId" in body:
        ref = body["personInChargeId"]
        emp = None
        if ref not in (None, ""):
            emp = (EmployeeProfile.objects.filter(id=int(ref)).first() if _is_id(ref)
                   else EmployeeProfile.objects.filter(legacy_id=str(ref)).first())
            if emp is None:
                raise HrError("personInChargeId", "validation", 400, {"personInChargeId": "unknown"})
        cycle.person_in_charge = emp
    cycle.review_days_before = _int(body.get("reviewDaysBefore", cycle.review_days_before or 0), "reviewDaysBefore", 0, 365)
    crit = str(body.get("criteria", cycle.criteria or "all-active")).upper().replace("-", "_")
    if crit not in Eligibility.values:
        raise HrError("criteria", "validation", 400, {"criteria": "choice"})
    cycle.criteria = crit


def create_cycle(body: dict) -> dict:
    cycle = PayCycle()
    _cycle_fields(body, cycle)
    cycle.save()
    return cycle_json(cycle)


def update_cycle(cycle_id: int, body: dict) -> dict:
    """A cycle's criteria decide who its periods pay: when they change, the calculated periods of the cycle become stale
    (reason `cycle`, 18.11) — never frozen with the people the old criteria chose."""
    cycle = PayCycle.objects.filter(id=cycle_id).first()
    if cycle is None:
        raise HrError("not found", "not_found", 404)
    criteria = cycle.criteria
    _cycle_fields(body, cycle)
    with transaction.atomic():
        if cycle.criteria != criteria:
            mark_stale("cycle", Q(pay_cycle_id=cycle.id))
        cycle.save()
    return cycle_json(cycle)


def delete_cycle(cycle_id: int) -> None:
    """Its periods are left without a cycle (they pay everyone active then): the calculated ones become stale."""
    with transaction.atomic():
        cycle = PayCycle.objects.filter(id=cycle_id).first()
        if cycle is None:
            raise HrError("not found", "not_found", 404)
        if cycle.criteria != Eligibility.ALL_ACTIVE:
            mark_stale("cycle", Q(pay_cycle_id=cycle.id))
        cycle.delete()


# ------------------------------------------------------------------ periods and the state machine
def create_period(body: dict) -> PayrollPeriod:
    start = parse_date(body.get("periodStart"), "periodStart")
    end = parse_date(body.get("periodEnd"), "periodEnd") if body.get("periodEnd") else month_end(start)
    if end < start:
        raise HrError("periodEnd before periodStart", "validation", 400, {"periodEnd": "range"})
    cycle = None
    if body.get("payCycleId"):
        cycle = PayCycle.objects.filter(id=_int(body["payCycleId"], "payCycleId", 1, 2**62)).first()
        if cycle is None:
            raise HrError("payCycleId", "validation", 400, {"payCycleId": "unknown"})
    pay_date = parse_date(body["payDate"], "payDate") if body.get("payDate") else None
    with transaction.atomic():
        with connection.cursor() as cursor:                       # one creation at a time: two overlapping never both pass
            cursor.execute("SELECT pg_advisory_xact_lock(%s)", [PERIOD_CREATE_LOCK])
        if PayrollPeriod.objects.filter(period_start=start, period_end=end).exists():
            raise HrError("period exists", "conflict", 409)
        other = PayrollPeriod.objects.filter(period_start__lte=end, period_end__gte=start).order_by("period_start").first()
        if other is not None:                                     # 0007: any period, open or closed — a day is paid once
            raise HrError(f"overlaps the period {other.period_start.isoformat()}..{other.period_end.isoformat()} ({other.status}): "
                          "a day is paid in one period only", "state", 409, {"periodStart": "overlap"})
        return PayrollPeriod.objects.create(period_start=start, period_end=end, pay_cycle=cycle, pay_date=pay_date)


def _period(period_id: int) -> PayrollPeriod:
    p = PayrollPeriod.objects.filter(id=period_id).first()
    if p is None:
        raise HrError("not found", "not_found", 404)
    return p


def delete_period(period_id: int) -> dict:
    """A mistyped open period (DRAFT or CALCULATED) is removed with what its calculation made (records, lines, the
    automatic lateness fines, the instalments it took: the advances get them back), so it never blocks the real month
    (P8, 18.11). Refused (409) for a closed period, and while it holds money a person entered by hand (an active fine,
    bonus or correction, a manual line): those are cancelled or removed first, so nothing typed vanishes with it. The
    view writes the journal (audit `hr.payroll.period_deleted` with the dates and the counts, never an amount)."""
    with transaction.atomic():
        with bounded_wait():
            period = PayrollPeriod.objects.select_for_update().filter(id=_int(period_id, "period", 1, 2**62)).first()
        if period is None:
            raise HrError("not found", "not_found", 404)
        if period.immutable:
            raise HrError(f"period is {period.status}: a closed month is never removed", "state", 409)
        typed = PayrollAdjustment.objects.filter(period=period, status=AdjustmentStatus.ACTIVE).exclude(source=AdjustmentSource.ATTENDANCE).count()
        manual = PayrollRecordLine.objects.filter(record__period=period, category__in=tuple(MANUAL.values())).count()
        if typed or manual:
            raise HrError(f"the period holds {typed} active fine(s), bonus(es) or correction(s) and {manual} manual line(s): "
                          "cancel or remove them first", "has_entries", 409, {"events": str(typed), "manualLines": str(manual)})
        counts = {"records": period.records.count(), "events": period.adjustments.count(),
                  "repayments": AdvanceRepayment.objects.filter(period=period).count()}
        advances = list(AdvanceRepayment.objects.filter(period=period).values_list("advance_id", flat=True))
        info = {"id": period.id, "periodStart": period.period_start.isoformat(), "periodEnd": period.period_end.isoformat(),
                "status": period.status, **counts}
        period.delete()
        _reopen_advances(advances)
    return info


def _reopen_advances(advance_ids: Iterable[int]) -> None:
    """An advance whose instalment was given back (its period removed, or its person no longer paid there) is being
    repaid again if a balance is left."""
    from django.db.models import Sum
    for adv in Advance.objects.select_for_update().filter(id__in=set(advance_ids)).order_by("id"):
        repaid = adv.repayments.aggregate(total=Sum("amount"))["total"] or 0
        if adv.status == AdvanceStatus.CLOSED and adv.principal - repaid > 0:
            adv.status = AdvanceStatus.OPEN
            adv.save(update_fields=["status", "updated_at"])


def _money_of(period: PayrollPeriod) -> dict:
    """What a period's records pay, person by person and line by line (the amounts, never the explaining texts — an
    advance's "balance left" moves when a later month takes its instalment): what the freeze compares."""
    out = {}
    for r in PayrollRecord.objects.filter(period=period).prefetch_related("lines"):
        lines = sorted((l.category, l.label, l.amount, l.minutes) for l in r.lines.all())
        out[r.employee_id] = (r.base_salary, r.actual, r.gross, r.total_deductions, r.net, r.worked_days, tuple(lines))
    return out


def drift(period: PayrollPeriod) -> list[int]:
    """The people whose money a recalculation of `period` would change now — computed in a savepoint that is rolled
    back, so nothing is written. The freeze's last check (18.11, the critic's residual 7): whatever changed what the
    calculation reads — by a way that marks the period stale or by one nobody thought of — is found here, never frozen."""
    before = _money_of(period)
    sid = transaction.savepoint()
    try:
        calculate_period(period)
        after = _money_of(period)
    finally:
        transaction.savepoint_rollback(sid)
    return sorted(e for e in set(before) | set(after) if before.get(e) != after.get(e))


def transition(period_id: int, action: str) -> PayrollPeriod:
    """DRAFT → CALCULATED → FROZEN → PAID; anything else is 409 `state`. The period row is locked for the change, so
    two requests at once cannot both freeze or pay it. A freeze first recalculates the period in a savepoint (`drift`):
    other money than the calculation's (a person's status, type, hire date, cycle or attendance changed by any way)
    makes the period stale (reason `inputs`) and the freeze is refused (409 `stale`): recalculate, check, freeze."""
    if action not in TRANSITIONS:
        raise HrError("unknown action", "validation", 400)
    stamp = timezone.now()                     # timestamptz; the pay date below is the company's day
    moved: list[int] = []
    with transaction.atomic():
        period = PayrollPeriod.objects.select_for_update().filter(id=period_id).first()
        if period is None:
            raise HrError("not found", "not_found", 404)
        if action == "calculate" and period.status == PeriodStatus.CALCULATED:
            action = "recalculate"
        source, target = TRANSITIONS[action]
        if period.status != source:
            raise HrError(f"period is {period.status}", "state", 409)
        if action in ("calculate", "recalculate"):
            calculate_period(period)
            period.calculated_at = stamp
            period.stale_since, period.stale_reasons = None, []
        elif action == "freeze":
            if period.stale:
                raise HrError("changed after the calculation (" + ", ".join(period.stale_reasons or []) + "): recalculate it first",
                              "stale", 409, {"staleReasons": ",".join(period.stale_reasons or [])})
            if PayrollPeriod.objects.filter(status__in=(PeriodStatus.FROZEN, PeriodStatus.PAID), period_start__lte=period.period_end,
                                            period_end__gte=period.period_start).exclude(id=period.id).exists():
                raise HrError("overlaps a closed period: its days are paid there already", "state", 409)
            moved = drift(period)
            if moved:                          # kept (committed) so the page says why; then refused below
                period.stale_since, period.stale_reasons = stamp, sorted(set(period.stale_reasons or []) | {"inputs"})
                period.save(update_fields=["stale_since", "stale_reasons"])
            else:
                period.frozen_at = stamp
                _issue_payslips(period)
        elif action == "mark-paid":
            period.paid_at = stamp
            if period.pay_date is None:
                period.pay_date = company_date()
            Payslip.objects.filter(record__period=period).update(status=PayslipStatus.PAID, pay_date=period.pay_date)
        if not moved:
            period.status = target
            period.save()
    if moved:
        raise HrError(f"the data the calculation read has changed since it ran ({len(moved)} person(s) would be paid differently): "
                      "recalculate it, check, then freeze", "stale", 409, {"staleReasons": "inputs", "changed": str(len(moved))})
    return period


# Who a period pays (18.11: OFFBOARDING too — someone working out their notice is paid up to their last working day).
PAID_STATUSES = ("ACTIVE", "PROBATION", "ON_LEAVE", "ONBOARDING", "OFFBOARDING")
# Gone, yet paid as OFFBOARDING up to the payroll profile's last working day when it is set (18.11, third round).
GONE = "INACTIVE"


def eligible(period: PayrollPeriod):
    """The people the calculation of `period` pays: a paid status — or INACTIVE with a last working day (the payroll
    profile's) — the cycle's criteria, a last working day not before the period starts and a hire date not after it
    ends (third round, 18.11: the base is paid from the hire date up to the last working day, `calc.base_pay`)."""
    qs = (EmployeeProfile.objects
          .filter(Q(status__in=PAID_STATUSES) | Q(status=GONE, payroll_profile__last_working_date__isnull=False))
          .exclude(payroll_profile__last_working_date__lt=period.period_start)
          .exclude(hired_at__gt=period.period_end))
    crit = period.pay_cycle.criteria if period.pay_cycle_id else Eligibility.ALL_ACTIVE
    if crit != Eligibility.ALL_ACTIVE:
        qs = qs.filter(employment_type=crit)
    return qs


def require_paid(emp: EmployeeProfile, period: Optional[PayrollPeriod] = None) -> None:
    """409 `not_paid` for someone the calculation never pays (gone: INACTIVE without a last working day in an open
    period; a last day before the period or a hire after it; or outside the period's pay cycle): a fine, a bonus, a
    correction or an advance for them would be accepted and never counted. Without a period: someone INACTIVE passes
    only while an open period still pays their last days."""
    if period is not None:
        if eligible(period).filter(id=emp.id).exists():
            return
        if emp.status in PAID_STATUSES:
            raise HrError("not paid in this period (its pay cycle, the hire date or the last working day): this would never be counted",
                          "not_paid", 409, {"employeeId": "not_paid"})
    elif emp.status in PAID_STATUSES or (emp.status == GONE and any(
            eligible(p).filter(id=emp.id).exists()
            for p in PayrollPeriod.objects.filter(status__in=(PeriodStatus.DRAFT, PeriodStatus.CALCULATED)))):
        return
    raise HrError(f"{emp.full_name} is {emp.status}: not paid by the calculation, so this would never be counted",
                  "not_paid", 409, {"employeeId": "not_paid"})


def attendance_minutes(emp: EmployeeProfile, start: date, end: date) -> Optional[tuple[int, int]]:
    """(actual_minutes, deficit_minutes) from the attendance module when it offers `worked_minutes(employee, start, end)`;
    None while it does not (then the full month is paid)."""
    try:
        from hrapp.apps.hr.attendance import services as att  # type: ignore
    except Exception:
        return None
    fn = getattr(att, "worked_minutes", None)
    if fn is None:
        return None
    try:
        out = fn(emp, start, end)
        return (int(out[0]), int(out[1])) if out else None
    except Exception:
        return None


def calculate_record(period: PayrollPeriod, emp: EmployeeProfile, settings: PayrollSettings, components: list[PayrollComponent],
                     keep_manual: bool = True) -> PayrollRecord:
    """One person's record of an open period (payroll v2, calc.py): every amount a line with its reason, in Decimal.
    Manual lines (one-off, offset, overtime) survive a recalculation; everything else is rebuilt from the rules, the
    sales, the events, the attendance module and the advances. A closed period is refused (409 `state`)."""
    from . import calc
    return calc.calculate_record(period, emp, calc.Rules.load(settings, components), keep_manual=keep_manual)


def calculate_period(period: PayrollPeriod) -> int:
    """Every person the period pays now gets their record (re)built; the record of someone it no longer pays (gone,
    out of the cycle, last day before the period) is removed with the instalments it took and its automatic lateness
    fine (P3, 18.11): a recalculation never keeps paying them."""
    from . import calc
    if period.immutable:
        raise HrError(f"period is {period.status}", "state", 409)
    rules = calc.Rules.load(settings_row())
    people = list(eligible(period).order_by("id"))
    _drop_unpaid(period, {e.id for e in people})
    for emp in people:                                          # one order for every calculation: advances lock in it
        calc.calculate_record(period, emp, rules)
    return len(people)


def _drop_unpaid(period: PayrollPeriod, paid: set[int]) -> None:
    """Removes what an open period's calculation made for people it no longer pays: their records (and lines), the
    advance instalments it took from them (the advance is repaid again from its balance) and their automatic lateness
    fine; what HR entered for them (fines, bonuses, corrections) stays, with no effect on any payslip."""
    gone = list(PayrollRecord.objects.filter(period=period).exclude(employee_id__in=paid).values_list("employee_id", flat=True))
    if not gone:
        return
    repayments = AdvanceRepayment.objects.filter(period=period, advance__employee_id__in=gone)
    advances = list(repayments.values_list("advance_id", flat=True))
    repayments.delete()
    PayrollAdjustment.objects.filter(period=period, employee_id__in=gone, source=AdjustmentSource.ATTENDANCE,
                                     status=AdjustmentStatus.ACTIVE).delete()
    PayrollAdjustment.objects.filter(period=period, employee_id__in=gone, effective_amount__isnull=False).update(effective_amount=None)
    PayrollRecord.objects.filter(period=period, employee_id__in=gone).delete()
    _reopen_advances(advances)


def recompute_totals(record: PayrollRecord) -> None:
    """After manual lines change: totals from the lines (the calculated lines stay as calculated)."""
    from . import calc
    lines = list(PayrollRecordLine.objects.filter(record=record))      # not record.lines: a prefetch would be stale
    gross, ded = calc.totals_from_lines(record, lines)
    record.gross, record.total_deductions, record.net = gross, ded, gross - ded
    record.save(update_fields=["gross", "total_deductions", "net", "updated_at"])


def _issue_payslips(period: PayrollPeriod) -> None:
    """The payslips of a period being frozen (called while it is still CALCULATED: once FROZEN nothing of it moves).
    Each line keeps its category and its reason in both languages."""
    if period.immutable:
        raise HrError(f"period is {period.status}", "state", 409)
    pay_date = period.pay_date or period.period_end
    for record in period.records.select_related("employee").prefetch_related("lines"):
        profile = PayrollProfile.objects.filter(employee=record.employee).first()
        slip, _ = Payslip.objects.update_or_create(record=record, defaults=dict(
            employee=record.employee, period_start=period.period_start, period_end=period.period_end, pay_date=pay_date,
            status=PayslipStatus.PROCESSING, currency=record.currency, gross=record.gross,
            total_deductions=-record.total_deductions, net=record.net, worked_days=record.worked_days,
            overtime_minutes=sum(l.minutes for l in record.lines.all() if l.category == LineCategory.OVERTIME),
            bank_name=profile.bank_name if profile else "", account_masked=mask_account(profile.account_number) if profile else ""))
        slip.lines.all().delete()
        lines = []
        if record.actual or record.base_salary:          # a person paid only by commission has no base line
            lines.append(PayslipLine(payslip=slip, kind=ComponentKind.EARNING, label="Asosiy maosh", label_ru="Основной оклад",
                                     reason=record.base_reason or f"{record.worked_days} ish kuni",
                                     reason_ru=record.base_reason_ru or f"Рабочих дней: {record.worked_days}",
                                     category="BASE", amount=record.actual, position=0))
        pos = 1
        for l in sorted(record.lines.all(), key=lambda l: (l.position, l.id)):
            kind = ComponentKind.DEDUCTION if is_deduction(l.category, l.amount) else ComponentKind.EARNING
            label = l.label if l.category != LineCategory.OVERTIME else f"Qoʻshimcha ish ({l.overtime_type or 'Regular'})"
            label_ru = l.label_ru if l.category != LineCategory.OVERTIME else f"Сверхурочно ({l.overtime_type or 'Regular'})"
            lines.append(PayslipLine(payslip=slip, kind=kind, label=label, label_ru=label_ru or label, reason=l.reason,
                                     reason_ru=l.reason_ru, category=l.category, amount=l.amount, position=pos)); pos += 1
        PayslipLine.objects.bulk_create(lines)


# ------------------------------------------------------------------ records (manual lines)
MANUAL = {"recurringItems": LineCategory.RECURRING, "oneOffItems": LineCategory.ONE_OFF, "offsetItems": LineCategory.OFFSET,
          "overtimeEntries": LineCategory.OVERTIME}


def get_record(caller: HrCaller, record_id: int) -> PayrollRecord:
    record = (PayrollRecord.objects.filter(id=record_id, employee__in=caller.visible())
              .select_related("period", "employee").prefetch_related("lines").first())
    if record is None:
        raise HrError("not found", "not_found", 404)
    return record


def update_record(caller: HrCaller, record_id: int, body: dict) -> dict:
    """Replace the manual lines of a record. Refused once the period is FROZEN or PAID (409 `state`, D2), for one's own
    record and, for a manager, for anyone but a direct report (403). The period is locked first (a freeze in flight
    finishes before, and then this is refused); a CALCULATED period becomes stale: recalculate before freezing."""
    record = get_record(caller, record_id)
    not_for_self(caller, record.employee)
    if record.period.immutable:
        raise HrError(f"period is {record.period.status}", "state", 409)
    with transaction.atomic():
        lock_open_period(record.period_id, "period")
        mark_stale("manual", Q(id=record.period_id))
        for key, category in MANUAL.items():
            if key not in body:
                continue
            items = _items(body[key], key)
            for it in items:
                if category == LineCategory.OVERTIME and it.get("type", "Regular") not in OvertimeType.values:
                    raise HrError(f"{key}.type", "validation", 400, {f"{key}.type": "choice"})
            record.lines.filter(category=category).delete()
            PayrollRecordLine.objects.bulk_create([
                PayrollRecordLine(record=record, category=category, label=str(it.get("label", "")).strip()[:200] or "—",
                                  amount=_amount(it.get("amount", 0), f"{key}.amount"),
                                  minutes=_int(it.get("minutes") or 0, f"{key}.minutes", -100_000, 100_000),
                                  overtime_type=it.get("type", "Regular") if category == LineCategory.OVERTIME else "", position=i)
                for i, it in enumerate(items)])
        if "carryOverMinutes" in body:
            record.carry_over_minutes = _int(body["carryOverMinutes"] or 0, "carryOverMinutes", -100_000, 100_000)
            record.save(update_fields=["carry_over_minutes"])
        recompute_totals(record)
    record = get_record(caller, record_id)
    return record_json(record)


# ------------------------------------------------------------------ payslips (SELF)
def own_payslips(caller: HrCaller, params):
    """The caller's own payslips only (SELF): an HR user without an employee profile sees none."""
    year = (params.get("year") or "").strip()
    if year and not (year.isascii() and year.isdigit() and len(year) == 4):
        raise HrError("year: YYYY expected", "validation", 400, {"year": "yyyy"})
    if caller.employee is None:
        return Payslip.objects.none()
    qs = Payslip.objects.filter(employee=caller.employee).prefetch_related("lines")
    if year:
        qs = qs.filter(period_start__year=int(year))
    query = (params.get("query") or "").strip().lower()
    if query:
        qs = qs.filter(Q(status__iexact=query) | Q(period_start__startswith=query) if len(query) >= 4 else Q(status__icontains=query))
    return qs.order_by("-period_start")


def own_payslip(caller: HrCaller, slip_id: int) -> Payslip:
    slip = own_payslips(caller, {}).filter(id=slip_id).first()
    if slip is None:
        raise HrError("not found", "not_found", 404)
    return slip


def payslip_years(caller: HrCaller) -> list[str]:
    return sorted({str(d.year) for d in own_payslips(caller, {}).values_list("period_start", flat=True)}, reverse=True)


# ------------------------------------------------------------------ CSV export
CSV_HEADER = ["employee", "email", "employee_no", "department", "periods", "total_comp", "salary", "actual", "recurring", "one_off", "offset", "overtime"]


def whole_som(minor: int) -> int:
    """Minor units to whole so'm, half away from zero (floor division sent -1,01 so'm to -2)."""
    from .calc import money
    return money(Decimal(int(minor)) / 100)


def plain_cell(value: Any) -> Any:
    """A text cell a spreadsheet will not run: one starting with = + - @ (or a tab / carriage return) gets a leading
    apostrophe (CSV/formula injection — a name typed as "=HYPERLINK(...)" stays text)."""
    if isinstance(value, str) and value[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + value
    return value


def export_csv(caller: HrCaller, params) -> str:
    """Amounts in whole so'm (rounded half away from zero), one row per employee in the range — never an account number. Text cells
    are made safe for spreadsheets (plain_cell)."""
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(CSV_HEADER)
    for r in list_rows(caller, params):
        w.writerow([plain_cell(r["name"]), plain_cell(r["email"]), plain_cell(r["employeeNo"]), plain_cell(r["department"]), r["periods"]] +
                   [whole_som(r[k]) for k in ("totalComp", "salary", "actual", "recurring", "oneOff", "offset", "overtime")])
    return out.getvalue()
