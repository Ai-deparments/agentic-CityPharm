"""Who is asking, and may they: the pages' rules (docs/web-access.md, decisions/011), for every Django view.

    staff     a signed-in web account (Django's request.user): the permissions of its roles
    operator  the holder of the one-time key the terminal printed — only while the company has no web account, only
              on this computer (never at the public address), sent as a header or ?t=, never a cookie. Everything
              but web accounts; it makes no accounts by itself

A view states what it needs with `@requires("monitor.view")` (like a Laravel route's `can:` middleware) and finds
who is asking in `request.person`; a view whose permission depends on the address calls `guard(request, permission)`
itself. Both answer 401 when nobody is signed in, 403 while they must choose their own password (the routes that need
no permission stay open), and 403 without the permission. A change also carries the session's CSRF value (Django's
CSRF middleware); a request with the one-time key is exempt, since another site can neither send it nor read it
(KeyMiddleware).
"""

from __future__ import annotations

import functools
import secrets
from typing import Any, Callable, Optional, Tuple

from django.core.exceptions import ImproperlyConfigured
from django.db import DatabaseError
from django.http import HttpRequest, HttpResponse

from agentco.apps.core.http import refuse
from agentco.apps.core.site import current
from agentco.apps.accounts.permissions import INSTALLER_ONLY, OPERATOR, Principal

def database_ready() -> bool:
    """Whether there are web accounts to read: the company the pages show has its database (a fresh server has none
    until the setup makes it). With no site served (Django's test client, manage.py) it is the settings' default."""
    site = current()
    return site is None or site.database() is not None


def accounts_exist() -> bool:
    """Whether anyone can sign in yet; until then the one-time key opens the pages."""
    site = current()
    if site is not None:
        return site.accounts_exist()
    from .models import WebUser
    try:
        return WebUser.objects.active_count() > 0
    except (DatabaseError, ImproperlyConfigured):
        return False


def key_holder(request: HttpRequest) -> bool:
    """The one-time key, while it opens anything: a site served here, no web account yet, this computer."""
    site = current()
    if site is None or getattr(request, "agentco_public", False) or getattr(request, "agentco_front", None) is not None:
        return False
    given = request.headers.get("X-Agentco-Token") or request.GET.get("t", "")
    return bool(given) and secrets.compare_digest(given, site.token) and not site.accounts_exist()


def who(request: HttpRequest, key: bool = True) -> Optional[Principal]:
    """The person behind this request: a signed-in web account, or — `key` — the holder of the one-time key.
    Worked out once per request (for the account it was asked about)."""
    user = getattr(request, "user", None)
    if key:
        cached = getattr(request, "_agentco_who", None)
        if cached is not None and cached[0] is user:
            return cached[1]
    found: Optional[Principal] = None
    try:
        if user is not None and user.is_authenticated:
            found = user.principal(getattr(getattr(request, "session", None), "row_id", None))
    except (DatabaseError, ImproperlyConfigured):          # the database away, or none yet: not signed in
        found = None
    if found is None and key and key_holder(request):
        found = OPERATOR
    if key:
        request._agentco_who = (user, found)               # type: ignore[attr-defined]
    return found


def guard(request: HttpRequest, permission: Optional[str] = None) -> Tuple[Optional[Principal], Optional[HttpResponse]]:
    """(who, None) when they may do `permission` (None: anyone signed in), else (None, the refusal to send)."""
    person = who(request)
    if person is None:
        return None, refuse(request, 401, "auth.required")
    if person.must_change_password and permission is not None:
        return None, refuse(request, 403, "auth.password_change")
    if permission is not None and not person.can(permission):
        return None, forbidden(request, permission)
    return person, None


def forbidden(request: HttpRequest, permission: str) -> HttpResponse:
    """The 403 for someone without `permission`: an installer-only one says who does it (no role of theirs would)."""
    code = "auth.installer_only" if permission in INSTALLER_ONLY else "auth.forbidden"
    return refuse(request, 403, code, extra={"permission": permission})


def requires(permission: Optional[str] = None) -> Callable[[Callable[..., HttpResponse]], Callable[..., HttpResponse]]:
    """A view for those who may do `permission` (None: anyone signed in): it runs with `request.person` (who is
    asking), or the refusal is sent instead (guard)."""
    def wrap(view: Callable[..., HttpResponse]) -> Callable[..., HttpResponse]:
        @functools.wraps(view)
        def guarded(request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponse:
            person, refusal = guard(request, permission)
            if refusal is not None:
                return refusal
            request.person = person                       # type: ignore[attr-defined]
            return view(request, *args, **kwargs)
        return guarded
    return wrap


class KeyMiddleware:
    """A request carrying the one-time key (a header or ?t=, never a cookie) cannot be forged by another site, so
    Django's CSRF check is not asked of it — while the key opens anything at all."""

    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]):
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        if key_holder(request):
            request._dont_enforce_csrf_checks = True        # type: ignore[attr-defined]
        return self.get_response(request)


def audit_change(request: HttpRequest, person: Principal, event: str, **detail: Any) -> None:
    """A change made on a page, in the audit table (agent `web`): who, and from where. Names only, never a key's
    value. The change is made by now: a failed write is reported in the server's log, not to the page."""
    import sys

    from .managers import audit
    from .models import WebUser
    if not database_ready():
        return
    try:
        audit(event, WebUser.objects.db, **dict(detail, user=person.username or person.realm,
                                               ip=getattr(request, "client_ip", None)))
    except Exception as exc:  # noqa: BLE001
        sys.stderr.write(f"agentco ui: audit {event} not written: {exc}\n")
