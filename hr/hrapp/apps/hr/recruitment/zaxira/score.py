"""How well a reserve person fits a vacancy — a «Zaxira uchun» one or an open one — counted by code, with why.

The rules (points; 100 at most), the same for everybody:

    must-haves   every line of the vacancy's «must have» must be in the resume (each of its words, any script, with
                 Uzbek / Russian endings), else the person does not fit at all (no score)
    role   40    the vacancy's role words in the wanted position; 25 when only in the last positions, skills or the
                 resume's text; not at all → does not fit
    city   20    the same city 15 (+5 the same district); another known city → does not fit; not said → 5
    exp    15    within the range 15; less → in proportion; more than the most → 10; not said → 5;
                 a vacancy with no range: 10 with some experience, 5 without
    pay    10    asks within the range (or less) 10; up to 20 % more 5; more 0; not said or no range 5
    words  15    the vacancy's keywords found, in proportion

The model never scores and never adds a fact: the numbers and the words come from the resume and the vacancy as kept.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from ..yollash import vacancies as V

ROLE, ROLE_SOME, CITY, DISTRICT, CITY_UNKNOWN = 40, 25, 15, 5, 5
EXP, EXP_OVER, EXP_UNKNOWN, EXP_ANY, EXP_NONE = 15, 10, 5, 10, 5
PAY, PAY_NEAR, PAY_UNKNOWN = 10, 5, 5
WORDS = 15


@dataclass
class Target:
    kind: str                       # profile | job
    id: int
    title: str
    city: str = ""
    district: str = ""
    exp_min: Optional[int] = None   # years
    exp_max: Optional[int] = None
    pay_from: Optional[int] = None
    pay_to: Optional[int] = None
    keywords: List[str] = field(default_factory=list)
    must: List[str] = field(default_factory=list)


@dataclass
class Person:
    headline: str = ""
    positions: List[str] = field(default_factory=list)
    skills: str = ""
    summary: str = ""
    city: str = ""
    district: str = ""
    months: Optional[int] = None
    pay_from: Optional[int] = None
    pay_to: Optional[int] = None


def lines(text: str) -> List[str]:
    return [x.strip() for x in re.split(r"[\n,;]+", str(text or "")) if x.strip()][:30]


def of_profile(p: Any) -> Target:
    return Target("profile", p.id, p.title, p.city, p.district, p.experience_min, p.experience_max, p.salary_from,
                  p.salary_to, lines(p.keywords), lines(p.must_have))


def of_job(job: Any) -> Target:
    v = V.profile(job)
    return Target("job", job.id, v.title, v.city)


def of_card(card: Any, facts: Any = None) -> Person:
    return Person(headline=card.headline or "", skills=card.skills or "", summary=card.summary or "", city=card.city or "",
                  positions=list(getattr(facts, "positions", None) or []),
                  district=getattr(facts, "district", "") or "",
                  months=getattr(facts, "experience_months", None),
                  pay_from=getattr(facts, "salary_from", None), pay_to=getattr(facts, "salary_to", None))


def _has(phrase: str, text_words: List[str]) -> bool:
    """Every word of `phrase` in the text (whole words with an Uzbek / Russian ending; a role word as any of its kind)."""
    v = V.Vacancy(id=0, title=phrase, tokens=[w for w in V.words(phrase) if len(w) >= 2])
    return bool(v.tokens) and len(V._hits(v, text_words)) == len(v.tokens)


def role_hit(title: str, text: str) -> bool:
    """Whether `text` names the role of a vacancy titled `title` (the same words and role groups as fit())."""
    role = V.Vacancy(id=0, title=title, tokens=[w for w in V.words(V.NOTE.sub(" ", title)) if w not in V.STOP and len(w) >= 3])
    return bool(role.tokens) and bool(V._hits(role, V.words(text)))


def years(months: Optional[int]) -> str:
    if months is None:
        return ""
    y, m = divmod(int(months), 12)
    return f"{y}" if not m else f"{y + m / 12:.1f}".rstrip("0").rstrip(".")


def fit(t: Target, p: Person) -> Optional[Tuple[int, List[Dict[str, Any]]]]:
    """(the score 0–100, why: [{k, v}]) — None when the person does not fit (a must-have missing, another role or
    another city)."""
    head = V.words(p.headline)
    rest = V.words(" ".join([*p.positions, p.skills, p.summary]))
    everything = head + rest
    for m in t.must:
        if not _has(m, everything):
            return None
    why: List[Dict[str, Any]] = []
    role = V.Vacancy(id=t.id, title=t.title, tokens=[w for w in V.words(V.NOTE.sub(" ", t.title))
                                                     if w not in V.STOP and len(w) >= 3])
    if not role.tokens:
        return None
    hits = V._hits(role, head)
    if hits:
        score = ROLE
        why.append({"k": "role", "v": t.title})
    else:
        hits = V._hits(role, rest)
        if not hits:
            return None
        score = ROLE_SOME
        why.append({"k": "role_some", "v": t.title})
    if t.city and p.city:
        if V.city_key(t.city) != V.city_key(p.city):
            return None
        score += CITY
        place = p.city
        if t.district and p.district and V.city_key(t.district) == V.city_key(p.district):
            score += DISTRICT
            place = f"{p.city}, {p.district}"
        why.append({"k": "city", "v": place})
    else:
        score += CITY_UNKNOWN
    if p.months is not None:
        if t.exp_min is None and t.exp_max is None:
            score += EXP_ANY if p.months > 0 else EXP_NONE
            if p.months > 0:
                why.append({"k": "exp", "v": years(p.months)})
        elif t.exp_min is not None and p.months < t.exp_min * 12:
            score += int(EXP * p.months / max(1, t.exp_min * 12))
        elif t.exp_max is not None and p.months > t.exp_max * 12:
            score += EXP_OVER
            why.append({"k": "exp", "v": years(p.months)})
        else:
            score += EXP
            why.append({"k": "exp_range", "v": years(p.months),
                        "range": f"{t.exp_min if t.exp_min is not None else 0}–{t.exp_max if t.exp_max is not None else ''}".rstrip("–")})
    else:
        score += EXP_UNKNOWN
    asks = p.pay_from or p.pay_to
    if asks and t.pay_to:
        if asks <= t.pay_to:
            score += PAY
            why.append({"k": "pay", "v": asks})
        elif asks <= t.pay_to * 1.2:
            score += PAY_NEAR
    else:
        score += PAY_UNKNOWN
    if t.keywords:
        found = [k for k in t.keywords if _has(k, everything)]
        if found:
            score += round(WORDS * len(found) / len(t.keywords))
            why.append({"k": "words", "v": ", ".join(found[:5])})
    if t.must:
        why.append({"k": "must", "v": ", ".join(t.must[:4])})
    return min(100, score), why


WHY = {
    "role": {"uz": "lavozim mos: «{v}»", "ru": "должность подходит: «{v}»"},
    "role_some": {"uz": "tajribasida «{v}» bor", "ru": "в опыте есть «{v}»"},
    "city": {"uz": "{v}", "ru": "{v}"},
    "exp": {"uz": "tajriba {v} yil", "ru": "опыт {v} г."},
    "exp_range": {"uz": "tajriba {v} yil (talab {range} yil)", "ru": "опыт {v} г. (нужно {range})"},
    "pay": {"uz": "soʻragan maoshi vilkada ({v})", "ru": "зарплата в вилке ({v})"},
    "words": {"uz": "kalit soʻzlar: {v}", "ru": "ключевые слова: {v}"},
    "must": {"uz": "majburiy talablar bor: {v}", "ru": "обязательные требования есть: {v}"},
}


def money_words(value: Any, lang: str) -> str:
    try:
        n = int(value)
    except (TypeError, ValueError):
        return str(value)
    if n >= 1_000_000:
        mln = f"{n / 1_000_000:.1f}".rstrip("0").rstrip(".")
        return f"{mln} mln soʻm" if lang != "ru" else f"{mln} млн сум"
    return f"{n:,} soʻm".replace(",", " ") if lang != "ru" else f"{n:,} сум".replace(",", " ")


def why_text(why: List[Dict[str, Any]], lang: str) -> str:
    """What matched, in the reader's language: «lavozim mos: «Sotuvchi», Toshkent, tajriba 3 yil (talab 1–5 yil)»."""
    lang = "ru" if lang == "ru" else "uz"
    out = []
    for item in why or []:
        k = item.get("k")
        if k not in WHY:
            continue
        values = dict(item)
        if k == "pay":
            values["v"] = money_words(item.get("v"), lang)
        out.append(WHY[k][lang].format(**{"v": values.get("v", ""), "range": values.get("range", "")}))
    return ", ".join(out)
