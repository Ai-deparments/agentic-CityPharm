"""People who may use the company's bots and apps (its fronts): the `people:` list in company.yaml (the one source of truth).

The owner is linked by `agentco setup`; everyone else joins with a one-time invite link (`agentco invite` or `/invite`
in Telegram), or is given access on the Bot users page (apps/pages/services/people.py) after writing to a bot; both add them here. The running bot notices changes to company.yaml by itself (no restart).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

from .switch import locked, read_company, write_company


class PeopleError(ValueError):
    def __init__(self, message: str, code: str):
        super().__init__(message)
        self.code = code


def people(company_dir: Path) -> List[Dict[str, Any]]:
    _, data = read_company(Path(company_dir) / "company.yaml")
    return list(data.get("people") or [])


@locked
def add_person(company_dir: Path, name: str, telegram_id: int, role: str = "", approver_for: Iterable[str] = (),
               fronts: Optional[Iterable[str]] = None, can_ask: Any = None, roles: Optional[Iterable[str]] = None,
               auto_approve: Iterable[str] = ()) -> Dict[str, Any]:
    """`fronts`: the only fronts this person may use (an invite made in the HR bot gives ["hr"]); None = every members
    front. `can_ask`: whom they may ask ("*" or departments / agents), set when they were invited. `roles`: company.yaml
    `roles:` ids they hold (agentco/roles.py), whose rights add to their own. `auto_approve`: the departments / agents
    whose approvals of their own requests run at once (set_auto_approve)."""
    path = Path(company_dir) / "company.yaml"
    header, data = read_company(path)
    listed = data.setdefault("people", [])
    person = next((p for p in listed if p.get("telegram_id") == telegram_id), None)
    if person is None:
        person = {"name": name, "telegram_id": telegram_id, "role": role, "owner": False, "approver_for": list(approver_for)}
        if can_ask is not None:
            person["can_ask"] = can_ask
        if fronts is not None:
            person["fronts"] = list(fronts)
        if roles:
            person["roles"] = list(dict.fromkeys(roles))
        if auto_approve:
            person["auto_approve"] = list(dict.fromkeys(auto_approve))
        listed.append(person)
    else:                                   # the same Telegram account again: refresh, never duplicate
        person.update({"name": name or person.get("name"), "role": role or person.get("role", "")})
        person["approver_for"] = sorted(set(person.get("approver_for") or []) | set(approver_for))
        if fronts is None:
            pass                            # an unrestricted invite never narrows what someone already has
        elif person.get("fronts") is not None:
            person["fronts"] = sorted(set(person["fronts"]) | set(fronts))
        if can_ask is not None and person.get("can_ask") is not None:      # a second invite adds to what they may ask
            person["can_ask"] = "*" if "*" in (can_ask, person["can_ask"]) else sorted(set(_items(person["can_ask"])) | set(_items(can_ask)))
        if roles:
            person["roles"] = list(dict.fromkeys(list(person.get("roles") or []) + list(roles)))
    write_company(path, header, data)
    return person


def _items(value: Any) -> List[str]:
    return [value] if isinstance(value, str) else list(value or [])


@locked
def set_access(company_dir: Path, who: str, can_ask: Any = None, approver_for: Optional[Iterable[str]] = None,
               fronts: Any = "keep", role: Optional[str] = None, roles: Optional[Iterable[str]] = None,
               auto_approve: Optional[Iterable[str]] = None) -> Dict[str, Any]:
    """Change whom a person may ask (`can_ask`: "*" or departments / agents), which approvals they decide (departments
    or single agents), which of those run at once when they ask themselves (`auto_approve`), which fronts they use
    (None = all), their role (job title) and the company.yaml `roles:` they hold (`roles`: [] = none). The running
    company applies it at once (company.yaml is re-read). The name stays: the company's records know the person by it."""
    path = Path(company_dir) / "company.yaml"
    header, data = read_company(path)
    person = _find(data.get("people") or [], who)
    if person.get("owner"):
        raise PeopleError("the owner", "pp.owner_all")
    if can_ask is not None:
        person["can_ask"] = can_ask
    if approver_for is not None:
        person["approver_for"] = list(approver_for)
    if auto_approve is not None:
        _set_auto(person, auto_approve)
    if role is not None:
        person["role"] = role
    if roles is not None:
        if roles:
            person["roles"] = list(dict.fromkeys(roles))
        else:
            person.pop("roles", None)
    if fronts != "keep":
        if fronts is None:
            person.pop("fronts", None)
        else:
            person["fronts"] = list(fronts)
    write_company(path, header, data)
    return person


def _set_auto(person: Dict[str, Any], items: Iterable[str]) -> None:
    picked = list(dict.fromkeys(str(i) for i in items if str(i).strip()))
    if picked:
        person["auto_approve"] = ["*"] if "*" in picked else picked
    else:
        person.pop("auto_approve", None)


@locked
def set_auto_approve(company_dir: Path, who: str, items: Iterable[str]) -> Dict[str, Any]:
    """The departments / agents ("*" = all) whose approvals of this person's OWN requests run at once, without the
    Approve button (docs/permissions.md → Approvals → Without the button). The owner too: the only access setting of
    theirs that changes. What it reaches is still bounded in code: only approvals they may decide, never an amount
    (CompanyAPI.auto_approves). [] = every request waits for the button again."""
    path = Path(company_dir) / "company.yaml"
    header, data = read_company(path)
    person = _find(data.get("people") or [], who)
    _set_auto(person, items)
    write_company(path, header, data)
    return person


@locked
def set_language(company_dir: Path, who: str, language: Optional[str]) -> Dict[str, Any]:
    """The bot's language for one person (uz | ru | en; None = the company's), as they chose it with /til. The running
    company applies it at once (company.yaml is re-read)."""
    if language not in (None, "uz", "ru", "en"):
        raise PeopleError(str(language), "pp.language")
    path = Path(company_dir) / "company.yaml"
    header, data = read_company(path)
    person = _find(data.get("people") or [], who)
    if language is None:
        person.pop("language", None)
    else:
        person["language"] = language
    write_company(path, header, data)
    return person


def _find(listed: List[Dict[str, Any]], who: str) -> Dict[str, Any]:
    key = who.strip().lower()
    found = [p for p in listed if str(p.get("telegram_id")) == key or str(p.get("name", "")).lower() == key]
    if not found:
        found = [p for p in listed if key and key in str(p.get("name", "")).lower()]
    if not found:
        raise PeopleError(f"no one called '{who}'", "pp.missing")
    if len(found) > 1:
        raise PeopleError(", ".join(p["name"] for p in found), "pp.several")
    return found[0]


@locked
def set_owner(company_dir: Path, telegram_id: int, name: str, keep_previous: bool = True) -> Dict[str, Any]:
    """Make this Telegram account the company's owner in its bots (docs/permissions.md → The owner's Telegram): its
    `people:` entry gets `owner: true` (made when it has none; whom it may ask, which bots and roles no longer apply to
    the owner, so they are dropped), and `channels.owner_chat` (where the owner's notices go) becomes its chat. The
    previous owner stays with access to every agent (`keep_previous`) or leaves the list. The running company re-reads
    `people:` at once; the owner's chat is read when it starts, so the page restarts it. {owner, previous}."""
    path = Path(company_dir) / "company.yaml"
    header, data = read_company(path)
    listed = data.setdefault("people", [])
    previous = [p for p in listed if p.get("owner")]
    if any(str(p.get("telegram_id")) == str(telegram_id) for p in previous):
        raise PeopleError("already the owner", "pp.owner_same")
    person = next((p for p in listed if str(p.get("telegram_id")) == str(telegram_id)), None)
    if person is None:
        person = {"name": name, "telegram_id": int(telegram_id), "role": "", "owner": True, "approver_for": []}
        listed.append(person)
    else:
        person.update({"name": name or person.get("name"), "owner": True})
        for key in ("can_ask", "fronts", "roles"):
            person.pop(key, None)
    for old in previous:
        if keep_previous:
            old["owner"] = False
            old["can_ask"] = "*"
        else:
            listed.remove(old)
    data.setdefault("channels", {})["owner_chat"] = str(int(telegram_id))
    write_company(path, header, data)
    return {"owner": person, "previous": previous[0] if previous else None}


@locked
def remove_person(company_dir: Path, who: str) -> Dict[str, Any]:
    path = Path(company_dir) / "company.yaml"
    header, data = read_company(path)
    listed = data.get("people") or []
    person = _find(listed, who)
    if person.get("owner"):
        raise PeopleError("the owner", "pp.owner")
    listed.remove(person)
    write_company(path, header, data)
    return person
