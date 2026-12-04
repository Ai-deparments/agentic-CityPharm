"""The company's clock. Servers usually run on UTC while a company lives in its own timezone (company.yaml
`company.timezone`, Asia/Tashkent by default): schedules ("daily@09:00"), the daily budget and the time agents are
told must follow the company's day, not the server's. The engine puts the timezone in COMPANY_TIMEZONE."""

from __future__ import annotations

import os
from datetime import date, datetime, timezone, tzinfo
from typing import Optional


def company_tz(tz: Optional[str] = None) -> Optional[tzinfo]:
    """The company's timezone, or None when it is unknown here (no timezone data on this machine)."""
    name = tz or os.environ.get("COMPANY_TIMEZONE")
    if not name:
        return None
    try:
        from zoneinfo import ZoneInfo
        return ZoneInfo(name)
    except Exception:  # noqa: BLE001
        return None


def company_now(tz: Optional[str] = None) -> datetime:
    """The company's local time (naive). Falls back to the server's clock when the timezone is unknown."""
    zone = company_tz(tz)
    return datetime.now(zone).replace(tzinfo=None) if zone else datetime.now()


def local(moment: datetime, tz: Optional[str] = None) -> datetime:
    """A stored moment (timezone-aware) as the company's local time, for what people and agents read."""
    zone = company_tz(tz)
    return moment.astimezone(zone).replace(tzinfo=None) if zone else moment.astimezone().replace(tzinfo=None)


def company_today(tz: Optional[str] = None) -> str:
    return company_now(tz).strftime("%Y-%m-%d")


def company_date(tz: Optional[str] = None) -> date:
    """The company's today as a date: what "today", "yesterday" and "this month" mean for its people (connectors too)."""
    return company_now(tz).date()


def company_stamp(tz: Optional[str] = None) -> str:
    """Now as an ISO timestamp in the company's time, with its offset ("2026-10-12T10:30:00+05:00"), for answers people
    and agents read. Falls back to UTC (with its offset) when the timezone is unknown."""
    zone = company_tz(tz)
    return datetime.now(zone or timezone.utc).isoformat(timespec="seconds")
