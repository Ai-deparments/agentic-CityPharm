"""/api/hr/me and /api/hr/roles* — the HR shell's session and the Settings → Permissions pages' data."""

from __future__ import annotations

from django.http import HttpRequest, HttpResponse

from hrapp.apps.accounts.access import audit_change, requires
from hrapp.apps.core.http import BodyError, answer, json_body, methods
from hrapp.apps.hr.access import HrError, hr_caller, refused
from hrapp.apps.hr.auth import services


@methods("GET")
@requires("hr.pages")
def me(request: HttpRequest) -> HttpResponse:
    """Who is signed in, as the HR pages read it: the account, its HR employee record (or null) and its scope."""
    return answer(services.me_payload(request.person, hr_caller(request)))


@methods("GET")
@requires("hr.settings.view")
def roles(request: HttpRequest) -> HttpResponse:
    return answer({"items": services.list_roles(), "sections": services.sections()})


@methods("GET")
@requires("hr.settings.view")
def role(request: HttpRequest, role_id: int) -> HttpResponse:
    try:
        return answer(services.get_role(role_id))
    except HrError as exc:
        return refused(exc)


@methods("POST")
@requires("hr.settings.edit")
def role_permissions(request: HttpRequest, role_id: int) -> HttpResponse:
    """Change one section's level: {"section": "time_off", "level": "view_edit" | "view" | "none"}."""
    try:
        body = json_body(request)
        section, level = str(body.get("section", "")), str(body.get("level", ""))
        result = services.set_permission(role_id, section, level, request.person)
    except BodyError:
        return answer({"error": "bad json", "code": "validation"}, 400)
    except HrError as exc:
        return refused(exc)
    audit_change(request, request.person, "hr.auth.role_permission", role=result["key"], section=section, level=level)
    return answer(result)


@methods("POST")
@requires("hr.settings.edit")
def role_scope(request: HttpRequest, role_id: int) -> HttpResponse:
    """Change whose records the role reaches: {"scope": "all" | "team" | "self"}."""
    try:
        body = json_body(request)
        scope = str(body.get("scope", ""))
        result = services.set_scope(role_id, scope, request.person, hr_caller(request).scope)
    except BodyError:
        return answer({"error": "bad json", "code": "validation"}, 400)
    except HrError as exc:
        return refused(exc)
    audit_change(request, request.person, "hr.auth.role_scope", role=result["key"], scope=result["scope"])
    return answer(result)


@methods("GET")
@requires("hr.settings.view")
def users(request: HttpRequest) -> HttpResponse:
    """Web accounts holding an HR role (the role-members UI): names and roles only."""
    return answer({"items": services.list_users()})
