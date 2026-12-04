"""The owner's business page (agentco/apps/pages/services/business.py, docs/business-home.md), for business.view.

    GET  /api/business?lang=            the page: top, attention, second, available, empty
    GET  /api/business/block?id=&lang=  one block: its card, what is behind it, today's readings, the last 30 closes
    POST /api/business/layout           this account's own layout {"blocks": [{"id", "hidden"}]} → the page
    GET  /api/business/stream           server-sent {"type": "pulse"} when a newer reading is kept
"""

from __future__ import annotations

import functools
import time
from typing import Any, Callable, Iterator, Optional, Tuple

from django.http import HttpRequest, HttpResponse

from agentco import service
from agentco.apps.accounts.access import audit_change, requires
from agentco.apps.core.http import (BodyError, answer, event_stream, first_line, json_body, lang_of, live_stream, methods,
                                    refuse, sse)
from agentco.apps.core.middleware import body_limit
from agentco.apps.core.site import current
from agentco.apps.pages.services.business import BusinessError
from agentco.apps.pages.services.monitor import MonitorError
from agentco.apps.pages.views.monitor import whole_company   # the business home is whole-company: not for a limited account

CHECK_EVERY = 5.0       # seconds between looks for a newer reading


def guarded(view: Callable[..., HttpResponse]) -> Callable[..., HttpResponse]:
    @functools.wraps(view)
    def run(request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponse:
        try:
            return view(request, *args, **kwargs)
        except BusinessError as exc:
            return answer({"error": str(exc)}, exc.status)
        except (MonitorError, service.ServiceError) as exc:
            return answer({"error": str(exc), "code": exc.code}, 503)
        except Exception as exc:  # noqa: BLE001 — a sentence for the page, not a dropped connection
            return answer({"error": first_line(exc)}, 500)
    return run


def _user(request: HttpRequest) -> Optional[int]:
    """The web account (web_users.id) whose layout this is; None for the terminal's one-time key."""
    person = request.person
    return person.id if person.realm == "staff" else None


@methods("GET")
@requires("business.view")
@whole_company
@guarded
def overview(request: HttpRequest) -> HttpResponse:
    return answer(current().business.overview(_user(request), lang_of(request)))


@methods("GET")
@requires("business.view")
@whole_company
@guarded
def provider(request: HttpRequest) -> HttpResponse:
    """Whether the agents' model provider is connected — the business page's indicator reads this."""
    return answer(current().business.provider())


def connecting(view: Callable[..., HttpResponse]) -> Callable[..., HttpResponse]:
    """Connecting Claude (services/connect.py): a refusal it names (a wrong code, a rejected key) in the page's
    language; never the key or the code back."""
    from agentco.apps.pages.services.connect import ConnectError

    @functools.wraps(view)
    def run(request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponse:
        try:
            return view(request, *args, **kwargs)
        except ConnectError as exc:
            return refuse(request, exc.status, exc.code, detail=exc.detail)
        except BodyError:
            return answer({"error": "bad json"}, 400)
    return run


def _by(request: HttpRequest) -> str:
    return str(request.person.name or request.person.username or "web")[:200]


@methods("POST")
@requires("settings.manage")
@whole_company
@guarded
@connecting
def provider_check(request: HttpRequest) -> HttpResponse:
    """A free check now; the indicator shows the truth at once."""
    return answer(current().business.check_provider(_by(request)))


@methods("POST")
@requires("settings.manage")
@whole_company
@guarded
@connecting
def provider_login(request: HttpRequest) -> HttpResponse:
    """Start signing in with the Claude subscription: the sign-in link to open in one's own browser."""
    done = current().business.login_start()
    audit_change(request, request.person, "provider.login_started")
    return answer(done)


@methods("POST")
@requires("settings.manage")
@whole_company
@body_limit(2000)
@guarded
@connecting
def provider_login_code(request: HttpRequest) -> HttpResponse:
    """The code the sign-in page gave: the subscription is connected (or the refusal says why)."""
    body = json_body(request)
    done = current().business.login_code(str(body.get("code") or ""), _by(request))
    audit_change(request, request.person, "provider.connected", via="subscription")
    return answer(done)


@methods("POST")
@requires("settings.manage")
@whole_company
@guarded
@connecting
def provider_login_cancel(request: HttpRequest) -> HttpResponse:
    current().business.login_cancel()
    return answer({"ok": True})


@methods("POST")
@requires("settings.manage")
@whole_company
@body_limit(2000)
@guarded
@connecting
def provider_token(request: HttpRequest) -> HttpResponse:
    """A setup token from `claude setup-token`: checked, saved, used from the next question. Never comes back, nor goes
    in the audit."""
    body = json_body(request)
    done = current().business.save_token(str(body.get("token") or ""), _by(request))
    audit_change(request, request.person, "provider.connected", via="token")
    return answer(done)


@methods("POST")
@requires("settings.manage")
@whole_company
@guarded
@connecting
def provider_disconnect(request: HttpRequest) -> HttpResponse:
    """Claude cut off (the key or token emptied, this server's sign-in ended), to connect another account."""
    done = current().business.disconnect(_by(request))
    audit_change(request, request.person, "provider.disconnected", via=done.get("via"))
    return answer(done)


@methods("POST")
@requires("settings.manage")
@whole_company
@body_limit(2000)
@guarded
@connecting
def provider_key(request: HttpRequest) -> HttpResponse:
    """An API key: checked, saved, used from the next question. The key never comes back, nor goes in the audit."""
    body = json_body(request)
    done = current().business.save_key(str(body.get("key") or ""), _by(request))
    audit_change(request, request.person, "provider.connected", via="api")
    return answer(done)


@methods("GET")
@requires("business.view")
@whole_company
@guarded
def block(request: HttpRequest) -> HttpResponse:
    return answer(current().business.block(str(request.GET.get("id") or ""), lang_of(request)))


@methods("POST")
@requires("business.view")
@whole_company
@body_limit(20000)
@guarded
def layout(request: HttpRequest) -> HttpResponse:
    try:
        body = json_body(request)
    except BodyError:
        return answer({"error": "bad json"}, 400)
    user = _user(request)
    if user is None:
        return answer({"error": "a web account keeps a layout"}, 403)
    page = current().business.save_layout(user, body, lang_of(request))
    audit_change(request, request.person, "business.layout",
                 blocks=[e.get("id") for e in body.get("blocks") or [] if isinstance(e, dict)][:40])
    return answer(page)


@methods("GET")
@requires("business.view")
@whole_company
def stream(request: HttpRequest) -> HttpResponse:
    site = current()
    business = site.business

    def events() -> Iterator[bytes]:
        seen = {"at": business.newest(), "checked": time.monotonic()}

        def poll(seconds: float) -> Tuple[bytes, bool]:
            wait = max(0.0, CHECK_EVERY - (time.monotonic() - seen["checked"]))
            if wait > 0:
                site.stopping.wait(min(seconds, wait))
                if time.monotonic() - seen["checked"] < CHECK_EVERY:
                    return b"", False
            seen["checked"] = time.monotonic()
            try:
                newest = business.newest()
            except Exception:  # noqa: BLE001 — the database is away for a moment: look again later
                return b"", False
            if newest != seen["at"]:
                seen["at"] = newest
                return sse({"type": "pulse"}), False
            return b"", False
        yield from live_stream(site.stopping, poll)
    return event_stream(request, site, events())
