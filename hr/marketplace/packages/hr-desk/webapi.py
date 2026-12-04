"""hr_api — the HR dashboard's own API for HR's agent (the owner, 02.12: «Агент должен уметь всё, что может дашборд —
увольнять, отправлять в архив и т.д.» and «не надо делать для каждой функции отдельный инструмент»).

One tool, two modes:

- `hr_api(method="LIST", path="employees")` — the catalog: every address under /api/hr/ with its methods, the page
  permission it needs, whether the asker holds it, and one line of what it does, collected on each call from the
  urlpatterns (hrapp/apps/hr/api.py) and the views' docstrings — a new section of the dashboard reaches the agent
  without a change here;
- `hr_api(method, path, body)` — the very Django view the dashboard calls, run in this process as the web account of the
  person who asked: the view checks the rights (its @requires, the section's .edit, the scope ALL / TEAM / SELF), so the
  agent can do exactly what this person can do on the pages, never more.

Whose account (`account_for`, decided in code from Engine.asker, never from the prompt): the HR web account bound to the
asker's Telegram (staff list → HR record → web account, payroll.agent.web_account_of); the owner without a bound one →
the owner's HR web account (role `owner`). Nobody asked (a schedule, a follow-up), a group, or no web account → refused.

The guard (the owner's rule: one general tool with a guard, a journal and a way back):

- GET runs freely (and is rolled back: a page that tidies something up while it reads changes nothing here);
- a change runs at once when the person asked for it — as pressing the button;
- except what cannot be undone or costs (`danger`): dismissal (OFFBOARDING / INACTIVE), archiving, deleting, more than
  BULK objects at once, anything about pay — that goes through the engine's approvals (Engine.propose): the exact call
  is kept, the person who asked confirms it in their own chat when they may decide HR's approvals (else HR's approvers
  do), and it runs once confirmed, still as the asker's web account;
- never (`refused_path`, the one list, tested): accounts, passwords and roles, keys and integrations (hh.uz, Odoo, the
  finance MCP, settings/integrations, billing), the employees' Mini App, live streams, anything outside /api/hr/;
- every change goes to the audit journal (`hr_api_write`: who asked, the agent, the method, the path, the body without
  personal fields, the answer's code) — the owner sees it on the monitor — and the view's own audit says
  `ip: agent:hr.head по слову <who>` (acting.by);
- the view's answer is cut to ANSWER_CHARS and reaches the model through the platform's masking like every tool's.
"""

from __future__ import annotations

import inspect
import json
import re
import sys
from contextlib import contextmanager
from typing import Any, Dict, Iterable, List, Optional, Tuple
from urllib.parse import parse_qsl, urlencode

PREFIX = "/api/hr/"
ANSWER_CHARS = 14000          # what the model reads of one answer (the engine cuts at 20 000, masking adds a little)
CATALOG_CHARS = 15000
BULK = 10                     # more objects than this in one call: asked first
WRITE = ("POST", "PUT", "PATCH", "DELETE")
METHODS = ("GET",) + WRITE
OUTSIDE = "only addresses of the HR dashboard's API (/api/hr/…) — nothing outside it"

# ------------------------------------------------------------------ never: the one list (tests/hr/test_hr_api.py)
# Patterns over the path after /api/hr/ (both the address asked and the urlpattern it resolves to are checked).
REFUSED = (
    (r"me(/.*)?", "the person's own account"),
    (r"roles(/.*)?", "roles and their rights"),
    (r"users(/.*)?", "web accounts"),
    (r"hh(/.*)?", "hh.uz keys and connection"),
    (r"settings/integrations(/.*)?", "integrations and their keys"),
    (r"settings/(subscription|billing|plans)(/.*)?", "subscription and billing"),
    (r"(payroll/)?finance[-/]mcp(/.*)?", "the finance MCP and its token"),
    (r"tuzilma/(import|sync)(/.*)?", "the Odoo import / sync and its settings"),
    (r"tma/.*", "the employees' Mini App (signed by Telegram, not by an account)"),
    (r"(.*/)?stream", "a live stream"),
)
# a word in any segment that names a secret or an outside system's door — also for sections added later
REFUSED_WORDS = re.compile(r"(?:^|[/_-])(token|tokens|key|keys|api-key|secret|secrets|password|passwords|credential|"
                           r"credentials|oauth|odoo|mcp|login|logout|session|sessions|integration|integrations)"
                           r"(?:[/_-]|$)", re.I)
SAFE_PATH = re.compile(r"^[\w\-.~@:+/]+$")
OFFBOARD_STATUS = {"OFFBOARDING", "INACTIVE", "TERMINATED", "LEFT"}
ARCHIVE_STATUS = {"ARCHIVED", "ARCHIVE", "CLOSED"}
DANGER_STEPS = {"delete": "delete", "remove": "delete", "destroy": "delete", "purge": "delete", "archive": "archive",
                "deactivate": "archive", "close": "archive", "finish": "archive", "terminate": "offboard"}


def refused_path(route: str) -> Optional[str]:
    """Why the agent may never call this address (route = the path after /api/hr/), or None."""
    route = str(route or "").strip("/")
    for pattern, why in REFUSED:
        if re.fullmatch(pattern, route, re.I):
            return why
    if REFUSED_WORDS.search(route):
        return "keys, accounts and outside systems"
    return None


def danger(method: str, route: str, body: Any) -> Optional[str]:
    """What makes this change one to confirm first: offboard | archive | delete | bulk | payroll — or None."""
    if method not in WRITE:
        return None
    segs = [s.lower() for s in str(route or "").strip("/").split("/") if s]
    if method == "DELETE":
        return "delete"
    if segs and segs[0] in ("payroll", "payslips", "finance"):
        return "payroll"
    status = str(body.get("status") or "").upper() if isinstance(body, dict) else ""
    if status in OFFBOARD_STATUS:
        return "offboard"
    if status in ARCHIVE_STATUS:
        return "archive"
    for s in segs[1:]:
        if s in DANGER_STEPS:
            return DANGER_STEPS[s]
    if _count(body) > BULK:
        return "bulk"
    return None


def _count(body: Any) -> int:
    """The largest list in a body (ids to change, rows to write)."""
    if isinstance(body, list):
        return max([len(body)] + [_count(v) for v in body if isinstance(v, (dict, list))])
    if isinstance(body, dict):
        return max([0] + [_count(v) for v in body.values() if isinstance(v, (dict, list))])
    return 0


# ------------------------------------------------------------------ the address
def split(path: Any, query: Any = None) -> Tuple[Optional[str], Dict[str, str], Optional[str]]:
    """(route after /api/hr/, query, refusal). Accepts «employees/7», «/api/hr/employees/7?x=1», «api/hr/…»."""
    text = str(path or "").strip()
    if "://" in text or "\\" in text or ".." in text or "//" in text:
        return None, {}, OUTSIDE
    text, _, qs = text.partition("?")
    if text.startswith("/"):
        if not text.startswith(PREFIX):
            return None, {}, OUTSIDE
        text = text[len(PREFIX):]
    elif text.startswith("api/hr/"):
        text = text[len("api/hr/"):]
    elif text.startswith("api/"):
        return None, {}, OUTSIDE
    route = text.strip("/")
    if not route or not SAFE_PATH.match(route):
        return None, {}, "an address is letters, digits, - and / only (like employees/emp-7/status)"
    params = dict(parse_qsl(qs, keep_blank_values=True))
    if isinstance(query, dict):
        params.update({str(k): "" if v is None else str(v) for k, v in query.items()})
    return route, params, None


# ------------------------------------------------------------------ the catalog, from the urlpatterns
def _walk(patterns: Iterable[Any], prefix: str = "") -> Iterable[Tuple[str, Any]]:
    from django.urls import URLResolver
    for p in patterns:
        if isinstance(p, URLResolver):
            yield from _walk(p.url_patterns, prefix + str(p.pattern))
        else:
            yield prefix + str(p.pattern), p.callback


def _layers(view: Any) -> Tuple[Optional[Tuple[str, ...]], Optional[str], Any]:
    """(methods, the page permission, the view's own function) of a view wrapped by @methods / @requires (their
    closures hold them; functools.wraps leads to the function inside)."""
    allowed, permission, fn, seen = None, None, view, 0
    while fn is not None and seen < 6:
        for cell in getattr(fn, "__closure__", None) or ():
            try:
                value = cell.cell_contents
            except ValueError:
                continue
            if allowed is None and isinstance(value, tuple) and value and all(v in METHODS for v in value):
                allowed = value
            elif permission is None and isinstance(value, str) and re.fullmatch(r"[a-z_]+(\.[a-z_*]+)+", value):
                permission = value
        nxt = getattr(fn, "__wrapped__", None)
        if nxt is None:
            break
        fn, seen = nxt, seen + 1
    return allowed, permission, fn


def _module_lines(module_name: str) -> List[str]:
    module = sys.modules.get(module_name)
    return [l.strip() for l in (inspect.getdoc(module) or "").splitlines()] if module is not None else []


def _plain(route: str) -> str:
    return re.sub(r"<(?:\w+:)?(\w+)>", r"<\1>", route)


def _shape(route: str) -> "re.Pattern[str]":
    """The route with any name in its <…> (docs write employees/<ref>, employees/<id>, employees/<str:ref>)."""
    parts = re.split(r"<[^>]*>", _plain(route))
    return re.compile("^" + "<[^>]*>".join(re.escape(p) for p in parts) + r"(\?.*)?$")


def _does(route: str, fn: Any, view: Any) -> str:
    """One line of what it does: the view's docstring, else the line of its module's docstring that names it."""
    own = inspect.getdoc(fn) or ""
    if own:
        return " ".join(own.split("\n\n")[0].split())[:220]
    shape = _shape(route)
    for line in _module_lines(getattr(view, "__module__", "")):
        words = line.replace('"', " ").replace(",", " ").split()
        if any(shape.match(w.strip("·()")) for w in words):
            return " ".join(line.split())[:220]
    return ""


BODY_KEY = re.compile(r"""(?:body|data|payload|json_body\(request\)|_body\(request\))(?:\.get\(|\[)\s*["'](\w+)["']""")
CALLED = re.compile(r"\b(services|service|cards|v2|sheet|calc)\.(\w+)\(")


def _fields(fn: Any) -> List[str]:
    """The JSON keys a view reads from its body — in its own code and one call down (services.create(…, body)): read
    from the source, so a new field reaches the catalog by itself. A hint, not a contract: the view's answer to a
    wrong body says what is missing."""
    seen: List[str] = []

    def scan(f: Any, depth: int) -> None:
        try:
            src = inspect.getsource(f)
        except (OSError, TypeError):
            return
        for key in BODY_KEY.findall(src):
            if key not in seen:
                seen.append(key)
        if depth:
            for mod, name in CALLED.findall(src):
                target = getattr((getattr(f, "__globals__", {}) or {}).get(mod), name, None)
                if callable(target):
                    scan(target, depth - 1)

    scan(fn, 1)
    return seen[:25]


def endpoints() -> List[Dict[str, Any]]:
    """Every address under /api/hr/ the agent may call, read now from the urlpatterns (refused ones left out)."""
    from hrapp.apps.hr import api
    out = []
    for route, view in _walk(api.urlpatterns):
        if refused_path(_plain(route)) or refused_path(route):
            continue
        allowed, permission, fn = _layers(view)
        entry: Dict[str, Any] = {"path": _plain(route), "methods": list(allowed or ("GET",)), "needs": permission or "",
                                 "does": _does(route, fn, view)}
        if any(m in WRITE for m in entry["methods"]):
            keys = _fields(fn)
            if keys:
                entry["body"] = keys
        if getattr(view, "accepts_upload", False):
            entry["file"] = "upload: a file body, not through hr_api"
        if any(m in WRITE for m in entry["methods"]):
            kind = danger("POST", _plain(route), {})
            if kind:
                entry["asks_first"] = kind
        out.append(entry)
    return out


def catalog(principal: Any, words: str = "") -> Dict[str, Any]:
    """The list for the agent: one section's addresses with what they do (words = a path's start or words), else every
    address in short, with how to ask for one section."""
    rows = endpoints()

    def mine(e: Dict[str, Any]) -> Optional[bool]:
        if principal is None or not e["needs"]:
            return None
        try:
            return bool(principal.can(e["needs"]))
        except Exception:  # noqa: BLE001 — a name the platform does not know: the view decides
            return None

    terms = [w for w in re.split(r"[\s,]+", str(words or "").strip().lower().strip("/")) if w and w not in ("?", "list")]
    if terms:
        hit = [e for e in rows if all(t in (e["path"] + " " + e["does"]).lower() for t in terms)]
        for e in hit:
            you = mine(e)
            if you is not None:
                e["you_may"] = you
        out: Dict[str, Any] = {
            "found": len(hit), "endpoints": hit,
            "how": "hr_api(method, path, body): put real ids in <…> (find them with a GET first). A change runs as the "
                   "asker's own web account; asks_first ones are confirmed by them first."}
        while len(json.dumps(out, ensure_ascii=False)) > CATALOG_CHARS and out["endpoints"]:
            out["endpoints"] = out["endpoints"][:-1]
            out["cut"] = f"{len(out['endpoints'])} of {len(hit)} shown: narrow the words"
        return out
    sections: Dict[str, int] = {}
    for e in rows:
        head = e["path"].split("/")[0]
        sections[head] = sections.get(head, 0) + 1
    out = {"sections": sections, "endpoints": [f"{','.join(e['methods'])} {e['path']}" for e in rows],
           "how": "hr_api(method='LIST', path='<section or words>') gives one section's addresses with what each does "
                  "and its body; then hr_api(method, path, body)."}
    while len(json.dumps(out, ensure_ascii=False)) > CATALOG_CHARS and out["endpoints"]:
        out["endpoints"] = out["endpoints"][: int(len(out["endpoints"]) * 0.9)]
        out["cut"] = "not every address shown: ask one section with method LIST"
    return out


# ------------------------------------------------------------------ whose account
def owner_account():
    from hrapp.apps.accounts.models import WebUser
    return WebUser.objects.filter(status="active", role_links__role__key="owner").order_by("id").first()


def account_for(person: Optional[Dict[str, Any]]):
    """(the web account to act as, None) or (None, the refusal): decided from who asked, never from the prompt."""
    from hrapp.apps.hr.agents import full
    if not person:
        return None, full.refusal("The HR dashboard is used only for a person's own request in a private chat (nobody "
                                  "asked here: a schedule or a follow-up). Nothing was done.")
    if person.get("in_group"):
        return None, full.refusal("Asked in a group: the HR dashboard is used only from a private chat with the bot. "
                                  "Nothing was done.")
    from hrapp.apps.accounts.models import WebUser
    user = None
    if person.get("telegram_id"):
        try:
            from hrapp.apps.hr.payroll.agent import web_account_of
            got = web_account_of(person.get("telegram_id"))
        except Exception:  # noqa: BLE001 — no HR tables: no account
            got = None
        if got:
            user = WebUser.objects.filter(id=got[0].id, status="active").first()
    if user is None and person.get("owner"):
        user = owner_account()
    if user is None:
        return None, full.refusal("This person has no HR web account bound to their Telegram (the staff list → HR "
                                  "record → web account), so the agent cannot act for them on the dashboard. The owner or "
                                  "HR binds it on the employee's page. Nothing was done.")
    return user, None


# ------------------------------------------------------------------ running the view
@contextmanager
def _transaction(keep: bool):
    from django.db import router, transaction

    from hrapp.apps.hr.core.models import EmployeeProfile
    db = router.db_for_write(EmployeeProfile) or "default"
    with transaction.atomic(using=db):
        box = {"keep": keep}
        try:
            yield box
        finally:
            if not box["keep"]:
                transaction.set_rollback(True, using=db)


def run_view(user: Any, method: str, route: str, params: Dict[str, str], body: Any, by: str) -> Tuple[int, Any]:
    """(HTTP status, the answer) of the view the dashboard calls at /api/hr/<route>, as `user`. The request is built
    here (RequestFactory) and handed to the resolved view; the view's own decorators check the rights. A refused or
    failed change is rolled back; a read always is."""
    from django.test import RequestFactory
    from django.urls import Resolver404, resolve
    path = PREFIX + route
    try:
        match = resolve(path)
    except Resolver404:
        return 404, {"error": f"no such address: {path} (see hr_api method LIST)", "code": "not_found"}
    pattern = str(getattr(match, "route", "") or "")
    if not pattern.startswith(PREFIX.lstrip("/")):
        return 403, {"error": OUTSIDE, "code": "refused"}
    why = refused_path(pattern[len(PREFIX.lstrip("/")):])
    if why:
        return 403, {"error": f"refused: {why} — never through the agent", "code": "refused"}
    allowed, _, _ = _layers(match.func)
    if allowed and method not in allowed:
        return 405, {"error": f"{path} takes {', '.join(allowed)}, not {method}", "code": "method"}
    if method in WRITE and getattr(match.func, "accepts_upload", False):
        return 400, {"error": "this address takes a file; the agent cannot send one — say where on the page to upload it",
                     "code": "file"}
    rf = RequestFactory(HTTP_HOST="127.0.0.1")
    if method == "GET":
        request = rf.get(path, params)
    else:
        data = json.dumps(body if body is not None else {}, ensure_ascii=False).encode("utf-8")
        request = rf.generic(method, path + (("?" + urlencode(params)) if params else ""), data,
                             content_type="application/json")
    request.user = user
    request._dont_enforce_csrf_checks = True            # no browser and no cookie: nothing another site could forge
    request.client_ip = by                              # the view's own audit says who: agent:… по слову …
    with _transaction(keep=method in WRITE) as box:
        try:
            response = match.func(request, *match.args, **match.kwargs)
        except Exception as exc:  # noqa: BLE001 — the agent gets the reason, nothing is kept
            box["keep"] = False
            return 500, {"error": f"{type(exc).__name__}: {str(exc)[:300]}", "code": "error"}
        status = int(getattr(response, "status_code", 500) or 500)
        if status >= 400:
            box["keep"] = False
    if getattr(response, "streaming", False):
        try:
            response.close()
        except Exception:  # noqa: BLE001
            pass
        return status, {"note": "a live stream: open it on the page"}
    kind = str(response.get("Content-Type", "") if hasattr(response, "get") else "")
    raw = bytes(getattr(response, "content", b"") or b"")
    if "json" in kind:
        try:
            return status, json.loads(raw.decode("utf-8") or "null")
        except ValueError:
            pass
    if kind.startswith("text/") and len(raw) < 4000:
        return status, {"text": raw.decode("utf-8", "replace")}
    return status, {"file": kind or "binary", "bytes": len(raw),
                    "note": "a file (a download): the agent does not pass it on; say where on the page to download it"}


def cut(data: Any, limit: int = ANSWER_CHARS) -> Tuple[Any, bool]:
    """The answer within `limit` characters of JSON: the longest list is shortened until it fits."""
    def size(x):
        return len(json.dumps(x, ensure_ascii=False, default=str))

    if size(data) <= limit:
        return data, False
    data = json.loads(json.dumps(data, ensure_ascii=False, default=str))

    def longest(x, best=None):
        if isinstance(x, list):
            if best is None or len(x) > len(best):
                best = x
            for v in x:
                best = longest(v, best)
        elif isinstance(x, dict):
            for v in x.values():
                best = longest(v, best)
        return best

    for _ in range(400):
        if size(data) <= limit:
            return data, True
        lst = longest(data)
        if not lst or len(lst) <= 1:
            break
        del lst[max(1, len(lst) * 3 // 4):]
    return {"partial": json.dumps(data, ensure_ascii=False, default=str)[:limit]}, True


# ------------------------------------------------------------------ the journal
PERSONAL = ("PHONE", "EMAIL", "BIRTHDATE", "ID", "CARD", "ADDRESS", "PRIVATE", "EMPLOYEE", "CUSTOMER", "PERSON", "name")


def safe_body(body: Any, depth: int = 0) -> Any:
    """The body for the journal: personal fields (by their name, hrapp/personal.py) hidden, long text cut."""
    from hrapp.personal import field_kind
    if depth > 4:
        return "…"
    if isinstance(body, dict):
        return {k: ("•••" if field_kind(k) in PERSONAL else safe_body(v, depth + 1)) for k, v in list(body.items())[:30]}
    if isinstance(body, list):
        return [safe_body(v, depth + 1) for v in body[:BULK + 2]] + (["…"] if len(body) > BULK + 2 else [])
    if isinstance(body, str):
        return body if len(body) <= 60 else body[:60] + "…"
    return body


# ------------------------------------------------------------------ the question asked first
ASK = {
    "uz": {"offboard": "{name}ni ishdan boʻshataymi?", "archive": "{name} arxivga oʻtkazilsinmi?",
           "delete": "{name} oʻchirilsinmi?", "bulk": "{count} ta yozuv birdaniga oʻzgartirilsinmi?",
           "payroll": "Ish haqi boʻyicha oʻzgarish: {what}. Bajaraymi?", "yes": "ha / yoʻq"},
    "ru": {"offboard": "Уволить {name}?", "archive": "Перевести {name} в архив?", "delete": "Удалить {name}?",
           "bulk": "Изменить сразу {count} записей?", "payroll": "Изменение по зарплате: {what}. Выполнить?",
           "yes": "да / нет"},
    "en": {"offboard": "Dismiss {name}?", "archive": "Archive {name}?", "delete": "Delete {name}?",
           "bulk": "Change {count} records at once?", "payroll": "A pay change: {what}. Go ahead?", "yes": "yes / no"},
}


def _name_of(data: Any) -> str:
    if not isinstance(data, dict):
        return ""
    for key in ("fullName", "full_name", "name", "title", "displayName"):
        if isinstance(data.get(key), str) and data[key].strip():
            return data[key].strip()
    first, last = data.get("firstName") or data.get("first_name"), data.get("lastName") or data.get("last_name")
    if first or last:
        return " ".join(str(x) for x in (first, last) if x)
    for value in data.values():
        if isinstance(value, dict):
            got = _name_of(value)
            if got:
                return got
    return ""


def question(kind: str, lang: str, method: str, route: str, body: Any, name: str) -> str:
    """The short question the person answers (first line), and the exact call under it."""
    words = ASK.get(lang) or ASK["uz"]
    shown = json.dumps(safe_body(body), ensure_ascii=False)[:300] if body else ""
    line = words[kind].format(name=name or route, count=_count(body), what=f"{method} {route} {shown}".strip())
    return f"{line} ({words['yes']})\n{method} {PREFIX}{route}" + (f" {shown}" if shown else "")


DONE = {"uz": "bajarildi", "ru": "выполнено", "en": "done"}


def done_line(lang: str, method: str, route: str, body: Any, name: str) -> str:
    """What the person reads when a change went through (an approved one too: Engine.run_approved shows `message`)."""
    status = body.get("status") if isinstance(body, dict) and isinstance(body.get("status"), str) else ""
    return (f"{name}: " if name else "") + (status or DONE.get(lang, DONE["uz"])) + f" ({method} {PREFIX}{route})"


# ------------------------------------------------------------------ the tool
def register(app, tool_ref: str = "hr-desk:hr_api"):
    from hrapp.runtime import acting

    def lang_of(person: Optional[Dict[str, Any]]) -> str:
        call = acting.current() or {}
        lang = str(call.get("lang") or (person or {}).get("language") or getattr(app.engine, "lang", "") or "uz")
        return "ru" if lang.startswith("ru") else ("en" if lang == "en" else "uz")

    def approved_asker(approval: Any) -> Optional[Dict[str, Any]]:
        """In an approved run nobody asks: the person whose question made the approval (approvals.asked_by, kept by
        the engine — never the model's words), as the company knows them."""
        try:
            from hrapp.apps.operations.models import Approval
            manager = getattr(app.store, "manager", None)
            rows = manager(Approval) if callable(manager) else Approval.objects     # where the engine keeps them
            kept = rows.filter(id=int(approval)).values_list("asked_by", flat=True).first()
        except Exception:  # noqa: BLE001
            kept = None
        if not kept or not str(kept).startswith("telegram:"):
            return None
        tid = str(kept).split(":", 1)[1]
        api = getattr(getattr(app, "hub", None), "api", None)
        found = None
        if api is not None and hasattr(api, "person"):
            try:
                found = api.person(telegram_id=tid)
            except Exception:  # noqa: BLE001
                found = None
        if found is None:                     # no front running (a console, a test): company.yaml `people:`
            org = getattr(app.engine, "org", None) or {}
            found = next((dict(p) for p in org.get("people") or [] if str(p.get("telegram_id") or "").strip() == tid),
                         None)
        return dict(found or {}, telegram_id=(found or {}).get("telegram_id") or tid)

    def pending_same(args: Dict[str, Any], asked_by: Optional[str]) -> Optional[Dict[str, Any]]:
        """The same call by the same person already waiting: no second approval for one request."""
        pending = getattr(app.store, "pending_approvals", None)
        if not callable(pending) or not asked_by:
            return None
        try:
            rows = pending()
        except Exception:  # noqa: BLE001
            return None
        for row in rows:
            try:
                call = json.loads(row.get("payload") or "{}")
            except ValueError:
                continue
            if call.get("tool") == tool_ref and call.get("args") == args and row.get("asked_by") == asked_by:
                return row
        return None

    @app.tool("hr_api")
    def hr_api(method="GET", path="", body=None, query=None):
        method = str(method or "GET").strip().upper()
        call = acting.current() or {}
        approval = call.get("approval")
        person = approved_asker(approval) if approval else app.engine.asker()
        listing = method in ("LIST", "CATALOG", "HELP")
        if listing or str(path or "").strip() in ("", "?"):
            user, refusal = account_for(person)
            if refusal is not None:
                return refusal
            with app.store.using():
                return catalog(user.principal(), str(path or "") if listing else "")
        if method not in METHODS:
            return {"error": f"method is one of {', '.join(METHODS)}, or LIST for the catalog"}
        if isinstance(body, str) and body.strip():
            try:
                body = json.loads(body)
            except ValueError:
                return {"error": "body is a JSON object"}
        if body in ("", None, {}) and method == "GET":
            body = None
        if body == "":
            body = None
        if body is not None and not isinstance(body, (dict, list)):
            return {"error": "body is a JSON object"}
        route, params, bad = split(path, query)
        if bad:
            return {"error": bad, "refused": True}
        why = refused_path(route)
        if why:
            return {"error": f"refused: {why} — never through the agent (only a person on the page)", "refused": True}
        user, refusal = account_for(person)
        if refusal is not None:
            return refusal
        who = str((person or {}).get("name") or (person or {}).get("telegram_id") or "")
        agent = str(call.get("agent") or app.engine.current_agent() or "hr")
        if method in WRITE:
            frozen = getattr(app.store, "frozen", None)
            if callable(frozen) and frozen():
                return {"error": "the company is frozen: nothing changes now", "frozen": True}
            kind = danger(method, route, body)
            if kind and not approval:
                args = {"method": method, "path": route + (("?" + urlencode(params)) if params else ""), "body": body}
                from hrapp.who import identity
                same = pending_same(args, identity(person))
                if same is not None:
                    return {"status": "needs_approval", "approval_id": same["id"],
                            "message": f"This exact change already waits for confirmation as #{same['id']}: tell them "
                                       "to press its button; do not call it again."}
                name = ""
                if "/" in route:                 # whom or what it is about: the record above it, as the asker sees it
                    with app.store.using():
                        seen_status, seen = run_view(user, "GET", route.rsplit("/", 1)[0], {}, None, "")
                    name = _name_of(seen) if seen_status < 400 else ""
                ask = question(kind, lang_of(person), method, route, body, name)
                waiting = app.engine.propose(tool_ref, args, summary=ask)     # None: the agent acts alone ("auto")
                if waiting is None and not app.engine.current_agent():
                    return {"error": "this change is confirmed by the person first, and nobody can be asked here "
                                     "(no agent's turn). Nothing changed.", "refused": True}
                if waiting is not None:
                    if isinstance(waiting, dict) and waiting.get("status") == "needs_approval":
                        waiting = dict(waiting, ask=ask.splitlines()[0], preview=ask,
                                       message=str(waiting.get("message") or "") + " Ask them in one short line, in their "
                                               f"language: «{ask.splitlines()[0]}»")
                    return waiting
        with acting.calling(agent, approval, call.get("decided_by"), asked=call.get("asked"), lang=call.get("lang"),
                            word=who or None):
            by = acting.by()
            with app.store.using():
                status, data = run_view(user, method, route, params, body, by)
        if method in WRITE:
            entry = {"asked_by": who, "telegram_id": str((person or {}).get("telegram_id") or ""), "agent": agent,
                     "by": by, "account": getattr(user, "username", ""), "method": method, "path": PREFIX + route,
                     "query": params or None, "body": safe_body(body), "status": status, "approval": approval}
            try:
                app.log("hr_api_write", entry)
            except Exception as exc:  # noqa: BLE001 — the change is made; the record's failure goes to the log
                sys.stderr.write(f"hr_api: journal not written: {exc}\n")
        data, was_cut = cut(data)
        out: Dict[str, Any] = {"status": status, "method": method, "path": PREFIX + route}
        if status >= 400:
            err = data.get("error") if isinstance(data, dict) else None
            out["error"] = f"the dashboard answered {status}: {err or data}"
            if isinstance(data, dict) and data.get("code"):
                out["code"] = data["code"]
            if status in (401, 403):
                out["refused"] = True
        else:
            out["data"] = data
            if method in WRITE:
                out["done"] = True
                out["message"] = done_line(lang_of(person), method, route, body, _name_of(data))
        if was_cut:
            out["cut"] = "CUT: the answer was longer — ask a narrower page (?page=, ?pageSize=, filters)"
        return out

    return hr_api

