"""HR statistics for HR's leadership in one call (2026-11-26, the owner: «HR агент должен уметь давать ПОЛНУЮ статистику
руководству HR: сотрудники, вакансии, уроки»): `hr_stats` with a section, a period and filters — one general tool, not a
tool per number.

Every number is counted HERE, in code, from the HR tables (the model only retells it):
- staff (xodimlar): headcount by status / filial / department / job, hired and left in the period, turnover, probation
  ending, attendance of the period (with the attendance right), the month's payroll fund from the pay sheet (ONLY with
  the payroll right — without it no sum at all);
- vacancies (vakansiyalar): open / paused / closed, per vacancy its candidates on every stage, conversion to hire, days
  open and days to the first hire, sources (candidate bot, the recruiter's Telegram account, hh, added by HR),
  interviews of the period — counts only, never a candidate's name or contact;
- lessons (darslar): lesson materials, who was assigned, passed / weak / in progress / not started, average score and
  progress, overdue lessons, per course, per department and per person.

Rights are the cabinet's (cabinet.access: the owner, HR / finance approvers, HR web accounts with the page's permission
hr.personal_info / hr.recruitment / hr.checklists / hr.attendance / hr.payroll .view, within their scope ALL / TEAM /
SELF), checked for each section separately from who asked; a section the asker may not see comes back as `hidden`.
Read only: the provider runs it inside cabinet.read_only().
"""

from __future__ import annotations

import json
from datetime import date, datetime, time, timedelta
from typing import Any, Dict, Iterable, List, Optional, Tuple

from django.db import transaction

SECTIONS = {
    "staff": "staff", "xodim": "staff", "xodimlar": "staff", "сотрудники": "staff", "employees": "staff",
    "vacancies": "vacancies", "vakansiya": "vacancies", "vakansiyalar": "vacancies", "вакансии": "vacancies",
    "recruitment": "vacancies", "najm": "vacancies", "найм": "vacancies",
    "lessons": "lessons", "dars": "lessons", "darslar": "lessons", "уроки": "lessons", "onboarding": "lessons",
    "обучение": "lessons", "oqitish": "lessons",
}
ALL = ("staff", "vacancies", "lessons")
DEPARTMENT_CAP = 20                   # departments in a by-department list (the rest summed as «others»)
LIST_CAP = 15                         # names in one list (people on probation, overdue lessons…), the count is always whole
VACANCY_CAP = 15
WAITING_DAYS = 2                      # a lesson not delivered this many days after it was given counts as overdue
PROBATION_DAYS = 90                   # the default probation (3 months, the Labour Code's usual maximum)
PROBATION_SOON = 14                   # «ending soon»: within this many days
ANSWER_CHARS = 15000                  # the whole answer (the engine cuts what the model reads at 20 000)
HOW_TO_ANSWER = ("Retell these numbers exactly (never recount); answer in the asker's language, at most 30 lines: first "
                 "the problems (signals), then the conclusion and the key numbers. A section marked hidden: say the "
                 "person has no right to it. No data = say so.")
SOURCES = {"BOT": "bot", "TELEGRAM": "tg_recruiter", "HH": "hh", "MANUAL": "hr_manual"}


# ------------------------------------------------------------------ period
def _db() -> str:
    """The database the cabinet's read-only transaction is on (cabinet.read_only)."""
    from django.db import router

    from hrapp.apps.hr.core.models import EmployeeProfile
    return router.db_for_write(EmployeeProfile) or "default"


def _today() -> date:
    from hrapp.apps.hr.attendance import services as svc
    return svc.today_in(svc.company_zone_name())


def _zone():
    from hrapp.apps.hr.attendance import services as svc
    return svc.zone(svc.company_zone_name())


def _month_end(d: date) -> date:
    nxt = (d.replace(day=28) + timedelta(days=4)).replace(day=1)
    return nxt - timedelta(days=1)


def _key(text: Any) -> str:
    t = str(text or "").strip().lower()
    for a in "'ʻʼ’‘`´":
        t = t.replace(a, "")
    return t.replace(" ", "_").replace("-", "_")


DAY_WORDS = {"kun", "kunlik", "day", "days", "дн", "дня", "дней", "день", "последние"}
PERIODS = {
    "today": "today", "bugun": "today", "сегодня": "today",
    "yesterday": "yesterday", "kecha": "yesterday", "вчера": "yesterday",
    "week": "week", "hafta": "week", "bu_hafta": "week", "неделя": "week", "эта_неделя": "week",
    "last_week": "last_week", "otgan_hafta": "last_week", "прошлая_неделя": "last_week",
    "month": "month", "oy": "month", "bu_oy": "month", "месяц": "month", "этот_месяц": "month",
    "last_month": "last_month", "otgan_oy": "last_month", "прошлый_месяц": "last_month",
    "year": "year", "yil": "year", "bu_yil": "year", "год": "year",
}


def period_of(period: Any = "", date_from: Any = "", date_to: Any = "", today: Optional[date] = None) -> Dict[str, Any]:
    """(from, to, label) of the asked period: own dates win; then a word (bugun / hafta / oy / otgan_oy / yil…, ru and
    en too), a month YYYY-MM or a number of days; default this month to today. → {from, to, label} | {error}."""
    today = today or _today()
    if str(date_from or "").strip() or str(date_to or "").strip():
        try:
            end = date.fromisoformat(str(date_to)[:10]) if str(date_to or "").strip() else today
            start = date.fromisoformat(str(date_from)[:10]) if str(date_from or "").strip() else end.replace(day=1)
        except ValueError:
            return {"error": "Dates as YYYY-MM-DD."}
        if end < start:
            start, end = end, start
        return {"from": start, "to": end, "label": "dates"}
    raw = str(period or "").strip()
    word = PERIODS.get(_key(raw), "")
    if not raw or word == "month":
        return {"from": today.replace(day=1), "to": today, "label": "month"}
    if word == "today":
        return {"from": today, "to": today, "label": "today"}
    if word == "yesterday":
        y = today - timedelta(days=1)
        return {"from": y, "to": y, "label": "yesterday"}
    if word == "week":
        return {"from": today - timedelta(days=today.weekday()), "to": today, "label": "week"}
    if word == "last_week":
        monday = today - timedelta(days=today.weekday() + 7)
        return {"from": monday, "to": monday + timedelta(days=6), "label": "last_week"}
    if word == "last_month":
        last = today.replace(day=1) - timedelta(days=1)
        return {"from": last.replace(day=1), "to": last, "label": "last_month"}
    if word == "year":
        return {"from": today.replace(month=1, day=1), "to": today, "label": "year"}
    if len(raw) == 7 and raw[4] == "-":
        try:
            first = date(int(raw[:4]), int(raw[5:7]), 1)
        except ValueError:
            return {"error": "A month as YYYY-MM."}
        return {"from": first, "to": min(_month_end(first), today) if first <= today else _month_end(first),
                "label": raw}
    words = raw.lower().split()
    if words and words[0].isdigit() and len(words[0]) <= 3 and int(words[0]) > 0 and \
            all(w in DAY_WORDS for w in words[1:]):
        n = int(words[0])
        return {"from": today - timedelta(days=n - 1), "to": today, "label": f"last_{n}_days"}
    return {"error": f"Unknown period {raw!r}: bugun, kecha, hafta, otgan_hafta, oy, otgan_oy, yil, YYYY-MM, a number "
                     "of days, or date_from / date_to."}


def _span(start: date, end: date) -> Tuple[datetime, datetime]:
    """The period as aware datetimes on the company's clock: [start 00:00, end+1 00:00)."""
    tz = _zone()
    return (datetime.combine(start, time.min, tzinfo=tz), datetime.combine(end + timedelta(days=1), time.min, tzinfo=tz))


# ------------------------------------------------------------------ helpers
def _count(items: Iterable[Any]) -> Dict[str, int]:
    out: Dict[str, int] = {}
    for k in items:
        k = k or "—"
        out[k] = out.get(k, 0) + 1
    return dict(sorted(out.items(), key=lambda kv: (-kv[1], kv[0])))


def _capped(counts: Dict[str, int], cap: int = DEPARTMENT_CAP) -> Dict[str, int]:
    items = list(counts.items())
    if len(items) <= cap:
        return counts
    out = dict(items[:cap])
    out["others"] = sum(n for _, n in items[cap:])
    return out


def _pct(part: float, whole: float) -> Optional[float]:
    return round(100.0 * part / whole, 1) if whole else None


def _avg(values: List[float]) -> Optional[float]:
    return round(sum(values) / len(values), 1) if values else None


def _names(people: List[Dict[str, Any]], cap: int = LIST_CAP) -> Dict[str, Any]:
    out: Dict[str, Any] = {"count": len(people), "people": people[:cap]}
    if len(people) > cap:
        out["note"] = f"first {cap} of {len(people)}"
    return out


def _pick(cabinet: Any, options: List[str], wanted: Any, what: str) -> Dict[str, Any]:
    got = cabinet.pick(sorted({o for o in options if o}), wanted)
    if "error" in got:
        return {"error": f"{what}: {got['error']}", f"{what}_options": got["options"][:40]}
    return got


def _iso(v: Any) -> Optional[str]:
    return v.isoformat() if hasattr(v, "isoformat") else (str(v) if v else None)


# ------------------------------------------------------------------ staff
def _profiles(acc: Any, filial: str, department: str, cabinet: Any):
    """The asker's employees, narrowed to a filial / department as the person named them. → (queryset, chosen) | error."""
    qs = acc.profiles().select_related("employee", "department", "job_title", "office", "payroll_profile")
    chosen: Dict[str, str] = {}
    if str(filial or "").strip():
        got = _pick(cabinet, [p.office.name for p in qs if p.office_id], filial, "filial")
        if "error" in got:
            return got, chosen
        qs, chosen["filial"] = qs.filter(office__name=got["value"]), got["value"]
    if str(department or "").strip():
        got = _pick(cabinet, [p.department.name for p in qs if p.department_id], department, "department")
        if "error" in got:
            return got, chosen
        qs, chosen["department"] = qs.filter(department__name=got["value"]), got["value"]
    return qs, chosen


def _left_on(p: Any) -> Optional[date]:
    """The day someone left: the staff list's end date, else the payroll profile's last working day."""
    end = getattr(getattr(p, "employee", None), "end_date", None)
    if end:
        return end
    prof = getattr(p, "payroll_profile", None) if hasattr(p, "payroll_profile") else None
    return getattr(prof, "last_working_date", None) if prof is not None else None


def _hired_on(p: Any) -> Optional[date]:
    return p.hired_at or getattr(getattr(p, "employee", None), "start_date", None)


def staff(acc: Any, start: date, end: date, filial: str = "", department: str = "", cabinet: Any = None,
          probation_days: int = PROBATION_DAYS, today: Optional[date] = None) -> Dict[str, Any]:
    today = today or _today()
    qs, chosen = _profiles(acc, filial, department, cabinet)
    if isinstance(qs, dict):
        return qs
    people = list(qs)
    working = [p for p in people if p.status != "INACTIVE"]
    left_all = [p for p in people if p.status == "INACTIVE"]
    hired = [p for p in people if _hired_on(p) and start <= _hired_on(p) <= end]
    left = [p for p in left_all if _left_on(p) and start <= _left_on(p) <= end]
    # headcount at the period's start: everyone hired before it and not gone before it
    at_start = sum(1 for p in people if (not _hired_on(p) or _hired_on(p) < start)
                   and not (p.status == "INACTIVE" and (_left_on(p) is None or _left_on(p) < start)))
    at_end = sum(1 for p in people if (not _hired_on(p) or _hired_on(p) <= end)
                 and not (p.status == "INACTIVE" and (_left_on(p) is None or _left_on(p) <= end)))
    avg_headcount = (at_start + at_end) / 2
    by_job = _count(p.job_title.name if p.job_title_id else None for p in working)
    probation_rows, soon, over = [], [], []
    for p in working:
        if p.status != "PROBATION":
            continue
        h = _hired_on(p)
        ends = h + timedelta(days=probation_days) if h else None
        row = {"name": p.full_name, "department": p.department.name if p.department_id else None,
               "hired": _iso(h), "probation_ends": _iso(ends),
               "days_left": (ends - today).days if ends else None}
        probation_rows.append(row)
        if ends is not None and ends < today:
            over.append(row)
        elif ends is not None and (ends - today).days <= PROBATION_SOON:
            soon.append(row)
    out: Dict[str, Any] = {
        "filters": chosen or None,
        "headcount": len(working),
        "by_status": _count(p.status for p in working),
        "left_total_inactive": len(left_all),
        "by_filial": _count(p.office.name if p.office_id else None for p in working),
        "by_department": _capped(_count(p.department.name if p.department_id else None for p in working)),
        "by_job": dict(list(by_job.items())[:15]),
        "hired_in_period": _names([{"name": p.full_name, "hired": _iso(_hired_on(p)),
                                    "department": p.department.name if p.department_id else None}
                                   for p in sorted(hired, key=lambda x: _hired_on(x))]),
        "left_in_period": _names([{"name": p.full_name, "left": _iso(_left_on(p)),
                                   "department": p.department.name if p.department_id else None}
                                  for p in sorted(left, key=lambda x: _left_on(x))]),
        "turnover": {"left": len(left), "headcount_at_start": at_start, "headcount_at_end": at_end,
                     "avg_headcount": avg_headcount, "percent": _pct(len(left), avg_headcount),
                     "formula": "left in the period / ((headcount at start + at end) / 2) × 100"},
        "probation": {"on_probation": len(probation_rows), "days": probation_days,
                      "ending_within_14_days": _names(sorted(soon, key=lambda r: r["days_left"])),
                      "already_over_still_probation": _names(sorted(over, key=lambda r: r["days_left"])),
                      "note": ("probation end = hire date + days (no own end date is kept); "
                               "PROBATION people without a hire date are not in the lists")},
    }
    out["_ids"] = [p.id for p in working] + [p.id for p in left]
    return out


def attendance(ids: List[int], names: Dict[int, str], start: date, end: date) -> Dict[str, Any]:
    """The period's attendance records (the Davomat page's): day kinds, who was late / absent most."""
    from hrapp.apps.hr.attendance.models import AttendanceRecord
    days: Dict[str, int] = {"ON_TIME": 0, "LATE": 0, "ABSENT": 0, "ON_LEAVE": 0, "HOLIDAY": 0}
    late: Dict[int, int] = {}
    absent: Dict[int, int] = {}
    for emp_id, kind in (AttendanceRecord.objects.filter(work_date__range=(start, end), employee_id__in=ids)
                         .exclude(status="REJECTED").values_list("employee_id", "kind")):
        days[kind] = days.get(kind, 0) + 1
        if kind == "LATE":
            late[emp_id] = late.get(emp_id, 0) + 1
        elif kind == "ABSENT":
            absent[emp_id] = absent.get(emp_id, 0) + 1
    marked = sum(days.values()) - days.get("HOLIDAY", 0)
    worked = days["ON_TIME"] + days["LATE"]

    def top(d: Dict[int, int]) -> List[Dict[str, Any]]:
        return [{"name": names.get(i, str(i)), "days": n} for i, n in sorted(d.items(), key=lambda kv: (-kv[1], names.get(kv[0], "")))[:5]]

    out = {"day_records": days, "records_total": sum(days.values()),
           "late_share_pct": _pct(days["LATE"], worked), "absent_share_pct": _pct(days["ABSENT"], marked),
           "people_late": len(late), "people_absent": len(absent),
           "most_late": top(late), "most_absent": top(absent)}
    if not sum(days.values()):
        out["empty"] = "No attendance records in this period."
    return out


def payroll_fund(cabinet: Any, acc: Any, month: date, chosen: Dict[str, str]) -> Dict[str, Any]:
    """The month's pay fund (FOT) — the pay sheet's own totals (cabinet.pay_sheet, rows=false), never counted again."""
    got = cabinet.pay_sheet(acc, month.strftime("%Y-%m"), filial=chosen.get("filial", ""),
                            bolim=chosen.get("department", ""), rows=False)
    if "error" in got:
        return {"month": month.strftime("%Y-%m"), "error": got["error"]}
    t = got.get("totals") or {}
    keys = ("oklad", "oklad_davomat", "ushlanma", "bonus", "kpi", "karta", "naqd", "qolga")
    return {"month": got.get("month"), "status": got.get("status"), "currency": "UZS (so'm)", "people": got.get("people"),
            "totals": {k: t.get(k) for k in keys if k in t},
            "fot_main": "qolga (the pay sheet's «Qo'lga (jami)» total row)",
            "by_filial": [{"filial": g["filial"], "people": g["people"], "qolga": (g.get("totals") or {}).get("qolga")}
                          for g in got.get("by_filial") or []]}


# ------------------------------------------------------------------ vacancies
def vacancies(acc: Any, start: date, end: date, filial: str = "", department: str = "", cabinet: Any = None,
              today: Optional[date] = None) -> Dict[str, Any]:
    from django.db.models import Count

    from hrapp.apps.hr.recruitment import services as rs
    from hrapp.apps.hr.recruitment.models import Candidate, CandidateActivity, RecruitmentStage
    from hrapp.apps.hr.recruitment.yollash_models import CandidateCard, InterviewSession
    today = today or _today()
    t0, t1 = _span(start, end)
    jobs = list(rs.visible_jobs(cabinet.caller_of(acc), True).select_related("office_ref", "department_ref"))

    def office(j):
        return j.office or (j.office_ref.name if j.office_ref_id else "")

    def dept(j):
        return j.department or (j.department_ref.name if j.department_ref_id else "")

    chosen: Dict[str, str] = {}
    if str(filial or "").strip():
        got = _pick(cabinet, [office(j) for j in jobs], filial, "filial")
        if "error" in got:
            return got
        chosen["filial"] = got["value"]
        jobs = [j for j in jobs if office(j) == got["value"]]
    if str(department or "").strip():
        got = _pick(cabinet, [dept(j) for j in jobs], department, "department")
        if "error" in got:
            return got
        chosen["department"] = got["value"]
        jobs = [j for j in jobs if dept(j) == got["value"]]
    ids = [j.id for j in jobs]
    whole = not chosen                                    # the reserve belongs to no vacancy: only without filters
    stages = list(RecruitmentStage.objects.order_by("sort_order", "id"))
    stage_name = {s.id: s.name for s in stages}
    order = {s.id: i for i, s in enumerate(stages)}
    hired_stage = {s.id for s in stages if s.kind == "HIRED"}
    rejected_stage = {s.id for s in stages if s.kind == "REJECTED"}
    per_job: Dict[int, Dict[int, int]] = {}
    for job_id, stage_id, n in (Candidate.objects.filter(job_id__in=ids).values_list("job_id", "stage_id")
                                .annotate(n=Count("id")).order_by()):
        per_job.setdefault(job_id, {})[stage_id] = n
    first_hire: Dict[int, datetime] = {}
    for job_id, at in (CandidateActivity.objects.filter(job_id__in=ids, kind="STAGE_MOVED", to_stage__kind="HIRED")
                       .order_by("at").values_list("job_id", "at")):
        first_hire.setdefault(job_id, at)
    for job_id, at in (CandidateCard.objects.filter(candidate__job_id__in=ids, decision="HIRED", decided_at__isnull=False)
                       .order_by("decided_at").values_list("candidate__job_id", "decided_at")):
        if job_id not in first_hire or at < first_hire[job_id]:
            first_hire[job_id] = at
    interviewed = dict(InterviewSession.objects.filter(job_id__in=ids).values_list("job_id")
                       .annotate(n=Count("candidate_id", distinct=True)).order_by())
    rows, signals = [], []
    funnel: Dict[int, int] = {}
    for j in jobs:
        st = per_job.get(j.id, {})
        for sid, n in st.items():
            if j.status == "ACTIVE":
                funnel[sid] = funnel.get(sid, 0) + n
        total = sum(st.values())
        hired = sum(n for sid, n in st.items() if sid in hired_stage)
        created = j.created_at.astimezone(_zone()).date() if j.created_at else None
        fh = first_hire.get(j.id)
        row = {"title": j.title, "status": j.status, "department": dept(j) or None, "filial": office(j) or None,
               "needed": j.quantity, "created": _iso(created), "closing_date": _iso(j.closing_date),
               "days_open": (today - created).days if created and j.status == "ACTIVE" else None,
               "candidates": total, "interviewed": interviewed.get(j.id, 0), "hired": hired,
               "rejected": sum(n for sid, n in st.items() if sid in rejected_stage),
               "by_stage": {stage_name.get(sid, "—"): n for sid, n in sorted(st.items(), key=lambda kv: order.get(kv[0], 999))},
               "conversion_to_hire_pct": _pct(hired, total),
               "days_to_first_hire": (fh.astimezone(_zone()).date() - created).days if fh and created else None}
        if j.status == "CLOSED":
            row["closed_after_days_approx"] = (j.updated_at.astimezone(_zone()).date() - created).days if created and j.updated_at else None
        rows.append(row)
        if j.status == "ACTIVE":
            if j.closing_date and j.closing_date < today:
                signals.append(f"vacancy «{j.title}»: closing date {j.closing_date.isoformat()} passed, still open")
            if total == 0:
                signals.append(f"vacancy «{j.title}»: open {row['days_open']} days, no candidates")
            elif hired < j.quantity and row["days_open"] is not None and row["days_open"] > 30:
                signals.append(f"vacancy «{j.title}»: open {row['days_open']} days, hired {hired} of {j.quantity}")
    rows.sort(key=lambda r: ({"ACTIVE": 0, "UNACTIVE": 1, "CLOSED": 2}.get(r["status"], 3), r["created"] or ""))
    by_status = _count(j.status for j in jobs)
    cands = Candidate.objects.filter(job_id__in=ids)
    if whole:
        cands = Candidate.objects.filter(job_id__in=ids) | Candidate.objects.filter(job__isnull=True)
    added = cands.filter(applied_at__range=(start, end))

    def source(c: Any) -> str:
        card = getattr(c, "card", None) if hasattr(c, "card") else None
        if card is not None and card.origin in SOURCES:
            return SOURCES[card.origin]
        return (c.source.name if c.source_id else "other")

    added_list = list(added.select_related("card", "source"))
    sessions = InterviewSession.objects.filter(started_at__gte=t0, started_at__lt=t1)
    sessions = sessions.filter(job_id__in=ids) if not whole else sessions
    s_status = _count(sessions.values_list("status", flat=True))
    scores = [float(x) for x in CandidateCard.objects.filter(candidate__interviews__in=sessions, score__isnull=False)
              .distinct().values_list("score", flat=True)]
    moved = CandidateActivity.objects.filter(kind="STAGE_MOVED", at__gte=t0, at__lt=t1)
    moved = moved.filter(job_id__in=ids) if not whole else moved
    hired_p = set(moved.filter(to_stage__kind="HIRED").values_list("candidate_id", flat=True))
    hired_p |= set(CandidateCard.objects.filter(decision="HIRED", decided_at__gte=t0, decided_at__lt=t1,
                                                **({} if whole else {"candidate__job_id__in": ids}))
                   .values_list("candidate_id", flat=True))
    rejected_p = set(moved.filter(to_stage__kind="REJECTED").values_list("candidate_id", flat=True))
    rejected_p |= set(CandidateCard.objects.filter(decision="REJECTED", decided_at__gte=t0, decided_at__lt=t1,
                                                   **({} if whole else {"candidate__job_id__in": ids}))
                      .values_list("candidate_id", flat=True))
    new_jobs = sum(1 for j in jobs if j.created_at and t0 <= j.created_at < t1)
    open_jobs = [j for j in jobs if j.status == "ACTIVE"]
    out: Dict[str, Any] = {
        "filters": chosen or None,
        "vacancies": {"total": len(jobs), "by_status": by_status, "open": len(open_jobs),
                      "people_needed_on_open": sum(j.quantity for j in open_jobs),
                      "status_words": {"ACTIVE": "open", "UNACTIVE": "paused", "CLOSED": "closed"}},
        "open_vacancies_candidates_by_current_stage": [{"stage": s.name, "candidates": funnel.get(s.id, 0)} for s in stages],
        "period": {"new_vacancies": new_jobs, "candidates_added": len(added_list),
                   "sources_added": _count(source(c) for c in added_list),
                   "interviews_started": sum(s_status.values()), "interviews_by_status": s_status,
                   "interviewed_candidates_avg_card_score": _avg(scores), "hired": len(hired_p), "rejected": len(rejected_p)},
        "sources_all_time": _count(source(c) for c in cands.select_related("card", "source")),
        "source_words": {"bot": "candidate bot", "tg_recruiter": "the recruiter's Telegram account (channels, DMs)",
                         "hh": "hh.uz", "hr_manual": "added by HR", "other": "no source"},
        "vacancy_rows": rows[:VACANCY_CAP],
        "note": "counts only: no candidate's name or contact here (one candidate: hr_candidate)",
    }
    if whole:
        out["reserve"] = Candidate.objects.filter(job__isnull=True).count()
    if len(rows) > VACANCY_CAP:
        out["vacancy_rows_note"] = f"first {VACANCY_CAP} of {len(rows)} vacancies (open first); the totals are of all"
    if not jobs:
        out["empty"] = "No vacancies" + (" for these filters." if chosen else ".")
    out["_signals"] = signals
    return out


# ------------------------------------------------------------------ lessons
def _progress(lesson: Any, answered: int, questions: int) -> int:
    """0–100: done = 100; in the test = answered / questions; not yet in the test = 0."""
    if lesson.status == "done":
        return 100
    if lesson.status == "testing" and questions:
        return int(round(100 * answered / questions))
    return 0


def lessons(acc: Any, start: date, end: date, filial: str = "", department: str = "", who: str = "",
            cabinet: Any = None, now: Optional[datetime] = None) -> Dict[str, Any]:
    from hrapp.apps.hr.materials.models import AgentMaterial
    from hrapp.apps.hr.onboarding.models import Lesson, LessonQuestion
    from django.utils import timezone
    now = now or timezone.now()
    t0, t1 = _span(start, end)
    caller = cabinet.caller_of(acc)
    people, chosen = _profiles(acc, filial, department, cabinet)
    if isinstance(people, dict):
        return people
    people = people.filter(id__in=caller.visible().values("id"))
    if str(who or "").strip():
        from hrapp.apps.hr.agents import full
        found = list(full._find_profiles(acc, who).filter(id__in=people.values("id"))[:6])
        if not found:
            return {"error": f"No employee matches «{str(who)[:60]}» among those this person may see."}
        if len(found) > 1:
            return {"error": "Several people match: say which one", "matches": [p.full_name for p in found]}
        people, chosen["who"] = people.filter(id=found[0].id), found[0].full_name
    qs = list(Lesson.objects.filter(employee__in=people).select_related("employee", "employee__department")
              .order_by("employee_id", "-id"))
    counts: Dict[int, Dict[str, int]] = {}
    for lid, verdict in LessonQuestion.objects.filter(lesson__in=[x.id for x in qs]).values_list("lesson_id", "verdict"):
        c = counts.setdefault(lid, {"q": 0, "a": 0})
        c["q"] += 1
        c["a"] += 1 if verdict else 0
    latest: Dict[int, Any] = {}
    for x in qs:
        latest.setdefault(x.employee_id, x)

    def state(x: Any) -> str:
        if x.status == "done":
            return "no_score" if x.score is None else ("passed" if x.passed else "weak")
        return {"waiting": "not_started", "active": "in_progress", "testing": "in_progress"}.get(x.status, x.status)

    by_state = {"passed": 0, "weak": 0, "in_progress": 0, "not_started": 0, "cancelled": 0, "no_score": 0}
    for x in latest.values():
        by_state[state(x)] = by_state.get(state(x), 0) + 1
    live = [x for x in qs if x.status != "cancelled"]
    done = [x for x in qs if x.status == "done" and x.score is not None]
    progress = [_progress(x, counts.get(x.id, {}).get("a", 0), counts.get(x.id, {}).get("q", 0)) for x in live]
    overdue = []
    for x in qs:
        if x.employee.status == "INACTIVE":
            continue                      # someone who left: their unfinished lesson is not overdue work
        due, why = None, ""
        if x.status == "active" and x.ends_at and x.ends_at < now:
            due, why = x.ends_at, "study time over, test not started"
        elif x.status == "testing" and x.test_ends_at and x.test_ends_at < now:
            due, why = x.test_ends_at, "test time over, not finished"
        elif x.status == "waiting" and x.assigned_at and x.assigned_at + timedelta(days=WAITING_DAYS) < now:
            due, why = x.assigned_at + timedelta(days=WAITING_DAYS), \
                "not delivered" + (f" ({x.waiting_reason})" if x.waiting_reason else "")
        if due is not None:
            overdue.append({"name": x.employee.full_name, "title": x.title, "status": x.status,
                            "days_over": max(0, (now - due).days), "why": why})
    overdue.sort(key=lambda r: -r["days_over"])
    by_course: Dict[str, Dict[str, Any]] = {}
    for x in qs:
        g = by_course.setdefault(x.title, {"title": x.title, "assigned": 0, "passed": 0, "weak": 0, "in_progress": 0,
                                           "not_started": 0, "_scores": []})
        if x.status == "cancelled":
            continue
        g["assigned"] += 1
        s = state(x)
        if s in g:
            g[s] += 1
        if x.status == "done" and x.score is not None:
            g["_scores"].append(x.score)
    courses = []
    for g in sorted(by_course.values(), key=lambda g: (-g["assigned"], g["title"])):
        scores = g.pop("_scores")
        g["avg_score"] = _avg(scores)
        if g["assigned"]:
            courses.append(g)
    by_dep: Dict[str, Dict[str, Any]] = {}
    for x in latest.values():
        d = x.employee.department.name if x.employee.department_id else "—"
        g = by_dep.setdefault(d, {"department": d, "people": 0, "passed": 0, "weak": 0, "in_progress": 0,
                                  "not_started": 0, "_scores": []})
        g["people"] += 1
        s = state(x)
        if s in g:
            g[s] += 1
        if x.status == "done" and x.score is not None:
            g["_scores"].append(x.score)
    deps = []
    for g in sorted(by_dep.values(), key=lambda g: g["department"]):
        g["avg_score"] = _avg(g.pop("_scores"))
        deps.append(g)
    not_passed = [{"name": x.employee.full_name, "department": x.employee.department.name if x.employee.department_id else None,
                   "title": x.title, "state": state(x), "score": x.score}
                  for x in sorted(latest.values(), key=lambda x: (state(x), x.employee.full_name))
                  if state(x) in ("weak", "in_progress", "not_started")]
    period_done = [x for x in done if x.finished_at and t0 <= x.finished_at < t1]
    out: Dict[str, Any] = {
        "filters": chosen or None,
        "people_with_lessons": len(latest),
        "people_by_latest_lesson": by_state,
        "lessons": {"total": len(qs), "by_status": _count(x.status for x in qs),
                    "avg_score": _avg([x.score for x in done]), "pass_rate_pct": _pct(sum(1 for x in done if x.passed), len(done)),
                    "avg_progress_pct": _avg(progress),
                    "progress_formula": "per lesson: finished = 100, in the test = answered / questions, else 0"},
        "period": {"assigned": sum(1 for x in qs if x.assigned_at and t0 <= x.assigned_at < t1),
                   "finished": len(period_done), "passed": sum(1 for x in period_done if x.passed),
                   "weak": sum(1 for x in period_done if not x.passed), "avg_score": _avg([x.score for x in period_done])},
        "overdue": _names(overdue),
        "not_passed_latest": _names(not_passed, 20),
        "by_course": courses[:20],
        "by_department": deps[:DEPARTMENT_CAP],
        "state_words": {"passed": "passed the test", "weak": "finished below the pass mark",
                        "in_progress": "studying or in the test", "not_started": "assigned, not started (waiting)"},
    }
    if acc.principal is None or cabinet._can(acc.principal, "hr.settings.view"):   # owner / approver, or the Materials page right
        mats = AgentMaterial.objects.filter(active=True)
        out["materials"] = {"lesson_materials": mats.filter(kind="lesson").count(), "all_active": mats.count(),
                            "by_kind": _count(mats.values_list("kind", flat=True))}
    else:
        out["materials"] = {"hidden": "no materials right (hr.settings.view)"}
    if chosen.get("who"):
        out["person_lessons"] = [{"title": x.title, "status": x.status, "score": x.score, "passed": x.passed,
                                  "assigned": _iso(x.assigned_at), "finished": _iso(x.finished_at),
                                  "progress_pct": _progress(x, counts.get(x.id, {}).get("a", 0), counts.get(x.id, {}).get("q", 0))}
                                 for x in qs[:20]]
    if not qs:
        out["empty"] = "No lessons were given" + (" for these filters." if chosen else ".")
    sig = []
    if overdue:
        sig.append(f"{len(overdue)} lesson(s) overdue")
    if by_state["weak"]:
        sig.append(f"{by_state['weak']} people below the pass mark on their latest lesson")
    if by_state["not_started"]:
        sig.append(f"{by_state['not_started']} people have a lesson not started")
    out["_signals"] = sig
    return out


# ------------------------------------------------------------------ the one entry
def stats(cabinet: Any, asker: Optional[Dict[str, Any]], section: Any = "", period: Any = "", date_from: Any = "",
          date_to: Any = "", filial: Any = "", department: Any = "", who: Any = "",
          probation_days: int = PROBATION_DAYS) -> Dict[str, Any]:
    """HR's statistics for one call: the sections asked (empty / all = every one), each checked for the asker's right."""
    want = _key(section)
    if want in ("", "all", "hammasi", "barchasi", "всё", "все", "full", "toliq"):
        sections = list(ALL)
    elif want in SECTIONS:
        sections = [SECTIONS[want]]
    else:
        return {"error": f"Unknown section {section!r}: staff (xodimlar), vacancies (vakansiyalar), lessons (darslar) "
                         "or empty for all."}
    span = period_of(period, date_from, date_to)
    if "error" in span:
        return span
    start, end = span["from"], span["to"]
    out: Dict[str, Any] = {"period": {"from": start.isoformat(), "to": end.isoformat(), "label": span["label"]},
                           "filters_asked": {k: v for k, v in (("filial", filial), ("department", department),
                                                               ("who", who)) if str(v or "").strip()} or None}
    signals: List[str] = []
    refused = 0
    gate = {"staff": "staff", "vacancies": "recruitment", "lessons": "onboarding"}
    for name in sections:
        acc = cabinet.access(asker, gate[name])
        if isinstance(acc, dict):
            refused += 1
            out[name] = {"hidden": acc.get("error") or "not allowed", "refused": True}
            continue
        try:
            with transaction.atomic(using=_db()):    # a savepoint: a database error here never aborts the other sections
                part = _section(name, cabinet, asker, acc, start, end, filial, department, who, probation_days, signals)
        except Exception as exc:  # noqa: BLE001 — one section's failure never hides the others
            part = {"error": str(exc) or type(exc).__name__}
        out[name] = part
    if refused == len(sections):
        from hrapp.apps.hr.agents import full
        return full.refusal("This person may not see HR's statistics (only the owner, HR's and finance's approvers and "
                            "HR web accounts with the pages' permission, in a private chat). Say so plainly. Nothing "
                            "was read.")
    out["signals"] = signals
    return _fit(out)


def _fit(out: Dict[str, Any], limit: int = ANSWER_CHARS) -> Dict[str, Any]:
    """The answer the model reads is cut at 20 000 characters (runtime/engine.py): the problems and how to answer come
    first, and the longest lists are shortened (saying so) until the whole answer fits `limit`."""
    head = {"how_to_answer": HOW_TO_ANSWER, "signals": out.pop("signals", [])}
    out = {**head, **out}

    def size() -> int:
        return len(json.dumps(out, ensure_ascii=False, default=str))
    lists = [("vacancies", "vacancy_rows"), ("lessons", "by_course"), ("lessons", "not_passed_latest"),
             ("lessons", "overdue"), ("staff", "by_job"), ("lessons", "by_department"), ("staff", "hired_in_period"),
             ("staff", "left_in_period")]
    keep = 10
    while size() > limit and keep >= 0:
        for sec, key in lists:
            part = out.get(sec)
            if not isinstance(part, dict) or key not in part:
                continue
            v = part[key]
            if isinstance(v, list) and len(v) > keep:
                part[key] = v[:keep]
                part[key + "_note"] = f"shortened to {keep} to fit the answer; ask this section alone or with filters"
            elif isinstance(v, dict) and isinstance(v.get("people"), list) and len(v["people"]) > keep:
                v["people"] = v["people"][:keep]
                v["note"] = f"first {keep} of {v.get('count')}"
            elif isinstance(v, dict) and "people" not in v and len(v) > keep:
                part[key] = dict(list(v.items())[:keep])
            if size() <= limit:
                break
        keep -= 2
    if size() > limit:
        out["cut"] = "INCOMPLETE: the answer was too long; ask one section with filters"
    return out


def _section(name: str, cabinet: Any, asker: Any, acc: Any, start: date, end: date, filial: Any, department: Any,
             who: Any, probation_days: int, signals: List[str]) -> Dict[str, Any]:
    if name == "staff":
        part = staff(acc, start, end, str(filial or ""), str(department or ""), cabinet, probation_days)
        ids = part.pop("_ids", None)
        if "error" not in part:
            att = cabinet.access(asker, "attendance")
            if isinstance(att, dict):
                part["attendance"] = {"hidden": "no attendance right (hr.attendance.view)"}
            else:
                visible = set(att.profiles().values_list("id", flat=True))
                own = [i for i in ids if i in visible]
                from hrapp.apps.hr.core.models import EmployeeProfile
                names = {p.id: p.full_name for p in EmployeeProfile.objects.filter(id__in=own)}
                part["attendance"] = attendance(own, names, start, end)
            pay = cabinet.access(asker, "payroll")
            if isinstance(pay, dict):
                part["payroll_fund"] = {"hidden": "no payroll right: sums are not shown"}
            else:
                part["payroll_fund"] = payroll_fund(cabinet, pay, end.replace(day=1), part.get("filters") or {})
                if start.replace(day=1) != end.replace(day=1):
                    part["payroll_fund"]["note"] = ("the pay sheet of the period's last month only; other "
                                                    "months: hr_pay_sheet / hr_pay_months")
            over = part["probation"]["already_over_still_probation"]["count"]
            if over:
                signals.append(f"{over} people still PROBATION after {probation_days} days")
            soon = part["probation"]["ending_within_14_days"]["count"]
            if soon:
                signals.append(f"{soon} people's probation ends within 14 days: decide")
            if part["turnover"]["left"]:
                signals.append(f"{part['turnover']['left']} left in the period (turnover "
                               f"{part['turnover']['percent']}%)")
            a = part.get("attendance") or {}
            if a.get("people_late"):
                signals.append(f"{a['people_late']} people late at least once ({a['day_records']['LATE']} late days)")
    elif name == "vacancies":
        part = vacancies(acc, start, end, str(filial or ""), str(department or ""), cabinet)
        signals += part.pop("_signals", [])
    else:
        part = lessons(acc, start, end, str(filial or ""), str(department or ""), str(who or ""), cabinet)
        signals += part.pop("_signals", [])
    return part
