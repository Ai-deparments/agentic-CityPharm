"""The company's OPEN vacancies drive every outbound search (the owner, 19.11: «рекрутер ищет кандидатов по нашим
вакансиям, а не рандом»).

- `open_vacancies()`: the ACTIVE jobs as the recruiter reads them — title, place (the office's city, else its name),
  employment type, the requirements text, and the salary and schedule lines when the description gives them.
  None open → no hh search, no group discovery, no reading of posts, no drafts (outreach / discover / runner say so).
- `match()`: which ONE open vacancy a job seeker's post or resume fits, and why. The model is asked first (outreach
  READ_SYSTEM gets `prompt_block()`; its `vacancy_id` is checked against the open ids by code); without a model, or
  when it gave no id field at all, the code matches the vacancy title's words (Latin and Cyrillic read alike) and,
  when both cities are known, the city. A lead that fits no open vacancy is dropped, never saved.
- `search_terms()`: the words the group discovery asks Telegram with, and the professions/cities a found group's
  title must name to be kept.
"""

from __future__ import annotations

import html
import re
from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Optional, Tuple

from ..models import Job, JobStatus

CYR = dict(zip("абвгдеёжзийклмнопрстуфхцчшщъыьэюяўқғҳ",
               ["a", "b", "v", "g", "d", "e", "yo", "j", "z", "i", "y", "k", "l", "m", "n", "o", "p", "r", "s", "t",
                "u", "f", "x", "ts", "ch", "sh", "sh", "", "i", "", "e", "yu", "ya", "o", "q", "g", "h"]))
# words of a title that say nothing about the profession (seniority, "assistant", the type of work)
STOP = {"katta", "kichik", "bosh", "yetakchi", "senior", "junior", "middle", "lead", "head", "stajyor", "stajer", "intern",
        "yordamchi", "assistant", "menejeri", "mutaxassis", "specialist", "va", "and", "ish", "xodim", "the", "of",
        "ведущий", "старший", "младший", "помощник", "специалист",
        # a note about the vacancy, never its profession (2026-11-27: «Dasturchi (test)» matched adverts by «test»)
        "test", "sinov", "sinovli", "namuna", "probnaya", "probniy", "demo", "yangi", "new", "urgent", "shoshilinch",
        "srochno", "vakansiya", "vacancy", "kerak", "bor", "ochiq", "copy", "nusxa"}
# a vacancy title's note in brackets: «Dasturchi (test)», «Kassir [yangi]» — never a word to match by
NOTE = re.compile(r"[(\[{][^)\]}]*[)\]}]")
CITY_ALIASES = {"tashkent": "toshkent", "taskent": "toshkent", "toshkent": "toshkent", "samarkand": "samarqand",
                "bukhara": "buxoro", "buhara": "buxoro", "fergana": "fargona", "ferghana": "fargona", "namangan": "namangan",
                "andijan": "andijon", "andijon": "andijon", "nukus": "nukus", "karshi": "qarshi", "kokand": "qoqon"}
SALARY = re.compile(r"(?i)(maosh|oylik|ish\s*haqi|зарплат|оклад|з/п|so['ʻʼ‘’]?m|сум|\$|usd|mln|млн)")
SCHEDULE = re.compile(r"(?i)(grafik|jadval|smena|график|смен|\b\d/\d\b|\d{1,2}[:.]\d{2}\s*[-–]\s*\d{1,2}[:.]\d{2}|"
                      r"dushanba|понедельн|masofaviy|удал[её]н|remote|offline|ofis)")
TYPES = {"FULLTIME": "toʻliq stavka / полный день", "PARTTIME": "yarim stavka / неполный день",
         "CONTRACTOR": "shartnoma / по договору"}


def latin(text: str) -> str:
    """Lower case, Cyrillic letters in Latin, apostrophes out: «Дизайнер» and «dizayner» read alike."""
    out = []
    for ch in str(text or "").lower():
        out.append(CYR.get(ch, ch))
    return re.sub(r"['ʻʼ‘’`´]", "", "".join(out))


def words(text: str) -> List[str]:
    return [w for w in re.split(r"[^0-9a-z]+", latin(text)) if len(w) >= 2]


def city_key(text: str) -> str:
    w = words(text)
    for token in w:
        if token in CITY_ALIASES:
            return CITY_ALIASES[token]
    return w[0] if w else ""


def _text_of(html_text: str) -> str:
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", str(html_text or ""))).split())


def _lines(text: str, pattern: re.Pattern, limit: int = 160) -> str:
    parts = [p.strip() for p in re.split(r"(?<=[.;!?\n])\s+", text) if pattern.search(p)]
    return " ".join(parts)[:limit]


@dataclass
class Vacancy:
    id: int
    title: str
    place: str = ""
    city: str = ""
    kind: str = ""
    requirements: str = ""
    salary: str = ""
    schedule: str = ""
    tokens: List[str] = field(default_factory=list)

    def facts(self) -> str:
        """The vacancy as the composer and the reader see it (company facts: never a person's data)."""
        rows = [f"role: {self.title}"]
        if self.place:
            rows.append(f"place: {self.place}")
        if self.kind:
            rows.append(f"type: {self.kind}")
        if self.schedule:
            rows.append(f"schedule: {self.schedule}")
        if self.salary:
            rows.append(f"salary: {self.salary}")
        if self.requirements:
            rows.append(f"requirements: {self.requirements}")
        return "\n".join(rows)


def profile(job: Job) -> Vacancy:
    office = getattr(job, "office_ref", None)
    if office is None and (job.office or "").strip():       # the office named in text only: its row, when one has it
        from ...core.models import Office
        office = Office.objects.filter(name__iexact=job.office.strip()).first()
    city = (getattr(office, "city", "") or "").strip()
    place = ", ".join(x for x in (city, (getattr(office, "name", "") or job.office or "").strip()) if x)
    text = _text_of(job.description)
    tokens = [w for w in words(NOTE.sub(" ", job.title)) if w not in STOP and (len(w) >= 3 or any(c.isdigit() for c in w))]
    return Vacancy(id=job.id, title=job.title.strip(), place=place[:120], city=city, kind=TYPES.get(job.employment_type, ""),
                   requirements=text[:400], salary=_lines(text, SALARY), schedule=_lines(text, SCHEDULE), tokens=tokens)


def open_vacancies() -> List[Vacancy]:
    """The ACTIVE vacancies (UNACTIVE and CLOSED never drive a search), newest first, at most 20."""
    jobs = Job.objects.filter(status=JobStatus.ACTIVE).select_related("office_ref").order_by("-created_at", "-id")[:20]
    return [profile(j) for j in jobs if (j.title or "").strip()]


def by_id(vacancies: Iterable[Vacancy], vid: Any) -> Optional[Vacancy]:
    try:
        vid = int(vid)
    except (TypeError, ValueError):
        return None
    return next((v for v in vacancies if v.id == vid), None)


def is_open(job_id: Optional[int]) -> bool:
    return bool(job_id) and Job.objects.filter(id=job_id, status=JobStatus.ACTIVE).exists()


def prompt_block(vacancies: List[Vacancy]) -> str:
    """The open vacancies for the reader model: id + facts, between <vacancies> tags (the company's own data)."""
    body = "\n\n".join(f"id: {v.id}\n{v.facts()}" for v in vacancies)
    return f"<vacancies>\n{body}\n</vacancies>"


# what may follow a title's word in a text and still be that word: Uzbek plural and cases, Russian cases
# (dizayner → dizaynerlar, dizaynerlik; kassir → kassira, kassirom) — never another word that only starts the same
# (dasturchi ≠ dasturxon, test ≠ testlash)
ENDINGS = frozenset({"lar", "larni", "larga", "larda", "lardan", "lari", "larning", "ni", "ning", "ga", "ka", "da", "dan",
                     "ta", "lik", "likka", "ligi", "im", "imiz", "ing", "ingiz", "si", "mi", "dir", "miz",
                     "a", "u", "e", "i", "y", "om", "ov", "ev", "ei", "oi", "iy", "am", "ami", "ah", "ya", "yu", "ey", "oy"})


def _same_word(t: str, w: str) -> bool:
    return w == t or (w.startswith(t) and w[len(t):] in ENDINGS)


def _hits(v: Vacancy, text_words: List[str]) -> List[str]:
    """The vacancy title's words found in the text as whole words (with an Uzbek or Russian ending), or — for a title
    word that names a kind of work (recruitment/roles.py) — any word of that kind in any script (dasturchi = программист
    = developer). A title's note in brackets and words like «test» never count (`profile`)."""
    from ..roles import _ALIASES as ALIASES, group_of, narrow   # an alias («kassa», «IT») names work only in a question
    found = []
    for t in v.tokens:
        group = group_of(t) if len(t) >= 4 and not narrow(t) else ""
        if any(_same_word(t, w) or (group and len(w) >= 3 and w not in ALIASES and group_of(w) == group)
               for w in text_words):
            found.append(t)
    return found


def names_role(v: Vacancy, text: str) -> bool:
    """Whether a text (a first message) names the vacancy's role (one of its title words, any script)."""
    return bool(_hits(v, words(text)))


def match(text: str, vacancies: List[Vacancy], *, city: str = "") -> Optional[Tuple[Vacancy, str]]:
    """The code's match: the open vacancy whose title words the text holds most (ties: the newest), and why; a lead in
    another known city than the vacancy's is not a match. None = fits no open vacancy (the lead is dropped)."""
    text_words = words(text)
    lead_city = city_key(city) if city else ""
    best: Optional[Tuple[int, Vacancy, List[str]]] = None
    for v in vacancies:
        hits = _hits(v, text_words)
        if not hits:
            continue
        if lead_city and v.city and city_key(v.city) != lead_city:
            continue
        if best is None or len(hits) > best[0]:
            best = (len(hits), v, hits)
    if best is None:
        return None
    _, v, hits = best
    why = f"«{', '.join(hits)}» — «{v.title}» vakansiyasiga mos"
    if v.city and lead_city:
        why += f", shahar: {v.city}"
    return v, why[:200]


def search_terms(vacancies: List[Vacancy]) -> Tuple[List[str], List[str]]:
    """(the discovery queries, the words a found group's title or username must hold: a profession or a city)."""
    queries: List[str] = []
    relevant: List[str] = []
    cities = []
    for v in vacancies[:10]:
        city = v.city.strip()
        title = " ".join(NOTE.sub(" ", v.title).split()) or v.title      # «Dasturchi (test)» is searched as «Dasturchi»
        for q in (f"{title} vakansiya", f"{title} ish", f"{title} {city}".strip(), f"вакансия {title}"):
            if q.lower() not in {x.lower() for x in queries}:
                queries.append(q)
        relevant.extend(v.tokens)
        if city and city_key(city) not in cities:
            cities.append(city_key(city))
    for c in cities:
        for q in (f"ish {c}", f"vakansiya {c}"):
            if q not in queries:
                queries.append(q)
    relevant.extend(cities)
    relevant.extend({k for k, val in CITY_ALIASES.items() if val in cities})
    return queries, sorted(set(relevant))


def relevant(title: str, handle: str, needles: List[str]) -> List[str]:
    """Which of the vacancies' professions/cities a group's title or username names (empty: not kept)."""
    hay = words(f"{title} {handle.replace('_', ' ')}")
    joined = latin(f"{title} {handle}")
    out = []
    for n in needles:
        stem = n[:5] if len(n) > 5 else n
        if any(w == n or (len(stem) >= 4 and w.startswith(stem)) for w in hay) or (len(n) >= 5 and n in joined):
            out.append(n)
    return out


def summary_out(vacancies: List[Vacancy]) -> List[Dict[str, Any]]:
    return [{"id": v.id, "title": v.title, "place": v.place} for v in vacancies]


__all__ = ["Vacancy", "open_vacancies", "profile", "match", "by_id", "is_open", "prompt_block", "search_terms",
           "relevant", "latin", "city_key", "summary_out"]


# ------------------------------------------------------------------ what fits a person's profile
# The recruiter offers a person from the reserve what fits their profile (the owner's chat, 2026-11-19: a seller from
# the reserve was offered «UI/UX dizayner» and «3D dizayner»). Decided by code: the families of work their headline and
# skills name against each vacancy's title (any script: words go through `latin`), else the title's own words.
FAMILIES: Dict[str, Tuple[str, ...]] = {
    "sales": ("sotuv", "sotuvchi", "savdo", "prodav", "prodaj", "prodazh", "konsultant", "kassir", "kassa", "sales",
              "seller", "merchand", "magazin", "dokon"),
    "design": ("dizayn", "dizayner", "design", "designer", "ui", "ux", "figma", "3d", "grafik", "illyustr", "motion"),
    "dev": ("dastur", "dasturchi", "programm", "razrabot", "developer", "android", "ios", "backend", "frontend",
            "python", "java", "fullstack", "devops", "kotlin", "flutter"),
    "accounting": ("buxgalter", "buhgalter", "bugalter", "accountant", "moliya", "finans"),
    "marketing": ("marketing", "marketolog", "smm", "target", "kontent", "content", "kopirayt"),
    "logistics": ("ombor", "sklad", "kladov", "logist", "haydovchi", "voditel", "kuryer", "kurer", "dostav"),
    "support": ("operator", "koll", "call", "support", "podderj"),
    "service": ("usta", "master", "remont", "servis", "service", "montaj"),
    "hr": ("hr", "rekruter", "recruiter", "kadr"),
}


def _families(text: str) -> set:
    found = set()
    for w in words(text):
        for fam, keys in FAMILIES.items():
            if any(w == k or (len(k) >= 4 and w.startswith(k[:6])) for k in keys):
                found.add(fam)
    return found


def _profile_text(card: Any) -> str:
    return " ".join(str(getattr(card, f, "") or "") for f in ("headline", "skills")) if card is not None else ""


def role_of(card: Any) -> str:
    """The person's role as their profile names it, short («Sotuvchi-konsultant»), for «nothing open fits your …»."""
    head = " ".join(str(getattr(card, "headline", "") or "").split()) if card is not None else ""
    head = re.split(r"[(\[,;|/—–]", head)[0].strip(" -.")
    return head[:40]


def fitting(card: Any, jobs: List[Job]) -> Optional[List[Job]]:
    """The jobs that fit a person's profile (headline and skills), in the given order; [] when the profile names a kind
    of work and none fits; None when there is nothing to go by (no card, an empty profile, no known kind of work):
    then every opening is offered. The vacancy the company wrote to them about comes first when it is among them."""
    text = _profile_text(card)
    if not text.strip():
        return None
    mine = _families(text)
    text_words = words(text)
    out = []
    for job in jobs:
        v = profile(job)
        if (getattr(card, "vacancy_id", None) == job.id or (mine & _families(job.title))
                or (not _families(job.title) and _hits(v, text_words))):
            out.append(job)
    if not out and not mine:
        return None                                         # a profile that names no kind of work we know: no filter
    first = [j for j in out if j.id == getattr(card, "vacancy_id", None)]
    return first + [j for j in out if j not in first]
