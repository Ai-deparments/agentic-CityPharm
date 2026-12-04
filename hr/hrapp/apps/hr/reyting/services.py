"""The rating page's answers (frontend-hr → Xodimlar → Reyting): every person of the month the caller may see, with a
score per axis the caller may see (registry.axes_for), their total and its grade. Read only: nothing is written.

Who: the caller's scope (HrCaller.visible — ALL, TEAM, SELF; another branch or team outside it is simply not there,
one person outside it answers 404). Which axes: each needs its module's permission; money (salary, fines, sales) only
hr.payroll.view. A caller who may see no axis at all is refused (403). People of the month: those the payroll sheet
counts for it (working, hired by its end, not gone before it began).
"""

from __future__ import annotations

from datetime import date
from typing import Any, Callable, Dict, List, Optional

from hrapp.apps.hr.access import HrCaller, HrError
from hrapp.apps.hr.core.models import EmployeeProfile
from hrapp.apps.hr.payroll import sheet

from .registry import Axis, Context, Result, axes_for, grade, total

SORTS = ("score", "-score", "name")
RELATED = ("office", "department", "job_title", "work_schedule", "payroll_profile")


def _today() -> date:
    from hrapp.runtime.clock import company_today
    return date.fromisoformat(company_today())


def _month(params: Any) -> date:
    value = (params.get("month") or "").strip() if params is not None else ""
    return sheet.parse_month(value) if value else _today().replace(day=1)


def _axes(can: Callable[[str], bool]) -> List[Axis]:
    axes = axes_for(can)
    if not axes:
        raise HrError("no rating axis is open to this account", "forbidden", 403)
    return axes


def _scores(ctx: Context, axes: List[Axis]) -> Dict[int, Dict[str, Result]]:
    out: Dict[int, Dict[str, Result]] = {i: {} for i in ctx.ids}
    for a in axes:
        got = a.collect(ctx)
        for emp_id in ctx.ids:
            out[emp_id][a.key] = got.get(emp_id) or Result("no_data")
    return out


def _person(e: EmployeeProfile, results: Dict[str, Result], axes: List[Axis]) -> dict:
    score = total(results, axes)
    return {
        "id": e.id, "ref": e.legacy_id or str(e.id), "name": e.full_name,
        "job": e.job_title.name if e.job_title_id else "",
        "office": e.office.name if e.office_id else "", "officeId": e.office_id,
        "department": e.department.name if e.department_id else "", "departmentId": e.department_id,
        "avatarUrl": e.avatar_url or "", "hiredAt": e.hired_at.isoformat() if e.hired_at else None, "status": e.status,
        "score": score, "grade": grade(score),
        "counted": sum(1 for a in axes if a.scored and results[a.key].status == "ok"),
        "axes": {a.key: results[a.key].json() for a in axes},
    }


def _head(month: date, axes: List[Axis]) -> dict:
    return {"month": month.strftime("%Y-%m"), "label": sheet.month_label(month), "today": _today().isoformat(),
            "axes": [a.meta() for a in axes]}


def _int(params: Any, key: str) -> Optional[int]:
    text = (params.get(key) or "").strip()
    if not text:
        return None
    if not text.isdigit() or len(text) > 18:
        raise HrError(f"{key}: a number", "validation", 400, {key: "format"})
    return int(text)


def rating(caller: HrCaller, can: Callable[[str], bool], params: Any) -> dict:
    """GET reyting?month=YYYY-MM&office=<id>&department=<id>&q=<name>&sort=score|-score|name"""
    month = _month(params)
    axes = _axes(can)
    sort = (params.get("sort") or "score").strip()
    if sort not in SORTS:
        raise HrError("sort: score | -score | name", "validation", 400, {"sort": "choice"})
    visible = set(caller.visible().values_list("id", flat=True))
    everyone = [e for e in sheet._employees(month) if e.id in visible]
    office, department = _int(params, "office"), _int(params, "department")
    query = " ".join((params.get("q") or "").lower().split())
    people = [e for e in everyone
              if (office is None or e.office_id == office) and (department is None or e.department_id == department)
              and (not query or query in e.full_name.lower())]
    ctx = Context(month=month, end=sheet.month_end(month), today=_today(), people=people, scope=visible)
    scores = _scores(ctx, axes)
    rows = [_person(e, scores[e.id], axes) for e in people]
    if sort == "name":
        rows.sort(key=lambda r: r["name"].lower())
    else:                       # people with no score at all go last either way
        sign = -1 if sort == "score" else 1
        rows.sort(key=lambda r: (r["score"] is None, sign * (r["score"] or 0), r["name"].lower()))
    offices = sorted({(e.office_id, e.office.name) for e in everyone if e.office_id}, key=lambda x: x[1])
    departments = sorted({(e.department_id, e.department.name) for e in everyone if e.department_id}, key=lambda x: x[1])
    graded = [r["grade"] for r in rows if r["grade"]]
    return dict(_head(month, axes), people=rows, count=len(rows), countAll=len(everyone),
                grades={g: graded.count(g) for g in ("alo", "yaxshi", "orta", "past")},
                noScore=sum(1 for r in rows if r["score"] is None),
                options={"offices": [{"id": i, "name": n} for i, n in offices],
                         "departments": [{"id": i, "name": n} for i, n in departments]})


def one(caller: HrCaller, can: Callable[[str], bool], ref: str, params: Any) -> dict:
    """GET reyting/<ref>?month=YYYY-MM — one person (numeric id or legacy id) in the caller's scope, else 404."""
    month = _month(params)
    axes = _axes(can)
    qs = caller.visible().select_related(*RELATED)
    ref = str(ref)
    if ref.isdigit() and len(ref) <= 18:
        e = qs.filter(id=int(ref)).first()
    else:
        e = qs.filter(legacy_id=ref).first()
    if e is None:
        raise HrError("employee not found", "not_found", 404)
    ctx = Context(month=month, end=sheet.month_end(month), today=_today(), people=[e],
                  scope=set(caller.visible().values_list("id", flat=True)))
    return dict(_head(month, axes), person=_person(e, _scores(ctx, axes)[e.id], axes))
