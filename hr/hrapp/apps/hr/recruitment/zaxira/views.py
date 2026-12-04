"""/api/hr/recruitment/zaxira… — thin views over zaxira/service.py. Reads need `hr.recruitment.view`, writes
`hr.recruitment.edit` (the recruiting pages' own rights); every write is audited with ids only."""

from __future__ import annotations

from typing import Any, Callable

from django.http import HttpResponse

from hrapp.apps.accounts.access import audit_change, requires
from hrapp.apps.core.http import BodyError, answer, json_body, methods
from hrapp.apps.hr.access import HrError, refused

from . import service

VIEW, EDIT = "hr.recruitment.view", "hr.recruitment.edit"


def _run(work: Callable[[], Any], status: int = 200) -> HttpResponse:
    try:
        return answer(work(), status)
    except BodyError:
        return answer({"error": "bad json", "code": "validation"}, 400)
    except HrError as exc:
        return refused(exc)


def _audit(request, event: str, **ids: Any) -> None:
    audit_change(request, request.person, f"hr.recruitment.zaxira.{event}", **ids)


def _user(request) -> Any:
    return getattr(request.person, "id", None)


@methods("GET")
@requires(VIEW)
def profiles(request):
    return _run(service.profiles)


@methods("POST")
@requires(EDIT)
def profile_create(request):
    def work():
        out = service.create(json_body(request), _user(request))
        _audit(request, "profile_added", id=out["id"])
        return out
    return _run(work, 201)


@methods("GET", "POST")
def profile(request, profile_id):
    if request.method == "GET":
        return requires(VIEW)(lambda r: _run(lambda: service.profile(profile_id)))(request)

    def work():
        out = service.update(profile_id, json_body(request))
        _audit(request, "profile_changed", id=out["id"])
        return out
    return requires(EDIT)(lambda r: _run(work))(request)


@methods("GET")
@requires(VIEW)
def profile_matches(request, profile_id):
    return _run(lambda: service.matches(profile_id))


@methods("GET", "POST")
def settings(request):
    if request.method == "GET":
        return requires(VIEW)(lambda r: _run(service.settings_out))(request)

    def work():
        out = service.save_settings(json_body(request), _user(request))
        _audit(request, "settings_saved")
        return out
    return requires(EDIT)(lambda r: _run(work))(request)


@methods("POST")
@requires(EDIT)
def manual(request, step):
    def work():
        body = json_body(request)
        if step == "read":
            return service.read_manual(body)
        if step == "save":
            out = service.save_manual(body, _user(request))
            _audit(request, "manual_added", outcome=out["outcome"], id=out.get("candidateId"))
            return out
        raise HrError("not found", "not_found", 404)
    return _run(work)
