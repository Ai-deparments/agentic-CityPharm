"""Live checks used by `agentco setup` and `agentco doctor`: the Claude API key, the Telegram bot, the internet.

A check returns a `code` (translated to EN/UZ by setup_text) plus a short technical detail, never a secret."""

from __future__ import annotations

import json
import socket
import subprocess
from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Optional, Tuple


@dataclass
class Check:
    ok: bool
    code: str            # e.g. "claude.ok", "claude.auth", "tg.bad"
    detail: str = ""


def claude_key(api_key: str, models: List[str]) -> Check:
    """Free check (Models API, no tokens used): the key is accepted and can use every model the company needs."""
    if not api_key:
        return Check(False, "claude.missing")
    try:
        import anthropic
    except ImportError:
        return Check(False, "claude.sdk")
    client = anthropic.Anthropic(api_key=api_key, max_retries=1, timeout=20.0)
    missing: List[str] = []
    try:
        for model in models:
            try:
                client.models.retrieve(model)
            except anthropic.NotFoundError:
                missing.append(model)
    except anthropic.AuthenticationError:
        return Check(False, "claude.auth")
    except anthropic.PermissionDeniedError:
        return Check(False, "claude.forbidden")
    except anthropic.APIConnectionError:
        return Check(False, "claude.network")
    except anthropic.APIStatusError as exc:
        return Check(False, "claude.status", str(exc.status_code))
    if missing:
        return Check(False, "claude.models", ", ".join(missing))
    return Check(True, "claude.ok", ", ".join(models))


def claude_code_login(binary: Optional[str] = None, token: Optional[str] = None) -> Check:
    """Is Claude Code installed and signed in with a Claude account on this computer? (`claude auth status`, no model call.)
    With the company's setup token it says signed in without checking the token: `claude_token` checks it."""
    from .runtime.llm import clean_env, find_claude
    exe = find_claude(binary)
    if not exe:
        return Check(False, "cc.missing")
    try:
        r = subprocess.run([exe, "auth", "status"], capture_output=True, text=True, timeout=30, env=clean_env(token))
        data = json.loads(r.stdout)
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        return Check(False, "cc.error", str(exc)[:120])
    if not data.get("loggedIn"):
        return Check(False, "cc.login")
    return Check(True, "cc.ok", str(data.get("email") or data.get("subscriptionType") or data.get("authMethod") or ""))


def claude_token(token: str, binary: Optional[str] = None) -> Check:
    """Does Claude accept this setup token (`claude setup-token`)? Nothing free can tell, so one tiny `claude -p` call
    on the cheapest model. A token that is fine but whose usage limit is reached counts as accepted (cc.limit)."""
    from .runtime.llm import ClaudeCodeError, run_claude_code
    try:
        run_claude_code("ok", "Reply with the word ok.", "haiku", binary=binary, timeout=90, token=token)
    except ClaudeCodeError as exc:
        if exc.code == "cc.login":
            return Check(False, "provider.token_bad")
        if exc.code == "cc.limit":
            return Check(True, "cc.limit")
        return Check(False, exc.code, str(exc)[:120])
    except OSError as exc:
        return Check(False, "cc.error", str(exc)[:120])
    return Check(True, "cc.ok")


def claude_error(exc: Exception) -> Check:
    """An exception from a real Claude call → a code the user can act on (same codes as `claude_key`)."""
    from .runtime.llm import ClaudeCodeError
    if isinstance(exc, ClaudeCodeError):
        return Check(False, exc.code, str(exc)[:160])
    try:
        import anthropic
    except ImportError:
        return Check(False, "claude.sdk")
    if isinstance(exc, anthropic.AuthenticationError):
        return Check(False, "claude.auth")
    if isinstance(exc, anthropic.PermissionDeniedError):
        return Check(False, "claude.forbidden")
    if isinstance(exc, anthropic.RateLimitError):
        return Check(False, "claude.rate")
    if isinstance(exc, anthropic.APIConnectionError):
        return Check(False, "claude.network")
    if isinstance(exc, anthropic.APIStatusError):
        message = getattr(exc, "message", "") or str(exc)
        if "credit balance" in message.lower():
            return Check(False, "claude.credit")
        return Check(False, "claude.status", f"{exc.status_code}: {message[:120]}")
    return Check(False, "claude.status", f"{type(exc).__name__}: {str(exc)[:120]}")


def telegram_error_code(exc: Exception) -> str:
    from .runtime.telegram import TelegramError
    if isinstance(exc, TelegramError):
        text = (exc.description or "").lower()
        if exc.code in (401, 404):
            return "tg.bad"
        if exc.code == 409 and "webhook" in text:
            return "tg.webhook"
        if exc.code == 409:
            return "tg.busy"
        return "tg.status"
    return "tg.network"


def telegram_bot(token: str, call: Optional[Callable[..., Any]] = None) -> Tuple[Check, Optional[Dict[str, Any]]]:
    if not token:
        return Check(False, "tg.missing"), None
    if call is None:
        from .runtime.telegram import tg_call as call
    try:
        me = call(token, "getMe")
    except Exception as exc:  # noqa: BLE001 — translated into a code the user can act on
        return Check(False, telegram_error_code(exc), str(exc)[:200]), None
    return Check(True, "tg.ok", "@" + (me.get("username") or "")), me


def reachable(host: str, port: int = 443, timeout: float = 5.0) -> bool:
    try:
        socket.create_connection((host, port), timeout=timeout).close()
        return True
    except OSError:
        return False
