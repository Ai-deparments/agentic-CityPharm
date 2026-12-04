"""Telegram groups the company's bots are in: company.yaml `groups:` (docs/fronts.md → Groups), the one source of truth.

A bot added to a group (or a group that writes to it for the first time) is listed here as pending by the running bot
(runtime/api.py CompanyAPI.group_seen); it answers nothing there until the group is approved with one department —
on the Groups page (apps/pages/services/groups.py), with `hrapp groups approve`, or with the owner's buttons in
Telegram. Then everyone in the group, the owner included, may ask only that department there. A blocked group gets
nothing, and the bot leaves it. The groups linked in the terminal setup (a department's or agent's `telegram_chat`)
count as approved; an entry here for the same chat and bot wins over the link.

An approved group can also have features switched on (`features: {attendance: {branch: …}}`): what an installed
package's chat commands do there (runtime/packages.py App.chat_command; feature_on, set_feature).

Every change is written under the same company.yaml lock as people.py (switch.locked), keeping the file's other keys
and its header comments, and the running company applies it without a restart (it re-reads the file when it changes).
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence, Tuple

from .switch import locked, read_company, write_company

STATUSES = ("pending", "approved", "blocked", "left")
MEMBER_STATUSES = ("member", "administrator", "creator", "restricted")    # Telegram: the bot is in the group
GONE_STATUSES = ("left", "kicked")                                         # … it is not


class GroupError(ValueError):
    """A change that cannot be made; `code` is a setup_text.TEXT key (groups.*)."""

    def __init__(self, message: str, code: str):
        super().__init__(message)
        self.code = code


def chat_id(value: Any) -> str:
    """A Telegram chat id as company.yaml keeps it (text). Raises GroupError for anything else."""
    text = str(value).strip() if value is not None and not isinstance(value, bool) else ""
    if not re.fullmatch(r"-?\d{1,20}", text):
        raise GroupError(f"'{value}' is not a Telegram chat id", "groups.chat")
    return text


def groups(company_dir: Path) -> List[Dict[str, Any]]:
    _, data = read_company(Path(company_dir) / "company.yaml")
    return listed(data)


def listed(data: Mapping[str, Any]) -> List[Dict[str, Any]]:
    """company.yaml `groups:` as dicts, a hand-edited entry without its `front` or `status` read with the defaults."""
    out = []
    for g in data.get("groups") or []:
        if isinstance(g, dict) and g.get("chat") is not None:
            out.append({**g, "chat": str(g["chat"]).strip(), "front": str(g.get("front") or "main"),
                        "status": str(g.get("status") or "pending")})
    return out


def linked(data: Mapping[str, Any]) -> List[Dict[str, Any]]:
    """The groups linked in the terminal setup: a department's `telegram_chat`, or an agent's (dept.agent), group chats
    only (a negative id; a positive one is a person's private chat). They count as approved for every bot that reaches
    them."""
    out = []
    for dept_id, d in (data.get("departments") or {}).items():
        if not isinstance(d, dict):
            continue
        if re.fullmatch(r"-\d+", str(d.get("telegram_chat") or "").strip()):
            out.append({"chat": str(d["telegram_chat"]).strip(), "department": dept_id, "agent": None})
        for local, a in (d.get("agents") or {}).items():
            if isinstance(a, dict) and re.fullmatch(r"-\d+", str(a.get("telegram_chat") or "").strip()):
                out.append({"chat": str(a["telegram_chat"]).strip(), "department": dept_id, "agent": f"{dept_id}.{local}"})
    return out


def find(entries: Sequence[Dict[str, Any]], chat: str, front: str = "main") -> Optional[Dict[str, Any]]:
    chat, front = str(chat).strip(), front or "main"
    return next((g for g in entries if str(g.get("chat")).strip() == chat and (g.get("front") or "main") == front), None)


FEATURE = re.compile(r"[a-z][a-z0-9_-]{0,31}")
# Group features of the platform itself, beside the ones packages declare (CompanyAPI.group_listens):
PLATFORM_FEATURES = {
    "listen": {"en": "Answers every message, not only the ones that name or answer the bot",
               "uz": "Botni chaqirmasa ham har bir xabarga javob beradi"},
}


def feature_on(entry: Optional[Mapping[str, Any]], name: str) -> Optional[Dict[str, Any]]:
    """The settings of a group's feature (`features:`, what a package's chat commands do there: `attendance` …) when the
    company switched it on — `attendance: true`, or a mapping of its settings (`{branch: Chilonzor}`) without
    `enabled: false` — else None. Whether the group itself is approved is the caller's question."""
    features = (entry or {}).get("features")
    value = features.get(name) if isinstance(features, Mapping) else None
    if value is True:
        return {}
    if isinstance(value, Mapping) and value.get("enabled", True) is not False:
        return {str(k): v for k, v in value.items() if k != "enabled"}
    return None


def _stamp(data: Mapping[str, Any]) -> str:
    from .runtime.clock import company_stamp
    return company_stamp(str((data.get("company") or {}).get("timezone") or "") or None)


def _entry(data: Dict[str, Any], chat: str, front: str) -> Optional[Dict[str, Any]]:
    """The raw entry in `data` (to change it in place)."""
    for g in data.get("groups") or []:
        if isinstance(g, dict) and str(g.get("chat")).strip() == chat and (g.get("front") or "main") == front:
            return g
    return None


def _clean(text: Any, limit: int = 128) -> str:
    return " ".join(str(text or "").split())[:limit]


@locked
def add_pending(company_dir: Path, chat: Any, title: str = "", front: str = "main", added_by: str = "",
                again: bool = False) -> Tuple[Dict[str, Any], bool]:
    """A group the bot is in, waiting for the company's approval. (entry, True) when this listed it — new, or back
    after the bot had left (`again`: the bot was just added to it, so a pending one is announced again too) — and the
    bot should say so once; (entry, False) when nothing changed. A blocked or approved group stays as it is."""
    chat = chat_id(chat)
    front = front or "main"
    path = Path(company_dir) / "company.yaml"
    header, data = read_company(path)
    entry = _entry(data, chat, front)
    if entry is not None:
        status = entry.get("status") or "pending"
        if status in ("approved", "blocked") or (status == "pending" and not again):
            return dict(entry), False
        entry.update({"status": "pending", "title": _clean(title) or entry.get("title") or "",
                      "added_by": _clean(added_by) or entry.get("added_by") or "", "added_at": _stamp(data)})
    else:
        entry = {"chat": chat, "title": _clean(title), "front": front, "status": "pending",
                 "added_by": _clean(added_by), "added_at": _stamp(data)}
        data.setdefault("groups", [])
        if data["groups"] is None:
            data["groups"] = []
        data["groups"].append(entry)
    write_company(path, header, data)
    return dict(entry), True


def _check(department: str, agent: Optional[str], known: Optional[Mapping[str, Sequence[str]]]) -> None:
    if known is None:
        return
    if department not in known:
        raise GroupError(f"department '{department}' is not installed", "groups.department")
    if agent and agent not in known[department]:
        raise GroupError(f"'{agent}' is not an agent of {department}", "groups.agent")


@locked
def approve(company_dir: Path, chat: Any, department: str, agent: Optional[str] = None, front: str = "main",
            title: Optional[str] = None, known: Optional[Mapping[str, Sequence[str]]] = None) -> Dict[str, Any]:
    """The group works with `department` from now on (`agent`: one of its agents answers instead of its head); a group
    not listed yet (a setup link, a chat id given in the terminal) is added. `known`: the installed departments and
    their agents, checked when given."""
    chat = chat_id(chat)
    front = front or "main"
    department = str(department or "").strip()
    agent = str(agent).strip() if agent else None
    if not department:
        raise GroupError("choose the group's department", "groups.no_department")
    if agent and not agent.startswith(department + "."):
        raise GroupError(f"'{agent}' is not an agent of {department}", "groups.agent")
    _check(department, agent, known)
    path = Path(company_dir) / "company.yaml"
    header, data = read_company(path)
    entry = _entry(data, chat, front)
    if entry is None:
        entry = {"chat": chat, "title": _clean(title), "front": front, "added_at": _stamp(data)}
        if data.get("groups") is None:
            data["groups"] = []
        data["groups"].append(entry)
    entry["status"] = "approved"
    entry["department"] = department
    if agent:
        entry["agent"] = agent
    else:
        entry.pop("agent", None)
    if title:
        entry["title"] = _clean(title)
    write_company(path, header, data)
    return dict(entry)


def _set_status(company_dir: Path, chat: Any, front: str, status: str, create: Optional[Dict[str, Any]] = None
                ) -> Dict[str, Any]:
    chat = chat_id(chat)
    front = front or "main"
    path = Path(company_dir) / "company.yaml"
    header, data = read_company(path)
    entry = _entry(data, chat, front)
    if entry is None:
        if create is None:
            raise GroupError(f"no group {chat} for the bot '{front}'", "groups.missing")
        entry = {"chat": chat, "title": _clean(create.get("title")), "front": front, "added_at": _stamp(data)}
        if data.get("groups") is None:
            data["groups"] = []
        data["groups"].append(entry)
    entry["status"] = status
    write_company(path, header, data)
    return dict(entry)


@locked
def block(company_dir: Path, chat: Any, front: str = "main", title: str = "") -> Dict[str, Any]:
    """Nothing in this group reaches an agent any more, and the bot leaves it. A group linked in the setup gets an
    entry of its own that says so."""
    return _set_status(company_dir, chat, front, "blocked", create={"title": title})


@locked
def unblock(company_dir: Path, chat: Any, front: str = "main") -> Dict[str, Any]:
    """Back to waiting: it has to be approved again (the department it had is kept, as a suggestion)."""
    path = Path(company_dir) / "company.yaml"
    _, data = read_company(path)
    entry = find(listed(data), chat_id(chat), front)
    if entry is None or entry["status"] != "blocked":
        raise GroupError("this group is not blocked", "groups.not_blocked")
    return _set_status(company_dir, chat, front, "pending")


@locked
def left(company_dir: Path, chat: Any, front: str = "main") -> Optional[Dict[str, Any]]:
    """The bot was removed from the group (or left it). A blocked group stays blocked; one never listed stays unlisted."""
    chat = chat_id(chat)
    path = Path(company_dir) / "company.yaml"
    header, data = read_company(path)
    entry = _entry(data, chat, front or "main")
    if entry is None or (entry.get("status") or "pending") in ("blocked", "left"):
        return dict(entry) if entry else None
    entry["status"] = "left"
    write_company(path, header, data)
    return dict(entry)


@locked
def retitle(company_dir: Path, chat: Any, title: str, front: str = "main") -> Optional[Dict[str, Any]]:
    """The group's new name in Telegram."""
    chat, title = chat_id(chat), _clean(title)
    path = Path(company_dir) / "company.yaml"
    header, data = read_company(path)
    entry = _entry(data, chat, front or "main")
    if entry is None or not title or entry.get("title") == title:
        return dict(entry) if entry else None
    entry["title"] = title
    write_company(path, header, data)
    return dict(entry)


@locked
def moved(company_dir: Path, old: Any, new: Any, front: str = "main", title: str = "",
          link: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
    """A group that became a supergroup gets a new chat id from Telegram: its entry moves with it, approved or blocked
    as it was (`link`: a setup link {department, agent} for the old id, kept as an approved entry for the new one).
    Telegram tells both chats; the second call finds nothing left to move."""
    old, new, front = chat_id(old), chat_id(new), front or "main"
    path = Path(company_dir) / "company.yaml"
    header, data = read_company(path)
    if _entry(data, new, front) is not None:
        return None
    entry = _entry(data, old, front)
    if entry is not None:
        entry["chat"] = new
        if title:
            entry["title"] = _clean(title)
    elif link is not None and link.get("department"):
        entry = {"chat": new, "title": _clean(title), "front": front, "status": "approved",
                 "department": link["department"], "added_at": _stamp(data)}
        if link.get("agent"):
            entry["agent"] = link["agent"]
        if data.get("groups") is None:
            data["groups"] = []
        data["groups"].append(entry)
    else:
        return None
    write_company(path, header, data)
    return dict(entry)


@locked
def set_feature(company_dir: Path, chat: Any, name: str, on: bool, front: str = "main",
                settings: Optional[Mapping[str, Any]] = None) -> Dict[str, Any]:
    """Switch one feature of a group on or off (`features: {name: {…settings}}`; off keeps its settings with
    `enabled: false`). `settings` (on): replace them. A group linked in the setup gets an entry of its own, approved
    for its department, as approve() gives it."""
    chat, front = chat_id(chat), front or "main"
    name = str(name or "").strip()
    if not FEATURE.fullmatch(name):
        raise GroupError(f"'{name}' is not a feature name", "groups.feature")
    path = Path(company_dir) / "company.yaml"
    header, data = read_company(path)
    entry = _entry(data, chat, front)
    if entry is None:
        link = next((x for x in linked(data) if x["chat"] == chat), None)
        if link is None:
            raise GroupError(f"no group {chat} for the bot '{front}'", "groups.missing")
        entry = {"chat": chat, "title": "", "front": front, "status": "approved", "department": link["department"],
                 "added_at": _stamp(data)}
        if link.get("agent"):
            entry["agent"] = link["agent"]
        if data.get("groups") is None:
            data["groups"] = []
        data["groups"].append(entry)
    features = entry.get("features") if isinstance(entry.get("features"), dict) else {}
    old = features.get(name)
    kept = {k: v for k, v in old.items() if k != "enabled"} if isinstance(old, dict) else {}
    if on:
        features[name] = {str(k): v for k, v in (settings if settings is not None else kept).items() if k != "enabled"}
    else:
        features[name] = {**kept, "enabled": False}
    entry["features"] = features
    write_company(path, header, data)
    return dict(entry)


@locked
def remove(company_dir: Path, chat: Any, front: str = "main") -> Dict[str, Any]:
    """The company forgets the group. If the bot is still in it, its next message lists it as pending again; a group
    linked in the setup goes back to that link."""
    chat = chat_id(chat)
    path = Path(company_dir) / "company.yaml"
    header, data = read_company(path)
    entry = _entry(data, chat, front or "main")
    if entry is None:
        raise GroupError(f"no group {chat} for the bot '{front}'", "groups.missing")
    data["groups"].remove(entry)
    if not data["groups"]:
        data.pop("groups")
    write_company(path, header, data)
    return dict(entry)


# ------------------------------------------------------------------ talking to Telegram (outside the running bot)

def token_env(data: Mapping[str, Any], front: str) -> Optional[str]:
    """The .env variable with the bot token of `front`, as resolver._resolve_fronts names it; None for an API front."""
    fr = (data.get("fronts") or {}).get(front)
    if front == "main" and not fr:
        return str((data.get("channels") or {}).get("telegram_bot_env") or "TELEGRAM_BOT_TOKEN")
    if not isinstance(fr, dict) or (fr.get("type") or "telegram") != "telegram":
        return None
    return str(fr.get("token_env") or f"{front.upper().replace('-', '_')}_BOT_TOKEN")


def employees_front(data: Mapping[str, Any]) -> str:
    """The bot the company's employees write to (the owner, 2026-11-20/21: employees use the onboarding bot, the main
    bot is for the owner and managers): the hr-materials package's `front` when it names a Telegram front the company
    has, else `onboarding` when the company has that Telegram front, else `main`. The Staff page's invite links lead
    to it, as do the recruiter's for a hired person (recruitment/yollash/onboarding.py)."""
    fronts = data.get("fronts") or {}

    def telegram(fid: str) -> bool:
        fr = fronts.get(fid)
        return isinstance(fr, dict) and (fr.get("type") or "telegram") == "telegram"
    pkg = (data.get("packages") or {}).get("hr-materials")
    config = (pkg.get("config") or {}) if isinstance(pkg, dict) else {}
    want = str((config or {}).get("front") or "").strip()
    if want and (telegram(want) or (want == "main" and "main" not in fronts)):
        return want
    return "onboarding" if telegram("onboarding") else "main"


def bot_call(company_dir: Path, front: str, method: str, telegram: Optional[Callable[..., Any]] = None,
             **params: Any) -> bool:
    """One Bot API call as the bot of `front` (its token from the company's .env, never shown): True when Telegram
    took it. Used by the page and the terminal to tell a group it was approved, or to leave a blocked one; the running
    bot also leaves a blocked group the next time it hears from it."""
    from .envfile import read_env
    _, data = read_company(Path(company_dir) / "company.yaml")
    var = token_env(data, front or "main")
    token = read_env(Path(company_dir) / ".env").get(var or "") if var else None
    if not token:
        return False
    if telegram is None:
        from .runtime.telegram import tg_call as telegram
    try:
        telegram(token, method, **params)
        return True
    except Exception:  # noqa: BLE001 — the change stands either way; the caller says Telegram was not told
        return False
