"""The one API every front uses: Telegram bots, the HTTP API, and any front added later (WhatsApp, a web chat, …).

A front never calls the engine directly. It asks CompanyAPI, which decides in code:
- who may use the front: people in company.yaml `people:`, and staff (the Staff page) who hold a role (company.yaml
  `roles:`, agentco/roles.py: a person's rights are their entry's and their roles' together), the front's `access`
  (members | owner) and a person's own `fronts` list (someone invited through the HR bot can use only the HR bot);
- whom a person may ask: their `can_ask` (departments, agents or "*"; asking a manager includes the team under them),
  within the front's `reach`; someone whose roles give no agent at all (e.g. "Xodim") gets a short note of what they can
  use instead (no_agents_note). The same limit follows the work: an agent working for that person can delegate, notify
  and recall only within it (Engine.allowed), so asking one agent never opens the others;
- who answers by default (the front's `entry`, or the person's own department when they may not ask the entry);
- who may decide an approval (the owner, "*", or an approver for the department of the agent that asked; money never
  the person who asked for it, and above company.yaml approvals.owner_above_uzs the owner alone) and who is told of it
  (the person who asked, when they may decide it; else that department's own approvers: approval_audience); approving
  waits while the company is frozen (docs/permissions.md → Freeze; the owner's /freeze: freeze);
- which Telegram groups the company approved, and the one department each works with: there, everyone (the owner
  included) may ask only that department; a group not approved gets nothing (company.yaml `groups:`, agentco/groups.py);
- which agents take voice messages (company.yaml `voice:`), turning one into text through the `speech` connector,
  and saying the answer as a voice message through the `tts` connector (voice.answer: voice);
- where a package's chat command works (chat_command): approved groups whose `features:` switch it on, and private
  chats of people who may use the front when the package allows it — for someone who holds roles, only when one of
  them gives the command's feature (has_feature);
- which package hears a location someone shares in a private chat (location): only from a person who may use the
  front, only packages whose feature applies to them; the position is handed over in memory and kept nowhere here.
So a new front only translates messages to and from its app. See docs/fronts.md, docs/permissions.md, docs/voice.md.
"""

from __future__ import annotations

import json
import os
import re
import secrets
import threading
import time
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple, Union

import yaml

from ..setup_text import MESSAGES
from ..who import everyone as _everyone
from ..who import find_agents
from . import clock
from .conversations import ChatRef, SenderRef


# Questions a front answers at once when company.yaml does not say (`fronts: <id>: concurrency:`). With an API key the
# work is waiting for the model, so many can wait together (docs/load-testing.md); the subscription runs a `claude`
# process per answer, which a small server cannot have many of.
DEFAULT_CONCURRENCY = {"anthropic": 16, "claude-code": 4}
# Routing (company.yaml llm.routing, docs/architecture.md → Routing): a question nobody named an agent for goes straight
# to the one agent whose work it is, picked by one short model call, instead of down the org tree from the entry.
ROUTE_MODEL = "claude-haiku-5-5"   # picking one agent from a list: the cheapest, fastest model does it
ROUTE_STICKY = 30 * 60        # seconds a chat's follow-ups are offered to the agent that answered it last
ROUTE_PROMPT = (
    "You pick which agent of {company} answers a person's message. Agents (id — name, department: role · systems):\n"
    "{agents}\n\n"
    "Reply with exactly one agent id from the list, nothing else. Pick the one agent whose work covers the whole "
    "message. Reply {entry} when the message needs several departments, is a greeting or small talk, is about the "
    "company as a whole, or you are not sure.{last}")


def _base(agent_id: Any) -> str:
    """An agent's id without its copy number ("savdo.seller#2" → "savdo.seller"): approvals given for one agent
    reach all its copies."""
    return str(agent_id or "").split("#", 1)[0]


class FrontError(Exception):
    """A refusal a front shows to the person. code: access | reach | forbidden | who | owner_only | invite |
    approval_missing | approval_denied | voice_off | voice_none | voice_too_long | voice_unavailable | voice_failed |
    voice_empty | group (a group not approved) | group_denied | group_missing | feature_off | private_off |
    feature_none | package_error (a package's chat command, chat_command) | no_agents (their roles reach no agent) |
    language (/til: a language the bot does not speak, or the choice could not be saved) | frozen (an approval while the
    company is frozen: docs/permissions.md → Freeze)."""

    def __init__(self, message: str, code: str, agent: Optional[str] = None):
        super().__init__(message)
        self.code = code
        self.agent = agent              # reach / forbidden: the agent that was asked for


class CompanyAPI:
    def __init__(self, engine, company_dir: Optional[Path] = None, owner_chat: Optional[str] = None):
        self.engine = engine
        self.org = engine.org
        self.company_dir = Path(company_dir) if company_dir else None
        self.owner_chat = owner_chat
        self.fronts: Dict[str, Dict[str, Any]] = dict(self.org.get("fronts") or {})
        if not self.fronts:                      # an org.json from before fronts: its one bot is the main front
            env = (self.org.get("channels") or {}).get("telegram_bot_env", "TELEGRAM_BOT_TOKEN")
            self.fronts["main"] = {"id": "main", "type": "telegram", "label": "Main bot", "entry": None, "reach": ["*"],
                                   "access": "members", "token_env": env}
        self._people: List[Dict[str, Any]] = list(self.org.get("people") or [])
        self._groups: List[Dict[str, Any]] = []      # company.yaml `groups:` (docs/fronts.md → Groups)
        from ..roles import listed as listed_roles
        self._roles: Dict[str, Dict[str, Any]] = listed_roles({"roles": self.org.get("roles") or {}})   # `roles:`
        self._people_mtime: Optional[tuple] = None                 # companyfile.mtime: both files
        self._lock = threading.Lock()
        self._local = threading.local()          # the answer this thread recorded last (take_answer)
        self._routed: Dict[Tuple[str, str], Tuple[str, float, str]] = {}   # a chat's last routed agent (route)
        lang = self.org.get("language", "uz")
        self.lang = lang if lang in ("uz", "ru", "en") else "en"
        hub = getattr(engine, "hub", None)
        if hub is not None and getattr(hub, "api", None) is None:
            hub.api = self                       # a package's private message (App.tell) checks people through it

    def say(self, key: str, **kw: Any) -> str:
        """A platform message in the language of the person being answered (their /til choice), else the company's."""
        return MESSAGES[key][self.engine.reader_lang()].format(**kw)

    LANGUAGE_NAMES = {"uz": "Uzbek", "ru": "Russian", "en": "English"}

    def language_of(self, person: Optional[Dict[str, Any]]) -> str:
        """The language a person chose for this bot (/til), else the company's."""
        chosen = (person or {}).get("language")
        return chosen if chosen in self.LANGUAGE_NAMES else (self.lang if self.lang in self.LANGUAGE_NAMES else "en")

    def set_language(self, fid: str, person: Optional[Dict[str, Any]], language: str) -> Dict[str, Any]:
        """A person's own choice of the bot's language (uz | ru | en), kept in company.yaml `people:` — or, for someone
        known only through the staff list, on their record there (employees.language, the Staff page shows it): the
        bot's replies, reminders and check-in messages use it from now on."""
        from ..people import set_language
        if not person or not self.may_use(fid, person):
            raise FrontError(self.say("no_access"), "access")
        if language not in self.LANGUAGE_NAMES:
            raise FrontError(self.say("lang_choose"), "language")
        if person.get("source") == "staff":
            from ..apps.staff.models import Employee
            store = self.engine.store
            try:
                with store.using():
                    row = store.manager(Employee).set_language(int(person["employee"]), language)
            except Exception:  # noqa: BLE001 — the database away: nothing changed, the person is told
                row = None
            if row is None:
                raise FrontError(self.say("error"), "language")
            store.audit(person["name"], "staff.language", {"employee": row["id"], "language": language, "front": fid})
            return {**person, "language": language}
        changed = set_language(self.company_dir, str(person.get("telegram_id") or person["name"]), language)
        self.engine.store.audit(person["name"], "people.language", {"language": language, "front": fid})
        self._people_mtime = None                         # read again now, not on the next change of the file
        return changed

    def reader_language(self, person: Optional[Dict[str, Any]], user: Optional[Dict[str, Any]] = None) -> Optional[str]:
        """The language one message is answered in: the person's /til choice, else — for someone known only through
        the staff list — their Telegram app's language when the bot speaks it, else the company's (None: no person)."""
        if not person:
            return None
        if not person.get("language") and person.get("source") == "staff":
            code = str((user or {}).get("language_code") or "")[:2]
            if code in self.LANGUAGE_NAMES:
                return code
        return self.language_of(person)

    def licensed(self, agent: Optional[str] = None) -> None:
        """Raise FrontError with the person's message when the company's license stops this (docs/licenses.md)."""
        from ..licensing import STOP_CODES, LicenseStop, message
        try:
            self.engine.license.check(agent)
        except LicenseStop as exc:
            raise FrontError(message(STOP_CODES[exc.code], self.lang, exc.values), "license") from None

    # ---------------------------------------------------------------- agents
    def find(self, item: str) -> List[str]:
        """Agents one `can_ask` / `reach` item names: an agent id, a department (all of it), a persona, or a short id
        (`contracts`, `category-buyer` = every copy)."""
        return find_agents(self.engine.agents, item)

    def team(self, agent_id: str) -> Set[str]:
        """The agent and everyone under it: asking a manager includes the people who work for them."""
        out, todo = set(), [agent_id]
        while todo:
            a = todo.pop()
            if a in out or a not in self.engine.agents:
                continue
            out.add(a)
            todo += [b for b, v in self.engine.agents.items() if v.get("reports_to") == a]
        return out

    def expand(self, items: Iterable[str]) -> Set[str]:
        out: Set[str] = set()
        for item in items:
            for a in self.find(item):
                out |= self.team(a)
        return out

    @staticmethod
    def everyone(spec: Any) -> bool:
        return _everyone(spec)

    # ---------------------------------------------------------------- fronts
    def front(self, fid: str) -> Dict[str, Any]:
        if fid not in self.fronts:
            raise FrontError(f"no front '{fid}'", "who")
        return self.fronts[fid]

    def concurrency(self, fid: str) -> int:
        """How many of this front's questions are answered at once (the rest wait in line, or get "busy" on an API)."""
        given = self.front(fid).get("concurrency")
        if given:
            return int(given)
        return DEFAULT_CONCURRENCY.get(str((self.org.get("llm") or {}).get("provider") or "anthropic"), 16)

    def entry(self, fid: str) -> str:
        """Who answers on this front when nobody is named (before a person's own limits)."""
        entry = self.front(fid).get("entry")
        return entry if entry in self.engine.agents else self.engine.entry_agent()

    def _reach(self, fid: str) -> List[str]:
        return list(self.front(fid).get("reach") or ["*"])

    def reach(self, fid: str) -> List[str]:
        """The agents that can be asked through this front."""
        reach = self._reach(fid)
        return list(self.engine.agents) if "*" in reach else [a for a in reach if a in self.engine.agents]

    def can_reach(self, fid: str, agent_id: str) -> bool:
        reach = self._reach(fid)
        return agent_id in self.engine.agents and ("*" in reach or agent_id in reach)

    def departments(self, fid: str, allowed: Optional[Set[str]] = None) -> List[str]:
        """Departments whose head can be asked here (by this person, when `allowed` is given): for menus and help."""
        out = []
        for dept in self.org["departments"]:
            head = self.engine.head_of(dept)
            if head and self.can_reach(fid, head) and (allowed is None or head in allowed):
                out.append(dept)
        return out

    # ---------------------------------------------------------------- people (company.yaml is the source of truth)
    def _reload(self) -> None:
        """`people:`, `groups:` and `roles:` (company.private.yaml, else company.yaml), read again when either file
        changes, so invites, removals, permission changes and groups approved or blocked apply without a restart."""
        from .. import companyfile
        from ..groups import listed as listed_groups
        path = self.company_dir / "company.yaml" if self.company_dir else None
        if path and path.exists():
            mtime = companyfile.mtime(path)
            if mtime is None:
                return
            if mtime != self._people_mtime:
                try:
                    data = companyfile.load(path)
                except (OSError, yaml.YAMLError):
                    data = None
                if isinstance(data, dict):
                    from ..roles import listed as listed_roles
                    with self._lock:
                        self._people, self._groups = list(data.get("people") or []), listed_groups(data)
                        self._roles = listed_roles(data)
                        self._people_mtime = mtime

    def people(self) -> List[Dict[str, Any]]:
        """company.yaml `people:` (see _reload)."""
        self._reload()
        return self._people

    def reload_people(self) -> None:
        self._people_mtime = None

    def roles(self) -> Dict[str, Dict[str, Any]]:
        """company.yaml `roles:` (agentco/roles.py: {id: {name, can_ask, approver_for, features}}), see _reload."""
        self._reload()
        return self._roles

    # ---------------------------------------------------------------- Telegram groups (docs/fronts.md → Groups)
    def groups(self) -> List[Dict[str, Any]]:
        """company.yaml `groups:` (see _reload): every group a bot was added to, with its status and department."""
        self._reload()
        return self._groups

    def _linked(self, fid: str) -> Dict[str, Dict[str, Any]]:
        """The chats linked in the terminal setup (a department's or an agent's telegram_chat) that this front reaches:
        chat → {department, agent}. An agent's own link wins over its department's."""
        out: Dict[str, Dict[str, Any]] = {}
        depts = self.org["departments"]
        for dept_id, d in depts.items():
            head = self.engine.head_of(dept_id) if d.get("telegram_chat") else None
            if head and self.can_reach(fid, head):
                out[str(d["telegram_chat"]).strip()] = {"department": dept_id, "agent": None}
        for aid, a in self.engine.agents.items():
            chat = str(a.get("telegram_chat") or "").strip()
            inherited = str((depts.get(a.get("department")) or {}).get("telegram_chat") or "").strip()
            if chat and chat != inherited and self.can_reach(fid, aid):   # its own link, not its department's
                out[chat] = {"department": a.get("department"), "agent": aid}
        return out

    def group(self, fid: str, chat: Any) -> Optional[Dict[str, Any]]:
        """What the company decided about one chat on this front: its `groups:` entry ({chat, title, front, status,
        department, agent, …, source: "groups"}), else its setup link (approved, source "setup"), else None (a group
        the company has not seen)."""
        from ..groups import find
        chat = str(chat).strip()
        entry = find(self.groups(), chat, fid)
        if entry is not None:
            return {**entry, "source": "groups"}
        link = self._linked(fid).get(chat)
        if link is not None:
            return {"chat": chat, "front": fid, "title": "", "status": "approved", **link, "source": "setup"}
        return None

    def group_agent(self, fid: str, chat: Any) -> Optional[str]:
        """Who answers in an approved group: its agent (one of its department's), else the department's head — when
        installed and reachable through this front. None: the bot stays silent there (not approved, or nobody there)."""
        g = self.group(fid, chat)
        if not g or g.get("status") != "approved":
            return None
        dept = g.get("department")
        agent = g.get("agent")
        if not (agent in self.engine.agents and self.engine.agents[agent].get("department") == dept):
            agent = self.engine.head_of(dept) if dept in self.org["departments"] else None
        return agent if agent and self.can_reach(fid, agent) else None

    def group_scope(self, fid: str, chat: Any) -> Set[str]:
        """Whom anyone may ask in an approved group: its department (with the teams under its agents), within the
        front's reach — the same for everyone there, the owner included. Raises FrontError("group") when the group is
        not approved or reaches nobody."""
        g = self.group(fid, chat)
        if not g or g.get("status") != "approved" or not self.group_agent(fid, chat):
            raise FrontError(self.say("group_closed"), "group")
        scope = {a for a in self.expand([g["department"]]) if self.can_reach(fid, a)}
        if not scope:
            raise FrontError(self.say("group_closed"), "group")
        return scope

    def group_department(self, fid: str, chat: Any) -> str:
        """The name of the department a group works with, as people read it ("HR")."""
        g = self.group(fid, chat) or {}
        return str((self.org["departments"].get(g.get("department") or "") or {}).get("name") or g.get("department") or "")

    @staticmethod
    def telegram_name(user: Dict[str, Any]) -> str:
        """A Telegram account as the Groups page shows who added the bot: "Aziz Karimov (@aziz_k) · 111"."""
        name = " ".join(str(x) for x in (user.get("first_name"), user.get("last_name")) if x)
        handle = f"@{user['username']}" if user.get("username") else ""
        shown = f"{name} ({handle})" if name and handle else (name or handle)
        return " · ".join(x for x in (shown, str(user["id"]) if user.get("id") is not None else "") if x)

    def group_seen(self, fid: str, chat: Dict[str, Any], user: Dict[str, Any], joined: bool = False) -> Optional[Dict[str, Any]]:
        """A group this front's bot is in, as Telegram showed it: one the company has not seen yet (or that the bot
        had left, or — `joined` — that it was just added to again) is listed as pending in company.yaml `groups:`, and
        its entry is returned: the front then says once in the group that it waits, and tells the owner. None when
        nothing is new (approved, blocked, already waiting, linked in the setup), or company.yaml cannot be written."""
        from ..groups import add_pending
        if self.company_dir is None:
            return None
        chat_id = str(chat.get("id")).strip()
        g = self.group(fid, chat_id)
        if g is not None and (g["source"] == "setup" or g["status"] in ("approved", "blocked")
                              or (g["status"] == "pending" and not joined)):
            return None
        try:
            entry, new = add_pending(self.company_dir, chat_id, title=str(chat.get("title") or ""), front=fid,
                                     added_by=self.telegram_name(user), again=joined)
        except Exception as exc:  # noqa: BLE001 — company.yaml not writable: the group simply stays silent
            print(f"groups: {chat_id} not listed ({type(exc).__name__})", flush=True)
            return None
        self.reload_people()
        if new:
            self.engine.store.audit(f"front:{fid}", "people.group_added", {"chat": chat_id, "title": entry.get("title"),
                                                                          "front": fid, "by": user.get("id")})
        return entry if new else None

    def group_left(self, fid: str, chat: Any) -> None:
        """The bot was removed from a group (or left it): it is `left` until someone adds the bot again."""
        from ..groups import left
        if self.company_dir is None:
            return
        g = self.group(fid, chat)
        if g is None or g["source"] != "groups" or g["status"] in ("blocked", "left"):
            return
        try:
            left(self.company_dir, str(chat), fid)
        except Exception:  # noqa: BLE001
            return
        self.reload_people()
        self.engine.store.audit(f"front:{fid}", "people.group_left", {"chat": str(chat), "front": fid})

    def group_moved(self, fid: str, old: Any, new: Any, title: str = "") -> None:
        """A group became a supergroup (a new chat id): what the company decided about it moves with it."""
        from ..groups import moved
        g = self.group(fid, old)
        if self.company_dir is None or g is None:
            return
        try:
            done = moved(self.company_dir, str(old), str(new), fid, title,
                         link={"department": g.get("department"), "agent": g.get("agent")} if g["source"] == "setup" else None)
        except Exception:  # noqa: BLE001
            return
        self.reload_people()
        if done:
            self.engine.store.audit(f"front:{fid}", "people.group_moved", {"chat": str(old), "to": str(new), "front": fid})

    def group_retitled(self, fid: str, chat: Any, title: str) -> None:
        from ..groups import retitle
        g = self.group(fid, chat)
        if self.company_dir is None or g is None or g["source"] != "groups":
            return
        try:
            retitle(self.company_dir, str(chat), title, fid)
        except Exception:  # noqa: BLE001
            return
        self.reload_people()

    def may_manage_groups(self, person: Optional[Dict[str, Any]]) -> bool:
        """Who may approve or block a group from Telegram: the owner (on the web pages: `people.manage`)."""
        return bool(person and person.get("owner"))

    def decide_group(self, fid: str, person: Optional[Dict[str, Any]], chat: Any, department: Optional[str] = None,
                     block: bool = False) -> Dict[str, Any]:
        """The owner's button under the notice of a new group: approve it for one department, or block it. Checked like
        any decision; the change goes into company.yaml and the audit (`people.group_approved` / `people.group_blocked`).
        Returns the group as it is now."""
        from ..groups import GroupError
        from ..groups import approve as approve_group
        from ..groups import block as block_group
        if not self.may_manage_groups(person) or self.company_dir is None:
            raise FrontError(self.say("group_denied"), "group_denied")
        chat = str(chat).strip()
        g = self.group(fid, chat)
        if g is None:
            raise FrontError(self.say("group_missing"), "group_missing")
        try:
            if block:
                done = block_group(self.company_dir, chat, fid, title=g.get("title") or "")
                kind = "people.group_blocked"
            else:
                if department not in self.departments(fid):
                    raise FrontError(self.say("group_missing"), "group_missing")
                done = approve_group(self.company_dir, chat, str(department), front=fid, title=g.get("title") or None)
                kind = "people.group_approved"
        except GroupError:
            raise FrontError(self.say("group_missing"), "group_missing") from None
        self.reload_people()
        self.engine.store.audit(person["name"], kind, {"chat": chat, "title": done.get("title"), "front": fid,
                                                       "department": done.get("department"), "via": "telegram"})
        return {**done, "source": "groups"}

    # ---------------------------------------------------------------- packages' chat commands (runtime/packages.py)
    def chat_command(self, fid: str, text: str, user: Dict[str, Any], person: Optional[Dict[str, Any]], chat: Any,
                     private: bool, package: Optional[str] = None, button: bool = False) -> Optional[Dict[str, Any]]:
        """A package's chat command (App.chat_command), typed or pressed in a chat with this front's bot, run only
        where the company allows it: in an approved group whose `features:` switch the command's feature on (anyone
        there: marks are kept by Telegram account), or — when the package allows it — in a private chat with a person
        who may use this front (someone who holds roles: only when one of them gives the command's feature). None: not
        a package command (the front goes on as usual; `package`, from a button, must be the command's own). Raises
        FrontError: feature_off | private_off | feature_none | access (a group of an owner-only bot) | license |
        package_error.
        Returns {"text", "buttons": [[{"text", "data"}]]} (data: what a press sends back; both empty: nothing to say).
        Audited (`package.command`): the package, the command, the chat, who (Telegram id and member name) — never
        what was written after the command."""
        from ..groups import feature_on
        m = re.match(r"^/([A-Za-z0-9_]{1,32})(?:@\w+)?(?:\s+(.*))?$", str(text or "").strip(), re.S)
        hub = getattr(self.engine, "hub", None)
        spec = hub.chat_commands.get(m.group(1).lower()) if m and hub is not None else None
        if spec is None or (package is not None and spec.package != package):
            return None
        chat = str(chat).strip()
        group, settings = None, {}
        if private:
            if not spec.private or person is None or not self.may_use(fid, person):
                raise FrontError(self.say("pkg_private_off"), "private_off")
            if spec.feature and not self.has_feature(person, spec.feature):     # their roles do not give it
                raise FrontError(self.say("pkg_feature_none"), "feature_none")
        else:
            group = self.group(fid, chat)
            if group is None or group.get("status") != "approved" or not self.group_agent(fid, chat):
                return None                                      # a group not approved: the front stays silent
            settings = feature_on(group, spec.feature) if spec.feature else None
            if settings is None:
                raise FrontError(self.say("pkg_feature_off"), "feature_off")
            if self.front(fid).get("access") != "members" and not (person or {}).get("owner"):
                raise FrontError(self.say("no_access"), "access")      # an owner-only bot vouches for nobody else
        self.licensed()
        name = " ".join(str(x) for x in (user.get("first_name"), user.get("last_name")) if x) or user.get("username")
        ctx = {"person": person, "name": str((person or {}).get("name") or name or user.get("id")),
               "telegram_id": user.get("id"), "username": user.get("username"), "telegram_name": str(name or ""),
               "chat": chat, "chat_kind": "private" if private else "group",
               "group": {k: group.get(k) for k in ("chat", "title", "front", "department", "agent", "features")} if group else None,
               "settings": settings, "front": fid, "lang": self.engine.reader_lang(), "command": spec.name,
               "arg": (m.group(2) or "").strip(), "button": bool(button)}
        detail = {"package": spec.package, "command": spec.name, "chat": chat, "chat_kind": ctx["chat_kind"],
                  "by": user.get("id"), "person": (person or {}).get("name"), "button": bool(button)}
        try:
            out = hub.reply(spec.package, spec.fn(ctx))
        except Exception as exc:  # noqa: BLE001 — a broken package never breaks the chat: a short note, the reason audited
            self.engine.store.audit(f"front:{fid}", "package.command_error",
                                    {**detail, "error": f"{type(exc).__name__}: {str(exc)[:200]}"})
            raise FrontError(self.say("pkg_error"), "package_error") from None
        self.engine.store.audit(f"front:{fid}", "package.command", detail)
        return out or {"text": "", "buttons": []}                # done, nothing to say

    def location(self, fid: str, user: Dict[str, Any], person: Optional[Dict[str, Any]], chat: Any,
                 place: Dict[str, Any], edited: bool = False, forwarded: bool = False,
                 sent: Any = None) -> Optional[Dict[str, Any]]:
        """A location someone shared with this front's bot in a private chat — a one-time location, or a live location
        and each update of it (`edited`) — handed to the packages that take positions (App.location): only for a person
        who may use this front, and to a package with a feature only when it applies to them (has_feature). `place` is
        Telegram's Location (latitude, longitude, horizontal_accuracy, live_period); `sent`: Telegram's Unix time of
        it. Returns the first package's reply ({"text", "buttons"}) or None. The position is passed in memory only:
        never journaled, logged or audited here. Raises FrontError: license | package_error (never for an update:
        a broken package is audited once per update, without the position, and the chat stays quiet)."""
        hub = getattr(self.engine, "hub", None)
        if hub is None or not hub.locations or person is None or not self.may_use(fid, person):
            return None
        handlers = [h for h in hub.locations if not h.feature or self.has_feature(person, h.feature)]
        if not handlers:
            return None
        self.licensed()

        def number(value: Any) -> Optional[float]:
            try:
                out = float(value)
            except (TypeError, ValueError):
                return None
            return out if out == out else None

        lat, lon = number(place.get("latitude")), number(place.get("longitude"))
        if lat is not None and not -90 <= lat <= 90 or lon is not None and not -180 <= lon <= 180:
            lat = lon = None
        try:
            from datetime import datetime, timezone
            from .clock import local
            at = local(datetime.fromtimestamp(int(sent), timezone.utc)) if sent is not None else None
        except (TypeError, ValueError, OverflowError, OSError):
            at = None
        accuracy = number(place.get("horizontal_accuracy"))
        name = " ".join(str(x) for x in (user.get("first_name"), user.get("last_name")) if x) or user.get("username")
        ctx = {"person": person, "name": str(person.get("name") or name or user.get("id")), "telegram_id": user.get("id"),
               "username": user.get("username"), "telegram_name": str(name or ""), "chat": str(chat).strip(),
               "chat_kind": "private", "group": None, "settings": {}, "front": fid, "lang": self.engine.reader_lang(),
               "command": None, "arg": "", "button": False,
               "location": {"latitude": lat, "longitude": lon, "accuracy": accuracy if accuracy is None or accuracy >= 0 else None,
                            "live": bool(number(place.get("live_period"))), "edited": bool(edited),
                            "forwarded": bool(forwarded), "at": at}}
        for h in handlers:
            try:
                out = hub.reply(h.package, h.fn(ctx))
            except Exception as exc:  # noqa: BLE001 — a broken package never breaks the chat
                self.engine.store.audit(f"front:{fid}", "package.location_error",
                                        {"package": h.package, "by": user.get("id"), "edited": bool(edited),
                                         "error": type(exc).__name__})     # its message could carry the position
                if edited:
                    return None
                raise FrontError(self.say("pkg_error"), "package_error") from None
            if out:
                return out
        return None

    def saw(self, fid: str, user: Dict[str, Any]) -> None:
        """A private message from this Telegram account (`from`) to front `fid`, with access or not: the Bot users page
        lists who wrote (conversations.Contacts), so the owner gives access to the right account. Never what they wrote,
        and never a reason for the message to go unanswered."""
        from .conversations import Contacts
        try:
            Contacts(self.engine.store).saw(fid, user)
        except Exception as exc:  # noqa: BLE001 — a database from before migration 0008, or busy: the answer matters more
            print(f"contacts: not recorded ({type(exc).__name__})", flush=True)

    def waiting_note(self, user: Dict[str, Any]) -> Optional[str]:
        """What the bot says to someone outside the company who writes to it in private: their request reached the
        company (the Bot users page) and they will be told when they have access — at most once a day, never once the
        owner hid them, in their Telegram language when the bot speaks it. None = stay silent. Nothing they write
        reaches an agent."""
        from .conversations import Contacts
        try:
            if user.get("id") is None or not Contacts(self.engine.store).tell_waiting(int(user["id"])):
                return None
        except Exception:  # noqa: BLE001 — without the record, silence (as before migration 0008)
            return None
        lang = str(user.get("language_code") or "")[:2]
        words = MESSAGES["access_waiting"]
        text = words.get(lang) or words.get(self.org.get("language", "uz")) or words["en"]
        return text.format(company=(self.org.get("company") or {}).get("name") or "")

    def person(self, telegram_id: Optional[int] = None, name: Optional[str] = None) -> Optional[Dict[str, Any]]:
        """A person by Telegram id, or by name / Telegram id written as text (as an app sends it): their `people:`
        entry together with the employee bound to that Telegram account on the staff list, with the rights of every
        role either holds (agentco/roles.py effective; employee id and branch carried). Someone on the staff list who
        holds a role is a person even without an entry; binding alone is not. A company without `roles:` reads no staff
        list here: everyone is exactly their entry. A hand-edited entry with a broken id matches nobody instead of
        breaking every message."""
        listed = self.people()
        entry: Optional[Dict[str, Any]] = None
        if telegram_id is not None:
            key = str(telegram_id).strip()
            entry = next((p for p in listed if str(p.get("telegram_id") or "").strip() == key and key), None)
        elif name:
            key = str(name).strip().lower()
            found = [p for p in listed if str(p.get("name", "")).strip().lower() == key or str(p.get("telegram_id") or "") == key]
            entry = found[0] if len(found) == 1 else None
            if entry is None:
                return None
            telegram_id = entry.get("telegram_id")
        else:
            return None
        defs = self.roles()
        if not defs:
            return entry
        from ..roles import effective
        return effective(entry, self._employee(telegram_id), defs)

    def _employee(self, telegram_id: Any) -> Optional[Dict[str, Any]]:
        """The employee working here whose bound Telegram account this is (the staff list), or None — also when the
        database cannot say (the person keeps their `people:` entry alone)."""
        try:
            tid = int(str(telegram_id).strip())
        except (TypeError, ValueError):
            return None
        from ..apps.staff.models import Employee
        store = self.engine.store
        try:
            with store.using():
                row = store.manager(Employee).bound_to(tid)
        except Exception:  # noqa: BLE001 — a database from before the staff list, or away: the entry alone decides
            return None
        return row if row and row.get("status") == "active" else None

    def has_feature(self, person: Optional[Dict[str, Any]], feature: str) -> bool:
        """Whether a package's feature (`attendance` …) applies to this person in a private chat: the owner always;
        someone who holds roles only when one of them gives it; someone with no role keeps the rule from before roles
        (the package's own setting decides)."""
        if not person:
            return False
        if person.get("owner"):
            return True
        if not person.get("roles"):
            return person.get("source") != "staff"
        return feature in (person.get("features") or [])

    def own_commands(self, fid: str, person: Optional[Dict[str, Any]]) -> List[Any]:
        """The packages' chat commands this person can use in a private chat with this front's bot (one per command,
        aliases left out): the commands that work in private chats and whose feature their roles give. [] for someone
        with no role (their menu stays as it was)."""
        hub = getattr(self.engine, "hub", None)
        if not person or not person.get("roles") or hub is None or not self.may_use(fid, person):
            return []
        out, seen = [], set()
        for spec in hub.chat_commands.values():
            if spec.name in seen or not spec.private or (spec.feature and not self.has_feature(person, spec.feature)):
                continue
            seen.add(spec.name)
            out.append(spec)
        return out

    def no_agents_note(self, fid: str, person: Optional[Dict[str, Any]]) -> str:
        """What the bot says to someone who may use this front but whose access reaches no agent (roles that give only
        features, like "Xodim"): what they can use here instead, and that the agents are for those the company gave
        them to — in the reader's language."""
        lang = self.engine.reader_lang()
        lines = [f"/{c.name} — {c.help.get(lang) or c.help.get('en') or c.name}" for c in self.own_commands(fid, person)]
        if (person or {}).get("approver_for"):
            lines.append(self.say("no_agents_approvals"))
        if not lines:
            return self.say("no_agents_nothing")
        return self.say("no_agents", commands="\n".join(lines))

    def may_use(self, fid: str, person: Optional[Dict[str, Any]]) -> bool:
        if not person:
            return False
        if person.get("owner"):
            return True
        if self.front(fid).get("access") == "owner":
            return False
        allowed = person.get("fronts")
        return allowed is None or fid in allowed

    def users(self, fid: str) -> List[Dict[str, Any]]:
        return [p for p in self.people() if self.may_use(fid, p)]

    def acting(self, fid: str, person: Optional[Dict[str, Any]]) -> None:
        """An app on an API front says whom it acts for, and only the company decides whom it may: the front's
        `acts_for` ("*" = everyone who may use it), the owner only with `as_owner`. Raises FrontError(…, "acts_for").
        A Telegram front knows who writes, so it needs no such list."""
        front = self.front(fid)
        if front.get("type") != "api" or person is None:
            return
        if person.get("owner"):
            if front.get("as_owner"):
                return
            raise FrontError(f"this app may not act for the owner (front '{fid}': as_owner is off)", "acts_for")
        from ..who import person_in
        if not person_in(front.get("acts_for") or [], person):
            raise FrontError(f"this app may not act for '{person.get('name')}' (front '{fid}': acts_for)", "acts_for")

    def approvals_here(self, fid: str) -> bool:
        """Whether approvals are seen and decided through this front: always in Telegram, where the approver is who
        writes; through an API only when the company switched it on (`approvals: true`)."""
        front = self.front(fid)
        return front.get("type") != "api" or bool(front.get("approvals"))

    # ---------------------------------------------------------------- permissions
    def can_ask(self, person: Optional[Dict[str, Any]]) -> Optional[Set[str]]:
        """The agents this person may ask (with the teams under them); None = every agent: the owner, `can_ask: "*"`,
        or someone added before permissions existed (plan and `agentco people` show them)."""
        if not person or person.get("owner"):
            return None
        spec = person.get("can_ask")
        if spec is None or self.everyone(spec):
            return None
        from ..who import items
        return self.expand(items(spec))

    def principal(self, fid: str, person: Optional[Dict[str, Any]] = None, grant: Iterable[str] = (),
                  app: bool = False) -> Optional[Set[str]]:
        """What one conversation may reach: the person's own `can_ask` (plus `grant`, e.g. the department whose group
        they write in; without a person: only `grant`, or the whole front for an API front's own app), always within
        the front's reach. None = no limit."""
        reach = None if "*" in self._reach(fid) else set(self.reach(fid))
        if person is not None:
            own = self.can_ask(person)
            if own is not None:
                own = own | self.expand(grant)
        else:
            own = None if app else self.expand(grant)
        if own is None:
            return reach
        return own if reach is None else own & reach

    def entry_for(self, fid: str, allowed: Optional[Set[str]]) -> str:
        """The front's entry, or — when this person may not ask it — the head of the first department they may ask."""
        entry = self.entry(fid)
        if allowed is None or entry in allowed:
            return entry
        for dept in self.departments(fid, allowed):
            return self.engine.head_of(dept)
        mine = [a for a in self.engine.agents if a in allowed and self.can_reach(fid, a)]
        if mine:
            return mine[0]
        raise FrontError(self.say("no_access"), "access")

    def resolve(self, fid: str, who: Optional[str], allowed: Optional[Set[str]] = None) -> str:
        """The agent `who` names (a department, persona or agent id) if this front reaches it and `allowed` includes it;
        nobody named → the entry for this person."""
        from ..service import ServiceError, resolve_agent
        if not who:
            return self.entry_for(fid, allowed)
        try:
            agent = resolve_agent(self.org, who)
        except ServiceError as exc:
            raise FrontError(str(exc), "who") from None
        if not agent or not self.can_reach(fid, agent):
            raise FrontError(f"'{who}' cannot be asked through this front", "reach", agent)
        if allowed is not None and agent not in allowed:
            raise FrontError(f"no access to '{who}'", "forbidden", agent)
        return agent

    # ---------------------------------------------------------------- routing
    def routing(self) -> bool:
        """Whether a question nobody named an agent for is routed straight to its agent (company.yaml llm.routing:
        direct, the default) or goes to the entry and down the org tree (tree). AGENTCO_ROUTING=off for tests."""
        if os.environ.get("AGENTCO_ROUTING", "").strip().lower() == "off":
            return False
        return (self.org.get("llm") or {}).get("routing", "direct") != "tree"

    def route(self, fid: str, text: str, allowed: Optional[Set[str]], entry: str,
              chat: Optional[ChatRef] = None) -> str:
        """The one agent whose work this message is, among those this person may ask here (never anyone else: the list
        is built from `allowed` in code, so a model's reply can only pick from it): one short model call, masked like
        every other. The entry when the message spans departments, is small talk, is unclear, or anything fails. A
        chat's follow-up within ROUTE_STICKY is offered to the agent that answered it last, so it keeps its thread."""
        from .llm import cost_usd
        engine, agents = self.engine, self.engine.agents
        options = [a for a in agents if self.can_reach(fid, a) and (allowed is None or a in allowed)]
        if entry not in options:
            options.insert(0, entry)
        if len(options) < 2 or not text.strip():
            return entry
        key = (fid, chat.external_id) if chat is not None else None
        last = None
        if key is not None:
            with self._lock:
                last = self._routed.get(key)
            if last and (last[0] not in options or time.time() - last[1] > ROUTE_STICKY):
                last = None
        masker = engine._new_masker() if engine.masking else None
        hide = masker.text if masker is not None else (lambda t: t)
        depts = self.org.get("departments") or {}

        def line(a: str) -> str:
            ag = agents[a]
            dept = (depts.get(ag.get("department")) or {}).get("name") or ag.get("department") or ""
            caps = sorted({t.split(":")[0] for t in ag.get("tools") or [] if not t.startswith("builtin:")})
            return (f"- {a} — {ag.get('persona') or ag.get('name')}, {dept}: {ag.get('role') or ''}"
                    + (f" · {', '.join(caps)}" if caps else ""))
        hint = (f"\n\nThe person's previous message in this chat went to {last[0]}: \"{hide(last[2])}\". Keep {last[0]} "
                "if this message continues that one.") if last else ""
        system = [{"type": "text", "text": ROUTE_PROMPT.format(
            company=(self.org.get("company") or {}).get("name") or "the company",
            agents="\n".join(line(a) for a in options), entry=entry, last=hint)}]
        model = ROUTE_MODEL
        try:
            if engine.store.spent_today() >= engine.budget:      # the entry refuses it the usual way
                return entry
            reply = engine.llm.complete(model, "T1", system, [{"role": "user", "content": hide(text[:2000])}], [],
                                        web=False)
            cost = reply.cost if reply.cost is not None else cost_usd(model, reply.usage)
            engine.store.record_usage("router", model, reply.usage, cost)
        except Exception as exc:  # noqa: BLE001 — routing only saves time: the entry still answers
            engine._limit_hit(exc)
            return entry
        said = " ".join(str(b.get("text") or "") for b in reply.content if b.get("type") == "text").strip()
        first = re.match(r"[\"'`\s{]*(?:\"answer\"\s*:\s*\")?([\w.#-]+)", said)
        choice = first.group(1) if first and first.group(1) in options else \
            next((a for a in sorted(options, key=len, reverse=True) if a in said), entry)
        if choice != entry:
            engine.store.audit(f"front:{fid}", "routed", {"to": choice, "entry": entry})
        return choice

    def routed(self, fid: str, chat: Optional[ChatRef], agent: str, text: str) -> None:
        """Remember who answered this chat's routed message (in memory: a restart only forgets the hint)."""
        if chat is None:
            return
        with self._lock:
            self._routed[(fid, chat.external_id)] = (agent, time.time(), text[:300])
            if len(self._routed) > 5000:                    # many chats: the oldest go
                for k in sorted(self._routed, key=lambda k: self._routed[k][1])[:1000]:
                    self._routed.pop(k, None)

    def describe(self, allowed: Optional[Set[str]]) -> str:
        """Whom a person may ask, as people read it: department names, or single agents."""
        if allowed is None:
            return self.say("access_all")
        names = []
        for dept, info in self.org["departments"].items():
            mine = [a for a in info.get("agents", []) if a in allowed]
            if mine and len(mine) == len(info.get("agents", [])):
                names.append(info["name"])
            else:
                names += [self.engine.agents[a].get("persona") or self.engine.agents[a]["name"] for a in mine]
        return ", ".join(names) or "—"

    # ---------------------------------------------------------------- the video studio (docs/video.md)
    PHOTO_TOOLS = ("video:set_presenter", "video:talking_video", "video:photo_video")    # who a photo sent in a chat is for
    VIDEO_TOOLS = ("video:open_source",)                                                  # who a video or a video's link is for
    AD_TOOLS = ("ads:create_campaign",)      # an ad made of a photo or video sent in a chat (the targetologist)
    POST_TOOLS = ("social:publish_post",)    # … and the same file put on the company's Instagram (connector instagram/files.py)
    NETWORK_TOOLS = ("professional_network:publish_post",)   # … and on the connected LinkedIn profile (a document too)
    STUDIO_INBOX, CHAT_FOLDER = "video/inbox", "videos"   # where each is kept: the studio's inbox; the company's videos/,
                                                      # read by watch_video and by create_campaign alike
    SENT_PATTERN = re.compile(r"\d{8}-\d{6}-[0-9a-f]{6}-(photo|video|document)\.[a-z0-9]{2,5}")   # a name keep_sent_file gives

    def _real_tools(self, capability: str) -> Set[str]:
        """The tools of a capability connected for real (none in demo: nothing sent in a chat is kept for a demo),
        without the ones its system only names and answers "another system's work" (`unavailable` on the function:
        video watching answers the studio's tools so)."""
        conn = (self.org.get("connectors") or {}).get(capability) or {}
        if conn.get("mode") != "real":
            return set()
        return {name for name, fn in (self.engine.connector_tools.get(capability) or {}).items()
                if not getattr(fn, "unavailable", False)}

    def sent_folder(self, agent_id: Optional[str], kind: str) -> Optional[str]:
        """Where a photo or video sent in a chat is kept for this agent, when its own real tools work on it: the video
        studio's inbox (PHOTO_TOOLS / VIDEO_TOOLS: the video maker, the editor), else the company's videos/ (sent_work:
        the targetologist watches it, makes an ad of it; whoever posts it). None: this agent takes none."""
        tools = set((self.engine.agents.get(agent_id or "") or {}).get("tools") or [])
        if not tools:
            return None
        studio = self._real_tools("video") if kind in ("photo", "video") else set()
        if any(t in tools and t.split(":", 1)[1] in studio for t in (self.PHOTO_TOOLS if kind == "photo" else self.VIDEO_TOOLS)):
            return self.STUDIO_INBOX
        return self.CHAT_FOLDER if self.sent_work(agent_id) else None

    def sent_work(self, agent_id: Optional[str]) -> List[str]:
        """What this agent's own real tools make of a file kept in videos/: "ad" (an ad of it), "instagram" (a post on the
        company's Instagram: the targetologist's, or whoever posts there where nobody makes ads), "linkedin" (a post on
        the connected LinkedIn profile)."""
        tools = set((self.engine.agents.get(agent_id or "") or {}).get("tools") or [])

        def does(wanted: Tuple[str, ...], capability: str) -> bool:
            mine = [t.split(":", 1)[1] for t in wanted if t in tools]
            return bool(mine) and not self._real_tools(capability).isdisjoint(mine)
        out = ["ad"] if does(self.AD_TOOLS, "ads") else []
        if (out or not self._real_tools("ads")) and does(self.POST_TOOLS, "social"):
            out.append("instagram")
        if does(self.NETWORK_TOOLS, "professional_network"):
            out.append("linkedin")
        return out

    def network_poster(self, fid: str, allowed: Optional[Set[str]]) -> Optional[str]:
        """Who puts a file sent on this front on the connected LinkedIn profile: the first agent this person may ask whose
        own real tools do it. None: nobody here."""
        return next((a for a in self.engine.agents if self.can_reach(fid, a) and (allowed is None or a in allowed)
                     and "linkedin" in self.sent_work(a)), None)

    def takes_sent(self, fid: str, agent_id: Optional[str], kind: str, allowed: Optional[Set[str]]) -> bool:
        """May this person's photo or video sent on this front be kept for this agent?"""
        return (bool(agent_id) and self.can_reach(fid, agent_id) and (allowed is None or agent_id in allowed)
                and self.sent_folder(agent_id, kind) is not None)

    def video_takers(self, fid: str, allowed: Optional[Set[str]]) -> Dict[str, str]:
        """Who takes what a person sends in a chat, on this front: {"photo": agent, "video": agent}, each the first
        agent this person may ask whose own real tools work on it — the video studio's first (a photo: the video maker;
        a video or a video's link: the editor), else, for a video only, the targetologist's ads (AD_TOOLS), then whoever
        posts it on Instagram, then on LinkedIn. A photo reaches those only in a chat switched to them (telegram `_taker`)
        or with words that name LinkedIn (network_poster): any other photo stays a paper to read (a receipt, a document).
        {} while none is connected for real: in demo nothing is kept."""
        out: Dict[str, str] = {}
        for want in ("studio", "ad", "instagram", "linkedin"):
            for agent_id in self.engine.agents:
                if not self.can_reach(fid, agent_id) or (allowed is not None and agent_id not in allowed):
                    continue
                for kind in ("photo", "video") if want == "studio" else ("video",):
                    folder = self.sent_folder(agent_id, kind) if kind not in out else None
                    if folder and (folder == self.STUDIO_INBOX if want == "studio"
                                   else folder != self.STUDIO_INBOX and want in self.sent_work(agent_id)):
                        out[kind] = agent_id
        return out

    LOOK_TOOLS = ("video:watch_video", "video:study_video")    # who watches a video or a video's link and says what is in it

    def sent_choices(self, fid: str, allowed: Optional[Set[str]], kind: str, count: int = 1) -> List[str]:
        """What a photo, a video or a video's link (kind "link") sent in a private chat without words can be made into
        here, for the question the bot asks as soon as it arrives (the owner, 2026-11-26: «tushganda so'rasin buni nima
        qilay deb»): "ad" (someone's real ads:create_campaign); how it goes on the company's Instagram (someone's real
        publish_post; the owner, 2026-11-30): "reel" or "post" (a photo), "story", several files "carousel"; "edit" (the
        video studio: a video cut or edited, a photo made into a video), "look" (someone's real watch_video: what a video or
        a link shows). Only what someone this person may ask does, in that order; [] when nobody here does any of it.
        LinkedIn has no button: the person says it (the owner, 2026-12-01; network_poster)."""
        def anyone(wanted: Tuple[str, ...], capability: str) -> bool:
            real = self._real_tools(capability)
            for agent_id, agent in self.engine.agents.items():
                if not self.can_reach(fid, agent_id) or (allowed is not None and agent_id not in allowed):
                    continue
                tools = set(agent.get("tools") or [])
                if any(t in tools and t.split(":", 1)[1] in real for t in wanted):
                    return True
            return False
        out = []
        if anyone(self.AD_TOOLS, "ads"):
            out.append("ad")
        if kind != "link" and anyone(self.POST_TOOLS, "social"):
            out += ["carousel"] if 1 < count <= 10 else [] if count > 10 else ["reel" if kind == "video" else "post", "story"]
        if anyone(self.PHOTO_TOOLS if kind == "photo" else self.VIDEO_TOOLS, "video"):
            out.append("edit")
        if kind != "photo" and anyone(self.LOOK_TOOLS, "video"):
            out.append("look")
        return out

    def sent_dir(self, agent: str, kind: str) -> Tuple[Path, str]:
        """(folder, its name in the company) where a photo or video sent in a chat is kept for this agent, made and
        private (only this server's user may read it): the studio's video/inbox, or videos/ for the targetologist. In a
        company whose data is in its database videos/ is on our disk, linked into the copy in memory (companydata.DISK):
        a video there may be 2 GB."""
        place = self.sent_folder(agent, kind) or self.STUDIO_INBOX
        base = Path(self.company_dir or ".")
        folder = base / place
        folder.mkdir(parents=True, exist_ok=True)
        for part in ([base / "video", folder] if place == self.STUDIO_INBOX else [folder]):
            os.chmod(part, 0o700)                            # faces and voices
        return folder, place

    def keep_sent_file(self, fid: str, data: Union[bytes, Path], kind: str, suffix: str, person: Optional[Dict[str, Any]],
                       agent: str) -> str:
        """A photo or video a person sent in a chat, kept for the agent it is for (sent_dir: the video studio's inbox,
        which the studio tidies after its days; videos/, where what a chat sent goes after SENT_DAYS); its name is
        returned, for the agent. `data` is the file's bytes, or a file fetched into that same folder (a video of up to
        2 GB is never held in memory), moved into place. The audit keeps who sent it and its size, never what it shows."""
        folder, place = self.sent_dir(agent, kind)
        name = f"{clock.company_now():%Y%m%d-%H%M%S}-{secrets.token_hex(3)}-{kind}{suffix}"
        path = folder / name
        if isinstance(data, Path):
            os.chmod(data, 0o600)
            os.replace(data, path)
            size = path.stat().st_size
        else:
            fd = os.open(str(path), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "wb") as f:
                f.write(data)
            size = len(data)
        os.chmod(path, 0o600)
        self.engine.store.audit(f"front:{fid}", "video_file", {"who": (person or {}).get("name"), "kind": kind,
                                                               "bytes": size, "agent": agent, "folder": place})
        return name

    def video_job(self, job_id: str) -> Dict[str, Any]:
        """Where work the video studio is doing stands (its job_status), with the finished file once there is one, for
        a front that watches it to send the video by itself. Reading only: nothing is made or paid here."""
        tool = (self.engine.connector_tools.get("video") or {}).get("job_status")
        if tool is None:
            return {"status": "unknown", "error": "the video studio is not connected"}
        out = tool(job_id, send=True)
        return out if isinstance(out, dict) else {"status": "unknown"}

    # ---------------------------------------------------------------- voice messages
    @property
    def voice(self) -> Dict[str, Any]:
        """company.yaml `voice:` as resolved: {} when off, else agents (ids, in order), language, terms, max_seconds…"""
        return self.org.get("voice") or {}

    def takes_voice(self, agent_id: Optional[str]) -> bool:
        return bool(agent_id) and agent_id in (self.voice.get("agents") or [])

    def voice_agents(self, fid: str, allowed: Optional[Set[str]]) -> List[str]:
        """The agents this person can send voice to on this front, in the order company.yaml lists them."""
        return [a for a in self.voice.get("agents") or [] if self.can_reach(fid, a) and (allowed is None or a in allowed)]

    def voice_entry(self, fid: str, allowed: Optional[Set[str]]) -> str:
        """Who takes a voice message nobody was named in: the usual entry when it takes voice, else the first agent
        that does and this person may ask."""
        try:
            entry: Optional[str] = self.entry_for(fid, allowed)
        except FrontError:
            entry = None
        if self.takes_voice(entry):
            return entry  # type: ignore[return-value]
        mine = self.voice_agents(fid, allowed)
        if not mine:
            raise FrontError(self.say("voice_none"), "voice_none")
        return mine[0]

    def voice_ready(self, fid: str, agent: str, seconds: Optional[float] = None) -> None:
        """Raise when a voice message of `seconds` to `agent` would be refused (FrontError), or the day's budget is
        spent (BudgetExceeded), so a front checks before downloading anything."""
        from .engine import BudgetExceeded
        store = self.engine.store
        self.licensed(agent)
        if not self.takes_voice(agent) or not self.can_reach(fid, agent):
            raise FrontError(self.say("voice_none"), "voice_off")
        limit = int(self.voice.get("max_seconds") or 300)
        if seconds and seconds > limit:
            raise FrontError(self.say("voice_too_long", minutes=max(1, round(limit / 60))), "voice_too_long")
        if store.spent_today() >= self.engine.budget:
            store.audit(agent, "budget_stop", {"spent": store.spent_today(), "budget": self.engine.budget, "voice": True})
            raise BudgetExceeded(f"Daily budget of ${self.engine.budget} reached; non-urgent work stops until tomorrow")
        conn = (self.org.get("connectors") or {}).get("speech") or {}
        missing = [v for v in conn.get("env") or [] if not os.environ.get(v)] if conn.get("mode") == "real" else []
        if "transcribe" not in (self.engine.connector_tools.get("speech") or {}) or missing:
            store.audit(f"front:{fid}", "voice_unavailable", {"agent": agent, "missing": missing})   # doctor says what to fix
            raise FrontError(self.say("voice_unavailable"), "voice_unavailable")

    def hear(self, fid: str, path: str, agent: str, seconds: Optional[float] = None) -> str:
        """The text of a voice message (an audio file at `path`) sent to `agent`, through the company's `speech`
        connector (after the checks of voice_ready). The cost counts in the daily budget like a model call; the audit
        keeps how long the message was, not the audio or the words."""
        self.voice_ready(fid, agent, seconds)
        store = self.engine.store
        conn = (self.org.get("connectors") or {}).get("speech") or {}
        transcribe = self.engine.connector_tools["speech"]["transcribe"]
        try:
            out: Any = transcribe(path=str(path), language=self.voice.get("language"), terms=list(self.voice.get("terms") or []))
            if isinstance(out, str):                               # an MCP connector answers with text
                try:
                    out = json.loads(out)
                except ValueError:
                    out = {"text": out}
        except Exception as exc:  # noqa: BLE001 — the person gets "try again", the audit gets the reason
            out = {"error": f"{type(exc).__name__}: {str(exc)[:200]}"}
        if not isinstance(out, dict) or out.get("error"):
            store.audit(f"front:{fid}", "voice_failed", {"agent": agent, "connector": conn.get("connector"),
                                                          "error": str(out.get("error") if isinstance(out, dict) else out)[:300]})
            raise FrontError(self.say("voice_failed"), "voice_failed")
        text = str(out.get("text") or "").strip()
        took = float(out.get("seconds") or seconds or 0)
        cost = float(out.get("cost_usd") or 0)
        store.record_usage(agent, f"speech:{conn.get('connector', '?')}", {}, cost)
        store.audit(f"front:{fid}", "voice", {"agent": agent, "connector": conn.get("connector"), "seconds": round(took, 1),
                                              "chars": len(text), "language": out.get("language"), "cost_usd": round(cost, 6),
                                              "demo": bool(out.get("demo"))})
        if not text:
            raise FrontError(self.say("voice_empty"), "voice_empty")
        return text

    def answers_aloud(self, agent: Optional[str]) -> bool:
        """Whether a voice message to `agent` is answered with a voice message too: company.yaml voice.answer is
        "voice" and the company's `tts` connector is there."""
        return self.takes_voice(agent) and self.voice.get("answer") == "voice" and \
            "speak" in (self.engine.connector_tools.get("tts") or {})

    def speak(self, fid: str, agent: str, text: str) -> Optional[Dict[str, Any]]:
        """`agent`'s answer to a voice message as a voice message, through the company's `tts` connector:
        {"path", "folder", "seconds", "demo"} — a file in a private temporary folder, which the front deletes once it is
        sent — or None, and the text answer goes alone: nothing left to say once links and markup are out, the day's
        budget spent, a key missing, the service failing (the audit says which). The cost counts in the daily budget;
        the audit keeps the length, never the words."""
        import shutil
        import tempfile
        from ..audio import speech_text
        store = self.engine.store
        conn = (self.org.get("connectors") or {}).get("tts") or {}
        speak = (self.engine.connector_tools.get("tts") or {}).get("speak")
        said = speech_text(text, int(self.voice.get("answer_max_chars") or 1200), self.org.get("language", "uz"))
        if speak is None or not said:
            return None
        detail = {"agent": agent, "connector": conn.get("connector")}
        missing = [v for v in conn.get("env") or [] if not os.environ.get(v)] if conn.get("mode") == "real" else []
        if missing or store.spent_today() >= self.engine.budget:
            store.audit(f"front:{fid}", "voice_answer_skipped", {**detail, "missing": missing,
                                                                  "budget": not missing})
            return None
        folder = tempfile.mkdtemp(prefix="agentco-answer-")         # only this user can read it
        try:
            out: Any = speak(text=said, folder=folder, language=self.org.get("language"), voice=self.voice.get("speaker"))
            if isinstance(out, str):                                 # an MCP connector answers with text
                out = json.loads(out)
        except Exception as exc:  # noqa: BLE001 — the person still gets the text, the audit gets the reason
            out = {"error": f"{type(exc).__name__}: {str(exc)[:200]}"}
        path = out.get("file") if isinstance(out, dict) else None
        if not isinstance(out, dict) or out.get("error") or not path or not os.path.isfile(str(path)) or \
                Path(str(path)).resolve().parent != Path(folder).resolve():
            shutil.rmtree(folder, ignore_errors=True)
            error = out.get("error") if isinstance(out, dict) and out.get("error") else "no voice message file in its folder"
            store.audit(f"front:{fid}", "voice_answer_failed", {**detail, "error": str(error)[:300]})
            return None
        cost = float(out.get("cost_usd") or 0)
        store.record_usage(agent, f"tts:{conn.get('connector', '?')}", {}, cost)
        store.audit(f"front:{fid}", "voice_answer", {**detail, "seconds": out.get("seconds"), "chars": len(said),
                                                     "cost_usd": round(cost, 6), "demo": bool(out.get("demo"))})
        return {"path": str(path), "folder": folder, "seconds": out.get("seconds"), "demo": bool(out.get("demo"))}

    # ---------------------------------------------------------------- asking
    def ask(self, fid: str, text: str, person: Optional[Dict[str, Any]] = None, agent: Optional[str] = None,
            where: str = "", anonymous: bool = False, display: str = "", trace: Optional[str] = None,
            grant: Iterable[str] = (), voice: bool = False, chat: Optional[ChatRef] = None,
            sender: Optional[SenderRef] = None, message_id: Optional[str] = None, group: Optional[str] = None,
            memory: Optional[Dict[str, Any]] = None):
        """One question through a front; returns the engine's Turn. `person` must be allowed on the front and may ask
        only what their `can_ask` allows. `anonymous=True` is for callers the front itself vouches for — the members of
        an approved Telegram group, or the app holding an API front's key — and only on `members` fronts. `group`: the
        Telegram group it was asked in; then the group's department is the limit for everyone, the owner included
        (group_scope), and nothing is asked in a group that is not approved. The limit follows the work into every
        delegation. `voice=True`: the text was transcribed from a voice message (see hear), so the agent is told it may
        hold misheard words.

        `chat` (with `sender`, the account that wrote; derived from `person` when left out): the question and its
        answer are kept in that chat's conversation with the agent, and the agent sees the conversation's recent
        messages (docs/conversations.md). Without `chat`, nothing is kept and the agent starts from nothing. `memory`:
        this front's own window of them instead of the company's ({messages, days, tokens}; the seller desk's)."""
        front = self.front(fid)
        grant = list(grant)
        if person is not None:
            if not self.may_use(fid, person):
                raise FrontError(self.say("no_access"), "access")
        elif not (anonymous and front.get("access") == "members"):
            raise FrontError(self.say("no_access"), "access")
        if group is not None:
            allowed: Optional[Set[str]] = self.group_scope(fid, group)
        else:
            allowed = self.principal(fid, person, grant, app=(person is None and not grant))
            if person is not None and allowed is not None and not allowed:     # e.g. only "Xodim": check-in, no agents
                raise FrontError(self.no_agents_note(fid, person), "no_agents")
        target = self.resolve(fid, agent, allowed)
        if agent is None and group is None and self.routing():   # nobody named: straight to whose work it is
            with self.engine.asking(person):              # the masker knows who asks
                target = self.route(fid, text, allowed, target, chat)
            self.routed(fid, chat, target, text)
        self.licensed(target)
        who = person["name"] if person else (display or front.get("label") or fid)
        role = f" ({person['role']})" if person and person.get("role") else ""
        context = f"Message from {who}{role} via {front.get('label') or fid}" + (f", {where}" if where else "")
        if group is not None:
            context += f". This group works only with {self.describe(allowed)}: only they may help here"
        elif allowed is not None and person is not None and self.can_ask(person) is not None:
            context += f". They may only be helped by: {self.describe(allowed)}"
        if person and person.get("language") in self.LANGUAGE_NAMES:
            context += (f". Answer them in {self.LANGUAGE_NAMES[person['language']]}: the language they chose for this bot "
                        "(whatever the language rules above say)")
        if voice:
            terms = ", ".join(self.voice.get("terms") or [])
            context += (". They sent a voice message and this is its automatic transcript, so some words may be misheard "
                        "(Uzbek and Russian are often mixed). Work out what they mean from the context. If a word or two are "
                        "unclear, answer and check them in one line at the end; if the whole message is unclear, ask them "
                        "to say it again instead of guessing; before anything that cannot be undone, confirm first"
                        + (f". Words they often use: {terms}" if terms else ""))
        self._local.answer = None
        conv = self.engine.conversations
        ex = None
        if chat is not None and conv.enabled:
            ex = conv.open(chat, sender or self.sender_for(fid, person, display), target, text, external_id=message_id,
                           media={"voice": True} if voice else None)
        try:
            with self.engine.asking(person):              # an approval this question makes is offered to them first
                turn = self.engine.run(target, text, context=context, trace=trace,
                                       allowed=None if allowed is None else sorted(allowed),
                                       history=conv.history(ex, memory=memory) if ex else None,
                                       conversation=ex.conversation_id if ex else None, kind="question",
                                       names=[display] if person is None and display else ())   # masked before the model
        except BaseException as exc:
            if ex is not None:
                try:
                    conv.failed(ex, failure_code(exc))
                except Exception:  # noqa: BLE001 — the person's error message matters more than this record
                    pass
            raise
        if ex is not None:
            try:
                ref = conv.answered(ex, turn.text, turn.run_id, media=self.engine.media() or None)
            except Exception as exc:  # noqa: BLE001 — the person still gets the answer; the record is what failed
                ref = None
                try:
                    self.engine.store.audit(f"front:{fid}", "answer_not_recorded", {"error": f"{type(exc).__name__}: {str(exc)[:200]}"},
                                            turn.run_id)
                except Exception:  # noqa: BLE001
                    pass
            turn.message_id = ref.id if ref else None
            self._local.answer = ref
        return turn

    def sender_for(self, fid: str, person: Optional[Dict[str, Any]], display: str = "") -> SenderRef:
        """The account behind a question when the front gave none: a member by their name, else the front's app."""
        if person is not None:
            return SenderRef("api", str(person["name"]), str(person["name"]), member_name=str(person["name"]))
        return SenderRef("api", f"app:{fid}", display or self.front(fid).get("label") or fid, app=True)

    def take_answer(self):
        """The answer this thread's last ask() recorded (MessageRef), cleared: a front that then fails to deliver it
        marks it with undelivered()."""
        ref, self._local.answer = getattr(self._local, "answer", None), None
        return ref

    def undelivered(self, ref, error: str) -> None:
        if ref is not None:
            try:
                self.engine.conversations.undelivered(ref, error)
            except Exception:  # noqa: BLE001
                pass

    def refused(self, fid: str, chat: ChatRef, person: Optional[Dict[str, Any]], agent: Optional[str], text: str,
                reason: str, sender: Optional[SenderRef] = None, message_id: Optional[str] = None) -> None:
        """Keep a request that was refused because of whom it asked (`reason`: forbidden | reach): the company sees it
        in flagged_messages. Only a known person's (a stranger gets no answer at all) and only a real agent."""
        if person is None or not agent or agent not in self.engine.agents or not self.engine.conversations.enabled:
            return
        try:
            self.engine.conversations.refused(chat, sender or self.sender_for(fid, person), agent, text, reason, message_id)
        except Exception:  # noqa: BLE001 — the refusal itself must reach the person even if this record fails
            pass

    # ---------------------------------------------------------------- the person's own conversation
    def may_delete(self, person: Optional[Dict[str, Any]]) -> bool:
        """May this person delete a conversation from a bot or an app? Nobody, the owner included, unless the company
        allows it for everyone (company.yaml conversations.people_can_delete). The company itself deletes on the
        server: the retention period, and `agentco conversations forget` for one person."""
        return bool(person and self.engine.conversations.people_can_delete)

    def new_conversation(self, chat: ChatRef, agent: str) -> bool:
        """/new: the agent's recent memory of this chat starts now (the messages stay searchable)."""
        return self.engine.conversations.reset(chat, agent)

    def forget_chat(self, chat: ChatRef) -> int:
        """/forget: every message of this chat deleted, with every agent. Returns how many."""
        n = self.engine.conversations.forget_chat(chat)
        self.engine.store.audit(f"front:{chat.front}", "chat_forgotten", {"chat_kind": chat.kind, "messages": n})
        return n


    # ---------------------------------------------------------------- approvals
    def can_decide(self, person: Optional[Dict[str, Any]], approval: Dict[str, Any]) -> bool:
        """The owner; someone whose `approver_for` names the department the approval belongs to — that of the agent
        that asked, unless its approver was named (Engine.approval_department) — or the department of the approver
        agent in the plan (the rule from before: the HR head's manager is the COO, so leadership's approvers too);
        "*" decides wherever there is a department. An approver named "owner": the owner alone. Money: never the
        person whose question asked for it (asked_by), and above the company's line (approvals.owner_above_uzs) the
        owner alone."""
        return self._not_deciding(person, approval) is None

    def _not_deciding(self, person: Optional[Dict[str, Any]], approval: Dict[str, Any]) -> Optional[str]:
        """Why this person may not decide this approval (a MESSAGES key), or None when they may (can_decide)."""
        from ..who import is_person
        if not person:
            return "approval_denied"
        if person.get("owner"):
            return None
        amount = int(approval.get("amount_uzs") or 0)
        if self.engine.owner_only(amount):
            return "approval_owner_only"
        if amount > 0 and is_person(person, approval.get("asked_by")):
            return "approval_own"
        depts = {self.engine.agents.get(approval.get("approver") or "", {}).get("department"),
                 self.engine.approval_department(approval.get("agent"))} - {None}
        mine = person.get("approver_for") or []
        decides = bool(depts) and ("*" in mine or any(d in mine for d in depts))   # "*": every department's
        if not decides and self.engine.approval_department(approval.get("agent")) is not None:
            decides = _base(approval.get("agent")) in mine                     # one agent's approvals ("marketing.ads")
        return None if decides else "approval_denied"

    def auto_approves(self, person: Optional[Dict[str, Any]], approval: Dict[str, Any]) -> bool:
        """Whether this approval of `person`'s OWN request runs at once, without the Approve button (docs/permissions.md
        → Approvals → Without the button): their `auto_approve` names the agent that asked, its department or "*";
        they may decide it themselves (can_decide: the owner, or their approver_for covers it); it carries no amount
        (money always waits for a press, and is never the asker's to decide anyway); and the company is not frozen. A
        request nobody asked for (a schedule, a customer's message) has no person: it always waits."""
        if not person or int(approval.get("amount_uzs") or 0) > 0 or self.engine.store.frozen():
            return False
        auto = person.get("auto_approve") or []
        agent = str(approval.get("agent") or "")
        dept = (self.engine.agents.get(agent) or {}).get("department")
        if not ("*" in auto or _base(agent) in auto or (dept and dept in auto)):
            return False
        return self.can_decide(person, approval)

    def notice_front(self) -> Optional[str]:
        """The bot approvals are sent through (the runtime gives the engine the main bot's, else the first one's)."""
        if "main" in self.fronts:
            return "main"
        return next((fid for fid, f in self.fronts.items() if f.get("type") == "telegram"), None)

    def approval_audience(self, agent_id: str, approver: str, asker: Optional[Dict[str, Any]] = None,
                          amount: int = 0) -> List["tuple[List[Dict[str, Any]], bool]"]:
        """Who is told of an approval `agent_id` just asked for (docs/permissions.md → Approvals), in the order to try
        them: [([people], whether that is the asker), …] — the engine tells the first that it reaches. Only when the
        agent's approver was not named, so the approval belongs to its department. First the person whose question made
        it, when they may decide it: they confirm their own request, whose preview shows exactly what will happen —
        never an amount, which is not theirs to decide; then the people whose `approver_for` names that department
        itself, each in their private chat (the first press decides), the asker never among them. [] = nobody like
        that: the approver in the plan is told, as before. An amount above the company's line is the owner's alone:
        only the owner is told (the engine names "owner" its approver). The owner and holders of "*" are not told
        here: they see and decide everything (/approve, the monitor). Only people with a Telegram account who may use
        the bot that sends it."""
        from ..who import identity
        fid = self.notice_front()

        def reachable(person: Optional[Dict[str, Any]]) -> bool:
            return bool(fid and person and str(person.get("telegram_id") or "").strip() and self.may_use(fid, person))

        if self.engine.owner_only(amount):                 # the owner's alone: they confirm their own, else are told
            return [([asker], True)] if reachable(asker) and (asker or {}).get("owner") else []
        dept = self.engine.approval_department(agent_id)
        if dept is None or fid is None or not self.can_reach(fid, agent_id):
            return []
        approval = {"agent": agent_id, "approver": approver, "amount_uzs": amount, "asked_by": identity(asker)}
        tiers: List[Any] = []
        if reachable(asker) and self.can_decide(asker, approval):
            tiers.append(([asker], True))
        mine = identity(asker)
        others = [p for p in self.approvers_of(dept, agent_id) if reachable(p) and (mine is None or identity(p) != mine)]
        if others:
            tiers.append((others, False))
        return tiers

    def approvers_of(self, department: str, agent: Optional[str] = None) -> List[Dict[str, Any]]:
        """The people whose `approver_for` names this department itself, or `agent` alone ("marketing.ads"), not "*"
        and not the owner: `people:` entries and staff-list employees with a bound Telegram account, through their
        roles too; each once, in that order."""
        found: Dict[str, Dict[str, Any]] = {}
        wanted = {department} | ({_base(agent)} if agent else set())

        def consider(telegram_id: Any) -> None:
            key = str(telegram_id or "").strip()
            if not key or key in found:
                return
            person = self.person(telegram_id=key)
            mine = (person or {}).get("approver_for") or []
            if person and not person.get("owner") and "*" not in mine and wanted & set(mine):
                found[key] = person

        roles = [rid for rid, r in self.roles().items() if wanted & set(r.get("approver_for") or [])]
        for entry in self.people():                     # those whose own entry could name it (staff roles: below)
            held = {r for r in entry.get("roles") or [] if isinstance(r, str)}
            if wanted & set(entry.get("approver_for") or []) or held & set(roles):
                consider(entry.get("telegram_id"))
        if roles:
            from ..apps.staff.models import Employee
            store = self.engine.store
            try:
                with store.using():
                    staff = store.manager(Employee).holding(roles)
            except Exception:  # noqa: BLE001 — a database without the staff list: `people:` alone
                staff = []
            for row in staff:
                consider(row.get("telegram_id"))
        return list(found.values())

    def _visible(self, fid: str, approval: Dict[str, Any]) -> bool:
        reach = self._reach(fid)
        return "*" in reach or approval.get("agent") in reach

    def pending(self, fid: str, person: Optional[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Approvals this person may decide, from agents this front reaches."""
        return [a for a in self.engine.store.pending_approvals() if self._visible(fid, a) and self.can_decide(person, a)]

    def decide(self, fid: str, person: Optional[Dict[str, Any]], approval_id: int, approved: bool,
               chat: Optional[ChatRef] = None, sender: Optional[SenderRef] = None) -> str:
        self.licensed()
        approval = {a["id"]: a for a in self.engine.store.pending_approvals()}.get(approval_id)
        if not approval or not self._visible(fid, approval):
            raise FrontError(self.say("approval_missing", id=approval_id), "approval_missing")
        why = self._not_deciding(person, approval)
        if why is not None:                               # money they asked for, or above the owner's line: worded so
            raise FrontError(self.say(why, limit=f"{self.engine.owner_above:,}"), "approval_denied")
        if approved and self.engine.store.frozen():       # frozen: it waits (rejecting still works)
            self.engine.store.audit(person["name"], "frozen_refused", {"what": "approve", "id": approval_id, "front": fid})
            raise FrontError(self.say("frozen_decide"), "frozen")
        if self.engine.store.decide_approval(approval_id, approved, person["name"]) is None:   # decided a moment ago
            raise FrontError(self.say("approval_missing", id=approval_id), "approval_missing")
        self.engine.store.audit(person["name"], "approval_decided", {"id": approval_id, "approved": approved, "front": fid})
        said = self.say("approval_approved" if approved else "approval_rejected", id=approval_id)
        done = self.engine.run_approved(approval_id) if approved else None     # a change waiting for this approval runs now
        if approved and done is None and approval.get("agent") in self.engine.agents:
            done = self._resume(fid, person, approval, chat, sender)
        return f"{said}\n{done}" if done else said

    def freeze(self, fid: str, person: Optional[Dict[str, Any]], on: bool) -> str:
        """The owner's switch in their bot (/freeze, /unfreeze: docs/permissions.md → Freeze): agents keep answering,
        but nothing is changed, asked for in money, run from an approval or spent until it is switched off. Audited
        with who. Only the owner; already so: said, nothing changes."""
        from .clock import local
        if not person or not person.get("owner"):
            raise FrontError(self.say("freeze_owner_only"), "owner_only")
        out = self.engine.store.set_frozen(on, str(person["name"]), via=f"front:{fid}")
        if out["changed"]:
            return self.say("frozen_on" if on else "frozen_off")
        if not on:
            return self.say("unfrozen_already")
        since = local(out["since"]).strftime("%d.%m.%Y %H:%M") if out.get("since") else "?"
        return self.say("frozen_already", since=since, by=out.get("by") or "?")

    def _resume(self, fid: str, person: Dict[str, Any], approval: Dict[str, Any], chat: Optional[ChatRef],
                sender: Optional[SenderRef]) -> Optional[str]:
        """An approved request with no tool call in it (request_approval): the agent that asked is told, in the
        approver's conversation, and does it now; its answer (and anything it made) goes back with the decision."""
        note = (f"/approve {approval['id']}: approved by {person['name']} — {approval.get('action') or ''}. "
                "Carry it out now; it is approved, do not ask for approval again.")
        try:
            return self.ask(fid, note, person=person, agent=approval["agent"], chat=chat, sender=sender).text
        except FrontError:                                # the approver may not ask that agent: the decision stands alone
            return None

    # ---------------------------------------------------------------- invites (registration)
    def access_items(self, fid: str, words: str) -> Any:
        """Parse "hr taminot", "/hr, /taminot" or "all" into a `can_ask` value; an empty text on a narrower front means
        what that front reaches. Raises FrontError naming anything unknown."""
        from ..who import items as split
        items = split(words)
        if not items:
            if "*" in self._reach(fid):
                raise FrontError(self.say("invite_usage"), "invite")
            return self.departments(fid) or self.reach(fid)
        if self.everyone(items):
            return "*"
        unknown = [i for i in items if not self.find(i)]
        outside = [i for i in items if i not in unknown and not any(self.can_reach(fid, a) for a in self.find(i))]
        if unknown or outside:
            raise FrontError(self.say("invite_bad_access", items=", ".join(unknown + outside),
                                      depts=", ".join(f"/{d}" for d in self.departments(fid))), "invite")
        return items

    def invite(self, fid: str, person: Optional[Dict[str, Any]], name: str, role: str = "", can_ask: Any = None,
               approver_for: Iterable[str] = (), days: float = 7) -> str:
        """A one-time invite code that already says whom the new person may ask (`can_ask`). Made in the main bot it
        opens every members front; made in another front, only that one."""
        if not person or not person.get("owner"):
            raise FrontError(self.say("invite_owner_only"), "owner_only")
        if not name.strip():
            raise FrontError(self.say("invite_usage"), "invite")
        if can_ask is None:
            can_ask = self.access_items(fid, "")
        scope = None if fid == "main" else [fid]
        return self.engine.store.create_invite(name.strip(), role.strip(), list(approver_for), days, fronts=scope, can_ask=can_ask)

    def join(self, fid: str, code: str, telegram_id: int) -> Dict[str, Any]:
        from ..people import add_person
        invite = self.engine.store.take_invite(code, telegram_id)
        if not invite or not self.company_dir:
            raise FrontError(self.say("invite_bad"), "invite")
        person = add_person(self.company_dir, invite["name"], telegram_id, invite.get("role") or "",
                            invite.get("approver_for") or [], fronts=invite.get("fronts"), can_ask=invite.get("can_ask"))
        self.reload_people()
        self.engine.store.audit(f"front:{fid}", "person_joined",
                                {"name": invite["name"], "telegram_id": telegram_id, "fronts": invite.get("fronts"),
                                 "can_ask": invite.get("can_ask")})
        return person

    def register_employee(self, fid: str, token: str, user: Dict[str, Any]) -> str:
        """Someone opened the one-time link HR made for them on the Staff page (/start emp_<token>): this Telegram
        account is bound to that employee — one account per employee — and they are told so in their Telegram
        language (else the company's). It gives no access to the agents (that is company.yaml `people:`). A link that
        is unknown, used, expired, or meant for someone else's account changes nothing. Audited (`staff.bound`,
        `staff.bind_refused`); never the token."""
        from ..apps.staff.models import Employee
        from ..branches import listed
        chosen = (self.person(telegram_id=user.get("id")) or {}).get("language")         # their /til, if a member
        lang = chosen if chosen in self.LANGUAGE_NAMES else str(user.get("language_code") or "")[:2]
        lang = lang if lang in self.LANGUAGE_NAMES else self.language_of(None)
        name = " ".join(str(user.get(k) or "").strip() for k in ("first_name", "last_name")).strip()
        shown = (name + (f" (@{user['username']})" if user.get("username") else "")).strip() or str(user.get("id"))
        store = self.engine.store
        try:
            with store.using():
                outcome, row = store.manager(Employee).bind(token, int(user["id"]), shown)
        except Exception as exc:  # noqa: BLE001 — the database away: the link stays good for later
            print(f"staff: binding not recorded ({type(exc).__name__})", flush=True)
            return MESSAGES["employee_bad"][lang]
        detail = {"front": fid, "telegram_id": int(user["id"]), "employee": (row or {}).get("id"),
                  "name": (row or {}).get("full_name")}
        store.audit(f"front:{fid}", "staff.bound" if outcome == "bound" else "staff.bind_refused",
                    detail if outcome == "bound" else {**detail, "why": outcome})
        if outcome == "bad":
            return MESSAGES["employee_bad"][lang]
        if outcome == "taken":
            return MESSAGES["employee_taken"][lang]
        if outcome == "already":
            return MESSAGES["employee_already"][lang].format(name=row["full_name"])
        place = ""
        if row.get("branch") and self.company_dir:
            from ..switch import read_company
            try:
                found = next((b for b in listed(read_company(self.company_dir / "company.yaml")[1]) if b["id"] == row["branch"]), None)
            except Exception:  # noqa: BLE001 — the answer matters more than the branch's name
                found = None
            place = ", " + (found["name"] if found else row["branch"])
        return MESSAGES["employee_bound"][lang].format(company=(self.org.get("company") or {}).get("name") or "",
                                                       name=row["full_name"], branch=place)


def failure_code(exc: BaseException) -> str:
    """Why a question got no answer, as kept with it (no message text, no secrets): budget, license, a front's refusal
    code, or the error's type."""
    from ..licensing import LicenseStop
    from .engine import BudgetExceeded
    if isinstance(exc, BudgetExceeded):
        return "budget"
    if isinstance(exc, LicenseStop):
        return "license"
    if isinstance(exc, FrontError):
        return f"front:{exc.code}"
    return type(exc).__name__
