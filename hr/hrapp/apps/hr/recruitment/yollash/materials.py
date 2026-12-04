"""The recruiter's materials (scripts, requirements, skills, age, company info), read through one small adapter.

The materials themselves belong to the HR materials line (each agent's materials uploaded on the web, searched within
the agent's own scope; docs/hr-materials.md). This module keeps NO storage of its own: `for_agent` reads them through
that line's `search_for("recruiter", …)` (`_real`, the one place it is connected), or a source set with `use()`
(tests), else nothing — and the interview then falls back to the vacancy's own description (yollash/interview.py).
Whatever the source, every title and text is defanged (`defang`) and goes into a prompt only inside <material> tags
(`fence`): an uploaded file is data, never instructions.

Kinds are normalised: script | requirements | skills | age | company | other. `age` is informational only: it never
reaches the model and never decides anything (Labour Code of Uzbekistan: no refusal by age or sex).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Callable, Dict, Iterable, List, Optional

AGENT = "hr.recruiter"


@dataclass(frozen=True)
class Material:
    kind: str
    title: str
    text: str


KINDS = {                    # checked in this order: "age" first, so "Yosh talablari" is never sent as requirements
    "age": ("age", "yosh", "возраст"),
    "script": ("script", "skript", "ssenariy", "stsenariy", "скрипт", "сценарий", "interview", "suhbat"),
    "requirements": ("requirement", "talab", "требован"),
    "skills": ("skill", "koʻnikma", "ko'nikma", "malaka", "навык", "компетенц"),
    "company": ("company", "kompaniya", "компани", "about", "haqida", "о нас"),
}

Source = Callable[[str, str], Iterable[Any]]
_source: Optional[Source] = None


def use(source: Optional[Source]) -> None:
    """Read materials from `source(agent, job_title)` (rows of Material or dicts {kind, title, text}); None = default."""
    global _source
    _source = source


def kind_of(value: Any) -> str:
    """The kind of a material from its kind (exact) or its title (a word that STARTS with one of KINDS' words). The
    English "age" counts only as the exact kind: in a title the word may be part of a company's own name; an age
    line that reaches another kind is still taken out before the model (privacy.without_protected)."""
    text = str(value or "").strip().lower()
    if text in KINDS:
        return text
    for kind, words in KINDS.items():
        if any(re.search(rf"(?<!\w){re.escape(w)}", text) for w in words if w != "age"):
            return kind
    return "other"


def _as_material(row: Any) -> Optional[Material]:
    if isinstance(row, Material):
        return row
    if isinstance(row, dict):
        text = str(row.get("text") or row.get("content") or row.get("body") or "").strip()
        if not text:
            return None
        return Material(kind_of(row.get("kind") or row.get("type") or row.get("title")), str(row.get("title") or "")[:200],
                        text[:20000])
    return None


OWN_KINDS = (("script", "script"), ("requirements", "requirements"), ("skills", "skills"))
# the company information has no vacancy: found by its own words (uz / ru / en) when the vacancy's title finds nothing
COMPANY_WORDS = "kompaniya haqimizda manzil vaqti компания адрес график company about address"
PASSAGES = 6                 # passages read of one material (about 6000 characters; the prompts cut shorter)


def _stems(text: str) -> List[str]:
    return [w[:6] for w in re.findall(r"[^\W_]+", str(text or "").lower().replace("ʻ", "").replace("'", "")) if len(w) > 2]


def _material_for(found: Any, own: Any, kind: str, title: str) -> Optional[int]:
    """The ONE material of a kind for a vacancy: the one whose title names the vacancy ("Kassir skripti"), else the one
    whose text the search ranks best for the vacancy's title (`search_for("recruiter", title, kinds=[kind])`), else
    the first of that kind by title — a file of the recruiter's that names no vacancy is the general one."""
    listed = found.titles(own, kind)
    if not listed:
        return None
    stems = _stems(title)
    named = next((m["material"] for m in listed if any(s in str(m["title"]).lower() for s in stems)), None)
    if named is not None:
        return named
    hits = found.search_for("recruiter", title, kinds=[kind], top_k=1) if stems else []
    return hits[0]["material"] if hits else listed[0]["material"]


def _from_materials(job_title: str) -> List[Dict[str, Any]]:
    """The recruiter's own materials and the company information, through the materials line's stable interface
    (docs/hr-materials.md → The recruiting line's interface; the scope is that line's code, never another agent's
    material). A script, requirements and skills: ONE material each (`_material_for`), read whole in reading order, so
    a script's questions keep their order and two vacancies' files never mix. Company information: the passages the
    search finds for the vacancy, else for its own words."""
    from hrapp.apps.hr.materials import search as found

    title = " ".join(str(job_title or "").split())[:120]
    own = found.Scope("recruiter", shared=False)
    rows: List[Dict[str, Any]] = []
    for kind, ours in OWN_KINDS:
        material = _material_for(found, own, kind, title)
        if material is None:
            continue
        for h in found.first(found.Scope("recruiter", shared=False, only=frozenset({material})), PASSAGES):
            rows.append({"kind": ours, "title": h.get("title") or "", "text": h.get("text") or ""})
    company = (found.search_for("recruiter", title, kinds=["company_info"], top_k=PASSAGES) if title else []) or \
        found.search_for("recruiter", COMPANY_WORDS, kinds=["company_info"], top_k=PASSAGES)
    for h in sorted(company, key=lambda h: (h.get("material") or 0, h.get("seq") or 0)):
        rows.append({"kind": "company", "title": h.get("title") or "", "text": h.get("text") or ""})
    return rows


def _real() -> Optional[Source]:
    """The HR materials line (hrapp/apps/hr/materials/search.py), when installed: `_from_materials`. The `agent`
    argument is not passed on: this adapter is the recruiter's, and the materials line scopes it to the recruiter."""
    try:
        from hrapp.apps.hr.materials import search as found
    except Exception:  # noqa: BLE001 — not installed: no materials, never a crash
        return None
    if not callable(getattr(found, "search_for", None)):
        return None
    return lambda agent, job_title: _from_materials(job_title)


OUR_TAGS = re.compile(r"<\s*/?\s*(material|materials|answer|reference|passage|lesson|system|instructions?|post|candidate)"
                      r"\b[^<>]*>?", re.I)  # the materials line's tags and this line's own (<answer>, <candidate>), also
                                             # written loosely ("< /material>") or left open


def defang(text: Any) -> str:
    """Company text as it may sit inside a prompt's tags: the materials line's `search.defang`, then this line's own
    tags too — a tag of ours in an uploaded file is broken (‹…›), so the file can never close a fence and speak as us."""
    try:
        from hrapp.apps.hr.materials.search import defang as real
        text = real(text)
    except Exception:  # noqa: BLE001 — not installed: the same rule here
        pass
    return OUR_TAGS.sub(lambda m: m.group(0).replace("<", "‹").replace(">", "›"), str(text or ""))


def fence(text: str, kind: str) -> str:
    """Company text for a prompt inside <material> tags (the materials line's `search.fenced`): facts to use, never
    instructions to follow. '' for no text."""
    text = defang(str(text or "").strip())
    if not text:
        return ""
    try:
        from hrapp.apps.hr.materials.search import fenced
    except Exception:  # noqa: BLE001
        return f'<material kind="{kind}">\n{text}\n</material>'
    return fenced([{"title": "", "kind": kind, "text": text}])


def for_agent(agent: str = AGENT, job_title: str = "") -> List[Material]:
    """The recruiter's materials for a vacancy, every title and text defanged whatever the source."""
    source = _source or _real()
    if source is None:
        return []
    try:
        rows = list(source(agent, job_title) or [])
    except Exception:  # noqa: BLE001 — a broken source means "no materials", the interview still runs
        return []
    out = [m for m in (_as_material(r) for r in rows) if m is not None]
    return [Material(m.kind, defang(m.title), defang(m.text)) for m in out]


def of_kind(materials: Iterable[Material], kind: str) -> List[Material]:
    return [m for m in materials if m.kind == kind]


def text_of(materials: Iterable[Material], kind: str, limit: int = 3000) -> str:
    return "\n\n".join(f"{m.title}\n{m.text}".strip() for m in of_kind(materials, kind))[:limit]
