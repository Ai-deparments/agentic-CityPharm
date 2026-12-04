"""The Roles page (docs/permissions.md → Roles, agentco/apps/pages/services/roles.py): the roles the owner makes —
whom each role's holders may ask, which approvals they decide, which features apply to them — in company.yaml
`roles:`, with how many hold each. people.manage; every change audited (`people.role_added`, `people.role_changed`,
`people.role_removed`: who and from where, the role's id and name and what it gives — never anyone's messages).

    GET  /api/roles
    POST /api/roles/{save,remove,starter}
"""

from __future__ import annotations

from django.http import HttpRequest, HttpResponse

from agentco import service
from agentco.apps.accounts.access import audit_change, requires
from agentco.apps.core.http import BodyError, answer, json_body, lang_of, methods
from agentco.apps.core.site import current
from agentco.apps.pages.services.roles import RolesError


def _gives(role) -> dict:
    return {"can_ask": role.get("can_ask"), "approver_for": role.get("approver_for"), "features": role.get("features")}


@methods("GET")
@requires("people.manage")
def overview(request: HttpRequest) -> HttpResponse:
    try:
        return answer(current().roles.overview(lang_of(request)))
    except RolesError as exc:
        return answer({"error": str(exc), "code": exc.code}, exc.status)
    except service.ServiceError as exc:
        return answer({"error": str(exc), "code": exc.code}, 503)


@methods("POST")
@requires("people.manage")
def change(request: HttpRequest, action: str) -> HttpResponse:
    """save · remove · starter (pages/urls.py lists them)."""
    try:
        body = json_body(request)
    except BodyError:
        return answer({"error": "bad json"}, 400)
    lang, who = lang_of(request), request.person
    try:
        page = current().roles
        done = getattr(page, action)(body, lang)
        if action == "save":
            role = done["role"]
            before = done.pop("before", None)
            detail = {"role": role["id"], "name": role["name"].get("en"), **_gives(role)}
            if before is not None:
                detail["was"] = _gives(before)
            audit_change(request, who, "people.role_added" if done["made"] else "people.role_changed", **detail)
        elif action == "remove":
            role = done["role"]
            audit_change(request, who, "people.role_removed", role=role["id"], name=role["name"].get("en"),
                         held_people=done["held"]["people"], held_staff=done["held"]["staff"])
        else:
            for role in done["roles"]:
                audit_change(request, who, "people.role_added", role=role["id"], name=role["name"].get("en"),
                             starter=True, **_gives(role))
        done["page"] = page.overview(lang)
        return answer(done)
    except RolesError as exc:
        return answer({"error": str(exc), "code": exc.code}, exc.status)
    except service.ServiceError as exc:
        return answer({"error": str(exc), "code": exc.code}, 503)
