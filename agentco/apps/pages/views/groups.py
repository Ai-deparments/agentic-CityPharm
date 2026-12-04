"""The Groups page (docs/fronts.md → Groups, agentco/apps/pages/services/groups.py): the Telegram groups the company's
bots are in — approved for one department, waiting, blocked or gone — in company.yaml `groups:`. people.manage; every
change audited (`people.group_*`: who and from where, the group's id and name, never what was said in it).

    GET  /api/groups
    POST /api/groups/{approve,block,unblock,remove,feature}       feature: {chat, front, feature, on} (a package's)
"""

from __future__ import annotations

from django.http import HttpRequest, HttpResponse

from agentco import service
from agentco.apps.accounts.access import audit_change, requires
from agentco.apps.core.http import BodyError, answer, json_body, lang_of, methods
from agentco.apps.core.site import current
from agentco.apps.pages.services.groups import GroupsError


@methods("GET")
@requires("people.manage")
def overview(request: HttpRequest) -> HttpResponse:
    try:
        return answer(current().groups.overview(lang_of(request)))
    except GroupsError as exc:
        return answer({"error": str(exc), "code": exc.code}, exc.status)
    except service.ServiceError as exc:
        return answer({"error": str(exc), "code": exc.code}, 503)


@methods("POST")
@requires("people.manage")
def change(request: HttpRequest, action: str) -> HttpResponse:
    """approve · block · unblock · remove · feature (pages/urls.py lists them)."""
    try:
        body = json_body(request)
    except BodyError:
        return answer({"error": "bad json"}, 400)
    lang = lang_of(request)
    try:
        page = current().groups
        done = getattr(page, action)(body, lang)
        g = done["group"]
        where = {"chat": g.get("chat"), "front": g.get("front") or "main", "title": g.get("title") or ""}
        if action == "approve":
            before = done.get("before") or {}
            changed = before.get("status") == "approved"
            detail = {**where, "department": g.get("department"), "agent": g.get("agent"), "told": done["told"]}
            if changed:
                detail["was"] = before.get("department")
            audit_change(request, request.person, "people.group_changed" if changed else "people.group_approved", **detail)
        elif action == "block":
            audit_change(request, request.person, "people.group_blocked", **where, left=done["left"])
        elif action == "feature":
            audit_change(request, request.person, "people.group_feature", **where, feature=done["feature"], on=done["on"])
        else:
            audit_change(request, request.person, f"people.group_{'unblocked' if action == 'unblock' else 'removed'}", **where)
        done.pop("before", None)
        done["page"] = page.overview(lang)
        return answer(done)
    except GroupsError as exc:
        return answer({"error": str(exc), "code": exc.code}, exc.status)
    except service.ServiceError as exc:
        return answer({"error": str(exc), "code": exc.code}, 503)
