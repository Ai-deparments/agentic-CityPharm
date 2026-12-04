"""Working hours and their history (docs/staff.md → Working hours). Plain Python, no database: the staff list's managers,
the Staff page, the `registry` connector and the attendance book share it.

A person's hours are kept as a history (the `employee_hours` table): each row holds the hours from its date
(`valid_from`) until the next row's date; the hours in force on a day are the row with the greatest valid_from ≤ that
day. A row without hours (or no row at all) means the company's default hours on that day. So changing someone's hours
never rewrites the days they already worked: 09:30 under 09:00–18:00 stays late after a switch to 10:00–19:00.

    hours = {"start": "09:00", "end": "18:00", "days_off": ["sat", "sun"]}     an end before the start: a night shift
"""

from __future__ import annotations

import re
from datetime import date, timedelta
from typing import Any, Dict, Iterable, List, Optional

# The first row of a person's history is dated SINCE_ALWAYS: it covers every earlier day (the hours a person had before
# their history began, copied by staff migration 0003, and a new person's first hours). It is earlier than any mark the
# platform can hold (check-in began in 2026) and a plain date every tool reads: PostgreSQL's '-infinity' is not a
# Python date. The database refuses anything earlier (employee_hours_from).
SINCE_ALWAYS = date(2000, 1, 1)
DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
HHMM = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
BACK_DAYS = 62          # a change dated in the past (a correction: lateness from then is recounted) at most this far back
AHEAD_DAYS = 366        # a change dated ahead at most this far


def clean(start: Any, end: Any, days_off: Any = ()) -> Dict[str, Any]:
    """Hours as they are kept: start and end strictly HH:MM (24-hour) and different (an end before the start ends the
    next morning: a night shift), days off among mon … sun, in the week's order. ValueError when they are not."""
    start, end = str(start or "").strip(), str(end or "").strip()
    if not (HHMM.match(start) and HHMM.match(end)):
        raise ValueError("start and end are times written HH:MM, like 09:00 and 18:00")
    if start == end:
        raise ValueError("start and end are the same time")
    days = days_off if isinstance(days_off, (list, tuple, set)) else ([] if days_off in (None, "") else None)
    if days is None or any(str(d) not in DAYS for d in days):
        raise ValueError("days off are among mon, tue, wed, thu, fri, sat, sun")
    picked = {str(d) for d in days}
    return {"start": start, "end": end, "days_off": [d for d in DAYS if d in picked]}


def same(a: Optional[Dict[str, Any]], b: Optional[Dict[str, Any]]) -> bool:
    """Whether two hours are the same (None = the company's hours)."""
    if a is None or b is None:
        return a is None and b is None
    return (a.get("start"), a.get("end"), sorted(a.get("days_off") or [])) == \
        (b.get("start"), b.get("end"), sorted(b.get("days_off") or []))


def in_force(history: Iterable[Dict[str, Any]], day: date) -> Optional[Dict[str, Any]]:
    """The row of a history (oldest first, each {"from": date, "hours": …}) in force on `day`: the one with the greatest
    "from" ≤ day; None when the history starts later (the company's hours then)."""
    found = None
    for row in history:
        if row["from"] <= day:
            found = row
        else:
            break
    return found


def ahead(history: Iterable[Dict[str, Any]], day: date) -> List[Dict[str, Any]]:
    """The changes dated after `day` (upcoming), oldest first."""
    return [row for row in history if row["from"] > day]


def until(history: Iterable[Dict[str, Any]], day: date) -> Optional[date]:
    """The last day hours set from `day` stay in force: the day before the next dated change, or None (no end)."""
    later = [row["from"] for row in history if row["from"] > day]
    return min(later) - timedelta(days=1) if later else None


def span(hours: Optional[Dict[str, Any]]) -> str:
    """"09:00–18:00", or "" for the company's hours."""
    return f"{hours['start']}–{hours['end']}" if hours else ""


def window(today: date) -> tuple:
    """(the earliest, the latest) date a change may apply from."""
    return today - timedelta(days=BACK_DAYS), today + timedelta(days=AHEAD_DAYS)
