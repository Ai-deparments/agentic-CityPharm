"""What the interview says about a candidate's experience, read by code (the owner, 2026-12-04): where they worked, the
official experience (a work book or a contract) and the informal one, each on its own, the total, and whether they
worked at one of the company's competitors — and which.

- The answers are the interview's own (InterviewAnswer), found by the criterion of the questions every interview asks
  (interview.ALWAYS: PLACES, OFFICIAL, INFORMAL); an older interview without them: by the question's words.
- Years are read by code from the words («2 yil», «bir yarim yil», «полтора года», «6 oy», «yoʻq» = 0); what it cannot
  read is shown as the person wrote it, never guessed.
- Competitors are HR's setting (RecruitingSettings.competitors: names, each with other spellings). Every answer of
  the interview is checked against them by code — Latin or Cyrillic, with the Uzbek and Russian endings
  («Korzinkada», «в Корзинке») — never by the model's word.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from . import interview
from .privacy import clean

MAX_COMPETITORS = 50
MAX_VARIANTS = 8
SHOWN = 90                           # an answer shown as written (characters)


# ------------------------------------------------------------------ the setting

def clean_competitors(raw: Any) -> List[Dict[str, Any]]:
    """HR's list as kept: [{"name": "Korzinka", "variants": ["Корзинка", "korzinka.uz"]}]. Accepts a list of names
    («Korzinka | Корзинка» — «|» or «/» between spellings), of {name, variants}, or one text, a line each."""
    if isinstance(raw, str):
        raw = [x for x in raw.splitlines() if x.strip()]
    out: List[Dict[str, Any]] = []
    seen: set = set()
    for item in raw if isinstance(raw, (list, tuple)) else []:
        if isinstance(item, dict):
            name = " ".join(str(item.get("name") or "").split())[:80]
            variants = [" ".join(str(v or "").split())[:80] for v in (item.get("variants") or [])
                        if isinstance(v, str)]
        else:
            bits = [" ".join(b.split())[:80] for b in re.split(r"[|/]", str(item or ""))]
            name, variants = (bits[0] if bits else ""), bits[1:]
        variants = [v for v in dict.fromkeys(variants) if v and v.lower() != name.lower()][:MAX_VARIANTS]
        if not name or name.lower() in seen:
            continue
        seen.add(name.lower())
        out.append({"name": name, "variants": variants})
    return out[:MAX_COMPETITORS]


def competitors() -> List[Dict[str, Any]]:
    try:
        from . import records
        return clean_competitors(records.settings().competitors)
    except Exception:  # noqa: BLE001 — no database here: none
        return []


# ------------------------------------------------------------------ matching

def _flat(text: str) -> str:
    """Lower case, Latin letters (Cyrillic transliterated), no apostrophes or quotes, words split by one space."""
    from .ovoz import CYR_LAT
    low = str(text or "").lower().replace("ё", "е")
    low = "".join(CYR_LAT.get(c, c) for c in low)
    low = re.sub(r"[ʻʼ'’`‘«»\"“”„]", "", low)
    return " ".join(re.findall(r"[a-z0-9]+", low))


def _stem_rx(variant: str) -> Optional["re.Pattern[str]"]:
    words = _flat(variant).split()
    if not words:
        return None
    last = words[-1]
    if len(last) >= 5 and last[-1] in "aeiouy":
        last = last[:-1]                    # «korzinka» → «korzink»: «в Корзинке», «Korzinkada»
    ending = r"[a-z]{0,6}" if len(last) >= 4 else ""
    head = "".join(re.escape(w) + " " for w in words[:-1])
    return re.compile(rf"(?<![a-z0-9]){head}{re.escape(last)}{ending}(?![a-z0-9])")


def found_in(texts: Iterable[str], rows: Optional[Sequence[Dict[str, Any]]] = None) -> List[str]:
    """The competitors (their names, as HR wrote them) named anywhere in these texts, in HR's order."""
    flat = " | ".join(_flat(t) for t in texts if t)
    if not flat.strip(" |"):
        return []
    out: List[str] = []
    for row in competitors() if rows is None else rows:
        for spelling in [row.get("name", "")] + list(row.get("variants") or []):
            rx = _stem_rx(spelling)
            if rx is not None and rx.search(flat):
                out.append(row["name"])
                break
    return out


# ------------------------------------------------------------------ years

UNIT = r"(?P<unit>yil|yildan|yilga|god\w*|let|oy\w*|mes\w*|month\w*|year\w*)"
NUMBER_WORDS = {
    "bir": 1, "ikki": 2, "uch": 3, "tort": 4, "besh": 5, "olti": 6, "yetti": 7, "sakkiz": 8, "toqqiz": 9, "on": 10,
    "odin": 1, "odnogo": 1, "odna": 1, "dva": 2, "dvux": 2, "dve": 2, "tri": 3, "trex": 3, "tryox": 3, "chetire": 4,
    "chetirex": 4, "pyat": 5, "shest": 6, "sem": 7, "vosem": 8, "devyat": 9, "desyat": 10,
}
NONE = re.compile(r"(?<![a-z])(yoq|yo q|emas|umuman|hech|net|nol|nikak\w*|ne bilo|ne rabotal\w*|0)(?![a-z0-9])")
AMOUNT = re.compile(r"(?P<n>\d+(?:[.,]\d+)?|[a-z]+)(?P<half>\s+yarim)?\s*" + UNIT)


def years(answer: str) -> Optional[float]:
    """The years an answer says («2 yil 6 oy» = 2.5, «bir yarim yil» = 1.5, «полгода» = 0.5, «yoʻq» = 0), or None."""
    text = _flat(answer)
    if not text:
        return None
    total, hit = 0.0, False
    for m in AMOUNT.finditer(text):
        raw, unit = m.group("n"), m.group("unit")
        if raw.replace(",", ".").replace(".", "", 1).isdigit():
            n = float(raw.replace(",", "."))
        elif raw in ("yarim", "pol"):
            n = 0.5
        elif raw == "poltora":
            n = 1.5
        elif raw in NUMBER_WORDS:
            n = float(NUMBER_WORDS[raw])
        else:
            continue
        if m.group("half"):
            n += 0.5
        months = unit.startswith(("oy", "mes", "month"))
        total += n / 12 if months else n
        hit = True
    if hit:
        return round(total, 2)
    if NONE.search(text):
        return 0.0
    return None


def say_years(value: Optional[float], lang: str) -> str:
    """«2 yil», «1,5 yil», «6 oy» / «2 года», «1,5 года», «6 мес.» / «2 years»."""
    if value is None:
        return ""
    if value == 0:
        return {"ru": "нет", "en": "none"}.get(lang, "yoʻq")
    if value < 1:
        months = max(1, round(value * 12))
        return {"ru": f"{months} мес.", "en": f"{months} months"}.get(lang, f"{months} oy")
    whole = round(value, 1)
    num = (f"{whole:g}".replace(".", ",") if lang != "en" else f"{whole:g}")
    if lang == "ru":
        n = int(whole)
        word = "года" if whole != n else ("год" if n % 10 == 1 and n % 100 != 11 else
                                          "года" if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14 else "лет")
        return f"{num} {word}"
    if lang == "en":
        return f"{num} year" + ("" if whole == 1 else "s")
    return f"{num} yil"


# ------------------------------------------------------------------ the candidate's facts

@dataclass
class Facts:
    places: str = ""                                    # their own words, trimmed
    official: str = ""                                  # the answer, as written (trimmed)
    informal: str = ""
    official_years: Optional[float] = None
    informal_years: Optional[float] = None
    competitors: List[str] = field(default_factory=list)
    checked: bool = False                               # HR has a competitors list at all
    asked: bool = False                                 # the interview had any of the three questions

    @property
    def total_years(self) -> Optional[float]:
        """Official + informal; None when neither is known or one was said in words the code cannot read."""
        known: List[float] = []
        for value, words in ((self.official_years, self.official), (self.informal_years, self.informal)):
            if value is None and words:
                return None
            if value is not None:
                known.append(value)
        return round(sum(known), 2) if known else None


RX = {interview.PLACES: re.compile(r"(?i)(qayer(?:lar)?da\s+ishla|қаер(?:лар)?да\s+ишла|где\s+(?:вы\s+)?(?:раньше\s+)?"
                                   r"работал|места\s+работы)"),
      interview.INFORMAL: re.compile(r"(?i)(norasmiy|норасмий|неофициальн|без\s+оформлен)"),
      interview.OFFICIAL: re.compile(r"(?i)((?<!no)rasmiy|(?<!но)расмий|официальн|трудов|trudovoy)")}


def _answers(candidate: Any) -> List[Tuple[str, str, str]]:
    from ..yollash_models import InterviewAnswer
    rows = (InterviewAnswer.objects.filter(session__candidate=candidate)
            .order_by("-session__started_at", "-session_id", "position").values_list("session_id", "question",
                                                                                   "criterion", "answer"))
    rows = list(rows)
    if not rows:
        return []
    last = rows[0][0]                                   # the latest interview only
    return [(q or "", c or "", a or "") for s, q, c, a in rows if s == last]


def of(candidate: Any, rows: Optional[Sequence[Dict[str, Any]]] = None) -> Facts:
    """The candidate's experience facts from their latest interview, and the competitors among the places."""
    answers = _answers(candidate)
    facts = Facts()
    picked: Dict[str, str] = {}
    for key in (interview.PLACES, interview.INFORMAL, interview.OFFICIAL):
        hit = next((a for q, c, a in answers if c == key), None)
        if hit is None:                                 # an interview from before: by the question's words
            hit = next((a for q, c, a in answers if RX[key].search(q) and a not in picked.values()), None)
        if hit is not None:
            picked[key] = hit
    facts.asked = bool(picked)
    facts.places = clean(picked.get(interview.PLACES, ""), SHOWN)
    facts.official = clean(picked.get(interview.OFFICIAL, ""), SHOWN)
    facts.informal = clean(picked.get(interview.INFORMAL, ""), SHOWN)
    facts.official_years = years(picked.get(interview.OFFICIAL, "")) if interview.OFFICIAL in picked else None
    facts.informal_years = years(picked.get(interview.INFORMAL, "")) if interview.INFORMAL in picked else None
    rows = competitors() if rows is None else rows
    facts.checked = bool(rows)
    if rows:
        facts.competitors = found_in([a for _, _, a in answers], rows)
    return facts


# ------------------------------------------------------------------ for HR

WORDS = {
    "total": {"uz": "Staj: jami {total}", "ru": "Стаж: всего {total}", "en": "Experience: {total} in all"},
    "split": {"uz": "rasmiy {official}, norasmiy {informal}", "ru": "официально {official}, неофициально {informal}",
              "en": "official {official}, informal {informal}"},
    "staj": {"uz": "Staj", "ru": "Стаж", "en": "Experience"},
    "unknown": {"uz": "aniq emas", "ru": "не ясно", "en": "unclear"},
    "places": {"uz": "Ishlagan joylari", "ru": "Где работал", "en": "Worked at"},
    "rival.yes": {"uz": "Raqobatchida ishlagan: {names}", "ru": "Работал у конкурентов: {names}",
                  "en": "Worked at competitors: {names}"},
    "rival.no": {"uz": "Raqobatchilarda ishlamagan", "ru": "У конкурентов не работал", "en": "No competitor"},
}


def _w(key: str, lang: str, **kw: Any) -> str:
    row = WORDS[key]
    text = row.get(lang) or row["uz"]
    return text.format(**kw) if kw else text


def _one(value: Optional[float], words: str, lang: str) -> str:
    if value is not None:
        return say_years(value, lang)
    return f"«{clean(words, 40)}»" if words else _w("unknown", lang)


def lines(f: Facts, lang: str) -> List[str]:
    """HR's few lines: the experience (total, then official and informal apart), the places, the competitors."""
    if not f.asked and not f.competitors:
        return []
    out: List[str] = []
    if f.official or f.informal or f.official_years is not None or f.informal_years is not None:
        total = f.total_years
        split = _w("split", lang, official=_one(f.official_years, f.official, lang),
                   informal=_one(f.informal_years, f.informal, lang))
        head = _w("total", lang, total=say_years(total, lang)) if total is not None else _w("staj", lang)
        out.append(f"{head} ({split})" if total is not None else f"{head}: {split}")
    if f.places:
        out.append(f"{_w('places', lang)}: {f.places}")
    if f.checked:
        out.append(_w("rival.yes", lang, names=", ".join(f.competitors)) if f.competitors else _w("rival.no", lang))
    return out


__all__ = ["Facts", "of", "lines", "years", "say_years", "found_in", "competitors", "clean_competitors"]
