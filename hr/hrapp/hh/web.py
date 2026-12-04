"""/api/hr/hh* and /oauth/hh/callback — the HR cabinet's «hh.uz» settings: the application's keys, «hh.uz ulash» through
hh's employer OAuth, and what is connected. The same page and the same safety as the HR line it came from; the tokens are
kept where this app always kept them (COMPANY_DIR/hh_tokens.json, mode 600, renewed under its file lock by client.py),
so the web, the bots and the scheduler share one sign-in and a refresh token is never spent twice.

- GET  hh               the keys (set or not, never their values), the address to register on dev.hh.ru, the connection
                        (the employer's name on hh, since when, by whom, whether hh refused a renewal) and, while the
                        company still reads the other system's sign-in (HH_TOKEN_SOURCE=rauf), that one's state too;
                        `hr.settings.view`.
- POST hh/keys          {HH_CLIENT_ID?, HH_CLIENT_SECRET?}: into the company's env file (envfile.write_env, mode 600), only
                        those given; audited by name only; `hr.settings.edit`. Read at once (client.Settings.load reads
                        the file each time), no restart.
- POST hh/start         `hr.settings.edit`: a one-time state (only its SHA-256 kept in the signed-in session, with the
                        PKCE verifier, the redirect address, the account and the time) → {url} on hh to open.
- POST hh/disconnect    `hr.settings.edit`: our own tokens forgotten here (and revoked on hh when it answers). With
                        HH_TOKEN_SOURCE=rauf the other system's sign-in is read again; it is never touched.
- GET  /oauth/hh/callback   where hh sends the browser back (registered on dev.hh.ru exactly). The session cookie is
                        SameSite=Strict, so a browser coming from hh does not send it: the first answer is a page of ours
                        that opens the same address again (now from this site, with the cookie). Then: the state must be
                        the one this session started (one use, 10 minutes, the same account, still allowed to change HR
                        settings), the code is exchanged (POST api.hh.ru/token with the verifier), GET /me names the
                        employer (a job seeker's account is refused and forgotten), and the browser goes to
                        /hr/settings/hh?hh=ok (or ?hh=<why>, a code the page words). The code, the state and the tokens
                        are never written to a log, an audit row or a page.

Once our own sign-in is kept, it is what every hh read uses (client.HhClient), whatever HH_TOKEN_SOURCE says.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import html
import re
import secrets
import time
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional
from urllib.parse import urlencode

from django.conf import settings as dj
from django.http import HttpRequest, HttpResponse, HttpResponseRedirect
from django.urls import path

from hrapp.apps.accounts.access import audit_change, requires, who
from hrapp.apps.core.http import BodyError, answer, json_body, methods
from hrapp.apps.hr.access import HrError, refused

from .client import TOKENS_FILE, HhClient, HhError, Settings, TokenStore, read_json

KEYS = ("HH_CLIENT_ID", "HH_CLIENT_SECRET")
CALLBACK_PATH = "/oauth/hh/callback"
SESSION_KEY = "hh_oauth"
STATE_SECONDS = 600
PAGE = "/hr/settings/hh"
TOKEN_CHARS = re.compile(r"^[A-Za-z0-9._~\-]{1,512}$")       # what hh's code and our state are made of


def _http():
    """The HTTP client for hh (tests give one over a fake hh)."""
    return None


def _company_dir() -> Optional[Path]:
    folder = getattr(dj, "COMPANY_DIR", None)
    return Path(folder) if folder else None


def _settings() -> Settings:
    return Settings.load(_company_dir())


def _iso(ts: Any) -> Optional[str]:
    try:
        return datetime.fromtimestamp(float(ts), tz=timezone.utc).isoformat() if ts else None
    except (TypeError, ValueError, OSError):
        return None


def redirect_uri(request: HttpRequest, s: Settings) -> str:
    """Our own callback: HH_REDIRECT_URI when it already points at it, else this site's public address
    (company.yaml web.public_url / HRAPP_PUBLIC_URL) + /oauth/hh/callback, else the address the browser used. Another
    system's redirect (rauf's /hr/hh) is never used here: its code would go to that system."""
    if s.redirect_uri.rstrip("/").endswith(CALLBACK_PATH):
        return s.redirect_uri.rstrip("/")
    try:
        from hrapp.apps.core.site import current
        site = current()
        host = site.public_host() if site is not None else ""
    except Exception:  # noqa: BLE001 — no site yet: the browser's own address
        host = ""
    if host:
        return f"https://{host}{CALLBACK_PATH}"
    return request.build_absolute_uri(CALLBACK_PATH)


def _own_status(company_dir: Optional[Path]) -> Dict[str, Any]:
    tok = read_json(company_dir / TOKENS_FILE) if company_dir else {}
    employer = tok.get("employer") or {}
    out: Dict[str, Any] = {"connected": bool(tok.get("access_token"))}
    if tok.get("access_token"):
        out.update(status="connected", employerId=str(employer.get("id") or ""), employerName=employer.get("name") or "",
                   connectedAt=_iso(tok.get("connected_at") or tok.get("obtained_at")), connectedBy=tok.get("connected_by") or "",
                   expiresAt=_iso(tok.get("expires_at")), refreshedAt=_iso(tok.get("obtained_at")))
    elif tok.get("problem"):
        out.update(status="reconnect", problem=str(tok.get("problem"))[:120], employerName=employer.get("name") or "")
    return out


def _rauf_status(s: Settings) -> Optional[Dict[str, Any]]:
    """The other system's sign-in, only while this HR is set to read it (HH_TOKEN_SOURCE=rauf): its employer and until
    when — never the token."""
    if s.token_source != "rauf":
        return None
    try:
        from .rauf import DEFAULT_DB, RaufTokenStore
        tok = RaufTokenStore(s.rauf_db or DEFAULT_DB).load()
    except HhError:
        return {"connected": False}
    if not tok.get("access_token"):
        return {"connected": False}
    exp = tok.get("expires_at")
    return {"connected": True, "employerName": (tok.get("employer") or {}).get("name") or "", "expiresAt": _iso(exp),
            "expired": bool(exp) and time.time() >= float(exp)}


def overview(request: HttpRequest, person: Any) -> Dict[str, Any]:
    s = _settings()
    keys = {"HH_CLIENT_ID": bool(s.client_id), "HH_CLIENT_SECRET": bool(s.client_secret)}
    return {"keys": keys, "redirectUri": redirect_uri(request, s), "canEdit": bool(person.can("hr.settings.edit")),
            "rauf": _rauf_status(s), **_own_status(s.company_dir)}


def _clean_key(name: str, value: Any) -> str:
    value = str(value or "").strip()
    if len(value) > 512 or re.search(r"[\x00-\x20\x7f'\"\\#]", value):
        raise HrError(f"{name}: one line of letters and digits as dev.hh.ru shows it", "validation", 400, {name: "bad"})
    return value


def save_keys(request: HttpRequest, person: Any, body: Dict[str, Any]) -> Dict[str, Any]:
    unknown = [k for k in body if k not in KEYS]
    if unknown:
        raise HrError(f"unknown key: {unknown[0]}", "validation", 400)
    given = {k: _clean_key(k, body.get(k)) for k in KEYS if k in body}
    given = {k: v for k, v in given.items() if v}
    if not given:
        raise HrError("nothing to save: HH_CLIENT_ID and/or HH_CLIENT_SECRET", "validation", 400)
    folder = _company_dir()
    if not folder:
        raise HrError("this server has no company folder (COMPANY_DIR)", "state", 409)
    from hrapp.envfile import write_env
    write_env(folder / ".env", given)
    audit_change(request, person, "hr.hh.keys", names=sorted(given))
    s = _settings()
    return {"keys": {"HH_CLIENT_ID": bool(s.client_id), "HH_CLIENT_SECRET": bool(s.client_secret)}}


def _digest(state: str) -> str:
    return hashlib.sha256(state.encode("ascii")).hexdigest()


def start(request: HttpRequest, person: Any) -> Dict[str, Any]:
    s = _settings()
    missing = [k for k, v in (("HH_CLIENT_ID", s.client_id), ("HH_CLIENT_SECRET", s.client_secret)) if not v]
    if missing:
        raise HrError("the application's keys are not saved yet: " + ", ".join(missing), "keys_missing", 409)
    if not s.company_dir:
        raise HrError("this server has no company folder (COMPANY_DIR)", "state", 409)
    state = secrets.token_urlsafe(32)
    verifier = secrets.token_urlsafe(64)[:96]
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest()).rstrip(b"=").decode()
    redirect = redirect_uri(request, s)
    request.session[SESSION_KEY] = {"state": _digest(state), "verifier": verifier, "redirect": redirect,
                                    "user": person.id, "at": time.time()}
    request.session.modified = True
    audit_change(request, person, "hr.hh.start")
    query = {"response_type": "code", "client_id": s.client_id, "state": state, "redirect_uri": redirect,
             "code_challenge": challenge, "code_challenge_method": "S256"}
    return {"url": f"https://{s.auth_site}/oauth/authorize?" + urlencode(query)}


def _own_client(s: Settings, redirect: str = "") -> HhClient:
    """A client on our own tokens file, whatever HH_TOKEN_SOURCE says (rauf's sign-in is never written)."""
    own = replace(s, token_source="own", redirect_uri=redirect or s.redirect_uri)
    return HhClient(own, http=_http())


def disconnect(request: HttpRequest, person: Any) -> Dict[str, Any]:
    s = _settings()
    if not s.company_dir:
        raise HrError("this server has no company folder (COMPANY_DIR)", "state", 409)
    store = TokenStore(s.company_dir)
    had = bool(store.load())
    revoked = None
    if store.load().get("access_token"):
        try:
            revoked = _own_client(s).revoke()
        except HhError:
            revoked = False
    store.clear()
    audit_change(request, person, "hr.hh.disconnect", had=had, revoked=revoked)
    return {"connected": False}


def _run(call) -> HttpResponse:
    try:
        return answer(call())
    except (HrError, BodyError) as exc:
        return refused(exc if isinstance(exc, HrError) else HrError(str(exc), "validation", 400))
    except (ValueError, TypeError, KeyError) as exc:
        return refused(HrError(f"bad request: {exc.__class__.__name__}", "validation", 400))


@methods("GET")
@requires("hr.settings.view")
def page(request: HttpRequest) -> HttpResponse:
    return _run(lambda: overview(request, request.person))


@methods("POST")
@requires("hr.settings.edit")
def keys_view(request: HttpRequest) -> HttpResponse:
    return _run(lambda: save_keys(request, request.person, json_body(request)))


@methods("POST")
@requires("hr.settings.edit")
def start_view(request: HttpRequest) -> HttpResponse:
    return _run(lambda: start(request, request.person))


@methods("POST")
@requires("hr.settings.edit")
def disconnect_view(request: HttpRequest) -> HttpResponse:
    return _run(lambda: disconnect(request, request.person))


urlpatterns = [
    path("hh", page), path("hh/keys", keys_view), path("hh/start", start_view), path("hh/disconnect", disconnect_view),
]


# ------------------------------------------------------------------ the callback

def _quiet(response: HttpResponse) -> HttpResponse:
    """The address carries a one-time code: no page it leads to learns it, no cache keeps it."""
    response["Referrer-Policy"] = "no-referrer"
    response["Cache-Control"] = "no-store"
    return response


def _back(why: str) -> HttpResponse:
    return _quiet(HttpResponseRedirect(f"{PAGE}?{urlencode({'hh': why})}"))


def _html(title: str, body: str, refresh: str = "") -> HttpResponse:
    meta = f'<meta http-equiv="refresh" content="0;url={html.escape(refresh, quote=True)}">' if refresh else ""
    page_ = ("<!DOCTYPE html><html lang=\"uz\"><head><meta charset=\"utf-8\"><meta name=\"robots\" content=\"noindex\">"
             f"{meta}<title>{html.escape(title)}</title></head><body>{body}</body></html>")
    return _quiet(HttpResponse(page_, content_type="text/html; charset=utf-8"))


_WHY = {"oauth": "hh_refused", "network": "network", "bad_answer": "bad_answer", "not_configured": "keys_missing"}


@methods("GET")
def callback(request: HttpRequest) -> HttpResponse:
    q = request.GET
    person = who(request, key=False)
    if person is None:
        if q.get("b") != "1":
            # from hh the Strict cookie stays home: open the same address again from this site, with it
            again = f"{CALLBACK_PATH}?{urlencode({k: q[k] for k in ('code', 'state', 'error') if k in q} | {'b': '1'})}"
            return _html("hh.uz", f'<p><a href="{html.escape(again, quote=True)}">hh.uz → HR</a></p>', refresh=again)
        return _html("hh.uz", "<p>Kabinetga kiring va «hh.uz ulash» tugmasini qaytadan bosing. / "
                              "Войдите в кабинет и нажмите «Подключить hh.uz» ещё раз.</p>"
                              f'<p><a href="{PAGE}">{PAGE}</a></p>')
    pending = request.session.pop(SESSION_KEY, None)               # one use, whatever happens next
    if pending is not None:
        request.session.modified = True
    if q.get("error"):
        why = "denied" if q.get("error") == "access_denied" else "hh_error"
        audit_change(request, person, "hr.hh.refused", reason="hh_" + why)
        return _back(why)
    state, code = str(q.get("state") or ""), str(q.get("code") or "")
    fresh = isinstance(pending, dict) and time.time() - float(pending.get("at") or 0) <= STATE_SECONDS
    if not (fresh and TOKEN_CHARS.match(state) and TOKEN_CHARS.match(code) and pending.get("user") == person.id
            and hmac.compare_digest(str(pending.get("state") or ""), _digest(state))):
        audit_change(request, person, "hr.hh.refused", reason="state")
        return _back("state")
    if person.must_change_password or not person.can("hr.settings.edit"):
        audit_change(request, person, "hr.hh.refused", reason="forbidden")
        return _back("forbidden")
    s = _settings()
    if not s.client_id or not s.client_secret or not s.company_dir:
        return _back("keys_missing")
    client = _own_client(s, str(pending.get("redirect") or ""))
    try:
        with client.tokens.lock():
            client.exchange_code(code, str(pending.get("redirect") or ""), str(pending.get("verifier") or "") or None)
        me = client.me() or {}
    except HhError as exc:
        why = _WHY.get(exc.kind, "hh_error")
        audit_change(request, person, "hr.hh.refused", reason=why, detail=str(exc)[:160])   # HhError is already scrubbed
        return _back(why)
    employer = me.get("employer") or {}
    if not me.get("is_employer") or not employer.get("id"):
        client.tokens.clear()                                       # a job seeker's account: nothing of it is kept
        audit_change(request, person, "hr.hh.refused", reason="not_employer")
        return _back("not_employer")
    with client.tokens.lock():
        tok = client.tokens.load()
        tok.update(employer={"id": str(employer.get("id") or ""), "name": employer.get("name") or ""},
                   manager_id=str(((me.get("manager") or {}).get("id")) or "") or None, is_employer=True,
                   connected_at=time.time(), connected_by=person.name or person.username or "")
        tok.pop("problem", None)
        tok.pop("problem_at", None)
        client.tokens.save(tok)
    audit_change(request, person, "hr.hh.connected", employer=employer.get("name") or "", employer_id=str(employer.get("id")))
    return _back("ok")
