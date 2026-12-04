"""HR module — time off: answers the timeoff contract (marketplace/capabilities/timeoff.yaml) from the HR module's own
tables in the company's database, only through hrapp/apps/hr/agents/data.py (docs/integration/SECURITY_PLAN.md §4).

HR_TIMEOFF_MODE=mock   the contract's demo answers, marked "demo": true.
HR_TIMEOFF_MODE=real   the company's own tables: the engine binds this connector to the company's database (bind).
                       Outside the running company, or while the HR module's time-off tables are not there:
                       "unavailable", saying what is missing — never demo data.

What an agent reads is what data.py builds field by field, anonymized totals only (the owner's decision, 2026-11-10):
how many people are away (per department and per day, no row about fewer than 3 people), how many requests wait per
leave type, balances as totals per leave type and the holidays. Never a name, an id or a row about one person. It
only reads.
"""

from __future__ import annotations

import os
from typing import Any, Dict, Optional

from hrapp import contracts
from hrapp.apps.hr.agents import data

MODE = os.environ.get("HR_TIMEOFF_MODE", "mock")


def bind(store, company_dir=None) -> None:
    """The engine's call (runtime/connectors.py): the company's database."""
    data.bind(store)


def _year(value: Any) -> Optional[int]:
    if value in (None, ""):
        return data.today().year
    try:
        year = int(value)
    except (TypeError, ValueError):
        return None
    return year if 2000 <= year <= 2100 else None


def who_is_off(date_from: Optional[str] = None, date_to: Optional[str] = None,
               department: Optional[str] = None) -> Dict[str, Any]:
    if MODE == "mock":
        return contracts.demo("timeoff", "who_is_off")
    try:
        first = data.parse_date(date_from, data.today())
        last = data.parse_date(date_to, first)
    except ValueError:
        return {"error": "date_from and date_to are YYYY-MM-DD"}
    if last < first:
        return {"error": "date_to is before date_from"}
    if (last - first).days >= data.WHO_IS_OFF_DAYS:
        return {"error": f"at most {data.WHO_IS_OFF_DAYS} days in one question"}
    return data.answer(["leave"], data.who_is_off, first, last, department)


def pending_leave_requests_count() -> Dict[str, Any]:
    if MODE == "mock":
        return contracts.demo("timeoff", "pending_leave_requests_count")
    return data.answer(["leave"], data.pending_leave_requests)


def leave_balance_summary(department: Optional[str] = None, year: Optional[int] = None) -> Dict[str, Any]:
    if MODE == "mock":
        return contracts.demo("timeoff", "leave_balance_summary")
    which = _year(year)
    if which is None:
        return {"error": "year is a year like 2026"}
    return data.answer(["balance"], data.leave_balance_summary, which, department)


def holidays(year: Optional[int] = None) -> Dict[str, Any]:
    if MODE == "mock":
        return contracts.demo("timeoff", "holidays")
    which = _year(year)
    if which is None:
        return {"error": "year is a year like 2026"}
    return data.answer(["holiday"], data.holidays, which)


TOOLS = {"who_is_off": who_is_off, "pending_leave_requests_count": pending_leave_requests_count,
         "leave_balance_summary": leave_balance_summary, "holidays": holidays}
