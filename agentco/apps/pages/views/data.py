"""The Data pages (docs/data.md): the company's systems (connections), its documents, its spreadsheets and its
departments. Every change is audited (agent `web`, `data.*`, `org.changed`), names only, never a key's value; a key
typed to try is checked by `agentco check` in a separate process (agentco/apps/pages/services/data.py).

    GET  /api/data/connections · documents · documents/search · sheets · departments
    POST /api/data/connections/{check,connect,keys,mode,signin,switch} · documents/{delete,read} · departments/apply
    POST /api/data/bots/add {label, agent, token} · bots/remove {id}         (the Telegram bots: services/bots.py; the
                                                                              list comes with connections as `bots`)
    POST /api/data/sheets/{preview,check,save,remove,delete}                 (JSON; a Google sheet: its address, range)
    POST /api/data/documents/upload · sheets/upload · sheets/replace         (a file as the request's body)
"""

from __future__ import annotations

import functools
from typing import Any, Callable, Dict

from django.http import HttpRequest, HttpResponse

from agentco import service
from agentco.apps.accounts.access import audit_change, requires
from agentco.apps.core.http import BodyError, answer, json_body, lang_of, methods
from agentco.apps.core.middleware import accepts_upload
from agentco.apps.core.site import current
from agentco.apps.pages.services import signin as signing
from agentco.apps.pages.services.data import DataError
from agentco.apps.pages.services.setup import DOC_MB, SetupError
from agentco.apps.pages.services.sheets import SHEET_MB

View = Callable[..., HttpResponse]


def _view(method: str, permission: str) -> Callable[[View], View]:
    """A Data page's view: only `method`, only for `permission`; what cannot be done answers as the page shows it."""
    def wrap(view: View) -> View:
        @methods(method)
        @requires(permission)
        @functools.wraps(view)
        def run(request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponse:
            try:
                return view(request, *args, **kwargs)
            except BodyError:
                return answer({"error": "bad json"}, 400)
            except (DataError, SetupError) as exc:
                return answer({"error": str(exc), "code": getattr(exc, "code", "")}, exc.status)
            except service.ServiceError as exc:                      # the company's database or service away
                return answer({"error": str(exc), "code": exc.code}, 503)
        return run
    return wrap


def reads(permission: str) -> Callable[[View], View]:
    return _view("GET", permission)


def changes(permission: str) -> Callable[[View], View]:
    return _view("POST", permission)


# ---------------------------------------------------------------------------------------------------- connections
@reads("settings.view")
def connections(request: HttpRequest) -> HttpResponse:
    """The systems, and the company's Telegram bots (`bots`: whether each token is set, never a token)."""
    site, lang = current(), lang_of(request)
    return answer({**site.data.connections(lang), "bots": site.bots.overview(lang)})


@changes("settings.manage")
def check_connection(request: HttpRequest) -> HttpResponse:
    """Keys typed to try, checked by the real connector in a separate process; nothing is saved."""
    body = json_body(request)
    return answer(current().data.check(str(body.get("connector") or ""), _values(body), lang_of(request)))


@changes("settings.manage")
def connect(request: HttpRequest) -> HttpResponse:
    body = json_body(request)
    connector, values = str(body.get("connector") or ""), _values(body)
    done = current().data.connect(connector, values, lang_of(request))
    audit_change(request, request.person, "data.connected", connector=connector, keys=sorted(k for k, v in values.items() if v))
    return answer(done)


@changes("settings.manage")
def save_keys(request: HttpRequest) -> HttpResponse:
    """Keys saved without changing how the system answers: the spreadsheet system's Google key (pasted, or its .json
    file's content), checked and kept on one line; the answer names the service account's e-mail, never the key."""
    body = json_body(request)
    connector, values = str(body.get("connector") or ""), _values(body)
    done = current().data.save_keys(connector, values, lang_of(request))
    audit_change(request, request.person, "data.keys_saved", connector=connector, keys=sorted(k for k, v in values.items() if v))
    return answer(done)


@changes("settings.manage")
def sign_in(request: HttpRequest) -> HttpResponse:
    """A system that is signed in to (a Higgsfield subscription): {connector, step: start | finish | forget, pasted}. The
    pasted address and what comes of it are never audited or sent back."""
    body, lang = json_body(request), lang_of(request)
    connector, step = str(body.get("connector") or ""), str(body.get("step") or "")
    data = current().data
    if step == "start":
        done = signing.start(data, connector, lang)
        audit_change(request, request.person, "data.signin_started", connector=connector)
    elif step == "finish":
        done = signing.finish(data, connector, str(body.get("pasted") or ""), lang)
        audit_change(request, request.person, "data.connected", connector=connector, via="signin")
    elif step == "forget":
        done = signing.forget(data, connector, lang)
        audit_change(request, request.person, "data.signed_out", connector=connector)
    else:
        raise DataError("step: start, finish or forget", 400)
    return answer(done)


@changes("settings.manage")
def set_mode(request: HttpRequest) -> HttpResponse:
    body = json_body(request)
    connector, mode = str(body.get("connector") or ""), str(body.get("mode") or "")
    done = current().data.set_mode(connector, mode, lang_of(request))
    audit_change(request, request.person, "data.mode", connector=connector, mode=str(body.get("mode")))
    return answer(done)


@changes("settings.manage")
def switch(request: HttpRequest) -> HttpResponse:
    """Another system for a capability."""
    body = json_body(request)
    capability, connector = str(body.get("capability") or ""), str(body.get("connector") or "")
    done = current().data.switch(capability, connector, lang_of(request))
    audit_change(request, request.person, "data.switched", capability=capability, connector=connector, mode=done.get("mode"))
    return answer(done)


def _values(body: Dict[str, Any]) -> Dict[str, Any]:
    return body.get("values") if isinstance(body.get("values"), dict) else {}


# ---------------------------------------------------------------------------------------------------- Telegram bots
def _seller(request: HttpRequest) -> Any:
    """The seller desk's bot is the Marketing page's (seller.manage): its service only for those who may change it."""
    site = current()
    return (lambda: site.seller) if request.person.can("seller.manage") else None   # type: ignore[attr-defined]


@changes("settings.manage")
def add_bot(request: HttpRequest) -> HttpResponse:
    """A Telegram bot that answers as one agent: {label, agent, token}. The token is checked with Telegram and saved in
    the company's .env; it is never sent back, logged or audited (the bot's @name is)."""
    body = json_body(request)
    done = current().bots.add(body.get("label"), body.get("agent"), body.get("token"), lang_of(request),
                              seller=_seller(request))
    audit_change(request, request.person, "data.bot_added", id=done["id"], kind=done["kind"], agent=done["agent"],
                 label=str(body.get("label") or "").strip()[:60], bot=done["bot"], env=done["env"])
    return answer(done)


@changes("settings.manage")
def remove_bot(request: HttpRequest) -> HttpResponse:
    """A bot taken away with its token: {id} (never the main bot)."""
    body = json_body(request)
    done = current().bots.remove(body.get("id"), lang_of(request), seller=_seller(request))
    audit_change(request, request.person, "data.bot_removed", id=done["id"], kind=done["kind"], label=done["label"],
                 stranded=len(done["stranded"]))
    return answer(done)


# ---------------------------------------------------------------------------------------------------- documents
@reads("company.edit")
def documents(request: HttpRequest) -> HttpResponse:
    return answer(current().data.documents(lang_of(request)))


@reads("company.edit")
def search_documents(request: HttpRequest) -> HttpResponse:
    """What an agent would find: ?q, ?dept."""
    return answer(current().data.search(request.GET.get("q", "")[:500], request.GET.get("dept", ""), lang_of(request)))


@changes("company.edit")
def read_documents(request: HttpRequest) -> HttpResponse:
    """Read the documents again now (the agents see changes at once)."""
    json_body(request)
    return answer(current().data.read_now(lang_of(request)))


@changes("company.edit")
@accepts_upload(DOC_MB * 2 ** 20)
def upload_document(request: HttpRequest) -> HttpResponse:
    """A document as the request's body (?name, ?dept): what the agents of that department (or everyone) read."""
    return answer(add_document(request, request.person, request.body, lang_of(request)))


@changes("company.edit")
def remove_document(request: HttpRequest) -> HttpResponse:
    return answer(delete_document(request, request.person, json_body(request), lang_of(request)))


def add_document(request: HttpRequest, person: Any, body: bytes, lang: str) -> Dict[str, Any]:
    """A document saved where its department's agents read it, audited (the setup page uploads the same way)."""
    name, dept = request.GET.get("name", ""), request.GET.get("dept", "")
    done = current().setup.add_document(name, dept, body, lang)
    audit_change(request, person, "data.document_added", path=(f"{dept}/" if dept else "") + name, bytes=len(body))
    return done


def delete_document(request: HttpRequest, person: Any, body: Dict[str, Any], lang: str) -> Dict[str, Any]:
    path = str(body.get("path") or "")
    done = current().setup.delete_document(path, lang)
    audit_change(request, person, "data.document_deleted", path=path)
    return done


# ---------------------------------------------------------------------------------------------------- spreadsheets
@reads("settings.view")
def sheets(request: HttpRequest) -> HttpResponse:
    return answer(current().sheets.overview(lang_of(request)))


@changes("settings.manage")
def sheet_change(request: HttpRequest, action: str) -> HttpResponse:
    """The Spreadsheets page's changes (agentco/apps/pages/services/sheets.py): preview · check · save · remove · delete.
    A preview of a Google sheet sends {google: address or id, range}; a table from one, {source: {google, range}}."""
    body, lang, person, sheets = json_body(request), lang_of(request), request.person, current().sheets
    kind, table = str(body.get("kind") or ""), body.get("table") if isinstance(body.get("table"), dict) else {}
    if action == "preview" and body.get("google") is not None:
        return answer(sheets.preview_google({"google": body.get("google"), "range": body.get("range")}, body.get("sheet") or None,
                                            body.get("header_row") or None, kind or None, lang))
    if action == "preview":
        return answer(sheets.preview(str(body.get("file") or ""), body.get("sheet") or None,
                                     body.get("header_row") or None, kind or None, lang))
    if action == "check":
        return answer(sheets.check(kind, table, lang))
    if action == "save":
        done = sheets.save(kind, table, lang)
        where = {"google": done["google"]} if done.get("google") else {"file": table.get("file")}   # the sheet's id, never more
        audit_change(request, person, "data.sheet_saved", kind=kind, sheet=table.get("sheet"), **where)
    elif action == "remove":
        done = sheets.remove(kind, lang)
        audit_change(request, person, "data.sheet_removed", kind=kind)
    else:
        done = sheets.delete_file(str(body.get("file") or ""), lang)
        audit_change(request, person, "data.sheet_deleted", file=body.get("file"))
    return answer(done)


@changes("settings.manage")
@accepts_upload(SHEET_MB * 2 ** 20)
def sheet_upload(request: HttpRequest, action: str) -> HttpResponse:
    """A spreadsheet file as the request's body: a new one (upload: ?name, ?kind) or a newer copy of one in use
    (replace: ?kind, ?name)."""
    lang, one, body, sheets = lang_of(request), request.GET.get, request.body, current().sheets
    if action == "upload":
        done = sheets.upload(one("name", ""), body, one("kind") or None, lang)
        audit_change(request, request.person, "data.sheet_uploaded", file=done.get("file"), bytes=len(body))
    else:
        done = sheets.replace(one("kind", ""), one("name", ""), body, lang)
        audit_change(request, request.person, "data.sheet_replaced", kind=one("kind", ""), bytes=len(body))
    return answer(done)


# ---------------------------------------------------------------------------------------------------- departments
@reads("settings.view")
def departments(request: HttpRequest) -> HttpResponse:
    return answer(current().org_page.overview(lang_of(request)))


@changes("agents.manage")
def apply_departments(request: HttpRequest) -> HttpResponse:
    """Departments and agents switched on and off together (agentco/apps/pages/services/org.py)."""
    body = json_body(request)
    done = current().org_page.apply(body.get("departments") or {}, body.get("agents") or {}, lang_of(request))
    audit_change(request, request.person, "org.changed", on=[c["id"] for c in done["changed"] if c["on"]],
                 off=[c["id"] for c in done["changed"] if not c["on"]])
    return answer(done)
