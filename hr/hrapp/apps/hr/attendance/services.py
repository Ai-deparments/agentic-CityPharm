"""Attendance business logic (views stay thin). Every function takes the HrCaller: whatever is outside its scope is
`HrError("not found", "not_found", 404)`. Shapes returned are the ones `frontend-hr/src/features/attendance/data/types.ts`
declares (camelCase, minutes as integers, "HH:mm" clock times in the record's timezone, ids as numbers + legacyId).

SELF writes: a person's own clock-in/out and own paid-time edit need only `hr.attendance.view` (CONTRACTS §3);
approving another person's records needs `hr.attendance.edit` and never one's own (four eyes)."""

from __future__ import annotations

import hashlib
import os
import re
import secrets
from datetime import date, datetime, timedelta, timezone as dt_timezone
from decimal import Decimal, InvalidOperation
from typing import Any, Iterable, Optional
from zoneinfo import ZoneInfo

from django.db import transaction
from django.db.models import Q, QuerySet

from hrapp.apps.hr.access import HrCaller, HrError
from hrapp.apps.hr.core.models import EmployeeProfile, Office
from hrapp.runtime.clock import company_stamp, company_tz

from .models import (AttendanceJournal, AttendanceLocation, AttendanceQrToken, AttendanceRecord, AttendanceSession, AttendanceSettings,
                     ClockDevice, CycleUnit, HoursCalculation, LocationPolicy, PaidTimeAdjustment, QrSecurity, QrUnit,
                     RecordKind, RecordStatus, SessionSource)

DEFAULT_SCHEDULE_MIN = 480
UNIT_SECONDS = {QrUnit.SECOND: 1, QrUnit.MINUTE: 60, QrUnit.HOUR: 3600}
NOTE_MAX = 200
# a weekday (weekly cycles), a day of the month or LAST (monthly): the same rule as the table's CHECK
REPEAT_ON = re.compile(r"^(MONDAY|TUESDAY|WEDNESDAY|THURSDAY|FRIDAY|SATURDAY|SUNDAY|[1-9]|[12][0-9]|3[01]|LAST)$")


# ------------------------------------------------------------------ time
def now_utc() -> datetime:
    """This instant from the company's clock (runtime/clock.py), timezone-aware: stored as timestamptz, and the day it
    belongs to is decided in the location's, office's or company's timezone. The one place time comes from here."""
    return datetime.fromisoformat(company_stamp())


def company_zone_name() -> str:
    return os.environ.get("COMPANY_TIMEZONE") or "Asia/Tashkent"


def zone_name_for(employee: EmployeeProfile, location: Optional[AttendanceLocation] = None) -> str:
    if location is not None and location.timezone:
        return location.timezone
    if employee.office_id and employee.office and employee.office.timezone:
        return employee.office.timezone
    return company_zone_name()


def zone(name: str):
    try:
        return ZoneInfo(name)
    except Exception:  # noqa: BLE001
        return company_tz() or dt_timezone.utc


def hhmm(moment: Optional[datetime], tz: str) -> Optional[str]:
    return moment.astimezone(zone(tz)).strftime("%H:%M") if moment else None


def parse_day(text: Optional[str], field: str, default: Optional[date] = None) -> date:
    if not text:
        if default is not None:
            return default
        raise HrError(f"{field} is required", "validation", 400, {field: "required"})
    try:
        return date.fromisoformat(str(text))
    except ValueError:
        raise HrError(f"{field} must be yyyy-MM-dd", "validation", 400, {field: "invalid"}) from None


def today_in(tz: str) -> date:
    return now_utc().astimezone(zone(tz)).date()


def schedule_of(employee: EmployeeProfile) -> tuple:
    """(start, end, source) of the person's working day: their WorkSchedule (the staff model of hours) when they have
    one, else the attendance settings' `late_after` as the start and a day of DEFAULT_SCHEDULE_MIN plus an hour's break
    after it (source "settings"). Lateness is counted from this start (the check-in Mini App, 20.11)."""
    ws = employee.work_schedule if employee.work_schedule_id else None
    if ws is not None:
        return ws.start_time, ws.end_time, "schedule"
    start = late_after_of(settings())
    end_min = min(23 * 60 + 59, start.hour * 60 + start.minute + DEFAULT_SCHEDULE_MIN + 60)
    return start, datetime.strptime(f"{end_min // 60:02d}:{end_min % 60:02d}", "%H:%M").time(), "settings"


def late_after_of(conf: AttendanceSettings):
    value = conf.late_after
    return value if hasattr(value, "hour") else datetime.strptime(str(value)[:5], "%H:%M").time()


def is_workday(employee: EmployeeProfile, day: date) -> bool:
    """Whether `day` is one of the person's working days: their schedule's days off and the holidays out — the payroll
    sheet's own rule (sheet._workdays), so the app, the record and the sheet agree."""
    from hrapp.apps.hr.payroll import sheet
    month = day.replace(day=1)
    return day in sheet._workdays(employee, month, sheet._holidays(month))


def late_minutes(employee: EmployeeProfile, first_in: datetime, tz: str, workday: Optional[bool] = None) -> int:
    """Minutes after the person's scheduled start (0 = on time), whole minutes on the company's clock. A day off (their
    schedule's day off or a holiday) is never late, whenever they come (owner 21.11: «dam olish kuni» and «591 daqiqa
    kechikdingiz» on one screen). `workday` when the caller already knows it, else it is looked up."""
    local = first_in.astimezone(zone(tz))
    if workday is None:
        workday = is_workday(employee, local.date())
    if not workday:
        return 0
    start = schedule_of(employee)[0]
    return max(0, (local.hour * 60 + local.minute) - (start.hour * 60 + start.minute))


def schedule_min_of(employee: EmployeeProfile) -> int:
    ws = employee.work_schedule
    if ws is None:
        return DEFAULT_SCHEDULE_MIN
    start = ws.start_time.hour * 60 + ws.start_time.minute
    end = ws.end_time.hour * 60 + ws.end_time.minute
    length = end - start - int(ws.break_minutes or 0)
    return length if length > 0 else DEFAULT_SCHEDULE_MIN


# ------------------------------------------------------------------ who
def employee_of(caller: HrCaller, ref: Any) -> EmployeeProfile:
    """An employee by numeric id, legacy id ("emp-001") or "me", inside the caller's scope; else 404."""
    qs = caller.visible().select_related("office", "work_schedule")
    if ref in (None, "", "me"):
        if caller.employee is None:
            raise HrError("not found", "not_found", 404)
        return qs.get(id=caller.employee.id) if qs.filter(id=caller.employee.id).exists() else _missing()
    text = str(ref)
    row = qs.filter(id=int(text)).first() if text.isdigit() else qs.filter(legacy_id=text).first()
    return row or _missing()


def _missing():
    raise HrError("not found", "not_found", 404)


def _payroll_reads(first: Optional[date] = None, last: Optional[date] = None) -> None:
    """Attendance of first..last (every day without them) changed: the calculated payroll periods holding those days
    become stale (reason `attendance`), while payroll reads attendance at all (the lateness fine). Never waits for a
    calculation; the freeze's own recalculation is the backstop (decision 018, "second round 18.11")."""
    from hrapp.apps.hr.payroll.services import attendance_changed
    attendance_changed(first, last)


def is_self(caller: HrCaller, employee: EmployeeProfile) -> bool:
    return caller.employee is not None and caller.employee.id == employee.id


def public_employee_id(employee: EmployeeProfile) -> str:
    """What the UI compares with its people list: the legacy id while the seeds carry one, else the numeric id."""
    return employee.legacy_id or str(employee.id)


# ------------------------------------------------------------------ shapes
PHOTO_URL = "/api/hr/attendance/photos/{id}/{side}"


def photo_url(s: AttendanceSession, side: str) -> Optional[str]:
    """Where the HR pages show the selfie of a mark (the view checks the caller's scope again), or None without one."""
    name = s.in_photo if side == "in" else s.out_photo
    return PHOTO_URL.format(id=s.id, side=side) if name else None


def session_json(s: AttendanceSession, tz: str) -> dict:
    return {"clockIn": hhmm(s.clock_in_at, tz), "clockInLocation": s.clock_in_place or None,
            "clockOut": hhmm(s.clock_out_at, tz), "clockOutLocation": (s.clock_out_place or None) if s.clock_out_at else None,
            "clockInPhoto": photo_url(s, "in"), "clockOutPhoto": photo_url(s, "out") if s.clock_out_at else None}


def record_json(r: AttendanceRecord, sessions: Optional[Iterable[AttendanceSession]] = None) -> dict:
    rows = list(sessions if sessions is not None else r.sessions.all())
    parts = [session_json(s, r.timezone) for s in rows]
    first, last = (parts[0] if parts else None), (parts[-1] if parts else None)
    return {
        "id": r.id, "legacyId": r.legacy_id, "employeeId": public_employee_id(r.employee), "date": r.work_date.isoformat(),
        "kind": r.kind, "clockIn": first["clockIn"] if first else None, "clockInLocation": first["clockInLocation"] if first else None,
        "clockOut": last["clockOut"] if last else None, "clockOutLocation": last["clockOutLocation"] if last else None,
        "sessions": parts, "workScheduleMin": r.schedule_min, "loggedMin": r.logged_min, "paidMin": r.paid_min,
        "overtimeMin": r.overtime_min, "status": r.status, "note": r.note, "timezone": r.timezone,
        "clockInPhoto": first["clockInPhoto"] if first else None, "clockOutPhoto": last["clockOutPhoto"] if last else None,
    }


def settings_json(s: AttendanceSettings) -> dict:
    return {"id": s.id, "legacyId": s.legacy_id, "hoursCalculation": s.hours_calculation, "startDate": s.cycle_start_date.isoformat(),
            "cycleEvery": s.cycle_every, "cycleUnit": s.cycle_unit, "repeatOn": s.repeat_on, "location": str(s.office_id or ""),
            "qrEvery": s.qr_every, "qrUnit": s.qr_unit, "qrSecurity": s.qr_security, "editWindowDays": s.edit_window_days,
            "lateAfter": s.late_after.strftime("%H:%M") if hasattr(s.late_after, "strftime") else str(s.late_after)[:5],
            "photoRequired": bool(s.photo_required)}


def location_json(loc: AttendanceLocation) -> dict:
    return {"id": loc.id, "legacyId": loc.legacy_id, "name": loc.name, "devices": list(loc.devices or []), "qrCode": loc.qr_code,
            "geofencing": loc.geofencing, "address": loc.address, "radiusKm": float(loc.radius_km), "policy": loc.policy,
            "timezone": loc.timezone, "officeId": loc.office_id,
            "latitude": float(loc.latitude) if loc.latitude is not None else None,
            "longitude": float(loc.longitude) if loc.longitude is not None else None}


# ------------------------------------------------------------------ filters
def _filtered(qs: QuerySet, params) -> QuerySet:
    """from/to (dates), kind, status, location (a place name on either end of a session)."""
    frm = params.get("from") or ""
    to = params.get("to") or ""
    if frm:
        qs = qs.filter(work_date__gte=parse_day(frm, "from"))
    if to:
        qs = qs.filter(work_date__lte=parse_day(to, "to"))
    kind = params.get("kind") or ""
    if kind:
        if kind not in RecordKind.values:
            raise HrError("unknown kind", "validation", 400, {"kind": "invalid"})
        qs = qs.filter(kind=kind)
    status = params.get("status") or ""
    if status:
        if status not in RecordStatus.values:
            raise HrError("unknown status", "validation", 400, {"status": "invalid"})
        qs = qs.filter(status=status)
    place = params.get("location") or ""
    if place:
        qs = qs.filter(Q(sessions__clock_in_place=place) | Q(sessions__clock_out_place=place)).distinct()
    return qs


def list_records(caller: HrCaller, employee_ref: Any, params) -> list[dict]:
    """My Attendance / the detail drawer: one employee's records in a range, newest first."""
    employee = employee_of(caller, employee_ref)
    qs = _filtered(AttendanceRecord.objects.filter(employee=employee), params).select_related("employee").prefetch_related("sessions")
    return [record_json(r) for r in qs.order_by("-work_date")]


def weekly_summary(caller: HrCaller, employee_ref: Any) -> dict:
    """The stat cards: the last 7 days; schedule = working days (Mon–Fri) in that window × the person's day."""
    employee = employee_of(caller, employee_ref)
    tz = zone_name_for(employee)
    today = today_in(tz)
    days = [today - timedelta(days=i) for i in range(7)]
    rows = AttendanceRecord.objects.filter(employee=employee, work_date__gte=days[-1], work_date__lte=today)
    per_day = schedule_min_of(employee)
    out = {"workScheduleMin": sum(per_day for d in days if d.weekday() < 5), "loggedMin": 0, "paidMin": 0, "overtimeMin": 0}
    for r in rows:
        out["loggedMin"] += r.logged_min
        out["paidMin"] += r.paid_min
        out["overtimeMin"] += r.overtime_min
    return out


def _tint(employee: EmployeeProfile) -> str:
    card = getattr(employee, "card", None) if hasattr(employee, "card") else None
    return card.avatar_tint if card else "green"


def _quarter(minutes: float) -> int:
    return int(round(minutes / 15) * 15)


def employee_rows(caller: HrCaller, params) -> list[dict]:
    """Team / Employee Attendance: one summary row per visible employee. scope=team → the caller's reports and the
    caller; scope=all → everyone in the caller's scope."""
    scope = params.get("scope") or "all"
    people = caller.visible().select_related("office", "work_schedule", "card")
    if scope == "team" and caller.employee is not None:
        people = people.filter(id__in=caller.employee.team_ids() | {caller.employee.id})
    day = parse_day(params.get("day"), "day", today_in(company_zone_name()))
    place = params.get("location") or ""
    kind = params.get("kind") or ""
    wanted_status = params.get("status") or ""
    base = {k: v for k, v in params.items() if k in ("from", "to")}
    rows: list[dict] = []
    for employee in people:
        mine = list(_filtered(AttendanceRecord.objects.filter(employee=employee), base).prefetch_related("sessions"))
        if place and not any(s.clock_in_place == place or s.clock_out_place == place for r in mine for s in r.sessions.all()):
            continue
        if kind and not any(r.kind == kind for r in mine):
            continue
        status = None if not mine else (RecordStatus.PENDING if any(r.status == RecordStatus.PENDING for r in mine) else RecordStatus.APPROVED)
        if wanted_status and status != wanted_status:
            continue
        worked = [r for r in mine if r.kind not in (RecordKind.ABSENT, RecordKind.ON_LEAVE, RecordKind.HOLIDAY)]
        on_day = next((r for r in mine if r.work_date == day), None)
        rows.append({
            "id": employee.id, "employeeId": public_employee_id(employee), "legacyId": employee.legacy_id,
            # the directory fields of a person this caller already sees (so the page names them without the people list)
            "name": employee.full_name, "email": employee.work_email, "employmentType": employee.employment_type,
            "avatarTint": _tint(employee),
            "paidMin": _quarter(sum(r.paid_min for r in worked) / len(worked)) if worked else 0,
            "workScheduleMin": schedule_min_of(employee), "overtimeMin": sum(r.overtime_min for r in mine),
            "status": status, "dayMin": on_day.paid_min if on_day else 0, "recordCount": len(mine),
        })
    return rows


# ------------------------------------------------------------------ approvals and edits
def approve_records(caller: HrCaller, may_edit: bool, employee_ref: Any, params, user_id: Optional[int]) -> int:
    """Approves every pending record of an employee in the range. Needs hr.attendance.edit, and not on oneself."""
    employee = employee_of(caller, employee_ref)
    if not may_edit:
        raise HrError("forbidden", "forbidden", 403)
    if is_self(caller, employee):
        raise HrError("you cannot approve your own attendance", "forbidden", 403)
    if not caller.decides_for(employee):                     # a manager: direct reports only; further down is HR's
        raise HrError("not found", "not_found", 404)
    qs = _filtered(AttendanceRecord.objects.filter(employee=employee, status=RecordStatus.PENDING), params)
    stamp = now_utc()
    with transaction.atomic():
        rows = list(qs.values_list("id", "work_date"))
        ids = [i for i, _ in rows]
        if rows:
            _payroll_reads(min(d for _, d in rows), max(d for _, d in rows))
        AttendanceRecord.objects.filter(id__in=ids).update(status=RecordStatus.APPROVED, approved_by_id=user_id, approved_at=stamp)
        PaidTimeAdjustment.objects.filter(record_id__in=ids, status=RecordStatus.PENDING).update(
            status=RecordStatus.APPROVED, decided_by_id=user_id, decided_at=stamp)
    return len(ids)


def record_of(caller: HrCaller, record_id: Any) -> AttendanceRecord:
    text = str(record_id)
    qs = AttendanceRecord.objects.filter(employee__in=caller.visible()).select_related("employee", "employee__office")
    row = qs.filter(id=int(text)).first() if text.isdigit() else qs.filter(legacy_id=text).first()
    return row or _missing()


def update_paid_time(caller: HrCaller, may_edit: bool, record_id: Any, body: dict, user_id: Optional[int]) -> dict:
    """Edit Paid Time: own record with .view, another's with .edit; the record goes back to PENDING with the note."""
    record = record_of(caller, record_id)
    if not (may_edit or is_self(caller, record.employee)):
        raise HrError("forbidden", "forbidden", 403)
    if not is_self(caller, record.employee) and not caller.decides_for(record.employee):
        raise HrError("not found", "not_found", 404)         # another's correction: only whom one decides for
    try:
        paid = int(body.get("paidMin"))
    except (TypeError, ValueError):
        raise HrError("paidMin must be minutes", "validation", 400, {"paidMin": "invalid"}) from None
    if not 0 <= paid <= 1440:
        raise HrError("paidMin must be 0..1440", "validation", 400, {"paidMin": "range"})
    note = _note(body.get("note"))
    window = settings().edit_window_days
    if record.work_date < today_in(record.timezone) - timedelta(days=window):
        raise HrError(f"records older than {window} days cannot be edited", "state", 409)
    with transaction.atomic():
        _payroll_reads(record.work_date)
        PaidTimeAdjustment.objects.create(record=record, requested_paid_min=paid, note=note, requested_by_id=user_id, requested_at=now_utc())
        record.paid_min = paid
        record.note = note or record.note
        record.status = RecordStatus.PENDING
        record.approved_by = None
        record.approved_at = None
        record.version += 1
        record.save(update_fields=["paid_min", "note", "status", "approved_by", "approved_at", "version", "updated_at"])
    return record_json(record)


def _note(text: Any) -> Optional[str]:
    note = (str(text).strip() if text is not None else "")
    if len(note) > NOTE_MAX:
        raise HrError(f"note is longer than {NOTE_MAX} characters", "validation", 400, {"note": "too_long"})
    return note or None


# ------------------------------------------------------------------ the clock (own records, .view is enough)
def _own(caller: HrCaller) -> EmployeeProfile:
    if caller.employee is None:
        raise HrError("your account is not linked to an employee", "state", 409)
    return EmployeeProfile.objects.select_related("office", "work_schedule").get(id=caller.employee.id)


def open_session(employee: EmployeeProfile) -> Optional[AttendanceSession]:
    return AttendanceSession.objects.filter(employee=employee, clock_out_at__isnull=True).first()


def clock_state(caller: HrCaller) -> dict:
    if caller.employee is None:
        return {"checkedInAt": None, "location": ""}
    s = open_session(caller.employee)
    return {"checkedInAt": s.clock_in_at.isoformat() if s else None, "location": (s.clock_in_place if s else "") or ""}


def _location_named(place: str) -> Optional[AttendanceLocation]:
    return AttendanceLocation.objects.filter(deleted_at__isnull=True, name=place).first() if place else None


def clock_in(caller: HrCaller, body: dict) -> dict:
    employee = _own(caller)
    if open_session(employee):
        raise HrError("already clocked in", "state", 409)
    place = str(body.get("location") or "").strip()[:120]
    location = _location_named(place)
    device = body.get("device") or None
    if device is not None and device not in ClockDevice.values:
        raise HrError("unknown device", "validation", 400, {"device": "invalid"})
    tz = zone_name_for(employee, location)
    moment = now_utc()
    day = moment.astimezone(zone(tz)).date()
    with transaction.atomic():
        _payroll_reads(day)                       # the day's first clock-in is how late it was
        AttendanceSession.objects.create(employee=employee, work_date=day, clock_in_at=moment,
                                         clock_in_location=location, clock_in_place=place, device=device, source=SessionSource.WEB)
        rebuild_record(employee, day, tz)
        journal(employee, "check_in", caller_name(caller), via="WEB")
    return clock_state(caller)


def clock_out(caller: HrCaller, body: dict) -> dict:
    """Closes the open session and writes (or extends) that day's record."""
    employee = _own(caller)
    s = open_session(employee)
    if s is None:
        raise HrError("not clocked in", "state", 409)
    note = _note(body.get("note"))
    place = str(body.get("location") or s.clock_in_place or "").strip()[:120]
    with transaction.atomic():
        _payroll_reads(s.work_date)               # the day's record is rewritten: late or on time
        s.clock_out_at = now_utc()
        s.clock_out_location = _location_named(place) or s.clock_in_location
        s.clock_out_place = place
        s.note = note
        s.save(update_fields=["clock_out_at", "clock_out_location", "clock_out_place", "note"])
        record = rebuild_record(employee, s.work_date, zone_name_for(employee, s.clock_in_location), note=note)
        journal(employee, "check_out", caller_name(caller), via="WEB")
    return {"state": clock_state(caller), "record": record_json(record)}


def caller_name(caller: HrCaller) -> str:
    return caller.employee.full_name if caller.employee is not None else ("operator" if caller.is_operator else "")


def journal(employee: Optional[EmployeeProfile], event: str, actor: str = "", **detail: Any) -> None:
    """One line of the attendance journal (ids, minutes, distances — never a position)."""
    AttendanceJournal.objects.create(at=now_utc(), employee=employee, event=event, actor=actor[:120], detail=detail)


def _merged(sessions: Iterable[AttendanceSession]) -> list:
    """The closed sessions' spans with overlapping ones joined: a turnstile pass (TimePay, source TURNIKET) and a
    Mini App mark of the same hours are counted once. Spans that do not overlap stay exactly as they were."""
    spans = sorted((x.clock_in_at, x.clock_out_at) for x in sessions if x.clock_out_at is not None)
    out: list = []
    for a, b in spans:
        if out and a < out[-1][1]:
            out[-1] = (out[-1][0], max(out[-1][1], b))
        else:
            out.append((a, b))
    return out


def rebuild_record(employee: EmployeeProfile, day: date, tz: str, note: Optional[str] = None,
                   source: str = SessionSource.WEB) -> AttendanceRecord:
    """The day's record from its sessions: late or on time from the first clock-in (open or closed) against the
    person's own schedule (schedule_of), minutes from the closed ones (hoursCalculation EVERY_VALID sums them,
    FIRST_LAST spans them). Written at a check-in too, so the day shows (and payroll reads it) while the person works."""
    conf = settings()
    every = list(AttendanceSession.objects.filter(employee=employee, work_date=day).order_by("clock_in_at"))
    sessions = [x for x in every if x.clock_out_at is not None]
    schedule = schedule_min_of(employee)
    if conf.hours_calculation == HoursCalculation.FIRST_LAST and sessions:
        logged = int((sessions[-1].clock_out_at - sessions[0].clock_in_at).total_seconds() // 60)
    else:
        logged = sum(int((b - a).total_seconds() // 60) for a, b in _merged(sessions))
    overtime = max(0, logged - schedule)
    if not every:
        kind = RecordKind.ABSENT
    else:                                          # a day off is never LATE (late_minutes): nor its payroll fine
        kind = RecordKind.LATE if late_minutes(employee, every[0].clock_in_at, tz) > 0 else RecordKind.ON_TIME
    record, _ = AttendanceRecord.objects.update_or_create(
        employee=employee, work_date=day,
        defaults={"kind": kind, "schedule_min": schedule, "logged_min": logged, "paid_min": min(logged, schedule),
                  "overtime_min": overtime, "status": RecordStatus.PENDING, "approved_by": None, "approved_at": None,
                  "timezone": tz, **({"note": note} if note else {})})
    AttendanceSession.objects.filter(id__in=[x.id for x in every]).update(record=record)
    return record


# ------------------------------------------------------------------ settings, locations, QR (attendance_admin)
def settings() -> AttendanceSettings:
    row = AttendanceSettings.objects.order_by("id").first()
    if row is None:
        today = today_in(company_zone_name())
        row = AttendanceSettings.objects.create(legacy_id="attendance-settings", cycle_start_date=today.replace(day=1), repeat_on="1")
    return row


def update_settings(body: dict) -> dict:
    row = settings()
    before_late = row.late_after
    enums = {"hoursCalculation": ("hours_calculation", HoursCalculation), "cycleUnit": ("cycle_unit", CycleUnit),
             "qrUnit": ("qr_unit", QrUnit), "qrSecurity": ("qr_security", QrSecurity)}
    fields: dict[str, str] = {}
    for key, (attr, choices) in enums.items():
        if key in body:
            if body[key] not in choices.values:
                fields[key] = "invalid"
            else:
                setattr(row, attr, body[key])
    for key, attr, allowed in (("cycleEvery", "cycle_every", (1, 2, 3, 4, 6, 12)), ("qrEvery", "qr_every", (1, 5, 10, 15, 30, 60)),
                               ("editWindowDays", "edit_window_days", tuple(range(1, 366)))):
        if key in body:
            try:
                value = int(body[key])
            except (TypeError, ValueError):
                value = -1
            if value not in allowed:
                fields[key] = "invalid"
            else:
                setattr(row, attr, value)
    if "startDate" in body:
        row.cycle_start_date = parse_day(body["startDate"], "startDate")
    if "repeatOn" in body:
        row.repeat_on = str(body["repeatOn"]).strip().upper()
        if not REPEAT_ON.match(row.repeat_on):
            fields["repeatOn"] = "invalid"
    if "lateAfter" in body:
        try:
            row.late_after = datetime.strptime(str(body["lateAfter"]), "%H:%M").time()
        except ValueError:
            fields["lateAfter"] = "invalid"
    if "photoRequired" in body:
        if not isinstance(body["photoRequired"], bool):
            fields["photoRequired"] = "invalid"
        else:
            row.photo_required = body["photoRequired"]
    if "location" in body:
        office = str(body["location"] or "")
        row.office_id = int(office) if office.isdigit() else None
    if fields:
        raise HrError("invalid settings", "validation", 400, fields)
    with transaction.atomic():
        if "lateAfter" in body and row.late_after != before_late:
            _payroll_reads()                      # "late" means another time now: every open period's lateness fine
        row.version += 1
        row.save()
    return settings_json(row)


def list_locations() -> list[dict]:
    return [location_json(loc) for loc in AttendanceLocation.objects.filter(deleted_at__isnull=True)]


def _location_fields(body: dict, loc: AttendanceLocation) -> None:
    fields: dict[str, str] = {}
    if "name" in body:
        name = str(body["name"] or "").strip()
        if not name or len(name) > 120:
            fields["name"] = "required"
        loc.name = name
    if "devices" in body:
        devices = body["devices"] if isinstance(body["devices"], list) else None
        if not devices or any(d not in ClockDevice.values for d in devices):
            fields["devices"] = "invalid"
        else:
            loc.devices = list(dict.fromkeys(devices))
    for key, attr in (("qrCode", "qr_code"), ("geofencing", "geofencing")):
        if key in body:
            setattr(loc, attr, bool(body[key]))
    if "address" in body:
        loc.address = str(body["address"] or "").strip()[:300]
    if "radiusKm" in body:
        try:
            radius = Decimal(str(body["radiusKm"]))
        except InvalidOperation:
            radius = Decimal(0)
        if not Decimal("0") < radius <= Decimal("50"):
            fields["radiusKm"] = "range"
        loc.radius_km = radius
    if "policy" in body:
        if body["policy"] not in LocationPolicy.values:
            fields["policy"] = "invalid"
        loc.policy = body["policy"]
    if "timezone" in body and body["timezone"]:
        try:
            ZoneInfo(str(body["timezone"]))
            loc.timezone = str(body["timezone"])
        except Exception:  # noqa: BLE001
            fields["timezone"] = "invalid"
    if "officeId" in body:
        loc.office_id = int(body["officeId"]) if str(body["officeId"] or "").isdigit() else None
    elif "name" in body and loc.name:          # the panel picks an office by its name: tie the place to it, so the
        same = Office.objects.filter(name=loc.name).values_list("id", flat=True).first()   # Mini App's geofence finds it
        if same is not None:
            loc.office_id = same
    for key, attr, limit in (("latitude", "latitude", 90), ("longitude", "longitude", 180)):
        if key in body:                                   # the branch's point (typed, or from a maps link on the page)
            raw = body[key]
            if raw is None or raw == "":
                setattr(loc, attr, None)
                continue
            try:
                value = Decimal(str(raw)).quantize(Decimal("0.000001"))
            except InvalidOperation:
                value = None
            if value is None or not -limit <= value <= limit:
                fields[key] = "range"
            else:
                setattr(loc, attr, value)
    if fields:
        raise HrError("invalid location", "validation", 400, fields)


def create_location(body: dict) -> dict:
    loc = AttendanceLocation()
    if not body.get("name"):
        raise HrError("name is required", "validation", 400, {"name": "required"})
    _location_fields(body, loc)
    if loc.office_id and loc.office and loc.office.timezone and "timezone" not in body:
        loc.timezone = loc.office.timezone
    loc.save()
    return location_json(loc)


def location_of(location_id: Any) -> AttendanceLocation:
    text = str(location_id)
    qs = AttendanceLocation.objects.filter(deleted_at__isnull=True)
    row = qs.filter(id=int(text)).first() if text.isdigit() else qs.filter(legacy_id=text).first()
    return row or _missing()


def update_location(location_id: Any, body: dict) -> dict:
    loc = location_of(location_id)
    _location_fields(body, loc)
    loc.version += 1
    loc.save()
    return location_json(loc)


def office_location(office: Office) -> Optional[AttendanceLocation]:
    """The office's place (its geofence): the first live one tied to it, else a live one of its name not tied yet."""
    live = AttendanceLocation.objects.filter(deleted_at__isnull=True)
    return (live.filter(office_id=office.id).order_by("id").first()
            or live.filter(office__isnull=True, name=office.name).order_by("id").first())


def save_office_location(office: Office, geo: dict) -> dict:
    """The geofence from the office's own form (Settings -> Offices, owner 24.11): the same row the attendance panel
    edits, named as the office and tied to it, created on the first save. Fields as `_location_fields` reads them."""
    if not isinstance(geo, dict):
        raise HrError("geo must be an object", "validation", 400, {"geo": "invalid"})
    loc = office_location(office)
    fresh = loc is None
    if fresh:
        loc = AttendanceLocation(timezone=office.timezone or "Asia/Tashkent")
    allowed = {k: geo[k] for k in ("devices", "qrCode", "geofencing", "address", "radiusKm", "policy", "latitude", "longitude")
               if k in geo}
    _location_fields({**allowed, "name": office.name, "officeId": office.id}, loc)
    if not fresh:
        loc.version += 1
    loc.save()
    return location_json(loc)


def remove_location(location_id: Any) -> None:
    loc = location_of(location_id)
    loc.deleted_at = now_utc()
    loc.save(update_fields=["deleted_at", "updated_at"])


def issue_qr(body: dict) -> dict:
    """A one-time token for the kiosk; only its hash is stored. Interval from the body (the UI sends qrEvery/qrUnit) or
    the settings."""
    conf = settings()
    every = body.get("qrEvery", conf.qr_every)
    unit = body.get("qrUnit", conf.qr_unit)
    try:
        every = int(every)
    except (TypeError, ValueError):
        every = -1
    if every not in (1, 5, 10, 15, 30, 60) or unit not in QrUnit.values:
        raise HrError("invalid interval", "validation", 400, {"qrEvery": "invalid"})
    location = location_of(body["locationId"]) if body.get("locationId") else AttendanceLocation.objects.filter(deleted_at__isnull=True, qr_code=True).first()
    token = secrets.token_hex(12)
    generated = now_utc()
    expires = generated + timedelta(seconds=every * UNIT_SECONDS[QrUnit(unit)])
    AttendanceQrToken.objects.create(location=location, token_hash=hashlib.sha256(token.encode()).hexdigest(),
                                     generated_at=generated, expires_at=expires)
    AttendanceQrToken.objects.filter(expires_at__lt=generated - timedelta(days=1)).delete()           # the hourly purge, cheaply
    return {"token": token, "generatedAt": generated.isoformat(), "expiresAt": expires.isoformat(),
            "locationId": location.id if location else None}
