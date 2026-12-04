"""`agentco setup`: unbox → ./install.sh → answer a few questions → the AI company runs.

Eight steps: system check · about the company · Claude API key · departments · Telegram · connections and documents ·
review and save · test and start. Only what cannot wait is asked: the departments and the outside systems are shown,
and are changed later on the web pages (Departments, Connections, Knowledge). A company that is already set up gets a
menu to change one thing at a time.

Answers (never secrets) are kept in <company>/.setup-progress.json, so an interrupted setup continues where it stopped.
Secrets go straight into <company>/.env (mode 600) once they have been checked. Everything outside the terminal —
Anthropic, Telegram, the service manager — is reached through `Deps`, so the tests run the whole wizard offline.
"""

from __future__ import annotations

import getpass
import json
import os
import shutil
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

import yaml

from . import service
from .catalog import DEFAULT_MARKETPLACE, REPO_ROOT, Catalog, load_catalog
from .checks import Check, claude_code_login, claude_error, claude_key, reachable, telegram_bot, telegram_error_code
from .envfile import read_env, write_env
from .switch import add as manage_add
from .switch import read_company, remove as manage_remove, write_company
from .onboard import anthropic_ask, claude_code_ask, draft_from_description, finalize, slug
from .resolver import TIER_MODELS, resolve, voice_systems
from .runtime.llm import find_claude
from .schema import CompanyConfig, text_of
from .setup_text import MESSAGES, TEXT, capability, text

TOTAL = 8
KEY_ENV = "ANTHROPIC_API_KEY"
BOT_ENV = "TELEGRAM_BOT_TOKEN"
LANG_NAMES = [("uz", "O'zbekcha"), ("ru", "Русский"), ("en", "English")]


# ------------------------------------------------------------------ outside world (replaced in tests)

def _default_suggest(description: str, cat: Catalog, provider: str, api_key: str) -> Dict[str, Any]:
    ask = claude_code_ask() if provider == "claude-code" else anthropic_ask(api_key=api_key)
    return draft_from_description(description, cat, ask)


def _default_smoke(company_dir: Path, lang: str) -> Tuple[str, float]:
    from .progress import Progress
    with Progress(service.ui_lang()) as progress:
        answer, cost, _ = service.ask_company(company_dir, MESSAGES["smoke"].get(lang, MESSAGES["smoke"]["en"]),
                                              context="Setup test", progress=progress.event)
    return answer, cost


def _default_tg(token: str, method: str, **params) -> Any:
    from .runtime.telegram import tg_call
    return tg_call(token, method, **params)


def _default_database(company_id: str) -> str:
    from .database import create
    return create(company_id)


def _default_adopt(folder: Path, url: str) -> Path:
    from .companydata import adopt
    return adopt(folder, url)


def _default_admin_database(company_id: str) -> Tuple[Optional[str], str]:
    from .database import create_as_system_admin
    return create_as_system_admin(company_id)


def _default_seed_owner(folder: Path) -> Optional[Tuple[str, str]]:
    """(user name, one-time password) of the owner's web account seeded now; None when it has accounts already or no
    database yet (agentco/auth.seed_owner)."""
    try:
        from .apps.accounts.services import seed_owner
        made = seed_owner(folder)
    except Exception:  # noqa: BLE001 — the setup is done; the account can be seeded later with agentco users seed
        return None
    return (made[0]["username"], made[1]) if made else None


def _default_publish(folder: Path, fid: str, domain: Optional[str], say: Callable[..., None]) -> Dict[str, Any]:
    from .public import publish
    return publish(folder, fid, domain, say=say)


def _default_publish_web(folder: Path, domain: Optional[str], say: Callable[..., None]) -> Dict[str, Any]:
    from .public import publish_web
    return publish_web(folder, domain, say=say)


@dataclass
class Deps:
    check_claude: Callable[[str, List[str]], Check] = claude_key
    suggest: Callable[[str, Catalog, str, str], Dict[str, Any]] = _default_suggest
    find_claude: Callable[[], Optional[str]] = find_claude
    claude_code_status: Callable[[Optional[str]], Check] = claude_code_login
    tg: Callable[..., Any] = _default_tg
    reachable: Callable[[str], bool] = reachable
    smoke_test: Callable[[Path, str], Tuple[str, float]] = _default_smoke
    start: Callable[..., Dict[str, Any]] = service.start
    install_service: Callable[..., Dict[str, Any]] = service.install_service
    owner_wait_seconds: float = 180.0
    platform: str = sys.platform
    pg_ready: Callable[[], bool] = lambda: reachable("127.0.0.1", 5432)
    database: Callable[[Path, str], str] = lambda folder, company_id: _default_database(company_id)
    admin_database: Callable[[str], Tuple[Optional[str], str]] = _default_admin_database   # Linux: as the `postgres` user
    service_as_admin: Callable[[Path], bool] = service.install_service_as_admin           # Linux: auto-start through sudo
    publish: Callable[..., Dict[str, Any]] = _default_publish                             # an API on the internet (public.py)
    publish_web: Callable[..., Dict[str, Any]] = _default_publish_web                     # the web pages on the internet
    seed_owner: Callable[[Path], Optional[Tuple[str, str]]] = _default_seed_owner         # the owner's web account (auth)
    tunnel_up: Callable[[], bool] = lambda: Path("/sys/class/net/agentco").exists()       # scripts/app-tunnel.sh's
    adopt: Callable[[Path, str], Path] = lambda folder, url: _default_adopt(folder, url)  # two servers (companydata)


# ------------------------------------------------------------------ the terminal

class Console:
    web = False                                    # the setup page's console (apps/pages/services/setup.py) says True

    def __init__(self, lang: str = "en", inp: Callable[[str], str] = input, secret: Callable[[str], str] = getpass.getpass,
                 out: Callable[[str], None] = print, color: Optional[bool] = None):
        self.lang, self._in, self._secret, self._out = lang, inp, secret, out
        self.color = sys.stdout.isatty() and os.environ.get("TERM") != "dumb" and not os.environ.get("NO_COLOR") if color is None else color

    def t(self, key: str, **kw) -> str:
        return text(key, self.lang, **kw)

    def _c(self, code: str, s: str) -> str:
        return f"\033[{code}m{s}\033[0m" if self.color else s

    def line(self, s: str = "") -> None:
        self._out(s)

    def say(self, key: str, **kw) -> None:
        self._out(self.t(key, **kw))

    def good(self, s: str) -> None:
        self._out(f"  {self._c('32', '✓')} {s}")

    def warn(self, s: str) -> None:
        self._out(f"  {self._c('33', '!')} {s}")

    def bad(self, s: str) -> None:
        self._out(f"  {self._c('31', '✗')} {s}")

    def hint(self, s: str) -> None:
        self._out(f"    {self._c('2', s)}")

    def title(self) -> None:
        self._out(self._c("1", self.t("title")))
        self._out("")

    def step(self, n: Optional[int], key: str) -> None:
        self._out("")
        self._out(self._c("1;36", self.t("step", n=n, total=TOTAL, name=self.t(key)) if n else self.t(key)))
        self._out(self._c("2", "─" * 60))

    def ask(self, key: str, default: str = "", required: bool = False, **kw) -> str:
        label = self.t(key, **kw) + (f" [{default}]" if default else "") + ": "
        while True:
            answer = self._in(label).strip()
            if answer:
                return answer
            if default or not required:
                return default
            self.warn(self.t("required"))

    def yes(self, key: str, default: bool = True, **kw) -> bool:
        answer = self._in(self.t(key, **kw) + self.t("yes_hint" if default else "no_hint") + ": ").strip().lower()
        if not answer:
            return default
        if self.lang == "uz":                      # in Uzbek "y" starts "yo'q" (no)
            return answer in ("ha", "h", "yes", "1", "да")
        return answer in ("y", "yes", "ha", "1", "да")

    def secret(self, key: str, **kw) -> str:
        sys.stdout.flush()                         # getpass writes to the terminal directly; keep the order on screen
        return self._secret(self.t(key, **kw) + ": ").strip()

    def choose(self, key: Optional[str], options: List[str], default: int = 1, zero: Optional[str] = None, **kw) -> int:
        if key:
            self._out(self.t(key, **kw))
        for i, opt in enumerate(options, 1):
            self._out(f"  {i}) {opt}")
        if zero:
            self._out(f"  0) {zero}")
        lo = 0 if zero else 1
        while True:
            answer = self._in(f"{self.t('pick')} [{default}]: ").strip() or str(default)
            if answer.isdigit() and lo <= int(answer) <= len(options):
                return int(answer)

    def qr(self, url: str, key: str) -> None:
        """A link to open on a phone (the bot, for the owner): the terminal has already printed it; the setup page
        shows it as a QR code to scan."""

    def dept_list(self, rows: List[Dict[str, Any]], total: str, edit: bool = True) -> None:
        """The departments ({n, id, on, name, tail}): numbered when `org.edit` changes them with +N / -N next (the
        menu), only shown in the setup (the web pages change them)."""
        self.say("org.list")
        for r in rows:
            number = "[{:>2}] ".format(r["n"]) if edit else ""
            self.line(f"  {number}{'✓' if r['on'] else ' '} {r['name']:<34} {r['tail']}")
        self.good(total)


def check_message(c: Console, res: Check) -> None:
    (c.good if res.ok else c.bad)(c.t(res.code, detail=res.detail))
    if not res.ok and (res.code + ".fix") in TEXT:
        c.hint(c.t(res.code + ".fix"))


def _is_network_error(exc: Exception) -> bool:
    try:
        import httpx
        if isinstance(exc, httpx.HTTPError):
            return True
    except ImportError:
        pass
    return isinstance(exc, OSError)


def _split(value: str) -> List[str]:
    return [x.strip() for x in value.split(",") if x.strip()]


def _short(exc: Exception) -> str:
    return (str(exc).splitlines() or [type(exc).__name__])[0][:160]


# ------------------------------------------------------------------ the wizard

class Wizard:
    def __init__(self, c: Console, deps: Deps, cat: Catalog, folder: Optional[Path] = None):
        self.c, self.deps, self.cat = c, deps, cat
        self.folder: Optional[Path] = folder
        self.s: Dict[str, Any] = {}          # answers (saved to .setup-progress.json, no secrets)
        self.cfg: Dict[str, Any] = {}        # the company.yaml being built
        self.notes: List[str] = []
        self.questions: List[str] = []
        self.key_state = "none"              # none | ok | unchecked | subscription
        self._sub_offered = False

    # -------------------------------------------------------------- progress
    def _progress_file(self) -> Path:
        return self.folder / ".setup-progress.json"

    def save_progress(self) -> None:
        if self.folder:
            self.folder.mkdir(parents=True, exist_ok=True)
            self._progress_file().write_text(json.dumps(self.s, ensure_ascii=False, indent=1), encoding="utf-8")

    def env(self) -> Dict[str, str]:
        return read_env(self.folder / ".env") if self.folder else {}

    # -------------------------------------------------------------- the full first run
    def run_all(self) -> Optional[Path]:
        self.step_check()
        redirect = self.step_company()
        if redirect is not None:
            return redirect
        self.step_key()
        self.step_org()
        self.step_telegram()
        self.step_connect()
        if not self.step_review():
            return None
        self.step_start()
        self.finish()
        return self.folder

    # -------------------------------------------------------------- 1
    def step_check(self) -> None:
        c = self.c
        c.step(1, "s.check")
        v = f"{sys.version_info.major}.{sys.version_info.minor}"
        (c.good(c.t("chk.python", v=v)) if sys.version_info >= (3, 10) else c.warn(c.t("chk.python_old", v=v)))
        for pkg in ("anthropic", "httpx"):
            try:
                __import__(pkg)
            except ImportError:
                c.bad(c.t("chk.pkg_missing", p=pkg))
        for host in ("api.anthropic.com", "api.telegram.org"):
            (c.good(c.t("chk.net_ok", host=host)) if self.deps.reachable(host) else c.warn(c.t("chk.net_fail", host=host)))
        if self.deps.pg_ready():
            c.good(c.t("chk.pg_ok"))
        else:
            c.warn(c.t("chk.pg_missing"))
            c.hint(c.t("chk.pg_mac" if self.deps.platform == "darwin" else "chk.pg_linux"))

    # -------------------------------------------------------------- 2
    def step_company(self) -> Optional[Path]:
        c = self.c
        c.step(2, "s.company")
        name = c.ask("co.name", default=self.s.get("name", ""), required=True)
        if self.folder is None:
            default = Path.home() / "agentco" / f"client-{slug(name)}"
            self.folder = Path(c.ask("co.folder", default=str(default))).expanduser().resolve()
            c.hint(c.t("co.folder_note"))
        if (self.folder / "company.yaml").exists():
            c.warn(c.t("co.exists", path=self.folder))
            return self.folder
        if self._progress_file().exists() and not self.s:
            saved = json.loads(self._progress_file().read_text(encoding="utf-8"))
            if c.yes("resume.ask", name=saved.get("name", name)):
                self.s.update(saved)
        self.s["name"] = name
        c.hint(c.t("co.desc_hint"))
        self.s["description"] = c.ask("co.desc", default=self.s.get("description", ""))     # may come later
        current = self.s.get("language", "uz")
        pick = c.choose("co.lang", [n for _, n in LANG_NAMES], default=[k for k, _ in LANG_NAMES].index(current) + 1)
        self.s["language"] = LANG_NAMES[pick - 1][0]
        self.s["locations"] = _split(c.ask("co.branches", default=", ".join(self.s.get("locations", []))))
        self.s["categories"] = _split(c.ask("co.categories", default=", ".join(self.s.get("categories", []))))
        self.s["timezone"] = c.ask("co.tz", default=self.s.get("timezone", "Asia/Tashkent"))
        self.s["currency"] = c.ask("co.currency", default=self.s.get("currency", "UZS"))
        self.save_progress()
        return None

    def step_company_edit(self) -> None:
        """The same questions as step 2, for a company that is already set up (answers shown as defaults)."""
        c = self.c
        c.step(None, "s.company")
        self.s["name"] = c.ask("co.name", default=self.s.get("name", ""), required=True)
        c.hint(c.t("co.desc_hint"))
        self.s["description"] = c.ask("co.desc", default=self.s.get("description", ""))
        current = self.s.get("language", "uz")
        pick = c.choose("co.lang", [n for _, n in LANG_NAMES], default=[k for k, _ in LANG_NAMES].index(current) + 1)
        self.s["language"] = LANG_NAMES[pick - 1][0]
        self.s["locations"] = _split(c.ask("co.branches", default=", ".join(self.s.get("locations", []))))
        self.s["categories"] = _split(c.ask("co.categories", default=", ".join(self.s.get("categories", []))))
        self.s["timezone"] = c.ask("co.tz", default=self.s.get("timezone", "Asia/Tashkent"))
        self.s["currency"] = c.ask("co.currency", default=self.s.get("currency", "UZS"))

    # -------------------------------------------------------------- 3
    def step_key(self, n: Optional[int] = 3) -> None:
        c = self.c
        c.step(n, "s.key")
        have = self.env().get(KEY_ENV, "")
        models = [m for m in TIER_MODELS.values() if m]
        exe = None if have else self.deps.find_claude()
        if exe:                                           # both ways are possible here: which one first, then only its part
            self._sub_offered = True
            if c.choose("key.how", [c.t("key.opt_api"), c.t("key.opt_sub")], default=1) == 2:
                if self._use_subscription(exe):
                    self.save_progress()
                    return
                c.warn(c.t("key.sub_failed"))
        c.say("key.where")
        while True:
            key = c.secret("key.keep" if have else "key.ask") or have
            if not key:
                if not self._sub_offered and self._offer_subscription():   # already chosen between the two: not again
                    break
                c.warn(c.t("key.later"))
                self.key_state = "none"
                break
            c.line("  " + c.t("key.checking"))
            res = self.deps.check_claude(key, models)
            if res.ok:
                c.good(c.t("key.ok", models=", ".join(models)))
                write_env(self.folder / ".env", {KEY_ENV: key}, {KEY_ENV: "Claude API key (console.anthropic.com), billed to this company"})
                self.key_state, self.s["provider"] = "ok", "anthropic"
                break
            check_message(c, res)
            if res.code in ("claude.network", "claude.status", "claude.models") and c.yes("key.save_anyway", default=False):
                write_env(self.folder / ".env", {KEY_ENV: key})
                self.key_state = "unchecked"
                break
            if not c.yes("key.retry", default=True):
                self.key_state = "unchecked" if have else "none"
                break
            have = ""
        while self.key_state != "subscription":          # a subscription is not billed per use: no daily dollar limit
            raw = c.ask("budget.ask", default=str(self.s.get("budget", 20)))
            try:
                self.s["budget"] = max(1.0, float(raw.replace(",", ".").replace("$", "")))
                break
            except ValueError:
                c.warn(c.t("budget.bad"))
        self.save_progress()

    def _offer_subscription(self) -> bool:
        """No API key: test with the Claude subscription signed in on this computer (through Claude Code)."""
        c = self.c
        exe = self.deps.find_claude()
        if not exe:
            return False
        self._sub_offered = True
        if not c.yes("key.or_sub", default=True):
            return False
        return self._use_subscription(exe)

    def _use_subscription(self, exe: str) -> bool:
        """The Claude subscription signed in on this computer: checked (sign in and check again), then saved."""
        c = self.c
        c.hint(c.t("sub.note"))
        while True:
            res = self.deps.claude_code_status(exe)
            if res.ok:
                c.good(c.t("sub.ok", who=res.detail or "?"))
                write_env(self.folder / ".env", {"CLAUDE_CODE_BIN": exe}, {"CLAUDE_CODE_BIN": "Claude Code on this computer (subscription mode, testing only)"})
                self.key_state, self.s["provider"] = "subscription", "claude-code"
                return True
            check_message(c, res)
            if res.code != "cc.login" or not c.yes("sub.retry", default=True):
                return False

    # -------------------------------------------------------------- 4
    def _company_block(self, pack_id: str) -> Dict[str, Any]:
        return {"name": self.s["name"], "industry_pack": pack_id, "language": self.s["language"],
                "description": self.s["description"], "locations": self.s.get("locations", []),
                "categories": self.s.get("categories", [])}

    def step_org(self) -> None:
        c = self.c
        c.step(4, "s.org")
        draft: Optional[Dict[str, Any]] = None
        if self.s.get("draft"):
            draft = self.s["draft"]
        elif self.s.get("description") and self.key_state in ("ok", "unchecked", "subscription") and \
                c.yes("org.suggest", default=True):             # Claude needs the description to choose from
            c.line("  " + c.t("org.thinking"))
            text_in = self.s["description"]
            if self.s.get("locations"):
                text_in += "\nBranches: " + ", ".join(self.s["locations"])
            if self.s.get("categories"):
                text_in += "\nProduct categories: " + ", ".join(self.s["categories"])
            try:
                draft = self.deps.suggest(text_in, self.cat, self.s.get("provider", "anthropic"), self.env().get(KEY_ENV, ""))
            except Exception as exc:  # noqa: BLE001 — fall back to a template, never stop the setup
                c.warn(c.t("org.suggest_fail", err=_short(exc)))
        if draft is None:
            packs = list(self.cat.packs.values())
            names = [f"{text_of(p.name, self.c.lang)} — {text_of(p.industry, self.c.lang)}" if p.industry else text_of(p.name, self.c.lang) for p in packs]
            ids = [p.id for p in packs]
            default = ids.index(self.s["pack"]) + 1 if self.s.get("pack") in ids else 1
            draft = {"company": {"industry_pack": ids[c.choose("org.template", names, default=default) - 1]}}
        pack_id = (draft.get("company") or {}).get("industry_pack")
        pack_id = pack_id if pack_id in self.cat.packs else next(iter(self.cat.packs))
        draft["company"] = self._company_block(pack_id)
        self.s["pack"], self.s["draft"] = pack_id, draft
        if draft.get("reasons"):
            c.line(c.t("org.reasons"))
            for r in draft["reasons"][:6]:
                c.hint("• " + str(r))
        self.cfg, self.notes, self.questions = finalize(draft, self.cat, slug(self.s["name"]))
        self.show_departments(self.cfg, edit=False)          # shown, not changed here: a fast setup
        c.hint(c.t("org.later"))
        self.save_progress()

    def _on_subscription(self) -> bool:
        return self.key_state == "subscription" or self.s.get("provider") == "claude-code"

    def _total(self, plan) -> str:
        """The departments and AI staff, with the estimate of Claude usage per month only on an API key."""
        c = self.c
        if self._on_subscription():
            return c.t("org.total_sub", d=len(plan.departments), a=len(plan.agents))
        return c.t("org.total", d=len(plan.departments), a=len(plan.agents), cost=f"{plan.monthly_cost_usd:,.0f}")

    def show_departments(self, cfg: Dict[str, Any], edit: bool = True) -> List[str]:
        """Show the department list with ✓, staff and cost (numbered for +N / -N when `edit`); return the department
        ids in list order."""
        c = self.c
        plan = resolve(self.cat, CompanyConfig(**cfg))
        ids: List[str] = []
        rows: List[Dict[str, Any]] = []
        for dept in sorted(self.cat.departments.values(), key=lambda d: d.number):
            if dept.always_on or (dept.package and dept.package not in plan.packages):
                continue
            ids.append(dept.id)
            on = dept.id in plan.departments
            if on:
                cost = sum(plan.agents[a].monthly_cost_usd for a in plan.departments[dept.id].agents)
                tail = c.t('org.row', staff=len(plan.departments[dept.id].agents)) + \
                    ("" if self._on_subscription() else f", ${cost:,.0f}{c.t('per_month')}")   # API estimates only
            else:
                tail = c.t("org.row_off", staff=len(dept.agents))
            rows.append({"n": len(ids), "id": dept.id, "on": on, "name": text_of(dept.name, c.lang), "tail": tail})
        c.dept_list(rows, self._total(plan), edit=edit)
        return ids

    # -------------------------------------------------------------- 5
    def step_telegram(self, n: Optional[int] = 5) -> None:
        c = self.c
        c.step(n, "s.telegram")
        token = self.env().get(BOT_ENV, "")
        bot = ""
        if token:
            res, me = telegram_bot(token, self.deps.tg)
            if res.ok and not c.yes("tg.keep", default=False, bot=me["username"]):
                bot = me["username"]
            else:
                if not res.ok:
                    check_message(c, res)
                token = ""
        if not token:
            if not c.yes("tg.want", default=True):
                self._owner_without_telegram()
                return
            c.say("tg.howto", name=self.s.get("name", ""))
            while not token:
                candidate = c.secret("tg.token")
                if not candidate:
                    self._owner_without_telegram()
                    return
                res, me = telegram_bot(candidate, self.deps.tg)
                check_message(c, res)
                if res.ok:
                    token, bot = candidate, me["username"]
                    write_env(self.folder / ".env", {BOT_ENV: token}, {BOT_ENV: "Telegram bot token (@BotFather), this company's bot"})
        c.good(c.t("tg.connected", bot=bot))
        self.s["bot"] = bot
        owner = self.s.get("owner") or {}
        offset: Optional[int] = None
        if not owner.get("telegram_id") or c.yes("tg.owner_keep", default=False, who=owner.get("name", "")):
            found, offset = self._wait_for_owner(token, bot)
            if found:
                owner = found
                self._send(token, owner["telegram_id"], MESSAGES["welcome"].get(self.s.get("language", "uz"), MESSAGES["welcome"]["en"])
                           .format(company=self.s.get("name", "")))
                c.good(c.t("tg.owner_linked", who=owner["name"]))
            else:
                c.warn(c.t("tg.owner_timeout"))
                if not owner.get("name"):
                    owner = {"name": c.ask("tg.owner_name", default="Owner"), "telegram_id": None}
        self.s["owner"] = owner
        if c.yes("tg.groups_want", default=False):
            offset = self._link_groups(token, bot, offset)
        if offset is not None:
            try:                                   # mark the setup messages as read, so the AI does not answer them later
                self.deps.tg(token, "getUpdates", offset=offset, timeout=0)
            except Exception:  # noqa: BLE001
                pass
        self.save_progress()

    def _owner_without_telegram(self) -> None:
        owner = self.s.get("owner") or {}
        self.s["owner"] = {"name": self.c.ask("tg.owner_name", default=owner.get("name") or "Owner"), "telegram_id": owner.get("telegram_id")}
        self.s["bot"] = ""
        self.save_progress()

    def _send(self, token: str, chat_id: Any, message: str) -> None:
        try:
            self.deps.tg(token, "sendMessage", chat_id=chat_id, text=message)
        except Exception:  # noqa: BLE001 — a welcome message is nice to have, never a reason to fail
            pass

    def _wait_for_owner(self, token: str, bot: str) -> Tuple[Optional[Dict[str, Any]], Optional[int]]:
        c = self.c
        c.say("tg.owner_wait", bot=bot, minutes=max(1, int(self.deps.owner_wait_seconds // 60)))
        c.qr(f"https://t.me/{bot}", "tg.owner_scan")
        started = time.time()
        deadline = started + self.deps.owner_wait_seconds
        offset: Optional[int] = None
        next_note = started + 30
        while time.time() < deadline:
            if time.time() >= next_note:                     # show that it is alive while it waits
                c.hint(c.t("tg.still_waiting", secs=int(time.time() - started)))
                next_note += 30
            try:
                updates = self.deps.tg(token, "getUpdates", offset=offset, timeout=int(min(20, max(1, deadline - time.time()))),
                                       allowed_updates=["message", "my_chat_member"])
            except Exception as exc:  # noqa: BLE001
                code = telegram_error_code(exc)
                if code == "tg.network" and _is_network_error(exc):
                    time.sleep(2)                                            # a network blip: try again
                    continue
                check_message(c, Check(False, "tg.status" if code == "tg.network" else code, _short(exc)))
                return None, offset                                          # a real problem: say it now, never wait it out
            for u in updates:
                offset = u["update_id"] + 1
                msg = u.get("message") or {}
                sender = msg.get("from") or {}
                if (msg.get("chat") or {}).get("type") == "private" and not sender.get("is_bot"):
                    who = " ".join(x for x in (sender.get("first_name"), sender.get("last_name")) if x) or sender.get("username") or str(sender.get("id"))
                    shown = who + (f" (@{sender['username']})" if sender.get("username") else "")
                    if c.yes("tg.owner_found", default=True, who=shown):
                        return {"name": who, "telegram_id": sender["id"], "username": sender.get("username")}, offset
        return None, offset

    def _link_groups(self, token: str, bot: str, offset: Optional[int]) -> Optional[int]:
        c = self.c
        c.ask("tg.groups_howto", bot=bot)
        try:
            updates = self.deps.tg(token, "getUpdates", offset=offset, timeout=2, allowed_updates=["message", "my_chat_member"])
        except Exception as exc:  # noqa: BLE001
            check_message(c, Check(False, telegram_error_code(exc)))
            return offset
        chats: Dict[int, str] = {}
        for u in updates:
            offset = u["update_id"] + 1
            member = u.get("my_chat_member") or {}
            chat = (member or u.get("message") or {}).get("chat") or {}
            if chat.get("type") not in ("group", "supergroup"):
                continue
            if (member.get("new_chat_member") or {}).get("status") in ("left", "kicked"):
                chats.pop(chat["id"], None)
            else:
                chats[chat["id"]] = chat.get("title") or str(chat["id"])
        if not chats:
            c.warn(c.t("tg.groups_none"))
            return offset
        plan = resolve(self.cat, CompanyConfig(**self.cfg))
        depts = [d for d in sorted(self.cat.departments.values(), key=lambda d: d.number) if d.id in plan.departments]
        groups = dict(self.s.get("groups") or {})
        for chat_id, title in chats.items():
            pick = c.choose("tg.group_dept", [text_of(d.name, c.lang) for d in depts], default=0, zero="—", title=title)
            if pick:
                groups[depts[pick - 1].id] = {"chat": str(chat_id), "title": title}
                c.good(c.t("tg.group_linked", title=title, dept=text_of(depts[pick - 1].name, c.lang)))
        self.s["groups"] = groups
        return offset

    # -------------------------------------------------------------- 6
    def step_connect(self, n: Optional[int] = 6) -> None:
        """Each outside system's state, and where its key and the documents go: the web pages (Connections,
        Knowledge). Nothing is asked here, so the setup stays fast."""
        c = self.c
        c.step(n, "s.connect")
        c.say("con.intro")
        systems = {**(self.cfg.get("connectors") or {}), **voice_systems(self.cfg)}   # voice too, named or not
        if not systems:
            c.good(c.t("con.none"))
        groups: Dict[str, List[str]] = {}                 # one system can serve several capabilities (BILLZ: sales and stock)
        for cap, choice in sorted(systems.items()):
            groups.setdefault(choice["use"], []).append(cap)
        for caps in groups.values():
            choice = systems[caps[0]]
            conn = self.cat.connectors.get(choice["use"])
            label = ", ".join(capability(cap, c.lang) for cap in caps)
            if choice["mode"] == "off" or conn is None:
                c.warn(c.t("con.off", cap=label))
                continue
            missing = [v for v in conn.env if not self.env().get(v)] if choice["mode"] == "real" else []
            if missing:
                c.warn(c.t("con.real_missing", name=conn.name, cap=label, env=", ".join(missing)))
            elif "real" not in conn.modes:
                c.warn(c.t("con.demo_only", name=conn.name, cap=label))
            else:
                c.good(c.t("con.real" if choice["mode"] == "real" else "con.demo", name=conn.name, cap=label))
        if systems:
            c.hint(c.t("con.later"))
        c.hint(c.t("kn.later"))

    # -------------------------------------------------------------- 7
    def final_cfg(self) -> Dict[str, Any]:
        cfg = json.loads(json.dumps(self.cfg))
        cfg["company"].update({"timezone": self.s.get("timezone", "Asia/Tashkent"), "currency": self.s.get("currency", "UZS")})
        cfg["llm"] = {"provider": self.s.get("provider", "anthropic"), "api_key_env": KEY_ENV, "daily_budget_usd": float(self.s.get("budget", 20))}
        owner = self.s.get("owner") or {"name": "Owner", "telegram_id": None}
        cfg["people"] = [{"name": owner.get("name") or "Owner", "telegram_id": owner.get("telegram_id"), "owner": True}]
        cfg["channels"] = {"telegram_bot_env": BOT_ENV, "owner_chat": str(owner["telegram_id"]) if owner.get("telegram_id") else None}
        for dept_id, g in (self.s.get("groups") or {}).items():
            entry = cfg["departments"].get(dept_id)
            entry = dict(entry) if isinstance(entry, dict) else {"enabled": True}
            entry["telegram_chat"] = g["chat"]
            cfg["departments"][dept_id] = entry
        return cfg

    def step_review(self) -> bool:
        c = self.c
        c.step(7, "s.review")
        cfg = self.final_cfg()
        plan = resolve(self.cat, CompanyConfig(**cfg))
        owner = (self.s.get("owner") or {}).get("name") or "—"
        key = {"ok": "rev.key_ok", "unchecked": "rev.key_unchecked", "subscription": "rev.key_sub"}.get(self.key_state, "rev.key_none")
        tg = c.t("rev.tg_line", bot=self.s["bot"], owner=owner, groups=len(self.s.get("groups") or {})) if self.s.get("bot") else c.t("rev.tg_none")
        rows = [("rev.company", f"{self.s['name']} · {self.s['language']} · {self.s.get('timezone')} · {self.s.get('currency')}"),
                ("rev.folder", str(self.folder)),
                ("rev.staff", self._total(plan)),
                *([] if self.key_state == "subscription" else [("rev.budget", f"${float(self.s.get('budget', 20)):,.2f}")]),
                ("rev.key", c.t(key)), ("rev.telegram", tg)]
        for k, v in rows:
            c.line(f"  {c.t(k):<14} {v}")
        if not c.yes("rev.confirm", default=True):
            c.say("rev.not_saved")
            return False
        save_company(self.folder, cfg, self.notes, self.questions)
        c.good(c.t("rev.saved", path=self.folder / "company.yaml"))
        service.remember(self.folder)
        org_path = service.ensure_build(self.folder, force=True)
        c.good(c.t("rev.built", agents=len(json.loads(org_path.read_text(encoding="utf-8"))["agents"])))
        self.step_database()
        self._progress_file().unlink(missing_ok=True)
        return True

    def step_database(self) -> bool:
        """The company's own PostgreSQL database: made now (or handed to the administrator), its URL into .env — and
        the web pages' secret key (DJANGO_SECRET_KEY), which signs the sign-ins kept in it."""
        from .database import check, create_sql
        from .envfile import django_secret_key
        from .runtime.store import StoreError, safe_url
        c = self.c
        django_secret_key(self.folder)
        url = self.env().get("DATABASE_URL")
        if url and check(url)[0]:
            c.good(c.t("db.ok_line", url=safe_url(url)))
            return True
        remote = self.step_remote_database()
        if remote is not None:
            return remote
        company_id = (yaml.safe_load((self.folder / "company.yaml").read_text(encoding="utf-8")) or {})["company"]["id"]
        note = {"DATABASE_URL": "this company's PostgreSQL database"}
        try:
            url = self.deps.database(self.folder, company_id)
        except StoreError:
            if self.deps.platform.startswith("linux"):     # only the `postgres` system user may: do it as that user
                c.say("db.as_admin")
                made, why = self.deps.admin_database(company_id)
                if made:
                    write_env(self.folder / ".env", {"DATABASE_URL": made}, note)
                    c.good(c.t("db.ok_line", url=safe_url(made)))
                    return True
                if why:
                    c.warn(c.t("db.as_admin_failed", detail=why))
            sql, url = create_sql(company_id)
            (self.folder / "run").mkdir(exist_ok=True)
            f = self.folder / "run" / "create-database.sql"
            f.write_text(sql, encoding="utf-8")
            os.chmod(f, 0o600)
            write_env(self.folder / ".env", {"DATABASE_URL": url}, note)
            c.warn(c.t("db.run_as_admin", file=f))
            c.ask("db.after_admin")
            ok = check(url)[0]
            (c.good(c.t("db.ok_line", url=safe_url(url))) if ok else c.bad(c.t("db.still_missing")))
            return ok
        write_env(self.folder / ".env", {"DATABASE_URL": url}, note)
        c.good(c.t("db.ok_line", url=safe_url(url)))
        return True

    def step_remote_database(self) -> Optional[bool]:
        """Two servers (docs/two-servers.md): asked when this server has a tunnel to the company's own server, or no
        PostgreSQL of its own. The company's data goes into its database there, this folder keeps only the way to it,
        and the setup goes on in the copy in memory. None: the database is made here, as on one server."""
        from .companydata import DataError, status
        from .database import check
        from .runtime.store import StoreError, safe_url
        c = self.c
        tunnel = self.deps.tunnel_up()
        if not tunnel and self.deps.pg_ready():
            return None
        if c.choose("db.where", [c.t("db.where_remote"), c.t("db.where_here")], default=1 if tunnel else 2) == 2:
            return None
        c.hint(c.t("db.remote_how"))
        for _ in range(3):
            url = c.secret("db.remote_url")
            if not url:
                break
            ok, code, detail = check(url)
            if not ok:
                c.bad(c.t("db.remote_bad", detail=detail or code))
                c.hint(c.t("db.remote_fix"))
                continue
            try:
                live = self.deps.adopt(self.folder, url)
            except (DataError, StoreError) as exc:
                c.bad(c.t("db.remote_bad", detail=str(exc)))
                return False
            c.good(c.t("db.remote_ok", url=safe_url(url), files=status(live).get("files", 0)))
            self.folder = live
            return True
        c.bad(c.t("db.still_missing"))
        return False

    # -------------------------------------------------------------- 8
    def step_start(self, n: Optional[int] = 8) -> None:
        c = self.c
        c.step(n, "s.start")
        lic = service.license_state(self.folder)              # without one, the test and the start would only fail
        if lic.get("state") in ("missing", "invalid"):
            c.bad(c.t("lic." + lic["state"], why=c.t("lic.e." + (lic.get("code") or "format"))))
            c.hint(c.t("lic.fix_setup", id=service.load_company(self.folder / "company.yaml").company.id, folder=self.folder))
            return
        subscription = self.s.get("provider") == "claude-code"
        if self.key_state == "none" and not self.env().get(KEY_ENV) and not subscription:
            if self._sub_offered or not self._offer_subscription():
                c.warn(c.t("run.no_key"))
                return
            self._persist_provider()
            subscription = True
        if c.yes("run.test_sub" if subscription else "run.test", default=True):     # a subscription: no price to name
            c.line("  " + c.t("run.testing"))
            t0 = time.time()
            try:
                answer, cost = self.deps.smoke_test(self.folder, self.s.get("language") or "uz")
                c.good(c.t("run.test_ok_sub", secs=f"{time.time() - t0:.0f}") if subscription else
                       c.t("run.test_ok", secs=f"{time.time() - t0:.0f}", cost=f"{cost:.3f}"))
                for line in (answer or "").strip().splitlines()[:8]:
                    c.line("    │ " + line)
            except Exception as exc:  # noqa: BLE001
                res = claude_error(exc)
                c.bad(c.t("run.test_fail", err=c.t(res.code, detail=res.detail)))
                if res.code + ".fix" in TEXT:
                    c.hint(c.t(res.code + ".fix"))
        if not c.yes("run.start", default=True):
            return
        try:
            st = self.deps.start(self.folder, announce=True)
        except service.ServiceError as exc:
            c.bad(c.t("run.no_key") if exc.code == "no_key" else c.t(exc.code) if exc.code.startswith("cc.") else c.t("run.start_fail", err=str(exc)))
            for line in (exc.log_tail or "").splitlines()[-12:]:
                c.hint(line)
            return
        c.good(c.t("run.already", pid=st.get("pid")) if st.get("already") else
               c.t("run.started", pid=st.get("pid") or st.get("via"), log=st.get("log", "")))
        if not c.web:                                    # the setup page makes it in its own last step (no lock-out)
            self.web_owner()
        if subscription:                                  # auto-start runs as this user, where Claude is signed in
            c.hint(c.t("run.autostart_sub"))
        server = self.deps.platform.startswith("linux")
        machine = c.t("machine.server" if server else "machine.computer")
        if c.yes("run.autostart", default=server, machine=machine):
            try:
                res = self.deps.install_service(self.folder)
            except service.ServiceError as exc:
                c.bad(str(exc))
                return
            if res.get("installed"):
                c.good(c.t("run.autostart_done", kind=res["kind"]))
            elif res.get("commands"):                     # Linux, not root: the same step through sudo, right here
                c.say("run.autostart_sudo")
                if self.deps.service_as_admin(self.folder):
                    c.good(c.t("run.autostart_done", kind=res["kind"]))
                    return
                c.line(c.t("run.autostart_manual"))
                for cmd in res["commands"]:
                    c.line("    " + cmd)
            else:
                c.warn(c.t("run.autostart_unsupported"))

    def web_owner(self) -> None:
        """The owner's web account, once: its user name and a one-time password, printed for the owner only."""
        if getattr(self, "_web_owner_done", False):
            return
        made = self.deps.seed_owner(self.folder)          # no sign-up page: the owner's web account is seeded here
        if made:
            self._web_owner_done = True
            self.c.line("  " + self.c.t("done.web", user=made[0], pw=made[1]))

    def _persist_provider(self) -> None:
        """The model backend changed after company.yaml was written (e.g. subscription chosen at "start"): save + rebuild."""
        header, data = read_company(self.folder / "company.yaml")
        data.setdefault("llm", {})["provider"] = self.s.get("provider", "anthropic")
        write_company(self.folder / "company.yaml", header, data)
        service.ensure_build(self.folder, force=True)

    def finish(self) -> None:
        c = self.c
        c.line("")
        c.line(c._c("1;32", c.t("done.title")))
        if not c.web:                                  # the setup page has its own last step for it
            self.web_owner()
        if self.s.get("bot"):
            c.line("  " + c.t("done.tg", bot=self.s["bot"]))
        if not c.web:                                  # the setup page has its own buttons for all of these
            c.line("  " + c.t("done.cli" if self.s.get("bot") else "done.cli_only"))
            c.line("")
            c.line(c.t("done.commands", repo=REPO_ROOT))
            for cmd, key in (("status", "done.c.status"), ("logs -f", "done.c.logs"), ("stop | start | restart", "done.c.startstop"),
                             ("ui", "done.c.ui"), ("setup", "done.c.setup"), ("doctor", "done.c.doctor"), ("add / remove …", "done.c.add")):
                c.line(f"  ./bin/agentco {cmd:<24} {c.t(key)}")
            c.line("")
        c.line(c.t("done.folder", path=self.folder))
        if self.s.get("provider") == "claude-code":
            c.warn(c.t("sub.note"))


# ------------------------------------------------------------------ writing the company folder

GITIGNORE = "build/\ndata/\nlogs/\nrun/\nbackups/\n.env\n*.db\n.setup-progress.json\n.company.yaml.lock\n.company.yaml.*.tmp\n"


def save_company(folder: Path, cfg: Dict[str, Any], notes: List[str], questions: List[str]) -> Path:
    """Create or update the company folder (company.yaml is backed up before it is replaced)."""
    folder.mkdir(parents=True, exist_ok=True)
    for sub in ("knowledge", "packages", "prompts"):
        (folder / sub).mkdir(exist_ok=True)
    target = folder / "company.yaml"
    if target.exists():
        shutil.copy2(target, folder / "company.yaml.bak")
    header = [f"# {cfg['company']['name']} — written by `agentco setup`. Change it with ./bin/agentco setup, or edit and restart.",
              "# Secrets are not here: they are in .env next to this file."]
    if notes:
        header += ["#", "# Why these choices:"] + [f"#  - {n}" for n in notes[:12]]
    target.write_text("\n".join(header) + "\n\n" + yaml.safe_dump(cfg, allow_unicode=True, sort_keys=False, width=120), encoding="utf-8")
    if not (folder / ".gitignore").exists():
        (folder / ".gitignore").write_text(GITIGNORE, encoding="utf-8")
    if questions and not (folder / "questions-for-client.md").exists():
        (folder / "questions-for-client.md").write_text(
            f"# Open questions for {cfg['company']['name']}\n\n" + "".join(f"- [ ] {q}\n" for q in questions), encoding="utf-8")
    readme = folder / "knowledge" / "README.md"
    if not readme.exists():
        readme.write_text("Put this company's own documents here (.md, .txt, .csv): price lists, rules, SOPs, training material.\n"
                          "The AI staff search them automatically. They stay in this folder and on this machine only.\n", encoding="utf-8")
    if not (folder / "README.md").exists():
        (folder / "README.md").write_text(
            f"# {cfg['company']['name']} — AI company\n\nPrivate folder for this company only. Change it with `agentco setup`;\n"
            "run it with `agentco start | stop | status | logs | doctor`. `.env` holds the secrets: back it up, never share it.\n", encoding="utf-8")
    return folder


# ------------------------------------------------------------------ changing a company that is already set up

def _wizard_from_existing(folder: Path, c: Console, deps: Deps, cat: Catalog) -> Tuple[Wizard, List[str], Dict[str, Any]]:
    header, data = read_company(folder / "company.yaml")
    w = Wizard(c, deps, cat, folder)
    co = data["company"]
    owner = next((p for p in data.get("people", []) if p.get("owner")), {})
    w.s.update({"name": co["name"], "description": co.get("description", ""), "language": co.get("language", "uz"),
                "locations": co.get("locations", []), "categories": co.get("categories", []),
                "timezone": co.get("timezone", "Asia/Tashkent"), "currency": co.get("currency", "UZS"),
                "budget": (data.get("llm") or {}).get("daily_budget_usd", 20), "owner": owner, "pack": co.get("industry_pack")})
    groups = {}
    for dept_id, d in (data.get("departments") or {}).items():
        if isinstance(d, dict) and d.get("telegram_chat"):
            groups[dept_id] = {"chat": str(d["telegram_chat"]), "title": dept_id}
    w.s["groups"] = groups
    w.cfg = data
    w.s["provider"] = (data.get("llm") or {}).get("provider", "anthropic")
    w.key_state = "subscription" if w.s["provider"] == "claude-code" else "unchecked" if w.env().get(KEY_ENV) else "none"
    return w, header, data


MENU = ("menu.key", "menu.company", "menu.org", "menu.telegram", "menu.connect", "menu.start", "menu.new")
FRONT_MENU = ("fr.m_main", "fr.m_bot", "fr.m_api", "fr.m_remove", "fr.m_list", "fr.m_public", "fr.m_web")


def menu(folder: Path, c: Console, deps: Deps, cat: Catalog) -> Optional[Path]:
    while True:
        _, data = read_company(folder / "company.yaml")
        c.line("")
        c.line(c._c("1", c.t("menu.title", name=data["company"]["name"], path=folder)))
        pick = c.choose(None, [c.t(k) for k in MENU], default=6, zero=c.t("menu.exit"))
        if pick == 0:
            return folder
        if pick == 7:
            return Wizard(c, deps, cat).run_all()
        menu_action(folder, c, deps, cat, pick)


def menu_action(folder: Path, c: Console, deps: Deps, cat: Catalog, pick: int, sub: Optional[int] = None) -> None:
    """One item of the menu (1–6) for a company that is set up: chosen in the terminal menu, or a button of the setup
    page. `sub` is the Telegram item's own choice (1 main bot … 5 list, FRONT_MENU); None asks it."""
    w, header, data = _wizard_from_existing(folder, c, deps, cat)
    running, _ = service.is_running(folder)
    changed = False
    if pick == 1:
        w.step_key(n=None)
        data.setdefault("llm", {})["daily_budget_usd"] = float(w.s["budget"])
        data["llm"]["provider"] = w.s.get("provider", "anthropic")
        changed = True
    elif pick == 2:
        w.step_company_edit()
        co = data["company"]
        co.update({k: w.s[k] for k in ("name", "description", "language", "locations", "categories", "timezone", "currency")})
        changed = True
    elif pick == 3:
        changed = edit_departments(w, cat, data)
    elif pick == 4:
        if sub is None:
            sub = c.choose("fr.menu", [c.t(k) for k in FRONT_MENU], default=1, zero=c.t("menu.back"))
        if sub != 1:                               # the other fronts write company.yaml themselves
            if sub and edit_fronts(folder, c, deps, sub) and running and c.yes("menu.restart", default=True):
                service.restart(folder)
            return
        if running:
            c.warn(c.t("menu.stopping"))
            service.stop(folder)
        w.step_telegram(n=None)
        owner = w.s.get("owner") or {}
        data["people"] = [p for p in data.get("people", []) if not p.get("owner")]
        data["people"].insert(0, {"name": owner.get("name") or "Owner", "telegram_id": owner.get("telegram_id"), "owner": True})
        data["channels"] = {"telegram_bot_env": BOT_ENV, "owner_chat": str(owner["telegram_id"]) if owner.get("telegram_id") else None}
        for dept_id, g in (w.s.get("groups") or {}).items():
            entry = data["departments"].get(dept_id)
            entry = dict(entry) if isinstance(entry, dict) else {"enabled": True}
            entry["telegram_chat"] = g["chat"]
            data["departments"][dept_id] = entry
        changed = True
    elif pick == 5:
        w.step_connect(n=None)                     # shown only: keys and documents go in on the web pages
        return
    elif pick == 6:
        w.step_database()                          # a company from before PostgreSQL gets its database here
        print_doctor(folder, c)
        w.step_start(n=None)
        return
    if changed:
        w._progress_file().unlink(missing_ok=True)          # only a first, unfinished setup needs it
        write_company(folder / "company.yaml", header, data)
        try:
            service.ensure_build(folder, force=True)
        except service.ServiceError as exc:
            c.bad(str(exc))
            return
        c.good(c.t("rev.saved", path=folder / "company.yaml"))
        if pick == 4 and running:
            deps.start(folder)
        elif running and c.yes("menu.restart", default=True):
            service.restart(folder)


def edit_fronts(folder: Path, c: Console, deps: Deps, sub: int) -> bool:
    """The setup menu's other fronts: 2 = a bot for a department or the CEO, 3 = an API for an app, 4 = remove, 5 = list,
    6 = an API on the internet over HTTPS, 7 = the web pages on the internet over HTTPS. Returns True when something
    changed that the running company must restart for."""
    from .checks import telegram_bot
    from .fronts import FrontAdminError, add_front, front_lines, list_fronts, remove_front, who
    org = json.loads(service.ensure_build(folder).read_text(encoding="utf-8"))
    try:
        if sub == 7:
            go_public_web(folder, c, deps)
            return False                                   # Caddy and company.yaml `web:` only: the company is unchanged
        if sub == 6:
            apis = [f for f in list_fronts(folder) if f["type"] == "api"]
            if not apis:
                c.say("fr.no_api")
                return False
            pick = 1 if len(apis) == 1 else c.choose("fr.pick_api", [f"{f['label']} ({f['id']})" for f in apis], default=1,
                                                      zero=c.t("menu.back"))
            if pick:
                go_public(folder, c, deps, apis[pick - 1]["id"])
            return False                                   # Caddy only: the API itself is unchanged
        if sub == 5:
            for line in front_lines(folder, c.lang):
                c.line(line)
            return False
        if sub == 4:
            extra = [f for f in list_fronts(folder) if f["id"] != "main"]
            if not extra:
                c.say("fr.none_extra")
                return False
            pick = c.choose("fr.pick_remove", [f"{f['label']} ({f['id']}, {f['type']})" for f in extra], default=1, zero=c.t("menu.back"))
            if not pick:
                return False
            out = remove_front(folder, extra[pick - 1]["id"])
            c.good(c.t("fr.removed", id=extra[pick - 1]["id"]))
            if out["stranded"]:
                c.warn(c.t("fr.stranded", names=", ".join(out["stranded"])))
            return True
        if sub == 3:
            fid = slug(c.ask("fr.name", default="app")) or "app"
            label = c.ask("fr.label", default="App")
            acts_for = c.ask("fr.acts_ask")                              # empty: the app asks only as itself
            as_owner = c.yes("fr.as_owner_ask", default=False)
            approvals = c.yes("fr.approvals_ask", default=False)
            fr = add_front(folder, fid, "api", label=label, acts_for=acts_for or None, as_owner=as_owner,
                           approvals=approvals)                          # the next free port from 8300
            c.good(c.t("fr.added_api", label=fr["label"], host=fr["host"], port=fr["port"], entry=who(org, fr["entry"]),
                       env=fr["key_env"], folder=folder))
            if c.yes("fr.public_now", default=False):
                go_public(folder, c, deps, fid)
            return True
        heads = [(d, service.department_head(org, d)) for d in org["departments"] if d != "leadership" and service.department_head(org, d)]
        options = ([c.t("fr.t_ceo")] if "leadership.ceo" in org["agents"] else []) + \
                  [c.t("fr.t_dept", name=org["departments"][d]["name"], head=who(org, h)) for d, h in heads]
        pick = c.choose("fr.pick_target", options, default=1, zero=c.t("menu.back"))
        if not pick:
            return False
        if "leadership.ceo" in org["agents"] and pick == 1:
            fid, entry, reach, access, label = "ceo", "ceo", "*", "owner", "CEO bot"
        else:
            dept = heads[pick - (2 if "leadership.ceo" in org["agents"] else 1)][0]
            fid, entry, reach, access, label = dept, dept, dept, "members", c.t("fr.bot_label", name=org["departments"][dept]["name"])
        fid = slug(c.ask("fr.name", default=fid)) or fid
        label = c.ask("fr.label", default=label)
        token = c.secret("fr.token", label=label).strip()
        res, me = telegram_bot(token, call=deps.tg)
        if not res.ok:
            c.bad(c.t(res.code, detail=res.detail))
            if res.code + ".fix" in TEXT:
                c.hint(c.t(res.code + ".fix"))
            return False
        fr = add_front(folder, fid, "telegram", entry=entry, reach=reach, access=access, label=label, secret=token)
        c.good(c.t("fr.added_tg", label=fr["label"], bot=(me or {}).get("username", "?"), entry=who(org, fr["entry"])))
        return True
    except FrontAdminError as exc:
        c.bad(c.t(exc.code, **exc.params))
        return False


def go_public(folder: Path, c: Console, deps: Deps, fid: str) -> None:
    """Put the API front `fid` on the internet over HTTPS: what it needs, the domain, then Caddy (public.py)."""
    from .public import PublicError, urlhost
    c.say("pub.needs")
    domain = c.ask("pub.domain_ask")
    if not domain:
        return
    try:
        out = deps.publish(folder, fid, domain, say=lambda key, **kw: c.line("  " + c.t(key, **kw)))
    except PublicError as exc:
        c.bad(c.t(exc.code, **exc.params))
        return
    if out["api"]:
        c.good(c.t("pub.done", url=out["url"]))
    elif out["https"]:
        c.warn(c.t("pub.done_down", url=out["url"]))
    else:
        c.warn(c.t("pub.not_yet", url=out["url"], domain=urlhost(out["url"])))
        for line in (out.get("log") or "").splitlines():
            c.hint(line)


def go_public_web(folder: Path, c: Console, deps: Deps) -> None:
    """The web pages on the internet over HTTPS (public.publish_web): what it needs, the domain ("-": off again)."""
    from .public import PublicError, urlhost
    c.say("webpub.needs")
    domain = c.ask("webpub.domain_ask")
    if not domain:
        return
    off = domain.strip() == "-"
    try:
        out = deps.publish_web(folder, None if off else domain, say=lambda key, **kw: c.line("  " + c.t(key, **kw)))
    except PublicError as exc:
        c.bad(c.t(exc.code, **exc.params))
        return
    if off:
        c.good(c.t("webpub.off"))
    elif out["pages"]:
        c.good(c.t("webpub.done", url=out["url"]))
    elif out["https"]:
        c.warn(c.t("webpub.down", url=out["url"]))
    else:
        c.warn(c.t("pub.not_yet", url=out["url"], domain=urlhost(out["url"])))
        for line in (out.get("log") or "").splitlines():
            c.hint(line)


def edit_departments(w: Wizard, cat: Catalog, data: Dict[str, Any]) -> bool:
    c = w.c
    changed = False
    while True:
        ids = w.show_departments(data)
        edits = c.ask("org.edit")
        if not edits:
            return changed
        for e in edits.split():
            if e[:1] in "+-" and e[1:].isdigit() and 1 <= int(e[1:]) <= len(ids):
                (manage_add if e[0] == "+" else manage_remove)(cat, data, ids[int(e[1:]) - 1])
                changed = True


def print_doctor(folder: Path, c: Console, **checks) -> int:
    """Print the doctor report; return the number of problems."""
    from .setup_text import TEXT
    name = yaml.safe_load((folder / "company.yaml").read_text(encoding="utf-8"))["company"]["name"]
    c.line(c.t("dr.title", name=name))
    problems = 0
    for code, ok, fix, params in service.doctor(folder, **checks):
        (c.good if ok else c.bad)(c.t(code, **params))
        if not ok:
            problems += 1
            if fix in TEXT:
                c.hint(c.t(fix, **params))
    c.line("")
    c.line(c.t("dr.summary_ok") if not problems else c.t("dr.summary_bad", n=problems))
    return problems


# ------------------------------------------------------------------ entry point

def choose_language(inp: Callable[[str], str] = input, out: Callable[[str], None] = print) -> str:
    out("Language / Til:  1) O'zbekcha   2) English")
    answer = inp("[1]: ").strip()
    return "en" if answer == "2" or answer.lower().startswith("en") else "uz"


def run(company: Optional[str] = None, lang: Optional[str] = None, console: Optional[Console] = None,
        deps: Optional[Deps] = None, marketplace: Path = DEFAULT_MARKETPLACE) -> Optional[Path]:
    deps = deps or Deps()
    if console is None and not lang:
        try:
            lang = choose_language()
        except EOFError:                               # no terminal: the first real question says so
            lang = "en"
    c = console or Console(lang)
    service.save_ui_lang(c.lang)
    cat = load_catalog(Path(marketplace))
    c.title()
    try:
        existing = service.find_company(company)
        if existing and (existing / "company.yaml").exists():
            return menu(existing, c, deps, cat)
        c.say("intro")
        w = Wizard(c, deps, cat, Path(company).expanduser().resolve() if company else None)
        folder = w.run_all()
        if folder is not None and (folder / "company.yaml").exists() and w.cfg == {}:
            return menu(folder, c, deps, cat)          # step 2 found an existing company in the chosen folder
        return folder
    except KeyboardInterrupt:
        c.line("")
        c.say("stopped")
        return None
    except EOFError:                                   # no terminal to answer in (a script, ssh without -t)
        c.line("")
        c.say("no_terminal")
        return None
