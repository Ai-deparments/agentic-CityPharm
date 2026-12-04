"""A system that is signed in to instead of given keys (a Higgsfield subscription), from its card on the Connections page:
the same sign-in as `agentco signin <connector>`, answered in the browser.

    start    the link to open on any computer; this server keeps what only it may know (the PKCE verifier and the state)
    finish   the address the browser landed on, pasted back → the sign-in is kept in the company's .env (mode 600), the
             system answers with real data from now on, and the page is told whose plan it is and its credits
    forget   signed out: the sign-in is revoked where it can be and removed; the system stays, waiting for a new one

A connector offers it with `signin: true` in its connector.yaml and web_start, web_finish and web_forget in its signin.py.
A try lives in this process's memory for 15 minutes, one per company and system; the pasted address, the code in it and
the tokens are never logged, audited or sent back.
"""

from __future__ import annotations

import importlib.util
import threading
import time
from typing import Any, Dict, Tuple

from agentco.setup_text import TEXT, text

from .data import Data, DataError

TRY_SECONDS = 15 * 60
_tries: Dict[Tuple[str, str], Dict[str, Any]] = {}
_lock = threading.Lock()


def _module(data: Data, cid: str) -> Any:
    path = data.marketplace / "connectors" / cid / "signin.py"
    spec = importlib.util.spec_from_file_location(f"signin_{cid.replace('-', '_')}", path)
    module = importlib.util.module_from_spec(spec)          # type: ignore[arg-type]
    spec.loader.exec_module(module)                         # type: ignore[union-attr]
    return module


def _system(data: Data, cid: str, lang: str) -> Any:
    conn = data._connector(cid, lang, unused=True)
    if not conn.signin:
        raise DataError(text("signin.none.web", lang, name=conn.name), 409, "signin.none")
    return conn


def _problem(exc: Exception, name: str, lang: str) -> DataError:
    """The connector's own refusal (a SignInError: code and detail) in the page's words; never a traceback."""
    code = str(getattr(exc, "code", "") or "signin.failed")
    detail = str(getattr(exc, "detail", "") or type(exc).__name__)[:200]
    key = next((k for k in (f"{code}.web", code) if k in TEXT), "signin.failed.web")
    return DataError(text(key, lang, detail=detail, name=name), 409, code)


def start(data: Data, cid: str, lang: str) -> Dict[str, Any]:
    conn = _system(data, cid, lang)
    try:
        tried = _module(data, conn.id).web_start()
    except Exception as exc:  # noqa: BLE001 — the network, or the sign-in's own refusal: said on the page
        raise _problem(exc, conn.name, lang) from None
    with _lock:
        _tries[(str(data.company_dir), conn.id)] = {**tried, "at": time.time()}
    return {"url": tried["started"]["url"], "minutes": TRY_SECONDS // 60}


def finish(data: Data, cid: str, pasted: str, lang: str) -> Dict[str, Any]:
    conn = _system(data, cid, lang)
    key = (str(data.company_dir), conn.id)
    with _lock:
        tried = _tries.get(key)
        if tried and time.time() - tried["at"] > TRY_SECONDS:
            _tries.pop(key, None)
            tried = None
    if not tried:
        raise DataError(text("signin.late.web", lang), 409, "signin.late")
    pasted = str(pasted or "").strip()[:4096]
    try:
        account = _module(data, conn.id).web_finish(data.company_dir, tried, pasted)
    except Exception as exc:  # noqa: BLE001 — a wrong address, an expired code, a refusal: said on the page
        raise _problem(exc, conn.name, lang) from None
    with _lock:                                             # a wrong address may be pasted again; a used code may not
        _tries.pop(key, None)
    done = data.connect(conn.id, {}, lang)
    plan, credits = str(account.get("plan") or ""), account.get("credits")
    if credits is None:
        message = text("signin.ok.web", lang, name=conn.name)
    else:
        credits = f"{float(credits):g}"
        message = text("signin.account.web", lang, name=conn.name, plan=plan or "?", credits=credits)
        if plan.lower() == "free":
            message += " " + text("signin.free.web", lang, credits=credits)
    return {"message": message, "restarted": done["restarted"]}


def forget(data: Data, cid: str, lang: str) -> Dict[str, Any]:
    conn = _system(data, cid, lang)
    try:
        _module(data, conn.id).web_forget(data.company_dir)
    except Exception as exc:  # noqa: BLE001
        raise _problem(exc, conn.name, lang) from None
    with _lock:
        _tries.pop((str(data.company_dir), conn.id), None)
    return {"message": text("signin.forgot.web", lang, name=conn.name), "restarted": bool(data.restart(data.company_dir))}
