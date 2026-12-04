"""Lateness as payroll reads it (payroll v2, 2026-11-17): for one person and a span of days, each day they came late
and by how many minutes. The attendance module owns what "late" means (its settings' `late_after`, the record's
`kind` and timezone); payroll only reads it through this function, never the attendance tables itself.

A day counts when its record is LATE and it is one of the person's working days (a LATE record kept on a day off
before 21.11 — the owner's «591 daqiqa» on a day off — is never a fine). The minutes are from the day's first clock-in, in the record's timezone, to
`late_after`; a LATE record without a session (entered by hand, seeded) is late by an unknown number of minutes
(None): a per-day rule still counts it, a per-minute rule cannot.
"""

from __future__ import annotations

from datetime import date, datetime, time
from typing import List, Optional, Tuple

from .models import AttendanceRecord, AttendanceSession, AttendanceSettings, RecordKind

DEFAULT_LATE_AFTER = time(8, 0)


def _late_after() -> time:
    row = AttendanceSettings.objects.order_by("id").first()        # read only: no settings row is made here
    value = getattr(row, "late_after", None)
    if isinstance(value, time):
        return value
    try:
        return datetime.strptime(str(value)[:5], "%H:%M").time() if value else DEFAULT_LATE_AFTER
    except ValueError:
        return DEFAULT_LATE_AFTER


def late_days(employee_id: int, start: date, end: date) -> List[Tuple[date, Optional[int]]]:
    """[(day, minutes late or None)] for each LATE day of the person within [start, end], oldest first. Minutes from
    the person's own scheduled start (services.schedule_of: their WorkSchedule, else the settings' late_after)."""
    from hrapp.apps.hr.core.models import EmployeeProfile

    from .services import is_workday, schedule_of, zone             # the module's own timezone and schedule rules

    records = list(AttendanceRecord.objects.filter(employee_id=employee_id, work_date__gte=start, work_date__lte=end,
                                                   kind=RecordKind.LATE).order_by("work_date"))
    if not records:
        return []
    employee = EmployeeProfile.objects.select_related("work_schedule").filter(id=employee_id).first()
    limit = schedule_of(employee)[0] if employee is not None else _late_after()
    first_in = {}
    for s in (AttendanceSession.objects.filter(employee_id=employee_id, work_date__in=[r.work_date for r in records])
              .order_by("clock_in_at")):
        first_in.setdefault(s.work_date, s.clock_in_at)
    out: List[Tuple[date, Optional[int]]] = []
    for r in records:
        if employee is not None and not is_workday(employee, r.work_date):
            continue
        moment = first_in.get(r.work_date)
        if moment is None:
            out.append((r.work_date, None))
            continue
        local = moment.astimezone(zone(r.timezone or "Asia/Tashkent"))
        minutes = (local.hour * 60 + local.minute) - (limit.hour * 60 + limit.minute)
        out.append((r.work_date, max(0, minutes)))
    return out
