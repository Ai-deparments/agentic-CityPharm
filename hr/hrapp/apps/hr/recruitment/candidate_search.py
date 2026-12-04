"""The candidate search over the WHOLE reserve and every vacancy's candidates (2026-11-27: asked «rezervda dasturchi
bormi?», the agent read only the newest 20 cards of 87 and said it could not tell about the rest; the programmers were
K-1 and K-2).

One indexed query over `hr_candidate_chunk` (candidate_index.py keeps it current): the question's words → each word's
forms (roles.py: a kind of work as every word of its group in Uzbek Latin/Cyrillic, Russian and English; any other word
as itself and its stem, so dasturchilarni = dasturchi), each searched as a prefix of the text's words; chunks ranked by
where they matched (the wanted position counts most, then the name, skills and the vacancy, then the resume, then notes,
answers and messages); chunks summed per candidate. Every word must match somewhere in a person's chunks (else the best
partial matches, marked so). For a kind of work, people whose wanted position or vacancy names it are the answer, those
whose resume merely mentions it come after as mentions. The total is counted over every match, never a page of them.

    search("rezervda dasturchi bormi?")   → {"terms", "pool", "total", "tier", "rows": [{"id", "kinds", "why", …}], …}
    ranked_ids("sotuvchi", pool="reserve") → [ids best first]      (the Rezerv page's search box, hr_search)

A person's name matches only as written (a role's synonyms never find a name). A person's age and sex are not in the index, so
they cannot be searched for.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from .roles import canon, group_of, narrow, stem, tokens, variants

VECTOR = "ch.search_vector"                 # to_tsvector('simple', search_text), stored; the index hr_candidate_chunk_fts
MAX_TERMS = 6
WEIGHT = {"position": 5, "name": 4, "skills": 3, "vacancy": 3, "resume": 2, "file": 2, "city": 1, "note": 1,
          "answer": 1, "dialog": 1}
LABEL = {"position": "position", "name": "name", "skills": "skills", "vacancy": "vacancy", "resume": "resume",
         "file": "cv_file", "city": "city", "note": "notes", "answer": "interview_answers", "dialog": "messages"}

# Words of the question itself, not of what is looked for («есть ли у нас в резерве продавец?», «rezervda sotuvchi
# bormi?», «is there a seller in the reserve?»). Exact words, after `canon`.
STOP = {canon(w) for w in (
    "есть", "ли", "у", "нас", "в", "во", "на", "кто", "кто-то", "нибудь", "какой", "какие", "какая", "нужен", "нужна",
    "нужны", "ищем", "найди", "найти", "покажи", "показать", "из", "или", "и", "а", "по", "для", "наш", "наши", "нашем",
    "базе", "база", "человек", "люди", "людей", "с", "со", "про", "мне", "нам", "сейчас", "тоже", "еще", "ещё", "все",
    "всех", "сколько", "кого", "кто-нибудь",
    "bormi", "bor", "kim", "kimlar", "kimdir", "odam", "odamlar", "ichida", "orasida", "bizda", "bizning", "kerak",
    "top", "topib", "topgin", "ber", "bering", "ko'rsat", "korsat", "ham", "yoki", "va", "uchun", "bilan", "hozir",
    "qani", "barcha", "hamma", "nechta", "qancha", "qaysi", "biror", "birorta", "mavjud", "mavjudmi",
    "is", "are", "there", "any", "anyone", "a", "an", "the", "in", "on", "our", "we", "have", "do", "does", "who",
    "people", "person", "find", "show", "me", "for", "with", "or", "and", "of", "some", "how", "many")}
_STOP_PREFIXES = tuple(canon(w) for w in ("rezerv", "резерв", "reserve", "kandidat", "кандидат", "candidate", "nomzod"))
_RESERVE_WORDS = tuple(canon(w) for w in ("rezerv", "резерв", "reserve"))


@dataclass
class Term:
    word: str                         # as typed, canon spelling
    group: str                        # the kind of work it names ("" = none)
    forms: List[str]                  # every prefix it is looked for as
    own: List[str] = field(default_factory=list)     # itself and its stem: what a name may match


def query_terms(what: Any) -> Tuple[List[str], bool]:
    """The words of `what` to look for (question words out) and whether it named the reserve."""
    terms, reserve = [], False
    for t in tokens(what):
        if t.startswith(_RESERVE_WORDS):
            reserve = True
        if t in STOP or t.startswith(_STOP_PREFIXES) or len(t) < 2:
            continue
        if t not in terms:
            terms.append(t)
    return terms[:MAX_TERMS], reserve


def understand(what: Any) -> Tuple[List[Term], bool]:
    words, reserve = query_terms(what)
    out = []
    for w in words:
        own = sorted({w, stem(w)})
        out.append(Term(w, "" if narrow(w) else group_of(w), variants(w), own))
    return out, reserve


def _tsquery(forms: Iterable[str]) -> str:
    """Prefixes as a to_tsquery text: only a–z and digits reach it (roles.tokens), so nothing can break it."""
    return " | ".join(f"{f}:*" for f in dict.fromkeys(f for f in forms if f))


def _using(using: Optional[str]) -> str:
    from .models import Candidate
    return using or Candidate.objects.db


def _pool_sql(pool: str, job_ids: Optional[Sequence[int]], stage_ids: Optional[Sequence[int]]) -> Tuple[str, List[Any]]:
    sql, args = [], []
    if pool == "reserve":
        sql.append("c.job_id IS NULL")
    elif pool == "vacancy":
        sql.append("c.job_id IS NOT NULL")
    if job_ids is not None:
        sql.append("c.job_id = ANY(%s::bigint[])")
        args.append(list(job_ids))
    if stage_ids is not None:
        sql.append("c.stage_id = ANY(%s::bigint[])")
        args.append(list(stage_ids))
    return (" AND ".join(sql) or "TRUE"), args


def pool_total(pool: str = "", job_ids: Optional[Sequence[int]] = None, stage_ids: Optional[Sequence[int]] = None,
               using: Optional[str] = None) -> int:
    from hrapp.apps.core.db import fetch_one
    where, args = _pool_sql(pool, job_ids, stage_ids)
    row = fetch_one(_using(using), f"SELECT count(*) AS n FROM hr_candidate c WHERE {where}", args)
    return int(row["n"]) if row else 0


def search(what: Any, pool: str = "", job_ids: Optional[Sequence[int]] = None,
           stage_ids: Optional[Sequence[int]] = None, limit: int = 10, offset: int = 0, mentions: int = 5,
           using: Optional[str] = None, fresh: bool = True) -> Dict[str, Any]:
    """The best `limit` people for `what` from `offset`, with the total over the whole pool. `rows` are
    {"id", "kinds", "why_kind", "why", "terms_matched"}; `tier` exact | mentions_only | partial | none."""
    from hrapp.apps.core.db import fetch

    from .candidate_index import ready_for_search
    using = _using(using)
    terms, said_reserve = understand(what)
    if fresh:
        ready_for_search(using)
    out: Dict[str, Any] = {"terms": terms, "said_reserve": said_reserve, "total": 0, "tier": "none", "rows": [],
                           "mentions_total": 0, "mentions": []}
    if not terms or (job_ids is not None and not job_ids) or (stage_ids is not None and not stage_ids):
        return out
    where, pool_args = _pool_sql(pool, job_ids, stage_ids)
    weight = "CASE ch.kind " + " ".join(f"WHEN '{k}' THEN {w}" for k, w in WEIGHT.items()) + " ELSE 1 END"
    match_cols, args_cols = [], []
    for i, t in enumerate(terms):
        match_cols.append(f"(CASE WHEN ch.kind = 'name' THEN {VECTOR} @@ to_tsquery('simple', %s) "
                          f"ELSE {VECTOR} @@ to_tsquery('simple', %s) END) AS m{i}")
        args_cols += [_tsquery(t.own), _tsquery(t.forms)]
    any_q = _tsquery(f for t in terms for f in t.forms)
    n = len(terms)
    m_any = " OR ".join(f"m{i}" for i in range(n))
    m_count = " + ".join(f"m{i}::int" for i in range(n))
    per_term = ", ".join(f"max(CASE WHEN m{i} THEN w END) AS t{i}, "
                         f"bool_or(m{i} AND kind IN ('position', 'vacancy')) AS s{i}" for i in range(n))
    full = " AND ".join(f"t{i} IS NOT NULL" for i in range(n))
    strong = " AND ".join(f"s{i}" for i, t in enumerate(terms) if t.group) or "TRUE"
    matched = " + ".join(f"(t{i} IS NOT NULL)::int" for i in range(n))
    best = " + ".join(f"COALESCE(t{i}, 0)" for i in range(n))
    keep = max(1, int(offset) + int(limit))
    sql = f"""
WITH hits AS (
  SELECT ch.candidate_id AS cid, ch.kind, ch.body, {weight} AS w, {", ".join(match_cols)}
  FROM hr_candidate_chunk ch JOIN hr_candidate c ON c.id = ch.candidate_id
  WHERE {VECTOR} @@ to_tsquery('simple', %s) AND {where}
), agg AS (
  SELECT cid, {per_term}, sum(w) AS score, array_agg(DISTINCT kind) AS kinds,
         (array_agg(kind ORDER BY {m_count} DESC, w DESC))[1] AS why_kind,
         (array_agg(body ORDER BY {m_count} DESC, w DESC))[1] AS why
  FROM hits WHERE {m_any} GROUP BY cid
), ranked AS (
  SELECT agg.*, {matched} AS matched, {best} AS best,
         CASE WHEN {full} AND {strong} THEN 0 WHEN {full} THEN 1 ELSE 2 END AS tier
  FROM agg
), numbered AS (
  SELECT ranked.*, row_number() OVER (PARTITION BY tier ORDER BY matched DESC, best DESC, score DESC, cid DESC) AS rn,
         count(*) FILTER (WHERE tier = 0) OVER () AS n0, count(*) FILTER (WHERE tier = 1) OVER () AS n1,
         count(*) FILTER (WHERE tier = 2) OVER () AS n2
  FROM ranked
)
SELECT cid, kinds, why_kind, why, matched, tier, rn, n0, n1, n2 FROM numbered
WHERE rn <= %s ORDER BY tier, rn"""
    rows = fetch(using, sql, [*args_cols, any_q, *pool_args, max(keep, int(mentions))])
    if not rows:
        return out
    n0, n1, n2 = int(rows[0]["n0"]), int(rows[0]["n1"]), int(rows[0]["n2"])
    main_tier, out["tier"] = (0, "exact") if n0 else (1, "mentions_only") if n1 else (2, "partial")
    total = {0: n0, 1: n1, 2: n2}[main_tier]
    page = [r for r in rows if r["tier"] == main_tier and offset < r["rn"] <= offset + limit]
    out.update(total=total, rows=[_row(r) for r in page])
    if main_tier == 0 and n1:
        out["mentions_total"] = n1
        out["mentions"] = [_row(r) for r in rows if r["tier"] == 1][:mentions]
    return out


def _row(r: Dict[str, Any]) -> Dict[str, Any]:
    return {"id": int(r["cid"]), "kinds": sorted({LABEL.get(k, k) for k in (r["kinds"] or [])}),
            "why_kind": LABEL.get(r["why_kind"], r["why_kind"]), "why": r["why"] or "", "terms_matched": int(r["matched"])}


def ranked_ids(what: Any, pool: str = "", limit: int = 500, using: Optional[str] = None) -> List[int]:
    """The ids of everyone `what` finds, best first (exact matches, then mentions; partial ones only when there is
    nothing else)."""
    found = search(what, pool=pool, limit=limit, mentions=limit, using=using)
    return [r["id"] for r in found["rows"]] + [r["id"] for r in found["mentions"]]


__all__ = ["STOP", "Term", "query_terms", "understand", "search", "ranked_ids", "pool_total"]
