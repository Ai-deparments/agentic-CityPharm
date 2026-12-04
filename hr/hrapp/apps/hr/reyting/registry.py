"""The axes of the employees' rating (owner 21.11: «Reyting / Карточки сотрудников»): one registry, one provider per
part of the system (davomat, vazifalar, oʻqish, intizom, oylik, taʼtil, sotuv …).

A provider is a plain object with its axis' description and `collect(ctx)`: for the people of the month it reads ITS
module's tables and answers {employee id: Result}. A new module is a new provider registered here (`register`): the page
draws whatever axes the server sends — their names, formulas, links and facts come from here, never from the page.

Every number is counted here, on the server (the owner's law: the page counts nothing). A person an axis has nothing on
is `no_data` (never 0) and that axis is not in their total; an axis whose source is not connected is `not_connected`
(never 0, never in a total either); an `info` axis shows facts but gives no score (taking the leave one is entitled to is
not a mark).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Callable, Dict, List, Optional, Set

OK, NO_DATA, NOT_CONNECTED, INFO = "ok", "no_data", "not_connected", "info"


def pct(part: Any, whole: Any) -> int:
    """part / whole as a whole percent, half-up (8.5 → 9), capped to 0–100. `whole` > 0."""
    value = (Decimal(part) * 100 / Decimal(whole)).quantize(Decimal(1), rounding=ROUND_HALF_UP)
    return int(max(Decimal(0), min(Decimal(100), value)))


def fact(key: str, uz: str, ru: str, value: Any, kind: str = "int") -> dict:
    """One source number as the page shows it: kind int | money (so'm) | percent | minutes | text | date."""
    return {"key": key, "label": {"uz": uz, "ru": ru}, "value": value, "kind": kind}


@dataclass
class Result:
    status: str
    score: Optional[int] = None
    facts: List[dict] = field(default_factory=list)
    note: Optional[Dict[str, str]] = None              # {uz, ru}: why there is no score, or what to connect

    def json(self) -> dict:
        return {"status": self.status, "score": self.score if self.status == OK else None, "facts": self.facts,
                "note": self.note}


@dataclass
class Context:
    """What every provider gets: the month, the company's today, and the people of the month (EmployeeProfile with
    office, department, job title, schedule and payroll profile loaded). `cutoff` = the last day counted so far."""
    month: date
    end: date
    today: date
    people: List[Any]
    cache: Dict[str, Any] = field(default_factory=dict)  # shared by providers of one module (davomat + punktuallik)
    scope: Optional[Set[int]] = None   # every id the caller may see (whatever the page's filters): comparisons stay inside it

    @property
    def cutoff(self) -> date:
        return min(self.end, self.today)

    def bounds(self, first: date, last: date):
        """[start, end) as aware moments on the company's clock for the days first … last (a moment field's month is the
        company's month, not UTC's)."""
        from datetime import datetime, time, timedelta, timezone
        from hrapp.runtime.clock import company_tz
        tz = company_tz() or timezone.utc
        return datetime.combine(first, time.min, tzinfo=tz), datetime.combine(last + timedelta(days=1), time.min, tzinfo=tz)

    @property
    def ids(self) -> List[int]:
        return [p.id for p in self.people]


@dataclass
class Axis:
    key: str
    module: str                       # the HR section it is read from (the page's link goes there)
    label: Dict[str, str]             # {uz, ru}
    formula: Dict[str, str]           # one sentence with an example, {uz, ru}
    permission: str                   # the caller needs it to see this axis at all
    collect: Callable[[Context], Dict[int, Result]]
    money: bool = False               # carries so'm: only for hr.payroll.view
    scored: bool = True               # False: facts only, never in the total (info)
    link: str = ""                    # the page's route; {ref} = the person, {month} = YYYY-MM

    def meta(self) -> dict:
        return {"key": self.key, "module": self.module, "label": self.label, "formula": self.formula,
                "money": self.money, "scored": self.scored, "link": self.link}


AXES: List[Axis] = []


def register(axis: Axis) -> Axis:
    if any(a.key == axis.key for a in AXES):
        raise ValueError(f"rating axis {axis.key!r} registered twice")
    AXES.append(axis)
    return axis


def axes_for(can: Callable[[str], bool]) -> List[Axis]:
    """The axes this caller may see, in the registry's order. Money only with hr.payroll.view, whatever the axis says."""
    from . import providers  # noqa: F401  (registers the built-in providers once)
    return [a for a in AXES if can(a.permission) and (not a.money or can("hr.payroll.view"))]


# 85+ A'LO, 70+ YAXSHI, 50+ OʻRTA, below PAST (owner 21.11)
GRADES = ((85, "alo"), (70, "yaxshi"), (50, "orta"), (0, "past"))


def grade(score: Optional[int]) -> Optional[str]:
    if score is None:
        return None
    return next(name for low, name in GRADES if score >= low)


def total(results: Dict[str, Result], axes: List[Axis]) -> Optional[int]:
    """The mean of the scored axes that have data for the person (half-up), or None when none has."""
    scores = [results[a.key].score for a in axes if a.scored and a.key in results and results[a.key].status == OK
              and results[a.key].score is not None]
    if not scores:
        return None
    return int((Decimal(sum(scores)) / len(scores)).quantize(Decimal(1), rounding=ROUND_HALF_UP))
