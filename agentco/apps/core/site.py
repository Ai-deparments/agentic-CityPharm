"""The company the web pages show, and what the pages keep while their server runs (agentco/config/server.py serves it).

One per server process (`current()`): the company's folder (the one set up here, which the setup page may have just
installed), its parts made when first needed — the monitor, the Data, Departments, Bot users and Staff pages, the
spreadsheets — its web sign-in (its database), the setup page's wizard, the test board's questions, the live-events
watcher, and the one-time key the terminal printed (it opens the pages only until the company has a web account).
Django's views read it; Django's own queries go to its database (agentco/config/databases.SiteRouter).
"""

from __future__ import annotations

import json
import secrets
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from agentco import service
from agentco.setup_text import MESSAGES, TEXT, text

LIMITS = {"task": 600, "text": 2000, "result": 800}
LIVE_PAGES = 24            # live pages (server-sent events) open at once: each holds a thread of the server's pool
_current: Optional["Site"] = None


def current() -> Optional["Site"]:
    """The site this process serves, or None (the runtime, a command, a test of something else)."""
    return _current


def install(site: "Site") -> None:
    global _current
    _current = site


def uninstall(site: "Site") -> None:
    global _current
    if _current is site:
        _current = None


def _trim(payload: Dict[str, Any]) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    for k, v in payload.items():
        if k in ("org", "tools"):
            continue
        if k == "input":
            v = json.dumps(v, ensure_ascii=False, default=str)[:600]
        elif isinstance(v, str) and k in LIMITS:
            v = v[: LIMITS[k]]
        elif not isinstance(v, (str, int, float, bool, type(None), dict, list)):
            v = str(v)
        out[k] = v
    return out


class Run:
    """One question asked on the test board and everything that happened while it was answered (kept for late viewers
    and replays)."""

    def __init__(self, agent: Optional[str], question: str):
        self.id = uuid.uuid4().hex[:12]
        self.agent, self.question = agent, question
        self.t0 = time.time()
        self.events: List[Dict[str, Any]] = []
        self.done = False
        self.cond = threading.Condition()

    def push(self, kind: str, **payload: Any) -> None:
        event = {"kind": kind, "t": round(time.time() - self.t0, 2), **_trim(payload)}
        with self.cond:
            self.events.append(event)
            if kind in ("done", "error"):
                self.done = True
            self.cond.notify_all()


def friendly(exc: Exception, lang: str) -> str:
    """An error while a test question was answered, as a sentence with its fix."""
    from agentco.checks import claude_error
    from agentco.runtime.engine import BudgetExceeded
    if isinstance(exc, service.ServiceError):
        if exc.code == "no_key":
            return text("run.no_key", lang)
        if exc.code.startswith("cc."):
            return text(exc.code, lang, detail="") + (f" — {text(exc.code + '.fix', lang)}" if exc.code + ".fix" in TEXT else "")
        return str(exc)
    if isinstance(exc, BudgetExceeded):
        return MESSAGES["budget"]["uz" if lang == "uz" else "en"]
    res = claude_error(exc)
    message = text(res.code, lang, detail=res.detail)
    return message + (f" — {text(res.code + '.fix', lang)}" if res.code + ".fix" in TEXT else "")


class Site:
    def __init__(self, company_dir: Optional[Path], token: Optional[str] = None, ask: Optional[Callable[..., Any]] = None,
                 setup: Any = None, monitor: Any = None, auth: Any = None, data: Any = None):
        from agentco.apps.pages.services.monitor import Watcher
        from agentco.apps.pages.services.setup import Setup
        self.setup = setup or Setup(company_dir)
        self.token = token or secrets.token_urlsafe(18)        # the one-time key: only until the first web account
        self.ask = ask or service.ask_company
        self.runs: Dict[str, Run] = {}
        self.current: Optional[Run] = None
        self.lock = threading.Lock()
        self.stopping = threading.Event()                       # the server stops: its live pages end their streams
        self.live_pages = threading.BoundedSemaphore(LIVE_PAGES)
        self._monitor = monitor
        self._data = data
        self._sheets: Any = None
        self._org: Any = None
        self.watcher = Watcher(lambda: self.monitor)
        self._auth, self._auth_fixed = auth, auth is not None
        self._auth_dir: Optional[Path] = None
        self._auth_retry = 0.0
        self._public_seen: Any = None
        self._public_host = ""

    # ---------------------------------------------------------------- the company and its parts
    @property
    def company_dir(self) -> Path:
        """The company the page shows: the one set up here, which the setup page may have just installed."""
        folder = self.setup.current()
        if folder is None:
            raise service.ServiceError("no company set up here yet", "no_company")
        return folder

    @property
    def monitor(self) -> Any:
        """The monitor of the company the page shows (a new one when the setup page installed another)."""
        from agentco.apps.pages.services.monitor import Monitor
        folder = Path(self.company_dir).resolve()
        with self.lock:
            if self._monitor is None or Path(self._monitor.company_dir).resolve() != folder:
                if self._monitor is not None:
                    self._monitor.close()
                self._monitor = Monitor(folder)
            return self._monitor

    @property
    def data(self) -> Any:
        """Connections and documents of the company the page shows (apps/pages/services/data.py)."""
        from agentco.apps.pages.services.data import Data
        folder = Path(self.company_dir).resolve()
        with self.lock:
            if self._data is None or Path(self._data.company_dir).resolve() != folder:
                self._data = Data(folder)
            return self._data

    @property
    def org_page(self) -> Any:
        """Which departments and agents the company runs, switched on and off (apps/pages/services/org.py)."""
        from agentco.apps.pages.services.org import Org
        folder = Path(self.company_dir).resolve()
        data = self.data
        with self.lock:
            if self._org is None or Path(self._org.company_dir).resolve() != folder:
                self._org = Org(folder, data.marketplace, restart=data.restart)
            return self._org

    @property
    def bots(self) -> Any:
        """The company's Telegram bots on Data → Connections (apps/pages/services/bots.py): added, listed, removed."""
        from agentco.apps.pages.services.bots import Bots
        data = self.data
        return Bots(data.company_dir, restart=data.restart)

    @property
    def bot_users(self) -> Any:
        """Who has written to the company's bots, and who may use them (apps/pages/services/people.py)."""
        from agentco.apps.pages.services.people import BotUsers
        folder = Path(self.company_dir).resolve()
        data = self.data

        def store() -> Any:
            auth = self.auth
            if auth is None:
                raise service.ServiceError("no database", "db.connect")
            return auth.store
        return BotUsers(folder, store, data.marketplace, restart=data.restart)

    @property
    def roles(self) -> Any:
        """The roles people hold: whom they may ask, approvals, features (apps/pages/services/roles.py)."""
        from agentco.apps.pages.services.roles import Roles
        folder = Path(self.company_dir).resolve()
        data = self.data

        def store() -> Any:
            auth = self.auth
            if auth is None:
                raise service.ServiceError("no database", "db.connect")
            return auth.store
        return Roles(folder, store, data.marketplace)

    @property
    def groups(self) -> Any:
        """The Telegram groups the company's bots are in, and the department each works with
        (apps/pages/services/groups.py)."""
        from agentco.apps.pages.services.groups import Groups
        folder = Path(self.company_dir).resolve()
        return Groups(folder, self.data.marketplace)

    @property
    def business(self) -> Any:
        """The owner's business page (apps/pages/services/business.py): the monitor's plan and read-only store, and
        the web accounts' store for each account's layout."""
        from agentco.apps.pages.services.business import Business

        def store() -> Any:
            auth = self.auth
            if auth is None:
                raise service.ServiceError("no database", "db.connect")
            return auth.store
        return Business(self.monitor, store, company_dir=Path(self.company_dir).resolve())

    @property
    def marketing(self) -> Any:
        """The Marketing pages (apps/pages/services/marketing.py): each brand's Instagram kept by the runtime, on the
        monitor's read-only store."""
        from agentco.apps.pages.services.marketing import Marketing
        return Marketing(self.monitor)

    @property
    def brands(self) -> Any:
        """Marketing → Connections → Brands (apps/pages/services/brands.py): each brand's Instagram, page and ad account
        ids, tokens and competitors, in the company's .env."""
        from agentco.apps.pages.services.brands import Brands
        data = self.data
        return Brands(data.company_dir, restart=data.restart)

    @property
    def seller(self) -> Any:
        """The seller desk's pages, Marketing → Messages (apps/pages/services/seller.py): read on the monitor's store,
        changed on the one that writes."""
        from agentco.apps.pages.services.seller import Seller

        def store() -> Any:
            auth = self.auth
            if auth is None:
                raise service.ServiceError("no database", "db.connect")
            return auth.store
        return Seller(self.monitor, store)

    @property
    def staff(self) -> Any:
        """The company's own staff list and its branches (apps/pages/services/staff.py)."""
        from agentco.apps.pages.services.staff import Staff
        folder = Path(self.company_dir).resolve()
        data = self.data

        def store() -> Any:
            auth = self.auth
            if auth is None:
                raise service.ServiceError("no database", "db.connect")
            return auth.store
        return Staff(folder, store, data.marketplace)

    @property
    def sheets(self) -> Any:
        """The spreadsheets that answer the agents' questions (apps/pages/services/sheets.py)."""
        from agentco.apps.pages.services.sheets import Sheets
        folder = Path(self.company_dir).resolve()
        data = self.data
        with self.lock:
            if self._sheets is None or Path(self._sheets.company_dir).resolve() != folder:
                self._sheets = Sheets(folder, data.marketplace, run=data.run, restart=data.restart)
            return self._sheets

    # ---------------------------------------------------------------- signing in
    @property
    def auth(self) -> Any:
        """The web sign-in of the company here (its accounts live in its database), or None while it has no database
        yet: a fresh server, where the one-time key opens the setup page."""
        from agentco.apps.accounts.services import auth_for
        if self._auth_fixed:
            return self._auth
        folder = self.setup.current()
        if folder is None:
            return None
        folder = folder.resolve()
        with self.lock:
            if self._auth is not None and self._auth_dir == folder:
                return self._auth
            if time.monotonic() < self._auth_retry:
                return None
            if self._auth is not None:
                self._auth.close()
                self._auth = None
            auth = auth_for(folder)
            if auth is None:
                self._auth_retry = time.monotonic() + 5            # no database yet, or not reachable: ask again soon
                return None
            self._auth, self._auth_dir = auth, folder
            return auth

    def database(self) -> Optional[str]:
        """The Django connection alias of the company's database, or None while there is none."""
        auth = self.auth
        return auth.store.alias if auth is not None else None

    def accounts_exist(self) -> bool:
        auth = self.auth
        try:
            return auth is not None and auth.has_accounts()
        except Exception:  # noqa: BLE001 — the database away: nobody can sign in, the key still opens the pages
            return False

    def public_host(self) -> str:
        """The web pages' own address on the internet (company.yaml `web: public_url`, served through Caddy on this
        computer), or "" when they are reached through an SSH tunnel only. Read again when company.yaml changes."""
        folder = self.setup.current() if self.setup is not None else None
        if folder is None:
            return ""
        f = Path(folder) / "company.yaml"
        try:
            stamp = (str(f), f.stat().st_mtime_ns)
        except OSError:
            return ""
        if self._public_seen != stamp:
            from agentco.public import urlhost
            url = service.web_settings(Path(folder))["public_url"]
            self._public_seen, self._public_host = stamp, (urlhost(url) if url else "")
        return self._public_host

    def company_name(self) -> str:
        try:
            return json.loads(service.ensure_build(self.company_dir).read_text(encoding="utf-8"))["company"]["name"]
        except Exception:  # noqa: BLE001 — no company yet: the page shows the platform's name
            return ""

    # ---------------------------------------------------------------- what the pages show
    def org_summary(self) -> Dict[str, Any]:
        org = json.loads(service.ensure_build(self.company_dir).read_text(encoding="utf-8"))
        agents = {aid: {"name": a["name"], "persona": a.get("persona"), "role": a.get("role", ""), "tier": a["tier"],
                        "model": a.get("model"), "department": a["department"], "reports_to": a.get("reports_to"),
                        "kind": a.get("kind"), "tools": [t for t in a["tools"] if not t.startswith("builtin:")]}
                  for aid, a in org["agents"].items()}
        from agentco.catalog import DEFAULT_MARKETPLACE, load_catalog
        order = {d.id: d.number for d in load_catalog(DEFAULT_MARKETPLACE, company_dir=self.company_dir).departments.values()}
        departments = [{"id": d, "name": v["name"], "color": v["color"], "agents": v["agents"]}
                       for d, v in sorted(org["departments"].items(), key=lambda kv: (order.get(kv[0], 99), kv[0]))]
        entry = "leadership.coo" if "leadership.coo" in agents else next(iter(agents))
        return {"company": org["company"]["name"], "language": org.get("language", "uz"), "lang": service.ui_lang(),
                "provider": org["llm"].get("provider", "anthropic"), "departments": departments, "agents": agents, "entry": entry}

    def status(self) -> Dict[str, Any]:
        st = service.status(self.company_dir)
        return {k: st[k] for k in ("name", "running", "spent", "budget", "provider", "approvals")}

    # ---------------------------------------------------------------- the test board
    def start_run(self, agent: Optional[str], question: str) -> Optional[Run]:
        with self.lock:
            if self.current is not None and not self.current.done:
                return None                                  # one question at a time: a clear picture, no double spend
            run = Run(agent, question)
            self.runs[run.id] = run
            self.current = run
        threading.Thread(target=self._work, args=(run,), daemon=True).start()
        return run

    def _work(self, run: Run) -> None:
        try:
            answer, cost, agent = self.ask(self.company_dir, run.question, run.agent, context="Live view", progress=run.push)
            run.push("done", answer=answer, cost=cost, agent=agent)
        except Exception as exc:  # noqa: BLE001 — shown in the page as a sentence with the fix
            run.push("error", message=friendly(exc, service.ui_lang()))

    def close(self) -> None:
        self.stopping.set()
        if getattr(self, "_monitor", None) is not None:
            self._monitor.close()
        if getattr(self, "_auth", None) is not None and not self._auth_fixed:
            self._auth.close()
