"""/api/hr/recruitment/{inbound, reserve, cards (+ /live), outreach, bot/settings, sources} — thin views over yollash/cards.py.

Reads need `hr.recruitment.view` (no hiring-team object rule here: the reserve, the outreach queue and the bot's cards
are HR's own pages); writes need `hr.recruitment.edit`. Hire and reject are a person's button only. Every write is
audited as `hr.recruitment.<event>` with ids only — never a name, a phone or a Telegram id.
"""

from __future__ import annotations

from typing import Any, Callable

from django.http import HttpRequest, HttpResponse

from hrapp.apps.accounts.access import audit_change, forbidden, requires
from hrapp.apps.core.http import BodyError, answer, json_body, methods
from hrapp.apps.hr.access import HrError, hr_caller, refused

from . import cards, darslar, records

VIEW, EDIT = "hr.recruitment.view", "hr.recruitment.edit"


def _run(work: Callable[[], Any], status: int = 200) -> HttpResponse:
    try:
        return answer(work(), status)
    except BodyError:
        return answer({"error": "bad json", "code": "validation"}, 400)
    except HrError as exc:
        return refused(exc)


def _audit(request: HttpRequest, event: str, **ids: Any) -> None:
    audit_change(request, request.person, f"hr.recruitment.{event}", **ids)       # type: ignore[attr-defined]


@methods("GET")
@requires(VIEW)
def inbound(request):
    return _run(lambda: {"items": cards.inbound(request.GET)})


@methods("GET")
@requires(VIEW)
def reserve(request):
    return _run(lambda: cards.reserve(request.GET))


@methods("GET")
@requires(VIEW)
def card(request, candidate_id):
    return _run(lambda: cards.card_detail(candidate_id))


@methods("GET")
@requires(VIEW)
def card_live(request, candidate_id):
    """The card's first screen, for any candidate (cards.live): asked again by the page while it is open. The id is
    the number or the candidate's key (the pipeline's drawer knows people by their key)."""
    return _run(lambda: cards.live(str(candidate_id)[:64]))


@methods("POST")
@requires(EDIT)
def card_action(request, candidate_id, action):
    """decide · assign · draft · declined · telegram"""
    def work():
        caller = hr_caller(request)
        body = json_body(request)
        if action == "decide":
            out = cards.decide(caller, candidate_id, body)
            _audit(request, "card_decided", id=out["id"], decision=out["decision"])
        elif action == "assign":
            out = cards.assign(caller, candidate_id, body)
            _audit(request, "card_assigned", id=out["id"], job=out["jobId"])
        elif action == "draft":
            out = cards.make_draft(caller, candidate_id, _model())
            _audit(request, "outreach_drafted", id=out["id"], candidate=out["candidateId"])
        elif action == "invite":                                       # «Suhbatga taklif qilish» (taklif.py)
            from . import taklif
            out = taklif.from_cabinet(caller, str(getattr(request.person, "name", "") or ""), candidate_id, body)
            if not body.get("preview"):
                _audit(request, "card_invited", id=out["invite"]["id"], candidate=str(candidate_id))
        elif action == "telegram":                                     # «Telegramni topish» by the phone (topish.py)
            out = cards.find_telegram(caller, candidate_id)
            _audit(request, "telegram_lookup", id=out["id"], asked=out["asked"])
        elif action == "declined":                                     # HR's «Rad etdi / Отказался»
            out = cards.mark_declined(caller, candidate_id)
            _audit(request, "outreach_declined", id=out["id"], deleted=bool(out.get("deleted")))
        else:
            raise HrError("not found", "not_found", 404)
        return out
    return _run(work)


@methods("GET")
@requires(EDIT)
def card_invite_options(request, candidate_id):
    """The cabinet's «Suhbatga taklif qilish» window: branches, hosts, days and times (taklif.options)."""
    from . import taklif
    if not str(candidate_id).isdigit():
        return refused(HrError("candidate not found", "not_found", 404))
    return _run(lambda: taklif.options(int(candidate_id)))


def _model():
    """The web process has no engine: drafts made from a page use the company-info template (no model call)."""
    return None


@methods("GET")
@requires(VIEW)
def queue(request):
    return _run(lambda: cards.queue(request.GET))


@methods("POST")
@requires(EDIT)
def queue_action(request, action):
    def work():
        body = json_body(request)
        if action == "approve":
            out = cards.approve(hr_caller(request), body)
            _audit(request, "outreach_approved", count=out["approved"])
        elif action == "hozir":                                     # a person said «now»: the night does not hold it
            out = cards.send_now(hr_caller(request), body)
            _audit(request, "outreach_hozir", count=out["sent_now"])
        elif action == "cancel":
            out = cards.cancel(body)
            _audit(request, "outreach_cancelled", count=out["cancelled"])
        elif action in ("delivered", "undelivered"):                # a send whose outcome was unknown: HR decides
            out = cards.settle(hr_caller(request), body, action == "delivered")
            _audit(request, f"outreach_{action}", count=out["settled"], kept=out["kept"])
        else:
            raise HrError("not found", "not_found", 404)
        return out
    return _run(work)


@methods("GET", "POST")
@requires(VIEW)
def bot_settings(request):
    if request.method == "GET":
        return _run(cards.settings_out)
    if not request.person.can(EDIT):                                              # type: ignore[attr-defined]
        return forbidden(request, EDIT)

    def work():
        out = cards.save_settings(json_body(request), user_id=hr_caller(request).user_id)
        _audit(request, "settings_saved", mode=out["outreachMode"], per_hour=out["perHour"], per_day=out["perDay"],
               quiet_on=out["quietOn"], quiet_from=out["quietFrom"], quiet_to=out["quietTo"], night_on=out["hardNightOn"],
               tg_search_on=out["tgSearchOn"])
        return out
    return _run(work)


@methods("GET")
@requires(VIEW)
def sources(request):
    return _run(lambda: {"items": cards.sources()})


@methods("POST")
@requires(EDIT)
def source_create(request):
    def work():
        out = cards.add_source(json_body(request))
        _audit(request, "source_added", id=out["id"], kind=out["kind"])
        return out
    return _run(work, 201)


@methods("POST")
@requires(EDIT)
def source_action(request, source_id, action):
    def work():
        out = cards.source_action(source_id, action)
        _audit(request, f"source_{action}", id=str(source_id))
        return out
    return _run(work)


# ------------------------------------------------------------------ «Darslar / Уроки»: the recruiter's own lessons

@methods("GET", "POST")
@requires(VIEW)
def lessons(request):
    """GET: the lessons and the switch; POST {auto: bool} (edit): «accept lessons myself»."""
    if request.method == "GET":
        return _run(lambda: darslar.listing(request.GET.get("status") or ""))
    if not request.person.can(EDIT):                                              # type: ignore[attr-defined]
        return forbidden(request, EDIT)

    def work():
        out = darslar.save_auto(json_body(request).get("auto"))
        _audit(request, "lessons_auto", auto=out["auto"])
        return out
    return _run(work)


@methods("POST")
@requires(EDIT)
def lesson_action(request, lesson_id, action):
    """accept · reject · off · on — a person's button."""
    def work():
        out = darslar.act(lesson_id, action, hr_caller(request).user_id, now=records.now())
        _audit(request, f"lesson_{action}", id=out["id"])
        return out
    return _run(work)
