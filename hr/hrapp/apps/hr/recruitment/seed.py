"""Demo data for recruitment, translated from frontend-hr/src/features/recruitment/data/seed.ts (every name is
fictional). `seed()` can run any number of times: every row is found by its `legacy_id` (the id the mock UI used).

    from hrapp.apps.hr.recruitment.seed import seed; seed()   →  {"stages": 7, "jobs": 4, …}
"""

from __future__ import annotations

import re
from datetime import date, timedelta

from django.db import transaction
from django.utils import timezone

from hrapp.apps.hr.core.models import EmployeeProfile
from hrapp.apps.staff.models import Employee

from . import services
from .models import (Candidate, CandidateActivity, CandidateComment, CandidateEvaluation, CandidateFile, CandidateTag,
                     EmailTemplate, Job, RecruitmentStage, RecruitmentTag, StageKind)

CUSTOM_STAGES = [("st-screening", "Saralash", "screening"), ("st-interview-1", "1-suhbat", "interview"),
                 ("st-interview-2", "2-suhbat", "interview")]   # (legacy, name, role: what the stage does by itself)
ALL_STAGES = ["st-applied", "st-screening", "st-interview-1", "st-interview-2", "st-offered", "st-hired", "st-rejected"]

# the employees the seed names (frontend-hr/src/data/people.ts); made here only when the core seed has not made them
PEOPLE = {"emp-004": ("Gulnora", "Tursunova"), "emp-005": ("Feruza", "Ahmedova"), "emp-010": ("Farhod", "Qodirov"),
          "emp-012": ("Shahnoza", "Mirzayeva"), "emp-013": ("Gulnora", "Hamidova"), "emp-020": ("Akmal", "Hamidov")}

DESCRIPTION_3D = ("<p>3D dizayner mahsulot va marketing jamoalari uchun uch o'lchamli modellar, muhitlar va animatsiyalar "
                  "yaratadi.</p><p>Siz mahsulot dizaynerlari, dasturchilar va brend jamoasi bilan hamkorlik qilasiz hamda "
                  "ishlaringizni manfaatdor tomonlarga taqdim etasiz.</p>")
DESCRIPTION_UIUX = ("<p>UI/UX dizayner kompaniya mahsulotlarining foydalanuvchi tajribasi va interfeysini loyihalaydi va "
                    "rivojlantiradi.</p><p>Asosiy vazifalar: foydalanuvchi tadqiqotlari va testlar o'tkazish, vayrfreym va "
                    "prototiplar yaratish, dizayn tizimini rivojlantirish hamda turli jamoalar bilan hamkorlik qilish.</p>")
DESCRIPTION_ANDROID = ("<p>Katta Android dasturchi bizning nativ Android ilovalarimizni ishlab chiqadi va qo'llab-quvvatlaydi, "
                       "yosh muhandislarga ustozlik qiladi va mobil kod bazasining texnik sifati uchun javob beradi.</p><p>Siz "
                       "agile jamoada mahsulot, dizayn va backend muhandislari bilan yaqindan ishlaysiz.</p>")

# id, title, department, office, employment type, quantity, closing date, description, status, hiring team
JOBS = [
    ("job-3d-designer", "3D dizayner", "Dizayn", "Bosh ofis", "FULLTIME", 2, "2023-04-30", DESCRIPTION_3D, "ACTIVE", ["emp-020", "emp-004"]),
    ("job-uiux-designer", "UI/UX dizayner", "Dizayn", "Bosh ofis", "FULLTIME", 3, "2023-05-15", DESCRIPTION_UIUX, "ACTIVE", ["emp-020", "emp-005"]),
    ("job-android-closed", "Katta Android dasturchi", "IT", "Samarqand filiali", "FULLTIME", 1, "2023-02-28", DESCRIPTION_ANDROID, "CLOSED", ["emp-012", "emp-010"]),
    ("job-android-unactive", "Katta Android dasturchi", "IT", "Samarqand filiali", "CONTRACTOR", 1, None, DESCRIPTION_ANDROID, "UNACTIVE", ["emp-012"]),
]

TAGS = [("tag-design", "Dizayn", "TAG"), ("tag-engineer", "Muhandislik", "TAG"), ("tag-finance", "Moliya", "TAG"),
        ("tag-product", "Mahsulot", "TAG"), ("src-manual", "Qo'lda qo'shilgan", "SOURCE"),
        ("src-cv", "Yuklangan rezyume", "SOURCE"), ("src-linkedin", "LinkedIn", "SOURCE"),
        ("src-portal", "Ish portali", "SOURCE"), ("src-referral", "Tavsiya", "SOURCE")]

TINTS = ["green", "blue", "violet", "orange", "teal", "yellow"]
D = ["tag-design"]


def _c(cid, first, last, email, stage, *, phone="+998900000100", cv=True, created="2023-03-01", tags=(), source="src-portal") -> dict:
    return {"id": cid, "first": first, "last": last, "email": email, "stage": stage, "phone": phone, "cv": cv,
            "created": created, "tags": list(tags), "source": source}


THREE_D_TABLE = [
    _c("cand-nilufar", "Nilufar", "Karimova", "nilufar.karimova@example.uz", "st-applied", phone="+998900000101", tags=D, source="src-linkedin"),
    _c("cand-malika", "Malika", "Yusupova", "malika.yusupova@example.uz", "st-screening", cv=False, tags=D),
    _c("cand-jamshid", "Jamshid", "Rahimov", "jamshid.rahimov@example.uz", "st-interview-1", tags=D, source="src-referral"),
    _c("cand-gulnora", "Gulnora", "Tursunova", "gulnora.tursunova@example.uz", "st-interview-2", cv=False, tags=D),
    _c("cand-feruza", "Feruza", "Ahmedova", "feruza.ahmedova@example.uz", "st-hired", cv=False, tags=D, source="src-manual"),
    _c("cand-sherzod", "Sherzod", "Qodirov", "sherzod.qodirov@example.uz", "st-hired", tags=D),
    _c("cand-otabek", "Otabek", "Qodirov", "otabek.qodirov@example.uz", "st-rejected", tags=D, source="src-cv"),
    _c("cand-kamola", "Kamola", "Ergasheva", "kamola.ergasheva@example.uz", "st-screening", tags=D),
]
THREE_D_BOARD = [
    _c("cand-laylo", "Laylo", "Abdullayeva", "laylo.a@example.uz", "st-applied", created="2023-02-28", tags=D),
    _c("cand-sardor", "Sardor", "Fozilov", "sardor.f@example.uz", "st-applied", created="2023-02-28", tags=D, source="src-manual"),
    _c("cand-akmal", "Akmal", "Hamidov", "akmal.h@example.uz", "st-screening", created="2023-02-27", tags=D),
    _c("cand-farhod", "Farhod", "Gofurov", "farhod.g@example.uz", "st-screening", created="2023-02-27", tags=D, source="src-cv"),
    _c("cand-sherzod-k", "Sherzod", "Kamolov", "sherzod.k@example.uz", "st-screening", created="2023-02-26", cv=False, tags=D),
    _c("cand-lola", "Lola", "Valiyeva", "lola.v@example.uz", "st-interview-1", created="2023-02-25", tags=D, source="src-referral"),
    _c("cand-munisa", "Munisa", "Vohidova", "munisa.v@example.uz", "st-interview-2", created="2023-02-24", tags=D),
    _c("cand-shahnoza", "Shahnoza", "Sobirova", "shahnoza.s@example.uz", "st-interview-2", created="2023-02-24", cv=False, tags=D, source="src-linkedin"),
]
UIUX = [
    _c("cand-ux-1", "Zarina", "Nazarova", "zarina.nazarova@example.uz", "st-applied", created="2023-03-04", tags=D),
    _c("cand-ux-2", "Davron", "Islomov", "davron.islomov@example.uz", "st-applied", created="2023-03-04", cv=False, tags=D),
    _c("cand-ux-3", "Madina", "Salimova", "madina.salimova@example.uz", "st-screening", created="2023-03-03", tags=D, source="src-cv"),
    _c("cand-ux-4", "Rustam", "Mirzayev", "rustam.mirzayev@example.uz", "st-screening", created="2023-03-03", tags=D),
    _c("cand-ux-5", "Sevara", "Dadaxonova", "sevara.dadaxonova@example.uz", "st-interview-1", created="2023-03-02", source="src-referral"),
    _c("cand-ux-6", "Javohir", "Botirov", "javohir.botirov@example.uz", "st-interview-1", created="2023-03-02", cv=False),
    _c("cand-ux-7", "Anvar", "Qosimov", "anvar.qosimov@example.uz", "st-interview-2", created="2023-03-01", source="src-linkedin"),
    _c("cand-ux-8", "Zuhra", "Davletova", "zuhra.davletova@example.uz", "st-offered", created="2023-02-20", source="src-manual"),
    _c("cand-ux-9", "Komil", "Ergashev", "komil.e@example.uz", "st-rejected", created="2023-02-18"),
    _c("cand-ux-10", "Tahmina", "Saidova", "tahmina.saidova@example.uz", "st-rejected", created="2023-02-15", cv=False),
]

FIRST_NAMES = ["Abror", "Barno", "Dilshod", "Diyora", "Elbek", "Fotima", "G'ayrat", "Hilola", "Ibrohim", "Jasmina",
               "Kamron", "Lobar", "Mansur", "Nargiza", "Odil", "Parizod", "Qahramon", "Ra'no", "Sanjar", "Tohir",
               "Umida", "Vohid", "Xurshida", "Yoqub", "Zebo", "Bahodir", "Charos", "Dilmurod", "Elnora", "Shoira"]
LAST_NAMES = ["Abdullayev", "Bakirov", "Valiyev", "Hasanov", "Karimov", "Saidov", "Nurmatov", "Rahimova", "Sultonov", "Latipova",
              "Haydarov", "G'aniyev", "Aminova", "Fayzullayev", "Po'latova", "Sodiqov", "Husanov", "Mahmudov", "Yo'ldoshev", "Hamroyeva",
              "Shukurov", "To'rayev", "Pardayev", "Sharipova", "Raxmonov", "Olimova", "Bobojonov", "Faxriddinov", "Mamatov", "Pirmatova"]
GENERATED_STAGES = ["st-applied", "st-applied", "st-applied", "st-screening", "st-screening",
                    "st-interview-1", "st-interview-2", "st-rejected", "st-rejected", "st-rejected"]
SOURCES = ["src-portal", "src-linkedin", "src-cv", "src-manual", "src-referral"]


def _generated(prefix: str, count: int, offset: int, final_stage: str = "") -> list[tuple[dict, int]]:
    """The two long Android lists, as the mock made them (reference counts: Engineer 10, Finance 5)."""
    out = []
    for i in range(count):
        n = i + offset
        first = FIRST_NAMES[n % len(FIRST_NAMES)]
        last = LAST_NAMES[(n + n // len(FIRST_NAMES)) % len(LAST_NAMES)]
        stage = final_stage if i == 0 and final_stage else GENERATED_STAGES[n % len(GENERATED_STAGES)]
        tags = ["tag-engineer"] if offset == 0 and i < 10 else ["tag-finance"] if offset == 0 and i < 15 else []
        out.append((_c(f"{prefix}-{i + 1}", first, last, re.sub(r"[^a-z.]", "", f"{first}.{last}".lower()) + "@example.uz", stage,
                       phone="+99890" + str(1000000 + n * 7919)[:7], cv=n % 4 != 3,
                       created=f"2023-{'01' if n % 3 == 0 else '02'}-{1 + n % 27:02d}", tags=tags,
                       source=SOURCES[n % len(SOURCES)]), n))
    return out


def _candidates() -> list[tuple[str, dict, int]]:
    """(job, candidate, index for the avatar tint), in the mock's order."""
    rows = [("job-3d-designer", c, i) for i, c in enumerate(THREE_D_TABLE)]
    rows += [("job-3d-designer", c, i + 8) for i, c in enumerate(THREE_D_BOARD)]
    rows += [("job-uiux-designer", c, i + 2) for i, c in enumerate(UIUX)]
    rows += [("job-android-closed", c, n) for c, n in _generated("cand-and-c", 115, 0, "st-hired")]
    rows += [("job-android-unactive", c, n) for c, n in _generated("cand-and-u", 115, 300)]
    return rows


COVER_LETTERS = {"cand-nilufar": "3D mahsulot vizualizatsiyasi bo'yicha besh yillik tajribam bor va bu mahoratni Namuna Savdo "
                                 "jamoasiga olib kelishni istayman."}
# candidate, reviewer, rating, note
EVALUATIONS = [("cand-nilufar", "emp-020", "YES", "<p>Juda iqtidorlisiz, ishlaringiz menga yoqdi!</p>"),
               ("cand-akmal", "emp-020", "EXCELLENT", "")]
# id, candidate, author, body, minutes ago
COMMENTS = [
    ("cm-1", "cand-nilufar", "emp-020", "Portfolio kuchli, ayniqsa mahsulot renderlari. Tez harakat qilaylik.", 40),
    ("cm-2", "cand-nilufar", "emp-004", "Roziman. Payshanba kuni birinchi suhbatni men o'tkazishim mumkin.", 12),
    ("cm-3", "cand-akmal", "emp-020", "Shoureldagi motion ishlari zo'r.", 90),
    ("cm-4", "cand-akmal", "emp-005", "Iyun oyidan ish boshlay olishini aniqlashtiring.", 60),
    ("cm-5", "cand-akmal", "emp-004", "Saralash qo'ng'irog'i rejalashtirildi.", 30),
]
# id, candidate, actor, kind, from stage, to stage, reason, detail, minutes ago
ACTIVITIES = [
    ("act-1", "cand-nilufar", "emp-010", "STAGE_MOVED", "st-rejected", "st-applied", "", "", 1),
    ("act-2", "cand-nilufar", "emp-013", "STAGE_MOVED", "st-applied", "st-rejected", "Spam", "", 5),
    ("act-3", "cand-nilufar", "emp-010", "CREATED", None, None, "", "Nomzod LinkedIn orqali ariza berdi", 60 * 24 * 3),
    ("act-4", "cand-malika", "emp-020", "STAGE_MOVED", "st-applied", "st-screening", "", "", 50),
    ("act-5", "cand-jamshid", "emp-004", "STAGE_MOVED", "st-screening", "st-interview-1", "", "", 120),
    ("act-6", "cand-akmal", "emp-020", "EVALUATED", None, None, "", "EXCELLENT", 80),
]

SIGN = "<p>Hurmat bilan,</p><p>{{company_name}}</p>"
# id, system key, name, subject, stage, body, last modified
TEMPLATES = [
    ("tpl-offer", "offer", "Taklif", "{{company_name}} kompaniyasidan ish taklifi", "st-offered",
     "<p>Hurmatli {{candidate_first_name}},</p>"
     "<p>{{company_name}} sizni {{job_title}} lavozimiga taklif qilishdan mamnun.</p>"
     "<p>Siz eng kuchli nomzod bo'ldingiz. Bizni ayniqsa [nomzodni tanlashga sabab bo'lgan jihatlar] qoyil qoldirdi.</p>"
     "<p>{{company_name}} sizga {{job_title}} lavozimida [to'liq stavka, yarim stavka va h.k.] asosida, [bevosita rahbar] "
     "rahbarligida, [taxminiy boshlanish sanasi]dan boshlab [ish joyi]da ishlashni taklif qiladi.</p>" + SIGN, "2022-07-13"),
    ("tpl-auto-confirmation", "auto_confirmation", "Avtomatik tasdiq", "{{company_name}} kompaniyasiga arizangiz uchun rahmat",
     "st-applied",
     "<p><strong>Salom, {{candidate_first_name}}!</strong></p>"
     "<p>{{company_name}} kompaniyasidagi {{job_title}} lavozimiga ariza berganingiz uchun katta rahmat.</p>"
     "<p>Arizangiz qabul qilindi. Tanlov jamoamiz hozir barcha arizalarni ko'rib chiqmoqda. Agar siz talabga mos nomzodlar "
     "qatoriga kirsangiz, tez orada keyingi bosqich haqida xat olasiz.</p>"
     "<p>Kompaniyamizda ishlashga qiziqish bildirganingiz uchun yana bir bor rahmat.</p>" + SIGN, "2023-04-01"),
    ("tpl-rejection", "rejection", "Rad javobi", "{{company_name}} — {{job_title}} lavozimi bo'yicha javob", "st-rejected",
     "<p>Hurmatli {{candidate_first_name}},</p>"
     "<p>{{company_name}} kompaniyasidagi {{job_title}} lavozimiga ariza berganingiz va tanlov jarayonida qatnashganingiz "
     "uchun rahmat.</p>"
     "<p>Sinchiklab ko'rib chiqqach, tajribasi hozirgi ehtiyojlarimizga ko'proq mos keladigan boshqa nomzodlar bilan davom "
     "etishga qaror qildik.</p>"
     "<p>Profilingizni bazamizda saqlab qolamiz va kelgusi vakansiyalarga ariza berishingizni kutamiz.</p>" + SIGN, "2023-01-10"),
]


def _employee(legacy_id: str) -> EmployeeProfile:
    """CONTRACTS.md §7: the employee with this seed id, made (with its staff-list row) only when it is not there yet."""
    profile = EmployeeProfile.objects.filter(legacy_id=legacy_id).first()
    if profile:
        return profile
    first, last = PEOPLE[legacy_id]
    row = Employee.objects.create(full_name=f"{first} {last}", position="", status="active")
    return EmployeeProfile.objects.create(legacy_id=legacy_id, employee=row, first_name=first, last_name=last)


def _stages() -> dict[str, RecruitmentStage]:
    """The seven stages in the mock's order; a stage the company added itself stays, before Offered."""
    aliases = {StageKind.APPLIED: "st-applied", StageKind.OFFERED: "st-offered", StageKind.HIRED: "st-hired",
               StageKind.REJECTED: "st-rejected"}
    system = {}
    for stage in services.ensure_system_stages():
        if stage.legacy_id != aliases[stage.kind]:
            stage.legacy_id = aliases[stage.kind]
            stage.save(update_fields=["legacy_id"])
        system[stage.kind] = stage
    custom = [RecruitmentStage.objects.update_or_create(legacy_id=legacy, defaults={"name": name, "kind": StageKind.CUSTOM,
                                                                                    "role": role})[0]
              for legacy, name, role in CUSTOM_STAGES]
    others = list(RecruitmentStage.objects.filter(kind=StageKind.CUSTOM).exclude(id__in=[s.id for s in custom])
                  .order_by("sort_order", "id"))
    ordered = [system[StageKind.APPLIED], *custom, *others, system[StageKind.OFFERED], system[StageKind.HIRED],
               system[StageKind.REJECTED]]
    for index, stage in enumerate(ordered):
        if stage.sort_order != index:
            stage.sort_order = index
            stage.save(update_fields=["sort_order"])
    return {s.legacy_id: s for s in ordered if s.legacy_id}


@transaction.atomic
def seed() -> dict[str, int]:
    moment = timezone.now()
    stages = _stages()
    people = {legacy: _employee(legacy) for legacy in PEOPLE}
    tags = {legacy: RecruitmentTag.objects.update_or_create(legacy_id=legacy, defaults={"name": name, "kind": kind})[0]
            for legacy, name, kind in TAGS}

    jobs = {}
    for legacy, title, department, office, kind, quantity, closing, description, status, team in JOBS:
        job, made = Job.objects.update_or_create(legacy_id=legacy, defaults={
            "title": title, "department": department, "office": office, "employment_type": kind, "quantity": quantity,
            "closing_date": date.fromisoformat(closing) if closing else None, "description": description, "status": status})
        if made:
            Job.objects.filter(id=job.id).update(created_at=moment - timedelta(minutes=3))
        services._set_team(job, [people[m].id for m in team])
        services._set_stages(job, [stages[s].id for s in ALL_STAGES])
        jobs[legacy] = job

    candidates = {}
    for job_legacy, row, index in _candidates():
        cand, _ = Candidate.objects.update_or_create(legacy_id=row["id"], defaults={
            "job": jobs[job_legacy], "stage": stages[row["stage"]], "first_name": row["first"], "last_name": row["last"],
            "email": row["email"], "phone": row["phone"], "cover_letter": COVER_LETTERS.get(row["id"], ""),
            "source": tags[row["source"]], "avatar_tint": TINTS[index % len(TINTS)],
            "applied_at": date.fromisoformat(row["created"])})
        if row["cv"]:
            CandidateFile.objects.update_or_create(candidate=cand, kind="CV", defaults={"name": "Rezyume.pdf"})
        else:
            cand.files.filter(kind="CV").delete()
        wanted = {tags[t].id for t in row["tags"]}
        cand.tag_links.exclude(tag_id__in=wanted).delete()
        for tag_id in wanted:
            CandidateTag.objects.get_or_create(candidate=cand, tag_id=tag_id)
        candidates[row["id"]] = cand

    for cand, reviewer, rating, note in EVALUATIONS:
        CandidateEvaluation.objects.update_or_create(candidate=candidates[cand], reviewer=people[reviewer],
                                                     defaults={"rating": rating, "note": note, "at": moment})
    for legacy, cand, author, body, minutes in COMMENTS:
        CandidateComment.objects.update_or_create(legacy_id=legacy, defaults={
            "candidate": candidates[cand], "author": people[author], "body": body, "at": moment - timedelta(minutes=minutes)})
    for legacy, cand, actor, kind, source, target, reason, detail, minutes in ACTIVITIES:
        CandidateActivity.objects.update_or_create(legacy_id=legacy, defaults={
            "candidate": candidates[cand], "job": candidates[cand].job, "actor": people[actor], "kind": kind,
            "from_stage": stages.get(source), "to_stage": stages.get(target), "reason": reason, "detail": detail,
            "at": moment - timedelta(minutes=minutes)})
    for legacy, key, name, subject, stage, body, modified in TEMPLATES:
        EmailTemplate.objects.update_or_create(legacy_id=legacy, defaults={
            "system_key": key, "name": name, "subject": subject, "stage": stages[stage], "body": body, "locked": True,
            "last_modified": date.fromisoformat(modified)})

    return {"stages": len(stages), "jobs": len(jobs), "tags": len(tags), "candidates": len(candidates),
            "evaluations": len(EVALUATIONS), "comments": len(COMMENTS), "activities": len(ACTIVITIES),
            "templates": len(TEMPLATES)}
