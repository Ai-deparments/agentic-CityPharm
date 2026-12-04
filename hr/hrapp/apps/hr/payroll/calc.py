"""Payroll v2 calculation (2026-11-17): one record = one person × one open period, every amount a line with its reason.

Order (each step a line, Uzbek and Russian, with the rule and its inputs as the reason):
  base salary (18.11: each salary of the history for the calendar days it was in force, from the hire date up to the
  last working day; `base_pay`) prorated by worked days → fixed
  recurring components → percent of own sales (one component; + the KPI tier uplift as its own line) → seniority →
  bonus events → corrections of closed months (signed) → manual one-off / offset / overtime lines (kept) → gross → percent-of-gross earnings → the automatic lateness fine (read from the attendance module) and
  fine events → deduction components → advance and debt instalments (never more than what is left of the net; the
  rest stays in the balance for the next month) → net = gross − deductions.

Money is minor units (int) and every product is a Decimal rounded half-up to one minor unit: never a float.
"""

from __future__ import annotations

import calendar
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Dict, List, Optional

from django.db.models import Sum

from hrapp.apps.hr.access import HrError
from hrapp.apps.hr.core.models import EmployeeProfile

from .models import (EARNING_CATEGORIES, SIGNED_CATEGORIES, AdjustmentKind, AdjustmentSource, AdjustmentStatus, Advance,
                     AdvanceKind, AdvanceRepayment, AdvanceStatus, ComponentKind, ComponentMethod, KpiTier, LatenessRule,
                     LatenessUnit, LineCategory, PayrollAdjustment, PayrollComponent, PayrollPeriod, PayrollProfile, PayrollRecord,
                     PayrollRecordLine, PayrollSettings, SalaryBasis, SalaryChange, SalesFigure, SeniorityRepeat, SeniorityRule,
                     is_deduction)

HUNDRED = Decimal(100)
MINUTES_PER_DAY = 8 * 60
MANUAL_CATEGORIES = (LineCategory.ONE_OFF, LineCategory.OFFSET, LineCategory.OVERTIME)


# ------------------------------------------------------------------ exact money
def money(value) -> int:
    """A Decimal (or int) amount of minor units, rounded half-up to one minor unit."""
    return int(Decimal(value).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def percent_of(amount: int, percent) -> int:
    return money(Decimal(int(amount)) * Decimal(percent) / HUNDRED)


def som(minor: int) -> str:
    """Minor units as people read them: "1 250 000" or "1 250 000,50" (no float on the way)."""
    sign = "-" if minor < 0 else ""
    whole, cents = divmod(abs(int(minor)), 100)
    return f"{sign}{whole:,}".replace(",", " ") + (f",{cents:02d}" if cents else "")


def pct(value) -> str:
    """3.0000 → "3", 2.5000 → "2,5"."""
    d = Decimal(value).normalize()
    text = format(d, "f")
    return text.replace(".", ",")


# ------------------------------------------------------------------ months
def month_end(day: date) -> date:
    return day.replace(day=calendar.monthrange(day.year, day.month)[1])


def add_months(day: date, n: int) -> date:
    y, m = divmod(day.month - 1 + n, 12)
    y, m = day.year + y, m + 1
    return date(y, m, min(day.day, calendar.monthrange(y, m)[1]))


def months_worked(hired: date, on: date) -> int:
    """Whole months from the hire date to `on` (an anniversary on a 31st falls on the month's last day)."""
    if hired > on:
        return 0
    n = (on.year - hired.year) * 12 + (on.month - hired.month)
    while n > 0 and add_months(hired, n) > on:
        n -= 1
    return n


def sales_months(start: date, end: date) -> List[date]:
    """The months whose sales a period pays: those whose last day falls within it (a month's sales are known at its
    end), as their first days. A monthly period pays its own month."""
    out, m = [], start.replace(day=1)
    while m <= end:
        if start <= month_end(m) <= end:
            out.append(m)
        m = add_months(m, 1)
    return out


def month_closed(month: date) -> bool:
    """Whether the sales of `month` are fixed: the period that pays them is FROZEN or PAID."""
    last = month_end(month)
    return PayrollPeriod.objects.filter(status__in=["FROZEN", "PAID"], period_start__lte=last, period_end__gte=last).exists()


# ------------------------------------------------------------------ the salary in force (0007_payroll_fix)
def _changes(emp: EmployeeProfile) -> List[SalaryChange]:
    return list(SalaryChange.objects.filter(employee=emp).order_by("effective_from", "id"))


def _in_force(changes: List[SalaryChange], profile: Optional[PayrollProfile], day: date) -> int:
    """The monthly salary on `day`: the last change in force by then; before the first change, what that change
    changed from; with no history at all, the profile's salary."""
    last = None
    for c in changes:
        if c.effective_from > day:
            break
        last = c
    if last is not None:
        return last.new_amount
    if changes:
        return changes[0].old_amount
    return profile.base_salary if profile else 0


def salary_on(emp: EmployeeProfile, profile: Optional[PayrollProfile], day: date) -> int:
    """The monthly salary in force on `day` by the salary history (services.save_profile keeps every change)."""
    return _in_force(_changes(emp), profile, day)


def _ddmm(day: date) -> str:
    return day.strftime("%d.%m")


@dataclass
class BasePay:
    """The base of one period (18.11, decision 018 "second round" and "third round"): each monthly salary is paid for the
    calendar days it was in force within the paid days (the period, from the hire date, up to the last working day),
    the sum rounded half-up once."""
    salary: int                      # the salary in force on the last paid day (the record's "Oklad")
    numerator: int                   # Σ salary × its days: the base before dividing by the period's calendar days
    days: int                        # the period's calendar days
    paid_days: int                   # the days paid (fewer when the hire date or the last working day falls inside)
    reason: str = ""                 # empty: one salary for the whole period (the payslip says the worked days)
    reason_ru: str = ""


def base_pay(changes: List[SalaryChange], profile: Optional[PayrollProfile], start: date, end: date,
             last_day: Optional[date] = None, first_day: Optional[date] = None) -> BasePay:
    """The base of the period start..end paid from `first_day` (the hire date, if inside: 18.11, third round) up to
    `last_day` (the payroll profile's last working day, if inside: P4): each salary of the history times the calendar
    days it was in force, over the period's calendar days. A change on 25.11 of a 30-day November pays 24/30 at the old
    salary and 6/30 at the new one (P9); a hire on 21.11 pays 10/30. Exact: integers until the one rounding of the
    caller."""
    days = (end - start).days + 1
    begin = max(start, first_day) if first_day is not None else start
    stop = min(end, last_day) if last_day is not None else end
    if stop < begin:
        if last_day is not None and last_day < start:
            why, why_ru = f"ishning oxirgi kuni {last_day.isoformat()}", f"последний рабочий день {last_day.isoformat()}"
        elif first_day is not None and first_day > end:
            why, why_ru = f"ishga kirgan kuni {first_day.isoformat()}", f"дата приёма {first_day.isoformat()}"
        else:                                       # hired after the last working day: nothing to pay
            why = f"ishga kirgan kuni {first_day.isoformat()}, ishning oxirgi kuni {last_day.isoformat()}"
            why_ru = f"дата приёма {first_day.isoformat()}, последний рабочий день {last_day.isoformat()}"
        return BasePay(salary=_in_force(changes, profile, end), numerator=0, days=days, paid_days=0,
                       reason=f"{why}: bu davrda ish kuni yoʻq", reason_ru=f"{why_ru}: в этом периоде рабочих дней нет")
    segments: List[List] = []                       # [first, last, salary]
    day = begin
    cuts = sorted({c.effective_from for c in changes if begin < c.effective_from <= stop})
    for cut in cuts + [stop + timedelta(days=1)]:
        amount = _in_force(changes, profile, day)
        if segments and segments[-1][2] == amount:
            segments[-1][1] = cut - timedelta(days=1)
        else:
            segments.append([day, cut - timedelta(days=1), amount])
        day = cut
    numerator = sum(amount * ((last - first).days + 1) for first, last, amount in segments)
    paid_days = (stop - begin).days + 1
    out = BasePay(salary=segments[-1][2], numerator=numerator, days=days, paid_days=paid_days)
    if len(segments) > 1 or paid_days < days:
        parts = "; ".join(f"{_ddmm(first)}–{_ddmm(last)}: {som(amount)} × {(last - first).days + 1}/{days}"
                          for first, last, amount in segments)
        notes, notes_ru = ["oklad amal qilgan kunlar boʻyicha"], ["оклад по дням его действия"]
        if begin > start:
            notes.append(f"ishga kirgan kuni {_ddmm(begin)}")
            notes_ru.append(f"дата приёма {_ddmm(begin)}")
        if stop < end:
            notes.append(f"ishning oxirgi kuni {_ddmm(stop)}")
            notes_ru.append(f"последний рабочий день {_ddmm(stop)}")
        if paid_days < days:                        # the payslip says for how many days the base is paid
            notes.append(f"{days} kundan {paid_days} kun uchun hisoblandi")
            notes_ru.append(f"начислено за {paid_days} дн. из {days}")
        out.reason = f"{parts} ({', '.join(notes)})"
        out.reason_ru = f"{parts} ({', '.join(notes_ru)})"
    return out


# ------------------------------------------------------------------ the rules of a period, read once
@dataclass
class Rules:
    settings: PayrollSettings
    components: List[PayrollComponent]
    tiers: Dict[int, List[KpiTier]] = field(default_factory=dict)
    seniority: List[SeniorityRule] = field(default_factory=list)
    lateness: Optional[LatenessRule] = None

    @classmethod
    def load(cls, settings: PayrollSettings, components: Optional[List[PayrollComponent]] = None) -> "Rules":
        components = list(components if components is not None else PayrollComponent.objects.all())
        tiers: Dict[int, List[KpiTier]] = {}
        for t in KpiTier.objects.order_by("min_sales"):
            tiers.setdefault(t.component_id, []).append(t)
        return cls(settings=settings, components=components, tiers=tiers,
                   seniority=list(SeniorityRule.objects.filter(active=True).order_by("months", "id")),
                   lateness=LatenessRule.objects.order_by("id").first())


# ------------------------------------------------------------------ lateness from the attendance module
def lateness_fine(period: PayrollPeriod, emp: EmployeeProfile, rule: Optional[LatenessRule]) -> None:
    """Make (or update, or remove) the person's automatic lateness fine of this period from the attendance module's
    late days and the rule. One ATTENDANCE event per person per period; once HR cancels it, it stays cancelled."""
    existing = PayrollAdjustment.objects.filter(period=period, employee=emp, source=AdjustmentSource.ATTENDANCE).order_by("id").first()
    if existing is not None and existing.status == AdjustmentStatus.CANCELLED:
        return
    units, counted, total_minutes = 0, [], 0
    if rule is not None and rule.enabled and rule.amount > 0:
        from hrapp.apps.hr.attendance.lateness import late_days    # the attendance module's own reading of "late"
        for day, minutes in late_days(emp.id, period.period_start, period.period_end):
            if minutes is not None and minutes <= rule.grace_minutes:
                continue
            if rule.unit == LatenessUnit.DAY:
                n = 1
            elif rule.unit == LatenessUnit.HOUR:
                n = 1 if minutes is None else max(1, -(-minutes // 60))
            else:
                n = minutes or 0                                    # an unknown number of minutes cannot be counted
            if n <= 0:
                continue
            units += n
            total_minutes += minutes or 0
            counted.append({"date": day.isoformat(), "minutes": minutes})
    if units == 0:
        if existing is not None:
            existing.delete()
        return
    amount = units * rule.amount
    capped = bool(rule.monthly_cap) and amount > rule.monthly_cap
    if capped:
        amount = rule.monthly_cap
    unit_uz = {"DAY": "kun", "HOUR": "soat", "MINUTE": "daqiqa"}[rule.unit]
    unit_ru = {"DAY": "дн.", "HOUR": "ч.", "MINUTE": "мин."}[rule.unit]
    reason = (f"{len(counted)} kun kechikkan (jami {total_minutes} daqiqa): {units} {unit_uz} × {som(rule.amount)} soʻm"
              + (f", oylik chegara {som(rule.monthly_cap)} soʻm" if capped else ""))
    reason_ru = (f"Опозданий: {len(counted)} дн. (всего {total_minutes} мин.): {units} {unit_ru} × {som(rule.amount)} сум"
                 + (f", месячный предел {som(rule.monthly_cap)} сум" if capped else ""))
    values = dict(kind=AdjustmentKind.FINE, method=ComponentMethod.FIXED, amount=amount, percent=0, reason=reason, reason_ru=reason_ru,
                  status=AdjustmentStatus.ACTIVE, detail={"unit": rule.unit, "units": units, "days": counted, "capped": capped},
                  created_by="attendance")
    if existing is None:
        PayrollAdjustment.objects.create(period=period, employee=emp, source=AdjustmentSource.ATTENDANCE, **values)
    else:
        for k, v in values.items():
            setattr(existing, k, v)
        existing.save()


# ------------------------------------------------------------------ one record
class _Lines:
    def __init__(self, record: PayrollRecord):
        self.record, self.items, self.pos = record, [], 0

    def add(self, category: str, label: str, label_ru: str, amount: int, reason: str = "", reason_ru: str = "",
            component: Optional[PayrollComponent] = None) -> PayrollRecordLine:
        line = PayrollRecordLine(record=self.record, category=category, label=label[:200], label_ru=label_ru[:200], amount=int(amount),
                                 reason=reason, reason_ru=reason_ru, component=component, position=self.pos)
        self.pos += 1
        self.items.append(line)
        return line


def _sales(emp: EmployeeProfile, months: List[date]) -> Optional[int]:
    if not months:
        return None
    got = SalesFigure.objects.filter(employee=emp, month__in=months).aggregate(total=Sum("amount"))["total"]
    return None if got is None else int(got)


def calculate_record(period: PayrollPeriod, emp: EmployeeProfile, rules: Rules, keep_manual: bool = True) -> PayrollRecord:
    if period.immutable:
        raise HrError(f"period is {period.status}", "state", 409)
    settings = rules.settings
    profile = PayrollProfile.objects.filter(employee=emp).first()
    # each salary for the calendar days it was in force, from the hire date up to the last working day (18.11: P9, P4,
    # third round); a change dated after the period never reaches it. Only the base is divided: the allowances, KPI,
    # seniority, bonuses and fines below are as for anyone paid in the period. `base` is the salary of the last paid
    # day (the record's "Oklad", a bonus's %).
    pay = base_pay(_changes(emp), profile, period.period_start, period.period_end,
                   profile.last_working_date if profile else None, emp.hired_at)
    base = pay.salary
    currency = profile.currency if profile else settings.currency
    record, _ = PayrollRecord.objects.get_or_create(period=period, employee=emp, defaults={"currency": currency})
    manual = list(record.lines.filter(category__in=MANUAL_CATEGORIES).order_by("position", "id")) if keep_manual else []
    record.lines.exclude(id__in=[m.id for m in manual]).delete()

    # base salary, prorated by worked days (the attendance module's worked minutes when it offers them)
    from . import services
    working_days = settings.working_days if settings.salary_basis == SalaryBasis.FIXED_DAY else (period.period_end - period.period_start).days + 1
    att = services.attendance_minutes(emp, period.period_start, period.period_end)
    if att:
        actual_minutes, deficit = att
        worked_days = max(0, min(working_days, round(Decimal(actual_minutes) / MINUTES_PER_DAY)))
    else:
        actual_minutes, deficit, worked_days = working_days * MINUTES_PER_DAY, 0, working_days
    # Σ salary × its days / the period's days, then × worked / working days (1 without the attendance module's minutes)
    actual = money(Decimal(pay.numerator * worked_days) / Decimal(pay.days * working_days)) if working_days else 0

    out = _Lines(record)
    enabled = [c for c in rules.components if c.enabled]
    for c in enabled:
        if c.kind == ComponentKind.EARNING and c.method == ComponentMethod.FIXED:
            out.add(LineCategory.RECURRING, c.label, c.label_ru or c.label, c.amount, component=c)

    # percent of own sales, and the KPI tier reached
    # a month already paid by a closed period (periods that overlap) is never paid twice
    months = [m for m in sales_months(period.period_start, period.period_end) if not month_closed(m)]
    month_names = ", ".join(m.strftime("%Y-%m") for m in months)
    # one percent of sales only (the first by position, as the Rules page shows): a second one would pay it twice
    sales_components = sorted((c for c in enabled if c.kind == ComponentKind.EARNING and c.method == ComponentMethod.SALES_PERCENT),
                              key=lambda c: (c.position, c.id))[:1]
    for c in sales_components:
        sales = _sales(emp, months)
        if not sales:
            continue
        commission = percent_of(sales, c.percent)
        out.add(LineCategory.COMMISSION, c.label, c.label_ru or "Процент с продаж", commission,
                f"{pct(c.percent)}% × {som(sales)} soʻm oʻz sotuvi ({month_names})",
                f"{pct(c.percent)}% × {som(sales)} сум собственных продаж ({month_names})", component=c)
        reached = [t for t in rules.tiers.get(c.id, []) if sales >= t.min_sales]
        if reached:
            tier = reached[-1]
            uplift = percent_of(sales, tier.percent) - commission
            if uplift > 0:
                out.add(LineCategory.KPI, "KPI bonusi", "KPI-надбавка", uplift,
                        f"Sotuv {som(sales)} soʻm ≥ {som(tier.min_sales)} soʻm: {pct(tier.percent)}% ({pct(c.percent)}% oʻrniga)",
                        f"Продажи {som(sales)} сум ≥ {som(tier.min_sales)} сум: {pct(tier.percent)}% вместо {pct(c.percent)}%", component=c)

    # seniority
    if emp.hired_at:
        worked = months_worked(emp.hired_at, period.period_end)
        monthly = [r for r in rules.seniority if r.repeat == SeniorityRepeat.MONTHLY and worked >= r.months]
        chosen = ([max(monthly, key=lambda r: (r.months, r.amount))] if monthly else []) + [
            r for r in rules.seniority
            if r.repeat == SeniorityRepeat.ONCE and period.period_start <= add_months(emp.hired_at, r.months) <= period.period_end]
        for r in chosen:
            out.add(LineCategory.SENIORITY, r.label or "Staj uchun bonus", r.label_ru or "Надбавка за стаж", r.amount,
                    f"{worked} oy ishlagan (ishga kirgan {emp.hired_at.isoformat()}): {r.months} oy → {som(r.amount)} soʻm",
                    f"Стаж {worked} мес. (принят {emp.hired_at.isoformat()}): {r.months} мес. → {som(r.amount)} сум")

    # events of this period: the lateness fine first made from the attendance module, then all of them
    lateness_fine(period, emp, rules.lateness)
    events = list(PayrollAdjustment.objects.filter(period=period, employee=emp).select_related("type", "corrects_period").order_by("id"))
    for e in events:
        if e.status != AdjustmentStatus.ACTIVE:
            if e.effective_amount is not None:
                e.effective_amount = None
                e.save(update_fields=["effective_amount", "updated_at"])
    active = [e for e in events if e.status == AdjustmentStatus.ACTIVE]
    effect: Dict[int, int] = {}
    for e in active:
        if e.kind == AdjustmentKind.BONUS:
            amount = e.amount if e.method == ComponentMethod.FIXED else percent_of(base, e.percent)
            how = "" if e.method == ComponentMethod.FIXED else f" ({pct(e.percent)}% × {som(base)})"
            out.add(LineCategory.BONUS, e.type.label if e.type else "Bonus", (e.type.label_ru if e.type else "") or "Премия", amount,
                    (e.reason or "") + how, (e.reason_ru or e.reason or "") + how)
            effect[e.id] = amount
        elif e.kind == AdjustmentKind.CORRECTION:
            month = e.corrects_period.period_start.strftime("%Y-%m") if e.corrects_period else ""
            out.add(LineCategory.CORRECTION, f"Tuzatish: {month}", f"Корректировка за {month}", e.amount,
                    e.reason, e.reason_ru or e.reason)
            effect[e.id] = e.amount

    gross = actual + sum(l.amount for l in out.items) + sum(l.amount for l in manual if l.category != LineCategory.OFFSET or l.amount > 0)
    gross -= sum(l.amount for l in out.items if l.category == LineCategory.CORRECTION and l.amount < 0)   # a negative correction is a deduction
    for c in enabled:
        if c.kind == ComponentKind.EARNING and c.method == ComponentMethod.PERCENT:
            amt = percent_of(gross, c.percent)
            out.add(LineCategory.RECURRING, c.label, c.label_ru or c.label, amt, f"{pct(c.percent)}% × {som(gross)}",
                    f"{pct(c.percent)}% × {som(gross)}", component=c)
            gross += amt

    deductions = -sum(l.amount for l in manual if l.category == LineCategory.OFFSET and l.amount < 0)
    deductions += -sum(l.amount for l in out.items if l.category == LineCategory.CORRECTION and l.amount < 0)
    for e in active:
        if e.kind != AdjustmentKind.FINE:
            continue
        amount = e.amount if e.method == ComponentMethod.FIXED else percent_of(gross, e.percent)
        how = "" if e.method == ComponentMethod.FIXED else f" ({pct(e.percent)}% × {som(gross)})"
        if e.source == AdjustmentSource.ATTENDANCE and rules.lateness is not None:
            label, label_ru = rules.lateness.label or "Kechikish jarimasi", rules.lateness.label_ru or "Штраф за опоздание"
        else:
            label, label_ru = (e.type.label if e.type else "Jarima"), ((e.type.label_ru if e.type else "") or "Штраф")
        out.add(LineCategory.FINE, label, label_ru, -amount, (e.reason or "") + how, (e.reason_ru or e.reason or "") + how)
        deductions += amount
        effect[e.id] = -amount
    for c in enabled:
        if c.kind == ComponentKind.DEDUCTION:
            amt = c.amount if c.method == ComponentMethod.FIXED else percent_of(gross, c.percent)
            reason = "" if c.method == ComponentMethod.FIXED else f"{pct(c.percent)}% × {som(gross)}"
            out.add(LineCategory.DEDUCTION, c.label, c.label_ru or c.label, -amt, reason, reason, component=c)
            deductions += amt

    # advances and debts: this month's instalment, never more than what is left of the net. Each advance row is locked
    # (in id order) before its balance is read: two periods calculated at once never both take the same last instalment.
    AdvanceRepayment.objects.filter(period=period, advance__employee=emp).delete()
    available = gross - deductions
    advances = list(Advance.objects.select_for_update().filter(employee=emp, status__in=[AdvanceStatus.OPEN, AdvanceStatus.CLOSED],
                                                               start_month__lte=period.period_end).order_by("id"))
    for adv in sorted(advances, key=lambda a: (a.issued_on, a.id)):
        repaid = adv.repayments.aggregate(total=Sum("amount"))["total"] or 0     # this period's were removed above
        balance = adv.principal - repaid
        take = max(0, min(adv.installment, balance, available))
        if take > 0:
            AdvanceRepayment.objects.create(advance=adv, period=period, amount=take)
            debt = adv.kind == AdvanceKind.DEBT
            out.add(LineCategory.DEBT if debt else LineCategory.ADVANCE,
                    adv.label or ("Qarz" if debt else "Avans"), adv.label or ("Долг" if debt else "Аванс"), -take,
                    f"{adv.issued_on.isoformat()} da {som(adv.principal)} soʻm: oyiga {som(adv.installment)}, qoldiq {som(balance - take)} soʻm"
                    + (" (qolgani keyingi oyga)" if take < min(adv.installment, balance) else ""),
                    f"Выдано {adv.issued_on.isoformat()} {som(adv.principal)} сум: по {som(adv.installment)} в месяц, остаток {som(balance - take)} сум"
                    + (" (остальное — в следующем месяце)" if take < min(adv.installment, balance) else ""))
            deductions += take
            available -= take
        status = AdvanceStatus.CLOSED if balance - take <= 0 else AdvanceStatus.OPEN
        if adv.status != status:
            adv.status = status
            adv.save(update_fields=["status", "updated_at"])

    PayrollRecordLine.objects.bulk_create(out.items)
    for e in active:
        value = effect.get(e.id)
        if e.effective_amount != value:
            e.effective_amount = value
            e.save(update_fields=["effective_amount", "updated_at"])
    record.base_salary, record.actual, record.gross = base, actual, gross
    record.total_deductions, record.net = deductions, gross - deductions
    record.worked_days, record.actual_minutes, record.deficit_minutes = worked_days, actual_minutes, deficit
    record.base_reason, record.base_reason_ru = pay.reason, pay.reason_ru
    record.currency = currency
    record.save()
    return record


def totals_from_lines(record: PayrollRecord, lines: List[PayrollRecordLine]) -> tuple[int, int]:
    """(gross, total deductions) of a record from its lines, by category (the one rule recompute and the views share)."""
    earn = sum(l.amount for l in lines if l.category in EARNING_CATEGORIES)
    earn += sum(l.amount for l in lines if l.category in SIGNED_CATEGORIES and l.amount > 0)
    ded = -sum(l.amount for l in lines if is_deduction(l.category, l.amount))
    return record.actual + earn, ded
