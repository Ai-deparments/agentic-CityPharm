"""Higgsfield through the company's own Higgsfield account (creative contract: marketplace/capabilities/creative.yaml).

The account's official MCP server (https://mcp.higgsfield.ai/mcp) is reached with the account's sign-in instead of API
keys, so generations use the account's plan credits, not API dollars. The other route, `higgsfield`, is the API with
keys; company.yaml chooses one (`connectors: {creative: {use: higgsfield-mcp, mode: real}}`) and can switch back or off.

HIGGSFIELD_MCP_MODE=mock  the contract's demo answers, marked "demo": true.
HIGGSFIELD_MCP_MODE=real  the account, signed in once: ./bin/agentco signin higgsfield-mcp prints a link to open on any
                          computer; after signing in to Higgsfield the browser lands on a page at 127.0.0.1 that does
                          not load, and its address (with a one-time code) is pasted back into the server's terminal.
                          OAuth 2.0 authorization code with PKCE (the code is useless without the verifier that only the
                          waiting command holds). Higgsfield's sign-in (Clerk, https://clerk.higgsfield.ai) registers this
                          platform as a public client (it gives the device-code grant only to its own clients), and
                          gives a refresh token kept in the company's .env and fresh access tokens from it.

The contract's questions use ten of the account's tools, nothing else (the account can also buy credits, publish to
TikTok, deploy websites, run a remote sandbox: none of that is reachable from here):
  get_cost            generate_image / generate_video with get_cost: true (credits; nothing is made)
  generate_image      generate_image_batch, one job (no widget); reference images through media_import_url
  generate_video      generate_video_batch, one job; a start image through media_import_url
  generation_status   jobs_wait (up to 15 s), its status and result links
  recipes             get_preset_instructions (Higgsfield's ready recipes: locked settings + master prompt; only plain
                      recipe ids, never a /command, Katana or a handoff) and models_explore get (a model's limits);
                      read-only and free, kept 6 h in memory
  talking_video       generate_video_batch with Higgsfield Intone (a face speaks a voice, lips matched, any
                      language); a file from the company's video/ folder through media_upload + media_confirm,
                      a link through media_import_url; priced first like every generation
  balance             balance (the plan and its credits; read only)
  person_video        generate_video_batch with MAGI-2: a real person's photos and a finished recording in their own cloned
                      voice (the voiceover capability) in one call, the video as long as the recording; a person approves
                      it with its price, and nothing is uploaded before that
  film_shot           the same call for one shot of a film (the talking-film package): with or without a voice, with or
                      without the person; a recording too short for the model is followed by silence, never slowed
  lipsync_video       generate_video_batch with Sync Lipsync 3: a finished video's lips on the original recording, on the
                      face that speaks, approved
  generations         this server's own list of the person videos it started (run/higgsfield-jobs.json)
  check_talking_video a finished person video against its recording, measured here (quality.py), and, with the company's
                      OpenRouter key, three of its frames against the person's photos (Gemini through OpenRouter)
Money, in code: no generation without a known price or above HIGGSFIELD_MCP_MAX_CREDITS (default 50) credits; always
paid from credits, never the free-trial "unlimited" ones unless HIGGSFIELD_MCP_USE_UNLIM=true; with
HIGGSFIELD_MCP_CREDIT_USD (what one credit costs) every generation also counts against the company's daily budget.
Models: HIGGSFIELD_MCP_IMAGE_MODEL (gpt_image_2_5) and HIGGSFIELD_MCP_VIDEO_MODEL (seedance_2_5), Higgsfield's own
defaults; HIGGSFIELD_MCP_TALK_MODEL (magi_2) for person videos. `./bin/agentco signin higgsfield-mcp --check` shows the balance and what an image and a video would cost.
"""

from __future__ import annotations

import contextlib
import json
import math
import os
import re
import threading
import time
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional, Tuple

MODE = os.environ.get("HIGGSFIELD_MCP_MODE", "mock")
MCP_URL = os.environ.get("HIGGSFIELD_MCP_URL", "https://mcp.higgsfield.ai/mcp")
ISSUER = os.environ.get("HIGGSFIELD_MCP_ISSUER", "https://clerk.higgsfield.ai")
SCOPES = "openid email offline_access"
CLIENT_NAME = "Agent Company"
REDIRECT = "http://127.0.0.1/callback"           # nothing listens there: the person pastes the address back
REFRESH_ENV, CLIENT_ENV = "HIGGSFIELD_MCP_REFRESH_TOKEN", "HIGGSFIELD_MCP_CLIENT_ID"


class SignInError(RuntimeError):
    """`code` names the setup_text message (signin.*) a person sees."""

    def __init__(self, code: str, detail: str = ""):
        super().__init__(detail or code)
        self.code, self.detail = code, detail


# ------------------------------------------------------------------ the account's sign-in (OAuth 2.0 code + PKCE)

_meta: Dict[str, Any] = {}
_access: Dict[str, Any] = {"token": None, "until": 0.0}
_lock = threading.Lock()


def _http():
    import httpx
    return httpx


def metadata() -> Dict[str, Any]:
    """Higgsfield's sign-in endpoints, as its authorization server publishes them."""
    if not _meta:
        r = _http().get(f"{ISSUER}/.well-known/oauth-authorization-server", timeout=20)
        if r.status_code != 200:
            raise SignInError("signin.unreachable", f"HTTP {r.status_code}")
        _meta.update(r.json())
    return _meta


def _form(url: str, data: Dict[str, Any]) -> Dict[str, Any]:
    r = _http().post(url, data=data, headers={"Accept": "application/json"}, timeout=30)
    try:
        body = r.json()
    except ValueError:
        body = {}
    if r.status_code >= 400 and not body.get("error"):
        body["error"] = f"HTTP {r.status_code}"
    return body


def register_client() -> str:
    """This platform as a public client of Higgsfield's sign-in (dynamic registration); its id is not a secret."""
    r = _http().post(metadata()["registration_endpoint"], json={
        "client_name": CLIENT_NAME, "redirect_uris": [REDIRECT], "grant_types": ["authorization_code", "refresh_token"],
        "response_types": ["code"], "token_endpoint_auth_method": "none", "scope": SCOPES}, timeout=30)
    body = r.json() if r.content else {}
    if r.status_code >= 400 or not body.get("client_id"):
        raise SignInError("signin.register", str(body.get("error_description") or body.get("error") or r.status_code)[:200])
    return body["client_id"]


def start(client_id: str) -> Dict[str, str]:
    """The link a person opens to sign in, and what only this command keeps: the PKCE verifier and the state."""
    import base64
    import hashlib
    import secrets
    from urllib.parse import urlencode
    verifier, state = secrets.token_urlsafe(64), secrets.token_urlsafe(16)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    url = metadata()["authorization_endpoint"] + "?" + urlencode({
        "response_type": "code", "client_id": client_id, "redirect_uri": REDIRECT, "scope": SCOPES, "state": state,
        "code_challenge": challenge, "code_challenge_method": "S256", "resource": MCP_URL})
    return {"url": url, "verifier": verifier, "state": state}


def finish(client_id: str, pasted: str, started: Dict[str, str]) -> Dict[str, Any]:
    """The address the browser landed on (or just its code) → the tokens. A refusal or another try's state stops here."""
    from urllib.parse import parse_qs, urlparse
    text = (pasted or "").strip()
    query = parse_qs(urlparse(text).query) if "?" in text else {}
    if query.get("error"):
        raise SignInError("signin.denied", query["error"][0][:100])
    code = (query.get("code") or [text if text and "/" not in text and "=" not in text else ""])[0]
    if not code or (query and (query.get("state") or [""])[0] != started["state"]):
        raise SignInError("signin.bad_paste")
    body = _form(metadata()["token_endpoint"], {"grant_type": "authorization_code", "code": code, "redirect_uri": REDIRECT,
                                                "client_id": client_id, "code_verifier": started["verifier"], "resource": MCP_URL})
    if body.get("error") or not body.get("access_token"):
        raise SignInError("signin.expired" if body.get("error") == "invalid_grant" else "signin.failed", str(body.get("error"))[:200])
    return body


def save_tokens(company_dir: Path, client_id: str, tokens: Dict[str, Any], environ: bool = True) -> None:
    """The refresh token (a secret) and the client id go to the company's .env only (mode 600); the access token stays
    in memory. `environ` False: this process's own environment is left alone (the web pages sign in, the runtime uses it)."""
    from agentco.envfile import write_env
    refresh = tokens.get("refresh_token")
    if not refresh:
        raise SignInError("signin.no_refresh")
    write_env(Path(company_dir) / ".env", {REFRESH_ENV: refresh, CLIENT_ENV: client_id})
    if environ:
        os.environ[REFRESH_ENV], os.environ[CLIENT_ENV] = refresh, client_id
    _access.update(token=tokens.get("access_token"), until=time.time() + int(tokens.get("expires_in") or 300) - 60)


def forget(company_dir: Path, refresh: Optional[str] = None, client_id: Optional[str] = None) -> None:
    """Sign out here: the refresh token is revoked at Higgsfield when it can be, and removed from .env."""
    from agentco.envfile import write_env
    refresh, client_id = refresh or os.environ.get(REFRESH_ENV), client_id or os.environ.get(CLIENT_ENV)
    if refresh and client_id:
        try:
            if metadata().get("revocation_endpoint"):
                _form(metadata()["revocation_endpoint"], {"token": refresh, "token_type_hint": "refresh_token", "client_id": client_id})
        except Exception:  # noqa: BLE001 - signing out here never depends on Higgsfield answering
            pass
    write_env(Path(company_dir) / ".env", {REFRESH_ENV: None, CLIENT_ENV: None})
    for k in (REFRESH_ENV, CLIENT_ENV):
        os.environ.pop(k, None)
    _access.update(token=None, until=0.0)


def _kept_signin() -> Tuple[Optional[str], Optional[str]]:
    """The sign-in kept for this company: what its .env says now, because another process (the web pages' check, a
    command in the terminal) may have had a new refresh token since this one started; else this process's environment."""
    root = os.environ.get("COMPANY_DIR")
    if root:
        from agentco.envfile import read_env
        try:
            env = read_env(Path(root) / ".env")
        except (OSError, ValueError):
            env = {}
        if env.get(REFRESH_ENV):
            return env[REFRESH_ENV], env.get(CLIENT_ENV) or os.environ.get(CLIENT_ENV)
    return os.environ.get(REFRESH_ENV), os.environ.get(CLIENT_ENV)


@contextlib.contextmanager
def _one_at_a_time() -> Iterator[None]:
    """One renewal at a time, between this process's threads and between the processes of one company (the runtime, the
    web pages, the terminal): a refresh token works once, so two renewals at once would end the sign-in."""
    with _lock:
        held, root = None, os.environ.get("COMPANY_DIR")
        if root:
            try:
                import fcntl
                folder = Path(root) / "run"
                folder.mkdir(exist_ok=True)
                held = open(folder / "higgsfield-signin.lock", "w")
                fcntl.flock(held, fcntl.LOCK_EX)
            except (ImportError, OSError, AttributeError):   # no such lock here: the threads' lock alone, as before
                pass
        try:
            yield
        finally:
            if held is not None:
                held.close()


def access_token() -> str:
    """A fresh access token from the kept refresh token. A new refresh token Higgsfield sends back replaces the old
    one in .env, so the sign-in survives restarts."""
    with _one_at_a_time():
        if _access["token"] and time.time() < _access["until"]:
            return _access["token"]
        refresh, client_id = _kept_signin()
        if not refresh or not client_id:
            raise SignInError("signin.need")
        body = _form(metadata()["token_endpoint"], {"grant_type": "refresh_token", "refresh_token": refresh,
                                                    "client_id": client_id, "resource": MCP_URL})
        if body.get("error") or not body.get("access_token"):
            raise SignInError("signin.need", str(body.get("error"))[:200])
        if body.get("refresh_token") and body["refresh_token"] != refresh and os.environ.get("COMPANY_DIR"):
            from agentco.envfile import write_env
            write_env(Path(os.environ["COMPANY_DIR"]) / ".env", {REFRESH_ENV: body["refresh_token"]})
            os.environ[REFRESH_ENV] = body["refresh_token"]
        _access.update(token=body["access_token"], until=time.time() + int(body.get("expires_in") or 300) - 60)
        return _access["token"]


# ------------------------------------------------------------------ the account's MCP server

PROTOCOL = "2025-06-18"     # what Higgsfield's server speaks; the mcp library opens with a newer one it answers with an error


def _rpc(method: str, params: Optional[Dict[str, Any]] = None, session: Optional[str] = None, notify: bool = False):
    """One JSON-RPC message over MCP's streamable HTTP: the answer comes as JSON or as server-sent events."""
    headers = {"Authorization": f"Bearer {access_token()}", "Content-Type": "application/json",
               "Accept": "application/json, text/event-stream", "MCP-Protocol-Version": PROTOCOL}
    if session:
        headers["Mcp-Session-Id"] = session
    message: Dict[str, Any] = {"jsonrpc": "2.0", "method": method, **({"params": params} if params is not None else {})}
    if not notify:
        message["id"] = 1
    try:
        r = _http().post(MCP_URL, json=message, headers=headers, timeout=180)
    except Exception as exc:  # noqa: BLE001 - httpx's network errors
        raise SignInError("signin.mcp", type(exc).__name__) from None
    if r.status_code == 401:
        _access.update(token=None, until=0.0)
        raise SignInError("signin.need", "HTTP 401")
    if r.status_code >= 400:
        raise SignInError("signin.mcp", f"HTTP {r.status_code}: {r.text[:200]}")
    if notify:
        return None, r.headers.get("mcp-session-id") or session
    body: Dict[str, Any] = {}
    if "text/event-stream" in r.headers.get("content-type", ""):
        for line in r.text.splitlines():
            if line.startswith("data:"):
                try:
                    event = json.loads(line[5:].strip())
                except ValueError:
                    continue
                if event.get("id") == 1:
                    body = event
    else:
        body = r.json() if r.content else {}
    if body.get("error"):
        raise SignInError("signin.mcp", str(body["error"].get("message") or body["error"])[:200])
    return body.get("result") or {}, r.headers.get("mcp-session-id") or session


def _open() -> Optional[str]:
    """A session with the server: initialize, then the notice that the client is ready."""
    _, session = _rpc("initialize", {"protocolVersion": PROTOCOL, "capabilities": {},
                                     "clientInfo": {"name": "agentco", "version": "1"}})
    _rpc("notifications/initialized", session=session, notify=True)
    return session


def list_tools() -> List[Dict[str, Any]]:
    """The tools the account's server offers: name, description and the arguments they take (no secrets)."""
    session, out, cursor = _open(), [], None
    while True:
        page, session = _rpc("tools/list", {"cursor": cursor} if cursor else {}, session)
        out += [{"name": t.get("name"), "description": (t.get("description") or "").strip(), "input": t.get("inputSchema")}
                for t in page.get("tools") or []]
        cursor = page.get("nextCursor")
        if not cursor:
            return out


def call(name: str, args: Dict[str, Any]) -> Any:
    """One tool of the account's server: its structured answer, or its text read as JSON when it is JSON."""
    session = _open()
    result, _ = _rpc("tools/call", {"name": name, "arguments": args}, session)
    if result.get("structuredContent") is not None:
        return result["structuredContent"]
    text = "\n".join(c.get("text", "") for c in result.get("content") or [] if c.get("type") == "text")
    try:
        answer = json.loads(text)
    except ValueError:
        answer = {"text": text}
    if result.get("isError"):
        return {"error": text[:500] or "the tool failed"}
    return answer


# ------------------------------------------------------------------ the creative contract

TERMINAL = {"completed", "failed", "nsfw", "canceled", "cancelled", "ip_detected", "error"}
CONTEXT = "Marketing content for the company's own channels."
BUSY = re.compile(r"concurrent|rate limit|too many", re.I)   # "Rate limit reached: max 6 concurrent job(s)" (2026-12-01): ask again later


def _settings() -> Dict[str, Any]:
    rate = os.environ.get("HIGGSFIELD_MCP_CREDIT_USD", "").strip()
    return {"image": os.environ.get("HIGGSFIELD_MCP_IMAGE_MODEL") or "gpt_image_2_5",
            "video": os.environ.get("HIGGSFIELD_MCP_VIDEO_MODEL") or "seedance_2_5",
            "talk": os.environ.get("HIGGSFIELD_MCP_TALK_MODEL") or "magi_2",
            "max": float(os.environ.get("HIGGSFIELD_MCP_MAX_CREDITS") or 50),
            "rate": float(rate) if rate else None,
            "unlim": os.environ.get("HIGGSFIELD_MCP_USE_UNLIM", "").strip().lower() in ("1", "true", "yes")}


def _find(data: Any, keys) -> Any:
    """The first value under one of `keys`, anywhere in an answer (Higgsfield's shapes vary by tool)."""
    if isinstance(data, dict):
        for k in keys:
            if data.get(k) not in (None, "", []):
                return data[k]
        for v in data.values():
            found = _find(v, keys)
            if found is not None:
                return found
    elif isinstance(data, list):
        for v in data:
            found = _find(v, keys)
            if found is not None:
                return found
    return None


def _links(data: Any) -> List[str]:
    """Result links in an answer: https strings under keys that name a URL."""
    out: List[str] = []
    def walk(x, key=""):
        if isinstance(x, dict):
            for k, v in x.items():
                walk(v, k)
        elif isinstance(x, list):
            for v in x:
                walk(v, key)
        elif isinstance(x, str) and x.startswith("https://") and "url" in key.lower() and "thumb" not in key.lower() \
                and x not in out:
            out.append(x)
    walk(data)
    return out


def _number(data: Any, key: str) -> Optional[float]:
    """The first number under `key`, anywhere in an answer."""
    if isinstance(data, dict):
        value = data.get(key)
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            return float(value)
        data = list(data.values())
    if isinstance(data, list):
        for v in data:
            found = _number(v, key)
            if found is not None:
                return found
    return None


def _credits(answer: Any) -> Optional[float]:
    """The price in credits. Higgsfield answers {"cost": {"credits": 35, "credits_exact": 35}}."""
    for key in ("credits_exact", "credits", "total_credits", "cost", "price"):
        found = _number(answer, key)
        if found is not None:
            return found
    return None


def _money(credits: Optional[float]) -> Dict[str, Any]:
    """What the engine counts (USD, 0 without a rate) and what Higgsfield charges (credits)."""
    rate = _settings()["rate"]
    return {"cost": round(credits * rate, 4) if credits is not None and rate else 0.0, "unit": "USD", "credits": credits}


def _refusal(answer: Any) -> Optional[str]:
    if isinstance(answer, dict):
        if answer.get("error"):
            return str(answer["error"])[:300]
        if answer.get("unlim_choice"):
            return "Higgsfield asks whether to use the free-trial generations: set HIGGSFIELD_MCP_USE_UNLIM"
    return None


DAY_ENV = "HIGGSFIELD_MCP_DAY_CREDITS"                 # credits a day for all generations together (default 150)


def _day_file() -> Optional[Path]:
    root = os.environ.get("COMPANY_DIR")
    return Path(root) / "run" / "higgsfield-spent.json" if root else None


def _today() -> str:
    from agentco.runtime.clock import company_today
    return company_today()


def _spent_today() -> float:
    f = _day_file()
    try:
        data = json.loads(f.read_text(encoding="utf-8")) if f and f.is_file() else {}
    except (OSError, ValueError):
        data = {}
    return float(data.get(_today()) or 0)


def _add_spent(credits: Optional[float]) -> None:
    f = _day_file()
    if not f or not credits:
        return
    with _lock:
        day, spent = _today(), _spent_today()
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps({day: round(spent + float(credits), 4)}), encoding="utf-8")


def _day_limit() -> float:
    return float(os.environ.get(DAY_ENV) or 150)


def _price(kind: str, params: Dict[str, Any]) -> Dict[str, Any]:
    answer = call(f"generate_{kind}", {"params": dict(params, get_cost=True), "context": CONTEXT})
    why = _refusal(answer)
    if why:
        return {"error": why}
    credits = _credits(answer)
    if credits is None:                                   # what Higgsfield said instead goes along, so it can be read
        return {"error": "Higgsfield gave no price for this generation, so it is not made (a price is needed first). "
                         f"Higgsfield answered: {json.dumps(answer, ensure_ascii=False)[:400]}"}
    left = _day_limit() - _spent_today()
    if credits > left:
        return {"error": f"this {kind} costs {credits:g} credits and only {max(left, 0):g} of today's {_day_limit():g} are "
                         f"left ({DAY_ENV}): it is not made today unless the owner raises the day's limit"}
    limit = _settings()["max"]
    if credits > limit:
        return {"error": f"this generation costs {credits:g} credits, above the limit of {limit:g} per generation "
                         "(HIGGSFIELD_MCP_MAX_CREDITS): choose a shorter or cheaper one, or the owner raises the limit"}
    return {"credits": credits}


_imported: Dict[str, str] = {}


def _media(urls: List[str], kind: str) -> List[str]:
    """Higgsfield takes its own media ids, not links: each link is imported first, once (the dry run and the real
    call use the same import)."""
    ids = []
    for url in urls:
        if url not in _imported:
            answer = call("media_import_url", {"url": url, "type": kind})
            media_id = _find(answer, ("media_id",)) or _find(answer, ("id",))
            if not media_id:
                raise SignInError("signin.mcp", f"the reference {url[:80]} was not imported: {_refusal(answer) or answer}")
            _imported[url] = str(media_id)
        ids.append(_imported[url])
    return ids


def _status(job_id: str, wait: int) -> Dict[str, Any]:
    answer = call("jobs_wait", {"jobs": [{"index": 0, "job_id": job_id}], "timeout_seconds": wait})
    why = _refusal(answer)
    if why:
        return {"request_id": job_id, "status": "failed", "error": why}
    raw = str(_find(answer, ("status", "state")) or "in_progress").lower()
    status = {"cancelled": "canceled", "ip_detected": "failed", "error": "failed", "running": "in_progress",
              "processing": "in_progress", "pending": "queued"}.get(raw, raw)
    if status not in ("queued", "in_progress", "completed", "failed", "nsfw", "canceled"):
        status = "in_progress"
    urls = _links(answer) if status == "completed" else []
    out = {"request_id": job_id, "status": status, "url": urls[0] if urls else None, "urls": urls,
           "error": None if status in ("completed", "queued", "in_progress") else (
               "Higgsfield flagged it as someone's protected content: confirm the rights in Higgsfield" if raw == "ip_detected"
               else str(_find(answer, ("error", "message", "reason")) or raw))}
    return out


def _generate(kind: str, params: Dict[str, Any], refs: List[str], role: str, dry_run: bool, waits: int) -> Dict[str, Any]:
    if refs:                                              # priced as it will be made: "animate this image" without the
        params = dict(params, medias=[{"value": _media_one(r, "image"), "role": role} for r in refs])   # image has no price;
        # a link is imported, a file the person sent (in the company's video/ folder) is uploaded: no public link needed
    priced = _price(kind, params)
    if priced.get("error"):
        return priced
    if dry_run:
        return {"ok": True, "preview": f"Make one {kind} with {params['model']} on the company's Higgsfield account "
                                       f"({priced['credits']:g} credits)", **_money(priced["credits"])}
    answer = call(f"generate_{kind}_batch", {"requests": [{"index": 0, "params": dict(params, count=1)}], "context": CONTEXT})
    why = _refusal(answer)
    job_id = _find(answer, ("job_id", "jobId")) or _find(answer, ("id",))
    if why or not job_id:
        why = why or f"Higgsfield did not start the {kind}: {str(answer)[:300]}"
        return {"error": why, **({"busy": True} if BUSY.search(why) else {})}
    _add_spent(priced["credits"])                        # started = paid: counted in today's credits
    state = {"status": "in_progress", "url": None, "urls": []}
    for _ in range(waits):
        state = _status(str(job_id), 15)
        if state["status"] in TERMINAL:
            break
    if state["status"] in ("failed", "nsfw", "canceled"):
        return {"error": f"the {kind} was not made ({state['status']}): {state['error']}", "request_id": str(job_id)}
    done = state["status"] == "completed"
    return {"ok": True, "status": "completed" if done else "in_progress", "url": state["url"], "urls": state["urls"],
            "request_id": str(job_id), "model": params["model"], **_money(priced["credits"])}


def _as_list(value: Any) -> List[str]:
    """A list argument as the model sent it: a real list, a JSON list written as text ('["a.ogg"]'), or one string."""
    if isinstance(value, str):
        text = value.strip()
        if text.startswith("["):
            try:
                value = json.loads(text)
            except ValueError:
                value = [text]
        else:
            value = [text]
    return [str(v).strip() for v in (value or []) if str(v).strip()]


def _real(fn, *args) -> Dict[str, Any]:
    try:
        return fn(*args)
    except SignInError as exc:
        if exc.code == "signin.need":
            return {"error": "The Higgsfield account is not signed in here: run ./bin/agentco signin higgsfield-mcp on the server"}
        return {"error": f"Higgsfield: {exc.detail or exc.code}"}


def _demo(tool: str, dry_run: bool = False) -> Dict[str, Any]:
    from agentco import contracts
    answer = contracts.demo("creative", tool)
    if dry_run and isinstance(answer, dict):
        return {"ok": True, "preview": f"{tool} in demo mode: nothing is made", "cost": answer.get("cost"),
                "unit": answer.get("unit"), "demo": True}
    return answer


def get_cost(kind: str, model: Optional[str] = None, seconds: Optional[int] = None) -> Dict[str, Any]:
    """What one image or video would cost, in credits (and dollars when the company set what a credit costs)."""
    if MODE == "mock":
        return _demo("get_cost")
    if kind not in ("image", "video"):
        return {"error": "kind is image or video"}
    def work():
        cfg = _settings()
        params = {"model": model or cfg[kind], "prompt": "price check", "use_unlim": cfg["unlim"]}
        if kind == "video" and seconds:
            params["duration"] = int(seconds)
        answer = call(f"generate_{kind}", {"params": dict(params, get_cost=True), "context": CONTEXT})
        why = _refusal(answer)
        if why:
            return {"error": why}
        credits = _credits(answer)
        if credits is None:
            return {"error": "Higgsfield gave no price for this generation"}
        out = {"kind": kind, "model": params["model"], "credits": credits,
               "cost": round(credits * cfg["rate"], 4) if cfg["rate"] else credits, "unit": "USD" if cfg["rate"] else "credits"}
        if credits > cfg["max"]:
            out["note"] = f"above the limit of {cfg['max']:g} credits per generation (HIGGSFIELD_MCP_MAX_CREDITS): it would be refused"
        return out
    return _real(work)


def generate_image(prompt: str, model: Optional[str] = None, aspect_ratio: Optional[str] = None,
                   reference_urls: Optional[List[str]] = None, dry_run: bool = False) -> Dict[str, Any]:
    """One image on the company's account; it usually finishes in 10-20 seconds and comes back with its link."""
    if MODE == "mock":
        return _demo("generate_image", dry_run)
    params = {"model": model or _settings()["image"], "prompt": prompt, "use_unlim": _settings()["unlim"],
              **({"aspect_ratio": aspect_ratio} if aspect_ratio else {})}
    return _real(_generate, "image", params, _as_list(reference_urls), "image", dry_run, 3)


def generate_video(prompt: str, seconds: Optional[int] = None, model: Optional[str] = None,
                   start_image_url: Optional[str] = None, dry_run: bool = False) -> Dict[str, Any]:
    """One video on the company's account; videos take 1-3 minutes, so it usually answers in_progress with its
    request_id for generation_status."""
    if MODE == "mock":
        return _demo("generate_video", dry_run)
    params = {"model": model or _settings()["video"], "prompt": prompt, "use_unlim": _settings()["unlim"],
              **({"duration": int(seconds)} if seconds else {})}
    return _real(_generate, "video", params, [start_image_url] if start_image_url else [], "start_image", dry_run, 1)


def generation_status(request_id: str) -> Dict[str, Any]:
    """Whether a generation has finished, and its links."""
    if MODE == "mock":
        return _demo("generation_status")
    if not JOB_ID.match(str(request_id)):
        return dict(NOT_A_JOB)
    return _real(_status, request_id, 10)


RECIPE_ID = re.compile(r"^[a-z0-9][a-z0-9-]{0,59}$")    # a plain recipe id: never a /command, a Katana slug or a handoff
RECIPE_KEEP = 6 * 3600                                   # recipes change rarely: read once per 6 h per process
_recipes: Dict[str, Any] = {}


def _kept(key: str, fetch) -> Any:
    """Higgsfield's answer for `key`, read at most once per RECIPE_KEEP (errors are not kept)."""
    hit = _recipes.get(key)
    if hit and time.time() - hit[0] < RECIPE_KEEP:
        return hit[1]
    answer = fetch()
    if not (isinstance(answer, dict) and answer.get("error")):
        _recipes[key] = (time.time(), answer)
    return answer


def _section(text: str, title: str) -> Optional[str]:
    """The body of one `## title` section of a recipe's markdown, up to the next `## `."""
    m = re.search(rf"^## {re.escape(title)}\s*\n(.*?)(?=^## |\Z)", text, re.S | re.M)
    return m.group(1).strip() if m else None


def _recipe(answer: Dict[str, Any]) -> Dict[str, Any]:
    """One recipe as the agent uses it with our tools: its locked settings, its master prompt and, for a video, the
    start frame made first. Higgsfield's chat instructions (widgets, uploads, its own tool names) are left out."""
    text = str(answer.get("instructions_markdown") or "")
    meta = answer.get("preset") or {}
    params_text = _section(text, "Generation parameters") or ""
    block = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", params_text, re.S)
    try:
        params = json.loads(block.group(1)) if block else {}
    except ValueError:
        params = {}
    prompt = _section(text, "Master prompt")
    if not params or not prompt:
        return {"error": f"the recipe {meta.get('id')} has no settings or master prompt to follow"}
    frame_prompt = _section(text, "Preprocessing master prompt")
    frame_model = re.search(r"generate_image(?:_batch)?`[^\n]*?model `([^`]+)`", text)
    frame = {"model": frame_model.group(1) if frame_model else _settings()["image"], "prompt": frame_prompt} \
        if frame_prompt else None
    return {"id": meta.get("id"), "title": meta.get("title"), "output_type": meta.get("output_type"),
            "effect": meta.get("description"), "params": params, "prompt": prompt, "start_frame": frame}


def _model(answer: Dict[str, Any]) -> Dict[str, Any]:
    """A model's limits: what it makes, the lengths and frame shapes it takes, its settings and their choices."""
    if not answer.get("id"):
        return {"error": f"Higgsfield knows no such model: {_refusal(answer) or str(answer)[:200]}"}
    params = [{k: p[k] for k in ("name", "description", "options", "default", "min", "max") if p.get(k) is not None}
              for p in answer.get("parameters") or [] if isinstance(p, dict)]
    roles = sorted({r for m in answer.get("medias") or [] for r in m.get("roles") or []})
    return {"id": answer["id"], "name": answer.get("name"), "output_type": answer.get("output_type"),
            "description": answer.get("description"), "aspect_ratios": answer.get("aspect_ratios") or [],
            "parameters": params, "reference_roles": roles}


HOW = ("A recipe's prompt is used unchanged with its params.model. A video recipe with a start_frame: first "
       "generate_image(prompt=start_frame.prompt, model=start_frame.model, aspect_ratio=params.aspect_ratio, "
       "reference_urls=[the product's real photo]), then generate_video(prompt, model=params.model, "
       "seconds=params.duration, start_image_url=that image). An image recipe: generate_image(prompt, model=params.model, "
       "aspect_ratio=params.aspect_ratio, reference_urls=[the product's real photo]). Price first with get_cost, as always.")


def recipes(recipe: Optional[str] = None, model: Optional[str] = None) -> Dict[str, Any]:
    """Higgsfield's own ready recipes and model limits, read live from the account (nothing is made, nothing is paid):
    no argument = the list of recipes; recipe = one recipe's settings and master prompt; model = that model's limits."""
    if MODE == "mock":
        return _demo("recipes")
    if recipe:
        recipe = str(recipe).strip().lstrip("/").lower()
        if not RECIPE_ID.match(recipe):
            return {"error": "a recipe is named by its id from the list (e.g. hero-shot, crane-reveal)"}
        def one():
            answer = _kept(f"recipe:{recipe}", lambda: call("get_preset_instructions", {"preset": recipe}))
            if _refusal(answer):
                return {"error": _refusal(answer)}
            if answer.get("mode") != "preset":                # a command, a mode text or an unknown word: not a recipe
                return {"error": f"Higgsfield has no ready recipe named {recipe}: ask recipes() for the list"}
            found = _recipe(answer)
            return found if found.get("error") else {"kind": "recipe", "recipe": found, "how": HOW}
        return _real(one)
    if model:
        def limits():
            answer = _kept(f"model:{model}", lambda: call("models_explore", {"action": "get", "model_id": str(model)}))
            if _refusal(answer):
                return {"error": _refusal(answer)}
            found = _model(answer)
            return found if found.get("error") else {"kind": "model", "model": found}
        return _real(limits)
    def catalog():
        answer = _kept("catalog", lambda: call("get_preset_instructions", {}))
        if _refusal(answer):
            return {"error": _refusal(answer)}
        items = [{k: p.get(k) for k in ("id", "title", "description", "output_type")}
                 for p in answer.get("presets") or [] if isinstance(p, dict) and RECIPE_ID.match(str(p.get("id") or ""))]
        return {"kind": "catalog", "recipes": items}
    return _real(catalog)


INTONE = "intone"                                        # Higgsfield Intone: a face speaks the voice it is given
TALK_PROMPT = ("The character speaks to the camera with natural expressions and small head movements, in a bright, "
               "clean room; no text, no captions, no logo on screen.")
AUDIO_TYPES = {".mp3": "audio/mpeg", ".wav": "audio/wav", ".m4a": "audio/mp4"}
IMAGE_TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp"}
LOCAL_MAX = 50 * 1024 * 1024                             # Higgsfield's own limit for one file
UPLOAD_TRIES, UPLOAD_PAUSE = 4, 4.0                      # the storage drops a connection now and then (2026-11-30)
_uploaded: Dict[str, str] = {}


def _company_file(path: str) -> Path:
    """A file the studio made or a person sent: only inside the company's video/ folder, never anywhere else."""
    root = os.environ.get("COMPANY_DIR")
    if not root:
        raise SignInError("signin.mcp", "COMPANY_DIR is not set, so a file on the server cannot be found")
    base = (Path(root) / "video").resolve()
    given = Path(str(path).strip())
    if given.is_absolute():
        tries = [given]
    else:                                                # as the agent wrote it: from the company folder, from video/,
        tries = [Path(root) / given, base / given] + [base / sub / given.name for sub in ("out", "inbox", "sources")]
        if not given.suffix:                             # a voice_sample's draft_id
            tries += [base / "out" / f"{given.name}{ext}" for ext in (".ogg", ".mp3", ".wav")]
    p = next((t.resolve() for t in tries if t.resolve().is_file() and base in t.resolve().parents), None)
    if p is None:
        raise SignInError("signin.mcp", f"{path} is not a file in the company's video folder: give voice_sample's file "
                                        "or its draft_id, or a picture's link")
    if p.stat().st_size > LOCAL_MAX:
        raise SignInError("signin.mcp", f"{p.name} is larger than 50 MB")
    return p


def _as_mp3(p: Path) -> Path:
    """The studio's voice is a Telegram voice message (.ogg); Higgsfield takes mp3, wav or m4a."""
    if p.suffix.lower() in AUDIO_TYPES:
        return p
    import subprocess
    import tempfile
    out = Path(tempfile.mkdtemp(prefix="hf-voice-")) / f"{p.stem}.mp3"
    try:
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(p), "-ac", "1", "-ar", "44100", "-b:a", "128k", str(out)],
                       check=True, timeout=120, capture_output=True)
    except (OSError, subprocess.SubprocessError):
        raise SignInError("signin.mcp", f"{p.name} could not be made into an mp3 (ffmpeg)") from None
    return out


def _put(url: str, p: Path, content_type: str) -> None:
    """A file's bytes to the address Higgsfield gave: a dropped connection or a busy storage is tried again; 412 means an
    earlier try already stored it (If-None-Match)."""
    why = ""
    for attempt in range(UPLOAD_TRIES):
        if attempt:
            time.sleep(UPLOAD_PAUSE * attempt)
        try:
            r = _http().put(url, content=p.read_bytes(), headers={"Content-Type": content_type, "If-None-Match": "*"}, timeout=180)
        except Exception as exc:  # noqa: BLE001 - httpx's network errors
            why = type(exc).__name__
            continue
        if r.status_code < 300 or (attempt and r.status_code == 412):
            return
        why = f"HTTP {r.status_code}"
        if r.status_code < 500 and r.status_code not in (408, 429):
            break
    raise SignInError("signin.mcp", f"{p.name} was not uploaded: {why}")


def _upload(p: Path, kind: str) -> str:
    """A file on the server to Higgsfield's storage: a presigned upload, then confirmed; once per file version."""
    key = f"{p}:{p.stat().st_mtime_ns}"
    if key in _uploaded:
        return _uploaded[key]
    content_type = (AUDIO_TYPES if kind == "audio" else IMAGE_TYPES).get(p.suffix.lower())
    if not content_type:
        raise SignInError("signin.mcp", f"{p.name}: an {kind} must be one of {', '.join(AUDIO_TYPES if kind == 'audio' else IMAGE_TYPES)}")
    answer = call("media_upload", {"filename": p.name, "content_type": content_type})
    url, media_id = _find(answer, ("upload_url",)), _find(answer, ("media_id",)) or _find(answer, ("id",))
    if not url or not media_id:
        raise SignInError("signin.mcp", f"Higgsfield gave no upload place for {p.name}: {_refusal(answer) or str(answer)[:200]}")
    _put(url, p, content_type)
    why = _refusal(call("media_confirm", {"type": kind, "media_id": str(media_id)}))
    if why:
        raise SignInError("signin.mcp", f"{p.name} was not confirmed: {why}")
    _uploaded[key] = str(media_id)
    return str(media_id)


def public_link(p: Path, content_type: str) -> str:
    """A file of the company on the account's own storage: its lasting public link, for a service that takes links only
    (Instagram's pictures: instagram/files.py, once a person approved the post). Raises SignInError."""
    if p.stat().st_size > LOCAL_MAX:
        raise SignInError("signin.mcp", f"{p.name} is larger than 50 MB")
    answer = call("media_upload", {"filename": p.name, "content_type": content_type})
    target, media_id, link = _find(answer, ("upload_url",)), _find(answer, ("media_id",)), _find(answer, ("url",))
    if not media_id or not str(target or "").startswith("https://") or not str(link or "").startswith("https://"):
        raise SignInError("signin.mcp", f"Higgsfield gave no upload place for {p.name}: {_refusal(answer) or str(answer)[:200]}")
    _put(target, p, content_type)
    why = _refusal(call("media_confirm", {"type": content_type.split("/", 1)[0], "media_id": str(media_id)}))
    if why:
        raise SignInError("signin.mcp", f"{p.name} was not confirmed: {why}")
    return str(link)


def _media_one(ref: str, kind: str) -> str:
    """A link is imported, a file in the company's video folder is uploaded."""
    if str(ref).startswith("https://"):
        return _media([str(ref)], kind)[0]
    p = _company_file(str(ref))
    return _upload(_as_mp3(p) if kind == "audio" else p, kind)


def talking_video(character_image: str, voice: Any, prompt: Optional[str] = None, location_image: Optional[str] = None,
                  aspect_ratio: Optional[str] = "9:16", resolution: Optional[str] = None, lipsync: Any = True,
                  dry_run: bool = False) -> Dict[str, Any]:
    """A face speaks the given voice (Higgsfield Intone, any language: it follows the recording), then its lips are
    matched to that same voice once more (Sync Lipsync 3: Intone's mouth drifts in Uzbek, 2026-11-17). The face is a
    picture link or a file in the company's video folder; the voice 1 to 6 recordings, 2 to 30 s in all."""
    if MODE == "mock":
        return _demo("talking_video", dry_run)
    voices = _as_list(voice)
    if not character_image or not voices:
        return {"error": "a talking video needs the face's picture and at least one voice recording"}
    if len(voices) > 6:
        return {"error": "at most 6 voice recordings in one talking video"}
    def work():
        medias = [{"value": _media_one(character_image, "image"), "role": "character_images"}]
        if location_image:
            medias.append({"value": _media_one(location_image, "image"), "role": "location_image"})
        medias += [{"value": _media_one(v, "audio"), "role": "audio_references"} for v in voices]
        params = {"model": INTONE, "prompt": prompt or TALK_PROMPT, "use_unlim": _settings()["unlim"], "medias": medias,
                  **({"aspect_ratio": aspect_ratio} if aspect_ratio else {}),
                  **({"resolution": resolution} if resolution else {})}
        sync = _wanted(lipsync) and len(voices) == 1                  # one voice file: the lips re-matched to it
        key = json.dumps([[m["value"] for m in medias], aspect_ratio, resolution, sync])   # the same face, voice and frame
        if not dry_run:
            again = _made_already(key)
            if again:
                return again
        out = _generate("video", params, [], "", dry_run, TALK_WAITS)   # waits for it: the link comes back and is sent
        if dry_run:
            if sync and out.get("ok"):
                out["preview"] += f", then its lips matched to the voice with Sync Lipsync 3 (about {LIPSYNC_PER_SECOND:g} credits a second of voice)"
            return out
        if out.get("request_id") and not out.get("error"):
            _talks[key] = (time.time(), str(out["request_id"]))
        if sync and out.get("status") == "completed":
            out = _lipsynced(out, medias[-1]["value"])
            _talks[key] = (time.time(), str(out["request_id"]))
        return out
    return _real(work)


LIPSYNC = "sync_so"                                      # Sync Lipsync 3: a video's lips re-matched to an audio track
LIPSYNC_PER_SECOND = 0.95                                # what it cost on the account, 2026-11-17 (10.95 for 12 s)


def _wanted(value: Any) -> bool:
    return str(value).strip().lower() not in ("false", "0", "no", "off", "none", "")


def _lipsynced(made: Dict[str, Any], audio_id: str) -> Dict[str, Any]:
    """Intone's finished video and the same voice through Sync Lipsync 3. Its tail (Intone runs 2.5 s past the voice)
    stays, the voice padded with silence. If the lipsync cannot be made, Intone's own video is the answer, said so."""
    params = {"model": LIPSYNC, "sync_mode": "silence", "use_unlim": _settings()["unlim"],
              "medias": [{"value": made["request_id"], "role": "input_video"}, {"value": audio_id, "role": "input_audio"}]}
    synced = _generate("video", params, [], "", False, TALK_WAITS)
    if synced.get("error"):
        return dict(made, note=f"the lips were not matched once more ({synced['error']}): this is Intone's own video")
    credits = (made.get("credits") or 0) + (synced.get("credits") or 0)
    out = dict(synced, model=f"{INTONE} + {LIPSYNC}", talking_request_id=made["request_id"], **_money(credits))
    if synced.get("status") != "completed":
        out["note"] = ("the lips are being matched to the voice: ask creative:generation_status with this request_id in a "
                       f"minute or two; Intone's video before it: {made.get('url')}")
    return out


TALK_WAITS = 24                                          # 24 x 15 s: a talking video is usually ready in 1-4 min
TALK_AGAIN = 30 * 60                                     # the same talking video is never paid for twice in 30 min
_talks: Dict[str, Any] = {}


def _made_already(key: str) -> Optional[Dict[str, Any]]:
    """The same face, voice and frame asked again soon after: the job that is running or done, not a second one paid
    (2026-11-16: the agent asked the wrong tool for the status, thought it failed and started it five times)."""
    hit = _talks.get(key)
    if not hit or time.time() - hit[0] > TALK_AGAIN:
        return None
    state = _status(hit[1], 5)
    if state["status"] in ("failed", "nsfw", "canceled"):
        return None                                      # it really failed: a new one may be made
    done = state["status"] == "completed"
    return {"ok": True, "status": "completed" if done else "in_progress", "url": state.get("url"),
            "request_id": hit[1], "cost": 0.0, "unit": "USD", "credits": 0,
            "note": ("this talking video was already made from the same face and voice: here it is, nothing new was paid"
                     if done else "this talking video is already being made from the same face and voice: nothing new "
                     "was started; ask creative:generation_status with this request_id in a minute or two")}


# ------------------------------------------------------------------ a real person talking in their own cloned voice (MAGI-2)

TALK_MIN, TALK_MAX = 4, 30                               # MAGI-2's video length, whole seconds (models_explore, 2026-11-30)
VOICE_MIN, VOICE_MAX = 2.0, 30.0                         # … and what it takes as a recording
PHOTOS_MAX = 10
CHARACTER_URLS = "HIGGSFIELD_MCP_CHARACTER_URLS"         # the standing character sheet's links (the Connections page)
JOBS_KEPT = 100
SHORT_VOICE = 2.3                                        # what a recording under VOICE_MIN is padded to with silence
_jobs_lock = threading.Lock()
LANGUAGE_NAMES = {"uz": "Uzbek", "ru": "Russian", "en": "English"}
SPOKEN_TAG = re.compile(r"\[[^\[\]]{1,40}\]")

JOB_ID = re.compile(r"^[0-9a-fA-F]{8}(-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}$")
NOT_A_JOB = {"error": "that is not a generation's request_id", "unavailable": True}      # e.g. `agentco check`'s sample

SAY = {
    "preview": {"uz": "Gapiruvchi video: {sec} soniya, {ratio}, 1080p ({model}). Ovoz: {voice}. Rasmlar: {n} ta. "
                      "Narxi: {credits:g} kredit. Sahna: {prompt}",
                "ru": "Говорящее видео: {sec} с, {ratio}, 1080p ({model}). Голос: {voice}. Фото: {n}. "
                      "Цена: {credits:g} кредитов. Сцена: {prompt}",
                "en": "Talking video: {sec} s, {ratio}, 1080p ({model}). Voice: {voice}. Photos: {n}. "
                      "Price: {credits:g} credits. Scene: {prompt}"},
    "lip": {"uz": " Lab tuzatish kerak bo'lsa (alohida so'raladi): yana {credits:g} kredit.",
            "ru": " Если понадобится исправить губы (спросим отдельно): ещё {credits:g} кредитов.",
            "en": " If the lips need fixing (asked separately): {credits:g} more credits."},
    "left": {"uz": " Balans: {credits:g} kredit.", "ru": " Баланс: {credits:g} кредитов.", "en": " Balance: {credits:g} credits."},
    "shot": {"uz": "Film kadri: {sec} soniya, {ratio} ({model}). Narxi: {credits:g} kredit. Kadr: {prompt}",
             "ru": "Кадр фильма: {sec} с, {ratio} ({model}). Цена: {credits:g} кредитов. Кадр: {prompt}",
             "en": "A film's shot: {sec} s, {ratio} ({model}). Price: {credits:g} credits. Shot: {prompt}"},
    "started": {"uz": "Video boshlandi ({credits:g} kredit). Odatda 4–11 daqiqa oladi; keyin ovoz va yuz tekshiriladi. ID: {id}",
                "ru": "Видео запущено ({credits:g} кредитов). Обычно 4–11 минут; затем проверяются голос и лицо. ID: {id}",
                "en": "The video is being made ({credits:g} credits). It usually takes 4–11 minutes; then its voice and "
                      "face are checked. ID: {id}"},
    "lips": {"uz": "Tayyor videoning lablari asl ovozga qayta moslanadi (Sync Lipsync 3). Ovoz: {voice}. Narxi: {credits:g} kredit.",
             "ru": "Губы готового видео заново подгоняются под исходный голос (Sync Lipsync 3). Голос: {voice}. "
                   "Цена: {credits:g} кредитов.",
             "en": "The finished video's lips are matched to the original recording again (Sync Lipsync 3). Voice: {voice}. "
                   "Price: {credits:g} credits."},
}


def _say(key: str, **values: Any) -> str:
    """In the reader's language: the approver's while an approved call runs, else the company's."""
    from agentco.runtime import acting
    lang = str(acting.language(os.environ.get("COMPANY_LANGUAGE") or "uz") or "uz")
    return SAY[key].get(lang, SAY[key]["uz"]).format(**values)


_siblings: Dict[str, Any] = {}


def _sibling(name: str):
    if name not in _siblings:
        import importlib.util
        spec = importlib.util.spec_from_file_location(f"higgsfield_mcp_{name}", Path(__file__).with_name(f"{name}.py"))
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)  # type: ignore[union-attr]
        _siblings[name] = module
    return _siblings[name]


def _studio() -> Path:
    """The company's own photos and recordings for talking videos: data/kreator/characters/<person>/ and
    data/kreator/voice/ (the voiceover connector writes there)."""
    root = os.environ.get("COMPANY_DIR")
    if not root:
        raise SignInError("signin.mcp", "COMPANY_DIR is not set, so the company's files cannot be found")
    return Path(root) / "data" / "kreator"


def _file(given: str) -> Path:
    """A photo or a recording as an agent names it: in the company's data/kreator folder, or in its video folder (a photo
    a person sent, a file the studio made); never anything outside them."""
    base = _studio().resolve()
    name = str(given or "").strip()
    tries = [base / name, base / "voice" / name, base / "characters" / name]
    found = next((t.resolve() for t in tries if name and t.resolve().is_file() and base in t.resolve().parents), None)
    if found is None:
        try:
            return _company_file(name)
        except (SignInError, OSError, ValueError):
            raise SignInError("signin.mcp", f"{name[:80] or 'nothing'} is not a file in the company's data/kreator or video "
                                            "folder") from None
    if found.stat().st_size > LOCAL_MAX:
        raise SignInError("signin.mcp", f"{found.name} is larger than 50 MB")
    return found


def _photos(character: Optional[str], given: Optional[List[str]]) -> List[str]:
    """The character sheet of one video: the photos named, else the person's folder, else the standing sheet (the links
    on the Connections page, or the only person there is)."""
    if isinstance(given, str):
        given = [given]
    if given:
        return [str(g).strip() for g in given if str(g).strip()]
    people = _studio() / "characters"
    folders = sorted(f for f in people.iterdir() if f.is_dir()) if people.is_dir() else []
    links = re.findall(r"https://[^\s,;]+", os.environ.get(CHARACTER_URLS, ""))
    if character:
        wanted = str(character).strip().lower()
        named = [f for f in folders if f.name.lower() == wanted]
        if not named and (folders or not links):          # never another person's face for the one who was named
            raise SignInError("signin.mcp", f"there is no character sheet named {character}; "
                                            f"there are: {', '.join(f.name for f in folders) or 'none yet'}")
        folders = named
    elif links:
        folders = []
    if len(folders) > 1:
        raise SignInError("signin.mcp", f"whose video is it? character is one of: {', '.join(f.name for f in folders)}")
    if folders:
        return [f"characters/{folders[0].name}/{p.name}" for p in sorted(folders[0].iterdir()) if p.suffix.lower() in IMAGE_TYPES]
    return links


def _person_media(ref: str, kind: str) -> str:
    """A link is imported, a photo or a recording of the company's is uploaded."""
    if str(ref).startswith("https://"):
        return _media([str(ref)], kind)[0]
    p = _file(ref)
    return _upload(_as_mp3(p) if kind == "audio" else p, kind)


def _voice_seconds(voice: str) -> Optional[float]:
    """How long a recording on this server is; None for a link, which is not downloaded."""
    if str(voice).startswith("https://"):
        return None
    quality = _sibling("quality")
    try:
        return quality.seconds(_file(voice))
    except quality.CheckError as exc:
        raise SignInError("signin.mcp", str(exc)) from None


def _jobs_file() -> Optional[Path]:
    root = os.environ.get("COMPANY_DIR")
    return Path(root) / "run" / "higgsfield-jobs.json" if root else None


def _jobs() -> List[Dict[str, Any]]:
    f = _jobs_file()
    try:
        rows = json.loads(f.read_text(encoding="utf-8")) if f and f.is_file() else []
    except (OSError, ValueError):
        rows = []
    return [r for r in rows if isinstance(r, dict)] if isinstance(rows, list) else []


def _note_job(out: Dict[str, Any], kind: str, **more: Any) -> None:
    """A started talking video or lip-sync goes into this server's list, so an agent finds it after the approval."""
    f = _jobs_file()
    if f is None or not out.get("request_id"):
        return
    from agentco.runtime.clock import company_stamp
    row = {"request_id": out["request_id"], "kind": kind, "at": company_stamp(), "credits": out.get("credits"), **more}
    with _jobs_lock:
        f.parent.mkdir(exist_ok=True)
        part = f.with_suffix(".part")
        part.write_text(json.dumps(([row] + _jobs())[:JOBS_KEPT], ensure_ascii=False, indent=1), encoding="utf-8")
        part.replace(f)


def _recorded(voice: str) -> Dict[str, Any]:
    """What a recording made here says (voiceover keeps it beside the file); {} for a link or a file put there by hand."""
    if str(voice).startswith("https://"):
        return {}
    try:
        row = json.loads(_file(voice).with_suffix(".json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return row if isinstance(row, dict) else {}


def _with_words(prompt: str, voice: str) -> str:
    """The prompt with the exact words of the recording: the model speaks the line again itself, and when it knows the
    words it keeps closer to our timing."""
    row = _recorded(voice)
    said = " ".join(SPOKEN_TAG.sub(" ", str(row.get("spoken") or row.get("text") or "")).split())
    if not said or said in prompt:
        return prompt
    name = LANGUAGE_NAMES.get(str(row.get("language") or "uz"), "Uzbek")
    return f'{prompt} The person speaks {name} and says exactly these words, nothing more: "{said}"'


def _lip_price(secs: int) -> Optional[float]:
    """What the lip fix of a video this long costs, None when it has no price or is above the limit."""
    found = _kept(f"lips:{int(secs)}", lambda: _price("video", {"model": LIPSYNC, "duration": int(secs), "use_unlim": _settings()["unlim"]}))
    credits = found.get("credits") if isinstance(found, dict) else None
    return credits if credits is not None and credits <= _settings()["max"] else None


def _left() -> Optional[float]:
    """The credits on the account, beside a price; None when they cannot be read (a price never waits for it)."""
    try:
        return _number(call("balance", {}), "credits")
    except SignInError:
        return None


def _voice_media(voice: str) -> str:
    """A recording as Higgsfield takes it. One shorter than the models' minimum is followed by silence."""
    if str(voice).startswith("https://"):
        return _media([str(voice)], "audio")[0]
    path, quality = _file(voice), _sibling("quality")
    try:
        if quality.seconds(path) < VOICE_MIN:
            path = quality.padded(path, SHORT_VOICE, _studio() / "voice" / "padded")
    except quality.CheckError as exc:
        raise SignInError("signin.mcp", str(exc)) from None
    return _upload(_as_mp3(path), "audio")


def balance() -> Dict[str, Any]:
    """The plan and the credits left on the account; nothing is spent."""
    if MODE == "mock":
        return _demo("balance")

    def work():
        answer = call("balance", {})
        why = _refusal(answer)
        if why:
            return {"error": why}
        credits = _number(answer, "credits")
        if credits is None:
            return {"error": "Higgsfield gave no balance"}
        return {"credits": credits, "plan": str(_find(answer, ("subscription_plan_type", "plan", "plan_type")) or ""),
                "max_per_generation": _settings()["max"]}
    return _real(work)


def person_video(voice: str, prompt: str, character: Optional[str] = None, character_images: Optional[List[str]] = None,
                  seconds: Optional[int] = None, aspect_ratio: Optional[str] = "9:16", dry_run: bool = False) -> Dict[str, Any]:
    """A real person says a finished recording: their photos and the recording go into one MAGI-2 call. The recording
    decides the length (rounded up, never sped up). Nothing is uploaded before a person approved it."""
    if MODE == "mock":
        return _demo("person_video", dry_run)

    def work():
        photos = _photos(character, character_images)
        if not photos:
            return {"error": "there is no character sheet yet: put 6 photos of the person into data/kreator/characters/<name>/ "
                             f"on the server, or their links into {CHARACTER_URLS} (the Connections page, Higgsfield's card)"}
        if len(photos) > PHOTOS_MAX:
            return {"error": f"at most {PHOTOS_MAX} photos of the person (6 is the tested number), not {len(photos)}"}
        if not str(prompt or "").strip():
            return {"error": "the prompt is empty: describe the place, the framing and the camera in English"}
        length = _voice_seconds(voice)
        if length is None and not seconds:
            return {"error": "seconds is needed for a recording given as a link: its length, rounded up"}
        if length is not None and not VOICE_MIN <= length <= VOICE_MAX:
            return {"error": f"the recording is {length:.2f} s and the model takes {VOICE_MIN:g}–{VOICE_MAX:g} s: change the "
                             "text, never the pace"}
        need = max(TALK_MIN, math.ceil(length)) if length is not None else 0
        secs = int(seconds) if seconds else need
        if secs < need:
            return {"error": f"the recording is {length:.2f} s, so the video is at least {need} s: the voice is never sped up or cut"}
        if not TALK_MIN <= secs <= TALK_MAX:
            return {"error": f"a talking video is {TALK_MIN}–{TALK_MAX} seconds, not {secs}"}
        cfg = _settings()
        params = {"model": cfg["talk"], "prompt": _with_words(str(prompt).strip(), voice), "duration": secs, "resolution": "1080p",
                  "aspect_ratio": aspect_ratio or "9:16", "use_unlim": cfg["unlim"]}
        shown = Path(str(voice)).name + (f" ({length:.2f} s)" if length is not None else "")
        if dry_run:                                       # the price depends on the length alone: nothing leaves this server
            for p in photos:
                if not p.startswith("https://"):
                    _file(p)
            priced = _price("video", params)
            if priced.get("error"):
                return priced
            text = _say("preview", sec=secs, ratio=params["aspect_ratio"], model=cfg["talk"], voice=shown,
                        n=len(photos), credits=priced["credits"], prompt=str(prompt).strip()[:400])
            fix, left = _lip_price(secs), _left()
            text += (_say("lip", credits=fix) if fix else "") + (_say("left", credits=left) if left is not None else "")
            return {"ok": True, "preview": text, "pinned": {"seconds": secs}, **_money(priced["credits"])}
        medias = [{"value": _person_media(p, "image"), "role": "image_references"} for p in photos]
        medias.append({"value": _person_media(voice, "audio"), "role": "audio_references"})
        out = _generate("video", dict(params, medias=medias), [], "", False, 0)
        if out.get("error"):
            return out
        _note_job(out, "person_video", voice=str(voice), seconds=secs, prompt=params["prompt"][:200])
        return dict(out, seconds=secs, message=_say("started", credits=out.get("credits") or 0, id=out["request_id"]))
    return _real(work)


def film_shot(prompt: str, seconds: int, voice: Optional[str] = None, character: Optional[str] = None,
              character_images: Optional[List[str]] = None, show_person: bool = True, aspect_ratio: Optional[str] = "9:16",
              label: Optional[str] = None, dry_run: bool = False) -> Dict[str, Any]:
    """One shot of a film: MAGI-2 with the person's photos (show_person), a recording (voice) or neither. Its check (dry_run)
    needs no recording: the price depends on the length alone, and says what its lip fix would cost."""
    if MODE == "mock":
        return _demo("film_shot", dry_run)

    def work():
        secs = int(seconds or 0)
        if not TALK_MIN <= secs <= TALK_MAX:
            return {"error": f"a shot is {TALK_MIN}–{TALK_MAX} seconds, not {secs}"}
        text = str(prompt or "").strip()
        if len(text) < 15:
            return {"error": "the prompt is empty: describe the place, the camera and what happens, in English"}
        photos = _photos(character, character_images) if show_person else []
        if show_person and not photos:
            return {"error": "there is no character sheet yet: put 6 photos of the person into data/kreator/characters/<name>/ "
                             f"on the server, or their links into {CHARACTER_URLS} (the Connections page, Higgsfield's card)"}
        if len(photos) > PHOTOS_MAX:
            return {"error": f"at most {PHOTOS_MAX} photos of the person (6 is the tested number), not {len(photos)}"}
        if voice:
            length = _voice_seconds(voice)
            if length is not None and (length > VOICE_MAX or length > secs):
                return {"error": f"the recording is {length:.2f} s and the shot {secs} s: the voice is never sped up or cut"}
        cfg = _settings()
        params = {"model": cfg["talk"], "prompt": text, "duration": secs, "resolution": "1080p",
                  "aspect_ratio": aspect_ratio or "9:16", "use_unlim": cfg["unlim"]}
        if dry_run:
            for p in photos:
                if not p.startswith("https://"):
                    _file(p)
            priced = _price("video", params)
            if priced.get("error"):
                return priced
            return {"ok": True, "preview": _say("shot", sec=secs, ratio=params["aspect_ratio"], model=cfg["talk"],
                                                credits=priced["credits"], prompt=text[:300]),
                    "credits_lip_fix": _lip_price(secs), "credits_left_today": round(_day_limit() - _spent_today(), 2), **_money(priced["credits"])}
        medias = [{"value": _person_media(p, "image"), "role": "image_references"} for p in photos]
        if voice:
            medias.append({"value": _voice_media(voice), "role": "audio_references"})
        out = _generate("video", dict(params, **({"medias": medias} if medias else {})), [], "", False, 0)
        if out.get("error"):
            return out
        _note_job(out, "film_shot", seconds=secs, prompt=text[:200], **({"voice": str(voice)} if voice else {}),
                  **({"label": str(label)[:60]} if label else {}))
        return dict(out, seconds=secs)
    return _real(work)


def lipsync_video(request_id: str, voice: str, dry_run: bool = False, label: Optional[str] = None) -> Dict[str, Any]:
    """A finished talking video whose voice drifted: its lips matched to the original recording (Sync Lipsync 3). The
    video's tail past the recording stays, in silence."""
    if MODE == "mock":
        return _demo("lipsync_video", dry_run)

    def work():
        if not JOB_ID.match(str(request_id)):
            return dict(NOT_A_JOB)
        state = _status(request_id, 5)
        if state.get("status") != "completed":
            return {"error": f"the video is not finished ({state.get('status') or state.get('error')}), so its lips cannot be matched"}
        params = {"model": LIPSYNC, "sync_mode": "silence", "use_unlim": _settings()["unlim"],
                  "active_speaker_detection": {"auto_detect": True},      # a hall full of faces: the one that speaks
                  "medias": [{"value": request_id, "role": "input_video"}, {"value": _voice_media(voice), "role": "input_audio"}]}
        out = _generate("video", params, [], "", dry_run, 0)
        if out.get("error"):
            return out
        if dry_run:
            return dict(out, preview=_say("lips", voice=Path(str(voice)).name, credits=out.get("credits") or 0))
        _note_job(out, "lipsync_video", voice=str(voice), of=request_id, **({"label": str(label)[:60]} if label else {}))
        return dict(out, message=_say("started", credits=out.get("credits") or 0, id=out["request_id"]))
    return _real(work)


def generations(limit: int = 10) -> Dict[str, Any]:
    """The talking videos and lip-syncs started from here, the newest first (ask generation_status for one's result)."""
    if MODE == "mock":
        return _demo("generations")
    return {"rows": _jobs()[:max(1, min(int(limit or 10), JOBS_KEPT))]}


def check_talking_video(request_id: str, voice: str, character: Optional[str] = None,
                        character_images: Optional[List[str]] = None, face: bool = True) -> Dict[str, Any]:
    """A finished talking video measured: is the voice our recording, is there sound, the size and length, and (with
    OPENROUTER_API_KEY) is it the same person in three frames and how much of the height the face fills. `face` false:
    the voice alone (a shot where somebody else speaks)."""
    if MODE == "mock":
        return _demo("check_talking_video")

    def work():
        if not JOB_ID.match(str(request_id)):
            return dict(NOT_A_JOB)
        state = _status(request_id, 5)
        if state.get("status") != "completed" or not state.get("url"):
            return {"error": f"the video is not finished ({state.get('status') or state.get('error')}): nothing to check yet",
                    "unavailable": True}
        recording = _file(voice)
        try:
            photos = _photos(character, character_images) if face else []
        except SignInError:                               # whose sheet it is was not said: the frames are judged alone
            photos = []
        local = [p if p.startswith("https://") else _file(p) for p in photos]
        return dict(_sibling("quality").check(state["url"], recording, local, look=bool(face)), request_id=request_id)
    return _real(work)


def check() -> Dict[str, Any]:
    """`signin --check`: the balance and what an image and a video would cost; nothing is made."""
    return {"balance": call("balance", {}), "image": get_cost("image"), "video": get_cost("video", seconds=5),
            "settings": {k: v for k, v in _settings().items()}}


TOOLS = {f.__name__: f for f in (get_cost, generate_image, generate_video, generation_status, recipes, talking_video, balance,
                                 person_video, film_shot, lipsync_video, generations, check_talking_video)}
