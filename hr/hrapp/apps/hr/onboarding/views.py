"""/api/hr/lessons* — onboarding lessons: assign, follow, see results, give again (frontend-hr → Darslar).

Permissions: lessons are onboarding, so the checklists' keys — `hr.checklists.view` to see (HR Administrator and HR
specialist: everyone; a line manager: their team, `HrCaller.visible()`), `hr.checklists.edit` to assign, give again or
stop. An employee's role has neither: nobody sees another person's score here, and a lesson outside the caller's scope
answers 404 as if it were not there. Changes are audited `hr.lessons.*` with ids and counts, never a score or an answer.
"""

from __future__ import annotations

from typing import Callable

from django.http import HttpRequest, HttpResponse

from hrapp.apps.accounts.access import audit_change, requires
from hrapp.apps.core.http import BodyError, answer, json_body, methods
from hrapp.apps.hr.access import HrError, hr_caller, refused

from . import services

VIEW, EDIT = "hr.checklists.view", "hr.checklists.edit"
MATERIALS_VIEW = "hr.settings.view"          # the materials' own permission (materials/views.py): the answer key is one


def _run(body: Callable[[], HttpResponse]) -> HttpResponse:
    try:
        return body()
    except BodyError as exc:
        return answer({"error": str(exc), "code": "validation"}, 400)
    except HrError as exc:
        return refused(exc)


@methods("GET")
@requires(VIEW)
def lessons(request: HttpRequest) -> HttpResponse:
    return _run(lambda: answer({"items": services.lessons(hr_caller(request), request.GET)}))


@methods("GET")
@requires(VIEW)
def summary(request: HttpRequest) -> HttpResponse:
    return _run(lambda: answer(services.summary(hr_caller(request))))


@methods("GET")
@requires(EDIT)
def options(request: HttpRequest) -> HttpResponse:
    return _run(lambda: answer(services.options(hr_caller(request))))


@methods("POST")
@requires(EDIT)
def assign(request: HttpRequest) -> HttpResponse:
    def go() -> HttpResponse:
        caller = hr_caller(request)
        body = json_body(request)
        people, department = services.targets(caller, body)
        ids = body.get("materialIds") or None
        if ids is not None and not isinstance(ids, list):
            raise HrError("materialIds: a list", "validation", 400, {"materialIds": "list"})
        if not ids and not str(body.get("role") or "").strip():
            raise HrError("role or materialIds", "validation", 400, {"role": "required"})
        out = services.assign(people, role=body.get("role") or "", material_ids=ids,
                              duration_minutes=body.get("durationMinutes"), title=body.get("title") or "",
                              department=department, assigned_by=caller.user_id)
        audit_change(request, request.person, "hr.lessons.assigned", lessons=len(out["created"]),
                     skipped=len(out["skipped"]), department=department.id if department else None,
                     minutes=out["durationMinutes"], materials=out["materials"])
        return answer(out, 201 if out["created"] else 200)
    return _run(go)


@methods("GET")
@requires(VIEW)
def lesson(request: HttpRequest, lesson_id: int) -> HttpResponse:
    """The answer key (reference passages) only after the lesson, never to its trainee, and only with the materials'
    own permission (`services.references_shown`)."""
    reads = bool(request.person.can(MATERIALS_VIEW))                                # type: ignore[attr-defined]
    return _run(lambda: answer(services.detail(hr_caller(request), lesson_id, reads)))


@methods("POST")
@requires(EDIT)
def reassign(request: HttpRequest, lesson_id: int) -> HttpResponse:
    def go() -> HttpResponse:
        caller = hr_caller(request)
        body = json_body(request)
        found = services.visible_lesson(caller, lesson_id)
        out = services.reassign(found, body.get("durationMinutes"), caller.user_id)
        if not out["created"]:
            raise HrError("this person already has an open lesson", "state", 409)
        audit_change(request, request.person, "hr.lessons.reassigned", id=lesson_id, lesson=out["created"][0])
        return answer(out, 201)
    return _run(go)


@methods("POST")
@requires(EDIT)
def cancel(request: HttpRequest, lesson_id: int) -> HttpResponse:
    def go() -> HttpResponse:
        found = services.cancel(services.visible_lesson(hr_caller(request), lesson_id))
        audit_change(request, request.person, "hr.lessons.cancelled", id=found.id)
        return answer({"id": found.id, "status": found.status})
    return _run(go)
