"""Check-in bot: answers the attendance contract (marketplace/capabilities/attendance.yaml) from the marks staff make
with the bot's ✅ / 🏁 buttons (the attendance-checkin package, docs/attendance.md) and each person's own schedule in
the package's settings. Only reads.

CHECKIN_MODE=mock   the contract's demo answers, marked "demo": true.
CHECKIN_MODE=real   the company's own records, through the package's book (../../book.py): the engine hands this
                    connector the company's database and folder (bind: a connector that comes with a package). Outside
                    the running company (`agentco check checkin --real`) there is no database: "unavailable".
Nothing is copied anywhere: answers carry names, branches and times only (never a Telegram id or a location).
"""

from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path
from typing import Any, Dict, Optional

from agentco import contracts

MODE = os.environ.get("CHECKIN_MODE", "mock")
SETTINGS = json.loads(os.environ.get("CHECKIN_CONFIG") or "{}")    # the package's settings when the company started
BOOK = None                                                         # the company's book, once the engine binds it


def _module():
    path = Path(__file__).resolve().parents[2] / "book.py"
    spec = importlib.util.spec_from_file_location("agentco_pkg_attendance_checkin_book_reader", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)  # type: ignore[union-attr]
    return module


def bind(store, company_dir=None) -> None:
    """The engine's call (runtime/connectors.py): the company's database and folder."""
    global BOOK
    BOOK = _module().Book(store, company_dir or os.environ.get("COMPANY_DIR") or None, SETTINGS)


def _answer(tool: str, read, **asked: Any) -> Dict[str, Any]:
    if MODE == "mock":
        return contracts.demo("attendance", tool)
    if BOOK is None:
        return {"error": "The check-in bot's records are in the running company's database: ask an agent of the "
                         "company (this check runs outside it)", "unavailable": True}
    try:
        return read(**{k: v for k, v in asked.items() if v not in (None, "")})
    except ValueError as exc:
        return {"error": str(exc)}
    except Exception as exc:  # noqa: BLE001 — e.g. the table is not there yet: the package's provider never ran
        import psycopg
        if isinstance(exc, psycopg.Error):
            return {"error": f"The check-in records cannot be read now ({type(exc).__name__}): is the attendance-checkin "
                             "package installed and the company restarted?", "unavailable": True}
        raise


def attendance_day(date: Optional[str] = None, branch: Optional[str] = None) -> Dict[str, Any]:
    """Attendance for one day (default today): each employee's arrival, departure and status (present, late, absent, off)."""
    return _answer("attendance_day", lambda **a: BOOK.day(a.get("date"), a.get("branch")), date=date, branch=branch)


def attendance_period(date_from: Optional[str] = None, date_to: Optional[str] = None, branch: Optional[str] = None,
                      employee: Optional[str] = None) -> Dict[str, Any]:
    """Attendance over a period: per employee the days worked, late, absent and off, and the hours."""
    return _answer("attendance_period", lambda **a: BOOK.period(**a), date_from=date_from, date_to=date_to,
                   branch=branch, employee=employee)


def work_schedules(employee: Optional[str] = None, branch: Optional[str] = None) -> Dict[str, Any]:
    """Each employee's work schedule, the default one and the holidays."""
    return _answer("work_schedules", lambda **a: BOOK.schedules(**a), employee=employee, branch=branch)


TOOLS = {"attendance_day": attendance_day, "attendance_period": attendance_period, "work_schedules": work_schedules}
