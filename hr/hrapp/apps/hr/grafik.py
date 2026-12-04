"""/api/hr/grafik/<block> — the numbers behind the web cabinet's charts (owner 26.11: «chiroyli, yumshoq grafiklar»).

The server counts, the page only draws: every number here is a count or a sum the page puts on an axis as it is. Read
only, nothing is written. Each block takes its own section's view permission and keeps the caller's scope (ALL / TEAM /
SELF), so a manager sees the charts of their team and an employee their own. Names of people never leave here: only
counts by month, day, branch, department, stage or source. These are the web's charts; the bots' statistics are their
own module and are not read or changed here.

Blocks:
    xodimlar   hr.pages                staff at each month's end, joined and left by month; by branch, department, status
    davomat    hr.attendance.view      late and absent by day (last 30 days) and by department
    yollash    hr.recruitment.view     candidates by stage, applications by month, sources, open vacancies
    darslar    hr.checklists.view      lessons by department: passed, failed, being taught, waiting; average score
    ishhaqi    hr.payroll.view | hr.payroll_finance.view
                                       the payroll sheet's «Qoʻlga» total by month (closed or still open) and this month by
                                       branch — the same sheet.sheet() the payroll page shows, so it matches to the som
"""

from __future__ import annotations

from collections import Counter, defaultdict
from datetime import date, timedelta
from typing import Callable, Dict, List, Optional, Tuple

from django.db.models import Count
from django.http import HttpRequest, HttpResponse

from hrapp.apps.accounts.access import forbidden, requires
from hrapp.apps.core.http import answer, methods
from hrapp.apps.hr.access import HrCaller, HrError, hr_caller, refused
from hrapp.apps.hr.core.models import EmployeeStatus

NO_NAME = "—"


def _today() -> date:
    from hrapp.apps.hr.core_views import _today as company_today
    return company_today()


def _month_starts(today: date, count: int) -> List[date]:
    """The first days of the last `count` months, oldest first, this month last."""
    year, month, out = today.year, today.month, []
    for _ in range(count):
        out.append(date(year, month, 1))
        year, month = (year, month - 1) if month > 1 else (year - 1, 12)
    return list(reversed(out))


def _month_end(start: date) -> date:
    nxt = date(start.year + (start.month == 12), start.month % 12 + 1, 1)
    return nxt - timedelta(days=1)


def _months_param(request: HttpRequest, default: int, allowed: Tuple[int, ...]) -> int:
    raw = (request.GET.get("months") or "").strip()
    if not raw:
        return default
    if not raw.isdigit() or int(raw) not in allowed:
        raise HrError("unknown months", "validation", 400, {"months": " | ".join(str(a) for a in allowed)})
    return int(raw)


def _ranked(counter: Counter, top: int = 8) -> List[dict]:
    """[{name, count}] largest first; past `top` the rest fold into one «other» row (key other) — never a 9th colour."""
    rows = sorted(counter.items(), key=lambda kv: (-kv[1], kv[0]))
    head = [{"name": name, "count": n} for name, n in rows[:top]]
    rest = sum(n for _, n in rows[top:])
    if rest:
        head.append({"name": "", "other": True, "count": rest})
    return head


# ------------------------------------------------------------------ staff
def _left_on(profile) -> Optional[date]:
    """When a person left: the payroll card's last working day, else (left without one) the day the record last
    changed. None while they are on the staff."""
    pp = getattr(profile, "payroll_profile", None)
    last = getattr(pp, "last_working_date", None) if pp is not None else None
    if last is not None:
        return last
    if profile.status == EmployeeStatus.INACTIVE:
        return profile.updated_at.date() if profile.updated_at else None
    return None


def xodimlar(request: HttpRequest, caller: HrCaller) -> dict:
    today = _today()
    months = _months_param(request, 12, (6, 12, 24))
    people = list(caller.visible().select_related("office", "department", "payroll_profile"))
    spans = [(p.hired_at, _left_on(p)) for p in people]
    series = []
    for start in _month_starts(today, months):
        end = min(_month_end(start), today)
        on_staff = sum(1 for hired, left in spans if (hired is None or hired <= end) and (left is None or left >= end))
        joined = sum(1 for hired, _ in spans if hired is not None and start <= hired <= end)
        gone = sum(1 for _, left in spans if left is not None and start <= left <= end)
        series.append({"monthStart": start.isoformat(), "headcount": on_staff, "joined": joined, "left": gone})
    staff = [p for p in people if p.status != EmployeeStatus.INACTIVE]
    return {
        "asOf": today.isoformat(), "total": len(staff),
        "months": series,
        "byOffice": _ranked(Counter(p.office.name if p.office else NO_NAME for p in staff)),
        "byDepartment": _ranked(Counter(p.department.name if p.department else NO_NAME for p in staff)),
        "byStatus": [{"key": key, "count": n} for key, n in
                     sorted(Counter(p.status for p in staff).items(), key=lambda kv: -kv[1])],
    }


# ------------------------------------------------------------------ attendance
def davomat(request: HttpRequest, caller: HrCaller) -> dict:
    from hrapp.apps.hr.attendance.models import AttendanceRecord, RecordKind, RecordStatus

    today = _today()
    days = _months_param(request, 30, (14, 30, 60, 90))
    since = today - timedelta(days=days - 1)
    rows = (AttendanceRecord.objects
            .filter(employee__in=caller.visible(), work_date__gte=since, work_date__lte=today)
            .exclude(status=RecordStatus.REJECTED)
            .values("work_date", "kind", "employee__department__name")
            .annotate(n=Count("id")))
    by_day: Dict[date, Counter] = defaultdict(Counter)
    by_dep: Dict[str, Counter] = defaultdict(Counter)
    for r in rows:
        by_day[r["work_date"]][r["kind"]] += r["n"]
        by_dep[r["employee__department__name"] or NO_NAME][r["kind"]] += r["n"]
    series = []
    for i in range(days):
        d = since + timedelta(days=i)
        c = by_day.get(d, Counter())
        series.append({"date": d.isoformat(), "onTime": c[RecordKind.ON_TIME], "late": c[RecordKind.LATE],
                       "absent": c[RecordKind.ABSENT]})
    deps = [{"name": name, "onTime": c[RecordKind.ON_TIME], "late": c[RecordKind.LATE], "absent": c[RecordKind.ABSENT]}
            for name, c in by_dep.items()]
    deps.sort(key=lambda d: (-(d["late"] + d["absent"]), d["name"]))
    worked = sum(d["onTime"] + d["late"] for d in series)
    late = sum(d["late"] for d in series)
    return {"asOf": today.isoformat(), "since": since.isoformat(), "days": series, "byDepartment": deps[:10],
            "totals": {"onTime": sum(d["onTime"] for d in series), "late": late, "absent": sum(d["absent"] for d in series),
                       "latePercent": round(late / worked * 100, 1) if worked else None},
            "hasData": bool(by_day)}


# ------------------------------------------------------------------ hiring
def yollash(request: HttpRequest, caller: HrCaller) -> dict:
    from hrapp.apps.hr.recruitment.models import Candidate, Job, JobStatus, RecruitmentStage, StageKind

    today = _today()
    months = _months_param(request, 6, (3, 6, 12))
    on_jobs = Candidate.objects.filter(job__isnull=False)
    per_stage = dict(on_jobs.values_list("stage_id").annotate(n=Count("id")))
    stages = [{"name": s.name, "kind": s.kind, "count": per_stage.get(s.id, 0)}
              for s in RecruitmentStage.objects.order_by("sort_order", "id")]
    rejected = sum(s["count"] for s in stages if s["kind"] == StageKind.REJECTED)
    stages = [s for s in stages if s["kind"] != StageKind.REJECTED]
    first = _month_starts(today, months)[0]
    applied = Counter(d.replace(day=1) for d in on_jobs.filter(applied_at__gte=first).values_list("applied_at", flat=True))
    sources: Counter = Counter()
    for tag, origin in Candidate.objects.values_list("source__name", "card__origin"):
        sources[tag or (origin or "").upper() or ""] += 1
    open_jobs = list(Job.objects.filter(status=JobStatus.ACTIVE).annotate(n=Count("candidates")).order_by("-n", "title"))
    return {
        "asOf": today.isoformat(),
        "stages": stages, "rejected": rejected, "total": sum(per_stage.values()),
        "months": [{"monthStart": m.isoformat(), "count": applied.get(m, 0)} for m in _month_starts(today, months)],
        "sources": _ranked(sources, top=6),
        "jobs": [{"title": j.title, "candidates": j.n, "places": j.quantity} for j in open_jobs[:8]],
        "openJobs": len(open_jobs), "openPlaces": sum(j.quantity for j in open_jobs),
        "reserve": Candidate.objects.filter(job__isnull=True).count(),
    }


# ------------------------------------------------------------------ lessons
def darslar(request: HttpRequest, caller: HrCaller) -> dict:
    from hrapp.apps.hr.onboarding.models import Lesson, LessonStatus

    rows = (Lesson.objects.filter(employee__in=caller.visible()).exclude(status=LessonStatus.CANCELLED)
            .values("employee__department__name", "status", "passed", "score"))
    by_dep: Dict[str, Counter] = defaultdict(Counter)
    scores: List[int] = []
    for r in rows:
        c = by_dep[r["employee__department__name"] or NO_NAME]
        if r["status"] == LessonStatus.DONE:
            c["passed" if r["passed"] else "failed"] += 1
            if r["score"] is not None:
                scores.append(r["score"])
        elif r["status"] == LessonStatus.WAITING:
            c["waiting"] += 1
        else:
            c["inProgress"] += 1
    deps = [{"name": name, "passed": c["passed"], "failed": c["failed"], "inProgress": c["inProgress"],
             "waiting": c["waiting"], "total": sum(c.values())} for name, c in by_dep.items()]
    deps.sort(key=lambda d: (-d["total"], d["name"]))
    total = Counter()
    for d in deps:
        total.update({k: d[k] for k in ("passed", "failed", "inProgress", "waiting", "total")})
    return {"asOf": _today().isoformat(), "byDepartment": deps[:10],
            "totals": {k: total.get(k, 0) for k in ("passed", "failed", "inProgress", "waiting", "total")},
            "averageScore": round(sum(scores) / len(scores)) if scores else None}


# ------------------------------------------------------------------ payroll
def ishhaqi(request: HttpRequest, caller: HrCaller) -> dict:
    from hrapp.apps.hr.payroll import sheet

    today = _today()
    months = _months_param(request, 6, (3, 6, 12))
    series = []
    current = None
    for start in _month_starts(today, months):
        s = sheet.sheet(caller, start)
        total = int(s["totals"].get("qolga") or 0)
        series.append({"monthStart": start.isoformat(), "total": total, "count": s["countAll"], "status": s["status"]})
        current = s
    while series and series[0]["count"] == 0 and series[0]["status"] != "CLOSED":       # months before anyone was paid
        series.pop(0)
    by_filial = []
    if current is not None:
        by_filial = sorted(({"name": g["name"], "count": g["count"], "total": int(g["totals"].get("qolga") or 0)}
                            for g in current["byFilial"]), key=lambda g: -g["total"])
    return {"asOf": today.isoformat(), "months": series, "byFilial": by_filial,
            "month": today.replace(day=1).isoformat()}


BLOCKS: Dict[str, Tuple[Tuple[str, ...], Callable[[HttpRequest, HrCaller], dict]]] = {
    "xodimlar": (("hr.pages",), xodimlar),
    "davomat": (("hr.attendance.view",), davomat),
    "yollash": (("hr.recruitment.view",), yollash),
    "darslar": (("hr.checklists.view",), darslar),
    "ishhaqi": (("hr.payroll.view", "hr.payroll_finance.view"), ishhaqi),
}


@methods("GET")
@requires(None)
def grafik(request: HttpRequest, block: str) -> HttpResponse:
    entry = BLOCKS.get(block)
    if entry is None:
        return answer({"error": "not found", "code": "not_found"}, 404)
    permissions, handler = entry
    if not any(request.person.can(p) for p in permissions):
        return forbidden(request, permissions[0])
    try:
        return answer(handler(request, hr_caller(request)))
    except HrError as exc:
        return refused(exc)
