"""Packages at run time: each installed package's provider.py gets a `register(app)` call, like a Laravel service provider.

    def register(app):
        app.migrate("CREATE TABLE IF NOT EXISTS …")          # its own tables in the company's PostgreSQL database
        @app.tool("search")                                  # implements a tool declared in package.yaml
        def search(query: str, top_k: int = 3): ...
        @app.context                                         # adds text to every agent turn (RAG, rules, …)
        def ctx(agent, task): return "…" or None
        @app.on("turn_end")                                  # events: startup, turn_start, turn_end, tool_call
        def log(**event): ...
        @app.command("ingest")                               # python -m hrapp.runtime --org … --run knowledge:ingest
        def ingest(args): return "done"
        @app.schedule("daily@03:00")                         # package jobs next to the agents' schedules
        def nightly(): ...
        @app.chat_command("keldim", feature="attendance", private=True, aliases=("checkin",))
        def came(ctx): return "Aziz: keldi 08:57"            # people type /keldim (or press its button) in a chat
        @app.location(feature="attendance")                  # a location people share in a private chat with the bot
        def here(ctx): return "✅ 08:57 · Chilonzor"
        app.post(chat, "…", front="main")                    # a message to an approved group of the company, or "owner"
        app.tell(telegram_id, "…", feature="attendance")     # a private message to one person the company knows

The kernel (engine, approvals, budgets, delegation) never changes for a package. A package only adds.
Tools a package did not declare in package.yaml cannot be registered: grants and the per-agent allowlist stay data.

Chat commands (docs/framework.md): a front never calls them itself. It asks CompanyAPI.chat_command, which runs one only
where the company allows it — in an approved group whose company.yaml `features:` switch the command's feature on, or
(`private=True`) in a private chat with a person in `people:` — and audits it. The handler gets a ChatContext (dict):
person (the `people:` entry or None), name, telegram_id, username, chat, chat_kind (private | group), group (the
group's entry: department, title, features), settings (the feature's settings in that group), front, lang (the
reader's language: uz | ru | en), command, arg, button (pressed, not typed). It returns text, or {"text", "buttons":
[[{"text", "command", "arg"}]]}: a press on a button comes back as that command of this package, typed by whoever
pressed it (callback data `pkg:<package>:<command>[:arg]`).

Locations (App.location): a location someone shares in a private chat with the company's bot — a one-time location,
or a live location and each of its updates (Telegram sends those as edits) — goes through CompanyAPI.location to the
packages that take positions, only for a person who may use that bot (for a package with a feature: whose roles give
it). The handler gets the ChatContext with `location`: {latitude, longitude, accuracy (metres, or None), live,
edited, forwarded, at (the company's time Telegram gave it)}. The kernel keeps no position anywhere: not in the
Inbox journal, not in a log, not in the audit; a package that records something records a distance, never a place.
"""

from __future__ import annotations

import importlib.util
import os
import re
from pathlib import Path
from typing import Any, Callable, Dict, List, NamedTuple, Optional, Tuple

from ..catalog import DEFAULT_MARKETPLACE
from ..groups import FEATURE

EVENTS = ("startup", "turn_start", "llm_start", "llm_end", "tool_call", "turn_end")
COMMAND = re.compile(r"[a-z][a-z0-9_]{0,31}")             # what Telegram allows in its "/" menu
# A usual question in a few words ("nima tugayapti?", "qarzlar", "что заказать") is answered by the package command
# that declares it among its `phrases`, at once and without the model, the way the command itself is (CompanyAPI.
# quick_command). Only the whole message counts, after quick_key: a question that says more (a branch, a product,
# "why", "what if") goes to the agent as before.
QUICK_FILLER = frozenset({"bot", "iltimos", "please", "pls", "salom", "assalomu", "alaykum", "aka", "hey",
                          "бот", "пожалуйста", "привет", "ака"})


def quick_key(text: Any, fillers: Any = ()) -> str:
    """A message as the quick phrases are matched: lower case, @names, punctuation and greetings (plus `fillers`: the
    personas' names) left out, apostrophes as one sign, spaces single."""
    t = re.sub(r"@\w+", " ", str(text or "").lower())
    t = re.sub(r"[ʻʼ‘’`´]", "'", t)
    t = re.sub(r"[^\w' ]+", " ", t)
    skip = QUICK_FILLER | {str(f).lower() for f in fillers if f}
    return " ".join(w for w in (x.strip("'") for x in t.split()) if w and w not in skip)
ARG = re.compile(r"[A-Za-z0-9_.-]{1,24}")                  # a button's argument
# The fronts' own commands: a package can never take them over (runtime/telegram.py RESERVED and /til).
RESERVED_COMMANDS = frozenset({"ask", "start", "help", "approve", "reject", "agent", "agents", "to", "invite", "people",
                               "new", "forget", "group_approve", "group_block", "til", "lang", "language"})


class ChatCommand(NamedTuple):
    """A command a package answers in chats (App.chat_command)."""
    package: str
    name: str                                    # its main name; aliases point to the same entry
    fn: Callable[[Dict[str, Any]], Any]
    feature: Optional[str]                       # the group feature that switches it on; None = not in groups
    private: bool                                # also in a private chat with a person in `people:`
    help: Dict[str, str]                         # what the "/" menu says about it: {uz, ru, en}
    phrases: Tuple[str, ...] = ()                # usual questions it answers at once, as quick_key keeps them


class LocationHandler(NamedTuple):
    """A package's handler for locations shared in private chats (App.location)."""
    package: str
    fn: Callable[[Dict[str, Any]], Any]
    feature: Optional[str]                       # whose roles must give it (None: anyone who may use the bot)


class PackageError(RuntimeError):
    pass


class App:
    """What one package sees: its config, the company store, the engine, and the hooks it can register."""

    def __init__(self, hub: "PackageHub", pkg: Dict[str, Any], path: Path):
        self.hub, self.id, self.path = hub, pkg["id"], path
        self.config: Dict[str, Any] = dict(pkg.get("config") or {})
        self.declared = {t["name"] for t in pkg.get("tools") or []}

    # context the package can use
    @property
    def store(self):
        return self.hub.engine.store

    @property
    def engine(self):
        return self.hub.engine

    @property
    def org(self) -> Dict[str, Any]:
        return self.hub.engine.org

    @property
    def company_dir(self) -> Path:
        return self.hub.company_dir

    def log(self, kind: str, detail: Any) -> None:
        """An audit record from this package, linked to the run it happened in (if any): the monitor shows it there."""
        self.store.audit(f"package:{self.id}", kind, detail, self.engine.run_id())

    # hooks
    def migrate(self, sql: str) -> None:
        """The package's own tables in the company's PostgreSQL database (DDL; several statements are fine)."""
        self.store.migrate(sql)

    def tool(self, name: str) -> Callable:
        if name not in self.declared:
            raise PackageError(f"package {self.id}: tool '{name}' is not declared in package.yaml")

        def deco(fn):
            self.hub.tools.setdefault(self.id, {})[name] = fn
            return fn
        return deco

    def context(self, fn: Callable[[Dict[str, Any], str], Optional[str]]) -> Callable:
        self.hub.contexts.append((self.id, fn))
        return fn

    def on(self, event: str) -> Callable:
        if event not in EVENTS:
            raise PackageError(f"package {self.id}: unknown event '{event}'. Events: {', '.join(EVENTS)}")

        def deco(fn):
            self.hub.listeners.setdefault(event, []).append((self.id, fn))
            return fn
        return deco

    def command(self, name: str) -> Callable:
        def deco(fn):
            self.hub.commands[f"{self.id}:{name}"] = fn
            return fn
        return deco

    def schedule(self, cron: str) -> Callable:
        def deco(fn):
            self.hub.schedules.append((self.id, cron, fn))
            return fn
        return deco

    def chat_command(self, name: str, feature: Optional[str] = None, private: bool = False,
                     aliases: Tuple[str, ...] = (), help: Optional[Dict[str, str]] = None,
                     phrases: Any = ()) -> Callable:
        """/<name> (and each alias) typed or pressed in a chat with the company's bot: in approved groups whose
        `features:` switch `feature` on, and with `private=True` in private chats of people in `people:`. A name the
        fronts use, an installed department or a persona, or another package's command is refused.
        `phrases`: usual questions it answers at once — a tuple, or {lang: tuple} so a phrase in Russian gets the card
        in Russian (ctx["lang"] is the phrase's language, CompanyAPI.quick_lang). A phrase may be a pair (phrase,
        words): it runs the command with those words, as if typed after it ("top brendlar" → "/top brend 30")."""
        names = [str(n).lower() for n in (name, *aliases)]
        org = self.hub.engine.org
        taken = set(org.get("departments") or {}) | {str(a.get("persona") or "").lower()
                                                      for a in (org.get("agents") or {}).values()}
        for n in names:
            if not COMMAND.fullmatch(n) or n in RESERVED_COMMANDS or n in taken or n in self.hub.chat_commands:
                raise PackageError(f"package {self.id}: chat command '/{n}' is not a free command name")
        if feature is not None and not FEATURE.fullmatch(feature):
            raise PackageError(f"package {self.id}: '{feature}' is not a feature name")

        said = phrases.items() if isinstance(phrases, dict) else [(None, phrases)]
        langs: Dict[str, Optional[str]] = {}
        words: Dict[str, str] = {}
        for lang, group in said:
            for p in group or ():
                phrase, arg = (p[0], p[1]) if isinstance(p, (tuple, list)) else (p, "")
                k = quick_key(phrase)
                if k:
                    langs[k] = lang
                    if " ".join(str(arg or "").split()):
                        words[k] = " ".join(str(arg).split())
        keys = tuple(langs)
        for k in keys:
            if k in self.hub.quick_phrases:
                raise PackageError(f"package {self.id}: the phrase '{k}' is already /{self.hub.quick_phrases[k]}'s")

        def deco(fn):
            spec = ChatCommand(self.id, names[0], fn, feature, bool(private), dict(help or {}), keys)
            for n in names:
                self.hub.chat_commands[n] = spec
            for k in keys:
                self.hub.quick_phrases[k] = names[0]
                if langs[k]:
                    self.hub.quick_langs[k] = str(langs[k])
                if k in words:
                    self.hub.quick_words[k] = words[k]
            return fn
        return deco

    def location(self, feature: Optional[str] = None) -> Callable:
        """@app.location(feature="attendance"): locations people share in a private chat with the company's bot (a
        live location's updates too), through CompanyAPI.location — only from someone who may use that bot and, with
        `feature`, whose roles give it. The handler returns text, {"text", "buttons"} or None (nothing to say)."""
        if feature is not None and not FEATURE.fullmatch(feature):
            raise PackageError(f"package {self.id}: '{feature}' is not a feature name")

        def deco(fn):
            self.hub.locations.append(LocationHandler(self.id, fn, feature))
            return fn
        return deco

    def tell(self, telegram_id: Any, text: str, buttons: Optional[List[List[Dict[str, Any]]]] = None,
             front: str = "main", feature: Optional[str] = None) -> bool:
        """A private message from this package to one person, through the bot `front`: only to someone the company
        knows who may use that bot (CompanyAPI.person_on and may_use: `people:`, the staff list with a role, or anyone
        bound on the staff list where the bot has a staff agent) and, with
        `feature`, to whom it applies (CompanyAPI.has_feature). Telegram delivers it only to someone who has opened
        the bot. Buttons as a chat command returns them. True when it went; a refusal or a failure is audited (to
        whom, never the text)."""
        api = self.hub.api
        who = str(telegram_id).strip()
        person = api.person_on(front, int(who)) if api is not None and who.isdigit() else None
        if person is None or not api.may_use(front, person) or (feature and not api.has_feature(person, feature)):
            self.log("tell_denied", {"to": who, "front": front})
            return False
        sender = self.hub.senders.get(front)
        if sender is None:
            self.log("tell_failed", {"to": who, "front": front, "error": "that bot is not running"})
            return False
        try:
            sender(who, text, self.hub.buttons(self.id, buttons))
        except Exception as exc:  # noqa: BLE001 — e.g. they never opened the bot, or blocked it: noted, never raised
            self.log("tell_failed", {"to": who, "front": front,
                                     "error": str(getattr(exc, "description", "") or type(exc).__name__)[:200]})
            return False
        return True

    def menu_button(self, telegram_id: Any, text: str, url: Optional[str], front: str = "main") -> bool:
        """The menu button of one person's private chat with the bot `front`: a Telegram Mini App (`url`, https only)
        or, with url None, the bot's default back. Only for someone the company knows who may use that bot (as
        `tell`). True when Telegram took it; refusals and failures are audited (to whom, never the url's query)."""
        api = self.hub.api
        who = str(telegram_id).strip()
        person = api.person(telegram_id=int(who)) if api is not None and who.isdigit() else None
        known = person is not None and api.may_use(front, person)
        if not known and who.isdigit() and api is not None:
            known = self._on_staff_list(int(who))           # bound on the staff list: the Mini App checks the rest
        if not known:
            self.log("menu_denied", {"to": who, "front": front})
            return False
        if url is not None and not web_app_url(url):
            self.log("menu_failed", {"to": who, "front": front, "error": "not an https address"})
            return False
        setter = self.hub.menu_setters.get(front)
        if setter is None:
            self.log("menu_failed", {"to": who, "front": front, "error": "that bot is not running"})
            return False
        try:
            setter(who, str(text or "")[:64], url)
        except Exception as exc:  # noqa: BLE001 — never opened the bot, blocked it: noted, never raised
            self.log("menu_failed", {"to": who, "front": front,
                                     "error": str(getattr(exc, "description", "") or type(exc).__name__)[:200]})
            return False
        return True

    def _on_staff_list(self, telegram_id: int) -> bool:
        try:
            from ..apps.staff.models import Employee
            with self.store.using():
                return Employee.objects.using(self.store.alias).filter(telegram_id=telegram_id, status="active").exists()
        except Exception:  # noqa: BLE001 — no staff list here
            return False

    def groups(self, feature: str) -> List[Dict[str, Any]]:
        """The approved groups (company.yaml `groups:`, read now) whose `features:` switch `feature` on, each with
        `settings`: that feature's settings there ({} when none)."""
        from ..groups import feature_on
        out = []
        for g in self.hub.company_groups():
            settings = feature_on(g, feature) if g.get("source") == "groups" else None
            if settings is not None:
                out.append({**g, "settings": settings})
        return out

    def post(self, chat: Any, text: str, front: str = "main",
             buttons: Optional[List[List[Dict[str, Any]]]] = None, card: Optional[bytes] = None,
             rich: Optional[str] = None) -> bool:
        """A message from this package to "owner" or to one of the company's approved groups (company.yaml `groups:`,
        or a group linked in the setup), through the bot (`front`) that is in it. Any other chat is refused. Buttons
        as a chat command returns them; `card`: a PNG picture (card_png) sent with the text as its caption; `rich`: the
        same as a Telegram rich message (rich_markdown), sent instead when the chat takes it. True when it went;
        refusals and failures are audited, never raised."""
        chat = str(chat).strip()
        front = front or "main"
        if chat != "owner" and not any(g["chat"] == chat and g["front"] == front for g in self.hub.company_groups()):
            self.log("post_denied", {"chat": chat, "front": front})
            return False
        rows = self.hub.buttons(self.id, buttons)
        picture = card_png(card)
        markdown = rich_markdown(rich)
        sender = self.hub.senders.get(front)
        try:
            if sender is not None:
                if picture or markdown:
                    sender(chat, text, rows, card=picture, rich=markdown)
                else:
                    sender(chat, text, rows)
            elif front == "main":
                self.engine.notifier(chat, text)                 # no bot running here: the notify path (the audit)
            else:
                self.log("post_failed", {"chat": chat, "front": front, "error": "that bot is not running"})
                return False
        except Exception as exc:  # noqa: BLE001 — a report that could not go is noted, the package goes on
            self.log("post_failed", {"chat": chat, "front": front, "error": f"{type(exc).__name__}: {str(exc)[:200]}"})
            return False
        self.log("posted", {"chat": chat, "front": front, "chars": len(text)})
        return True


def web_app_url(url: Any) -> bool:
    """A Mini App's address as Telegram takes it: https, a host, no spaces, at most 512 characters."""
    text = str(url or "")
    return bool(re.fullmatch(r"https://[A-Za-z0-9.-]+(:\d{1,5})?(/[^\s]*)?", text)) and len(text) <= 512


CARD_MAX = 5 * 1024 * 1024        # a package's picture: at most this many bytes
PNG = b"\x89PNG\r\n\x1a\n"


def card_png(data: Any) -> Optional[bytes]:
    """A package's picture as the bot may send it: PNG bytes (never a path: no package makes a bot send a file from the
    disk), at most CARD_MAX; anything else is None."""
    if isinstance(data, (bytes, bytearray)) and 0 < len(data) <= CARD_MAX and bytes(data[:8]) == PNG:
        return bytes(data)
    return None


RICH_MAX = 32768                   # Telegram's limit for a rich message's text (UTF-8 characters)


def rich_markdown(text: Any) -> Optional[str]:
    """A package's rich message (Telegram Bot API 10.1 rich Markdown): text within the limit, else None."""
    if isinstance(text, str) and text.strip() and len(text) <= RICH_MAX:
        return text
    return None


class PackageHub:
    def __init__(self, engine, company_dir: Optional[Path] = None):
        self.engine = engine
        self.company_dir = Path(company_dir or os.environ.get("COMPANY_DIR") or ".")
        self.apps: Dict[str, App] = {}
        self.tools: Dict[str, Dict[str, Callable[..., Any]]] = {}
        self.contexts: List[Tuple[str, Callable]] = []
        self.listeners: Dict[str, List[Tuple[str, Callable]]] = {}
        self.commands: Dict[str, Callable] = {}
        self.schedules: List[Tuple[str, str, Callable]] = []
        self.chat_commands: Dict[str, ChatCommand] = {}          # /name → the package command (App.chat_command)
        self.quick_phrases: Dict[str, str] = {}                  # quick_key(phrase) → the command's name
        self.quick_langs: Dict[str, str] = {}                    # quick_key(phrase) → the language it was declared in
        self.quick_words: Dict[str, str] = {}                    # quick_key(phrase) → the words the command runs with
        self.locations: List[LocationHandler] = []               # who takes shared locations (App.location)
        self.api = None                                          # the company's CompanyAPI (runtime/api.py sets it)
        # front id → send(chat, text, buttons): each running bot registers itself (runtime/__main__.py) so a package's
        # post reaches a group through the bot that is in it; buttons as [[{"text", "data"}]]
        self.senders: Dict[str, Callable[[str, str, List[List[Dict[str, str]]]], None]] = {}
        # front id → set(chat, text, url | None): a person's menu button as a Mini App (App.menu_button)
        self.menu_setters: Dict[str, Callable[[str, str, Optional[str]], None]] = {}

    def load(self, packages: Dict[str, Dict[str, Any]], search: List[Path]) -> None:
        for pid, pkg in packages.items():
            path = next((Path(d) / pid for d in search if (Path(d) / pid).is_dir()), None)
            app = App(self, pkg, path or Path("."))
            self.apps[pid] = app
            if not pkg.get("provider"):
                continue
            if path is None or not (path / pkg["provider"]).exists():
                self.engine.store.audit("system", "package_error", {"package": pid, "error": f"code not found in {[str(s) for s in search]}"})
                continue
            spec = importlib.util.spec_from_file_location(f"hrapp_pkg_{pid.replace('-', '_')}", path / pkg["provider"])
            module = importlib.util.module_from_spec(spec)
            try:
                spec.loader.exec_module(module)  # type: ignore[union-attr]
                module.register(app)
            except Exception as exc:  # noqa: BLE001 — one broken package never stops the company
                self.engine.store.audit("system", "package_error", {"package": pid, "error": f"{type(exc).__name__}: {exc}"})

    def subscribe(self, event: str, fn: Callable[..., Any], owner: str = "kernel") -> None:
        """For the kernel itself (terminal progress, the runtime log): the same events packages get with @app.on."""
        self.listeners.setdefault(event, []).append((owner, fn))

    def emit(self, event: str, **payload: Any) -> None:
        for pid, fn in self.listeners.get(event, []):
            try:
                fn(**payload)
            except Exception as exc:  # noqa: BLE001
                self.engine.store.audit(f"package:{pid}", "event_error", {"event": event, "error": str(exc)})

    def context_for(self, agent: Dict[str, Any], task: str) -> str:
        parts = []
        for pid, fn in self.contexts:
            try:
                text = fn(agent, task)
            except Exception as exc:  # noqa: BLE001
                self.engine.store.audit(f"package:{pid}", "context_error", {"error": str(exc)})
                continue
            if text:
                parts.append(f"[{pid}]\n{text}")
        return "\n\n".join(parts)

    def company_groups(self) -> List[Dict[str, Any]]:
        """The company's approved groups as company.yaml says now: `groups:` entries (source "groups") and, for a
        chat not listed there, the groups linked in the setup (source "setup", front main)."""
        from ..groups import linked, listed
        from ..switch import read_company
        path = self.company_dir / "company.yaml"
        try:
            _, data = read_company(path) if path.exists() else ([], {})
        except Exception:  # noqa: BLE001 — a file being written or broken by hand: no groups this time
            return []
        entries = listed(data)
        out = [{**g, "source": "groups"} for g in entries if g["status"] == "approved"]
        for link in linked(data):
            if not any(g["chat"] == link["chat"] for g in entries):
                out.append({"chat": link["chat"], "front": "main", "title": "", "status": "approved",
                            "department": link["department"], "agent": link["agent"], "source": "setup"})
        return out

    def buttons(self, package: str, rows: Any) -> List[List[Dict[str, str]]]:
        """A package's buttons [[{"text", "command", "arg"}]] as the fronts send them: [[{"text", "data"}]], data =
        `pkg:<package>:<command>[:arg]` (64 bytes at most, Telegram's limit). A button naming a command of another
        package, or one that does not fit, is left out. {"text", "web_app": "https://…"} opens a Telegram Mini App
        (private chats only, Telegram's rule) and goes as {"text", "web_app"}."""
        out: List[List[Dict[str, str]]] = []
        for row in rows or []:
            line = []
            for b in row or []:
                if isinstance(b, dict) and b.get("web_app") is not None:
                    if web_app_url(b.get("web_app")):
                        line.append({"text": str(b.get("text") or "")[:64] or "Ilova", "web_app": str(b["web_app"])})
                    continue
                command = str((b or {}).get("command") or "").lower()
                arg = str(b.get("arg") or "")
                spec = self.chat_commands.get(command)
                data = f"pkg:{package}:{command}" + (f":{arg}" if arg else "")
                if spec is None or spec.package != package or (arg and not ARG.fullmatch(arg)) or len(data.encode()) > 64:
                    continue
                line.append({"text": str(b.get("text") or command)[:64], "data": data})
            if line:
                out.append(line)
        return out

    def reply(self, package: str, out: Any) -> Optional[Dict[str, Any]]:
        """What a chat command returned, as the fronts take it: {"text", "buttons"} and, when the package made them,
        "card": a PNG picture (bytes, card_png) the bot sends with the text as its caption, and "rich": the same answer
        as a Telegram rich message (rich_markdown: Markdown with headings, tables, details; `tg://photo?id=card` places
        the card in it), sent instead when the chat takes rich messages; "replace": True (a step of a flow of buttons) puts the answer in
        place of the message whose button was pressed, when the front can; None = nothing to say."""
        if out is None:
            return None
        if isinstance(out, str):
            return {"text": out, "buttons": []} if out.strip() else None
        if not isinstance(out, dict):
            return {"text": str(out), "buttons": []}
        text = str(out.get("text") or "")
        rows = self.buttons(package, out.get("buttons"))
        card = card_png(out.get("card"))
        if card is None and out.get("card") is not None:
            self.engine.store.audit(f"package:{package}", "card_refused", {"bytes": len(out.get("card") or b"")})
        if not (text.strip() or rows or card):
            return None
        rich = rich_markdown(out.get("rich"))
        return {"text": text, "buttons": rows, **({"card": card} if card else {}), **({"rich": rich} if rich else {}),
                **({"replace": True} if out.get("replace") is True else {})}

    def run_command(self, name: str, args: List[str]) -> Any:
        if name not in self.commands:
            raise PackageError(f"No command '{name}'. Available: {', '.join(sorted(self.commands)) or 'none'}")
        return self.commands[name](args)


def search_path(org_path: Optional[Path] = None) -> List[Path]:
    """Client packages first (env HRAPP_PACKAGES, then the bundle's packages/), then the platform's."""
    out = [Path(p) for p in os.environ.get("HRAPP_PACKAGES", "").split(os.pathsep) if p]
    if org_path is not None:
        out.append(Path(org_path).parent / "packages")
    out.append(DEFAULT_MARKETPLACE / "packages")
    return out
