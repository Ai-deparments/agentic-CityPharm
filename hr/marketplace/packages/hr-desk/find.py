"""hr_find (2026-12-01): ONE search over everything HR keeps — candidates and the reserve, employees (the staff list
and the HR profiles), vacancies, offices — that forgives how people write a name.

Why: on 01.12 «jasur polatov bilan suhbat nima boldi?» went hr_candidate("jasur polatov") → nothing (the card says
«Pulatov»: Polatov is the Uzbek «Poʻlatov» without its sign, Pulatov the Russian «Пулатов»), then hr_search("Jasur"),
then hr_candidate("K-196"): three calls and 29 seconds for one person. Here one call finds K-196.

How a word is compared (pure functions below, no database):
- one spelling: lower case, Cyrillic in Latin (ў→o, қ→q, ғ→g, ҳ→h, ш→sh, ч→ch …), the signs ʻ ʼ ' ` out, then the
  letters people swap folded: x/h, q/k, dj/j (recruitment/roles.canon) — so «Poʻlatov», «Po'latov», «Полатов» are one;
- a sound skeleton on top: o/u as one letter, doubled letters single, iy/y → i, ts → s — so Polatov = Pulatov,
  Jasur = Жасур = Djasur, Xusniddin = Husniddin = Хусниддин;
- a typo: difflib's ratio of the skeletons (jasr ≈ jasur, pulatof ≈ pulatov), the standard library only;
- the start of a word counts (Pula → Pulatov), a K-number (K-196, k196, К-196), @username and a phone go straight to
  that one record.

A candidate's card carries what a person asks about them: stage, vacancy, the recruiter's first message and the last
lines of the conversation, whether they answered, the AI score, the interview invitations and the 1C state — never age,
sex, passport, PINFL or address. Who may see what is the caller's job (provider.py: full.access per section); the
platform's masking turns the names and contacts into placeholders on the way to the model (the field names below are
the ones full.py uses, so the masking reads them the same way).
"""

from __future__ import annotations

import difflib
import re
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

LIMIT = 8                    # cards per answer: a name search wants a handful, never a page
GOOD = 0.72                  # a query word that matches at least this well counts as found
STRONG = 0.86                # one word this good is enough for a «maybe» when not every word matched

_CYR = dict(zip("абвгдеёжзийклмнопрстуфхцчшщъыьэюяўқғҳ",
                ["a", "b", "v", "g", "d", "e", "yo", "j", "z", "i", "y", "k", "l", "m", "n", "o", "p", "r", "s", "t",
                 "u", "f", "x", "ts", "ch", "sh", "sh", "", "i", "", "e", "yu", "ya", "o", "q", "g", "h"]))
_SIGNS = re.compile(r"['ʻʼ‘’`´′ʹʽ]")
_REF = re.compile(r"(?i)(?<![\w])([KКVВOО])\s*[-–—]?\s*(\d{1,9})(?![\w])")
_HANDLE = re.compile(r"@([A-Za-z0-9_]{3,64})|t\.me/([A-Za-z0-9_]{3,64})")
_REF_KIND = {"k": "candidate", "к": "candidate", "v": "vacancy", "в": "vacancy", "o": "office", "о": "office"}

# Words of a request, not of a name: «jasur polatov bilan suhbat nima boldi?» looks for «jasur polatov».
STOP = frozenset("""
bilan suhbat suhbati nima boldi bo'ldi buldi haqida haqidagi kim kimda kimni qani qaysi qayerda qachon bormi bor
yo'q yoq bu shu u unga uni uning ham va yoki uchun nomzod nomzodi kandidat rezerv rezervda xodim xodimi hodim ishchi
vakansiya vakansiyasi ofis filial top topib qidir qidirib ber bering ko'rsat korsat karta kartasi kartani holati holat
ahvoli eslat eslatib eslatibqoy qoy qo'y qoychi qo'ychi bitta yoz yozib xabar javob berdimi berdi otkaz rad et qil
qiling iltimos aka opa ishga ol olamiz
кто что как где когда про о об с со и или кандидат кандидата сотрудник сотрудника вакансия офис найди покажи
карточка статус ему его ей её напомни напиши
who what is the about with candidate employee vacancy office find show card status
""".split())


# ------------------------------------------------------------------------------------------------- spelling
def canon(text: Any) -> str:
    """One spelling: lower case, Cyrillic in Latin, the signs out, x/h q/k dj/j folded (as recruitment/roles.canon)."""
    out = _SIGNS.sub("", "".join(_CYR.get(ch, ch) for ch in str(text or "").lower()))
    return out.replace("x", "h").replace("q", "k").replace("dj", "j")


def skeleton(word: Any) -> str:
    """How a word sounds, loosely: o/u one letter, doubles single, iy/y → i, ts → s (Polatov = Pulatov)."""
    w = canon(word)
    w = w.replace("ts", "s").replace("iy", "i").replace("yo", "o").replace("yu", "u")
    w = re.sub(r"[ou]", "o", w)
    w = re.sub(r"y$", "i", w)
    return re.sub(r"(.)\1+", r"\1", w)


_STOP = frozenset(canon(w) for w in STOP)      # STOP in canon spelling


def words(text: Any) -> List[str]:
    """The words of a text in canon spelling (letters and digits; anything else separates)."""
    return [w for w in re.split(r"[^0-9a-z]+", canon(text)) if w]


def query_words(text: Any) -> List[str]:
    """What to look for in a request: its words without the request's own words and without one-letter crumbs."""
    raw = re.sub(_HANDLE, " ", str(text or ""))
    raw = _REF.sub(" ", raw)
    out = [w for w in words(raw) if len(w) >= 2 and w not in _STOP]
    return out[:6]


def similarity(q: str, w: str) -> float:
    """How well a query word matches one word of a record: 1 for the same sound, 0.95 for its start, else the
    typo ratio of the skeletons."""
    if not q or not w:
        return 0.0
    cq, cw = canon(q), canon(w)
    sq, sw = skeleton(q), skeleton(w)
    if cq == cw or sq == sw:
        return 1.0
    if len(cq) >= 3 and (cw.startswith(cq) or sw.startswith(sq)):
        return 0.95
    if len(cw) >= 4 and (cq.startswith(cw) or sq.startswith(sw)):     # an ending added: Jasurni, Pulatovga
        return 0.92
    if len(sq) < 3:
        return 0.0
    return difflib.SequenceMatcher(None, sq, sw).ratio()


def score(query: Sequence[str], record_words: Iterable[str]) -> Tuple[float, bool, List[float]]:
    """(mean of each query word's best match, whether every query word was found, the per-word bests)."""
    pool = [w for w in record_words if w]
    if not query or not pool:
        return 0.0, False, []
    best = [max(similarity(q, w) for w in pool) for q in query]
    return sum(best) / len(best), all(b >= GOOD for b in best), best


def rank(query: Sequence[str], records: Iterable[Tuple[Any, Iterable[str]]], limit: int = LIMIT) -> List[Dict[str, Any]]:
    """Records (key, its words) best first: every-word matches («full»), then — only when there is none — the ones
    with one strong word («partial», marked so the agent says it is not sure)."""
    full, partial = [], []
    for key, rec_words in records:
        s, whole, best = score(query, words(" ".join(str(x or "") for x in rec_words)))
        if whole:
            full.append((s, key))
        elif best and max(best) >= STRONG:
            partial.append((s, key))
    if full:
        full.sort(key=lambda x: -x[0])
        return [{"key": k, "score": round(s, 2), "match": "full"} for s, k in full[:limit]]
    partial.sort(key=lambda x: -x[0])
    return [{"key": k, "score": round(s, 2), "match": "partial"} for s, k in partial[:limit]]


def refs(text: Any) -> List[Tuple[str, int]]:
    """(kind, id) of every K-/V-/O- reference in the text: K-196 → ("candidate", 196)."""
    return [(_REF_KIND[m.group(1).lower()], int(m.group(2))) for m in _REF.finditer(str(text or ""))]


def handles(text: Any) -> List[str]:
    return [(a or b).lower() for a, b in _HANDLE.findall(str(text or ""))]


def phone_digits(text: Any) -> str:
    """The last 9 digits of a phone in the text, alone or inside a sentence («+998 93 777 88 99 bu kim» → 937778899),
    or "": a run of digits, spaces, dashes and brackets with 9 to 12 digits."""
    for run in re.findall(r"\+?\d[\d\s()\-]{5,20}\d", str(text or "")):
        d = re.sub(r"\D", "", run)
        if 9 <= len(d) <= 12:
            return d[-9:]
    return ""


# ------------------------------------------------------------------------------------------------- the records
def _cut(text: Any, n: int) -> str:
    text = " ".join(str(text or "").split())
    return text if len(text) <= n else text[: n - 1].rsplit(" ", 1)[0] + " …"


def _iso(value: Any) -> Optional[str]:
    return value.isoformat() if hasattr(value, "isoformat") else (str(value) if value else None)


def _onec(kind: str, our_id: Any) -> Optional[Dict[str, Any]]:
    """The hr-1c-sync package's line for this object (onec_link), when that package's tables exist; else None."""
    from django.db import connections, router

    from hrapp.apps.hr.recruitment.models import Candidate
    with connections[router.db_for_read(Candidate) or "default"].cursor() as cur:
        cur.execute("SELECT to_regclass('onec_link') IS NOT NULL")
        if not cur.fetchone()[0]:
            return None
        cur.execute("SELECT state, posted, note, updated_at FROM onec_link WHERE kind = %s AND our_id::text = %s "
                    "ORDER BY updated_at DESC LIMIT 1", [kind, str(our_id)])
        row = cur.fetchone()
    if not row:
        return {"state": "not_in_1c"}
    return {"state": row[0], "posted": row[1], "note": _cut(row[2], 120) or None, "at": _iso(row[3])}


def candidate_card(c: Any) -> Dict[str, Any]:
    """A candidate as HR asks about them, compact: who, where in the funnel, what the recruiter wrote and heard back,
    the AI score, invitations, 1C."""
    from hrapp.apps.hr.agents import full
    from hrapp.apps.hr.recruitment.yollash_models import InterviewInvite, InterviewSession
    card = getattr(c, "card", None) if hasattr(c, "card") else None
    row = full._cand_row(c)
    out: Dict[str, Any] = {
        "ref": row["ref"], "type": "candidate", "candidate": row["candidate"],
        "pool": row["pool"], "vacancy": row["vacancy"] or ((card.vacancy.title if card and card.vacancy_id else None)),
        "stage": row["stage"], "decision": row["decision"], "telegram_username": row["telegram_username"],
        "phone": row["phone"], "source": row["source"], "headline": row["headline"], "applied_at": row["applied_at"],
        "ai_score": (f"{row['score']:g}/{card.score_max}" if row["score"] is not None and card else None),
    }
    msgs = list(c.outreach.select_related("contact").order_by("created_at")[:20])
    first = msgs[0] if msgs else None
    dialog = full._dialog(card)
    replied = any(m.contact_id and m.contact.replied_at for m in msgs) or any(d["by"] == "candidate" for d in dialog)
    out["recruiter"] = {
        "first_message": ({"text": _cut(first.text, 300), "status": first.status, "sent": _iso(first.sent_at),
                           "created": _iso(first.created_at)} if first else None),
        "messages_sent": sum(1 for m in msgs if m.sent_at),
        "waiting": [m.status for m in msgs if m.status in ("DRAFT", "APPROVED", "SENDING")] or None,
        "answered": bool(replied),
        "last_lines": [{"by": d["by"], "text": _cut(d["text"], 160), "at": d.get("at")} for d in dialog[-4:]] or None,
    }
    session = InterviewSession.objects.filter(candidate=c).order_by("-started_at").first()
    out["interview"] = None if session is None else {"status": session.status, "finished": _iso(session.finished_at)}
    out["invites"] = [{"status": i.status, "day": _iso(i.day), "at": _iso(i.at),
                       "office": i.office.name if i.office_id else None}
                      for i in InterviewInvite.objects.filter(candidate=c).select_related("office")[:3]] or None
    out["onec"] = _onec("candidate", c.id)
    out["reject_reason"] = c.reject_reason or None
    return out


def employee_card(p: Any) -> Dict[str, Any]:
    from hrapp.apps.hr.agents import full
    return {"ref": f"X-{p.id}", "type": "employee", **full._employee_row(p)}


def staff_card(e: Any) -> Dict[str, Any]:
    """Someone on the staff list who has no HR profile yet."""
    return {"ref": f"S-{e.id}", "type": "employee", "employee": e.full_name, "job_title": e.position or None,
            "office": e.branch or None, "status": e.status, "phone": e.phone or None,
            "telegram_linked": bool(e.telegram_id), "hired_at": _iso(e.start_date)}


def vacancy_card(j: Any) -> Dict[str, Any]:
    return {"ref": f"V-{j.id}", "type": "vacancy", "title": j.title, "status": j.status,
            "department": j.department or None, "office": j.office or None, "quantity": j.quantity,
            "closing_date": _iso(j.closing_date), "candidates": getattr(j, "n_candidates", None),
            "description": _cut(re.sub(r"<[^>]+>", " ", j.description or ""), 200) or None}


def office_card(o: Any) -> Dict[str, Any]:
    return {"ref": f"O-{o.id}", "type": "office", "office": o.name, "city": o.city or None,
            "headquarters": bool(o.is_headquarters), "employees": getattr(o, "n_employees", None)}


# ------------------------------------------------------------------------------------------------- the search
def search(what: Any, kinds: Iterable[str], profiles: Any = None, everyone: bool = False,
           limit: Any = LIMIT) -> Dict[str, Any]:
    """Find `what` among `kinds` (candidate, employee, vacancy, office: those the asker may see). `profiles`: the HR
    profiles the asker may see (full.Access.profiles()); `everyone`: may see the staff list's people without a profile
    too. Returns {"looked_for", "found", "cards", "note"}."""
    from django.db.models import Count

    from hrapp.apps.hr.core.models import EmployeeProfile, Office
    from hrapp.apps.hr.recruitment.models import Candidate, Job
    from hrapp.apps.staff.models import Employee
    try:
        n = max(1, min(LIMIT, int(limit or LIMIT)))
    except (TypeError, ValueError):
        n = LIMIT
    kinds = set(kinds)
    text = str(what or "").strip()[:200]
    cands = Candidate.objects.select_related("job", "stage", "card", "card__vacancy", "source")
    cards: List[Dict[str, Any]] = []
    how = ""

    # 1. a reference, a @username, a phone: that record exactly
    exact = refs(text)
    if exact:
        how = "reference"
        for kind, rid in exact[:5]:
            if kind == "candidate" and "candidate" in kinds:
                cards += [candidate_card(c) for c in cands.filter(id=rid)]
            elif kind == "vacancy" and "vacancy" in kinds:
                cards += [vacancy_card(j) for j in Job.objects.filter(id=rid).annotate(n_candidates=Count("candidates"))]
            elif kind == "office" and "office" in kinds:
                cards += [office_card(o) for o in Office.objects.filter(id=rid).annotate(n_employees=Count("employees"))]
    tags = handles(text)
    if tags and not cards:
        how = "username"
        if "candidate" in kinds:
            for t in tags:
                cards += [candidate_card(c) for c in cands.filter(card__telegram_username__iexact=t)[:3]]
        if "employee" in kinds and profiles is not None:
            for t in tags:
                cards += [employee_card(p) for p in profiles.filter(handle__iexact=t)[:3]]
    phone = phone_digits(text)
    if phone and not cards:
        how = "phone"
        if "candidate" in kinds:
            cards += [candidate_card(c) for c in cands.filter(phone__regex=r"\d")
                      if re.sub(r"\D", "", c.phone or "").endswith(phone)][:3]
        if "employee" in kinds and everyone:
            cards += [staff_card(e) for e in Employee.objects.exclude(phone__isnull=True)
                      if re.sub(r"\D", "", e.phone or "").endswith(phone)][:3]
    if cards or exact or tags or phone:
        return {"looked_for": text, "by": how, "found": len(cards), "cards": cards[:n],
                **({} if cards else {"note": "Nothing has this reference / username / phone."})}

    # 2. words: names, a vacancy's or an office's title — forgiving spelling and typos
    query = query_words(text)
    if not query:
        return {"looked_for": text, "found": 0, "cards": [],
                "note": "Give a name, a K-number (K-12), @username, a phone, a vacancy or an office."}
    hits: List[Tuple[float, str, Dict[str, Any]]] = []
    partial = False

    def take(ranked: List[Dict[str, Any]], make) -> None:
        nonlocal partial
        for r in ranked:
            partial = partial or r["match"] == "partial"
            hits.append((r["score"] + (0.5 if r["match"] == "full" else 0), r["match"], make(r["key"])))

    if "candidate" in kinds:
        rows = Candidate.objects.values_list("id", "first_name", "last_name", "card__telegram_username")
        ranked = rank(query, ((r[0], r[1:]) for r in rows), n)
        by_id = {c.id: c for c in cands.filter(id__in=[r["key"] for r in ranked])}
        take([r for r in ranked if r["key"] in by_id], lambda k: candidate_card(by_id[k]))
    if "employee" in kinds and profiles is not None:
        rows = profiles.values_list("id", "first_name", "last_name", "employee__full_name", "handle")
        ranked = rank(query, ((r[0], r[1:]) for r in rows), n)
        by_id = {p.id: p for p in profiles.select_related("employee", "department", "job_title", "office", "manager")
                 .filter(id__in=[r["key"] for r in ranked])}
        take([r for r in ranked if r["key"] in by_id], lambda k: employee_card(by_id[k]))
        if everyone:
            loose = Employee.objects.filter(hr_profile__isnull=True).values_list("id", "full_name")
            ranked = rank(query, ((r[0], r[1:]) for r in loose), n)
            by_id = {e.id: e for e in Employee.objects.filter(id__in=[r["key"] for r in ranked])}
            take([r for r in ranked if r["key"] in by_id], lambda k: staff_card(by_id[k]))
    if "vacancy" in kinds:
        rows = Job.objects.values_list("id", "title", "department", "office")
        ranked = rank(query, ((r[0], r[1:]) for r in rows), n)
        by_id = {j.id: j for j in Job.objects.filter(id__in=[r["key"] for r in ranked]).annotate(n_candidates=Count("candidates"))}
        take([r for r in ranked if r["key"] in by_id], lambda k: vacancy_card(by_id[k]))
    if "office" in kinds:
        rows = Office.objects.values_list("id", "name", "city")
        ranked = rank(query, ((r[0], r[1:]) for r in rows), n)
        by_id = {o.id: o for o in Office.objects.filter(id__in=[r["key"] for r in ranked]).annotate(n_employees=Count("employees"))}
        take([r for r in ranked if r["key"] in by_id], lambda k: office_card(by_id[k]))
    if any(m == "full" for _, m, _ in hits):                 # every word matched somewhere: the guesses go
        hits = [h for h in hits if h[1] == "full"]
        partial = False
    hits.sort(key=lambda h: -h[0])
    out: Dict[str, Any] = {"looked_for": " ".join(query), "by": "words", "found": len(hits),
                           "cards": [h[2] for h in hits[:n]]}
    if partial:
        out["note"] = ("Not every word matched: these are the closest. Say it is a guess and ask which one, unless the "
                       "context makes it clear.")
    elif not hits:
        out["note"] = "Nobody and nothing matches these words (spelling and typos were forgiven)."
    elif len(hits) == 1:
        out["note"] = "One match: this is the one."
    return out
