"""Seed of the comms module, translated from frontend-hr's notifications.seed.ts, messages.seed.ts and
help-center/data/content.ts (fictional names stay). Idempotent: every row is found again by its legacy id.

    from hrapp.apps.hr.comms.seed import seed; seed()   -> {"notifications": 7, "threads": 8, "messages": 14, "faqs": 8}

Notifications and threads belong to the demo "me" (emp-001, Nilufar Karimova): when a web account is bound to that
profile (`EmployeeProfile.web_user`) the bell shows these 7 items to it.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Optional

from django.utils import timezone

from hrapp.apps.hr.core.models import EmployeeProfile
from hrapp.apps.staff.models import Employee
from .models import ChatMessage, ChatParticipant, ChatThread, Faq, Notification

ME = "emp-001"

PEOPLE = {
    "emp-001": ("Nilufar", "Karimova"), "emp-003": ("Jamshid", "Rahimov"), "emp-007": ("Otabek", "Qodirov"),
    "emp-009": ("Zarina", "Nazarova"), "emp-011": ("Davron", "Sobirov"), "emp-014": ("Madina", "Ergasheva"),
    "emp-017": ("Sevara", "Sobirova"), "emp-021": ("Laylo", "Abdullayeva"), "emp-024": ("Mohira", "Aliyeva"),
}

TRAINING = ("HR boshqaruv paneli bo'yicha yaqinlashib kelayotgan trening mashg'ulotiga qo'shilishni unutmang. "
            "Eng yaxshi amaliyotlarni o'rganing va tizimdan to'liq foydalaning.")

# (legacy id, kind, category, title, body, link, minutes ago | ISO, read)
NOTIFICATIONS = [
    ("ntf-001", "ALERT", "system", "Trening haqida eslatma", TRAINING, "/help", 1, False),
    ("ntf-002", "SYSTEM", "news", "Yangi integratsiya haqida e'lon",
     "HR boshqaruv paneli endi Slack va Google Calendar bilan ishlaydi. Yangiliklarni ish joyingizda olish uchun ularni "
     "Sozlamalar › Integratsiyalar bo'limida ulang.", "/settings/integrations", 180, True),
    ("ntf-003", "PEOPLE", "news", "Foydalanuvchilar fikr-mulohazasi so'rovnomasi",
     "Fikringiz biz uchun muhim! Qisqa so'rovnomada qatnashing va HR boshqaruv panelini hamma uchun yaxshilashga yordam bering.",
     "", "2022-10-01T10:30:00+00:00", True),
    ("ntf-004", "ALERT", "performance", "Samaradorlik bahosi muddati o'tgan",
     "Samaradorlik bahosi muddati 01.10.2022 edi. Iloji boricha tezroq baholash uchun rahbaringiz bilan bog'laning.",
     "", "2022-09-20T08:15:00+00:00", True),
    ("ntf-005", "PEOPLE", "news", "Yangi trening imkoniyati",
     "O'quv tizimiga yangi trening kursi qo'shildi. Kurs bilan tanishish va ro'yxatdan o'tish uchun shu yerni bosing.",
     "", "2022-09-01T14:00:00+00:00", True),
    ("ntf-006", "SYSTEM", "payroll", "Avgust oyi uchun ish haqi tayyor",
     "Avgust oyi ish haqi hisoblandi. Ish haqi varaqalari o'z vaqtida yuborilishi uchun uni 28.08.2022 gacha ko'rib chiqing va tasdiqlang.",
     "/payroll", "2022-08-25T07:45:00+00:00", True),
    ("ntf-007", "PEOPLE", "jobs", "3 ta yangi nomzod",
     "UI/UX dizayner lavozimiga uchta yangi nomzod ariza topshirdi. Ularning profillarini Ishga qabul › Nomzodlar bo'limida ko'ring.",
     "/recruitment/applicants", "2022-08-18T11:20:00+00:00", True),
]

# (legacy id, peer legacy id, unread for me)
THREADS = [
    ("cnv-001", "emp-011", 2), ("cnv-002", "emp-007", 0), ("cnv-003", "emp-014", 0), ("cnv-004", "emp-003", 0),
    ("cnv-005", "emp-024", 0), ("cnv-006", "emp-009", 0), ("cnv-007", "emp-017", 0), ("cnv-008", "emp-021", 1),
]

SURE = "Albatta! Keyingi sprintda nimalar qila olishimizni aytib beraman."
OFFICE_IMAGE = "/img/office-placeholder.svg"      # the frontend's inline SVG; metadata only here

# (legacy id, thread, sender, kind, text, duration, image, reactions, minutes ago | (hour, minute) today, status)
MESSAGES = [
    ("msg-001", "cnv-001", ME, "TEXT", "Salom Davron, ishga kiritish nazorat ro'yxatini yuborib bera olasizmi?", None, None, [], 6, "READ"),
    ("msg-002", "cnv-001", "emp-011", "TEXT", "Albatta, bir daqiqa kuting.", None, None, [], 4, "READ"),
    ("msg-003", "cnv-001", "emp-011", "TEXT", SURE, None, None, [], 2, "DELIVERED"),
    ("msg-010", "cnv-002", ME, "TEXT", "Salom Otabek! Ertangi taqdimot uchun materiallar tayyormi?", None, None, [], (9, 10), "READ"),
    ("msg-011", "cnv-002", "emp-007", "TEXT", "Ha, slaydlar tayyor, faqat yakuniy raqamlarni tekshiryapman.", None, None, [], (9, 35), "READ"),
    ("msg-012", "cnv-002", "emp-007", "VOICE", "", 24, None, ["👏"], (9, 40), "READ"),
    ("msg-013", "cnv-002", ME, "TEXT", "Buni taqdim etishga qanchalik ishonchimiz komil?", None, None, [], (9, 50), "READ"),
    ("msg-014", "cnv-002", ME, "IMAGE", "Jarayonning shu qismiga kim mas'ul ekanini aniqlab bering.", None, OFFICE_IMAGE, ["😍"], (10, 0), "READ"),
    ("msg-020", "cnv-003", ME, "TEXT", SURE, None, None, [], 2, "READ"),
    ("msg-030", "cnv-004", ME, "TEXT", SURE, None, None, [], 2, "READ"),
    ("msg-040", "cnv-005", "emp-024", "TEXT", "Albatta! Choraklik hisobot uchun nimalar tayyorlashimiz mumkinligini aytib beraman.", None, None, [], 2, "READ"),
    ("msg-050", "cnv-006", ME, "TEXT", SURE, None, None, [], 2, "READ"),
    ("msg-060", "cnv-007", ME, "TEXT", SURE, None, None, [], 2, "READ"),
    ("msg-070", "cnv-008", "emp-021", "TEXT", "Siyosatni ko'rib chiqishni payshanbaga ko'chira olamizmi?", None, None, [], 45, "DELIVERED"),
]

FAQS = [
    ("faq-1", "HR boshqaruv platformasi nima?",
     "HR boshqaruv platformasi — bu kadrlar bo'limining kundalik ishlarini avtomatlashtiruvchi dasturiy yechim: ish haqini hisoblash, "
     "xodimlar ma'lumotlarini yuritish, ta'til va davomatni nazorat qilish hamda samaradorlikni baholash bir joyda olib boriladi.", "general"),
    ("faq-2", "HR platformasidan foydalanishning afzalliklari qanday?",
     "Platforma vaqtni tejaydi, xatolarni kamaytiradi va HR jarayonlarining samaradorligini oshiradi. Shuningdek, xodimlar va HR o'rtasidagi "
     "aloqani yaxshilaydi, qonunchilik talablariga rioya qilishni osonlashtiradi va HR ko'rsatkichlari bo'yicha tahlil beradi.", "general"),
    ("faq-3", "Tashkilotim uchun mos HR platformasini qanday tanlayman?",
     "Platforma tanlashda tashkilotingizning ehtiyojlari, byudjeti va maqsadlaridan kelib chiqing. Turli yechimlarni imkoniyatlari, qulayligi, "
     "texnik yordami, xavfsizligi va boshqa tizimlar bilan integratsiyasi bo'yicha solishtiring.", "general"),
    ("faq-4", "HR platformasini joriy qilish qanday kechadi?",
     "Joriy qilish odatda tizimni sozlash, parametrlarni belgilash, ma'lumotlarni ko'chirish va xodimlarni o'qitishdan iborat. O'tish silliq "
     "kechishi uchun platforma yetkazib beruvchisi ishga kiritish bo'yicha yordam va hujjatlar taqdim etadi.", "general"),
    ("faq-5", "Xodimlarni HR kabinetiga qanday taklif qilaman?",
     "Xodimlar → Xodimlarni boshqarish bo'limini oching va «Yangi qo'shish» orqali profil yarating. Hisob holati «Taklif kerak» bo'lgan "
     "xodimlarga hisobni faollashtirish va parol o'rnatish uchun bir martalik havolali xat yuboriladi.", "employees"),
    ("faq-6", "Ish haqi va hisobotlarni eksport qilish mumkinmi?",
     "Ha. Har bir hisobot sahifasida «Ma'lumotlarni yuklab olish» tugmasi bor — u filtrlangan jadvalni CSV fayl sifatida yuklaydi. Ish haqi "
     "ro'yxatida esa tanlangan to'lov davri uchun «Yuklab olish» tugmasi mavjud.", "payroll"),
    ("faq-7", "Ta'til so'rovlarini kim tasdiqlaydi?",
     "So'rovlar xodimning bevosita rahbariga yuboriladi. HR administratorlari Ta'til → Jamoa ta'tillari bo'limidan istalgan so'rovni tasdiqlashi "
     "yoki rad etishi mumkin; har bir ta'til turi bo'yicha siyosat Ta'til → Sozlamalar bo'limida belgilanadi.", "time-off"),
    ("faq-8", "Ma'lumotlarim xavfsizmi?",
     "Barcha ma'lumotlar uzatishda ham, saqlashda ham shifrlanadi, kirish rollar bo'yicha cheklanadi va har bir o'zgarish audit jurnaliga "
     "yoziladi. To'liq ma'lumot uchun Yordam markazidagi Maxfiylik siyosatini o'qing.", "security"),
]


def employee(legacy_id: str, first: str = "Test", last: str = "Xodim") -> EmployeeProfile:
    """An employee by legacy id (CONTRACTS.md §7); made when the core seed has not run yet."""
    profile = EmployeeProfile.objects.filter(legacy_id=legacy_id).first()
    if profile:
        return profile
    row = Employee.objects.create(full_name=f"{first} {last}", position="", status="active")
    return EmployeeProfile.objects.create(legacy_id=legacy_id, employee=row, first_name=first, last_name=last)


def _when(spec, now):
    if isinstance(spec, tuple):
        return now.replace(hour=spec[0], minute=spec[1], second=0, microsecond=0)
    if isinstance(spec, str):
        from datetime import datetime
        return datetime.fromisoformat(spec)
    return now - timedelta(minutes=spec)


def seed() -> dict[str, int]:
    now = timezone.localtime()
    people = {key: employee(key, *name) for key, name in PEOPLE.items()}
    me = people[ME]
    counts = {"notifications": 0, "threads": 0, "messages": 0, "faqs": 0}

    for legacy, kind, category, title, body, link, when, read in NOTIFICATIONS:
        at = _when(when, now)
        row, _ = Notification.objects.update_or_create(legacy_id=legacy, defaults=dict(
            recipient_employee=me, recipient_user_id=me.web_user_id, kind=kind, category=category, title=title,
            body=body, link=link, read_at=at if read else None))
        Notification.objects.filter(id=row.id).update(created_at=at)
        counts["notifications"] += 1

    threads: dict[str, ChatThread] = {}
    for legacy, peer_key, unread in THREADS:
        peer = people[peer_key]
        key = f"{min(me.id, peer.id)}:{max(me.id, peer.id)}"
        thread, _ = ChatThread.objects.update_or_create(legacy_id=legacy, defaults=dict(kind="DIRECT", direct_key=key))
        ChatParticipant.objects.update_or_create(thread=thread, employee=me, defaults=dict(unread_count=unread))
        ChatParticipant.objects.update_or_create(thread=thread, employee=peer, defaults=dict(unread_count=0))
        threads[legacy] = thread
        counts["threads"] += 1

    for legacy, thread_key, sender, kind, text, duration, image, reactions, when, status in MESSAGES:
        thread = threads[thread_key]
        sent = _when(when, now)
        reactor = me if sender != ME else next(p for p in thread.participants.all() if p.employee_id != me.id).employee
        ChatMessage.objects.update_or_create(legacy_id=legacy, defaults=dict(
            thread=thread, sender=people[sender], kind=kind, text=text, duration_sec=duration,
            attachments=[{"kind": "image", "url": image}] if image else [],
            reactions=[{"emoji": e, "employee_id": reactor.id} for e in reactions], status=status, sent_at=sent))
        counts["messages"] += 1
    for thread in threads.values():
        last = thread.messages.order_by("-sent_at").first()
        ChatThread.objects.filter(id=thread.id).update(last_message_at=last.sent_at if last else None)

    for order, (legacy, question, answer, category) in enumerate(FAQS, start=1):
        Faq.objects.update_or_create(legacy_id=legacy, defaults=dict(question=question, answer=answer, category=category,
                                                                      sort_order=order, published=True))
        counts["faqs"] += 1
    return counts
