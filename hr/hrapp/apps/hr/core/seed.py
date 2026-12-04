"""The organisation core's seed: departments, offices, job titles and work schedules of the demo company
(`frontend-hr/src/features/settings/data/seed.ts`, `src/data/people.ts`), upserted by `legacy_id` so every run is
idempotent. Employees are the employees agent's seed (by legacy id `emp-NNN`); this one gives them the rows to point at.

    from hrapp.apps.hr.core.seed import seed; seed()   # -> {"departments": 10, "offices": 5, "job_titles": 21, ...}
"""

from __future__ import annotations

from datetime import time

from django.db import transaction

from hrapp.apps.hr.core.models import CompanyProfile, Department, JobTitle, Office, WorkSchedule

# (legacy id, key, name, description) — DEPARTMENTS_SEED; the parent is not a column yet (the key keeps the tree readable).
DEPARTMENTS = [
    ("dep-root", "namuna-savdo", "Namuna Savdo", "Bosh ofis"),
    ("dep-management", "boshqaruv", "Boshqaruv", "Kompaniya rahbariyati"),
    ("dep-design", "dizayn", "Dizayn", "Dizayn bo'limi"),
    ("dep-product", "mahsulot", "Mahsulot jamoasi", "Mahsulot jamoasi"),
    ("dep-finance", "moliya", "Moliya", "Moliya bo'limi"),
    ("dep-hr", "hr", "Inson resurslari", "Inson resurslari"),
    ("dep-it", "it", "IT", "Axborot texnologiyalari"),
    ("dep-uiux", "ui-ux", "UI/UX dizayn", "Mahsulot dizayni"),
    ("dep-graphic", "grafik-dizayn", "Grafik dizayn", "Vizual dizayn"),
    ("dep-recruiting", "ishga-qabul", "Ishga qabul", "Nomzodlarni tanlash va ishga qabul qilish"),
]

# (legacy id, name, city, timezone, headquarters) — the demo company's offices; the people work in the last three.
OFFICES = [
    ("office-yunusobod", "Yunusobod filiali", "Toshkent", "Asia/Tashkent", False),
    ("office-buxoro", "Buxoro filiali", "Buxoro", "Asia/Tashkent", False),
    ("office-main", "Chilonzor filiali", "Toshkent", "Asia/Tashkent", False),
    ("office-hq", "Bosh ofis", "Toshkent", "Asia/Tashkent", True),
    ("office-samarqand", "Samarqand filiali", "Samarqand", "Asia/Tashkent", False),
]

# JOB_TITLES in people.ts = the distinct titles sorted; `jt-<n>` follows that order (JOB_TITLES_SEED).
JOB_TITLES = sorted([
    "3D dizayner", "Backend dasturchi", "CEO", "CFO", "CPO", "CTO", "Dizayn rahbari", "Grafik dizayner",
    "HR mutaxassisi", "IT yordam mutaxassisi", "Iste'dodlar bo'yicha yetakchi", "Kichik dizayner", "Kreativ direktor",
    "Loyiha menejeri", "Ma'muriy menejer", "Mijozlar menejeri", "Moliyachi", "Rekruter", "Savdo menejeri",
    "UI/UX dizayner", "Yetakchi dizayner",
])

# (legacy id, name, start, end, days off ISO, break minutes) — WORK_SCHEDULES_SEED (8 h and 7 h days, Mon–Fri).
SCHEDULES = [
    ("ws-40", "Du–Ju, haftasiga 40 soat", time(9, 0), time(18, 0), [6, 7], 60),
    ("ws-35", "Du–Ju, haftasiga 35 soat", time(9, 0), time(17, 0), [6, 7], 60),
]

# The demo company: invented, as every name in these seeds (a real company's profile is its own, set on Settings).
COMPANY = {"name": "Namuna Savdo", "website": "www.example.uz", "phone": "+998900000000",
           "email": "info@example.uz", "currency": "UZS"}


def _upsert(model, legacy_id: str, **fields) -> bool:
    """update_or_create by legacy id; a row with the same unique name but no legacy id (made by hand) is adopted."""
    row = model.objects.filter(legacy_id=legacy_id).first()
    if row is None and "name" in fields:
        row = model.objects.filter(name=fields["name"]).first()
    if row is None:
        model.objects.create(legacy_id=legacy_id, **fields)
        return True
    for key, value in fields.items():
        setattr(row, key, value)
    row.legacy_id = legacy_id
    row.save()
    return False


def seed() -> dict[str, int]:
    """Upserts everything; returns how many rows each table holds afterwards."""
    with transaction.atomic(using=Department.objects.db):      # the Store's alias, never the unused default
        return _seed()


def _seed() -> dict[str, int]:
    for legacy_id, key, name, description in DEPARTMENTS:
        row = Department.objects.filter(legacy_id=legacy_id).first() or Department.objects.filter(key=key).first()
        if row is None:
            Department.objects.create(legacy_id=legacy_id, key=key, name=name, description=description)
        else:
            row.legacy_id, row.name, row.description = legacy_id, name, description
            row.save()
    for legacy_id, name, city, tz, hq in OFFICES:
        _upsert(Office, legacy_id, name=name, city=city, timezone=tz, is_headquarters=hq)
    for index, title in enumerate(JOB_TITLES):
        _upsert(JobTitle, f"jt-{index + 1}", name=title)
    for legacy_id, name, start, end, off, pause in SCHEDULES:
        _upsert(WorkSchedule, legacy_id, name=name, start_time=start, end_time=end, days_off=off, break_minutes=pause)
    if not CompanyProfile.objects.exists():
        CompanyProfile.objects.create(**COMPANY)
    return {"departments": Department.objects.count(), "offices": Office.objects.count(),
            "job_titles": JobTitle.objects.count(), "work_schedules": WorkSchedule.objects.count(),
            "company": CompanyProfile.objects.count()}
