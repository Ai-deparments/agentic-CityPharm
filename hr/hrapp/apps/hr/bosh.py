"""/api/hr/bosh — the Home page as an HR lead's desk (owner 26.11: «самое важное вынести … а не просто цифры»).

One read-only answer, counted by the server in the caller's scope (ALL / TEAM / SELF):

    can      which quick actions this person has: add an employee, a department, open a vacancy, attendance, the
             month's payroll (+ its Excel). The buttons are links to the existing forms; every form's own endpoint
             checks the right again — this only spares a button that would answer 403.
    setup    «Boshlash»: employees, departments, branches and attendance points, salaries — each step done or not
             (only for whoever can do the steps: hr.settings.edit or hr.job_information.edit).
    today    what needs a person today, each row with the page it opens: late and absent today, leave requests and
             paid-time corrections waiting for a decision, new candidates, probation ending, birthdays, last month
             not closed. A row comes only with its section's right and only when it is not zero.
    money    the month's payroll (hr.payroll.view | hr.payroll_finance.view, else null): «Qoʻlga», to the card and in
             cash, bonus and KPI, the absence deduction, fines, advances, against last month — the payroll sheet's own
             sheet.sheet(), the same numbers the sheet page and /api/hr/grafik/ishhaqi show.
    people   headcount, joined and left this month, by department, the last six months.

Without hr.pages the answer is 403. Nothing is written.
"""

from __future__ import annotations

import calendar
from collections import Counter
from datetime import date, timedelta
from typing import Any, Dict, List, Optional

from django.db.models import Q, Sum
from django.http import HttpRequest, HttpResponse

from hrapp.apps.accounts.access import requires
from hrapp.apps.core.http import answer, methods
from hrapp.apps.hr.access import HrCaller, HrError, hr_caller, refused
from hrapp.apps.hr.core.models import Department, EmployeeProfile, EmployeeStatus, Office, Scope

PEOPLE_SHOWN = 5          # names under one «today» row; the rest is the count and the link
PROBATION_MONTHS = 3      # the Labour Code's longest probation: no per-person end date is kept, so it ends 3 months on
PROBATION_AHEAD = 14      # days ahead a probation end shows up
BIRTHDAY_AHEAD = 7        # days ahead a birthday shows up
CLOSE_REMINDER_DAY = 3    # from this day of the month an unclosed last month is a reminder


def _today() -> date:
    from hrapp.apps.hr.core_views import _today as company_today
    return company_today()


def _add_months(day: date, months: int) -> date:
    y, m = divmod(day.month - 1 + months, 12)
    year, month = day.year + y, m + 1
    return date(year, month, min(day.day, calendar.monthrange(year, month)[1]))


def _prev_month(start: date) -> date:
    return date(start.year - (start.month == 1), 12 if start.month == 1 else start.month - 1, 1)


def _wide(caller: HrCaller) -> bool:
    return caller.scope == Scope.ALL or caller.is_operator


# ------------------------------------------------------------------ actions
def _can(person: Any) -> Dict[str, bool]:
    can = person.can
    payroll = can("hr.payroll.view") or can("hr.payroll_finance.view")
    return {
        "addEmployee": can("hr.job_information.edit"),
        "addDepartment": can("hr.settings.edit"),
        "settings": can("hr.settings.view"),
        "openJob": can("hr.recruitment.edit"),
        "attendance": can("hr.attendance.view"),
        "attendanceEdit": can("hr.attendance.edit"),
        "timeOff": can("hr.time_off.view"),
        "recruitment": can("hr.recruitment.view"),
        "payroll": payroll,
        "payrollExcel": payroll,
        "payrollEdit": can("hr.payroll.edit"),
        "payrollRules": can("hr.payroll_admin.view") or can("hr.payroll.edit"),
    }


# ------------------------------------------------------------------ «Boshlash»
def _odoo_ready() -> bool:
    from hrapp.apps.hr.tuzilma.odoo import OdooConfig
    return OdooConfig.configured()


def _setup(can: Dict[str, bool]) -> Optional[dict]:
    if not (can["addDepartment"] or can["addEmployee"]):
        return None
    from hrapp.apps.hr.attendance.models import AttendanceLocation
    from hrapp.apps.hr.payroll.models import PayrollProfile, SalaryChange

    staff = EmployeeProfile.objects.exclude(status=EmployeeStatus.INACTIVE).count()
    departments = Department.objects.count()
    offices = Office.objects.count()
    points = AttendanceLocation.objects.filter(deleted_at__isnull=True).count()
    salaried = (PayrollProfile.objects.filter(base_salary__gt=0).values("employee_id").distinct().count()
                or SalaryChange.objects.values("employee_id").distinct().count())
    steps = [
        # odoo: is the Odoo import of the org structure page usable at all (its key in the company's settings)? Without it
        # the step says «Odoo ulanmagan» instead of a button to a page where the import cannot run (audit 27.11)
        {"key": "employees", "done": staff > 0, "count": staff, "allowed": can["addEmployee"], "odoo": _odoo_ready()},
        {"key": "departments", "done": departments > 0, "count": departments, "allowed": can["addDepartment"]},
        {"key": "offices", "done": offices > 0 and points > 0, "count": offices, "points": points,
         "allowed": can["addDepartment"]},
        {"key": "payroll", "done": salaried > 0, "count": salaried, "allowed": can["payrollRules"] or can["addEmployee"]},
    ]
    return {"steps": steps, "done": sum(1 for s in steps if s["done"]), "total": len(steps),
            "complete": all(s["done"] for s in steps)}


# ------------------------------------------------------------------ «Bugun»
def _who(rows: List[tuple]) -> List[dict]:
    """[(id, name, note)] → the first few people of a row."""
    return [{"id": pid, "name": name, "note": note} for pid, name, note in rows[:PEOPLE_SHOWN]]


def _row(key: str, tone: str, href: str, people: List[tuple], count: Optional[int] = None, **extra: Any) -> dict:
    return {"key": key, "tone": tone, "href": href, "count": len(people) if count is None else count,
            "people": _who(people), **extra}


def _attendance_rows(caller: HrCaller, can: Dict[str, bool], today: date) -> List[dict]:
    if not can["attendance"]:
        return []
    from hrapp.apps.hr.attendance.models import AttendanceRecord, PaidTimeAdjustment, RecordKind, RecordStatus

    href = "/attendance/employee" if _wide(caller) else "/attendance/team"
    mine = caller.employee.id if caller.employee is not None else None
    others = caller.visible().exclude(id=mine) if mine else caller.visible()
    out = []
    marks = (AttendanceRecord.objects.filter(employee__in=others, work_date=today, kind__in=[RecordKind.LATE, RecordKind.ABSENT])
             .exclude(status=RecordStatus.REJECTED).select_related("employee").order_by("employee__first_name"))
    late = [(r.employee_id, r.employee.full_name, "") for r in marks if r.kind == RecordKind.LATE]
    absent = [(r.employee_id, r.employee.full_name, "") for r in marks if r.kind == RecordKind.ABSENT]
    if late:
        out.append(_row("late", "warn", href, late))
    if absent:
        out.append(_row("absent", "bad", href, absent))
    if can["attendanceEdit"]:
        waiting = [a for a in (PaidTimeAdjustment.objects.filter(status=RecordStatus.PENDING, record__employee__in=others)
                               .select_related("record__employee").order_by("-requested_at"))
                   if caller.decides_for(a.record.employee)]
        if waiting:
            out.append(_row("corrections", "info", href,
                            [(a.record.employee_id, a.record.employee.full_name, a.record.work_date.isoformat()) for a in waiting]))
    return out


def _time_off_rows(caller: HrCaller, can: Dict[str, bool]) -> List[dict]:
    if not can["timeOff"]:
        return []
    from hrapp.apps.hr.time_off.models import LeaveRequest, RequestStatus

    rows = (LeaveRequest.objects.filter(status=RequestStatus.PENDING, employee__in=caller.visible())
            .select_related("employee").order_by("created_at"))
    waiting = [r for r in rows if caller.decides_for(r.employee)]
    if not waiting:
        return []
    return [_row("timeOff", "info", "/time-off/requests",
                 [(r.employee_id, r.employee.full_name, r.date_from.isoformat()) for r in waiting])]


def _candidate_rows(can: Dict[str, bool]) -> List[dict]:
    if not can["recruitment"]:
        return []
    from hrapp.apps.hr.recruitment.models import Candidate, StageKind

    fresh = (Candidate.objects.filter(job__isnull=False, stage__kind=StageKind.APPLIED)
             .select_related("job").order_by("-applied_at", "-id"))
    count = fresh.count()
    if not count:
        return []
    # candidates are not employees: no employee link, the row opens the candidates page
    return [_row("candidates", "info", "/recruitment/candidates",
                 [(None, f"{c.first_name} {c.last_name}".strip(), c.job.title if c.job else "") for c in fresh[:PEOPLE_SHOWN]],
                 count=count)]


def _probation_rows(caller: HrCaller, today: date) -> List[dict]:
    rows = []
    for p in caller.visible().filter(status=EmployeeStatus.PROBATION, hired_at__isnull=False).order_by("hired_at"):
        ends = _add_months(p.hired_at, PROBATION_MONTHS)
        if ends <= today + timedelta(days=PROBATION_AHEAD):
            rows.append((p.id, p.full_name, ends.isoformat()))
    return [_row("probation", "warn", "/employees", rows)] if rows else []


def _birthday_rows(caller: HrCaller, person: Any, today: date) -> List[dict]:
    if not person.can("hr.personal_info.view"):
        return []
    from hrapp.apps.hr.employees.models import BirthdayVisibility, PersonalInfo

    days = {(today + timedelta(days=i)).strftime("%m-%d"): today + timedelta(days=i) for i in range(BIRTHDAY_AHEAD + 1)}
    found = []
    infos = (PersonalInfo.objects.filter(birth_date__isnull=False, profile__in=caller.visible().exclude(status=EmployeeStatus.INACTIVE))
             .exclude(birthday_visibility=BirthdayVisibility.NOBODY).select_related("profile"))
    for info in infos:
        day = days.get(info.birth_date.strftime("%m-%d"))
        if day is not None:
            found.append((day, info.profile.id, info.profile.full_name))      # the day only — never the year or the age
    found.sort()
    return [_row("birthdays", "good", "/employees/directory", [(pid, name, day.isoformat()) for day, pid, name in found])] if found else []


def _payroll_rows(can: Dict[str, bool], today: date) -> List[dict]:
    if not can["payrollEdit"] or today.day < CLOSE_REMINDER_DAY:
        return []
    from hrapp.apps.hr.payroll.models import SheetMonth, SheetMonthStatus

    last = _prev_month(today.replace(day=1))
    if SheetMonth.objects.filter(month=last, status=SheetMonthStatus.CLOSED).exists():
        return []
    if not EmployeeProfile.objects.filter(Q(hired_at__isnull=True) | Q(hired_at__lte=last.replace(day=28))).exists():
        return []                                                                 # nobody was on the staff then
    return [_row("closeMonth", "warn", f"/payroll/employee?month={last.strftime('%Y-%m')}", [], count=1,
                 month=last.strftime("%Y-%m"))]


def _today_rows(caller: HrCaller, person: Any, can: Dict[str, bool], today: date) -> List[dict]:
    return (_attendance_rows(caller, can, today) + _time_off_rows(caller, can) + _payroll_rows(can, today)
            + _probation_rows(caller, today) + _candidate_rows(can) + _birthday_rows(caller, person, today))


# ------------------------------------------------------------------ the month's money
def _som(minor: Optional[int]) -> int:
    return int(minor or 0) // 100


def _money(caller: HrCaller, can: Dict[str, bool], today: date) -> Optional[dict]:
    if not can["payroll"]:
        return None
    from hrapp.apps.hr.payroll import sheet
    from hrapp.apps.hr.payroll.models import (AdjustmentKind, AdjustmentStatus, Advance, AdvanceRepayment, AdvanceStatus,
                                              PayrollAdjustment)

    month = today.replace(day=1)
    end = sheet.month_end(month)
    now = sheet.sheet(caller, month)
    before = sheet.sheet(caller, _prev_month(month))
    totals = now["totals"]
    qolga, karta = int(totals.get("qolga") or 0), int(totals.get("karta") or 0)
    prev = int(before["totals"].get("qolga") or 0)
    visible = caller.visible()

    fines = PayrollAdjustment.objects.filter(kind=AdjustmentKind.FINE, status=AdjustmentStatus.ACTIVE, employee__in=visible,
                                             period__period_start__lte=end, period__period_end__gte=month)
    fine_sum = sum(abs(a.effective_amount) if a.effective_amount is not None else a.amount for a in fines)
    issued = Advance.objects.filter(employee__in=visible, issued_on__gte=month, issued_on__lte=end).exclude(status=AdvanceStatus.CANCELLED)
    open_ = Advance.objects.filter(employee__in=visible, status=AdvanceStatus.OPEN)
    repaid = AdvanceRepayment.objects.filter(advance__in=open_).aggregate(s=Sum("amount"))["s"] or 0
    return {
        "month": now["month"], "label": now["label"], "status": now["status"], "count": now["countAll"],
        "qolga": qolga, "karta": karta, "naqd": qolga - karta,
        "oklad": int(totals.get("oklad") or 0), "ushlanma": int(totals.get("ushlanma") or 0),
        "bonus": int(totals.get("bonus") or 0), "kpi": int(totals.get("kpi") or 0),
        "fines": {"sum": _som(fine_sum), "count": fines.count()},
        "advances": {"issued": _som(issued.aggregate(s=Sum("principal"))["s"]), "issuedCount": issued.count(),
                     "balance": _som((open_.aggregate(s=Sum("principal"))["s"] or 0) - repaid), "openCount": open_.count()},
        # a percent only against a month that had money: a first month compares with nothing
        "prev": {"month": before["month"], "label": before["label"], "status": before["status"], "qolga": prev,
                 "count": before["countAll"]} if before["countAll"] or prev else None,
        "deltaPercent": round((qolga - prev) / prev * 100, 1) if prev > 0 else None,
    }


# ------------------------------------------------------------------ people
def _people(caller: HrCaller, today: date) -> dict:
    from hrapp.apps.hr.grafik import _left_on, _month_end, _month_starts, _ranked, NO_NAME

    people = list(caller.visible().select_related("department", "payroll_profile"))
    spans = [(p.hired_at, _left_on(p)) for p in people]
    staff = [p for p in people if p.status != EmployeeStatus.INACTIVE]
    month = today.replace(day=1)

    def on_staff(day: date) -> int:
        return sum(1 for hired, left in spans if (hired is None or hired <= day) and (left is None or left >= day))

    series = [{"monthStart": s.isoformat(), "headcount": on_staff(min(_month_end(s), today))} for s in _month_starts(today, 6)]
    joined = sum(1 for hired, _ in spans if hired is not None and month <= hired <= today)
    left = sum(1 for _, gone in spans if gone is not None and month <= gone <= today)
    before = on_staff(month - timedelta(days=1))
    statuses = Counter(p.status for p in staff)
    return {
        "total": len(staff), "joined": joined, "left": left,
        "monthStartTotal": before,
        "deltaPercent": round((len(staff) - before) / before * 100, 1) if before > 0 else None,
        "onProbation": statuses.get(EmployeeStatus.PROBATION, 0), "onLeave": statuses.get(EmployeeStatus.ON_LEAVE, 0),
        "onboarding": statuses.get(EmployeeStatus.ONBOARDING, 0), "offboarding": statuses.get(EmployeeStatus.OFFBOARDING, 0),
        "byDepartment": _ranked(Counter(p.department.name if p.department else NO_NAME for p in staff), top=6),
        "months": series,
    }


@methods("GET")
@requires("hr.pages")
def bosh(request: HttpRequest) -> HttpResponse:
    try:
        caller, person, today = hr_caller(request), request.person, _today()
        can = _can(person)
        return answer({
            "asOf": today.isoformat(),
            "scope": "ALL" if _wide(caller) else caller.scope,
            "can": can,
            "setup": _setup(can),
            "today": _today_rows(caller, person, can, today),
            "money": _money(caller, can, today),
            "people": _people(caller, today),
        })
    except HrError as exc:
        return refused(exc)
