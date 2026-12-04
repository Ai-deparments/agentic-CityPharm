"""Packages at run time: each installed package's provider.py gets a `register(app)` call, like a Laravel service provider.

    def register(app):
        app.migrate("CREATE TABLE IF NOT EXISTS …")          # its own tables in the company's PostgreSQL database
        @app.tool("search")                                  # implements a tool declared in package.yaml
        def search(query: str, top_k: int = 3): ...
        @app.context                                         # adds text to every agent turn (RAG, rules, …)
        def ctx(agent, task): return "…" or None
        @app.on("turn_end")                                  # events: startup, turn_start, turn_end, tool_call
        def log(**event): ...
        @app.command("ingest")                               # python -m agentco.runtime --org … --run knowledge:ingest
        def ingest(args): return "done"
        @app.schedule("daily@03:00")                         # package jobs next to the agents' schedules
        def nightly(): ...
        @app.chat_command("keldim", feature="attendance", private=True, aliases=("checkin",))
        def came(ctx): return "Aziz: keldi 08:57"            # people type /keldim (or press its button) in a chat
        @app.location(feature="attendance")                  # a location people share in a private chat with the bot
        def here(ctx): return "✅ 08:57 · Chilonzor"
        app.post(chat, "…", front="main")                    # a message to an approved group of the company, or "owner"
        app.tell(telegram_id, "…", feature="attendance")     # a private message to one person the company knows
        app.send_video(chat, path, "…", front="main")        # a video it made (video/out) to the owner, a group or a person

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

    def spend(self, cap: str, tool: str, calls: List[Dict[str, Any]]) -> List[Any]:
        """Several calls of a capability's priced tool that needs no approval (making pictures), at the same time, for
        the agent whose turn it is and under its own rules: its tools must allow it, and together they must fit in
        today's budget (Engine.spend). One answer per call."""
        return self.engine.spend(cap, tool, calls)

    def attach(self, path: str) -> bool:
        """A picture or video this package made (agentco.runtime.media.keep_file) goes with the agent's answer, as a
        generation's does (Engine.add_media). False for any other file."""
        return self.engine.add_media(path)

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
                     aliases: Tuple[str, ...] = (), help: Optional[Dict[str, str]] = None) -> Callable:
        """/<name> (and each alias) typed or pressed in a chat with the company's bot: in approved groups whose
        `features:` switch `feature` on, and with `private=True` in private chats of people in `people:`. A name the
        fronts use, an installed department or a persona, or another package's command is refused."""
        names = [str(n).lower() for n in (name, *aliases)]
        org = self.hub.engine.org
        taken = set(org.get("departments") or {}) | {str(a.get("persona") or "").lower()
                                                      for a in (org.get("agents") or {}).values()}
        for n in names:
            if not COMMAND.fullmatch(n) or n in RESERVED_COMMANDS or n in taken or n in self.hub.chat_commands:
                raise PackageError(f"package {self.id}: chat command '/{n}' is not a free command name")
        if feature is not None and not FEATURE.fullmatch(feature):
            raise PackageError(f"package {self.id}: '{feature}' is not a feature name")

        def deco(fn):
            spec = ChatCommand(self.id, names[0], fn, feature, bool(private), dict(help or {}))
            for n in names:
                self.hub.chat_commands[n] = spec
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
        knows who may use that bot (CompanyAPI.person and may_use: `people:`, or the staff list with a role) and, with
        `feature`, to whom it applies (CompanyAPI.has_feature). Telegram delivers it only to someone who has opened
        the bot. Buttons as a chat command returns them. True when it went; a refusal or a failure is audited (to
        whom, never the text)."""
        api = self.hub.api
        who = str(telegram_id).strip()
        person = api.person(telegram_id=int(who)) if api is not None and who.isdigit() else None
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
             buttons: Optional[List[List[Dict[str, Any]]]] = None) -> bool:
        """A message from this package to "owner" or to one of the company's approved groups (company.yaml `groups:`,
        or a group linked in the setup), through the bot (`front`) that is in it. Any other chat is refused. Buttons
        as a chat command returns them. True when it went; refusals and failures are audited, never raised."""
        chat = str(chat).strip()
        front = front or "main"
        if chat != "owner" and not any(g["chat"] == chat and g["front"] == front for g in self.hub.company_groups()):
            self.log("post_denied", {"chat": chat, "front": front})
            return False
        rows = self.hub.buttons(self.id, buttons)
        sender = self.hub.senders.get(front)
        try:
            if sender is not None:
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

    def send_video(self, chat: Any, path: Any, text: str = "", front: str = "main") -> bool:
        """A video this package made, sent as the file itself with `text` as its caption: only a file straight inside
        the company's video/out (media.studio_kind), and only to "owner", to one of the company's approved groups
        through the bot in it (as post) or to a person the company knows who may use that bot (as tell). When the video
        cannot go, the text goes alone the same way. True when the video went; refusals and failures are audited."""
        from .media import studio_kind
        chat, front, api = str(chat).strip(), front or "main", self.hub.api
        group = any(g["chat"] == chat and g["front"] == front for g in self.hub.company_groups())
        person = None
        if chat != "owner" and not group:
            person = api.person(telegram_id=int(chat)) if api is not None and chat.isdigit() else None
            if person is None or not api.may_use(front, person):
                self.log("video_denied", {"chat": chat, "front": front})
                return False
        sender = self.hub.videos.get(front)
        went = False
        if studio_kind(str(path), self.company_dir) != "video":
            self.log("video_denied", {"chat": chat, "front": front, "why": "not a video in video/out"})
        elif sender is None:
            self.log("video_failed", {"chat": chat, "front": front, "error": "that bot is not running"})
        else:
            try:
                went = bool(sender(chat, str(path), text))
            except Exception as exc:  # noqa: BLE001 — the file or the network: the text still goes
                self.log("video_failed", {"chat": chat, "front": front, "error": f"{type(exc).__name__}: {str(exc)[:200]}"})
        if went:
            self.log("video_sent", {"chat": chat, "front": front, "file": Path(str(path)).name})
            return True
        if text:
            self.tell(chat, text, front=front) if person is not None else self.post(chat, text, front=front)
        return False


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
        self.locations: List[LocationHandler] = []               # who takes shared locations (App.location)
        self.api = None                                          # the company's CompanyAPI (runtime/api.py sets it)
        # front id → send(chat, text, buttons): each running bot registers itself (runtime/__main__.py) so a package's
        # post reaches a group through the bot that is in it; buttons as [[{"text", "data"}]]
        self.senders: Dict[str, Callable[[str, str, List[List[Dict[str, str]]]], None]] = {}
        # front id → send_video(chat, path, text): the same bots' videos a package made (App.send_video); True = it went
        self.videos: Dict[str, Callable[..., bool]] = {}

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
            spec = importlib.util.spec_from_file_location(f"agentco_pkg_{pid.replace('-', '_')}", path / pkg["provider"])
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
        package, or one that does not fit, is left out."""
        out: List[List[Dict[str, str]]] = []
        for row in rows or []:
            line = []
            for b in row or []:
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
        """What a chat command returned, as the fronts take it: {"text", "buttons"}; None = nothing to say."""
        if out is None:
            return None
        if isinstance(out, str):
            return {"text": out, "buttons": []} if out.strip() else None
        if not isinstance(out, dict):
            return {"text": str(out), "buttons": []}
        text = str(out.get("text") or "")
        rows = self.buttons(package, out.get("buttons"))
        return {"text": text, "buttons": rows} if text.strip() or rows else None

    def run_command(self, name: str, args: List[str]) -> Any:
        if name not in self.commands:
            raise PackageError(f"No command '{name}'. Available: {', '.join(sorted(self.commands)) or 'none'}")
        return self.commands[name](args)


def search_path(org_path: Optional[Path] = None) -> List[Path]:
    """Client packages first (env AGENTCO_PACKAGES, then the bundle's packages/), then the platform's."""
    out = [Path(p) for p in os.environ.get("AGENTCO_PACKAGES", "").split(os.pathsep) if p]
    if org_path is not None:
        out.append(Path(org_path).parent / "packages")
    out.append(DEFAULT_MARKETPLACE / "packages")
    return out
