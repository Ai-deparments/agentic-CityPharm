"""Roles the owner makes for the company's people: company.yaml `roles:` (docs/permissions.md → Roles), the one source of
truth, changed here under the same company.yaml lock as people.py, groups.py and branches.py (switch.locked), keeping
the file's other keys and its header comments. The running company applies a change at once (it re-reads the file).

A role is a bundle of rights:

    can_ask        whom its holders may ask: "*", departments, agents or personas (asking a manager includes their
                   team), or nobody ([]: a role that only gives features, like "Xodim")
    approver_for   the departments whose approvals they decide ("*" = every department)
    features       what the installed packages do for them (`attendance`: they are expected at work and check in)

A person holds roles through the staff list (the Staff page: employees.roles, while they work here) and/or their
`people:` entry (`roles: [...]`). Their rights are the union (`effective`), computed in code for every message
(runtime/api.py CompanyAPI.person) and enforced there and in the engine (CompanyAPI.principal, Engine allowed) — never
in a prompt. Someone who holds no role keeps exactly the rules they had before roles existed.

Nothing is forced on a company: the Roles page offers the two usual ones (`STARTER`) while it has none.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional, Tuple

from .schema import ROLE_ID, slug
from .switch import locked, read_company, write_company
from .who import everyone, items

# Offered on the Roles page while the company has no roles (POST /api/roles/starter); the owner changes them after.
STARTER: Dict[str, Dict[str, Any]] = {
    "xodim": {"name": {"en": "Employee", "uz": "Xodim"}, "can_ask": [], "approver_for": [], "features": ["attendance"]},
    "rahbar": {"name": {"en": "Manager", "uz": "Rahbar"}, "can_ask": "*", "approver_for": ["*"], "features": []},
}


class RoleError(ValueError):
    """A change that cannot be made; `code` is a setup_text.TEXT key (roles.*)."""

    def __init__(self, message: str, code: str, **values: Any):
        super().__init__(message)
        self.code, self.values = code, values


# ------------------------------------------------------------------ reading

def _clean_text(value: Any, limit: int = 60) -> str:
    return " ".join(str(value or "").split())[:limit]


def _names(value: Any) -> Dict[str, str]:
    """A role's name as {en, uz}: a plain string is both."""
    if isinstance(value, Mapping):
        en, uz = _clean_text(value.get("en")), _clean_text(value.get("uz"))
        return {"en": en or uz, "uz": uz or en}
    text = _clean_text(value)
    return {"en": text, "uz": text}


def asks(value: Any) -> Any:
    """A role's can_ask as company.yaml keeps it: "*" for everyone, else the list of items ([] = nobody)."""
    return "*" if everyone(value) else items(value)


def approves(value: Any) -> List[str]:
    """approver_for as a list: ["*"] for every department."""
    if everyone(value):
        return ["*"]
    return [str(v).strip() for v in ([value] if isinstance(value, str) else list(value or [])) if str(v).strip()]


def clean(raw: Mapping[str, Any]) -> Dict[str, Any]:
    return {"name": _names(raw.get("name")), "can_ask": asks(raw.get("can_ask")),
            "approver_for": approves(raw.get("approver_for")),
            "features": [str(f).strip() for f in ([raw["features"]] if isinstance(raw.get("features"), str)
                                                  else raw.get("features") or []) if str(f).strip()]}


def listed(data: Mapping[str, Any]) -> Dict[str, Dict[str, Any]]:
    """company.yaml `roles:` as {id: {name: {en, uz}, can_ask, approver_for, features}}, in the file's order; an entry
    with a bad id or no mapping is left out (the plan says so)."""
    out: Dict[str, Dict[str, Any]] = {}
    raw = data.get("roles")
    for rid, role in (raw.items() if isinstance(raw, Mapping) else []):
        if isinstance(role, Mapping) and re.fullmatch(ROLE_ID, str(rid)):
            out[str(rid)] = clean(role)
    return out


def roles(company_dir: Path) -> Dict[str, Dict[str, Any]]:
    return listed(read_company(Path(company_dir) / "company.yaml")[1])


def name_of(role: Mapping[str, Any], lang: str) -> str:
    names = role.get("name") or {}
    return str(names.get(lang) or names.get("en") or names.get("uz") or "")


def with_feature(defs: Mapping[str, Mapping[str, Any]], feature: str) -> List[str]:
    """The roles that give `feature` (the attendance package: whose holders are expected at work)."""
    return [rid for rid, r in defs.items() if feature in (r.get("features") or [])]


def held(ids: Iterable[Any], defs: Mapping[str, Any]) -> List[str]:
    """The role ids among `ids` the company has, once each, in order (an id it no longer has gives nothing)."""
    out: List[str] = []
    for rid in ids or []:
        if isinstance(rid, str) and rid in defs and rid not in out:
            out.append(rid)
    return out


def holders(data: Mapping[str, Any]) -> Dict[str, int]:
    """How many `people:` entries hold each role."""
    out: Dict[str, int] = {}
    for p in data.get("people") or []:
        if isinstance(p, Mapping):
            for rid in set(r for r in p.get("roles") or [] if isinstance(r, str)):
                out[rid] = out.get(rid, 0) + 1
    return out


# ------------------------------------------------------------------ one person's rights

def _union(values: Iterable[Any]) -> Any:
    out: List[str] = []
    for value in values:
        if everyone(value):
            return "*"
        out += [i for i in items(value) if i not in out]
    return out


def effective(entry: Optional[Mapping[str, Any]], employee: Optional[Mapping[str, Any]],
              defs: Mapping[str, Mapping[str, Any]]) -> Optional[Dict[str, Any]]:
    """The person the company knows behind one Telegram account: their `people:` entry (or None) together with the
    employee bound to that account on the staff list (an active one, or None), with the rights of every role either
    holds. None when neither gives access: no entry, and no employee holding a role the company has (binding a Telegram
    account alone is not access).

    - can_ask: the entry's own, plus every role's ("*" from any of them is everyone). An entry without can_ask means
      everyone only while the person holds no role (people added before permissions existed); with a role it adds
      nothing to the roles.
    - approver_for: the entry's, plus every role's ("*" = every department).
    - features: every role's (none without a role).
    - name and role (job title): the entry's, else the employee's name and position.
    - the employee's id and branch are carried (`employee`, `branch`); `roles` lists the roles held; a person known only
      through the staff list is `source: "staff"`.
    - language: the entry's (/til), else the employee's (employees.language); none = the company's.
    Someone with no role keeps their entry as it is (with the employee's id and branch when there is one)."""
    own = list((entry or {}).get("roles") or []) + list((employee or {}).get("roles") or [])
    mine = held(own, defs)
    if not mine:
        if entry is None:
            return None
        if employee is None:
            return dict(entry) if not isinstance(entry, dict) else entry
        return {**entry, "employee": employee.get("id"), "branch": employee.get("branch"),
                **_language(entry, employee)}
    if entry is not None:
        person: Dict[str, Any] = dict(entry)
        base = entry.get("can_ask") if entry.get("can_ask") is not None else []
    else:
        person = {"name": str(employee.get("full_name") or ""), "telegram_id": employee.get("telegram_id"),   # type: ignore[union-attr]
                  "role": str(employee.get("position") or ""), "owner": False, "source": "staff"}           # type: ignore[union-attr]
        base = []
    person["can_ask"] = _union([base] + [defs[r]["can_ask"] for r in mine])
    approve = list(person.get("approver_for") or []) + [d for r in mine for d in defs[r]["approver_for"]]
    person["approver_for"] = ["*"] if "*" in approve or everyone(approve) else list(dict.fromkeys(approve))
    person["features"] = list(dict.fromkeys(f for r in mine for f in defs[r]["features"]))
    person["roles"] = mine
    if employee is not None:
        person["employee"], person["branch"] = employee.get("id"), employee.get("branch")
        person.update(_language(entry, employee))
    return person


def _language(entry: Optional[Mapping[str, Any]], employee: Mapping[str, Any]) -> Dict[str, Any]:
    """The bot's language: the entry's own (/til kept in `people:`), else the staff list's (employees.language)."""
    chosen = (entry or {}).get("language") or employee.get("language")
    return {"language": chosen} if chosen else {}


# ------------------------------------------------------------------ changing (under the company.yaml lock)

def _new_id(data: Mapping[str, Any], names: Mapping[str, str]) -> str:
    taken = set(listed(data)) | set((data.get("roles") or {}) if isinstance(data.get("roles"), Mapping) else ())
    base = slug(names.get("uz") or names.get("en") or "", "role").replace("-", "_")[:28].strip("_") or "role"
    if not re.fullmatch(ROLE_ID, base):
        base = "role"
    rid, n = base, 2
    while rid in taken:
        rid, n = f"{base}_{n}", n + 1
    return rid


def _checked(fields: Mapping[str, Any]) -> Dict[str, Any]:
    from .schema import Role
    entry = clean(fields)
    if not entry["name"]["en"]:
        raise RoleError("a role needs a name", "roles.name")
    try:
        Role(**entry)
    except ValueError as exc:
        raise RoleError(str(exc).splitlines()[0], "roles.invalid") from None
    return entry


def _same_name(data: Mapping[str, Any], names: Mapping[str, str], skip: Optional[str] = None) -> Optional[str]:
    key = {re.sub(r"[\W_]", "", n.casefold()) for n in names.values() if n}
    for rid, r in listed(data).items():
        if rid != skip and key & {re.sub(r"[\W_]", "", n.casefold()) for n in r["name"].values() if n}:
            return rid
    return None


@locked
def save(company_dir: Path, rid: Optional[str], fields: Mapping[str, Any]) -> Tuple[str, Dict[str, Any], bool]:
    """Make a role (`rid` None: its id comes from its name, and never changes) or change one: {name: {en, uz}, can_ask,
    approver_for, features}. (id, role, made). Two roles with the same name are refused."""
    path = Path(company_dir) / "company.yaml"
    header, data = read_company(path)
    entry = _checked(fields)
    current = data.get("roles") if isinstance(data.get("roles"), dict) else {}
    made = rid is None
    if made:
        rid = _new_id(data, entry["name"])
    elif rid not in listed(data):
        raise RoleError(f"no role '{rid}'", "roles.missing")
    other = _same_name(data, entry["name"], skip=rid)
    if other:
        raise RoleError(f"a role called '{entry['name']['en']}' exists already", "roles.taken", name=entry["name"]["en"])
    current = dict(current)
    current[rid] = entry
    data["roles"] = current
    write_company(path, header, data)
    return rid, entry, made  # type: ignore[return-value]


@locked
def remove(company_dir: Path, rid: str) -> Tuple[Dict[str, Any], int]:
    """Forget a role: it leaves company.yaml and every `people:` entry that held it ((the role, how many entries held
    it)). The staff list's holders are the caller's (apps/staff EmployeeManager.drop_role), so a role made later with
    the same id gives nobody anything by surprise."""
    path = Path(company_dir) / "company.yaml"
    header, data = read_company(path)
    found = listed(data).get(rid)
    if found is None:
        raise RoleError(f"no role '{rid}'", "roles.missing")
    data["roles"] = {k: v for k, v in (data.get("roles") or {}).items() if k != rid}
    if not data["roles"]:
        data.pop("roles")
    n = 0
    for p in data.get("people") or []:
        if isinstance(p, dict) and rid in (p.get("roles") or []):
            p["roles"] = [r for r in p["roles"] if r != rid]
            if not p["roles"]:
                p.pop("roles")
            n += 1
    write_company(path, header, data)
    return found, n


@locked
def add_starter(company_dir: Path, offered: Optional[Iterable[str]] = None) -> List[str]:
    """The usual roles (STARTER) the company does not have yet, by id or by name: the ids added. `offered`: the
    features the installed packages offer (a starter role gets only those; None = all of its own)."""
    path = Path(company_dir) / "company.yaml"
    header, data = read_company(path)
    current = dict(data.get("roles") or {}) if isinstance(data.get("roles"), dict) else {}
    have = None if offered is None else set(offered)
    added = []
    for rid, role in STARTER.items():
        if rid in current or _same_name({"roles": current}, role["name"]):
            continue
        entry = clean(role)
        if have is not None:
            entry["features"] = [f for f in entry["features"] if f in have]
        current[rid] = entry
        added.append(rid)
    if added:
        data["roles"] = current
        write_company(path, header, data)
    return added
