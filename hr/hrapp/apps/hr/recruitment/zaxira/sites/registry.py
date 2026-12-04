"""Every resume source the reserve knows, with the facts behind each decision (docs/hr-rezerv.md, checked 04.12.2026):
whether the site has an official API, what its robots.txt says about the resume pages, what its terms say about
automated collection, and whether the resumes are seen without a login. A source is built only when one of these holds:

    api     an official API → through it;
    pages   no API, the resumes are public, robots.txt does not disallow the paths needed and the terms do not forbid
            reading them → public pages, slowly (a random pause, a cap a day, the working hours), no login, never
            around a captcha or a refusal.

Otherwise it is listed in NOT_ALLOWED with why and the lawful way (a partner API, an agreement with the site, HR's own
«Zaxiraga qoʻshish» of a resume they opened).
"""

from __future__ import annotations

from typing import Any, Callable, Dict, List, Optional

from .base import Adapter
from .hh import HhAdapter
from .olx import OlxAdapter
from .uzjobs import UzjobsAdapter

# what each source is, for the page (uz / ru) and for the code (`allowed`: may be switched on)
CATALOG: List[Dict[str, Any]] = [
    {"key": "hh", "title": "hh.uz", "how": "api", "allowed": True, "hardCap": HhAdapter.hard_cap,
     "defaultLimit": HhAdapter.per_day,
     "about": {"uz": "Rasmiy API (api.hh.ru). Rezyume bazasini qidirish — ish beruvchining pullik ruxsati bilan; "
                     "ruxsat boʻlmasa hech narsa olinmaydi. Kontaktlar ochilmaydi.",
               "ru": "Официальный API (api.hh.ru). Поиск по базе резюме — по платному доступу работодателя; без него "
                     "ничего не берётся. Контакты не открываются."}},
    {"key": "uzjobs", "title": "uzjobs.uz", "how": "pages", "allowed": True, "hardCap": UzjobsAdapter.hard_cap,
     "defaultLimit": UzjobsAdapter.per_day,
     "about": {"uz": "API yoʻq. Ochiq rezyumelar roʻyxati va rezyume sahifalari — kirishsiz, sekin (5–15 soniya pauza), "
                     "faqat ish vaqtida. robots.txt va shartlar taqiqlamaydi. Telefon faqat rezyumeda ochiq yozilgan boʻlsa.",
               "ru": "API нет. Открытый список резюме и страницы резюме — без входа, медленно (пауза 5–15 с), только в "
                     "рабочее время. robots.txt и правила не запрещают. Телефон — только если открыт в резюме."}},
    {"key": "olx", "title": "olx.uz", "how": "pages", "allowed": True, "hardCap": OlxAdapter.hard_cap,
     "defaultLimit": OlxAdapter.per_day, "warn": True,
     "about": {"uz": "Rezyume boʻlimi va API yoʻq: «Rabota»dagi «ish qidiryapman» eʼlonlari, qidiruvning birinchi "
                     "sahifasi (robots.txt ruxsat beradi). OLX qoidalari (2.3) maʼlumotlarni yigʻishni taqiqlaydi — "
                     "egasining qarori bilan yoqiladi. Telefon ochilmaydi.",
               "ru": "Раздела резюме и API нет: объявления «ищу работу» в «Работе», первая страница поиска (robots.txt "
                     "разрешает). Правила OLX (2.3) запрещают агрегацию данных — включается решением владельца. "
                     "Телефон не открывается."}},
    {"key": "telegram", "title": "Telegram", "how": "api", "allowed": True, "hardCap": 0, "defaultLimit": None,
     "about": {"uz": "Siz roʻyxatga yozgan ochiq kanallar (rezyume, «ish qidiryapman») — rekruter akkaunti orqali, "
                     "faqat oʻqish; hech kimga yozmaydi, guruhga qoʻshilmaydi.",
               "ru": "Открытые каналы из вашего списка (резюме, «ищу работу») — через аккаунт рекрутера, только "
                     "чтение; никому не пишет, в группы не вступает."}},
    {"key": "manual", "title": "HR", "how": "manual", "allowed": True, "hardCap": 0, "defaultLimit": None, "always": True,
     "about": {"uz": "«Zaxiraga qoʻshish»: istalgan saytda ochgan rezyumeni havola va matni bilan oʻzingiz qoʻshasiz.",
               "ru": "«Добавить в резерв»: резюме, открытое вами на любом сайте, — ссылкой и текстом."}},
]

# looked at and not read — why, and the lawful way (docs/hr-rezerv.md has the facts)
NOT_ALLOWED: List[Dict[str, Any]] = [
    {"key": "hh-pages", "title": "hh.uz (sahifalar)",
     "why": {"uz": "Shartlar 8.8 skript va robotlar bilan maʼlumot yigʻishni taqiqlaydi; robots.txt rezyume qidiruvini yopadi.",
             "ru": "Оферта 8.8 запрещает сбор данных скриптами; robots.txt закрывает поиск резюме."},
     "way": {"uz": "hh.uz ish beruvchi akkaunti va rezyume bazasiga pullik ruxsat — keyin «hh.uz» manbasi API orqali ishlaydi.",
             "ru": "Аккаунт работодателя hh.uz и платный доступ к базе резюме — тогда источник «hh.uz» работает через API."}},
    {"key": "ishbor", "title": "ishbor.uz",
     "why": {"uz": "Ochiq rezyume yoʻq: rezyume faqat nomzod oʻzi ariza berganda koʻrinadi.",
             "ru": "Открытых резюме нет: резюме видно, только когда кандидат сам откликается."},
     "way": {"uz": "Vakansiyani ishbor.uz'ga joylang — arizalar keladi; yoki ular bilan hamkorlik.",
             "ru": "Разместить вакансию на ishbor.uz — придут отклики; или партнёрство с ними."}},
    {"key": "ish-uz", "title": "ish.uz",
     "why": {"uz": "Rezyumelar kirish ortida, robots.txt /seeker/ ni yopadi.",
             "ru": "Резюме за входом, robots.txt закрывает /seeker/."},
     "way": {"uz": "Ish beruvchi sifatida roʻyxatdan oʻtib, bazaga rasmiy ruxsat olish.",
             "ru": "Зарегистрироваться работодателем и получить официальный доступ к базе."}},
    {"key": "mehnat", "title": "my.mehnat.uz",
     "why": {"uz": "Rezyumelar OneID orqali kirishda, robots.txt hammasini yopadi; ochiq API topilmadi.",
             "ru": "Резюме за входом OneID, robots.txt закрывает всё; открытого API не найдено."},
     "way": {"uz": "Mehnat vazirligi / UZINFOCOMga rasmiy soʻrov.",
             "ru": "Официальный запрос в Минтруда / UZINFOCOM."}},
    {"key": "resume-uz", "title": "resume.uz",
     "why": {"uz": "Ochiq JSON toʻliq kontaktlarni (telefon, e-mail, tugʻilgan kun) beradi — bu sizib chiqishga oʻxshaydi; "
                   "shartlar sahifasi yoʻq. Bunday maʼlumotni olmaymiz.",
             "ru": "Открытый JSON отдаёт полные контакты (телефон, e-mail, дата рождения) — похоже на утечку; страницы "
                   "условий нет. Такие данные не берём."},
     "way": {"uz": "Sayt bilan bogʻlanish va kelishuv; ularga sizib chiqish haqida xabar berish.",
             "ru": "Связаться с сайтом и договориться; сообщить им об утечке."}},
    {"key": "layboard", "title": "layboard.com",
     "why": {"uz": "Ruxsat bor, lekin bu chet elda ish qidirayotganlar (shahar yoʻq, maosh dollarda, kontaktlar pullik) — "
                   "bu yerdagi vakansiyalarga deyarli mos kelmaydi; adapter qurilmadi.",
             "ru": "Можно, но это ищущие работу за границей (без города, зарплата в долларах, контакты платные) — "
                   "местным вакансиям почти не подходит; адаптер не строился."},
     "way": {"uz": "Kerak boʻlsa — bir soatlik ish (roʻyxat sahifasi ochiq, robots.txt ruxsat beradi).",
             "ru": "Если нужно — час работы (список открыт, robots.txt разрешает)."}},
]


def _site_adapters() -> List[Adapter]:
    return [UzjobsAdapter(), OlxAdapter()]


def adapters(resume_search: Optional[Callable[..., Dict[str, Any]]] = None) -> List[Adapter]:
    """The sources the collection runs (Telegram is the account thread's: telegram.py; «manual» is HR's page)."""
    return [HhAdapter(resume_search), *_site_adapters()]


def info(key: str) -> Optional[Dict[str, Any]]:
    return next((dict(i) for i in CATALOG if i["key"] == key), None)


def catalog() -> List[Dict[str, Any]]:
    return [dict(i) for i in CATALOG]


def not_allowed() -> List[Dict[str, Any]]:
    return [dict(i) for i in NOT_ALLOWED]


def allowed(key: str) -> bool:
    found = info(key)
    return bool(found and found["allowed"])


TITLES = {"hh": "hh.uz", "olx": "olx.uz", "uzjobs": "uzjobs.uz", "telegram": "Telegram", "manual": "HR"}


def title(key: str) -> str:
    found = info(key)
    return found["title"] if found else TITLES.get(key, key)
