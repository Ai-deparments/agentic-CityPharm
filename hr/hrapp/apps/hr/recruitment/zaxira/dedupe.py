"""One person once in the reserve, whichever site they were seen on (the owner, 04.12: «один человек с hh и olx — одна
запись»). The rules, in order — the first that holds names the person:

1. the same resume (site + the site's id) was seen before → that person;
2. a card already keeps this resume (`external_ref` <site>:<id>, or hh's link from the recruiter's own hh search);
3. the same phone (the last 9 digits) → that person;
4. the same Telegram @username → that person;
5. the same full name (two words or more, Latin and Cyrillic read alike, in any order) AND the same city AND the same
   kind of work (the role words of recruitment/roles.py, or a word of the wanted position) → that person.

Nothing else joins two resumes: a first name alone, a city alone or a similar position never does. Everybody HR knows
counts (the reserve and the candidates on a vacancy): a person already on a vacancy is not added to the reserve again.
"""

from __future__ import annotations

import re
from typing import Any, List, Optional

from ..models import Candidate
from ..yollash_models import CandidateCard
from ..zaxira_models import ResumeSighting
from .sites.base import Resume


def _digits(value: Any) -> str:
    return re.sub(r"\D", "", str(value or ""))


def name_key(name: str) -> str:
    """«Aziz Karimov», «Каримов Азиз», «KARIMOV aziz» → one key ("" for fewer than two words)."""
    from ..yollash.vacancies import latin
    words = sorted(w for w in re.split(r"[^0-9a-z]+", latin(name)) if len(w) >= 2)
    return " ".join(words) if len(words) >= 2 else ""


def _kinds(text: str) -> set:
    from ..roles import group_of
    from ..yollash.vacancies import STOP, words
    found = set()
    for w in words(text):
        if w in STOP or len(w) < 4:
            continue
        g = group_of(w)
        found.add(f"role:{g}" if g else f"word:{w[:6]}")
    return found


def same_work(a: str, b: str) -> bool:
    return bool(_kinds(a) & _kinds(b))


def same_city(a: str, b: str) -> bool:
    from ..yollash.vacancies import city_key
    return bool(a and b) and city_key(a) == city_key(b)


def find(r: Resume) -> Optional[Candidate]:
    """The person this resume belongs to, or None (a new person)."""
    seen = ResumeSighting.objects.filter(site=r.site, ref=r.ref).select_related("candidate").first()
    if seen is not None:
        return seen.candidate
    refs = [f"{r.site}:{r.ref}"] + ([f"hh:{r.url}"] if r.site == "hh" and r.url else [])
    card = CandidateCard.objects.filter(external_ref__in=refs).select_related("candidate").first()
    if card is not None:
        return card.candidate
    phone = _digits(r.phone)
    if len(phone) >= 9:
        tail = phone[-9:]
        for cid, p in Candidate.objects.exclude(phone="").values_list("id", "phone").iterator():
            if _digits(p)[-9:] == tail:
                return Candidate.objects.get(id=cid)
    if r.telegram:
        card = CandidateCard.objects.filter(telegram_username__iexact=r.telegram.lstrip("@")).select_related("candidate").first()
        if card is not None:
            return card.candidate
    key = name_key(r.name)
    if key and r.city:
        rows: List[Candidate] = list(Candidate.objects.select_related("card").exclude(first_name="")
                                     .filter(card__isnull=False)[:20000])
        for c in rows:
            card = c.card
            if name_key(f"{c.first_name} {c.last_name}") != key or not same_city(card.city, r.city):
                continue
            if same_work(" ".join([card.headline, card.skills]), " ".join([r.title, *r.positions])):
                return c
    return None
