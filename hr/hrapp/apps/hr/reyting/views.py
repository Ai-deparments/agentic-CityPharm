"""/api/hr/reyting — the employees' rating cards (read only).

    GET reyting?month=YYYY-MM&office=<id>&department=<id>&q=<name>&sort=score|-score|name   every card of the month
    GET reyting/<ref>?month=YYYY-MM                                                          one person (id or legacy id)

Needs hr.pages to reach, then at least one axis' permission (hr.attendance.view, hr.checklists.view, hr.time_off.view,
hr.payroll.view) or 403; money axes only with hr.payroll.view. The caller's scope decides who is there (another
person outside it: 404)."""

from __future__ import annotations

from django.http import HttpRequest, HttpResponse

from hrapp.apps.accounts.access import requires
from hrapp.apps.core.http import answer, methods
from hrapp.apps.hr.access import HrError, hr_caller, refused

from . import services


@methods("GET")
@requires("hr.pages")
def rating(request: HttpRequest) -> HttpResponse:
    try:
        return answer(services.rating(hr_caller(request), request.person.can, request.GET))   # type: ignore[attr-defined]
    except HrError as exc:
        return refused(exc)


@methods("GET")
@requires("hr.pages")
def person(request: HttpRequest, ref: str) -> HttpResponse:
    try:
        return answer(services.one(hr_caller(request), request.person.can, ref, request.GET))  # type: ignore[attr-defined]
    except HrError as exc:
        return refused(exc)
