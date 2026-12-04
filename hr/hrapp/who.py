"""How people name agents — one set of rules for company.yaml checks, the running company and the CLI — and how they
name people on the staff list (find_people: an agent changing someone's working hours, docs/staff.md).

An item in `can_ask` or a front's `reach` can be: an agent id (`yuridik.contracts`, `taminot.category-buyer#lavash`),
a department (`hr` = all of it), a persona (`Rauf`), a short id (`contracts`; `category-buyer` = every copy), or
"all" / "*" (everyone).
"""

from __future__ import annotations

import re
from typing import Any, Dict, Iterable, List, Mapping, Optional

EVERYONE = ("*", "all", "everyone", "hammasi", "barchasi", "hamma", "все", "всё")


def norm(value: Any) -> str:
    return "".join(ch for ch in str(value).lower() if ch.isalnum())


def _get(agent: Any, key: str) -> Any:
    return agent.get(key) if isinstance(agent, dict) else getattr(agent, key, None)


def everyone(spec: Any) -> bool:
    items = [spec] if isinstance(spec, str) else list(spec or [])
    return any(str(i).strip().lower().lstrip("/") in EVERYONE for i in items)


def items(spec: Any) -> List[str]:
    """A can_ask value as a list: "hr, taminot" / "hr taminot" / ["hr"] → ["hr", "taminot"]."""
    if spec is None:
        return []
    raw = re.split(r"[\s,;]+", spec) if isinstance(spec, str) else [str(i) for i in spec]
    return [i.strip().lstrip("/") for i in raw if i and i.strip()]


def people_items(spec: Any) -> List[str]:
    """A list of people (names or Telegram ids): "Aziz Karimov, Malika" / ["Aziz Karimov"] — split on commas only, since
    a name has spaces."""
    if spec is None:
        return []
    raw = re.split(r"[,;\n]+", spec) if isinstance(spec, str) else [str(i) for i in spec]
    return [i.strip() for i in raw if i and i.strip()]


def person_in(spec: Any, person: Mapping[str, Any]) -> bool:
    """Whether `spec` ("*" for everyone, or names / Telegram ids) names this person."""
    if everyone(spec):
        return True
    own = {norm(person.get("name") or ""), norm(person.get("telegram_id") or "")} - {""}
    return any(norm(x) in own for x in people_items(spec))


def identity(person: Optional[Mapping[str, Any]]) -> Optional[str]:
    """Who a person is, as an approval keeps who asked for it (approvals.asked_by): their Telegram account, else their
    name. None: nobody (a schedule, a follow-up, the console)."""
    if not person:
        return None
    account = str(person.get("telegram_id") or "").strip()
    if account:
        return f"telegram:{account}"
    name = norm(person.get("name") or "")
    return f"name:{name}" if name else None


def is_person(person: Optional[Mapping[str, Any]], kept: Optional[str]) -> bool:
    """Whether `kept` (an identity) is this person."""
    return bool(kept) and identity(person) == kept


def find_agents(agents: Mapping[str, Any], item: str) -> List[str]:
    """The agents one item names (see the module doc). `agents`: id → an org.json agent dict or a ResolvedAgent."""
    item = str(item).strip().lstrip("/")
    if item in agents:
        return [item]
    key = norm(item)
    if not key:
        return []
    in_dept = [a for a, v in agents.items() if norm(_get(v, "department")) == key]
    if in_dept:
        return in_dept
    return ([a for a, v in agents.items() if _get(v, "persona") and norm(_get(v, "persona")) == key]
            or [a for a in agents if norm(a.split("#")[0]) == key or norm(a.split(".", 1)[-1].split("#")[0]) == key])


def unknown(agents: Mapping[str, Any], spec: Any) -> List[str]:
    """The items of a can_ask value that name nobody in this company."""
    if everyone(spec):
        return []
    return [i for i in items(spec) if not find_agents(agents, i)]


def normalize(spec: Any) -> Any:
    """What company.yaml stores: "*" for everyone, else the list of items."""
    return "*" if everyone(spec) else items(spec)


def _words(text: Any) -> List[str]:
    return [w for w in (norm(x) for x in re.split(r"[\s,.;]+", str(text or ""))) if w]


def find_people(people: Iterable[Mapping[str, Any]], wanted: Any, key: str = "full_name") -> List[Mapping[str, Any]]:
    """The people (dicts with a name under `key`) one name names, as HR writes it: the whole name in any case and
    spelling of spaces and apostrophes ("aziz karimov", "Aziz  Karimov"), else every word written as the start of a
    word of the name, in any order ("Aziz", "Karimov Aziz", "aziz k"). Exact matches first: "Aziz Karimov" is not also
    "Aziz Karimova". [] = nobody; two or more = ask which one."""
    asked = _words(wanted)
    if not asked:
        return []
    people = list(people)
    exact = [p for p in people if _words(p.get(key)) == asked or norm(p.get(key)) == "".join(asked)]
    if exact:
        return exact
    return [p for p in people
            if all(any(w.startswith(a) for w in _words(p.get(key))) for a in asked)]


def departments_list(org: Dict[str, Any]) -> str:
    return ", ".join(d for d in org.get("departments", {}) if d != "leadership")
