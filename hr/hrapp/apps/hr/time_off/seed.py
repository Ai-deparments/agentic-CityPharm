"""Seed of the time_off module, translated from frontend-hr/src/features/time-off/data/seed.ts: 5 leave types,
5 policies, 9 Uzbekistan holidays (2023), Nilufar's (emp-001) balance ledger and the 11 hand-written requests.
Idempotent: every row is `update_or_create` by legacy_id. Balances are rebuilt from the ledger, so the opening
accruals make Σ events equal the days the UI's cards show (3 / 3 / 1 / 3 / 90)."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal

from django.db import transaction

from hrapp.apps.hr.core.models import EmployeeProfile
from hrapp.apps.staff.models import Employee

from . import services
from .models import BalanceEvent, BalanceEventType, Holiday, LeavePolicy, LeaveRequest, LeaveRequestEvent, LeaveType, RequestStatus

TYPES = [  # legacy_id, name, paid, color
    ("lt-annual", "Yillik ta'til", False, "#2563eb"),
    ("lt-engagement", "Shaxsiy", False, "#7c3aed"),
    ("lt-maternity", "Tug'ruq ta'tili", False, "#db2777"),
    ("lt-sick", "Kasallik", True, "#ea580c"),
    ("lt-wedding", "To'y", True, "#16a34a"),
]
POLICIES = [  # legacy_id, name, type, description, eligibility, assign, accrual, entitlement, carry, duration
    ("pol-annual", "Yillik ta'til", "lt-annual", "", "Faqat to'liq stavkadagi xodimlar", "Upon join date", "Yearly", 12, 3, "full_day"),
    ("pol-engagement", "Shaxsiy", "lt-engagement", "", "Faqat to'liq stavkadagi xodimlar", "After probation", "Yearly", 3, 0, "full_day"),
    ("pol-sick", "Kasallik", "lt-sick", "2 kundan ortiq ketma-ket kasallikda tibbiy ma'lumotnoma talab qilinadi.", "Barcha xodimlar",
     "Upon join date", "Monthly", 12, 0, "hourly"),
    ("pol-wedding", "To'y", "lt-wedding", "", "Faqat to'liq stavkadagi xodimlar", "After probation", "Yearly", 3, 0, "full_day"),
    ("pol-maternity", "Tug'ruq ta'tili", "lt-maternity", "", "To'liq stavkadagi barcha ayol xodimlar", "Upon join date", "Yearly", 90, 0, "full_day"),
]
HOLIDAYS = [
    ("hol-01", "Yangi yil", "2023-01-01"), ("hol-02", "Xotin-qizlar kuni", "2023-03-08"), ("hol-03", "Navro'z bayrami", "2023-03-21"),
    ("hol-04", "Ramazon hayiti", "2023-04-21"), ("hol-05", "Xotira va qadrlash kuni", "2023-05-09"), ("hol-06", "Qurbon hayiti", "2023-06-28"),
    ("hol-07", "Mustaqillik kuni", "2023-09-01"), ("hol-08", "O'qituvchi va murabbiylar kuni", "2023-10-01"),
    ("hol-09", "Konstitutsiya kuni", "2023-12-08"),
]
# Nilufar's ledger (seed.ts BALANCE_EVENTS) + opening accruals so the sums are the cards' 3 / 3 / 1 / 3 / 90.
EVENTS = [  # legacy_id, date, event, type, changed_by (legacy) or None, change
    ("be-01", "2023-03-01", BalanceEventType.TAKE_TIME_OFF, "lt-engagement", None, -3),
    ("be-02", "2023-02-20", BalanceEventType.TAKE_TIME_OFF, "lt-annual", "emp-004", -3),
    ("be-03", "2023-02-01", BalanceEventType.ACCRUAL, "lt-annual", None, 1),
    ("be-04", "2023-01-16", BalanceEventType.TAKE_TIME_OFF, "lt-sick", "emp-004", -1),
    ("be-05", "2023-01-01", BalanceEventType.CARRY_OVER, "lt-annual", None, 2),
    ("be-06", "2023-01-01", BalanceEventType.ACCRUAL, "lt-wedding", None, 3),
    ("be-07", "2023-01-01", BalanceEventType.ACCRUAL, "lt-engagement", None, 6),
    ("be-open-annual", "2023-01-01", BalanceEventType.ACCRUAL, "lt-annual", None, 3),
    ("be-open-sick", "2023-01-01", BalanceEventType.ACCRUAL, "lt-sick", None, 2),
    ("be-open-maternity", "2023-01-01", BalanceEventType.ACCRUAL, "lt-maternity", None, 90),
]
REQUESTS = [  # legacy_id, employee, type, from, to, status, attachment, note, assignee
    ("req-001", "emp-001", "lt-engagement", "2023-03-01", "2023-03-03", "APPROVED", "File.pdf", "Oilaviy marosim.", "emp-002"),
    ("req-002", "emp-002", "lt-engagement", "2023-03-01", "2023-03-03", "APPROVED", "File.pdf", "", None),
    ("req-003", "emp-003", "lt-engagement", "2023-03-01", "2023-03-03", "PENDING", "File.pdf", "Marosim uchun Samarqandga safar.", None),
    ("req-004", "emp-004", "lt-engagement", "2023-03-01", "2023-03-03", "APPROVED", None, "", None),
    ("req-005", "emp-005", "lt-engagement", "2023-03-01", "2023-03-03", "PENDING", "File.pdf", "", None),
    ("req-006", "emp-006", "lt-engagement", "2023-03-01", "2023-03-03", "APPROVED", None, "", None),
    ("req-007", "emp-007", "lt-engagement", "2023-03-01", "2023-03-03", "APPROVED", "File.pdf", "", None),
    ("req-008", "emp-008", "lt-engagement", "2023-03-01", "2023-03-03", "APPROVED", "File.pdf", "", None),
    ("req-009", "emp-001", "lt-annual", "2023-02-20", "2023-02-22", "APPROVED", "File.pdf", "Qisqa dam olish.", None),
    ("req-010", "emp-001", "lt-sick", "2023-01-16", "2023-01-16", "APPROVED", "Medical.pdf", "", None),
    ("req-011", "emp-001", "lt-wedding", "2023-03-23", "2023-03-24", "PENDING", None, "Toshkentda amakivachchamning to'yi.", "emp-002"),
]
NAMES = {"emp-001": ("Nilufar", "Karimova"), "emp-002": ("Malika", "Yusupova"), "emp-003": ("Jamshid", "Rahimov"), "emp-004": ("Gulnora", "Tursunova"),
         "emp-005": ("Feruza", "Ahmedova"), "emp-006": ("Sherzod", "Qodirov"), "emp-007": ("Otabek", "Qodirov"), "emp-008": ("Kamola", "Ergasheva")}


def employee(legacy_id: str) -> EmployeeProfile:
    """The core seed may not have run yet (CONTRACTS.md §7): make the referenced employee by legacy id."""
    profile = EmployeeProfile.objects.filter(legacy_id=legacy_id).first()
    if profile:
        return profile
    first, last = NAMES.get(legacy_id, ("Test", "Xodim"))
    row = Employee.objects.create(full_name=f"{first} {last}", position="", status="active")
    return EmployeeProfile.objects.create(legacy_id=legacy_id, employee=row, first_name=first, last_name=last)


@transaction.atomic
def seed() -> dict[str, int]:
    counts = {"leave_types": 0, "policies": 0, "holidays": 0, "balance_events": 0, "requests": 0, "balances": 0}
    types: dict[str, LeaveType] = {}
    for order, (lid, name, paid, color) in enumerate(TYPES):
        types[lid], _ = LeaveType.objects.update_or_create(legacy_id=lid, defaults={"name": name, "paid": paid, "color": color,
                                                                                    "sort_order": order, "enabled": True, "deleted_at": None})
        counts["leave_types"] += 1
    for lid, name, tid, desc, elig, assign, accrual, ent, carry, dur in POLICIES:
        LeavePolicy.objects.update_or_create(legacy_id=lid, defaults={
            "name": name, "leave_type": types[tid], "description": desc, "eligibility": elig,
            "assign_date": services.enum_in(assign, services.ASSIGN_DATE_LABEL, "assignDate", "UPON_JOIN_DATE"),
            "accrual_frequency": services.enum_in(accrual, services.ACCRUAL_LABEL, "accrualFrequency", "YEARLY"),
            "entitlement_days": Decimal(ent), "max_carry_over_days": Decimal(carry), "carry_over_month": 12, "carry_over_day": 31,
            "duration_allowed": services.enum_in(dur, services.DURATION_LABEL, "durationAllowed", "FULL_DAY"), "deleted_at": None})
        counts["policies"] += 1
    for lid, name, day in HOLIDAYS:
        Holiday.objects.update_or_create(legacy_id=lid, defaults={"name": name, "date_from": date.fromisoformat(day), "date_to": date.fromisoformat(day)})
        counts["holidays"] += 1
    for lid, eid, tid, start, end, status, attachment, note, assignee in REQUESTS:
        d0, d1 = date.fromisoformat(start), date.fromisoformat(end)
        row, created = LeaveRequest.objects.update_or_create(legacy_id=lid, defaults={
            "employee": employee(eid), "leave_type": types[tid], "date_from": d0, "date_to": d1, "total_days": services.inclusive_days(d0, d1),
            "status": status, "attachment_name": attachment, "note": note, "assignee": employee(assignee) if assignee else None})
        if created:
            LeaveRequest.objects.filter(pk=row.pk).update(created_at=datetime.combine(d0 - timedelta(days=7), time(9), tzinfo=timezone.utc))
            LeaveRequestEvent.objects.create(request=row, from_status="", to_status=RequestStatus.PENDING)
            if status != "PENDING":
                LeaveRequestEvent.objects.create(request=row, from_status=RequestStatus.PENDING, to_status=status)
        counts["requests"] += 1
    nilufar = employee("emp-001")
    for lid, day, event, tid, by, change in EVENTS:
        BalanceEvent.objects.update_or_create(legacy_id=lid, defaults={
            "employee": nilufar, "leave_type": types[tid], "event_date": date.fromisoformat(day), "event": event,
            "change_days": Decimal(change), "changed_by": employee(by) if by else None, "period_year": 2023})
        counts["balance_events"] += 1
    for lt in types.values():
        services.recompute_balance(nilufar, lt, 2023)
        counts["balances"] += 1
    return counts
