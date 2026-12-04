"""./manage.py hr_demo_dorixona [--company NAME] — the demo company dressed as a pharmacy chain, for a pharmacy
client's stand (run after hr_seed_demo; `hrapp seed-demo --dorixona`).

The demo seed's people, leave, pay and hiring stay as they are (the tests read them); this renames what a pharmacy's
director would find strange: departments, branches, job titles, the open vacancies and the company profile. Every
name is invented. Only on a stand (the same DEMO-STEND check as hr_seed_demo) and idempotent: rows are found by
their demo legacy ids, so running it twice changes nothing more.
"""

from __future__ import annotations

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from hrapp.apps.hr.management.commands.hr_seed_demo import demo_refused

# department legacy id -> (name, description)
DEPARTMENTS = {
    "dep-management": ("Boshqaruv", "Tarmoq rahbariyati"),
    "dep-design": ("Dorixonalar", "Filiallardagi dorixonalar ishi"),
    "dep-product": ("Filiallar savdosi", "Kassa va mijozlarga xizmat"),
    "dep-finance": ("Moliya", "Buxgalteriya va hisob-kitob"),
    "dep-hr": ("Inson resurslari", "Xodimlar bilan ishlash"),
    "dep-it": ("IT", "Kassa dasturlari va texnika"),
    "dep-uiux": ("Ombor", "Dori-darmonni qabul qilish va saqlash"),
    "dep-graphic": ("Sifat nazorati", "Saqlash sharoiti va muddatlar"),
    "dep-recruiting": ("Ishga qabul", "Nomzodlarni tanlash va ishga qabul qilish"),
}

# office legacy id -> (name, city)
OFFICES = {
    "office-yunusobod": ("Yunusobod filiali", "Toshkent"),
    "office-buxoro": ("Sergeli filiali", "Toshkent"),
    "office-main": ("Chilonzor filiali", "Toshkent"),
    "office-hq": ("Bosh ofis", "Toshkent"),
    "office-samarqand": ("Mirzo Ulugʻbek filiali", "Toshkent"),
}
OLD_OFFICE_NAMES = {"Buxoro filiali": "Sergeli filiali", "Samarqand filiali": "Mirzo Ulugʻbek filiali"}

# employee legacy id -> (job title, department legacy id or None to keep)
PEOPLE = {
    "emp-001": ("Farmatsevt", "dep-design"),
    "emp-002": ("Kassir", "dep-product"),
    "emp-003": ("Buxgalter", None),
    "emp-004": ("Filial mudiri", "dep-design"),
    "emp-005": ("Hudud mudiri", None),
    "emp-006": ("Katta farmatsevt", None),
    "emp-007": ("IT yordam mutaxassisi", None),
    "emp-008": ("Farmatsevt", None),
    "emp-009": ("Direktor", None),
    "emp-010": ("Operatsion direktor", None),
    "emp-011": ("Moliya direktori", None),
    "emp-012": ("Farmatsevtika direktori", None),
    "emp-013": ("HR mutaxassisi", None),
    "emp-014": ("Mijozlar xizmati menejeri", "dep-product"),
    "emp-015": ("Maʼmuriy menejer", None),
    "emp-016": ("Filial mudiri", "dep-design"),
    "emp-017": ("Kassir", "dep-product"),
    "emp-018": ("Farmatsevt", "dep-design"),
    "emp-019": ("HR mutaxassisi", None),
    "emp-020": ("Dorixonalar boʻyicha rahbar", None),
    "emp-021": ("Farmatsevt-stajyor", None),
    "emp-022": ("Omborchi", "dep-uiux"),
    "emp-023": ("Rekruter", None),
    "emp-024": ("Isteʼdodlar boʻyicha yetakchi", None),
}

DESCRIPTION_FARM = (
    "<p>Filialimizga farmatsevt kerak: retsept boʻyicha dori berish, mijozga dori haqida tushuntirish, "
    "saqlash muddatlarini kuzatish.</p><ul><li>Farmatsevtika boʻyicha oʻrta maxsus yoki oliy maʼlumot</li>"
    "<li>Smenali ish: 08:00–20:00</li><li>Oʻzbek va rus tillari</li></ul>")
DESCRIPTION_KASSA = (
    "<p>Kassir: kassada ishlash, chek berish, smena oxirida kassani topshirish.</p>"
    "<ul><li>Kassa bilan ishlash tajribasi afzal</li><li>Smenali ish</li></ul>")
DESCRIPTION_OMBOR = (
    "<p>Omborchi: dori-darmonni qabul qilish, filiallarga joʻnatish, saqlash sharoitini kuzatish.</p>"
    "<ul><li>Hisob dasturi bilan ishlay olish</li><li>Masʼuliyat</li></ul>")
# job legacy id -> (title, department, office, description)
JOBS = {
    "job-3d-designer": ("Farmatsevt", "Dorixonalar", "Chilonzor filiali", DESCRIPTION_FARM),
    "job-uiux-designer": ("Kassir", "Filiallar savdosi", "Yunusobod filiali", DESCRIPTION_KASSA),
    "job-android-closed": ("Omborchi", "Ombor", "Bosh ofis", DESCRIPTION_OMBOR),
    "job-android-unactive": ("Omborchi", "Ombor", "Bosh ofis", DESCRIPTION_OMBOR),
}
TAGS = {"tag-design": "Farmatsevtika", "tag-engineer": "Ombor", "tag-product": "Kassa"}


class Command(BaseCommand):
    help = "The demo company as a pharmacy chain (a stand only; after hr_seed_demo)."

    def add_arguments(self, parser):
        parser.add_argument("--company", default="", help="the company's name on the demo profile")

    def handle(self, *args, **options):
        refused = demo_refused()
        if refused:
            raise CommandError(refused)
        counts = dress(options["company"])
        self.stdout.write("pharmacy demo: " + ", ".join(f"{k} {v}" for k, v in counts.items()))


def dress(company: str = "") -> dict[str, int]:
    from hrapp.apps.hr.core.models import CompanyProfile, Department, EmployeeProfile, JobTitle, Office
    from hrapp.apps.hr.employees.models import JobTimelineEvent
    from hrapp.apps.hr.recruitment.models import Job, RecruitmentTag

    counts = {"departments": 0, "offices": 0, "people": 0, "jobs": 0}
    with transaction.atomic(using=Department.objects.db):
        departments = {}
        for legacy, (name, description) in DEPARTMENTS.items():
            row = Department.objects.filter(legacy_id=legacy).first()
            if row is None:
                continue
            row.name, row.description = name, description
            row.save()
            departments[legacy] = row
            counts["departments"] += 1
        root = Department.objects.filter(legacy_id="dep-root").first()
        if root and company:
            root.name = company
            root.save()
        for legacy, (name, city) in OFFICES.items():
            row = Office.objects.filter(legacy_id=legacy).first()
            if row is None:
                continue
            # the employees seed also makes offices by name: fold such a twin into the demo row first
            twin = Office.objects.filter(name=name).exclude(pk=row.pk).first()
            if twin:
                EmployeeProfile.objects.filter(office=twin).update(office=row)
                twin.name = f"{twin.name} ({twin.pk})"
                twin.save()
            row.name, row.city = name, city
            row.save()
            counts["offices"] += 1
        for old, new in OLD_OFFICE_NAMES.items():
            stray = Office.objects.filter(name=old).first()
            target = Office.objects.filter(name=new).first()
            if stray and target and stray.pk != target.pk:
                EmployeeProfile.objects.filter(office=stray).update(office=target)
        for legacy, (title, dep_legacy) in PEOPLE.items():
            profile = EmployeeProfile.objects.filter(legacy_id=legacy).select_related("employee").first()
            if profile is None:
                continue
            department = departments.get(dep_legacy) if dep_legacy else profile.department
            job_title, _ = JobTitle.objects.get_or_create(name=title, defaults={"department": department})
            profile.job_title = job_title
            if department is not None:
                profile.department = department
            profile.save()
            if profile.employee_id:
                profile.employee.position = title[:100]
                if department is not None:
                    profile.employee.department = department.key
                profile.employee.save()
            JobTimelineEvent.objects.filter(legacy_id=f"{legacy}-job-1").update(job_title=title)
            counts["people"] += 1
        for legacy, (title, department, office, description) in JOBS.items():
            done = Job.objects.filter(legacy_id=legacy).update(
                title=title, department=department, office=office, description=description,
                department_ref=Department.objects.filter(name=department).first(),
                office_ref=Office.objects.filter(name=office).first())
            counts["jobs"] += done
        for legacy, name in TAGS.items():
            RecruitmentTag.objects.filter(legacy_id=legacy).update(name=name)
        profile = CompanyProfile.objects.first()
        if profile and company:
            profile.name = company
            profile.save()
    return counts
