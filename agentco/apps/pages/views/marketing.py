"""The Marketing pages (agentco/apps/pages/services/marketing.py, docs/marketing.md), for marketing.view.

    GET  /api/marketing/analytics?period=7d|30d|90d&brand=       each brand's Instagram: followers, reach, audience, posts
    GET  /api/marketing/messages?period=7d|30d&brand=&waiting=1  the Direct conversations, those waiting first
    GET  /api/marketing/connections?lang=                         the seller's Telegram bot and the systems marketing
                                                                  asks (as Data → Connections shows them; names only)
    GET  /api/marketing/readiness                                 the last readiness check: what each brand lacks to
                                                                  launch ads and to post (opening never asks Meta)
    POST /api/marketing/readiness/check                           ask Meta again (reads only; agentco read, apart)
    POST /api/marketing/seller-bot {token} | {remove: true}       the seller's bot (seller.manage): checked with
                                                                  Telegram, saved in .env, the company restarted;
                                                                  audited seller.bot_token / seller.bot_removed with the
                                                                  bot's @name, never the token
    GET  /api/marketing/brands                                    each brand's Instagram, page and ad account ids, its
                                                                  competitors and whose token it uses (never a token)
    POST /api/marketing/brands/save {was, name, instagram, ig_user_id, page_id, ad_account_id, business_id, competitors,
                                ig_token: {use, value}, ads_token: {use, value}}
                                                                  add or change a brand (settings.manage); audited
                                                                  marketing.brand_saved with the fields and token names
    POST /api/marketing/brands/remove {key}                       take a brand away (settings.manage); audited
                                                                  marketing.brand_removed
"""

from __future__ import annotations

from django.http import HttpRequest, HttpResponse

from pathlib import Path

from agentco import service
from agentco.apps.accounts.access import audit_change, requires
from agentco.apps.core.http import BodyError, answer, first_line, json_body, lang_of, methods
from agentco.apps.core.site import current
from agentco.apps.pages.services.data import DataError
from agentco.apps.pages.services.marketing import MarketingError
from agentco.apps.pages.services.monitor import MonitorError
from agentco.apps.pages.services.seller import SellerError

DEPARTMENT = "marketing"

READS = ("analytics", "messages")


@methods("GET")
@requires("marketing.view")
def read(request: HttpRequest, what: str) -> HttpResponse:
    if what not in READS:
        return answer({"error": "not found"}, 404)
    try:
        return answer(getattr(current().marketing, what)(request.GET))
    except MarketingError as exc:
        return answer({"error": str(exc)}, exc.status)
    except (MonitorError, service.ServiceError) as exc:
        return answer({"error": str(exc), "code": exc.code}, 503)
    except Exception as exc:  # noqa: BLE001 — a sentence for the page, not a dropped connection
        return answer({"error": first_line(exc)}, 500)


@methods("GET")
@requires("marketing.view")
def connections(request: HttpRequest) -> HttpResponse:
    """Marketing → Connections: the seller's bot first, then the marketing department's systems."""
    site = current()
    try:
        page = site.data.connections(lang_of(request), department=DEPARTMENT)
        bot = site.seller.bot()
    except (DataError, SellerError) as exc:
        return answer({"error": str(exc), "code": exc.code}, exc.status)
    except (MonitorError, service.ServiceError) as exc:
        return answer({"error": str(exc), "code": exc.code}, 503)
    except Exception as exc:  # noqa: BLE001
        return answer({"error": first_line(exc)}, 500)
    return answer({"bot": bot, **page})


@methods("POST")
@requires("seller.manage")
def seller_bot(request: HttpRequest) -> HttpResponse:
    try:
        body = json_body(request)
    except BodyError:
        return answer({"error": "bad json"}, 400)
    person, site = request.person, current()                           # type: ignore[attr-defined]
    try:
        if body.get("remove"):
            done = site.seller.remove_bot_token()
            if done["removed"]:
                audit_change(request, person, "seller.bot_removed")
        else:
            done = site.seller.set_bot_token(str(body.get("token") or ""))
            audit_change(request, person, "seller.bot_token", bot=done["bot"])
    except SellerError as exc:
        return answer({"error": str(exc), "code": exc.code}, exc.status)
    except (MonitorError, service.ServiceError) as exc:
        return answer({"error": str(exc), "code": exc.code}, 503)
    except Exception as exc:  # noqa: BLE001
        return answer({"error": first_line(exc)}, 500)
    changed = done["removed"] if "removed" in done else not done.get("same")
    restarted = bool(site.data.restart(Path(site.company_dir))) if changed else False   # the desk reads it at start
    return answer({**done, "restarted": restarted})


@methods("GET")
@requires("marketing.view")
def brands(request: HttpRequest) -> HttpResponse:
    try:
        return answer(current().brands.page())
    except service.ServiceError as exc:
        return answer({"error": str(exc), "code": exc.code}, 503)


def _brand_change(request: HttpRequest, remove: bool) -> HttpResponse:
    try:
        body = json_body(request)
    except BodyError:
        return answer({"error": "bad json"}, 400)
    person, lang = request.person, lang_of(request)                        # type: ignore[attr-defined]
    try:
        if remove:
            done = current().brands.remove(body, lang)
            audit_change(request, person, "marketing.brand_removed", brand=done["key"], name=done["name"],
                         tokens_removed=done["tokens_removed"])
        else:
            done = current().brands.save(body, lang)
            audit_change(request, person, "marketing.brand_saved", brand=done["key"], name=done["name"],
                         added=done["added"], fields=done["changed"], tokens=done["tokens"])
    except DataError as exc:
        return answer({"error": str(exc), "code": exc.code}, exc.status)
    except service.ServiceError as exc:
        return answer({"error": str(exc), "code": exc.code}, 503)
    return answer(done)


@methods("POST")
@requires("settings.manage")
def save_brand(request: HttpRequest) -> HttpResponse:
    return _brand_change(request, remove=False)


@methods("POST")
@requires("settings.manage")
def remove_brand(request: HttpRequest) -> HttpResponse:
    return _brand_change(request, remove=True)


def _brand_check(request: HttpRequest, typed: bool) -> HttpResponse:
    try:
        body = json_body(request)
    except BodyError:
        return answer({"error": "bad json"}, 400)
    if not typed:                                                           # a saved brand: only its key is read
        body = {"brand": str(body.get("brand") or "")}
    site = current()
    try:
        return answer(site.brands.check(body, lang_of(request), site.data.read))
    except DataError as exc:
        return answer({"error": str(exc), "code": exc.code}, exc.status)
    except service.ServiceError as exc:
        return answer({"error": str(exc), "code": exc.code}, 503)
    except Exception as exc:  # noqa: BLE001
        return answer({"error": first_line(exc)}, 500)


@methods("POST")
@requires("marketing.view")
def check_brand(request: HttpRequest) -> HttpResponse:
    """A saved brand checked with Meta, only reading: its ids and tokens, its ads and its posts."""
    return _brand_check(request, typed=False)


@methods("POST")
@requires("settings.manage")
def try_brand(request: HttpRequest) -> HttpResponse:
    """A brand as typed in its dialog, checked the same way before it is saved; nothing is written."""
    return _brand_check(request, typed=True)


def _ready(run: bool) -> HttpResponse:
    try:
        return answer(current().data.readiness(run=run))
    except (DataError, service.ServiceError) as exc:
        return answer({"error": str(exc), "code": getattr(exc, "code", "")}, 503)
    except Exception as exc:  # noqa: BLE001
        return answer({"error": first_line(exc)}, 500)


@methods("GET")
@requires("marketing.view")
def readiness(request: HttpRequest) -> HttpResponse:
    return _ready(False)


@methods("POST")
@requires("marketing.view")
def check_readiness(request: HttpRequest) -> HttpResponse:
    return _ready(True)
