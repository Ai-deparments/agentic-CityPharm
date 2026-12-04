"""The setup page (agentco/apps/pages/services/setup.py): the setup wizard answered in a browser, the company's zip, license and
documents uploaded, the company started and stopped, the full check, backups — on the server only (through the SSH
tunnel: never at the public address, core.middleware), for settings.view, each change by what it changes.

    GET  /api/setup/overview · doctor · logs · backups · events (a wizard step's events, server-sent)
    POST /api/setup/step · answer · cancel · service · backups · documents/delete      (JSON)
    POST /api/setup/license · company · documents                                     (a file as the request's body)
    POST /api/setup/accounts      the last step: the first web accounts (with the one-time key only)
"""

from __future__ import annotations

import functools
import json
from pathlib import Path
from typing import Any, Callable, Optional, Tuple

from django.contrib.auth import login as sign_in
from django.http import HttpRequest, HttpResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.debug import sensitive_variables

from agentco.apps.accounts.access import forbidden, requires, who
from agentco.apps.core.http import BodyError, answer, event_stream, first_line, json_body, lang_of, live_stream, methods, refuse
from agentco.apps.core.middleware import accepts_upload, body_limit
from agentco.apps.core.site import current
from agentco.apps.accounts.rules import AccountError
from agentco.apps.accounts.permissions import Principal
from agentco.apps.pages.services.setup import COMPANY_ZIP_MB, DOC_MB, LICENSE_KB, SetupError

from .data import add_document, delete_document

View = Callable[..., HttpResponse]
# A wizard step is allowed by what it changes (settings.view starts none of these without it).
STEP_PERMISSION = {"new": "settings.manage", "key": "settings.manage", "company": "company.edit", "org": "agents.manage",
                   "telegram": "settings.manage", "fronts": "settings.manage", "webpublic": "settings.manage",
                   "connect": "settings.manage", "start": "settings.manage"}
ANSWER_BYTES = 64 * 1024               # a change on this page, as JSON: a wizard answer may be a pasted text


def _view(method: str, permission: str) -> Callable[[View], View]:
    """A setup page view: only `method`, only for `permission`; what cannot be done answers as a sentence for the page
    (SetupError: its status), never a dropped connection."""
    def wrap(view: View) -> View:
        @methods(method)
        @requires(permission)
        @functools.wraps(view)
        def run(request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponse:
            try:
                return view(request, *args, **kwargs)
            except SetupError as exc:
                return answer({"error": str(exc), "detail": exc.detail}, exc.status)
            except ValueError:                                  # BodyError too: not the JSON the page sends
                return answer({"error": "bad json" if method == "POST" else "bad request"}, 400)
            except Exception as exc:  # noqa: BLE001
                return answer({"error": first_line(exc)}, 500)
        return run
    return wrap


def reads(permission: str) -> Callable[[View], View]:
    return _view("GET", permission)


def changes(permission: str) -> Callable[[View], View]:
    def wrap(view: View) -> View:
        return _view("POST", permission)(body_limit(ANSWER_BYTES)(view))
    return wrap


def _own_step(session_id: Any, person: Optional[Principal]) -> Any:
    """The wizard step `session_id` when `person` started it (nobody answers another person's questions)."""
    session = current().setup.find(session_id)
    if session is None or person is None or getattr(session, "owner", person.key) != person.key:
        return None
    return session


# ---------------------------------------------------------------------------------------------------- reading
@reads("settings.view")
def overview(request: HttpRequest) -> HttpResponse:
    return answer(current().setup.overview(lang_of(request)))


@reads("settings.view")
def doctor(request: HttpRequest) -> HttpResponse:
    """The full check (`agentco doctor`)."""
    return answer({"items": current().setup.doctor(lang_of(request))})


@reads("settings.view")
def logs(request: HttpRequest) -> HttpResponse:
    return answer(current().setup.logs(int(request.GET.get("lines", "200") or 200), lang_of(request)))


@reads("settings.view")
def events(request: HttpRequest) -> HttpResponse:
    """A wizard step's events as server-sent events, from event ?from on (a reloaded page catches up)."""
    session = _own_step(request.GET.get("session", ""), request.person)
    if session is None:
        return answer({"error": "no such step"}, 404)
    sent = max(0, int(request.GET.get("from", "0") or 0))

    def poll(seconds: float) -> Tuple[bytes, bool]:
        nonlocal sent
        new, ended = session.wait(sent, seconds)          # ended: the step's last event ("end") is among them
        sent += len(new)
        return "".join(f"data: {json.dumps(e, ensure_ascii=False)}\n\n" for e in new).encode("utf-8"), ended
    site = current()
    return event_stream(request, site, live_stream(site.stopping, poll))


@methods("GET", "POST")
def backups(request: HttpRequest) -> HttpResponse:
    """GET: the backups made (settings.view). POST: one made, checked or switched on now (settings.manage)."""
    return list_backups(request) if request.method == "GET" else backup_action(request)


@reads("settings.view")
def list_backups(request: HttpRequest) -> HttpResponse:
    return answer(current().setup.backups(lang_of(request)))


# ---------------------------------------------------------------------------------------------------- the wizard
@changes("settings.view")
def step(request: HttpRequest) -> HttpResponse:
    """A wizard step started (its questions come as `events`), allowed by what it changes (STEP_PERMISSION)."""
    action, person = str(json_body(request).get("action") or ""), request.person
    need = STEP_PERMISSION.get(action)
    if need is not None and not person.can(need):
        return forbidden(request, need)
    session = current().setup.start(action, lang_of(request))
    session.owner = person.key
    return answer({"session": session.id})


@changes("settings.view")
def answer_step(request: HttpRequest) -> HttpResponse:
    """The answer to the question being asked, by the person who started the step."""
    data = json_body(request)
    session = _own_step(data.get("session"), request.person)
    if session is None or not session.answer(int(data.get("n") or 0), data.get("value")):
        return answer({"error": "not the question being asked"}, 409)
    return answer({"ok": True})


@changes("settings.view")
def cancel(request: HttpRequest) -> HttpResponse:
    session = _own_step(json_body(request).get("session"), request.person)
    if session is not None:
        session.cancel()
    return answer({"ok": True})


# ---------------------------------------------------------------------------------------------------- the company
@changes("settings.manage")
def service(request: HttpRequest) -> HttpResponse:
    """The company started, stopped or restarted, or its auto-start switched."""
    return answer(current().setup.service_action(str(json_body(request).get("action") or ""), lang_of(request)))


@changes("settings.manage")
def backup_action(request: HttpRequest) -> HttpResponse:
    return answer(current().setup.backup_action(str(json_body(request).get("action") or ""), lang_of(request)))


@changes("company.edit")
def remove_document(request: HttpRequest) -> HttpResponse:
    return answer(delete_document(request, request.person, json_body(request), lang_of(request)))


@_view("POST", "settings.manage")
@accepts_upload(LICENSE_KB * 1024)
def upload_license(request: HttpRequest) -> HttpResponse:
    """The company's license file (from our office) as the request's body."""
    return answer(current().setup.install_license(request.body, lang_of(request)))


@_view("POST", "settings.manage")
@accepts_upload(COMPANY_ZIP_MB * 2 ** 20)
def upload_company(request: HttpRequest) -> HttpResponse:
    """The company's zip from our office as the request's body: unpacked once, safely (agentco/apps/pages/services/setup.py)."""
    return answer(current().setup.install_company(request.body, lang_of(request)))


@_view("POST", "company.edit")
@accepts_upload(DOC_MB * 2 ** 20)
def upload_document(request: HttpRequest) -> HttpResponse:
    """A document as the request's body (?name, ?dept)."""
    return answer(add_document(request, request.person, request.body, lang_of(request)))


# ---------------------------------------------------------------------------------------------------- the first accounts
@csrf_exempt                       # it acts only for the one-time key's holder (never a cookie): 409 for anyone else
@methods("POST")
@sensitive_variables("data", "password")
def first_accounts(request: HttpRequest) -> HttpResponse:
    """The setup page's last step: the owner's web account (seeded with a one-time password, shown once, for the owner;
    role owner) and, when asked, the installer's own account (owner + installer: the departments and agents are ours
    to switch, permissions.INSTALLER_ONLY), signed in at once — so the page keeps working when the one-time key stops.
    Only with that key, so only before any web account exists."""
    from agentco.apps.accounts.models import WebUser
    from agentco.apps.accounts.views import BACKEND
    from agentco.apps.accounts.services import login_name, seed_owner
    from agentco.apps.accounts.rules import clean_username
    from agentco.apps.accounts.passwords import problem
    from agentco.resolver import load_company
    lang, site = lang_of(request), current()
    person = who(request)
    if person is None or person.realm != "operator":
        return refuse(request, 409, "web.accounts_exist")
    try:
        data = json_body(request)
    except BodyError:
        return answer({"error": "bad json"}, 400)
    folder, auth = site.setup.current(), site.auth
    if folder is None or auth is None:
        return refuse(request, 409, "auth.no_db")
    username, password = str(data.get("username") or "").strip(), str(data.get("password") or "")
    name = " ".join(str(data.get("name") or "").split())[:200] or None
    if username:                                      # checked before the owner's account exists: no half-way state
        try:
            username = clean_username(username)
        except AccountError as exc:
            return refuse(request, 400, exc.code)
        owner = next((p for p in load_company(Path(folder) / "company.yaml").people if p.owner), None)
        if username == login_name(" ".join(((owner.name if owner else "") or "Owner").split())):
            return refuse(request, 400, "web.name_owner", name=username)
        why = problem(password, username)
        if why:
            return refuse(request, 400, why)
    made = seed_owner(folder, auth=auth)
    if made is None:
        return refuse(request, 409, "web.accounts_exist")
    you = None
    if username:
        user = auth.accounts.create(username, password, name, None, ["owner", "installer"])
        sign_in(request, WebUser.objects.get(id=user["id"]), backend=BACKEND)
        you = user["username"]
    auth.note_account()
    return answer({"owner": {"username": made[0]["username"], "password": made[1]}, "you": you})
