"""Payroll seed — frontend-hr/src/features/payroll/data/seed.ts translated: settings, components, one pay cycle, a
payroll profile per employee (fictional bank names), six monthly periods (Jan–Jun 2023) with a record per employee
(the TS PRNG reproduced so the figures match the UI's demo), payslips for the frozen/paid periods. Amounts in the TS
file are whole so'm; here minor units (×100). Idempotent by legacy_id / unique keys."""

from __future__ import annotations

from datetime import date

from django.db import transaction

from hrapp.apps.hr.core.models import EmployeeProfile
from hrapp.apps.staff.models import Employee

from . import services
from .models import (ComponentKind, ComponentMethod, LineCategory, PayCycle, PayrollComponent, PayrollPeriod, PayrollProfile,
                     PayrollRecord, PayrollRecordLine, PayrollSettings, Payslip, PayslipStatus, PeriodStatus, SalaryBasis)

MONTHS = ["2023-01", "2023-02", "2023-03", "2023-04", "2023-05", "2023-06"]
SOM = 100  # minor units per so'm

SALARY_BY_TITLE = {
    "UI/UX dizayner": 44_500_000, "Grafik dizayner": 40_700_000, "Moliyachi": 43_200_000, "Loyiha menejeri": 66_000_000,
    "Kreativ direktor": 82_500_000, "Yetakchi dizayner": 61_000_000, "IT yordam mutaxassisi": 36_800_000, "3D dizayner": 45_700_000,
    "CFO": 71_000_000, "CTO": 95_000_000, "CPO": 95_000_000, "CEO": 120_000_000, "HR mutaxassisi": 42_000_000,
    "Mijozlar menejeri": 53_300_000, "Ma'muriy menejer": 52_000_000, "Savdo menejeri": 39_400_000, "Dizayn rahbari": 91_500_000,
    "Kichik dizayner": 33_000_000, "Backend dasturchi": 58_500_000, "Rekruter": 42_000_000, "Iste'dodlar bo'yicha yetakchi": 59_700_000,
}
# Made-up banks (the TS mock named real ones; nothing real belongs in a seed).
BANKS = [("Namuna Bank", "Markaziy filial"), ("Sinov Kapital Bank", "Chilonzor filiali"),
         ("Misol Invest Bank", "Yunusobod filiali"), ("Demo Savdo Bank", "Samarqand filiali")]
DEPENDENT_FIRST = ["Aziza", "Bobur", "Sitora", "Doniyor", "Ezoza", "Firdavs"]
OT_TYPES = ["Regular", "Regular", "Weekend", "Holiday"]
COMPONENTS = [
    ("transport", "Yo'l kira kompensatsiyasi", ComponentKind.EARNING, ComponentMethod.FIXED, 1_900_000 * SOM, 0, True, True),
    ("meal", "Ovqatlanish kompensatsiyasi", ComponentKind.EARNING, ComponentMethod.FIXED, 1_500_000 * SOM, 0, True, False),
    ("position", "Lavozim ustamasi", ComponentKind.EARNING, ComponentMethod.FIXED, 5_000_000 * SOM, 0, True, True),
    ("internet", "Internet kompensatsiyasi", ComponentKind.EARNING, ComponentMethod.FIXED, 650_000 * SOM, 0, False, False),
    ("bonus", "Samaradorlik bonusi", ComponentKind.EARNING, ComponentMethod.FIXED, 0, 0, True, True),
    ("income_tax", "Daromad solig'i", ComponentKind.DEDUCTION, ComponentMethod.PERCENT, 0, 11, True, False),
    ("health", "Tibbiy sug'urta", ComponentKind.DEDUCTION, ComponentMethod.PERCENT, 0, 1, True, False),
    ("pension", "Pensiya jamg'armasi", ComponentKind.DEDUCTION, ComponentMethod.PERCENT, 0, 2, True, False),
]


def fnv(text: str) -> int:
    """The TS seed's 32-bit FNV-1a, so the demo figures match the mock UI."""
    h = 2166136261
    for ch in text:
        h ^= ord(ch)
        h = (h * 16777619) & 0xFFFFFFFF
    return h


def pick(seed: str, n: int) -> int:
    return fnv(seed) % n


def month_range(month: str) -> tuple[date, date]:
    start = date.fromisoformat(f"{month}-01")
    return start, services.month_end(start)


def employee(legacy_id: str, first: str = "Test", last: str = "Xodim") -> EmployeeProfile:
    """CONTRACTS §7: the core seed is not available yet; an employee referenced by the seed is made by legacy id."""
    profile = EmployeeProfile.objects.filter(legacy_id=legacy_id).first()
    if profile:
        return profile
    row = Employee.objects.create(full_name=f"{first} {last}", position="", status="active")
    return EmployeeProfile.objects.create(legacy_id=legacy_id, employee=row, first_name=first, last_name=last)


def _title(emp: EmployeeProfile) -> str:
    return emp.job_title.name if emp.job_title_id else ""


def _dept(emp: EmployeeProfile) -> str:
    return emp.department.name if emp.department_id else ""


def _profile(emp: EmployeeProfile, key: str) -> PayrollProfile:
    bank = BANKS[pick(f"{key}-bank", len(BANKS))]
    digits = str(fnv(f"{key}-acct")).rjust(10, "0")
    surname = emp.last_name
    n = 1 + pick(f"{key}-dependents-n", 2) if pick(f"{key}-dependents", 4) == 0 else 0
    deps = [{"name": f"{DEPENDENT_FIRST[pick(f'{key}-dep-{i}', len(DEPENDENT_FIRST))]} {surname}",
             "relationship": "Spouse" if i == 0 and pick(f"{key}-spouse", 2) == 0 else "Child"} for i in range(n)]
    row, _ = PayrollProfile.objects.update_or_create(employee=emp, defaults=dict(
        base_salary=SALARY_BY_TITLE.get(_title(emp), 44_500_000) * SOM, currency="UZS", bank_name=bank[0], bank_branch=bank[1],
        account_name="Nilufar Karimova Anvarovna" if key == "emp-001" else emp.full_name,
        account_number=f"0013{digits}{digits[:3]}", dependents=deps))
    return row


def _manual_lines(emp: EmployeeProfile, key: str, month: str, salary_som: int) -> list[tuple]:
    """(category, label, amount_som, minutes, ot_type) — the TS seed's one-off, offset and overtime items. Recurring
    items are the components; `position` and `internet` are per-employee here as in the TS seed."""
    out: list[tuple] = []
    title, dept, etype = _title(emp), _dept(emp), emp.employment_type
    if dept == "Boshqaruv" or any(w in title.lower() for w in ("menejer", "direktor", "rahbar")):
        out.append((LineCategory.RECURRING, "Lavozim ustamasi", 5_000_000, 0, ""))
    if pick(f"{key}-{month}-internet", 4) == 0:
        out.append((LineCategory.RECURRING, "Internet kompensatsiyasi", 650_000, 0, ""))
    if month == "2023-03" and pick(f"{key}-bonus", 2) == 0:
        out.append((LineCategory.ONE_OFF, "Choraklik samaradorlik bonusi", 6_400_000, 0, ""))
    if month == "2023-06" and etype == "FULLTIME":
        out.append((LineCategory.ONE_OFF, "Yarim yillik bonus", 9_500_000, 0, ""))
    if pick(f"{key}-{month}-referral", 9) == 0:
        out.append((LineCategory.ONE_OFF, "Tavsiya bonusi", 3_800_000, 0, ""))
    if pick(f"{key}-{month}-late", 5) == 0:
        out.append((LineCategory.OFFSET, "Kechikish uchun jarima", -570_000, 0, ""))
    if pick(f"{key}-loan", 6) == 0:
        out.append((LineCategory.OFFSET, "Avans qaytarilishi", -2_500_000, 0, ""))
    if pick(f"{key}-{month}-correction", 11) == 0:
        out.append((LineCategory.OFFSET, "O'tgan davr uchun tuzatish", 1_000_000, 0, ""))
    hourly = salary_som / (20 * 8)
    for i in range(pick(f"{key}-{month}-ot", 4)):
        ot = OT_TYPES[pick(f"{key}-{month}-ot-type-{i}", len(OT_TYPES))]
        minutes = (2 + pick(f"{key}-{month}-ot-h-{i}", 10)) * 30
        mult = 1.5 if ot == "Regular" else 2 if ot == "Weekend" else 2.5
        out.append((LineCategory.OVERTIME, "Qo'shimcha ish", round(minutes / 60 * hourly * mult), minutes, ot))
    return out


def _record(period: PayrollPeriod, emp: EmployeeProfile, key: str, month: str, components: list[PayrollComponent]) -> PayrollRecord:
    salary_som = SALARY_BY_TITLE.get(_title(emp), 44_500_000)
    record, _ = PayrollRecord.objects.update_or_create(legacy_id=f"{key}-{month}", defaults=dict(period=period, employee=emp))
    record.lines.all().delete()
    missed = 1 + pick(f"{key}-{month}-missed-n", 2) if pick(f"{key}-{month}-missed", 7) == 0 else 0
    deficit = missed * 8 * 60 + (90 if pick(f"{key}-{month}-deficit", 3) == 0 else 0)
    actual_minutes = 20 * 8 * 60 - deficit + (30 if pick(f"{key}-{month}-extra", 2) == 0 else 0)
    lines = []
    pos = 0
    for c in components:                     # recurring components as the calculator would add them
        if c.enabled and c.kind == ComponentKind.EARNING and c.method == ComponentMethod.FIXED and c.amount:
            if c.key == "transport" and emp.employment_type == "CONTRACTOR":
                continue
            if c.key == "meal" and pick(f"{key}-meal", 3) == 0:
                continue
            if c.key == "position":
                continue                     # per-employee below
            lines.append(PayrollRecordLine(record=record, category=LineCategory.RECURRING, label=c.label, amount=c.amount, component=c, position=pos)); pos += 1
    for cat, label, som, minutes, ot in _manual_lines(emp, key, month, salary_som):
        lines.append(PayrollRecordLine(record=record, category=cat, label=label, amount=som * SOM, minutes=minutes, overtime_type=ot, position=pos)); pos += 1
    actual = round(salary_som * (20 - missed) / 20) * SOM
    gross = actual + sum(l.amount for l in lines if l.category != LineCategory.OFFSET or l.amount > 0)
    for c in components:
        if c.enabled and c.kind == ComponentKind.DEDUCTION:
            amt = c.amount if c.method == ComponentMethod.FIXED else round(gross * c.percent / 100)
            lines.append(PayrollRecordLine(record=record, category=LineCategory.DEDUCTION, label=c.label, amount=-amt, component=c, position=pos)); pos += 1
    PayrollRecordLine.objects.bulk_create(lines)
    ded = -sum(l.amount for l in lines if l.category == LineCategory.DEDUCTION) - sum(l.amount for l in lines if l.category == LineCategory.OFFSET and l.amount < 0)
    record.base_salary, record.actual, record.gross, record.total_deductions, record.net = salary_som * SOM, actual, gross, ded, gross - ded
    record.worked_days, record.deficit_minutes, record.actual_minutes = 20 - missed, deficit, actual_minutes
    record.carry_over_minutes = (60 + pick(f"{key}-{month}-carry-n", 4) * 30) if pick(f"{key}-{month}-carry", 3) == 0 else 0
    record.save()
    return record


@transaction.atomic
def seed() -> dict[str, int]:
    row = PayrollSettings.objects.order_by("id").first() or PayrollSettings()
    row.currency, row.salary_basis, row.working_days, row.overtime_multiplier, row.overtime_rounding_minutes = "UZS", SalaryBasis.FIXED_DAY, 20, 1.5, 30
    row.save()
    for pos, (key, label, kind, method, amount, percent, enabled, taxable) in enumerate(COMPONENTS):
        PayrollComponent.objects.update_or_create(key=key, defaults=dict(label=label, kind=kind, method=method, amount=amount, percent=percent,
                                                                         enabled=enabled, taxable=taxable, position=pos))
    components = list(PayrollComponent.objects.all())
    cycle, _ = PayCycle.objects.update_or_create(legacy_id="cycle-monthly", defaults=dict(
        name="Oylik ish haqi", description="Barcha faol xodimlar uchun standart oylik ish haqi.", repeat_every=1, repeat_unit="MONTHLY",
        cut_off_date=date(2023, 1, 25), person_in_charge=EmployeeProfile.objects.filter(legacy_id="emp-009").first(),
        review_days_before=5, criteria="ALL_ACTIVE"))

    staff = list(EmployeeProfile.objects.filter(legacy_id__startswith="emp-").select_related("job_title", "department"))
    if not staff:                                                   # the core seed has not run: a few employees by legacy id
        staff = [employee(f"emp-{i:03d}", f"Xodim{i}", "Sinov") for i in range(1, 4)]
    profiles = sum(1 for emp in staff if _profile(emp, emp.legacy_id or str(emp.id)))

    records = 0
    for i, month in enumerate(MONTHS):
        start, end = month_range(month)
        period = PayrollPeriod.objects.filter(legacy_id=f"period-{month}").first()
        if period is not None and period.immutable:
            # A frozen or paid month is read-only (payroll v2: the models and the database refuse it): a second run
            # leaves it as the first run made it and only counts it.
            records += PayrollRecord.objects.filter(period=period).count()
            continue
        period, _ = PayrollPeriod.objects.update_or_create(legacy_id=f"period-{month}", defaults=dict(
            period_start=start, period_end=end, pay_cycle=cycle, pay_date=date(start.year, start.month, 28)))
        for emp in staff:
            _record(period, emp, emp.legacy_id or str(emp.id), month, components)
            records += 1
        # Jan–Apr paid, May frozen, June calculated: every state of the machine is visible in the demo.
        target = PeriodStatus.PAID if i < 4 else PeriodStatus.FROZEN if i == 4 else PeriodStatus.CALCULATED
        if target in (PeriodStatus.FROZEN, PeriodStatus.PAID):
            services._issue_payslips(period)
            if target == PeriodStatus.PAID:
                Payslip.objects.filter(record__period=period).update(status=PayslipStatus.PAID, pay_date=period.pay_date)
        period.status = target
        period.save()
    return {"settings": 1, "components": len(components), "pay_cycles": 1, "profiles": profiles, "periods": len(MONTHS),
            "records": records, "payslips": Payslip.objects.count()}
