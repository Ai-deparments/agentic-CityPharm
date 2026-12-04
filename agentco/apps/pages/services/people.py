"""The Bot users page (docs/permissions.md → On the web page): everyone who has written to the company's Telegram bots
in a private chat, with access or waiting for it, found by @username, name or Telegram id; access given, changed,
taken away, and strangers hidden from the waiting list.

company.yaml `people:` stays the one source of truth for who may use the bots and whom each may ask: agentco/people.py
writes it under its lock, and the running company re-reads it at once (no restart). The database only remembers who
wrote (runtime/conversations.Contacts), so access goes to the right account: two people can both be called Aziz, but
not both be @aziz_k with the same Telegram id. Access is given here only to an account that has written to a bot;
anyone else joins with an invite link (/invite in the bot). The server audits every change (`people.*`).

A person may also hold roles (company.yaml `roles:`, the Roles page): given here (`people:` roles) or on the Staff page
(employees.roles). Someone on the staff list with a role and no entry here uses the bots through their roles: listed
with access ("from the staff list", changed on the Staff page), never as waiting.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from agentco import people as roster
from agentco import roles as role_registry
from agentco.catalog import DEFAULT_MARKETPLACE, load_catalog
from agentco.switch import read_company
from agentco.resolver import resolve
from agentco.schema import CompanyConfig, text_of
from agentco.setup_text import MESSAGES, text
from agentco.who import everyone, find_agents, items, norm


class BotUsersError(Exception):
    def __init__(self, message: str, code: str, status: int = 400):
        super().__init__(message)
        self.code, self.status = code, status


def _iso(value: Any) -> Optional[str]:
    return value.isoformat() if value is not None and hasattr(value, "isoformat") else value


class BotUsers:
    def __init__(self, company_dir: Path, store_for: Callable[[], Any], marketplace: Path = DEFAULT_MARKETPLACE,
                 telegram: Optional[Callable[..., Any]] = None, restart: Optional[Callable[[Path], Any]] = None):
        self.company_dir = Path(company_dir)
        self.restart = restart                          # the running company, started again (the owner's chat)
        self.marketplace = Path(marketplace)
        self.store_for = store_for                      # the company's database (the web sign-in's), or an error
        self.telegram = telegram                        # tg_call(token, method, **params); tests give a fake

    # ---------------------------------------------------------------- reading
    def _contacts(self, lang: str):
        from agentco.runtime.conversations import Contacts
        try:
            return Contacts(self.store_for())
        except Exception:  # noqa: BLE001 — no database yet, or not reachable
            raise BotUsersError(text("people.no_db", lang), "people.no_db", 503) from None

    def _company(self) -> Dict[str, Any]:
        return read_company(self.company_dir / "company.yaml")[1]

    def _plan(self, data: Dict[str, Any]):
        return resolve(load_catalog(self.marketplace, company_dir=self.company_dir), CompanyConfig(**data))

    def _choices(self, plan, lang: str) -> Dict[str, Any]:
        """What a person can be given: the installed departments with their agents (one entry for an agent's copies),
        and the bots and apps people use (`members` fronts)."""
        cat = load_catalog(self.marketplace, company_dir=self.company_dir)
        departments = []
        for dept_id, dept in sorted(plan.departments.items(), key=lambda kv: (getattr(cat.departments.get(kv[0]), "number", 99), kv[0])):
            spec = cat.departments.get(dept_id)
            agents, seen = [], set()
            for aid in dept.agents:
                base = aid.split("#", 1)[0]
                if base in seen:
                    continue
                seen.add(base)
                ra = plan.agents[aid]
                agents.append({"id": base, "name": ra.name, "persona": ra.persona or ""})
            departments.append({"id": dept_id, "name": text_of(spec.name, lang) if spec else dept_id, "agents": agents})
        fronts = [{"id": fid, "label": f.get("label") or fid, "type": f.get("type")}
                  for fid, f in plan.fronts.items() if f.get("access") == "members"]
        return {"departments": departments, "fronts": fronts}

    def _ask(self, spec: Any, plan, choices: Dict[str, Any], with_roles: bool = False) -> Dict[str, Any]:
        """A person's can_ask as the page shows and edits it: everyone, or departments and agents (unknown names
        listed apart: the running company ignores them). Not set means everyone, unless they hold roles (then nothing
        beyond the roles)."""
        if spec is None and with_roles:
            return {"everyone": False, "unset": True, "departments": [], "agents": [], "unknown": []}
        if spec is None:
            return {"everyone": True, "unset": True, "departments": [], "agents": [], "unknown": []}
        if everyone(spec):
            return {"everyone": True, "unset": False, "departments": [], "agents": [], "unknown": []}
        depts = {d["id"] for d in choices["departments"]}
        bases = {a["id"] for d in choices["departments"] for a in d["agents"]}
        out: Dict[str, Any] = {"everyone": False, "unset": False, "departments": [], "agents": [], "unknown": []}
        for item in items(spec):
            if item in depts:
                out["departments"].append(item)
                continue
            found = sorted({a.split("#", 1)[0] for a in find_agents(plan.agents, item)} & bases)
            if found:
                out["agents"] += [a for a in found if a not in out["agents"]]
            else:
                out["unknown"].append(item)
        return out

    def overview(self, lang: str) -> Dict[str, Any]:
        data = self._company()
        plan = self._plan(data)
        choices = self._choices(plan, lang)
        labels = {f["id"]: f["label"] for f in choices["fronts"]} | {fid: f.get("label") or fid for fid, f in plan.fronts.items()}
        contacts = {int(c["telegram_id"]): c for c in self._contacts(lang).all()}
        listed = list(data.get("people") or [])
        member_ids = {int(p["telegram_id"]) for p in listed if str(p.get("telegram_id") or "").lstrip("-").isdigit()}
        defs = role_registry.listed(data)
        staff = [e for e in self._staff_with_roles(defs) if int(e["telegram_id"]) not in member_ids]

        def account(c: Optional[Dict[str, Any]]) -> Dict[str, Any]:
            if not c:
                return {"username": None, "tg_name": "", "front": None, "front_label": "", "messages": 0,
                        "first_seen": None, "last_seen": None}
            return {"username": c["username"], "tg_name": " ".join(x for x in (c["first_name"], c["last_name"]) if x),
                    "front": c["front"], "front_label": labels.get(c["front"], c["front"]), "messages": c["messages"],
                    "first_seen": _iso(c["first_seen"]), "last_seen": _iso(c["last_seen"]), "language": c["language"]}
        members = []
        for p in listed:
            tid = int(p["telegram_id"]) if str(p.get("telegram_id") or "").lstrip("-").isdigit() else None
            members.append({"key": str(tid) if tid is not None else str(p.get("name")), "telegram_id": tid,
                            "name": str(p.get("name") or ""), "role": str(p.get("role") or ""), "owner": bool(p.get("owner")),
                            "ask": self._ask(p.get("can_ask"), plan, choices, bool(role_registry.held(p.get("roles"), defs))),
                            "fronts": p.get("fronts"), "approver_for": list(p.get("approver_for") or []),
                            "auto_approve": list(p.get("auto_approve") or []),
                            "roles": [r for r in p.get("roles") or [] if isinstance(r, str)], "source": "people",
                            **account(contacts.get(tid) if tid is not None else None)})
        for e in staff:                                  # their roles, given on the Staff page: changed there
            tid = int(e["telegram_id"])
            member_ids.add(tid)
            mine = role_registry.effective(None, e, defs) or {}
            members.append({"key": f"staff:{e['id']}", "telegram_id": tid, "name": e["full_name"],
                            "role": e.get("position") or "", "owner": False, "ask": self._ask(mine.get("can_ask"), plan, choices),
                            "fronts": None, "approver_for": list(mine.get("approver_for") or []), "auto_approve": [],
                            "roles": list(mine.get("roles") or []), "source": "staff",
                            **account(contacts.get(tid))})
        members.sort(key=lambda m: (not m["owner"], m["name"].lower()))
        names: Dict[str, int] = {}
        for c in contacts.values():
            key = norm(f"{c['first_name']} {c['last_name']}")
            names[key] = names.get(key, 0) + 1
        for m in members:
            names[norm(m["name"])] = names.get(norm(m["name"]), 0) + 1
        waiting, hidden = [], []
        for tid, c in contacts.items():
            if tid in member_ids:
                continue
            row = {"key": str(tid), "telegram_id": tid, **account(c),
                   "same_name": names.get(norm(f"{c['first_name']} {c['last_name']}"), 0) > 1,
                   "hidden_at": _iso(c["hidden_at"]), "hidden_by": c["hidden_by"]}
            (hidden if c["hidden_at"] else waiting).append(row)
        return {"waiting": waiting, "members": members, "hidden": hidden, **choices,
                "roles": [{"id": rid, "name": role_registry.name_of(r, lang)} for rid, r in defs.items()],
                "counts": {"waiting": len(waiting), "members": len(members), "hidden": len(hidden)}}

    def _staff_with_roles(self, defs: Dict[str, Any]) -> List[Dict[str, Any]]:
        """The people working here with a bound Telegram account and a role the company has (none without roles)."""
        if not defs:
            return []
        from agentco.apps.staff.models import Employee
        try:
            store = self.store_for()
            with store.using():
                rows = store.manager(Employee).holding(list(defs))
        except Exception:  # noqa: BLE001 — no staff list here yet: nobody from it
            return []
        return [r for r in rows if r.get("telegram_id") is not None]

    # ---------------------------------------------------------------- changing
    def _clean_ask(self, value: Any, plan, choices: Dict[str, Any], lang: str, roles: Any = ()) -> Any:
        if value == "*" or (isinstance(value, list) and "*" in value):
            return "*"
        picked = [str(v).strip() for v in (value or []) if str(v).strip()] if isinstance(value, list) else []
        if not picked and roles:
            return []                                                   # their roles say whom they may ask
        if not picked:
            raise BotUsersError(text("people.ask_empty", lang), "people.ask_empty")
        known = {d["id"] for d in choices["departments"]} | {a["id"] for d in choices["departments"] for a in d["agents"]}
        unknown = [v for v in picked if v not in known]
        if unknown:
            raise BotUsersError(text("people.ask_unknown", lang, items=", ".join(unknown[:5])), "people.ask_unknown")
        depts = {d["id"] for d in choices["departments"]}
        chosen = [v for v in picked if v in depts]                      # an agent inside a chosen department is implied
        chosen += [v for v in picked if v not in depts and v.split(".", 1)[0] not in chosen]
        return list(dict.fromkeys(chosen))

    def _clean_fronts(self, value: Any, choices: Dict[str, Any], lang: str) -> Optional[List[str]]:
        if value is None or value == "*":
            return None
        picked = [str(v) for v in (value or [])]
        allowed = [f["id"] for f in choices["fronts"]]
        unknown = [v for v in picked if v not in allowed]
        if unknown:
            raise BotUsersError(text("people.front_unknown", lang, items=", ".join(unknown[:5])), "people.front_unknown")
        if not picked:
            raise BotUsersError(text("people.front_empty", lang), "people.front_empty")
        return None if sorted(picked) == sorted(allowed) else picked

    def _clean_roles(self, value: Any, data: Dict[str, Any], lang: str) -> Optional[List[str]]:
        """The roles ticked (None: the page sent none, nothing changes)."""
        if value is None:
            return None
        picked = [str(v) for v in value] if isinstance(value, list) else []
        unknown = [v for v in picked if v not in role_registry.listed(data)]
        if unknown:
            raise BotUsersError(text("roles.unknown", lang, items=", ".join(unknown[:5])), "roles.unknown")
        return list(dict.fromkeys(picked))

    @staticmethod
    def _scopes(choices: Dict[str, Any]) -> set:
        """What approvals can be given for: an installed department, or one of its agents ("marketing.ads")."""
        return {d["id"] for d in choices["departments"]} | {a["id"] for d in choices["departments"] for a in d["agents"]}

    def _clean_approver(self, value: Any, choices: Dict[str, Any]) -> List[str]:
        known = self._scopes(choices)
        return list(dict.fromkeys(str(v) for v in (value or []) if str(v) in known)) if isinstance(value, list) else []

    def _clean_auto(self, value: Any, choices: Dict[str, Any]) -> Optional[List[str]]:
        """The departments / agents ("*" = all) whose approvals of their own requests run without the button; None:
        the page sent none, nothing changes."""
        if value is None:
            return None
        if value == "*" or (isinstance(value, list) and "*" in value):
            return ["*"]
        return self._clean_approver(value, choices)

    def _member(self, data: Dict[str, Any], key: str, lang: str) -> Dict[str, Any]:
        for p in data.get("people") or []:
            if str(p.get("telegram_id")) == str(key) or (p.get("telegram_id") is None and str(p.get("name")) == str(key)):
                return p
        raise BotUsersError(text("people.missing", lang), "people.missing", 404)

    def grant(self, body: Dict[str, Any], by: str, lang: str) -> Dict[str, Any]:
        """Access for an account that has written to a bot: its name in the company, role, whom it may ask, which bots,
        which approvals it decides. Told in Telegram when `notify`."""
        try:
            tid = int(str(body.get("telegram_id") or "").strip())
        except ValueError:
            raise BotUsersError(text("people.unknown_account", lang), "people.unknown_account") from None
        contacts = self._contacts(lang)
        contact = contacts.get(tid)
        if contact is None:
            raise BotUsersError(text("people.unknown_account", lang), "people.unknown_account", 404)
        data = self._company()
        listed = data.get("people") or []
        if any(str(p.get("telegram_id")) == str(tid) for p in listed):
            raise BotUsersError(text("people.already", lang), "people.already", 409)
        name = " ".join(str(body.get("name") or "").split())[:100]
        if not name:
            raise BotUsersError(text("people.name_empty", lang), "people.name_empty")
        if any(norm(p.get("name") or "") == norm(name) for p in listed):
            raise BotUsersError(text("people.name_taken", lang, name=name), "people.name_taken", 409)
        plan = self._plan(data)
        choices = self._choices(plan, lang)
        roles = self._clean_roles(body.get("roles"), data, lang)
        can_ask = self._clean_ask(body.get("can_ask"), plan, choices, lang, roles)
        fronts = self._clean_fronts(body.get("fronts"), choices, lang)
        approver_for = self._clean_approver(body.get("approver_for"), choices)
        auto = self._clean_auto(body.get("auto_approve"), choices) or []
        role = " ".join(str(body.get("role") or "").split())[:100]
        person = roster.add_person(self.company_dir, name, tid, role=role, approver_for=approver_for, fronts=fronts, can_ask=can_ask,
                                   roles=roles, auto_approve=auto)
        if contact.get("hidden_at"):
            contacts.hide(tid, None)
        told = bool(body.get("notify", True)) and self._tell(contact, plan, data)
        return {"person": person, "told": told, "username": contact.get("username"),
                "message": text("people.granted_told" if told else "people.granted", lang, name=name)}

    def change(self, body: Dict[str, Any], by: str, lang: str) -> Dict[str, Any]:
        data = self._company()
        person = self._member(data, str(body.get("key") or ""), lang)
        if person.get("owner"):
            raise BotUsersError(text("people.owner", lang), "people.owner", 409)
        plan = self._plan(data)
        choices = self._choices(plan, lang)
        roles = self._clean_roles(body.get("roles"), data, lang)
        can_ask = self._clean_ask(body.get("can_ask"), plan, choices, lang,
                                  roles if roles is not None else person.get("roles"))
        fronts = self._clean_fronts(body.get("fronts"), choices, lang)
        approver_for = self._clean_approver(body.get("approver_for"), choices)
        who = str(person.get("telegram_id") or person.get("name"))
        done = roster.set_access(self.company_dir, who, can_ask=can_ask, approver_for=approver_for, fronts=fronts,
                                 role=" ".join(str(body.get("role") or "").split())[:100], roles=roles,
                                 auto_approve=self._clean_auto(body.get("auto_approve"), choices))
        return {"person": done, "message": text("people.changed", lang, name=done.get("name"))}

    def auto(self, body: Dict[str, Any], by: str, lang: str) -> Dict[str, Any]:
        """Only which approvals of this person's own requests run without the button: the one access setting the owner
        has too (docs/permissions.md → Approvals → Without the button). {key, auto_approve: "*" | [departments, agents]}."""
        data = self._company()
        person = self._member(data, str(body.get("key") or ""), lang)
        choices = self._choices(self._plan(data), lang)
        done = roster.set_auto_approve(self.company_dir, str(person.get("telegram_id") or person.get("name")),
                                       self._clean_auto(body.get("auto_approve"), choices) or [])
        return {"person": done, "message": text("people.auto_changed", lang, name=done.get("name"))}

    def remove(self, body: Dict[str, Any], by: str, lang: str) -> Dict[str, Any]:
        data = self._company()
        person = self._member(data, str(body.get("key") or ""), lang)
        if person.get("owner"):
            raise BotUsersError(text("people.owner", lang), "people.owner", 409)
        done = roster.remove_person(self.company_dir, str(person.get("telegram_id") or person.get("name")))
        return {"person": done, "message": text("people.removed", lang, name=done.get("name"))}

    def make_owner(self, body: Dict[str, Any], by: str, lang: str) -> Dict[str, Any]:
        """The owner in the bots becomes this Telegram account (docs/permissions.md → The owner's Telegram): one that has
        written to a bot in a private chat, so the bot can reach it. {telegram_id, name, keep_previous}: the previous
        owner keeps access to every agent unless keep_previous is false. The running company restarts so the owner's
        notices go to the new chat; the new owner is told in Telegram."""
        try:
            tid = int(str(body.get("telegram_id") or "").strip())
        except ValueError:
            raise BotUsersError(text("people.unknown_account", lang), "people.unknown_account") from None
        contact = self._contacts(lang).get(tid)
        if contact is None:
            raise BotUsersError(text("people.owner_unknown", lang), "people.owner_unknown", 404)
        data = self._company()
        listed = data.get("people") or []
        if any(p.get("owner") and str(p.get("telegram_id")) == str(tid) for p in listed):
            raise BotUsersError(text("people.owner_same", lang), "people.owner_same", 409)
        mine = next((p for p in listed if str(p.get("telegram_id")) == str(tid)), None)
        name = " ".join(str(body.get("name") or "").split())[:100] or str((mine or {}).get("name") or "")
        if not name:
            raise BotUsersError(text("people.name_empty", lang), "people.name_empty")
        if any(norm(p.get("name") or "") == norm(name) and str(p.get("telegram_id")) != str(tid) and not p.get("owner")
               for p in listed):
            raise BotUsersError(text("people.name_taken", lang, name=name), "people.name_taken", 409)
        keep = body.get("keep_previous") is not False
        try:
            done = roster.set_owner(self.company_dir, tid, name, keep_previous=keep)
        except roster.PeopleError as exc:
            raise BotUsersError(text("people.owner_same", lang), exc.code, 409) from None
        if contact.get("hidden_at"):
            self._contacts(lang).hide(tid, None)
        restarted = bool(self.restart(self.company_dir)) if self.restart else False
        told = self._tell(contact, self._plan(self._company()), self._company(), words="owner_now")
        previous = done["previous"] or {}
        key = "people.owner_changed" if restarted else "people.owner_saved"
        return {"owner": done["owner"], "previous": previous, "kept": keep, "restarted": restarted, "told": told,
                "username": contact.get("username"),
                "message": text(key, lang, name=done["owner"].get("name"), old=previous.get("name") or "—")}

    def hide(self, body: Dict[str, Any], by: str, lang: str, hidden: bool = True) -> Dict[str, Any]:
        try:
            tid = int(str(body.get("telegram_id") or "").strip())
        except ValueError:
            raise BotUsersError(text("people.unknown_account", lang), "people.unknown_account") from None
        if hidden and any(str(p.get("telegram_id")) == str(tid) for p in self._company().get("people") or []):
            raise BotUsersError(text("people.hide_member", lang), "people.hide_member", 409)
        if not self._contacts(lang).hide(tid, by if hidden else None):
            raise BotUsersError(text("people.unknown_account", lang), "people.unknown_account", 404)
        return {"message": text("people.hidden" if hidden else "people.shown", lang)}

    # ---------------------------------------------------------------- telling the person
    def _tell(self, contact: Dict[str, Any], plan, data: Dict[str, Any], words: str = "access_granted") -> bool:
        """The bot they wrote to tells them they have access (or are now the owner: `words`), in their Telegram language
        when the bot speaks it."""
        front = plan.fronts.get(contact.get("front") or "") or plan.fronts.get("main") or {}
        token_env = front.get("token_env") if front.get("type") == "telegram" else None
        from agentco.envfile import read_env
        token = read_env(self.company_dir / ".env").get(token_env or "") if token_env else None
        if not token:
            return False
        lang = str(contact.get("language") or "")[:2]
        lang = lang if lang in ("uz", "ru", "en") else str((data.get("company") or {}).get("language") or "uz")
        said = MESSAGES[words].get(lang, MESSAGES[words]["en"])
        send = self.telegram
        if send is None:
            from agentco.runtime.telegram import tg_call as send
        try:
            send(token, "sendMessage", chat_id=int(contact["telegram_id"]),
                 text=said.format(company=(data.get("company") or {}).get("name") or ""))
            return True
        except Exception:  # noqa: BLE001 — they have access either way; the page says they were not told
            return False
