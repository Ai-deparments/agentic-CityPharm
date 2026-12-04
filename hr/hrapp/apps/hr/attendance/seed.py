"""Attendance seed data, translated from frontend-hr/src/features/attendance/data/seed.ts (fictional names stay).

Dates are relative to today, as in the mock: one record per working day (Mon–Fri) for the last DAYS days, for each of
the 24 seed employees from their join date on, with the same mix (6% absent, 14% late; older than 10 days approved,
some rejected; recent days pending or approved). Deterministic (a fixed seed per employee), idempotent: records are
keyed by `legacy_id` "att-<emp>-<date>"; days that fell out of the window are left alone.
"""

from __future__ import annotations

import random
from datetime import date, datetime, time, timedelta, timezone as dt_timezone
from zoneinfo import ZoneInfo

from hrapp.apps.hr.core.models import EmployeeProfile, Office
from hrapp.apps.staff.models import Employee

from .models import (AttendanceLocation, AttendanceRecord, AttendanceSession, AttendanceSettings, RecordKind,
                     RecordStatus, SessionSource)
from .services import DEFAULT_SCHEDULE_MIN, today_in

DAYS = 130                        # the mock's window (subDays(TODAY, 130))
TZ = "Asia/Tashkent"

# Office → place name shown in the location cells (seed.ts OFFICE_PLACE).
OFFICE_PLACE = {"Chilonzor filiali": "Chilonzor, Toshkent", "Bosh ofis": "Yunusobod, Toshkent", "Samarqand filiali": "Samarqand"}
PLACES = list(OFFICE_PLACE.values())

NOTES = ["Tushdan keyin mijoz bilan uchrashuv", "Samarqand ofisidan ishladim", "Poyezd kechikdi, rahbarni ogohlantirdim",
         "Tish shifokoriga borish uchun erta ketdim", "Qo'llab-quvvatlash smenasini qopladim"]

# (legacy id, full name, office, join date, manager legacy id) — frontend-hr/src/data/people.ts
PEOPLE = [
    ("emp-001", "Nilufar Karimova", "Chilonzor filiali", "2020-02-04", "emp-004"),
    ("emp-002", "Malika Yusupova", "Chilonzor filiali", "2021-03-07", "emp-004"),
    ("emp-003", "Jamshid Rahimov", "Chilonzor filiali", "2022-04-10", "emp-011"),
    ("emp-004", "Gulnora Tursunova", "Bosh ofis", "2023-05-13", "emp-012"),
    ("emp-005", "Feruza Ahmedova", "Bosh ofis", "2019-06-16", "emp-020"),
    ("emp-006", "Sherzod Qodirov", "Chilonzor filiali", "2020-07-19", "emp-020"),
    ("emp-007", "Otabek Qodirov", "Samarqand filiali", "2021-08-22", "emp-010"),
    ("emp-008", "Kamola Ergasheva", "Chilonzor filiali", "2022-09-25", "emp-020"),
    ("emp-009", "Zarina Nazarova", "Bosh ofis", "2023-10-01", None),
    ("emp-010", "Farhod Qodirov", "Bosh ofis", "2019-11-04", None),
    ("emp-011", "Davron Sobirov", "Bosh ofis", "2020-12-07", None),
    ("emp-012", "Shahnoza Mirzayeva", "Bosh ofis", "2021-01-10", None),
    ("emp-013", "Gulnora Hamidova", "Chilonzor filiali", "2022-02-13", "emp-010"),
    ("emp-014", "Madina Ergasheva", "Chilonzor filiali", "2023-03-16", "emp-009"),
    ("emp-015", "Rustam Hamidov", "Bosh ofis", "2019-04-19", "emp-009"),
    ("emp-016", "Rustam Ahmedov", "Chilonzor filiali", "2020-05-22", "emp-009"),
    ("emp-017", "Sevara Sobirova", "Chilonzor filiali", "2021-06-25", "emp-009"),
    ("emp-018", "Anvar Salimov", "Samarqand filiali", "2022-07-01", "emp-009"),
    ("emp-019", "Javohir Islomov", "Bosh ofis", "2023-08-04", "emp-010"),
    ("emp-020", "Akmal Hamidov", "Bosh ofis", "2019-09-07", "emp-012"),
    ("emp-021", "Laylo Abdullayeva", "Chilonzor filiali", "2020-10-10", "emp-020"),
    ("emp-022", "Sardor Xolmatov", "Samarqand filiali", "2021-11-13", "emp-010"),
    ("emp-023", "Dildora Fayziyeva", "Chilonzor filiali", "2022-12-16", "emp-010"),
    ("emp-024", "Mohira Aliyeva", "Bosh ofis", "2023-01-19", "emp-010"),
]


def employee(legacy_id: str, name: str = "Test Xodim", office: str = "") -> EmployeeProfile:
    """The seed employee by legacy id: made minimally when the core seed has not (CONTRACTS.md §7)."""
    profile = EmployeeProfile.objects.filter(legacy_id=legacy_id).first()
    if profile:
        return profile
    first, _, last = name.partition(" ")
    row = Employee.objects.create(full_name=name, position="", status="active")
    office_row = Office.objects.filter(name=office).first() if office else None
    return EmployeeProfile.objects.create(legacy_id=legacy_id, employee=row, first_name=first, last_name=last or "", office=office_row)


def _at(day: date, minutes: int, tz: ZoneInfo) -> datetime:
    return datetime.combine(day, time(minutes // 60, minutes % 60), tzinfo=tz).astimezone(dt_timezone.utc)


def _record(profile: EmployeeProfile, day: date, place: str, rnd: random.Random, index: int, today: date, tz: ZoneInfo) -> tuple[AttendanceRecord, bool]:
    legacy = f"att-{profile.legacy_id}-{day.isoformat()}"
    age = (today - day).days
    roll = rnd.random()
    kind = RecordKind.ABSENT if roll < 0.06 else RecordKind.LATE if roll < 0.2 else RecordKind.ON_TIME
    approved_daily = index % 5 in (1, 2, 4)
    pending_roll = rnd.random()
    if age > 10:
        status = RecordStatus.REJECTED if rnd.random() < 0.04 else RecordStatus.APPROVED
    else:
        status = RecordStatus.APPROVED if (approved_daily or pending_roll > 0.75) else RecordStatus.PENDING
    schedule = DEFAULT_SCHEDULE_MIN
    if kind == RecordKind.ABSENT:
        fields = dict(kind=kind, schedule_min=schedule, logged_min=0, paid_min=0, overtime_min=0, status=status,
                      note="Kasallik ta'tili" if rnd.random() < 0.5 else None, timezone=TZ)
        sessions: list[tuple[int, int, str, str]] = []
    else:
        in_min = 8 * 60 + 15 + int(rnd.random() * 50) if kind == RecordKind.LATE else 8 * 60 + (-int(rnd.random() * 10) if rnd.random() < 0.3 else 0)
        length = 7 * 60 + 30 + int(rnd.random() * 7) * 15 + (60 if rnd.random() < 0.25 else 0)
        if rnd.random() < 0.22:
            other = PLACES[(index + 1) % len(PLACES)] if rnd.random() < 0.3 else place
            sessions = [(in_min, in_min + 240, place, place), (in_min + 300, in_min + length + 60, other, place)]
        else:
            sessions = [(in_min, in_min + length, place, place)]
        logged = sum(b - a for a, b, _, _ in sessions)
        overtime = max(0, logged - schedule)
        paid = min(logged, schedule) + (overtime if status == RecordStatus.APPROVED else 0)
        fields = dict(kind=kind, schedule_min=schedule, logged_min=logged, paid_min=paid, overtime_min=overtime, status=status,
                      note=NOTES[int(rnd.random() * len(NOTES))] if rnd.random() < 0.12 else None, timezone=TZ)
    record, created = AttendanceRecord.objects.update_or_create(legacy_id=legacy, defaults={"employee": profile, "work_date": day, **fields})
    if created or not record.sessions.exists():
        record.sessions.all().delete()
        AttendanceSession.objects.bulk_create([
            AttendanceSession(employee=profile, record=record, work_date=day, clock_in_at=_at(day, a, tz), clock_out_at=_at(day, b, tz),
                              clock_in_place=p_in, clock_out_place=p_out, source=SessionSource.SEED)
            for a, b, p_in, p_out in sessions])
    return record, created


def seed() -> dict[str, int]:
    today = today_in(TZ)
    tz = ZoneInfo(TZ)
    counts = {"employees": 0, "records": 0, "sessions": 0, "settings": 0, "locations": 0}
    profiles: dict[str, EmployeeProfile] = {}
    for legacy_id, name, office, _, _ in PEOPLE:
        before = EmployeeProfile.objects.filter(legacy_id=legacy_id).exists()
        profiles[legacy_id] = employee(legacy_id, name, office)
        counts["employees"] += 0 if before else 1
    for legacy_id, _, _, manager in ((p[0], p[1], p[2], p[4]) for p in PEOPLE):
        profile = profiles[legacy_id]
        if manager and profile.manager_id is None and manager in profiles:
            profile.manager = profiles[manager]
            profile.save(update_fields=["manager"])
    start = today - timedelta(days=DAYS)
    for index, (legacy_id, _, office, joined, _) in enumerate(PEOPLE):
        profile = profiles[legacy_id]
        rnd = random.Random(1000 + index * 7919)
        join_date = date.fromisoformat(joined)
        day = today - timedelta(days=1)
        while day >= start:
            if day.weekday() < 5 and day >= join_date:
                _, created = _record(profile, day, OFFICE_PLACE.get(office, PLACES[0]), rnd, index, today, tz)
                counts["records"] += int(created)
            day -= timedelta(days=1)
    counts["sessions"] = AttendanceSession.objects.filter(source=SessionSource.SEED).count()
    if not AttendanceSettings.objects.exists():
        first = today.replace(day=1)
        month = (first.month - 10) % 12 + 1
        year = first.year - (1 if first.month <= 9 else 0)
        AttendanceSettings.objects.create(legacy_id="attendance-settings", cycle_start_date=date(year, month, 11), repeat_on="11",
                                          cycle_every=1, qr_every=5)
        counts["settings"] = 1
    _, created = AttendanceLocation.objects.update_or_create(
        legacy_id="loc-chilonzor",
        defaults=dict(name="Chilonzor filiali", devices=["DESKTOP", "MOBILE"], qr_code=True, geofencing=True,
                      address="Namuna ko'chasi, 1, Chilonzor tumani, Toshkent", radius_km=1, policy="DENY_OUTSIDE", timezone=TZ,
                      office=Office.objects.filter(name="Chilonzor filiali").first()))
    counts["locations"] = int(created)
    return counts
