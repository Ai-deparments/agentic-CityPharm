"""/api/hr/notifications/*, /api/hr/messages/*, /api/hr/help/* — thin views over services.py.

Permissions: notifications and the help center are every signed-in HR user's own (`hr.pages`); messages are the
section `messages` (`hr.messages.view`; sending, reading and reacting in one's own thread are SELF writes allowed with
`.view`, CONTRACTS.md §3); tickets are own-only, HR with `hr.settings.edit` sees and answers every ticket.
"""

from __future__ import annotations

from django.http import HttpRequest, HttpResponse

from hrapp.apps.accounts.access import audit_change, requires, who
from hrapp.apps.core.http import BodyError, answer, json_body, methods
from hrapp.apps.hr.access import HrError, hr_caller, refused
from . import services

TICKETS_ALL = "hr.settings.edit"


def _body(request: HttpRequest) -> dict:
    try:
        return json_body(request)
    except BodyError:
        raise HrError("bad json", "validation", 400)


# ----------------------------------------------------------------------------------------------- notifications


@methods("GET")
@requires("hr.pages")
def notifications(request: HttpRequest) -> HttpResponse:
    try:
        return answer(services.list_notifications(hr_caller(request), request.GET))
    except HrError as exc:
        return refused(exc)


@methods("POST")
@requires("hr.pages")
def notification_read(request: HttpRequest, notification_id: int) -> HttpResponse:
    try:
        body = _body(request)
        row = services.mark_read(hr_caller(request), notification_id, bool(body.get("read", True)))
        audit_change(request, who(request), "hr.comms.notification_read", id=notification_id, read=row["read"])
        return answer(row)
    except HrError as exc:
        return refused(exc)


@methods("POST")
@requires("hr.pages")
def notifications_read_all(request: HttpRequest) -> HttpResponse:
    count = services.mark_all_read(hr_caller(request))
    audit_change(request, who(request), "hr.comms.notifications_read_all", count=count)
    return answer({"count": count})


@methods("GET", "POST")
@requires("hr.pages")
def preferences(request: HttpRequest) -> HttpResponse:
    caller = hr_caller(request)
    try:
        if request.method == "GET":
            return answer({"items": services.list_preferences(caller)})
        body = _body(request)
        items = body.get("items")
        if not isinstance(items, list):
            raise HrError("items must be a list", "validation", 400, {"items": "list"})
        saved = services.save_preferences(caller, items)
        audit_change(request, who(request), "hr.comms.preferences_saved", count=len(items))
        return answer({"items": saved})
    except HrError as exc:
        return refused(exc)


# ----------------------------------------------------------------------------------------------- messages


@methods("GET")
@requires("hr.messages.view")
def threads(request: HttpRequest) -> HttpResponse:
    return answer(services.list_threads(hr_caller(request), request.GET))


@methods("GET")
@requires("hr.messages.view")
def thread(request: HttpRequest, thread_id: int) -> HttpResponse:
    try:
        return answer(services.get_thread(hr_caller(request), thread_id))
    except HrError as exc:
        return refused(exc)


@methods("GET")
@requires("hr.messages.view")
def thread_messages(request: HttpRequest, thread_id: int) -> HttpResponse:
    try:
        return answer({"items": services.list_messages(hr_caller(request), thread_id)})
    except HrError as exc:
        return refused(exc)


@methods("POST")
@requires("hr.messages.view")       # SELF write: one's own thread
def thread_send(request: HttpRequest, thread_id: int) -> HttpResponse:
    try:
        row = services.send_message(hr_caller(request), thread_id, _body(request))
        audit_change(request, who(request), "hr.comms.message_sent", thread=thread_id, id=row["id"], kind=row["kind"])
        return answer(row, 201)
    except HrError as exc:
        return refused(exc)


@methods("POST")
@requires("hr.messages.view")       # SELF write
def thread_read(request: HttpRequest, thread_id: int) -> HttpResponse:
    try:
        row = services.mark_thread_read(hr_caller(request), thread_id)
        audit_change(request, who(request), "hr.comms.thread_read", thread=thread_id)
        return answer(row)
    except HrError as exc:
        return refused(exc)


@methods("POST")
@requires("hr.messages.view")       # SELF write
def message_react(request: HttpRequest, message_id: int) -> HttpResponse:
    try:
        body = _body(request)
        row = services.toggle_reaction(hr_caller(request), message_id, str(body.get("emoji") or ""))
        audit_change(request, who(request), "hr.comms.reaction", id=message_id)
        return answer(row)
    except HrError as exc:
        return refused(exc)


# ----------------------------------------------------------------------------------------------- help center


@methods("GET")
@requires("hr.pages")
def faqs(request: HttpRequest) -> HttpResponse:
    return answer({"items": services.list_faqs(hr_caller(request), request.GET)})


@methods("POST")
@requires("hr.pages")
def faq_like(request: HttpRequest, faq_id: int) -> HttpResponse:
    try:
        row = services.toggle_faq_like(hr_caller(request), faq_id)
        audit_change(request, who(request), "hr.comms.faq_like", id=faq_id, liked=row["liked"])
        return answer(row)
    except HrError as exc:
        return refused(exc)


@methods("GET", "POST")
@requires("hr.pages")
def tickets(request: HttpRequest) -> HttpResponse:
    caller, person = hr_caller(request), who(request)
    try:
        if request.method == "GET":
            return answer({"items": services.list_tickets(caller, see_all=person.can(TICKETS_ALL))})
        row = services.create_ticket(caller, _body(request))
        audit_change(request, person, "hr.comms.ticket_created", id=row["id"], category=row["category"])
        return answer(row, 201)
    except HrError as exc:
        return refused(exc)


@methods("POST")
@requires(TICKETS_ALL)
def ticket_status(request: HttpRequest, ticket_id: int) -> HttpResponse:
    try:
        body = _body(request)
        row = services.set_ticket_status(hr_caller(request), ticket_id, str(body.get("status") or ""))
        audit_change(request, who(request), "hr.comms.ticket_status", id=ticket_id, status=row["status"])
        return answer(row)
    except HrError as exc:
        return refused(exc)
