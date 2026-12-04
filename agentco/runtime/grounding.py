"""Checking an answer against its sources (docs/decisions/014-agents-answer-from-their-sources.md).

An agent that answers from `company` data (or `law` too) may only state numbers that came from what its tools returned
while answering, the company's documents it was given, the question and the conversation, or its own instructions —
as they are, rounded the way they are shown ("12.5 mln" for 12 480 000), or as a simple calculation of them (a sum,
difference, share, change, product; a total, average, smallest, largest or count of a returned list; a sum the answer
writes out, "3 451 000 + 3 912 000 + 4 457 000 = 11 820 000", of figures that have a source). A law article it
cites must be one that a law tool returned in this answer, or that its documents quote. The check is deterministic,
local and fast: the engine (`Engine._turn`) runs it on the final answer and gives the agent one round to fix what fails.

Not checked: dates, times, list numbers ("1."), small counts (0–10), this year and the years next to it. Numbers inside
links and law citations are not numbers here; citations have their own check.
"""

from __future__ import annotations

import functools
import json
import re
import threading
from bisect import bisect_left
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple

POLICIES = ("company", "law", "web")
STRICT = ("company", "law")                      # the answers that are checked
WEB_TOOLS = ("builtin:web_search", "builtin:web_fetch")
PAIR_LIMIT = 300                                  # numbers tried two by two for a calculation
SMALL = 10                                        # counts up to this are not checked

SCALES = [  # a word after a number that multiplies it
    (re.compile(r"(trln|trillion\w*|трлн\w*|триллион\w*)\b", re.I), 1e12),
    (re.compile(r"(mlrd|milliard\w*|billion\w*|bn|млрд\w*|миллиард\w*)\b", re.I), 1e9),
    (re.compile(r"(mln|million\w*|mio|млн\w*|миллион\w*)\b", re.I), 1e6),
    (re.compile(r"(ming\b|thousand\w*|тыс\w*|k\b)", re.I), 1e3),
]
PERCENT = re.compile(r"\s?(%|foiz\w*|процент\w*|percent\w*)", re.I)
NUMBER = re.compile(
    r"(?<![\w.,])(?P<sign>[-−+])?(?P<num>"
    r"\d{1,3}(?:[   ']\d{3})+(?:[.,]\d+)?"     # 12 500 000 / 12 500 000,50 / 1'000
    r"|\d{1,3}(?:,\d{3})+(?:\.\d+)?"                      # 12,500,000.50
    r"|\d{1,3}(?:\.\d{3}){2,}(?:,\d+)?"                   # 12.500.000,50
    r"|\d+(?:[.,]\d+)?"                                   # 12500000 / 12.5 / 12,5
    r")(?![\d])")
URL = re.compile(r"https?://\S+|www\.\S+|\S+@\S+\.\w+")
DATE_TIME = re.compile(
    r"\b\d{4}-\d{1,2}-\d{1,2}(?:[T ]\d{1,2}:\d{2}(?::\d{2})?)?\b"   # 2026-10-07, 2026-10-07 14:30
    r"|\b\d{1,2}[./]\d{1,2}[./]\d{2,4}\b"                             # 07.10.2026, 7/10/26
    r"|\b\d{1,2}:\d{2}(?::\d{2})?\b")                                 # 14:30
ENUMERATOR = re.compile(r"(?m)^\s*\d{1,2}[.)](?=\s)")
PHONE = re.compile(  # +998 90 123 45 67, (90) 123-45-67, 90 123 45 67: a phone's shape, not any long number
    r"(?<![\w])(?:\+\d{1,3}[\s-]?)?(?:\(\d{2,3}\)|\d{2,3})[\s-]?\d{3}[\s-]?\d{2}[\s-]?\d{2}(?![\w])")
TERM = r"\d(?:[\d   '.,]*\d)?"
WRITTEN_SUM = re.compile(  # a sum or difference the answer writes out: 58 + 92 + 130 + 144 = 424
    rf"(?<![\w.,])(?P<terms>{TERM}(?:\s*[-−+]\s*{TERM})+)\s*=\s*(?P<result>{TERM})(?![\d])")

# A law article: "161-modda", "161-moddasi", "26-1-modda" (article 26¹), "160 va 161-moddalar", "160–162-moddalar",
# "moddasi 161", "статья 161", "ст. 161", "статьи 160 и 161", "Article 161", "Art. 161". Each number is checked.
ART = r"\d{1,4}(?:-\d{1,2}(?!\d))?(?:\.\d{1,2})?"
JOIN = r"\s*(?:,|va|ва|и|and|[-–—])\s*"
CITATION = re.compile(
    rf"(?P<a>{ART}(?:{JOIN}{ART})*)\s*[-–]?\s*(?:modda\w*|модда\w*)"
    rf"|(?:modda\w*|модда\w*|стать[яиеюй]\w*|ст\.|articles?|art\.)\s*(?P<b>{ART}(?:{JOIN}{ART})*)", re.I)
CODES = {  # a code named near a citation: the citation must match an article of the same code
    "labor": r"mehnat|меҳнат|трудов|labou?r",
    "tax": r"soliq|солиқ|налогов|\btax",
    "civil": r"fuqarolik|фуқаролик|гражданск|\bcivil",
    "criminal": r"jinoyat|жиноят|уголовн|criminal",
    "admin": r"ma[ʼ'’`]?muriy|маъмурий|административн|administrative",
    "family": r"\boila|\bоила|семейн|\bfamily",
    "customs": r"bojxona|божхона|таможен|customs",
    "land": r"\byer\s+kodeks|\bер\s+кодекс|земельн|\bland\s+code",
    "housing": r"uy[- ]joy|уй[- ]жой|жилищн|housing",
    "budget": r"byudjet|бюджет|budget",
}
CODE_PATTERNS = {key: re.compile(rx, re.I) for key, rx in CODES.items()}


# ------------------------------------------------------------------ what an answer claims

@dataclass
class Claim:
    raw: str                                      # as written: "12,5 mln so'm", "8%"
    values: Tuple[float, ...]                     # what it may mean ("12,500" is 12500 or 12.5)
    tol: float                                    # half a unit of its last shown digit
    percent: bool = False
    digits: str = ""                              # a phone-like number: its digits


def _parse(num: str) -> List[Tuple[float, int]]:
    """(value, decimals) readings of a written number."""
    s = num.replace(" ", " ").replace(" ", " ").replace("'", " ")
    if " " in s:                                  # 12 500 000 or 12 500 000,50
        m = re.fullmatch(r"(\d+)(?:[.,](\d+))?", s.replace(" ", ""))
        return [(float(f"{m.group(1)}.{m.group(2)}" if m.group(2) else m.group(1)), len(m.group(2) or ""))] if m else []
    if re.fullmatch(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?", s):
        frac = s.split(".")[1] if "." in s else ""
        out = [(float(s.replace(",", "")), len(frac))]
        if s.count(",") == 1 and "." not in s:    # "12,500": twelve thousand five hundred, or twelve and a half
            out.append((float(s.replace(",", ".")), 3))
        return out
    if re.fullmatch(r"\d{1,3}(?:\.\d{3}){2,}(?:,\d+)?", s):
        frac = s.split(",")[1] if "," in s else ""
        return [(float(s.replace(".", "").replace(",", ".")), len(frac))]
    if "," in s or "." in s:
        whole, frac = re.split(r"[.,]", s, maxsplit=1)
        out = [(float(f"{whole}.{frac}"), len(frac))]
        if len(frac) == 3:                        # "12.500" may be twelve thousand five hundred
            out.append((float(whole + frac), 0))
        return out
    return [(float(s), 0)]


def _scale(after: str) -> Tuple[float, str]:
    """The multiplier a word right after a number gives it ("mln" → 1e6), and that word."""
    for rx, factor in SCALES:
        m = rx.match(after)
        if m:
            return factor, m.group(0)
    return 1.0, ""


def numbers_in(text: str, this_year: Optional[int] = None) -> List[Claim]:
    """The numbers an answer states that need a source (see the module doc for what is left out)."""
    this_year = this_year or date.today().year
    text = URL.sub(" ", text or "")
    text = CITATION.sub(" ", text)
    text = DATE_TIME.sub(" ", text)
    text = ENUMERATOR.sub(" ", text)
    claims: List[Claim] = []
    for m in PHONE.finditer(text):                # phone numbers: their digits must appear somewhere
        digits = re.sub(r"\D", "", m.group(0))
        if len(digits) >= 9:
            claims.append(Claim(m.group(0).strip(), (), 0.0, digits=digits))
            text = text.replace(m.group(0), " ")
    for m in NUMBER.finditer(text):
        readings = _parse(m.group("num"))
        if not readings:
            continue
        after = text[m.end():m.end() + 14]
        unit = PERCENT.match(after)
        percent = bool(unit)
        scale, word = (1.0, "") if percent else _scale(after.lstrip())
        sign = -1.0 if m.group("sign") in ("-", "−") else 1.0
        plain = scale == 1.0 and not percent and not re.search(r"[ ,.'  ]", m.group("num"))
        value = readings[0][0]
        if plain and value <= SMALL:
            continue                              # a small count: 3 branches, 5 days
        if plain and 1900 <= value <= 2100 and abs(value - this_year) <= 1:
            continue                              # this year, last year, next year
        values = tuple(sign * v * scale for v, _ in readings)
        decimals = readings[0][1]
        tol = 0.5 * (10 ** -decimals) * scale
        raw = m.group(0).strip() + (unit.group(0) if unit else (" " + word if word else ""))
        claims.append(Claim(raw, values, tol, percent))
    return claims


@dataclass
class Citation:
    raw: str
    number: str
    code: Optional[str]


def _code_near(text: str, start: int, end: int) -> Optional[str]:
    window = text[max(0, start - 80):end + 80]
    found = [key for key, rx in CODE_PATTERNS.items() if rx.search(window)]
    return found[0] if len(found) == 1 else None


SUPERSCRIPT = str.maketrans("¹²³⁴⁵⁶⁷⁸⁹⁰", "1234567890")


def citations_in(text: str) -> List[Citation]:
    text = re.sub(r"(\d)([¹²³⁴⁵⁶⁷⁸⁹⁰]+)", lambda m: f"{m.group(1)}-{m.group(2).translate(SUPERSCRIPT)}", text or "")  # 161¹ → 161-1
    out = []
    for m in CITATION.finditer(text):
        code = _code_near(text, m.start(), m.end())
        for number in re.findall(ART, m.group("a") or m.group("b")):
            out.append(Citation(m.group(0).strip(), number, code))
    return out


# ------------------------------------------------------------------ what the sources say

def _locked(method):
    """Delegations of one answer work in threads of their own (Engine._calls) and add to its evidence at once."""
    @functools.wraps(method)
    def locked(self, *args, **kwargs):
        with self._lock:
            return method(self, *args, **kwargs)
    return locked


class Evidence:
    """Everything an answer's facts may come from, gathered while it was made (Engine keeps one per answer)."""

    def __init__(self, this_year: Optional[int] = None):
        self.this_year = this_year or date.today().year
        self.values: List[float] = []
        self.salient: List[float] = []            # tried two by two (totals and top-level figures first)
        self.digits: Set[str] = set()
        self.articles: Set[Tuple[str, Optional[str]]] = set()
        self._sorted: Optional[List[float]] = None
        self._lock = threading.RLock()

    # -- adding
    @_locked
    def add_text(self, text: Any) -> None:
        text = str(text or "")
        if not text:
            return
        for c in citations_in(text):
            self.articles.add((c.number, c.code))
        for d in re.findall(r"\d[\d\s().-]{7,}\d", text):
            self.digits.add(re.sub(r"\D", "", d))
        for m in NUMBER.finditer(text):           # every number, dates and article numbers included
            readings = _parse(m.group("num"))
            scale, _ = _scale(text[m.end():m.end() + 14].lstrip())
            for v, _ in readings:
                self._add(v * scale)
                if scale != 1.0:
                    self._add(v)
            if readings and m.group("sign") in ("-", "−"):
                self._add(-readings[0][0] * scale)
        for part in re.findall(r"\d+", text):     # pieces of dates and ids: 2026-10-07 → 2026, 10, 7
            self._add(float(part))
        self._sorted = None

    @_locked
    def add_result(self, content: str, legal: bool = False) -> None:
        """A tool's answer (the JSON the model saw). Numbers, numbers written in strings, and per list: the total,
        average, smallest, largest and count of each numeric field. A law tool's articles are remembered."""
        try:
            data = json.loads(content)
        except (TypeError, ValueError):
            self.add_text(content)
            return
        self._walk(data)
        if legal:
            self._articles(data)
        self._sorted = None

    def _add(self, value: float, salient: bool = False) -> None:
        self.values.append(value)
        if salient and len(self.salient) < PAIR_LIMIT:
            self.salient.append(value)

    def _walk(self, data: Any) -> None:
        """Every number a tool returned (each may be part of a calculation), and per list: the total, average,
        smallest, largest and count of each numeric field, one level deep too ("revenue.UZS")."""
        if isinstance(data, bool) or data is None:
            return
        if isinstance(data, (int, float)):
            self._add(float(data), salient=True)
            return
        if isinstance(data, str):
            self.add_text(data)
            return
        if isinstance(data, dict):
            for value in data.values():
                self._walk(value)
            return
        if isinstance(data, list):
            self._add(float(len(data)), salient=True)
            numbers = [float(x) for x in data if isinstance(x, (int, float)) and not isinstance(x, bool)]
            if numbers:
                self._stats(numbers)
            fields: Dict[str, List[float]] = {}
            for item in data:
                if isinstance(item, dict):
                    for key, value in self._flat(item):
                        fields.setdefault(key, []).append(value)
            for values in fields.values():
                self._stats(values)
            for item in data:
                self._walk(item)

    @staticmethod
    def _flat(item: Dict[str, Any]) -> List[Tuple[str, float]]:
        out = []
        for key, value in item.items():
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                out.append((str(key), float(value)))
            elif isinstance(value, dict):
                out += [(f"{key}.{k}", float(v)) for k, v in value.items() if isinstance(v, (int, float)) and not isinstance(v, bool)]
        return out

    def _stats(self, values: List[float]) -> None:
        total = sum(values)
        for v in (total, total / len(values), min(values), max(values), float(len(values))):
            self._add(v, salient=True)

    def _articles(self, data: Any) -> None:
        if isinstance(data, dict):
            number = data.get("article") or data.get("number")
            if number is not None and str(number).strip():
                code = None
                for key, rx in CODE_PATTERNS.items():
                    if rx.search(str(data.get("code") or "") + " " + str(data.get("title") or "")):
                        code = key
                        break
                for n in re.findall(ART, str(number).replace("¹", "-1").replace("²", "-2"))[:1]:
                    self.articles.add((n, code))
            for value in data.values():
                self._articles(value)
        elif isinstance(data, list):
            for item in data:
                self._articles(item)

    # -- asking
    def _near(self, value: float, tol: float) -> bool:
        if self._sorted is None:
            self._sorted = sorted(set(self.values))
        i = bisect_left(self._sorted, value - tol)
        return i < len(self._sorted) and self._sorted[i] <= value + tol

    def supports(self, claim: Claim, stated: Sequence[float] = ()) -> bool:
        """Whether the sources show this number: as it is (rounded as shown), or — with `stated`, the figures the answer
        itself gives that have a source — calculated from one of those and a figure the tools returned. A calculation
        must start from a figure the answer states: among hundreds of returned numbers some pair would match almost
        any small number by chance."""
        if claim.digits:
            return any(claim.digits in d or d in claim.digits for d in self.digits if len(d) >= 9)
        for value in claim.values:
            tol = max(claim.tol, 0.002 * abs(value))
            if self._near(value, tol) or (value < 0 and self._near(-value, tol)):
                return True
            if stated and self._derived(value, tol, claim.percent, stated):
                return True
        return False

    def _derived(self, value: float, tol: float, percent: bool, stated: Sequence[float]) -> bool:
        base = list(dict.fromkeys(list(self.salient[:PAIR_LIMIT]) + list(stated)))
        for a in stated:
            for b in base:
                for x, y in ((a, b), (b, a)):
                    if percent:
                        if y and (abs(100 * x / y - value) <= tol or abs(abs(100 * (x - y) / y) - abs(value)) <= tol):
                            return True
                        continue
                    if abs(x + y - value) <= tol or abs(abs(x - y) - abs(value)) <= tol or abs(x * y - value) <= tol:
                        return True
                    if y and abs(x / y - value) <= tol:
                        return True
        return False

    def cites(self, c: Citation) -> bool:
        numbers = {n for n, _ in self.articles}
        if c.number not in numbers:
            return False
        if c.code is None:
            return True
        return any(n == c.number and (code is None or code == c.code) for n, code in self.articles)


# ------------------------------------------------------------------ the check

@dataclass
class Verdict:
    numbers: List[str] = field(default_factory=list)       # as written, without a source
    articles: List[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.numbers and not self.articles

    def detail(self) -> Dict[str, List[str]]:
        return {k: v for k, v in (("numbers", self.numbers), ("articles", self.articles)) if v}


def written_sums(text: str, sourced: Sequence[float]) -> List[Tuple[float, float]]:
    """The results (value, tolerance) of the sums an answer writes out whose terms all have a source (or are small
    counts) and add up exactly to the result shown."""
    out = []
    for m in WRITTEN_SUM.finditer(URL.sub(" ", text or "")):
        parts = re.split(r"\s*([-−+])\s*", m.group("terms"))
        try:
            terms = [(_parse(t) or [(None, 0)])[0][0] for t in parts[::2]]
            result, decimals = (_parse(m.group("result")) or [(None, 0)])[0]
        except ValueError:
            continue
        if result is None or None in terms:
            continue
        signs = [1.0] + [-1.0 if op in ("-", "−") else 1.0 for op in parts[1::2]]
        tol = 0.5 * 10 ** -decimals
        if abs(sum(s * t for s, t in zip(signs, terms)) - result) > tol + 1e-9:
            continue
        if all(t <= SMALL or any(abs(t - s) <= 1e-9 * max(1.0, t) for s in sourced) for t in terms):
            out.append((result, tol))
    return out


def check(answer: str, evidence: Evidence) -> Verdict:
    """What in `answer` has no source in `evidence` (at most 10 of each, in the order written)."""
    verdict = Verdict()
    claims = numbers_in(answer, evidence.this_year)
    direct = [evidence.supports(c) for c in claims]
    stated = [c.values[0] for c, ok in zip(claims, direct) if ok and c.values]
    supported = [ok or evidence.supports(c, stated) for c, ok in zip(claims, direct)]
    sums = written_sums(answer, [abs(v) for c, ok in zip(claims, supported) if ok for v in c.values])
    for claim, ok in zip(claims, supported):
        if ok or any(abs(abs(v) - r) <= t for v in claim.values for r, t in sums):
            continue
        if claim.raw not in verdict.numbers:
            verdict.numbers.append(claim.raw)
    found = citations_in(answer)
    for c in found:
        label = c.raw if sum(1 for x in found if x.raw == c.raw) == 1 else f"{c.number}-modda"
        if not evidence.cites(c) and label not in verdict.articles:
            verdict.articles.append(label)
    verdict.numbers, verdict.articles = verdict.numbers[:10], verdict.articles[:10]
    return verdict


def correction(verdict: Verdict, law: bool) -> str:
    """What the agent is told when its answer fails the check (it may call tools again)."""
    parts = ["Before this answer goes out: it states things your sources in this answer do not show."]
    if verdict.numbers:
        parts.append("These numbers are not in what your tools returned, nor calculated from it: "
                     + ", ".join(verdict.numbers) + ". Get them with a tool, or show the calculation from the figures "
                     "your tools returned, or leave them out.")
    if verdict.articles:
        parts.append("These law articles were not returned by a law tool in this answer: " + ", ".join(verdict.articles)
                     + (". Retrieve each one (get_article) and quote it, or leave it out." if law else
                        ". Leave them out: you answer from the company's own data, not from law you remember."))
    parts.append("Then write the whole answer again, for the person.")
    return " ".join(parts)


def enabled() -> bool:
    """On unless the company's .env says AGENTCO_ANSWER_CHECK=off (an emergency switch, and for tests of other things)."""
    import os
    return os.environ.get("AGENTCO_ANSWER_CHECK", "on").strip().lower() not in ("off", "0", "false", "no")


def policy_of(agent: Dict[str, Any]) -> str:
    """What an agent answers from: its `answers_from` (the plan sets it), or what its tools say (an older org.json)."""
    given = agent.get("answers_from")
    if given in POLICIES:
        return given
    tools = agent.get("tools") or []
    if any(t in tools for t in WEB_TOOLS):
        return "web"
    if any(str(t).startswith("legal:") for t in tools):
        return "law"
    return "company"


def joined(items: Iterable[str]) -> str:
    return ", ".join(items)
