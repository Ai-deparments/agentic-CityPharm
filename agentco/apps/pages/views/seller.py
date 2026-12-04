"""The Seller pages (agentco/apps/pages/services/seller.py, docs/seller-desk.md): the Marketing department's Messages.
Reading needs seller.view; answering a customer, taking or giving one back, a stage and an order's status need
seller.answer; switching the AI seller on a channel needs seller.manage. Every change is audited with ids, never what
anyone wrote.

    GET  /api/seller/overview | conversations?q= | orders?kind=&status= | demand?days= | status
    GET  /api/seller/conversations/<id>?pages=
    GET  /api/seller/media/<message>/<n>                   a customer's photo, voice or file, through the channel
    POST /api/seller/conversations/<id>/send {text} | take | release | stage {stage?, heat?}
    POST /api/seller/orders/<id>/status {status}
    POST /api/seller/ai {channel: tg|tga|ig|amo|all, on: bool}
"""

from __future__ import annotations

from typing import Any, Callable

from django.http import HttpRequest, HttpResponse

from agentco import service
from agentco.apps.accounts.access import audit_change, requires
from agentco.apps.core.http import BodyError, answer, first_line, json_body, methods
from agentco.apps.core.middleware import accepts_upload
from agentco.apps.core.site import current
from agentco.apps.pages.services.monitor import MonitorError
from agentco.apps.pages.services.seller import SellerError

READS = ("overview", "conversations", "orders", "demand", "status")
ACTIONS = ("send", "take", "release", "stage")


def _call(fn: Callable[[], Any]) -> HttpResponse:
    try:
        return answer(fn())
    except SellerError as exc:
        return answer({"error": str(exc), "code": exc.code}, exc.status)
    except (MonitorError, service.ServiceError) as exc:
        return answer({"error": str(exc), "code": exc.code}, 503)
    except Exception as exc:  # noqa: BLE001 — a sentence for the page, not a dropped connection
        return answer({"error": first_line(exc)}, 500)


def _who(request: HttpRequest) -> str:
    person = request.person                                       # type: ignore[attr-defined]
    return (person.name or person.username or person.realm)[:80]


@methods("GET")
@requires("seller.view")
def read(request: HttpRequest, what: str) -> HttpResponse:
    if what not in READS:
        return answer({"error": "not found"}, 404)
    return _call(lambda: getattr(current().seller, what)(request.GET))


@methods("GET")
@requires("seller.view")
def conversation(request: HttpRequest, cid: str) -> HttpResponse:
    return _call(lambda: current().seller.conversation(int(cid), request.GET))


@methods("GET")
@requires("seller.view")
def media(request: HttpRequest, mid: str, n: str) -> HttpResponse:
    try:
        content, ctype = current().seller.media(int(mid), int(n))
    except SellerError as exc:
        return answer({"error": str(exc), "code": exc.code}, exc.status)
    except Exception as exc:  # noqa: BLE001
        return answer({"error": first_line(exc)}, 500)
    safe = ctype.startswith(("image/", "audio/", "video/")) and "svg" not in ctype
    resp = HttpResponse(content, content_type=ctype if safe else "application/octet-stream")
    resp["Content-Disposition"] = "inline" if safe else "attachment"
    resp["X-Content-Type-Options"] = "nosniff"
    return resp


@methods("POST")
@requires("seller.answer")
def act(request: HttpRequest, cid: str, action: str) -> HttpResponse:
    if action not in ACTIONS:
        return answer({"error": "not found"}, 404)
    try:
        body = json_body(request)
    except BodyError:
        return answer({"error": "bad json"}, 400)
    person, customer, who = request.person, int(cid), _who(request)   # type: ignore[attr-defined]

    def change() -> Any:
        page = current().seller
        if action == "send":
            done = page.send(customer, str(body.get("text") or ""), who)
            audit_change(request, person, "seller.sent" if done["ok"] else "seller.not_sent", customer=customer,
                         **({} if done["ok"] else {"why": done["code"]}))
        elif action == "take":
            done = page.take(customer, who)
            audit_change(request, person, "seller.taken", customer=customer)
        elif action == "release":
            done = page.release(customer)
            audit_change(request, person, "seller.released", customer=customer)
        else:
            done = page.stage(customer, body, who)
            audit_change(request, person, "seller.stage", customer=customer, stage=done["stage"], heat=done["heat"])
        return done
    return _call(change)


@methods("POST")
@requires("seller.answer")
@accepts_upload(8 * 2 ** 20)                                          # seller/pictures.py MAX_BYTES
def picture(request: HttpRequest, cid: str) -> HttpResponse:
    """A picture staff send the customer (the request's body: a JPEG or PNG, pasted or chosen on the page)."""
    person, customer, who = request.person, int(cid), _who(request)   # type: ignore[attr-defined]

    def change() -> Any:
        done = current().seller.send_picture(customer, request.body, who)
        audit_change(request, person, "seller.picture_sent" if done["ok"] else "seller.not_sent", customer=customer,
                     **({"bytes": len(request.body)} if done["ok"] else {"why": done["code"]}))
        return done
    return _call(change)


@methods("POST")
@requires("seller.answer")
def order_status(request: HttpRequest, oid: str) -> HttpResponse:
    try:
        body = json_body(request)
    except BodyError:
        return answer({"error": "bad json"}, 400)
    person, order = request.person, int(oid)                           # type: ignore[attr-defined]

    def change() -> Any:
        done = current().seller.order_status(order, str(body.get("status") or ""), _who(request))
        audit_change(request, person, "seller.order_status", order=order, status=body.get("status"))
        return done
    return _call(change)


@methods("POST")
@requires("seller.manage")
def set_ai(request: HttpRequest) -> HttpResponse:
    try:
        body = json_body(request)
    except BodyError:
        return answer({"error": "bad json"}, 400)
    person = request.person                                            # type: ignore[attr-defined]

    def change() -> Any:
        done = current().seller.set_ai(str(body.get("channel") or ""), body.get("on"), _who(request))
        audit_change(request, person, "seller.ai_on" if body.get("on") else "seller.ai_off",
                     channels=",".join(done["channels"]))
        return done
    return _call(change)


@methods("GET")
@requires("seller.view")
def lead_notify(request: HttpRequest) -> HttpResponse:
    """The Telegram account told of new leads (none: the owner)."""
    return _call(lambda: current().seller.lead_notify())


@methods("POST")
@requires("seller.manage")
def set_lead_notify(request: HttpRequest) -> HttpResponse:
    """{who: "@name" | id | ""}: another account for new leads, greeted by the main bot first; "" the owner again."""
    try:
        body = json_body(request)
    except BodyError:
        return answer({"error": "bad json"}, 400)
    person = request.person                                            # type: ignore[attr-defined]

    def change() -> Any:
        done = current().seller.set_lead_notify(body.get("who"), _who(request))
        audit_change(request, person, "seller.lead_notify", chosen=done["notify"]["set"], reached=done.get("reached"))
        return done
    return _call(change)


@methods("POST")
@requires("seller.manage")
def test_lead_notify(request: HttpRequest) -> HttpResponse:
    """A test message of the main bot to the account told of new leads."""
    json_body(request)
    return _call(lambda: current().seller.test_lead_notify())


@methods("POST")
@requires("seller.manage")
def set_reply_delay(request: HttpRequest) -> HttpResponse:
    """{seconds}: how long the desk waits for a customer's next message before answering them all (3–120)."""
    try:
        body = json_body(request)
    except BodyError:
        return answer({"error": "bad json"}, 400)
    person = request.person                                            # type: ignore[attr-defined]

    def change() -> Any:
        done = current().seller.set_reply_delay(body.get("seconds"), _who(request))
        audit_change(request, person, "seller.reply_delay", seconds=done["testing"]["wait"]["seconds"])
        return done
    return _call(change)


@methods("POST")
@requires("seller.manage")
def set_testing(request: HttpRequest) -> HttpResponse:
    """Test mode on or off (the page's switch wins over .env's SELLER_LIVE)."""
    try:
        body = json_body(request)
    except BodyError:
        return answer({"error": "bad json"}, 400)
    person = request.person                                            # type: ignore[attr-defined]

    def change() -> Any:
        done = current().seller.set_testing(body.get("on"), _who(request))
        audit_change(request, person, "seller.test_on" if body.get("on") else "seller.test_off")
        return done
    return _call(change)


@methods("POST")
@requires("seller.manage")
def add_tester(request: HttpRequest) -> HttpResponse:
    """A tester on Telegram or Instagram: {scope: telegram | instagram, who: an id or @username}."""
    try:
        body = json_body(request)
    except BodyError:
        return answer({"error": "bad json"}, 400)
    person = request.person                                            # type: ignore[attr-defined]

    def change() -> Any:
        done = current().seller.add_tester(body.get("scope"), body.get("who"), _who(request))
        if done.get("added"):
            audit_change(request, person, "seller.tester_added", scope=str(body.get("scope")), tester=done["id"])
        return done
    return _call(change)


@methods("POST")
@requires("seller.manage")
def remove_tester(request: HttpRequest, tid: str) -> HttpResponse:
    person = request.person                                            # type: ignore[attr-defined]

    def change() -> Any:
        done = current().seller.remove_tester(int(tid))
        audit_change(request, person, "seller.tester_removed", scope=done["scope"], tester=int(tid))
        return done
    return _call(change)
