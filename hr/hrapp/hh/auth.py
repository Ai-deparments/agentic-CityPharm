"""Signing the company's hh employer manager in (OAuth 2 authorization_code, with PKCE S256 and a state).

1. `start(settings)` makes the link: https://<HH_AUTH_SITE>/oauth/authorize?response_type=code&client_id=…&state=…
   &redirect_uri=HH_REDIRECT_URI&code_challenge=…&code_challenge_method=S256. What it needs to finish (state, verifier)
   waits in COMPANY_DIR/hh_login_pending.json (mode 600) for 15 minutes.
2. The person opens it, signs in as the employer's manager, allows access; hh sends the browser to HH_REDIRECT_URI with
   ?code=…&state=…. The person copies that address (or only the code) back.
3. `finish(client, pasted)` checks the state (when the address was pasted), exchanges the code at POST /token (with the
   verifier), asks /me who it is, and keeps the tokens with the employer's id and name in hh_tokens.json (mode 600).

The honest limit (deploy/README.md → hh): when HH_REDIRECT_URI is another system's address, that system receives the
code first. If it exchanges the code itself, ours fails (a code works once); PKCE keeps that system from getting a token
with our code, but it may still spend it. A separate hh application for this HR (its own redirect) avoids all of this.
"""

from __future__ import annotations

import base64
import hashlib
import secrets
from pathlib import Path
from typing import Any, Dict, Optional
from urllib.parse import parse_qs, urlencode, urlsplit

from .client import HhClient, HhError, Settings, read_json, write_private

PENDING_FILE = "hh_login_pending.json"
PENDING_TTL = 15 * 60


def _pending_path(settings: Settings) -> Path:
    if not settings.company_dir:
        raise HhError("not_configured", "COMPANY_DIR is not set")
    return Path(settings.company_dir) / PENDING_FILE


def start(settings: Settings, now: float, pkce: bool = True, redirect_uri: Optional[str] = None) -> str:
    """The sign-in link; what finishing needs is kept for 15 minutes."""
    if settings.borrowed:
        raise HhError("refused", "hh: HH_TOKEN_SOURCE=rauf — the employer signs in through rauf's panel (/hr/hh); "
                                 "this HR only reads that sign-in and never makes its own")
    if settings.missing():
        raise HhError("not_configured", "missing in .env: " + ", ".join(settings.missing()))
    state = secrets.token_urlsafe(24)
    redirect = redirect_uri or settings.redirect_uri
    query = {"response_type": "code", "client_id": settings.client_id, "state": state, "redirect_uri": redirect}
    pending: Dict[str, Any] = {"state": state, "redirect_uri": redirect, "created": now}
    if pkce:
        verifier = secrets.token_urlsafe(64)[:96]
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest()).rstrip(b"=").decode()
        query.update(code_challenge=challenge, code_challenge_method="S256")
        pending["verifier"] = verifier
    write_private(_pending_path(settings), pending)
    return f"https://{settings.auth_site}/oauth/authorize?" + urlencode(query)


def parse_pasted(text: str) -> Dict[str, Optional[str]]:
    """The redirect address (…?code=…&state=…), its query alone, or the bare code."""
    text = (text or "").strip().strip("'\"<>")
    if not text:
        return {"code": None, "state": None, "error": None}
    if "code=" in text or "error=" in text:
        query = urlsplit(text).query if "://" in text else text.split("?", 1)[-1]
        q = parse_qs(query)
        return {"code": (q.get("code") or [None])[0], "state": (q.get("state") or [None])[0],
                "error": (q.get("error") or [None])[0]}
    if any(ch.isspace() for ch in text) or len(text) > 512:
        return {"code": None, "state": None, "error": "not_a_code"}
    return {"code": text, "state": None, "error": None}


def finish(client: HhClient, pasted: str) -> Dict[str, Any]:
    """Exchange the pasted code; returns what `status` shows (no tokens)."""
    settings = client.settings
    path = _pending_path(settings)
    pending = read_json(path)
    if not pending or client.clock() - float(pending.get("created", 0)) > PENDING_TTL:
        raise HhError("oauth", "no sign-in is waiting (or it is older than 15 minutes): run `hrapp hh login` again")
    got = parse_pasted(pasted)
    if got["error"]:
        raise HhError("oauth", "hh did not give access (" + str(got["error"])[:40] + ")" if got["error"] != "not_a_code"
                      else "that is neither the address hh opened nor a code")
    if not got["code"]:
        raise HhError("oauth", "no code in what was pasted")
    if got["state"] is not None and not secrets.compare_digest(str(got["state"]), str(pending.get("state"))):
        raise HhError("oauth", "the address belongs to another sign-in (state differs): run `hrapp hh login` again")
    try:
        client.exchange_code(got["code"], pending["redirect_uri"], pending.get("verifier"))
    finally:
        path.unlink(missing_ok=True)                     # the code and verifier are spent either way
    me = client.me() or {}
    employer = me.get("employer") or {}
    tok = client.tokens.load()
    tok["employer"] = {"id": str(employer.get("id") or ""), "name": employer.get("name") or ""}
    tok["manager_id"] = str(((me.get("manager") or {}).get("id")) or "") or None
    tok["is_employer"] = bool(me.get("is_employer"))
    client.tokens.save(tok)
    return status(client)


def status(client: HhClient) -> Dict[str, Any]:
    """Connected?, whose, until when — never a token."""
    s = client.settings
    tok = client.tokens.load() if client.tokens else {}
    out: Dict[str, Any] = {"configured": not s.missing(), "missing": s.missing(), "source": s.token_source,
                           "connected": bool(tok.get("access_token")),
                           "user_agent": s.user_agent(), "requests_today": client.usage.today_count(),
                           "daily_limit": s.daily_limit}
    if tok.get("access_token"):
        out.update(employer=tok.get("employer") or {}, is_employer=tok.get("is_employer"),
                   expires_at=tok.get("expires_at"), renewable=bool(tok.get("refresh_token")),
                   expired=bool(tok.get("expires_at")) and client.clock() >= float(tok["expires_at"]))
    return out


def logout(client: HhClient, revoke: bool = False) -> Dict[str, Any]:
    if getattr(client.tokens, "read_only", False):
        raise HhError("refused", "hh: the sign-in belongs to rauf (HH_TOKEN_SOURCE=rauf); nothing to forget here")
    revoked = None
    if revoke and client.tokens and client.tokens.load().get("access_token"):
        try:
            revoked = client.revoke()
        except HhError:
            revoked = False
    removed = client.tokens.clear() if client.tokens else False
    if client.settings.company_dir:
        (Path(client.settings.company_dir) / PENDING_FILE).unlink(missing_ok=True)
    return {"removed": removed, "revoked": revoked}
