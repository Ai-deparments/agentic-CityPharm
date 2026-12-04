"""A resume's free text → the fields the reserve keeps, by rules (no model): HR's «Zaxiraga qoʻshish» (a resume HR
opened on any site, pasted or sent by the bookmark) and a public Telegram channel's «ish qidiryapman» post.

Read: the work wanted («Lavozim:», «Должность:», «Ищу работу продавцом», «#rezyume Sotuvchi», else the first line
that names a kind of work), the name («Ism:», «F.I.Sh:», «Имя:»), the city / district («Shahar:», «Manzil:», «Город:»,
else a known city named anywhere), the experience («Tajriba: 3 yil», «Опыт 2 года»), the pay asked («Maosh:»,
«Зарплата:»), the skills («Koʻnikmalar:», «Навыки:»), a phone and a @username written openly.
Never kept: an age, a birth date, a passport, a family line, a photo (privacy.without_protected_facts drops those
clauses before anything is read).
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

from ..yollash.privacy import clean, without_protected_facts
from .sites.base import Resume, money, months_of, open_phone

A = r"['ʻʼ‘’`]?"
LABELS = {
    "title": rf"(?:lavozim|kasb|mutaxassislik|yo{A}nalish|ish\s+turi|должность|позиция|профессия|специальность|желаемая\s+должность|vakansiya|position)",
    "name": r"(?:ism(?:i)?|f\.?\s*i\.?\s*sh\.?|ism\s+familiya|familiya\s+ism|имя|ф\.?\s*и\.?\s*о\.?|name)",
    "city": rf"(?:shahar|manzil|hudud|viloyat|yashash\s+joyi|город|адрес|район|регион|место\s+жительства|city|location)",
    "exp": rf"(?:tajriba(?:si)?|ish\s+staji|staj|опыт(?:\s+работы)?|стаж|experience)",
    "pay": rf"(?:maosh|oylik|ish\s+haqi|kutilayotgan\s+maosh|зарплата|з/?п|оклад|желаемая\s+зарплата|salary)",
    "skills": rf"(?:ko{A}nikma(?:lar)?|bilim(?:lar)?|malaka|навыки|умения|skills)",
}
LINE = re.compile(r"^\s*[-•*▪️✅🔹🔸📌👤📍💼💰📞🧑‍💼]*\s*(?P<label>[^:\n]{2,40})\s*[:：-]\s*(?P<value>.+?)\s*$", re.M)
SEEKING = re.compile(r"(?i)(?:ищу\s+работу|ish\s+qidir(?:yapman|aman)|ish\s+izlayapman|#rezyume|#резюме|#ishqidiraman)"
                     r"\s*[:,\-–]?\s*(?:в\s+качестве\s+|на\s+должность\s+|kasbim\s+)?(?P<role>[^\n.,!#]{3,60})")
HANDLE = re.compile(r"(?<![\w@])@([A-Za-z][A-Za-z0-9_]{4,31})\b")


def _label_of(label: str) -> str:
    low = label.strip().lower()
    for key, pattern in LABELS.items():
        if re.fullmatch(rf"(?i)\s*{pattern}\s*", low) or re.match(rf"(?i)^{pattern}\b", low):
            return key
    return ""


def _city(text: str) -> str:
    from ..yollash.vacancies import CITY_ALIASES, words
    known = {"toshkent": "Toshkent", "samarqand": "Samarqand", "buxoro": "Buxoro", "fargona": "Fargʻona",
             "namangan": "Namangan", "andijon": "Andijon", "nukus": "Nukus", "qarshi": "Qarshi", "qoqon": "Qoʻqon",
             "navoiy": "Navoiy", "jizzax": "Jizzax", "guliston": "Guliston", "termiz": "Termiz", "urganch": "Urganch",
             "xiva": "Xiva", "chirchiq": "Chirchiq", "olmaliq": "Olmaliq", "angren": "Angren"}
    for w in words(text):
        key = CITY_ALIASES.get(w, w)
        if key in known:
            return known[key]
    return ""


def _role_line(lines: List[str]) -> str:
    from ..roles import group_of
    from ..yollash.vacancies import words
    for line in lines[:12]:
        if any(len(w) >= 4 and group_of(w) for w in words(line)):
            return line
    return ""


def parse(text: str, *, site: str = "manual", ref: str = "", url: str = "", name: str = "") -> Resume:
    """The fields of one resume's text (anything not found stays empty: nothing is guessed)."""
    raw = str(text or "")[:20000]
    safe = without_protected_facts(raw)
    fields: Dict[str, str] = {}
    for m in LINE.finditer(safe):
        key = _label_of(m.group("label"))
        if key and key not in fields:
            fields[key] = m.group("value").strip()
    lines = [x.strip(" -•*") for x in safe.splitlines() if x.strip()]
    title = fields.get("title", "")
    if not title:
        m = SEEKING.search(safe)
        if m:
            title = m.group("role")
    if not title:
        title = _role_line(lines)
    city_text = fields.get("city", "")
    city = _city(city_text) or _city(safe)
    district = ""
    if city_text:
        rest = [p.strip() for p in re.split(r"[,;/]", city_text) if p.strip()]
        district = next((p for p in rest if re.search(r"(?i)(tuman|район|mahalla|massiv)", p)), "")
    phone = open_phone(raw)
    handle = HANDLE.search(raw)
    skills = [s.strip() for s in re.split(r"[,;/]", fields.get("skills", "")) if s.strip()][:20]
    return Resume(site=site, ref=ref, url=url, title=clean(title, 120), name=clean(name or fields.get("name", ""), 80),
                  city=city, district=clean(district, 60), experience_months=months_of(fields.get("exp", "")),
                  skills=[clean(s, 40) for s in skills],
                  salary_from=money(fields.get("pay", "")), phone=phone, telegram=handle.group(1) if handle else "",
                  summary=clean(safe, 1200), language=_language(raw))


def _language(text: str) -> str:
    letters = re.findall(r"[A-Za-zА-Яа-яЁё]", text)
    cyr = sum(1 for ch in letters if re.match(r"[А-Яа-яЁё]", ch))
    return "ru" if letters and cyr / len(letters) > 0.5 and not re.search(r"[ўқғҳЎҚҒҲ]", text) else "uz"


def preview(r: Resume) -> Dict[str, Any]:
    """The parsed fields as HR checks them on the page before saving."""
    return {"title": r.title, "name": r.name, "city": r.city, "district": r.district,
            "experienceYears": round(r.experience_months / 12, 1) if r.experience_months is not None else None,
            "salary": r.salary_from, "skills": ", ".join(r.skills), "phone": r.phone, "telegram": r.telegram,
            "url": r.url, "language": r.language}


def ref_of(url: str, text: str) -> str:
    """A stable id of a resume HR added by hand: its link, else its text (so the same paste is not kept twice)."""
    import hashlib
    basis = re.sub(r"[?#].*$", "", str(url or "").strip().lower()) or " ".join(str(text or "").split()).lower()[:4000]
    return hashlib.sha256(basis.encode("utf-8")).hexdigest()[:32]


def number(value: Any) -> Optional[int]:
    try:
        return int(float(str(value).replace(",", ".").replace(" ", "")))
    except (TypeError, ValueError):
        return None


def seeker(text: str) -> bool:
    """A job seeker's own words («ish qidiryapman», «ищу работу», #rezyume …), not a company's vacancy advert — the same
    rule the recruiter's channel reading uses (outreach.JOB_SEEKER, understand.employer_ad)."""
    from ..yollash.outreach import JOB_SEEKER
    from ..yollash.understand import employer_ad
    said = str(text or "")
    return bool(JOB_SEEKER.search(said)) and not employer_ad(said)
