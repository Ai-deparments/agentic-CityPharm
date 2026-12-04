"""Davomat (attendance): two axes from the attendance module — came on the working days, came on time.

A person's day is classified once for both (`_days`) with the payroll sheet's own working days: the month's days minus
their schedule's days off and the holidays (sheet._workdays), only those they were employed on (hire date … last working
day), only up to today. One deliberate difference: an approved-leave day with no record is leave here, while the sheet
(build_inputs) counts it absent — leave one is granted is not a missed day. A day with a record ON_TIME/LATE = came; ABSENT, or — for
someone whose attendance is kept that month — a past working day with no record at all = did not come; ON_LEAVE /
HOLIDAY records and approved leave = not counted. Rejected records are ignored. A LATE record on a day off is never late
(it is not a working day at all: owner 21.11). Someone with no record in the month has no attendance data (not 0).
"""

from __future__ import annotations

from collections import defaultdict
from datetime import timedelta
from typing import Dict

from hrapp.apps.hr.attendance.models import AttendanceRecord
from hrapp.apps.hr.payroll import sheet
from hrapp.apps.hr.time_off.models import LeaveRequest

from ..registry import NO_DATA, OK, Axis, Context, Result, fact, pct, register

CAME = ("ON_TIME", "LATE")
NOT_COUNTED = ("ON_LEAVE", "HOLIDAY")


def _leave_days(ctx: Context) -> Dict[int, set]:
    out: Dict[int, set] = defaultdict(set)
    for emp_id, start, end in (LeaveRequest.objects.filter(employee_id__in=ctx.ids, status="APPROVED",
                                                           date_from__lte=ctx.end, date_to__gte=ctx.month)
                               .values_list("employee_id", "date_from", "date_to")):
        d = max(start, ctx.month)
        while d <= min(end, ctx.end):
            out[emp_id].add(d)
            d += timedelta(days=1)
    return out


def _days(ctx: Context) -> Dict[int, dict]:
    """{employee id: {tracked, came: [days], late: [days], absent: [days], leave: [days]}} — computed once per request."""
    if "davomat" in ctx.cache:
        return ctx.cache["davomat"]
    holidays = sheet._holidays(ctx.month)
    marks: Dict[int, Dict] = defaultdict(dict)
    zones: Dict[tuple, str] = {}
    for emp_id, day, kind, tz in (AttendanceRecord.objects.filter(employee_id__in=ctx.ids, work_date__gte=ctx.month,
                                                                  work_date__lte=ctx.end)
                                  .exclude(status="REJECTED").values_list("employee_id", "work_date", "kind", "timezone")):
        prev = marks[emp_id].get(day)
        if prev is None or prev == "ABSENT":               # a day with a real mark beats an ABSENT one (as the sheet)
            marks[emp_id][day] = kind
            zones[(emp_id, day)] = tz or "Asia/Tashkent"
    leave = _leave_days(ctx)
    out: Dict[int, dict] = {}
    for e in ctx.people:
        prof = sheet._profile(e)
        last_day = prof.last_working_date if prof and prof.last_working_date else None
        first = max(ctx.month, e.hired_at) if e.hired_at else ctx.month
        last = min(ctx.cutoff, last_day) if last_day else ctx.cutoff
        mine = marks.get(e.id, {})
        row = {"tracked": bool(mine), "came": [], "late": [], "absent": [], "leave": []}
        for d in sheet._workdays(e, ctx.month, holidays):
            if not first <= d <= last:
                continue
            kind = mine.get(d)
            if kind in NOT_COUNTED or (kind is None and d in leave.get(e.id, set())):
                row["leave"].append(d)
            elif kind in CAME:
                row["came"].append(d)
                if kind == "LATE":
                    row["late"].append(d)
            elif kind == "ABSENT" or (kind is None and mine and d < ctx.today):
                row["absent"].append(d)
            # no record today: the day is not over yet, not counted
        out[e.id] = row
    _late_minutes(ctx, out, zones)
    ctx.cache["davomat"] = out
    return out


def _late_minutes(ctx: Context, days: Dict[int, dict], zones: Dict[tuple, str]) -> None:
    """Minutes late on each counted late day, as lateness.late_days counts them (the day's first clock-in in the
    record's timezone, from the person's scheduled start), in one query for everyone: row["lateMin"] = the sum over the
    late days, or None unless every one of them has a clock-in (a LATE record entered by hand has none)."""
    from hrapp.apps.hr.attendance.models import AttendanceSession
    from hrapp.apps.hr.attendance.lateness import _late_after
    from hrapp.apps.hr.attendance.services import zone
    wanted = {(emp_id, d) for emp_id, row in days.items() for d in row["late"]}
    if not wanted:
        return
    first_in: Dict[tuple, object] = {}
    for emp_id, day, moment in (AttendanceSession.objects
                                .filter(employee_id__in={e for e, _ in wanted}, work_date__in={d for _, d in wanted})
                                .order_by("clock_in_at").values_list("employee_id", "work_date", "clock_in_at")):
        if (emp_id, day) in wanted:
            first_in.setdefault((emp_id, day), moment)
    people = {p.id: p for p in ctx.people}
    default_start = None
    for emp_id, row in days.items():
        if not row["late"]:
            continue
        e = people[emp_id]                         # their schedule's start, else the settings' (read only: nothing made)
        if e.work_schedule_id:
            start = e.work_schedule.start_time
        else:
            default_start = default_start or _late_after()             # the settings' start, read once
            start = default_start
        found = []
        for d in row["late"]:
            moment = first_in.get((emp_id, d))
            if moment is not None:
                local = moment.astimezone(zone(zones.get((emp_id, d), "Asia/Tashkent")))
                found.append(max(0, (local.hour * 60 + local.minute) - (start.hour * 60 + start.minute)))
        total = sum(found)        # a partial sum, or 0 against LATE records (the clock-ins disagree with them), would mislead
        row["lateMin"] = total if len(found) == len(row["late"]) and total > 0 else None


def collect_attendance(ctx: Context) -> Dict[int, Result]:
    out: Dict[int, Result] = {}
    for emp_id, d in _days(ctx).items():
        came, absent, leave = len(d["came"]), len(d["absent"]), len(d["leave"])
        facts = [fact("came", "Kelgan kunlar", "Пришёл, дней", came),
                 fact("absent", "Kelmagan kunlar", "Не пришёл, дней", absent),
                 fact("leave", "Taʼtil / bayram", "Отпуск / праздник", leave)]
        if not d["tracked"] or came + absent == 0:
            out[emp_id] = Result(NO_DATA, facts=facts if d["tracked"] else [],
                                 note={"uz": "Bu oy davomat belgilari yoʻq", "ru": "В этом месяце отметок нет"})
            continue
        facts.insert(0, fact("workdays", "Ish kunlari (shu kungacha)", "Рабочих дней (на сегодня)", came + absent))
        out[emp_id] = Result(OK, pct(came, came + absent), facts)
    return out


def collect_punctuality(ctx: Context) -> Dict[int, Result]:
    out: Dict[int, Result] = {}
    for emp_id, d in _days(ctx).items():
        came, late = len(d["came"]), len(d["late"])
        if came == 0:
            out[emp_id] = Result(NO_DATA, note={"uz": "Ish kunida kelgan kun yoʻq", "ru": "Нет дней прихода в рабочие дни"})
            continue
        minutes = d.get("lateMin")
        facts = [fact("came", "Kelgan kunlar", "Пришёл, дней", came),
                 fact("onTime", "Oʻz vaqtida", "Вовремя", came - late),
                 fact("late", "Kechikkan kunlar", "Опозданий, дней", late)]
        if minutes is not None:
            facts.append(fact("lateMin", "Jami kechikish", "Всего опоздания", minutes, "minutes"))
        out[emp_id] = Result(OK, pct(came - late, came), facts)
    return out


register(Axis(
    key="davomat", module="attendance",
    label={"uz": "Davomat", "ru": "Посещаемость"},
    formula={"uz": "Kelgan ish kunlari ÷ shu kungacha boʻlgan ish kunlari (taʼtil va bayram hisoblanmaydi): "
                   "20 kundan 19 kun kelgan → 95.",
             "ru": "Дни прихода ÷ рабочие дни на сегодня (отпуск и праздники не считаются): "
                   "пришёл 19 из 20 → 95."},
    permission="hr.attendance.view", collect=collect_attendance, link="/attendance/employee?employee={ref}&month={month}"))

register(Axis(
    key="punktuallik", module="attendance",
    label={"uz": "Punktuallik", "ru": "Пунктуальность"},
    formula={"uz": "Oʻz vaqtida kelgan kunlar ÷ kelgan ish kunlari (dam olish kuni kechikish emas): "
                   "20 kun keldi, 2 kun kechikdi → 90.",
             "ru": "Дни без опоздания ÷ дни прихода в рабочие дни (выходной — не опоздание): "
                   "пришёл 20 дней, опоздал 2 → 90."},
    permission="hr.attendance.view", collect=collect_punctuality, link="/attendance/employee?employee={ref}&month={month}"))
