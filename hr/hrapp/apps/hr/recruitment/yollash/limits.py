"""The hard limits of writing to people from the company's Telegram account, in code (docs/hr-recruiting.md → Ban risk).

The settings row (RecruitingSettings) may only LOWER the caps: `effective()` caps what HR set. When the recruiter writes
is HR's own choice (the owner, 2026-11-27): the quiet window may be any length or switched off (`quiet_on`), and the
hard night 22:00–08:00 may be switched off too (`hard_night_on`); both are on by default. A person's «Hozir yubor»
(outreach.send_now) is never held by either. The caps, the gap and the pause after a failure always hold, and nothing is
sent while the company's timezone is unknown.
"""

from __future__ import annotations

from datetime import datetime, time, timedelta
from typing import Any, Tuple

HARD_PER_HOUR = 10           # first messages an hour, whatever the settings say
HARD_PER_DAY = 30            # first messages a company day
MIN_GAP_SECONDS = 90         # between two sends
DEFAULT_QUIET = (time(21, 0), time(9, 0))
MIN_QUIET_HOURS = 8          # no longer enforced (27.11: HR sets any window); kept for older imports
FAIL_PAUSE_SECONDS = 1800    # after a failed send (a flood wait, a privacy refusal) nothing goes for half an hour
STUCK_SENDING_MINUTES = 15   # a send still SENDING after this (the process died mid-send) is UNKNOWN: HR settles it
RETENTION_MIN, RETENTION_MAX, RETENTION_DEFAULT = 7, 365, 90
RESERVE_DAYS = 180           # a reserve card nobody put on a vacancy is deleted after this (found in open sources)


def effective(per_hour: int, per_day: int) -> Tuple[int, int]:
    return max(0, min(int(per_hour), HARD_PER_HOUR)), max(0, min(int(per_day), HARD_PER_DAY))


def quiet_hours(start: time, end: time) -> float:
    minutes = (end.hour * 60 + end.minute) - (start.hour * 60 + start.minute)
    return (minutes % (24 * 60)) / 60


def quiet_window(start: time, end: time) -> Tuple[time, time]:
    """The window as HR set it; no window, or an empty one (start = end, refused on saving), is the default."""
    if start is None or end is None or start == end:
        return DEFAULT_QUIET
    return start, end


HARD_NIGHT = (time(22, 0), time(8, 0))   # never written to at night unless HR switched it off (hard_night_on)


def _inside(now: time, start: time, end: time) -> bool:
    return (start <= now < end) if start < end else (now >= start or now < end)


def in_quiet(moment: datetime, start: time, end: time, *, quiet_on: bool = True, night_on: bool = True) -> bool:
    """Whether the company-local `moment` is inside the quiet window (which may cross midnight) or the hard night,
    each counted only while it is switched on."""
    now = moment.time()
    if night_on and _inside(now, *HARD_NIGHT):
        return True
    if not quiet_on:
        return False
    return _inside(now, *quiet_window(start, end))


def quiet_now(moment: datetime, s: Any) -> bool:
    """`in_quiet` with the settings row's own window and switches."""
    return in_quiet(moment, s.quiet_from, s.quiet_to, quiet_on=bool(getattr(s, "quiet_on", True)),
                    night_on=bool(getattr(s, "hard_night_on", True)))


def day_start(moment: datetime) -> datetime:
    return moment.replace(hour=0, minute=0, second=0, microsecond=0)


def hour_ago(moment: datetime) -> datetime:
    return moment - timedelta(hours=1)


def retention_days() -> int:
    try:
        from . import records
        return max(RETENTION_MIN, min(RETENTION_MAX, int(records.settings().retention_days)))
    except Exception:  # noqa: BLE001 — the consent text still shows a number
        return RETENTION_DEFAULT
