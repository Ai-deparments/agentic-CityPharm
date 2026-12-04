"""Seed: the 24 fictional employees of demo_people.json (formerly frontend-hr/src/data/people.ts, which the HR pages no
longer carry: they read the real people from the server) with the enrichment the old front-end seed had (buildRecord), into the core rows (departments, offices, job titles — this module is the
only one that seeds core rows) and this module's tables. Idempotent: everything is keyed by legacy_id / unique names."""

from __future__ import annotations

import json
import re
from datetime import date
from pathlib import Path

from django.db import transaction

from hrapp.apps.hr.core.models import Department, EmployeeProfile, EmployeeStatus, JobTitle, Office, WorkSchedule
from hrapp.apps.staff.models import Employee

from .models import EmergencyContact, EmployeeAddress, EmployeeCard, EmployeeDocument, EmploymentContract, JobTimelineEvent, PersonalInfo
from .services import handle_of, slug

DEMO_PEOPLE = Path(__file__).resolve().parent / "demo_people.json"
STATUS = {"ON_BOARDING": EmployeeStatus.ONBOARDING}
EMPLOYMENT = {"Fulltime": "FULLTIME", "Parttime": "PARTTIME", "Contractor": "CONTRACTOR"}
CITIES = [
    {"city": "Toshkent", "state": "Toshkent shahri", "street": "Amir Temur shoh ko'chasi, 108", "postCode": "100084"},
    {"city": "Samarqand", "state": "Samarqand viloyati", "street": "Registon ko'chasi, 12", "postCode": "140100"},
    {"city": "Buxoro", "state": "Buxoro viloyati", "street": "Mustaqillik ko'chasi, 48", "postCode": "200100"},
    {"city": "Farg'ona", "state": "Farg'ona viloyati", "street": "Al-Farg'oniy ko'chasi, 7", "postCode": "150100"},
]
COUNTRY = "O'zbekiston"
NATIONALITIES = ["O'zbekiston", "Qozog'iston", "Qirg'iziston", "Tojikiston", "Turkmaniston", "Rossiya", "Turkiya"]
CONTACTS = ["Alisher Karimov", "Mavluda Xolmatova", "Kamol Islomov", "Nodira Salimova", "Lutfullo Mirzayev"]
TIMEZONE = "GMT +05:00 Toshkent, Samarqand, Buxoro"
CONTRACT_TYPE = {"Fulltime": "To'liq stavka", "Parttime": "Yarim stavka", "Contractor": "Shartnoma asosida"}
SCHEDULES = [("Standart ish vaqti", "09:00", "18:00", 60), ("Moslashuvchan ish vaqti", "10:00", "18:00", 48), ("Smenali ish", "08:00", "20:00", 60)]
HQ = "Bosh ofis"


def people() -> list[dict]:
    """The demo people (fictional), as the former front-end directory listed them."""
    return json.loads(DEMO_PEOPLE.read_text(encoding="utf-8"))


def index_of(employee: dict) -> int:
    n = int(re.sub(r"\D", "", employee["employeeNo"]) or 0)
    return max(0, n - 1001)


@transaction.atomic
def seed() -> dict[str, int]:
    rows = people()
    counts = {"departments": 0, "offices": 0, "job_titles": 0, "work_schedules": 0, "employees": 0, "documents": 0, "contracts": 0, "job_events": 0}
    schedules = []
    for name, start, end, brk in SCHEDULES:
        ws, made = WorkSchedule.objects.get_or_create(name=name, defaults={"legacy_id": f"ws-{slug(name)}", "start_time": start, "end_time": end,
                                                                           "days_off": [6, 7], "break_minutes": brk})
        schedules.append(ws)
        counts["work_schedules"] += int(made)
    for name in dict.fromkeys(e["department"] for e in rows):
        _, made = Department.objects.get_or_create(name=name, defaults={"legacy_id": f"dept-{slug(name)}", "key": slug(name)})
        counts["departments"] += int(made)
    for name in dict.fromkeys(e["office"] for e in rows):
        _, made = Office.objects.get_or_create(name=name, defaults={"legacy_id": f"office-{slug(name)}", "is_headquarters": name == HQ})
        counts["offices"] += int(made)
    for e in rows:
        _, made = JobTitle.objects.get_or_create(name=e["jobTitle"], defaults={"legacy_id": f"title-{slug(e['jobTitle'])}",
                                                                              "department": Department.objects.get(name=e["department"])})
        counts["job_titles"] += int(made)

    profiles: dict[str, EmployeeProfile] = {}
    for e in rows:                                  # first pass: the people (managers linked in the second)
        first, _, last = e["name"].partition(" ")
        i = index_of(e)
        department = Department.objects.get(name=e["department"])
        profile = EmployeeProfile.objects.filter(legacy_id=e["id"]).first()
        hired = date.fromisoformat(e["joinDate"])
        if profile is None:
            registry = Employee.objects.create(full_name=e["name"], position=e["jobTitle"][:100], department=department.key,
                                               start_date=hired, status="active")
            profile = EmployeeProfile(legacy_id=e["id"], employee=registry)
            counts["employees"] += 1
        profile.first_name, profile.last_name, profile.work_email = first, last, e["email"]
        profile.handle = handle_of(e["name"])
        profile.job_title = JobTitle.objects.get(name=e["jobTitle"])
        profile.department, profile.office = department, Office.objects.get(name=e["office"])
        profile.work_schedule = schedules[0 if i % 2 == 0 else 1]
        profile.employment_type = EMPLOYMENT[e["employmentType"]]
        profile.status = STATUS.get(e["status"], e["status"])
        profile.hired_at = hired
        profile.save()
        profiles[e["id"]] = profile
        EmployeeCard.objects.update_or_create(profile=profile, defaults={"employee_no": e["employeeNo"], "account_status": e["accountStatus"],
                                                                         "avatar_tint": e["avatarTint"]})
        PersonalInfo.objects.update_or_create(profile=profile, defaults={
            "legal_name": f"{e['name']} Anvarovna" if e["id"] == "emp-001" else e["name"],
            "gender": e["gender"], "birth_date": date.fromisoformat(e["birthDate"]),
            "nationality": NATIONALITIES[0 if i % 2 == 0 else i % len(NATIONALITIES)],
            "marital_status": "Married" if i % 3 == 1 else None,
            "personal_tax_id": "" if i % 2 == 0 else f"TX-{e['employeeNo']}-{(i * 7919) % 10000}",
            "social_insurance": "" if i % 2 == 0 else f"SI {(i * 104729) % 100000000}",
            "health_insurance": "" if i % 4 == 3 else "Namuna Sug'urta",
            "phone": e["phone"], "timezone": TIMEZONE, "birthday_visibility": "EVERYONE"})
        place = CITIES[i % len(CITIES)]
        EmployeeAddress.objects.update_or_create(profile=profile, defaults={
            "primary": f"{place['street']}, {place['city']}, {COUNTRY}", "country": COUNTRY, "state": place["state"],
            "city": place["city"], "post_code": place["postCode"]})
        if not profile.emergency_contacts.exists():
            EmergencyContact.objects.create(profile=profile, full_name=CONTACTS[i % len(CONTACTS)], phone=f"+9989000002{(i % 9) + 1}0")
        _, made = EmploymentContract.objects.update_or_create(legacy_id=f"{e['id']}-ct-1", defaults={
            "profile": profile, "number": f"#{12345 + i}", "name": "Masofaviy ish", "type": CONTRACT_TYPE[e["employmentType"]],
            "start_date": hired, "end_date": None})
        counts["contracts"] += int(made)
        docs = [(f"{e['id']}-ps-1", "PAYSLIP", "Payslips_20 Aug.pdf", 184, date(2024, 8, 20)),
                (f"{e['id']}-ps-2", "PAYSLIP", "Payslips_20 Oct.pdf", 191, date(2024, 10, 20))]
        if e["id"] != "emp-001":
            docs.insert(0, (f"{e['id']}-doc-1", "PERSONAL", f"CV_{first.lower()}_v.1.pdf", 412, hired))
        for legacy, kind, name, size, when in docs:
            _, made = EmployeeDocument.objects.update_or_create(legacy_id=legacy, defaults={
                "profile": profile, "kind": kind, "name": name, "size_kb": size, "uploaded_at": when})
            counts["documents"] += int(made)
    for e in rows:                                  # second pass: managers and the first job event
        profile = profiles[e["id"]]
        manager = profiles.get(e["managerId"]) if e.get("managerId") else None
        profile.manager = manager
        profile.save(update_fields=["manager", "updated_at"])
        _, made = JobTimelineEvent.objects.update_or_create(legacy_id=f"{e['id']}-job-1", defaults={
            "profile": profile, "effective_date": profile.hired_at, "job_title": e["jobTitle"], "position_type": "",
            "employment_type": EMPLOYMENT[e["employmentType"]], "line_manager": manager})
        counts["job_events"] += int(made)
    for e in rows:                                  # department heads: the first executive of each department
        if e.get("managerId") is None:
            Department.objects.filter(name=e["department"], head__isnull=True).update(head=profiles[e["id"]])
    return counts
