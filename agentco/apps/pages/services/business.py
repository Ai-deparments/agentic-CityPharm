"""The owner's business page (docs/business-home.md): the kept readings of the company's systems (the `pulse` app,
collected by the runtime: agentco/pulse/collect.py) assembled for the page (agentco/pulse/view.py). It reads only the
company's database, on the monitor's read-only store — never an outside system, never the model. The one write is an
account's own layout, through the web accounts' store."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any, Callable, Dict, List, Optional

from agentco.pulse.collect import active_blocks, aware
from agentco.pulse.view import assemble, cards
from agentco.runtime import clock

NEAR = timedelta(minutes=10)            # "the same time a week ago": a reading within this of that moment
MAX_LAYOUT = 40


class BusinessError(ValueError):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


class Business:
    def __init__(self, monitor: Any, writable: Callable[[], Any], company_dir: Optional[Any] = None):
        self.monitor = monitor          # the company's plan (org) and its read-only store
        self.writable = writable        # the web accounts' store: an account's layout; the `llm_down` switch
        self.company_dir = company_dir  # its .env: the provider chosen and its key (services/connect.py)

    # ---------------------------------------------------------------- reading
    def _context(self):
        org = self.monitor.org()
        now = aware(clock.company_now((org.get("company") or {}).get("timezone") or None))
        currency = str((org.get("company") or {}).get("currency") or "UZS")
        return org, active_blocks(org), currency, now

    def _readings(self, store: Any):
        from agentco.apps.pulse.models import PulseLayout, PulseReading
        return store.manager(PulseReading), store.manager(PulseLayout)

    def provider(self) -> Dict[str, Any]:
        """Whether the agents' model provider is connected, for the business page's indicator (the "heart"). Read from
        the `llm_down` switch the scheduler keeps (agentco/provider.py, scheduler.provider_watch); the web process
        never probes the provider itself. {"connected", "provider": "subscription"|"api", "since": when it went down}."""
        from agentco.apps.operations.models import Switch
        from agentco.apps.pages.services import connect
        from agentco.runtime.llm import provider_of
        from agentco.runtime.llm import TOKEN_ENV
        org = self.monitor.org()
        env = connect.company_env(self.company_dir)
        kind = "subscription" if provider_of(org, env) == "claude-code" else "api"
        via = "api" if kind == "api" else "token" if env.get(TOKEN_ENV) else "login"
        store = self.monitor.store
        with store.using():
            row = store.manager(Switch).state("llm_down")
        down = bool(row and row.get("active"))
        out = {"connected": not down, "provider": kind, "via": via,
               "since": (row["changed_at"] if down and row else None)}
        from agentco import provider
        resets = provider.limited(row)
        if resets is not None:                             # signed in, but the usage limit is reached
            when = provider.reset_time(resets)
            out.update(needs="limit", code="cc.limit", resets=when.isoformat() if when else None,
                       resets_text=None if when else (resets or None))
        return out

    # ---------------------------------------------------------------- connecting it (settings.manage)
    def _company(self) -> str:
        return str(self.company_dir or "")

    def check_provider(self, by: str, fresh: bool = False) -> Dict[str, Any]:
        """A free check now (the subscription's login or the API key) and the `llm_down` switch set to match, so the
        page shows the truth at once; the scheduler still tells the owner about a fall on its next look."""
        from agentco import provider
        from agentco.apps.operations.models import Switch
        from agentco.apps.pages.services import connect
        st = provider.config_state(self.monitor.org(), connect.company_env(self.company_dir))
        store = self.writable()
        with store.using():
            row = store.manager(Switch).state("llm_down")
            if st.connected and not fresh and (provider.limited(row) is not None or provider.rejected(row)):
                return self.provider()                     # signed in says nothing about the limit or a refused token:
                                                           # the scheduler's tiny call does
            store.manager(Switch).flip("llm_down", not st.connected, by)
        return {**self.provider(), "code": st.code, "needs": st.needs}

    def login_start(self) -> Dict[str, Any]:
        from agentco.apps.pages.services import connect
        return {"url": connect.start_login(self._company(), connect.company_env(self.company_dir))}

    def login_code(self, code: str, by: str) -> Dict[str, Any]:
        """The code from the sign-in page: Claude Code finishes signing in; on success the company runs on the
        subscription from its next question (LLM_PROVIDER)."""
        from agentco import checks
        from agentco.apps.pages.services import connect
        connect.finish_login(self._company(), code)
        chk = checks.claude_code_login(connect.company_env(self.company_dir).get("CLAUDE_CODE_BIN"))
        if not chk.ok:                                     # a wrong or expired code: nothing is switched
            raise connect.ConnectError("provider.login_failed" if chk.code == "cc.login" else chk.code, chk.detail)
        from agentco.runtime.llm import TOKEN_ENV
        connect.save(self.company_dir, {"LLM_PROVIDER": "claude-code", TOKEN_ENV: ""})   # a token would win over it
        return self.check_provider(by, fresh=True)          # signed in anew (perhaps another account): a limit is gone

    def login_cancel(self) -> None:
        from agentco.apps.pages.services import connect
        connect.cancel_login(self._company())

    def save_key(self, key: str, by: str) -> Dict[str, Any]:
        """An API key: checked first (free), saved only when Anthropic accepts it; the company runs on it from its
        next question (LLM_PROVIDER)."""
        from agentco import checks, provider
        from agentco.apps.pages.services import connect
        key = connect.check_key(key)
        chk = checks.claude_key(key, provider.MODELS)
        if not chk.ok:
            raise connect.ConnectError(chk.code, chk.detail)
        connect.save(self.company_dir, {connect.key_name(self.monitor.org()): key, "LLM_PROVIDER": "anthropic"})
        return self.check_provider(by, fresh=True)          # a key of its own: the subscription's limit no longer applies

    def save_token(self, token: str, by: str) -> Dict[str, Any]:
        """A setup token (`claude setup-token` on any computer signed in to the company's Claude subscription): checked
        by one tiny call, saved only when Claude accepts it; the company's `claude` runs with it from its next question."""
        from agentco import checks
        from agentco.apps.pages.services import connect
        from agentco.runtime.llm import TOKEN_ENV
        token = connect.check_token(token)
        chk = checks.claude_token(token, connect.company_env(self.company_dir).get("CLAUDE_CODE_BIN"))
        if not chk.ok:
            raise connect.ConnectError(chk.code, chk.detail)
        connect.save(self.company_dir, {TOKEN_ENV: token, "LLM_PROVIDER": "claude-code"})
        return self.check_provider(by, fresh=True)

    def disconnect(self, by: str) -> Dict[str, Any]:
        """Claude cut off, to connect another account: the API key emptied, or for the subscription its token emptied
        and this server's sign-in ended (`claude auth logout`). Emptied, not removed: the runtime read the .env when it
        started, and an empty value is what tells it the key is gone. The agents stop until something is connected."""
        from agentco.apps.operations.models import Switch
        from agentco.apps.pages.services import connect
        from agentco.runtime.llm import TOKEN_ENV, provider_of
        org = self.monitor.org()
        env = connect.company_env(self.company_dir)
        if provider_of(org, env) == "claude-code":
            connect.save(self.company_dir, {TOKEN_ENV: ""})
            connect.logout(env)
        else:
            connect.save(self.company_dir, {connect.key_name(org): ""})
        store = self.writable()
        with store.using():
            store.manager(Switch).flip("llm_down", True, by)
        return self.provider()

    def overview(self, user_id: Optional[int], lang: str) -> Dict[str, Any]:
        org, blocks, currency, now = self._context()
        store = self.monitor.store
        yesterday = now.date() - timedelta(days=1)
        with store.using():
            readings, layouts = self._readings(store)
            latest = readings.latest([b.id for _, b in blocks])
            layout = layouts.of(user_id) if user_id is not None else None
            return assemble(blocks, latest, lambda b, at: readings.nearest(b, at, NEAR),
                            lambda b: next(iter(readings.closes(b, yesterday)), None), layout, currency, now, lang)

    def block(self, block_id: str, lang: str) -> Dict[str, Any]:
        org, blocks, currency, now = self._context()
        found = [(cap, b) for cap, b in blocks if b.id == block_id]
        if not found:
            raise BusinessError("no such block", 404)
        cap, block = found[0]
        store = self.monitor.store
        start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        with store.using():
            readings, _ = self._readings(store)
            latest = readings.latest([block_id])
            card = cards(found, latest, lambda b, at: readings.nearest(b, at, NEAR),
                         lambda b: next(iter(readings.closes(b, now.date() - timedelta(days=1))), None),
                         currency, now, lang).get(block_id)
            if card is None:
                raise BusinessError("nothing collected yet", 404)
            row = latest[block_id]
            breakdown = (row.get("last_good") or {}).get("breakdown") if row.get("error") else row.get("breakdown")
            main = card["currency"]
            today = [{"at": r["at"].isoformat(), "value": _main(r["value"], main)} for r in readings.day(block_id, start, now + timedelta(seconds=1))]
            days = [{"date": r["close_of"].isoformat(), "value": _main(r["value"], main)}
                    for r in readings.closes(block_id, now.date() - timedelta(days=30))]
        conn = (org.get("connectors") or {}).get(cap) or {}
        source = "platform" if cap == "platform" else str(conn.get("name") or conn.get("connector") or cap)
        return {"card": card, "breakdown": breakdown or [], "today": [p for p in today if p["value"] is not None],
                "days": [d for d in days if d["value"] is not None], "source": source, "at": card["at"]}

    def newest(self) -> Optional[str]:
        """When the newest reading of this company's blocks was taken: the page's stream says "pulse" when it moves."""
        org, blocks, currency, now = self._context()
        store = self.monitor.store
        with store.using():
            readings, _ = self._readings(store)
            stamps = [r["at"] for r in readings.latest([b.id for _, b in blocks]).values()]
        return max(stamps).isoformat() if stamps else None

    # ---------------------------------------------------------------- the account's own layout
    def save_layout(self, user_id: int, body: Any, lang: str) -> Dict[str, Any]:
        entries = body.get("blocks") if isinstance(body, dict) else None
        if not isinstance(entries, list) or len(entries) > MAX_LAYOUT:
            raise BusinessError("blocks: a list of at most 40 {id, hidden}")
        offered = {a["id"] for a in self.overview(user_id, lang)["available"]}
        clean: List[Dict[str, Any]] = []
        for e in entries:
            if not isinstance(e, dict) or e.get("id") not in offered or not isinstance(e.get("hidden", False), bool):
                raise BusinessError("a block that is not on this page")
            if e["id"] not in {c["id"] for c in clean}:
                clean.append({"id": e["id"], "hidden": bool(e.get("hidden", False))})
        from agentco.apps.pulse.models import PulseLayout
        store = self.writable()
        with store.using():
            store.manager(PulseLayout).save(user_id, clean)
        return self.overview(user_id, lang)


def _main(value: Any, currency: Optional[str]) -> Optional[float]:
    if isinstance(value, dict):
        return float(value[currency]) if currency in value else None
    return float(value) if value is not None else None
