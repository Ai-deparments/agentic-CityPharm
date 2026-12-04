"""Demo data of the documents module (documents, news, checklists), translated from the HR pages' mock seeds
(frontend-hr/src/features/{documents,news,checklists}/data/*seed.ts). Fictional people and content only.

    from hrapp.apps.hr.documents.seed import seed;  seed()   →  {"folders": 7, "files": 16, …}

Idempotent: every row is found again by its `legacy_id`. The seeded files are names and sizes only — there are no
bytes behind them (`stored_name` empty), so a download answers 404.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone as dt_timezone

from django.db import transaction

from hrapp.apps.hr.core.models import EmployeeProfile
from hrapp.apps.staff.models import Employee

from .models import (ChecklistRun, ChecklistRunTask, ChecklistTemplate, ChecklistTemplateTask, DocumentFile,
                     DocumentFolder, DocumentShare, NewsArticle)
from .services import ALLOWED, sanitise_html

MB = 1024 * 1024

# the people these seeds name (frontend-hr/src/data/people.ts); made only when the core seed has not made them yet
PEOPLE = {
    "emp-001": "Nilufar Karimova", "emp-002": "Malika Yusupova", "emp-003": "Jamshid Rahimov", "emp-004": "Gulnora Tursunova",
    "emp-005": "Feruza Ahmedova", "emp-006": "Sherzod Qodirov", "emp-007": "Otabek Qodirov", "emp-009": "Zarina Nazarova",
    "emp-011": "Davron Sobirov", "emp-013": "Gulnora Hamidova", "emp-018": "Anvar Salimov", "emp-019": "Javohir Islomov",
    "emp-021": "Laylo Abdullayeva", "emp-022": "Sardor Xolmatov", "emp-023": "Dildora Fayziyeva", "emp-024": "Mohira Aliyeva",
}
ME, MALIKA, JAMSHID, GULNORA_T, FERUZA, SHERZOD, OTABEK, ZARINA = ("emp-001", "emp-002", "emp-003", "emp-004", "emp-005",
                                                               "emp-006", "emp-007", "emp-009")
DAVRON, GULNORA_H, JAVOHIR, LAYLO, SARDOR, DILDORA, MOHIRA = ("emp-011", "emp-013", "emp-019", "emp-021", "emp-022",
                                                          "emp-023", "emp-024")


def _noon(day: str) -> datetime:
    """A seed's date as a moment: noon UTC, the same calendar day on the company's clock."""
    d = date.fromisoformat(day)
    return datetime(d.year, d.month, d.day, 12, tzinfo=dt_timezone.utc)


# The checklists' dates were written for a demo «today» of 1 March 2023; on a stand they move with the real today (whole
# weeks, so a Monday stays a Monday): overdue, due this week and done ones look as they did, whatever year it is.
DEMO_TODAY = date(2023, 3, 1)


def _shift() -> timedelta:
    from hrapp.runtime.clock import company_date
    return timedelta(weeks=(company_date() - DEMO_TODAY).days // 7)


def _rel(day: str, shift: timedelta) -> date:
    return date.fromisoformat(day) + shift


def _employee(legacy_id: str) -> EmployeeProfile:
    profile = EmployeeProfile.objects.filter(legacy_id=legacy_id).first()
    if profile:
        return profile
    first, last = PEOPLE[legacy_id].split(" ", 1)
    row = Employee.objects.create(full_name=f"{first} {last}", position="", status="active")
    return EmployeeProfile.objects.create(legacy_id=legacy_id, employee=row, first_name=first, last_name=last)


# ------------------------------------------------------------------ documents

FOLDERS = [   # legacy id, name, description, owner, created, share scope, targets
    ("fld-designer-essential", "Dizaynerlar uchun asosiy hujjatlar", "Yangi dizaynerlar uchun brend materiallari va dizayn yo'riqnomalari",
     ME, "2023-03-28", "department", ["Dizayn"]),
    ("fld-essential-tax", "Soliq hujjatlari", "Soliq hisobotlari va to'lovlar bo'yicha asosiy hujjatlar", LAYLO, "2023-03-24", "everyone", []),
    ("fld-project-manager", "Loyiha boshqaruvi", "", DILDORA, "2023-01-21", "everyone", []),
    ("fld-uiux-designer", "UI/UX dizayn", "UI/UX dizayn jamoasi uchun ish tartibi va standartlar", JAMSHID, "2023-01-10",
     "department", ["Dizayn", "Mahsulot jamoasi"]),
    ("fld-it-development", "IT ishlab chiqish", "IT ishlab chiqish jamoasi uchun ish tartibi va yo'riqnomalar", DAVRON, "2022-01-01",
     "employee-group", ["Moslashuvdagi xodimlar", "Ishdan chiqayotgan xodimlar", "Sinov muddatidagi xodimlar", "Barcha xodimlar",
                        "To'liq stavkali xodimlar"]),
    ("fld-recruitment-kit", "Ishga qabul to'plami", "Suhbat baholash varaqalari, taklif xati shablonlari va ishga olish nazorat ro'yxatlari",
     MOHIRA, "2022-11-14", "offices", ["Bosh ofis"]),
    ("fld-engineering-handbook", "Dasturchilar qo'llanmasi", "", SARDOR, "2022-08-02", "department", ["IT"]),
]

FILES = [     # legacy id, folder, name, megabytes, uploaded by, uploaded on
    ("file-tax-01", "fld-essential-tax", "Essential Tax 01.pdf", 1, LAYLO, "2023-03-24"),
    ("file-tax-02", "fld-essential-tax", "Essential Tax 02.pdf", 1.5, LAYLO, "2023-03-24"),
    ("file-tax-03", "fld-essential-tax", "Essential Tax 03.pdf", 2, LAYLO, "2023-03-25"),
    ("file-tax-04", "fld-essential-tax", "Essential Tax 04.pdf", 2, ME, "2023-03-27"),
    ("file-tax-05", "fld-essential-tax", "Essential Tax 05.pdf", 2.5, ME, "2023-03-28"),
    ("file-pm-01", "fld-project-manager", "Project Charter Template.pdf", 4.2, DILDORA, "2023-01-21"),
    ("file-pm-02", "fld-project-manager", "Sprint Planning Sheet.xlsx", 6.1, DILDORA, "2023-01-22"),
    ("file-pm-03", "fld-project-manager", "Stakeholder Map.docx", 4.7, ME, "2023-02-03"),
    ("file-ux-01", "fld-uiux-designer", "Design Review SOP.pdf", 5.5, JAMSHID, "2023-01-10"),
    ("file-ux-02", "fld-uiux-designer", "Handoff Checklist.pdf", 5.5, MALIKA, "2023-01-12"),
    ("file-it-01", "fld-it-development", "Code Review SOP.pdf", 6, DAVRON, "2022-01-01"),
    ("file-it-02", "fld-it-development", "Incident Response Runbook.pdf", 4, DAVRON, "2022-01-05"),
    ("file-it-03", "fld-it-development", "Release Procedure.pdf", 5, SARDOR, "2022-02-14"),
    ("file-it-04", "fld-it-development", "Architecture Overview.png", 5, SARDOR, "2022-03-01"),
    ("file-rec-01", "fld-recruitment-kit", "Interview Scorecard.pdf", 0.8, MOHIRA, "2022-11-14"),
    ("file-rec-02", "fld-recruitment-kit", "Offer Letter Template.docx", 1.2, MOHIRA, "2022-11-15"),
]


def _seed_documents() -> dict[str, int]:
    folders = {}
    for legacy_id, name, description, owner, created, scope, targets in FOLDERS:
        folder, _ = DocumentFolder.objects.update_or_create(legacy_id=legacy_id, defaults=dict(
            name=name, description=description, owner=_employee(owner), share_scope=scope, created_at=_noon(created),
            updated_at=_noon(created)))
        folder.shares.exclude(target__in=targets).delete()
        for target in targets:
            DocumentShare.objects.get_or_create(folder=folder, target=target)
        folders[legacy_id] = folder
    for legacy_id, folder_id, name, megabytes, by, on in FILES:
        DocumentFile.objects.update_or_create(legacy_id=legacy_id, defaults=dict(
            folder=folders[folder_id], employee=None, name=name, mime=ALLOWED[name.rsplit(".", 1)[-1].lower()],
            size_bytes=round(megabytes * MB), uploaded_by=_employee(by), uploaded_at=_noon(on)))
    return {"folders": len(FOLDERS), "files": len(FILES)}


# ------------------------------------------------------------------ news

PROMOTION_BODY = "".join([
    "<p>Hurmatli hamkasblar!</p><p><br></p>",
    "<p>Hugh Gough InfoTech kompaniyasining yangi marketing direktorlaridan biri etib tayinlanganini mamnuniyat bilan e'lon qilaman.</p><p><br></p>",
    "<p>Hugh InfoTech'da o'n yilga yaqin ishlab, mehnatsevarligi va o'z ishiga sadoqati bilan pog'onama-pog'ona o'sib keldi. Shu o'n yilning uch yilida u marketing menejeri bo'lib ishladi va yillik savdo hamda mijozlarni saqlab qolish bo'yicha hisobotlar ko'rsatganidek, namunali natijalarga erishdi.</p><p><br></p>",
    "<p>Hugh har doim tashabbus ko'rsatib, undan kutilganidan ham ko'proq mehnat qildi: InfoTech mijozlarga sifatli xizmat ko'rsatishi va rejalashtirilgan natijalarni muddatidan ancha oldin topshirishi uchun astoydil harakat qildi. Marketing bo'limi rahbarlaridan biri sifatida yangi lavozimida ham xuddi shunday fidoyilik va mas'uliyatni kutamiz.</p><p><br></p>",
    "<p>Marketing direktori sifatida Hugh marketing rejalarini ishlab chiqishda bevosita ishtirok etadi. Asosiy e'tibor InfoTech'ning ikkita eng yirik loyihasiga — Deuz loyihasi va kelgusi yilda ishga tushishi kutilayotgan besh yillik MegaWide loyihasiga qaratiladi. Albatta, bu uning tajribasi va yetakchiligini talab qiladigan boshqa joriy marketing loyihalariga qo'shimcha.</p><p><br></p>",
    "<p>Keling, Hugh'ni lavozim ko'tarilishi bilan tabriklaymiz va kelgusi ishlarida omad tilaymiz.</p><p><br></p>",
    "<p>Hurmat bilan</p>",
])
SECURITY_BODY = "".join([
    "<p>Hurmatli jamoa!</p><p><br></p>",
    "<p>Kompaniya va mijozlar ma'lumotlarini himoya qilish maqsadida shu oydan boshlab quyidagi xavfsizlik qoidalari barcha xodimlar va pudratchilar uchun majburiy hisoblanadi:</p><p><br></p>",
    "<ul><li>Kompaniyaning parol menejeridan foydalaning va barcha ish hisoblarida ikki bosqichli tasdiqlashni yoqing.</li><li>Ish joyingizdan ketganingizda, hatto bir daqiqaga bo'lsa ham, ekranni qulflang.</li><li>Ish hujjatlarini hech qachon shaxsiy elektron pochta yoki messenjerlarga yubormang.</li><li>Yo'qolgan qurilmalar va shubhali xatlar haqida bir soat ichida IT bo'limiga xabar bering.</li></ul><p><br></p>",
    "<p>To'liq siyosat Hujjatlar › Siyosatlar bo'limida joylashgan. Xavfsizlikni ta'minlashdagi yordamingiz uchun rahmat.</p>",
])
PROPERTY_BODY = "".join([
    "<p>Kompaniya mulki — noutbuklar, telefonlar, kirish kartalari va dasturiy litsenziyalar — ish maqsadlarida beriladi. Ishga xalaqit bermasa, qonunni buzmasa va kompaniyani xavf ostiga qo'ymasa, oqilona shaxsiy foydalanishga ruxsat etiladi.</p><p><br></p>",
    "<p>Jihozlar oxirgi ish kunida qaytarilishi shart. Beparvolik tufayli yetkazilgan zarar imzolangan jihoz shartnomasiga muvofiq xodimdan undirilishi mumkin.</p>",
])
VEHICLE_BODY = "".join([
    "<p>Ushbu qoralamada kim xizmat avtomobilini boshqarishi mumkinligi, safarlar qanday qayd etilishi hamda yoqilg'i va texnik xizmat xarajatlari qanday qoplanishi belgilangan.</p><p><br></p>",
    "<p><b>Kimlar uchun.</b> Amaldagi haydovchilik guvohnomasiga ega va so'nggi uch yilda qoidabuzarlik qilmagan xodimlar.</p><p><b>Qayd etish.</b> Har bir safar yo'lga chiqishdan oldin avtopark ilovasida ro'yxatga olinadi.</p><p><b>Xarajatlar.</b> Yoqilg'i cheklari 7 kun ichida xarajatlar formasi orqali topshiriladi.</p>",
])

NEWS = [      # legacy id, title, body, author, status, share, created, updated
    ("news-001", "Lavozim ko'tarilishi haqida e'lon", PROMOTION_BODY, JAMSHID, "PUBLISHED", "everyone", "2023-02-09T12:00:00+00:00", "2023-02-09T08:30:00+00:00"),
    ("news-002", "Xavfsizlik siyosati", SECURITY_BODY, DAVRON, "PUBLISHED", "everyone", "2023-02-09T11:00:00+00:00", "2023-02-09T10:00:00+00:00"),
    ("news-003", "Kompaniya mulkidan foydalanish siyosati", PROPERTY_BODY, "emp-018", "PUBLISHED", "everyone", "2023-02-09T10:00:00+00:00", "2023-02-09T11:00:00+00:00"),
    ("news-004", "Xizmat avtomobili siyosati", VEHICLE_BODY, GULNORA_H, "DRAFT", "managers", "2023-02-09T09:00:00+00:00", "2023-02-09T12:00:00+00:00"),
]


def _seed_news() -> dict[str, int]:
    for legacy_id, title, body, author, status, share, created, updated in NEWS:
        NewsArticle.objects.update_or_create(legacy_id=legacy_id, defaults=dict(
            title=title, body=sanitise_html(body), author=_employee(author), status=status, share=share, department=None,
            cover_url=None, date=date(2023, 2, 9), created_at=datetime.fromisoformat(created), updated_at=datetime.fromisoformat(updated)))
    return {"news": len(NEWS)}


# ------------------------------------------------------------------ checklists

WELCOME_KIT_HTML = ("<p>Yangi xodim uchun ish o'rni tayyor bo'lishini ta'minlang:</p><ol><li>Noutbuk</li>"
                    "<li>Ish elektron pochtasi</li><li>Intranet va jamoa saytlariga kirish</li></ol>")
COLLECT_DOCS_HTML = ("<p>Yangi xodimdan barcha zarur hujjatlarning qog'oz nusxalarini yig'ing:</p><ol>"
                     "<li>Pasport (ID-karta) nusxasi.</li><li>Tibbiy ko'rik ma'lumotnomasi.</li></ol>")
CONTRACT_HTML = "<p>Imzolangan mehnat shartnomasini xodimning shaxsiy hujjatlar papkasiga yuklang.</p>"
WORKSTATION_HTML = "<p>Birinchi ish kunigacha stol, monitor va kirish kartasini tayyorlang.</p>"
EXIT_HTML = "<p>Oxirgi ish kunida kompaniyaning barcha mulki qaytarilgani va ruxsatlar bekor qilinganiga ishonch hosil qiling.</p>"

TEMPLATES = [  # legacy id, kind, name, description, created
    ("tpl-on-1", "onboarding", "Ishga kiritish v.1", "Yangi xodim uchun asosiy vazifalarning standart ro'yxati", "2023-01-05"),
    ("tpl-on-2", "probation", "Sinov muddati", "Sinov muddati davomidagi maqsadlar va baholash", "2023-02-10"),
    ("tpl-off-1", "offboarding", "Ishdan chiqarish v.1", "Ishlarni topshirish, mulkni qaytarish va ruxsatlarni bekor qilish", "2023-01-12"),
    ("tpl-off-2", "offboarding", "Chiqish suhbati", "Fikr-mulohaza suhbati va yakuniy hujjatlar", "2023-03-02"),
]

TEMPLATE_TASKS = [  # template, order, name, type, assignee mode, offset days, anchor, description, specific assignee
    ("tpl-on-1", 1, "Kompaniya xush kelibsiz to'plamini tayyorlash", "CHECKLIST", "LINE_MANAGER", 1, "BEFORE", WELCOME_KIT_HTML, None),
    ("tpl-on-1", 2, "Ish o'rnini tayyorlash", "CHECKLIST", "HR_MANAGER", 2, "BEFORE", WORKSTATION_HTML, None),
    ("tpl-on-1", 3, "Hujjat topshirish — pasport (ID-karta) elektron nusxasi", "UPLOAD", "EMPLOYEE", 3, "AFTER", "", None),
    ("tpl-on-1", 4, "Ishga kirishdan oldin jamoa a'zolari bilan tanishish", "UPLOAD", "EMPLOYEE", 1, "BEFORE", "", None),
    ("tpl-on-1", 5, "Uy manzilini kiritish", "EMPLOYEE_INFORMATION", "EMPLOYEE", 0, "ON", "", None),
    ("tpl-on-1", 6, "Hujjatlarning qog'oz nusxalarini yig'ish", "UPLOAD", "HR_MANAGER", 5, "AFTER", COLLECT_DOCS_HTML, None),
    ("tpl-on-1", 7, "Favqulodda aloqa ma'lumotlarini kiritish", "EMPLOYEE_INFORMATION", "EMPLOYEE", 0, "ON", "", None),
    ("tpl-on-1", 8, "Imzolangan mehnat shartnomasini yuklash", "UPLOAD", "SPECIFIC", 7, "AFTER", CONTRACT_HTML, DILDORA),
    ("tpl-on-1", 9, "Yangi xodimni kutib olish va jamoaga tanishtirish", "CHECKLIST", "LINE_MANAGER", 0, "ON", "", None),
    ("tpl-on-1", 10, "Jamoa bilan tushlik qilish", "CHECKLIST", "LINE_MANAGER", 0, "ON", "", None),
    # probation: the key date is the period's last day (hire + 90)
    ("tpl-on-2", 1, "Sinov muddati maqsadlarini belgilash", "CHECKLIST", "LINE_MANAGER", 83, "BEFORE", "", None),
    ("tpl-on-2", 2, "Sinov muddati o'rtasidagi baholash", "CHECKLIST", "LINE_MANAGER", 45, "BEFORE", "", None),
    ("tpl-on-2", 3, "Imzolangan sinov muddati bahosini yuklash", "UPLOAD", "HR_MANAGER", 0, "ON", "", None),
    ("tpl-off-1", 1, "Noutbuk va kirish kartasini qaytarish", "CHECKLIST", "EMPLOYEE", 0, "ON", EXIT_HTML, None),
    ("tpl-off-1", 2, "Tizimlarga kirishni bekor qilish", "CHECKLIST", "SPECIFIC", 0, "ON", "", DAVRON),
    ("tpl-off-1", 3, "Imzolangan topshirish dalolatnomasini yuklash", "UPLOAD", "LINE_MANAGER", 3, "BEFORE", "", None),
    ("tpl-off-1", 4, "Yakuniy ish haqi varaqasini tasdiqlash", "EMPLOYEE_INFORMATION", "HR_MANAGER", 5, "BEFORE", "", None),
    ("tpl-off-2", 1, "Chiqish suhbatini rejalashtirish", "CHECKLIST", "HR_MANAGER", 7, "BEFORE", "", None),
    ("tpl-off-2", 2, "Chiqish suhbati qaydlarini yuklash", "UPLOAD", "HR_MANAGER", 1, "AFTER", "", None),
]

# the ones started by themselves on a hire / a dismissal (one per kind)
DEFAULT_TEMPLATES = {"tpl-on-1", "tpl-on-2", "tpl-off-1"}

# Nobody is both joining and leaving: the leavers (Sherzod, Gulnora H., Javohir) have no onboarding run.
RUNS = [      # legacy id, kind, employee, template, office, key date, status
    ("run-on-1", "onboarding", LAYLO, "tpl-on-1", "Chilonzor filiali", "2023-02-23", "IN_PROGRESS"),
    ("run-on-2", "onboarding", SARDOR, "tpl-on-1", "Chilonzor filiali", "2023-02-23", "IN_PROGRESS"),
    ("run-on-3", "onboarding", JAMSHID, "tpl-on-1", "Chilonzor filiali", "2023-02-23", "IN_PROGRESS"),
    ("run-on-4", "onboarding", DILDORA, "tpl-on-1", "Bosh ofis", "2023-01-16", "IN_PROGRESS"),
    ("run-on-5", "onboarding", MALIKA, "tpl-on-1", "Chilonzor filiali", "2023-03-07", "NOT_STARTED"),
    ("run-on-6", "onboarding", DAVRON, "tpl-on-1", "Samarqand filiali", "2021-12-27", "COMPLETED"),
    ("run-on-7", "onboarding", OTABEK, "tpl-on-1", "Samarqand filiali", "2023-04-03", "IN_PROGRESS"),
    ("run-pr-1", "probation", JAMSHID, "tpl-on-2", "Chilonzor filiali", "2023-05-24", "IN_PROGRESS"),
    ("run-off-1", "offboarding", SHERZOD, "tpl-off-1", "Chilonzor filiali", "2023-02-23", "IN_PROGRESS"),
    ("run-off-2", "offboarding", GULNORA_H, "tpl-off-1", "Chilonzor filiali", "2023-02-23", "IN_PROGRESS"),
    ("run-off-3", "offboarding", JAVOHIR, "tpl-off-2", "Bosh ofis", "2023-05-31", "NOT_STARTED"),
]

ONBOARDING_TASKS = [
    ("Yangi xodimni kutib olish va jamoaga tanishtirish", "CHECKLIST", ""),
    ("Kompaniya xush kelibsiz to'plamini tayyorlash", "CHECKLIST", WELCOME_KIT_HTML),
    ("Imzolangan mehnat shartnomasini yuklash", "UPLOAD", CONTRACT_HTML),
    ("Ish o'rnini tayyorlash", "CHECKLIST", WORKSTATION_HTML),
    ("Hujjat topshirish — pasport (ID-karta) elektron nusxasi", "UPLOAD", ""),
    ("Hujjatlarning qog'oz nusxalarini yig'ish", "UPLOAD", COLLECT_DOCS_HTML),
    ("Birinchi ish kuniga o'z vaqtida va tayyor kelish", "CHECKLIST", ""),
    ("Jamoa bilan tushlik qilish", "CHECKLIST", ""),
    ("Uy manzilini kiritish", "EMPLOYEE_INFORMATION", ""),
    ("Favqulodda aloqa ma'lumotlarini kiritish", "EMPLOYEE_INFORMATION", ""),
]
PROBATION_TASKS = [
    ("Sinov muddati maqsadlarini belgilash", "CHECKLIST", ""),
    ("Sinov muddati o'rtasidagi baholash", "CHECKLIST", ""),
    ("Imzolangan sinov muddati bahosini yuklash", "UPLOAD", ""),
]
OFFBOARDING_TASKS = [
    ("Ishlarni topshirish qaydlarini yig'ish", "UPLOAD", ""),
    ("Noutbuk va kirish kartasini qaytarish", "CHECKLIST", EXIT_HTML),
    ("Tizimlarga kirishni bekor qilish", "CHECKLIST", ""),
    ("Ish haqi ro'yxatidan chiqarish", "CHECKLIST", ""),
    ("Imzolangan topshirish dalolatnomasini yuklash", "UPLOAD", ""),
    ("Yakuniy ish haqi varaqasini tasdiqlash", "EMPLOYEE_INFORMATION", ""),
    ("Chiqish suhbatini rejalashtirish", "CHECKLIST", ""),
    ("Chiqish suhbati qaydlarini yuklash", "UPLOAD", ""),
    ("Elektron pochta hisobini o'chirish", "CHECKLIST", ""),
    ("Xayrlashuv e'lonini yuborish", "CHECKLIST", ""),
]

# run → (its ten assignees in order, how many of the first tasks are done, due dates: the last one repeats)
RUN_PLANS = {
    "run-on-1": ([LAYLO, DILDORA, JAMSHID, DAVRON, MALIKA, ME, GULNORA_H, SHERZOD, ZARINA, FERUZA], 1,
                 ["2023-03-24", "2023-01-21", "2023-04-10", "2023-04-10", "2023-04-10", "2023-03-24", "2023-04-10", "2023-04-10",
                  "2023-04-10", "2023-04-10"]),
    "run-on-2": ([ME, DILDORA, ME, GULNORA_T, DILDORA, MOHIRA, GULNORA_H, SHERZOD, SARDOR, SARDOR], 5,
                 ["2023-02-20", "2023-02-22", "2023-02-23", "2023-02-23", "2023-02-24"]),
    "run-on-3": ([GULNORA_H, DILDORA, MOHIRA, DAVRON, JAMSHID, MOHIRA, GULNORA_H, SHERZOD, JAMSHID, JAMSHID], 7,
                 ["2023-02-20", "2023-02-22", "2023-02-23", "2023-02-23", "2023-02-24"]),
    "run-on-4": ([MOHIRA, MOHIRA, ME, GULNORA_T, DILDORA, MOHIRA, GULNORA_H, SHERZOD, DILDORA, DILDORA], 2,
                 ["2023-01-14", "2023-01-15", "2023-01-21", "2023-01-16", "2023-01-20"]),
    "run-on-5": ([GULNORA_H, MOHIRA, ME, DAVRON, MALIKA, MOHIRA, GULNORA_H, SHERZOD, MALIKA, MALIKA], 0,
                 ["2023-03-05", "2023-03-06", "2023-01-10", "2023-03-07", "2023-03-08"]),
    "run-on-6": ([MOHIRA, MOHIRA, MOHIRA, DAVRON, DAVRON, ME, MOHIRA, SHERZOD, DAVRON, DAVRON], 5,
                 ["2021-12-20", "2021-12-22", "2021-12-27", "2021-12-27", "2021-12-28", "2022-01-01"]),
    "run-on-7": ([GULNORA_H, MOHIRA, MOHIRA, DAVRON, OTABEK, MOHIRA, GULNORA_H, SHERZOD, OTABEK, OTABEK], 3, ["2023-04-01", "2023-04-02", "2023-04-03"]),
    "run-pr-1": ([GULNORA_H, GULNORA_H, MOHIRA], 1, ["2023-03-01", "2023-04-09", "2023-05-24"]),
    "run-off-1": ([SHERZOD, SHERZOD, DAVRON, ME, GULNORA_T, MOHIRA, MOHIRA, MOHIRA, DAVRON, GULNORA_H], 5, ["2023-02-23"]),
    "run-off-2": ([GULNORA_H, GULNORA_H, DAVRON, ME, GULNORA_T, MOHIRA, ME, MOHIRA, DAVRON, SHERZOD], 10, ["2023-02-23"]),
    "run-off-3": ([JAVOHIR, JAVOHIR, DAVRON, GULNORA_T, MOHIRA, MOHIRA, MOHIRA, MOHIRA, DAVRON, GULNORA_H], 0, ["2023-05-31"]),
}


def _seed_checklists() -> dict[str, int]:
    shift = _shift()
    templates = {}
    for legacy_id, kind, name, description, created in TEMPLATES:
        templates[legacy_id], _ = ChecklistTemplate.objects.update_or_create(legacy_id=legacy_id, defaults=dict(
            kind=kind, name=name, description=description, created_at=_noon(created) + shift,
            is_default=legacy_id in DEFAULT_TEMPLATES))
    for template, order, name, kind, mode, offset, anchor, description, assignee in TEMPLATE_TASKS:
        ChecklistTemplateTask.objects.update_or_create(legacy_id=f"{template}-t{order}", defaults=dict(
            template=templates[template], order=order, name=name, type=kind, assignee_mode=mode,
            assignee=_employee(assignee) if assignee else None, due_offset_days=offset, due_anchor=anchor, description=description))
    run_tasks = 0
    for legacy_id, kind, who, template, office, key, status in RUNS:
        run, _ = ChecklistRun.objects.update_or_create(legacy_id=legacy_id, defaults=dict(
            kind=kind, employee=_employee(who), template=templates[template], office=office, key_date=_rel(key, shift),
            status=status))
        assignees, done, dates = RUN_PLANS[legacy_id]
        tasks = {"onboarding": ONBOARDING_TASKS, "probation": PROBATION_TASKS}.get(kind, OFFBOARDING_TASKS)
        for index, (name, task_type, description) in enumerate(tasks):
            due = _rel(dates[index] if index < len(dates) else dates[-1], shift)
            completed = index < done
            ChecklistRunTask.objects.update_or_create(legacy_id=f"{legacy_id}-t{index + 1}", defaults=dict(
                run=run, order=index + 1, name=name, type=task_type, assignee_mode="SPECIFIC",
                assignee=_employee(assignees[index % len(assignees)]), due_date=due, description=description,
                completed=completed, completed_at=due if completed else None))
            run_tasks += 1
    return {"checklist_templates": len(TEMPLATES), "checklist_template_tasks": len(TEMPLATE_TASKS),
            "checklist_runs": len(RUNS), "checklist_run_tasks": run_tasks}


@transaction.atomic
def seed() -> dict[str, int]:
    """The module's demo rows, made or brought back to the seed's values; returns how many of each it holds."""
    return {**_seed_documents(), **_seed_news(), **_seed_checklists()}
