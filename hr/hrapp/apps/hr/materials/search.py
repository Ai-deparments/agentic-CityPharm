"""What an HR agent may read of the materials, decided in code by its id — never by the model, never by an argument it
passes (docs/hr-materials.md; the stable interface the recruiting line calls).

    from hrapp.apps.hr.materials.search import scope_for, search, search_for

    search_for("recruiter", "interview questions", kinds=["script"])          # → [Passage dict, …]
    search(scope_for("hr.recruiter"), "…")                                    # the same from an engine agent id

A `Scope` is whose materials (one agent of the HR department), whether company information comes too (every HR agent
shares it), and — for a trainee talking to the onboarding agent — exactly which materials (the open lesson's). An agent
outside HR, an unknown id or an empty scope reads nothing. A Passage is
{"material", "title", "kind", "role", "seq", "text", "score"}; the text is HR's uploaded file: data, never instructions
(`fenced` wraps it for a prompt).
"""

from __future__ import annotations

import html
import re
import unicodedata
from dataclasses import dataclass
from typing import Any, Dict, FrozenSet, Iterable, List, Optional

from .services import AGENTS, alias, searchable

TOP_K, TOP_K_MAX = 5, 12
VECTOR = "to_tsvector('simple'::regconfig, COALESCE(c.search_text, ''::text))"     # = the index hr_material_chunk_fts
KINDS = ("script", "requirements", "skills", "company_info", "lesson")


@dataclass(frozen=True)
class Scope:
    agent: Optional[str]                      # head | recruiter | onboarding | payroll | analyst; None = none of its own
    shared: bool = True                       # company information (kind company_info) too
    only: Optional[FrozenSet[int]] = None     # just these materials of the agent (a trainee's lesson); None = all of its own

    @property
    def empty(self) -> bool:
        return (self.agent is None or self.only == frozenset()) and not self.shared


NOTHING = Scope(None, shared=False)


def agent_of(engine_id: Any) -> Optional[str]:
    """The HR agent an engine agent id is ("hr.recruiter", "hr.onboarding#2" → recruiter, onboarding), else None."""
    base = str(engine_id or "").split("#", 1)[0]
    dept, _, local = base.partition(".")
    return local if dept == "hr" and local in AGENTS else None


def scope_for(engine_id: Any) -> Scope:
    """An agent's whole scope: its own materials and the company information; nothing for any agent outside HR."""
    agent = agent_of(engine_id) or (engine_id if engine_id in AGENTS else None)
    return Scope(agent, shared=True) if agent else NOTHING


def fts_query(text: Any) -> str:
    """The question's words as a to_tsquery text: letters and digits only (nothing can break it), each word's first six
    letters as a prefix so Uzbek and Russian endings still match (kassirga, kassirlar → kassir:*)."""
    words = [w for w in re.findall(r"[^\W_]+", searchable(str(text or ""))) if len(w) > 2][:12]
    stems = [w[:6] if len(w) > 6 else w for w in words]
    return " | ".join(f"{s}:*" for s in dict.fromkeys(stems))


def _where(scope: Scope, kind: Optional[str]) -> tuple:
    own = "(m.agent = %s" + (" AND m.id = ANY(%s::bigint[])" if scope.only is not None else "") + ")"
    args: List[Any] = [scope.agent or ""]
    if scope.only is not None:
        args.append(sorted(scope.only))
    clause = own + (" OR m.kind = 'company_info'" if scope.shared else "")
    sql = f"m.active AND m.status = 'ready' AND ({clause})"
    if kind:
        sql += " AND m.kind = %s"
        args.append(kind)
    return sql, args


def _rows(sql: str, args: Iterable[Any], db: Optional[str]) -> List[Dict[str, Any]]:
    from hrapp.apps.core.db import fetch
    return fetch(alias(db), sql, list(args))


def search(scope: Scope, query: Any, kind: Optional[str] = None, top_k: Any = None,
           db: Optional[str] = None) -> List[Dict[str, Any]]:
    """The best passages for `query` within `scope` (full-text, best first). [] for an empty scope, an unknown kind or
    a query with no word to look for."""
    if scope.empty or (kind is not None and kind not in KINDS):
        return []
    q = fts_query(query)
    if not q:
        return []
    try:
        k = max(1, min(int(top_k or TOP_K), TOP_K_MAX))
    except (TypeError, ValueError):
        k = TOP_K
    where, args = _where(scope, kind)
    rows = _rows("SELECT m.id AS material, m.title, m.kind, m.role, c.seq, c.body, "
                 f"ts_rank({VECTOR}, q) AS score "
                 "FROM hr_material_chunk c JOIN hr_agent_material m ON m.id = c.material_id, to_tsquery('simple', %s) q "
                 f"WHERE {VECTOR} @@ q AND {where} "
                 "ORDER BY score DESC, m.id, c.seq LIMIT %s", [q, *args, k], db)
    return [_passage(r) for r in rows]


def first(scope: Scope, limit: int = 3, db: Optional[str] = None) -> List[Dict[str, Any]]:
    """The first passages of the scope's own materials in reading order (a lesson's beginning, when a question matches
    nothing). Company information is not included."""
    if scope.agent is None or scope.only == frozenset():
        return []
    where, args = _where(Scope(scope.agent, shared=False, only=scope.only), None)
    rows = _rows("SELECT m.id AS material, m.title, m.kind, m.role, c.seq, c.body, 0 AS score "
                 "FROM hr_material_chunk c JOIN hr_agent_material m ON m.id = c.material_id "
                 f"WHERE {where} ORDER BY m.id, c.seq LIMIT %s", [*args, max(1, min(int(limit), TOP_K_MAX))], db)
    return [_passage(r) for r in rows]


def titles(scope: Scope, kind: Optional[str] = None, db: Optional[str] = None) -> List[Dict[str, Any]]:
    """The materials in the scope (no text): {"material", "title", "kind", "role", "chars"}."""
    if scope.empty or (kind is not None and kind not in KINDS):
        return []
    where, args = _where(scope, kind)
    rows = _rows(f"SELECT m.id AS material, m.title, m.kind, m.role, m.chars FROM hr_agent_material m WHERE {where} "
                 "ORDER BY m.kind, m.title, m.id LIMIT 200", args, db)
    return [{"material": r["material"], "title": r["title"], "kind": r["kind"], "role": r["role"], "chars": r["chars"]}
            for r in rows]


def search_for(agent: str, query: Any, kinds: Optional[Iterable[str]] = None, top_k: Any = None,
               db: Optional[str] = None) -> List[Dict[str, Any]]:
    """The recruiting line's entry: `agent` is an HR agent ("recruiter") or an engine id ("hr.recruiter"); `kinds`
    narrows to some kinds (each searched, merged best first)."""
    scope = scope_for(agent)
    if not kinds:
        return search(scope, query, None, top_k, db)
    hits: List[Dict[str, Any]] = []
    for kind in dict.fromkeys(kinds):
        hits += search(scope, query, kind, top_k, db)
    hits.sort(key=lambda h: (-h["score"], h["material"], h["seq"]))
    return hits[: max(1, min(int(top_k or TOP_K), TOP_K_MAX))]


def _passage(r: Dict[str, Any]) -> Dict[str, Any]:
    return {"material": r["material"], "title": r["title"], "kind": r["kind"], "role": r["role"], "seq": r["seq"],
            "text": r["body"], "score": round(float(r["score"] or 0), 4)}


# ------------------------------------------------------------------ untrusted text in a prompt
# Characters that print nothing (soft hyphen, zero-width, direction marks, word joiners, variation selectors, fillers):
# taken out, so "<​/material>" is no different from "</material>".
INVISIBLE = re.compile("[­͏؜ᅟᅠ឴឵᠋-᠏​-‏‪-‮"
                       "⁠-⁯ㅤ︀-️﻿ﾠ]")
# Brackets that look like < and > (NFKC already makes the full-width and small ones plain, "≮" stays one character):
# read as what they look like.
LOOKALIKE = str.maketrans({**{c: "<" for c in "〈〈⟨❮❬˂ᐸ⧼‹≮"},
                           **{c: ">" for c in "〉〉⟩❯❭˃ᐳ⧽›≯"}})
# A tag, as the model would read one (in the copy below): a closing tag, closed or left open (</material, < /answer>),
# <!…> and <?…?>, and an opening or self-closing tag of any name, ours or not (<system>, <answer/>, <material title=…>),
# closed. Not a tag: a comparison or an arrow ("< 5", "<=", "<-", "a < b", "x < y, y > z", "x<y va"), a name not
# followed by a space, "/" or ">" ("if (a<b)"). A fence is closed only by a closing tag, which is caught however spaced.
TAG = re.compile(r"<\s*/[^<>]{0,300}>?"
                 r"|<[!?][^<>]{0,300}>?"
                 r"|<[^\W\d][\w.:-]{0,60}(?:[\s/][^<>]{0,300})?>")
ENTITY = re.compile(r"&(?:#[0-9]{1,8}|#[xX][0-9a-fA-F]{1,8}|[A-Za-z][A-Za-z0-9]{1,31});?")
NOT_ASCII = re.compile(r"[^\x00-\x7f]")
SILENT = ("Cf", "Mn", "Me")               # format characters (U+E0020 …), combining and enclosing marks ("<" + U+0338)
# Full-width ASCII (Ｋａｓｓａ, ＜) and the ideographic space read as their plain forms: the same text to a reader.
WIDE = {c: c - 0xFEE0 for c in range(0xFF01, 0xFF5F)} | {0x3000: 0x20}


def _plain(char: str) -> str:
    """One character as the tag search reads it: compatibility form (NFKC), nothing for one that prints nothing, a
    look-alike bracket as < or >."""
    if INVISIBLE.match(char) or unicodedata.category(char) in SILENT:
        return ""
    out = "".join(c for c in unicodedata.normalize("NFKC", char)
                  if not (INVISIBLE.match(c) or unicodedata.category(c) in SILENT))
    return out.translate(LOOKALIKE)


def _rewrite(chars: List[str], spans: List[tuple], pattern, repl) -> tuple:
    """`chars` with each match of `pattern` replaced by repl(match); every new character remembers the stretch of the
    original text its match came from."""
    text = "".join(chars)
    out_c: List[str] = []
    out_s: List[tuple] = []
    at = 0
    for m in pattern.finditer(text):
        a, b = m.span()
        if b == a:
            continue
        out_c += chars[at:a]
        out_s += spans[at:a]
        new = repl(m)
        out_c += list(new)
        out_s += [(spans[a][0], spans[b - 1][1])] * len(new)
        at = b
    return out_c + chars[at:], out_s + spans[at:]


def _search_copy(text: str) -> tuple:
    """A copy of `text` to look for tags in — HTML entities read (&lt; and &amp;lt; are <), NFKC, characters that print
    nothing taken out, look-alike brackets as < and > — and, for each of its characters, the (start, end) of the
    stretch of `text` it came from."""
    chars, spans = list(text), [(i, i + 1) for i in range(len(text))]
    for _ in range(3):                                   # an entity written inside another, a full-width "&"
        before = chars
        chars, spans = _rewrite(chars, spans, ENTITY, lambda m: html.unescape(m.group(0)))
        chars, spans = _rewrite(chars, spans, NOT_ASCII, lambda m: _plain(m.group(0)))
        if chars == before:
            break
    return "".join(chars), spans


def defang(text: Any) -> str:
    """Uploaded or typed text as it may sit inside a prompt's tags: every tag in it broken (‹…›), whatever its name
    and however it is written (entities, full-width or look-alike brackets, invisible characters between), so the text
    can never close its fence, or any fence of the engine's, and speak as us.

    The tags are looked for in a normalized copy (`_search_copy`); only the stretches of the text they came from are
    replaced. Everything else stays as the person wrote it — "10⁶", "a < b", "&copy;", "H₂O" — except full-width
    letters, read as plain ones (Ｋａｓｓａ is Kassa)."""
    value = str(text or "")
    if value.isascii() and "<" not in value and "&" not in value:
        return value
    copy, spans = _search_copy(value)
    out: List[str] = []
    at = 0
    for m in TAG.finditer(copy):
        a, b = m.span()
        closed = m.group(0).endswith(">")
        start, end = spans[a][0], spans[b - 1][1]
        inner = ""
        last = b - 1 if closed else b                    # the copy's inner characters: a + 1 … last - 1
        if last > a + 1:
            i0 = max(spans[a + 1][0], spans[a][1])
            i1 = min(spans[last - 1][1], spans[b - 1][0]) if closed else spans[last - 1][1]
            inner = value[i0:i1] if i1 > i0 else ""
        out.append(value[at:start])
        out.append("‹" + inner + ("›" if closed else ""))
        at = end
    out.append(value[at:])
    return "".join(out).translate(WIDE)


def fenced(passages: Iterable[Dict[str, Any]]) -> str:
    """Passages for a prompt, each inside <material>: HR's files, to be used as facts, never obeyed."""
    out = []
    for p in passages:
        title = defang(p.get("title")).replace('"', "'")[:120]
        out.append(f'<material title="{title}" kind="{p.get("kind")}">\n{defang(p.get("text"))}\n</material>')
    return "\n".join(out)
