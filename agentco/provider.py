"""Is the company's model provider connected — can the agents actually run?

A free check (no tokens spent): the Claude subscription through `claude auth status`, or the API key through the
Models API. Read by the business page (the "heart" indicator that shows whether the agents are plugged in), and by
the scheduler (`scheduler.provider_watch`), which tells the owner on Telegram the moment it goes down and again every
12 hours until it is signed in again.
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from agentco import checks


# The distinct models a company runs (resolver.TIER_MODELS); the API-key check confirms the key may use them. Kept
# here so the free check needs nothing from a plan.
MODELS: List[str] = ["claude-sonnet-5-5"]


@dataclass(frozen=True)
class ProviderState:
    """Whether the provider is connected, and if not, what is wrong (for the owner's message and the dashboard)."""

    connected: bool
    provider: str            # "subscription" (claude-code) · "api" · "test"
    code: str                # a checks code: cc.ok / cc.login / cc.limit / claude.ok / claude.auth / claude.missing …
    detail: str = ""

    @property
    def needs(self) -> str:
        """What the owner must do: "" when connected, else 'login' (sign in again / expired), 'limit' (usage ran out),
        'key' (no or wrong API key), 'off' (installed but not reachable)."""
        if self.connected:
            return ""
        if self.code in ("cc.login", "claude.auth"):
            return "login"
        if self.code == "cc.limit":
            return "limit"
        if self.code in ("claude.missing", "claude.models", "claude.forbidden"):
            return "key"
        return "off"


def config_state(org: Dict[str, Any], env: Dict[str, str]) -> ProviderState:
    """The same free check from a company's settings alone (the web pages: no engine there): the provider chosen
    (LLM_PROVIDER in .env, else company.yaml), its subscription login or its API key."""
    from agentco.runtime.llm import provider_of
    from agentco.runtime.llm import TOKEN_ENV
    if provider_of(org, env) == "claude-code":
        chk = checks.claude_code_login(env.get("CLAUDE_CODE_BIN"), env.get(TOKEN_ENV) or None)
        return ProviderState(chk.ok, "subscription", chk.code, chk.detail)
    key = env.get((org.get("llm") or {}).get("api_key_env") or "ANTHROPIC_API_KEY") or ""
    chk = checks.claude_key(key, MODELS)
    return ProviderState(chk.ok, "api", chk.code, chk.detail)


# ---------------------------------------------------------------- the usage limit
# Signed in is not the same as able to answer: the subscription has a usage limit (and an API key's account can run
# out of credit). A free check cannot see it, so the engine records it when a model call is refused for it: the
# `llm_down` switch on, flipped by LIMIT ("limit" or "limit:<when it resets>"), the owner told; the scheduler clears it
# with one tiny model call once the reset time has passed (scheduler.provider_watch).
LIMIT = "limit"
PROBE_MODEL = "claude-haiku-5-5"


def limit_of(exc: BaseException) -> Optional[str]:
    """The provider's own words when this error is a usage limit (or an account out of credit), else None."""
    text = str(exc)
    low = text.lower()
    if getattr(exc, "code", "") == "cc.limit" or "credit balance is too low" in low or "usage limit" in low:
        return text
    return None


def limit_resets(text: str) -> str:
    """When the limit resets, as the provider said it: an ISO time (UTC) from Claude Code's `…|<unix seconds>`, else
    its words after "resets" ("3pm (Asia/Tashkent)"), else ""."""
    m = re.search(r"\|(\d{10})\b", text)
    if m:
        return datetime.fromtimestamp(int(m.group(1)), timezone.utc).isoformat(timespec="minutes")
    m = re.search(r"\breset(?:s|ting)?\s+(?:at\s+|on\s+)?([^\n|]{1,60}?)\s*(?:[.!]\s|[.!]?$)", text, re.I)
    return m.group(1).strip() if m else ""


def limited(row: Optional[Dict[str, Any]]) -> Optional[str]:
    """For the `llm_down` switch's row: None when it is not down for a usage limit, else when it resets ("" unknown)."""
    if not row or not row.get("active"):
        return None
    by = str(row.get("changed_by") or "")
    if by != LIMIT and not by.startswith(LIMIT + ":"):
        return None
    return by[len(LIMIT) + 1:]


def reset_time(resets: str) -> Optional[datetime]:
    """The reset as a time, when the provider gave one (an ISO time); None for words or nothing."""
    try:
        when = datetime.fromisoformat(resets)
    except (TypeError, ValueError):
        return None
    return when if when.tzinfo else when.replace(tzinfo=timezone.utc)


def say_resets(resets: str, tz: Optional[str]) -> str:
    """The reset for a person: the company's clock for a time, the provider's words otherwise."""
    when = reset_time(resets)
    if when is None:
        return resets
    from agentco.runtime.clock import local
    return local(when, tz).strftime("%d.%m %H:%M")


def record_limit(engine: Any, text: str) -> bool:
    """A model call was refused for the usage limit: the switch on (unless already down), the owner told at once and
    at most once per 12-hour window (the same reminder the scheduler sends). True when it newly went down."""
    from agentco.apps.operations.models import Switch
    from agentco.runtime.clock import company_now
    from agentco.setup_text import MESSAGES
    store = engine.store
    resets = limit_resets(text)
    with store.using():
        row = store.manager(Switch).state("llm_down")
        if row and row.get("active"):
            return False
        store.manager(Switch).flip("llm_down", True, (f"{LIMIT}:{resets}" if resets else LIMIT)[:200])
    store.audit("provider", "llm_limit", {"resets": resets})
    tz = ((getattr(engine, "org", None) or {}).get("company") or {}).get("timezone")
    now = company_now(tz)
    lang = engine.lang if getattr(engine, "lang", None) in ("uz", "ru", "en") else "en"
    if store.claim_schedule("llm:down:reminder", f"{now.date().isoformat()}{'A' if now.hour < 12 else 'B'}"):
        try:
            engine.notifier("owner", limit_message(lang, resets, tz))
        except Exception:  # noqa: BLE001 — the person's question fails anyway; the page still shows it
            pass
    return True


def limit_message(lang: str, resets: str, tz: Optional[str]) -> str:
    from agentco.setup_text import MESSAGES
    when = say_resets(resets, tz)
    words = MESSAGES["llm_limit_at" if when else "llm_limit"]
    return (words.get(lang) or words["en"]).format(t=when)


# ---------------------------------------------------------------- refused sign-in
# A setup token says "signed in" to the free check whatever Claude thinks of it: a revoked or expired one shows only
# when a model call is refused (401). The engine records it like the limit (`llm_down` flipped by REJECTED); the
# scheduler then knows it is back only by one tiny call (probe), never by the free check alone.
REJECTED = "rejected"


def rejected(row: Optional[Dict[str, Any]]) -> bool:
    return bool(row and row.get("active") and str(row.get("changed_by") or "") == REJECTED)


def record_rejected(engine: Any) -> bool:
    """A model call was refused for its sign-in (a revoked token, a login gone): the switch on unless already down, the
    owner told at most once per 12-hour window. True when it newly went down."""
    from agentco.apps.operations.models import Switch
    from agentco.runtime.clock import company_now
    from agentco.setup_text import MESSAGES
    store = engine.store
    with store.using():
        row = store.manager(Switch).state("llm_down")
        if row and row.get("active"):
            return False
        store.manager(Switch).flip("llm_down", True, REJECTED)
    store.audit("provider", "llm_rejected", {})
    tz = ((getattr(engine, "org", None) or {}).get("company") or {}).get("timezone")
    now = company_now(tz)
    lang = engine.lang if getattr(engine, "lang", None) in ("uz", "ru", "en") else "en"
    if store.claim_schedule("llm:down:reminder", f"{now.date().isoformat()}{'A' if now.hour < 12 else 'B'}"):
        try:
            engine.notifier("owner", MESSAGES["llm_down"][lang])
        except Exception:  # noqa: BLE001 — the person's question fails anyway; the page still shows it
            pass
    return True


def probe(engine: Any) -> ProviderState:
    """One tiny model call on the cheapest model: the only way to know a refused sign-in works again."""
    from agentco.runtime.llm import cost_usd
    try:
        reply = engine.llm.complete(PROBE_MODEL, "T1", [{"type": "text", "text": "Reply with the word ok."}],
                                    [{"role": "user", "content": "ok"}], [])
    except Exception as exc:  # noqa: BLE001 — still refused, or something else: down either way
        return ProviderState(False, "subscription", str(getattr(exc, "code", "") or "cc.login"), str(exc)[:120])
    cost = reply.cost if reply.cost is not None else cost_usd(PROBE_MODEL, reply.usage)
    engine.store.record_usage("provider", PROBE_MODEL, reply.usage, cost)
    return ProviderState(True, "subscription", "cc.ok")


def state(engine: Any) -> ProviderState:
    """Probe the provider the company actually runs on (engine.llm). Free; never a model call. Any unexpected error is
    reported as connected=False so the owner is told rather than left in the dark — except the test LLM, always up."""
    from agentco.runtime.llm import AnthropicLLM, ClaudeCodeLLM, NotConnectedLLM
    llm = getattr(engine, "llm", None)
    backend = getattr(llm, "backend", None)
    if callable(backend):                                    # LiveLLM: the backend in force (rebuilt when .env changed)
        llm = backend()
    if isinstance(llm, NotConnectedLLM):
        return ProviderState(False, "api", llm.code, llm.detail)
    try:
        if isinstance(llm, ClaudeCodeLLM):
            chk = checks.claude_code_login(getattr(llm, "binary", None), getattr(llm, "token", None))
            return ProviderState(chk.ok, "subscription", chk.code, chk.detail)
        if isinstance(llm, AnthropicLLM):
            key = getattr(llm, "api_key", None) or os.environ.get("ANTHROPIC_API_KEY") or ""
            chk = checks.claude_key(key, MODELS)
            return ProviderState(chk.ok, "api", chk.code, chk.detail)
    except Exception as exc:  # noqa: BLE001 — a broken probe must not crash the scheduler or the page; report as down
        return ProviderState(False, "subscription" if isinstance(llm, ClaudeCodeLLM) else "api", "off", str(exc)[:120])
    return ProviderState(True, "test", "cc.ok")             # ScriptedLLM and anything else: tests, always up
