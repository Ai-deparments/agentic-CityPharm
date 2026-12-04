"""The Bot users page (docs/permissions.md, agentco/apps/pages/services/people.py): everyone who wrote to the company's bots in a private
chat, and who may use them — access given, changed or taken away in company.yaml `people:`, a stranger hidden or
shown. people.manage; every change audited (`people.*`).

    GET  /api/people
    POST /api/people/{grant,change,auto,remove,hide,show}
    POST /api/people/owner      which Telegram account is the owner in the bots (people.owner: the owner's alone)
"""

from __future__ import annotations

from django.http import HttpRequest, HttpResponse

from agentco import service
from agentco.apps.accounts.access import audit_change, requires
from agentco.apps.core.http import BodyError, answer, json_body, lang_of, methods
from agentco.apps.core.site import current
from agentco.setup_text import text
from agentco.apps.pages.services.people import BotUsersError


@methods("GET")
@requires("people.manage")
def overview(request: HttpRequest) -> HttpResponse:
    try:
        return answer({**current().bot_users.overview(lang_of(request)), "can_owner": request.person.can("people.owner")})
    except BotUsersError as exc:
        return answer({"error": str(exc), "code": exc.code}, exc.status)
    except service.ServiceError as exc:
        return answer({"error": str(exc), "code": exc.code}, 503)


@methods("POST")
@requires("people.manage")
def change(request: HttpRequest, action: str) -> HttpResponse:
    """grant · change · auto · remove · hide · show (pages/urls.py lists them)."""
    try:
        body = json_body(request)
    except BodyError:
        return answer({"error": "bad json"}, 400)
    person = request.person
    lang, by = lang_of(request), person.username or person.realm
    try:
        page = current().bot_users
        if action == "grant":
            done = page.grant(body, by, lang)
            p = done["person"]
            audit_change(request, person, "people.granted", telegram_id=p.get("telegram_id"), username=done.get("username"),
                         name=p.get("name"), can_ask=p.get("can_ask"), fronts=p.get("fronts"), roles=p.get("roles"),
                         told=done["told"])
        elif action == "change":
            done = page.change(body, by, lang)
            p = done["person"]
            audit_change(request, person, "people.changed", telegram_id=p.get("telegram_id"), name=p.get("name"),
                         can_ask=p.get("can_ask"), fronts=p.get("fronts"), approver_for=p.get("approver_for"),
                         auto_approve=p.get("auto_approve") or [], roles=p.get("roles") or [])
        elif action == "auto":
            done = page.auto(body, by, lang)
            p = done["person"]
            audit_change(request, person, "people.auto_approve", telegram_id=p.get("telegram_id"), name=p.get("name"),
                         auto_approve=p.get("auto_approve") or [])
        elif action == "remove":
            done = page.remove(body, by, lang)
            audit_change(request, person, "people.removed", telegram_id=done["person"].get("telegram_id"),
                         name=done["person"].get("name"))
        else:
            done = page.hide(body, by, lang, hidden=action == "hide")
            audit_change(request, person, "people.hidden" if action == "hide" else "people.shown",
                         telegram_id=body.get("telegram_id"))
        done["page"] = {**page.overview(lang), "can_owner": person.can("people.owner")}
        return answer(done)
    except BotUsersError as exc:
        return answer({"error": str(exc), "code": exc.code}, exc.status)
    except service.ServiceError as exc:
        return answer({"error": text("people.no_db", lang), "code": exc.code}, 503)


@methods("POST")
@requires("people.owner")
def owner(request: HttpRequest) -> HttpResponse:
    """{telegram_id, name, keep_previous}: that account becomes the owner in the bots (BotUsers.make_owner)."""
    try:
        body = json_body(request)
    except BodyError:
        return answer({"error": "bad json"}, 400)
    person = request.person
    lang, by = lang_of(request), person.username or person.realm
    try:
        page = current().bot_users
        done = page.make_owner(body, by, lang)
        audit_change(request, person, "people.owner_changed", telegram_id=done["owner"].get("telegram_id"),
                     username=done.get("username"), name=done["owner"].get("name"),
                     previous=done["previous"].get("telegram_id"), previous_name=done["previous"].get("name"),
                     kept=done["kept"], restarted=done["restarted"], told=done["told"])
        done["page"] = {**page.overview(lang), "can_owner": True}
        return answer(done)
    except BotUsersError as exc:
        return answer({"error": str(exc), "code": exc.code}, exc.status)
    except service.ServiceError as exc:
        return answer({"error": text("people.no_db", lang), "code": exc.code}, 503)
