"""Signing in and web accounts: /api/auth/… (docs/web-access.md). The same addresses and answers as before Django,
so the pages (the sign-in page, the monitor and its Accounts view) work unchanged.

    GET   state                                   for the sign-in page: no secrets, no account names
    GET   me · sessions                           who is signed in (with the CSRF value) · where
    GET   sso                                     a signed one-time link from the platform the pages are shown in (sso.py)
    GET   users · roles                           the Accounts view (users.manage)
    POST  login · logout · password               signing in and out, choosing a new password
    POST  users · users/<id> · users/<id>/password · users/<id>/signout     managing accounts (users.manage)

users.manage gives no more than its holder has: a role granting an installer-only permission (agents.manage,
permissions.INSTALLER_ONLY) is given, and an account holding one is changed in any way, only by someone who holds it
too — else the client's owner would be one role change, or one password reset, away from it (`_within_reach`). An
account limited to some departments never holds users.manage (permissions.within), so it limits nobody else.

Signing in is the one change made by someone not signed in yet: it checks its own way — the request must come from
this site (Origin), be JSON, and stay within LOGIN_THROTTLE attempts a minute per address. Signing in by the platform's
link (sso) is a GET with its own checks: the platform's signature, a short life, one use, and not from another site.
Every other change carries the session's CSRF value (Django's middleware), or the one-time key (access.KeyMiddleware).
"""

from __future__ import annotations

from typing import Any, Optional
from urllib.parse import quote, urlsplit

from django.contrib.auth import login as sign_in, logout as sign_out, update_session_auth_hash
from django.core.exceptions import ImproperlyConfigured
from django.db import DatabaseError
from django.http import HttpRequest, HttpResponse, HttpResponseRedirect
from django.middleware.csrf import get_token
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.debug import sensitive_variables

from hrapp import service
from hrapp.apps.core.http import BodyError, answer, json_body, lang_of, methods, refuse
from hrapp.apps.core.site import current
from hrapp.apps.accounts.rules import clean_departments, temporary_password
from hrapp.apps.accounts.services import describe as described
from hrapp.apps.accounts.rules import AccountError
from hrapp.apps.accounts.passwords import PasswordError
from hrapp.apps.accounts.permissions import PERMISSIONS, beyond

from . import sso as sso_link
from .access import accounts_exist, database_ready, requires, who
from .backends import LOGIN_THROTTLE
from .models import Role, WebSession, WebUser, audit, describe
from .sessions import IDLE

BACKEND = "hrapp.apps.accounts.backends.AccountBackend"


def csrf_failure(request: HttpRequest, reason: str = "") -> HttpResponse:
    """A change without this session's CSRF value: 401 when nobody is signed in (the page then signs in), else 403."""
    if who(request) is None:
        return refuse(request, 401, "auth.required")
    return refuse(request, 403, "auth.csrf")


def same_origin(request: HttpRequest) -> bool:
    origin = request.META.get("HTTP_ORIGIN")
    return not origin or urlsplit(origin).netloc == (request.META.get("HTTP_HOST") or "")


# ---------------------------------------------------------------------------------------------------- reading
def page_lang(site: Any) -> str:
    """The sign-in page's language before a person picks one (service.web_language): the company's choice for its
    pages, else its own language, else this server's; this server's while no company is set up here."""
    try:
        return service.web_language(site.company_dir if site else None)
    except service.ServiceError:
        return service.ui_lang()


@methods("GET")
def state(request: HttpRequest) -> HttpResponse:
    """For the sign-in page: no secrets, no account names."""
    site, person = current(), who(request)
    return answer({"company": site.company_name() if site else "", "lang": page_lang(site),
                   "local": not request.hrapp_public, "accounts": accounts_exist(), "database": database_ready(),
                   "signed_in": person is not None and person.realm != "operator",
                   "must_change_password": bool(person and person.must_change_password),
                   "brand": site.brand() if site else None})


@methods("GET")
@requires()
def me(request: HttpRequest) -> HttpResponse:
    """Who is signed in, what they may do, and this session's CSRF value (for a web account)."""
    person = request.person
    csrf = get_token(request) if person.realm == "staff" else None
    return answer({**(described(person, csrf) or {}), "local": not request.hrapp_public})


@methods("GET")
@requires()
def sessions(request: HttpRequest) -> HttpResponse:
    """Where this account is signed in."""
    person, rows = request.person, []
    if person.realm == "staff":
        rows = WebSession.objects.of_user(person.id, IDLE)
    return answer({"sessions": [{**r, "current": r["id"] == person.session_id} for r in rows]})


@methods("GET")
@requires("users.manage")
def roles(request: HttpRequest) -> HttpResponse:
    if not database_ready():
        return refuse(request, 503, "auth.no_db")
    lang = lang_of(request)
    return answer({"roles": Role.objects.listing(), "permissions": {k: v.get(lang, v["en"]) for k, v in PERMISSIONS.items()}})


# ---------------------------------------------------------------------------------------------------- signing in
@csrf_exempt                       # nobody is signed in yet: the checks are its own (this site, JSON, the throttle)
@methods("POST")
@sensitive_variables("data")
def login(request: HttpRequest) -> HttpResponse:
    if not same_origin(request):
        return refuse(request, 403, "auth.csrf")
    ip = request.client_ip
    if not LOGIN_THROTTLE.allow(ip):
        return refuse(request, 429, "auth.throttled", s=LOGIN_THROTTLE.retry_after(ip))
    try:
        data = json_body(request)
    except BodyError:
        return answer({"error": "bad json"}, 400)
    if not database_ready() or not accounts_exist():
        return refuse(request, 409, "auth.no_accounts")
    user, why = WebUser.objects.sign_in(str(data.get("login") or ""), str(data.get("password") or ""), ip=ip)
    if user is None:
        return refuse(request, 401, {"locked": "auth.locked", "disabled": "auth.disabled"}.get(why, "auth.bad"))
    sign_in(request, user, backend=BACKEND)
    return answer(describe(user, None, get_token(request)))


SSO_REFUSED = "/login?sso=0"


@methods("GET")
@sensitive_variables("given")
def sso(request: HttpRequest) -> HttpResponse:
    """A sign-in link from the platform these pages are shown inside (accounts/sso.py): the same session, cookie and
    audit as a password sign-in, then on to `next` (the HR pages only). Any refusal goes to the sign-in page, with no
    reason given. A GET changes nothing for another site: the link is signed by the platform's key, opens once, and a
    browser that says it comes from another site (Sec-Fetch-Site) is refused, so no one can sign a person in as
    someone else from their own page. A temporary password is replaced first, as after a password sign-in."""
    if (request.META.get("HTTP_SEC_FETCH_SITE") or "none").lower() not in sso_link.FETCH_SITES:
        return HttpResponseRedirect(SSO_REFUSED)
    params = request.GET
    login_given = params.get("u") or ""
    given = params.get("s") or ""
    if not sso_link.check(login_given, params.get("e") or "", params.get("n") or "", given):
        return HttpResponseRedirect(SSO_REFUSED)
    ip, accounts = request.client_ip, WebUser.objects
    try:
        user = accounts.by_login(login_given)
        if user is None or not user.is_active or (user.locked_until is not None and user.locked_until > timezone.now()):
            why = "unknown" if user is None else ("disabled" if not user.is_active else "locked")
            audit("auth.sso_failed", accounts.db, login=login_given[:80], why=why, ip=ip)
            return HttpResponseRedirect(SSO_REFUSED)
    except (DatabaseError, ImproperlyConfigured):
        return HttpResponseRedirect(SSO_REFUSED)
    sign_in(request, user, backend=BACKEND)
    audit("auth.sso", accounts.db, user=user.username, ip=ip)
    after = sso_link.safe_next(params.get("next"))
    if user.must_change_password:          # the sign-in page asks for their own password first, then goes on
        return HttpResponseRedirect(f"/login?next={quote(after, safe='/')}")
    return HttpResponseRedirect(after)


@methods("POST")
@requires()
def logout(request: HttpRequest) -> HttpResponse:
    try:
        json_body(request)                 # a change is a JSON object (`{}`), read in full like every other
    except BodyError:
        return answer({"error": "bad json"}, 400)
    person = request.person
    if person.realm == "staff":
        audit("auth.logout", WebUser.objects.db, user=person.username, ip=request.client_ip)
        sign_out(request)                  # the session ends now (revoked) and the browser forgets its cookie
    return answer({"ok": True})


@methods("POST")
@requires()
@sensitive_variables("data")
def password(request: HttpRequest) -> HttpResponse:
    """A new password for the account signed in: its other sessions end; this one goes on under a new key."""
    if request.person.realm != "staff":
        return refuse(request, 400, "auth.not_account")
    try:
        data = json_body(request)
    except BodyError:
        return answer({"error": "bad json"}, 400)
    user = request.user
    if not user.check_password(str(data.get("current") or "")):
        return refuse(request, 400, "auth.current_wrong")
    try:
        user.change_password(str(data.get("new") or ""), by=user.id, keep_session=request.session.row_id)
    except (AccountError, PasswordError) as exc:
        return refuse(request, 400, exc.code)
    update_session_auth_hash(request, user)
    return answer({"ok": True})


# ---------------------------------------------------------------------------------------------------- managing accounts
@methods("GET", "POST")
@requires("users.manage")
@sensitive_variables("data", "given", "pw")
def users(request: HttpRequest) -> HttpResponse:
    """GET: every account. POST: a new account, with the password given or a one-time one (shown once)."""
    if not database_ready():
        return refuse(request, 503, "auth.no_db")
    if request.method == "GET":
        return answer({"users": WebUser.objects.everyone()})
    try:
        data = json_body(request)
    except BodyError:
        return answer({"error": "bad json"}, 400)
    given = str(data.get("password") or "")
    pw = given or temporary_password()
    roles = data.get("roles") or ["viewer"]
    refusal = _within_reach(request, roles=roles) or _unknown_departments(request, data)
    if refusal is not None:
        return refusal
    try:
        made = WebUser.objects.create_user(str(data.get("username") or ""), pw, data.get("display_name"),
                                           data.get("email"), roles, by=_by(request), temporary=not given,
                                           departments=data.get("departments"), relaxed=bool(given))
    except (AccountError, PasswordError) as exc:
        return refuse(request, 400, exc.code, **(getattr(exc, "detail", {}) or {}))
    return answer({"user": WebUser.objects.account(made.id), "temporary_password": None if given else pw})


@methods("POST")
@requires("users.manage")
@sensitive_variables("data", "pw")
def user(request: HttpRequest, user_id: int, action: str = "") -> HttpResponse:
    """users/<id>: name, e-mail, roles, departments (a list, or null for every one), enabled · users/<id>/password: a
    new one-time password (every session ends) · users/<id>/signout: every session ends."""
    if not database_ready():
        return refuse(request, 503, "auth.no_db")
    try:
        data = json_body(request)
    except BodyError:
        return answer({"error": "bad json"}, 400)
    by, accounts = _by(request), WebUser.objects
    refusal = (_within_reach(request, user_id=user_id, roles=(data.get("roles") or []) if "roles" in data else None)
               or _unknown_departments(request, data))
    if refusal is not None:
        return refusal
    try:
        if action == "password":
            pw = temporary_password()
            accounts.must(user_id).change_password(pw, by=by, temporary=True)
            return answer({"temporary_password": pw})
        if action == "signout":
            return answer({"ended": WebSession.objects.end_user(user_id)})
        if "display_name" in data or "email" in data:
            accounts.update_profile(user_id, data.get("display_name"), data.get("email", ""), by=by)
        if "roles" in data:
            accounts.set_roles(user_id, data.get("roles") or [], by=by)
        if "departments" in data:
            accounts.set_departments(user_id, data.get("departments"), by=by)
        if "status" in data:
            accounts.set_status(user_id, str(data.get("status")), by=by)
        return answer({"user": accounts.account(user_id)})
    except (AccountError, PasswordError) as exc:
        return refuse(request, 400, exc.code, **(getattr(exc, "detail", {}) or {}))


def _within_reach(request: HttpRequest, roles=None, user_id: Optional[int] = None) -> Optional[HttpResponse]:
    """The refusal when these roles would give, or this account holds, an installer-only permission the person asking
    does not hold (permissions.beyond); None when it is theirs to do."""
    have, over = request.person.permissions, frozenset()
    if roles is not None:
        over = beyond(have, Role.objects.grants_for(roles if isinstance(roles, (list, tuple)) else [roles]))
    if not over and user_id is not None:
        over = beyond(have, Role.objects.grants_of(int(user_id))[1])
    if over:
        return refuse(request, 403, "user.installer_only", extra={"permission": sorted(over)[0]})
    return None


def _unknown_departments(request: HttpRequest, data: dict) -> Optional[HttpResponse]:
    """The refusal when the departments sent are not a list of the company's own (None: they are, none were sent, or
    the company's plan cannot be read now: an id it does not know would only show its account less)."""
    try:
        wanted = clean_departments(data.get("departments"))
    except AccountError as exc:
        return refuse(request, 400, exc.code)
    site = current()
    if not wanted or site is None:
        return None
    try:
        have = set(site.monitor.org().get("departments") or {})
    except Exception:  # noqa: BLE001
        return None
    missing = [d for d in wanted if d not in have]
    return refuse(request, 400, "user.department_unknown", dept=", ".join(missing)) if missing else None


def _by(request: HttpRequest) -> Optional[int]:
    """Who made a change, for the audit: the web account's id (the one-time key's holder has none)."""
    return request.person.id if request.person.realm == "staff" else None
