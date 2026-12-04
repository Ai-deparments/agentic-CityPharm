"""What HR's recruiter agent reads of recruiting: the `candidates` contract (marketplace/capabilities/candidates.yaml),
answered by the connector `hr-candidates` through this module only (decisions/018).

Decision 017 gives HR's agents anonymized aggregates of employees. Candidates are not employees, and the recruiter's job
is the candidates themselves, so it reads per-candidate rows — but never the person: a candidate is a reference
(`K-<id>`), and no answer carries a name, a phone, an e-mail, a Telegram id or username, an age, a sex, the candidate's
own words or a link. Every answer is built field by field (an allow-list) and passes `clean()` (the 017 guard of
agents/data.py) last. Text fields (headline, skills, city, the grader's reasons) lose every clause about age, sex,
children and family, faith, nationality or health first (privacy.without_protected_facts). A candidate whose answers are
not all graded has no score ("not scored"), and is listed after the scored ones. Only reads: the hire/reject decision is
a person's, on the web.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

from hrapp.apps.hr.agents.data import clean

from .privacy import without_names, without_protected_facts

STORE: Any = None
REF = re.compile(r"^\s*[Kk]-?(\d{1,12})\s*$")
POOLS = ("inbound", "reserve")


def bind(store: Any) -> None:
    global STORE
    STORE = store


def ref(candidate_id: int) -> str:
    return f"K-{candidate_id}"


def _rating(c) -> Optional[str]:
    ai = [e for e in c.evaluations.all() if e.reviewer_id is None and e.reviewer_user_id is None]
    return max(ai, key=lambda e: (e.at, e.id)).rating if ai else None


def _row(c) -> Dict[str, Any]:
    card = c.card
    sessions = list(c.interviews.all())
    state = "NONE" if not sessions else ("ACTIVE" if any(s.status == "ACTIVE" for s in sessions) else "DONE")
    return {"ref": ref(c.id), "vacancy": c.job.title if c.job_id else None, "pool": "inbound" if c.job_id else "reserve",
            "stage": c.stage.name, "origin": card.origin, "score": float(card.score) if card.score is not None else None,
            "rating": _rating(c), "interview": state, "headline": _work_only(card.headline, 120),
            "skills": _work_only(card.skills, 300), "city": _work_only(card.city, 60), "decision": card.decision}


def _work_only(text: str, limit: int) -> str:
    """A short field without any clause about age, sex, family, faith, nationality or health."""
    return without_protected_facts(str(text or "")[:limit], "")[:limit]


def _without(*names: str):
    """The grader may have echoed a name the candidate wrote in an answer: it never reaches the agent."""
    return lambda text: without_names(text, *names)


def _unavailable() -> Dict[str, Any]:
    return {"error": "The HR module's candidates cannot be read here (not the running company)", "unavailable": True}


def pipeline_summary(vacancy: str = "") -> Dict[str, Any]:
    if STORE is None:
        return _unavailable()
    from django.db.models import Avg, Count, Q

    from ..models import Candidate, Job, JobStatus
    from ..yollash_models import CandidateCard, OutreachContact
    from .outreach import _keys, salt
    with STORE.using() as alias:
        jobs = Job.objects.using(alias).filter(status=JobStatus.ACTIVE)
        if vacancy:
            jobs = jobs.filter(title__icontains=str(vacancy)[:80])
        rows = []
        for job in jobs.order_by("title")[:50]:
            qs = Candidate.objects.using(alias).filter(job=job)
            agg = qs.aggregate(n=Count("id"), hired=Count("id", filter=Q(stage__kind="HIRED")),
                               rejected=Count("id", filter=Q(stage__kind="REJECTED")),
                               interviewed=Count("id", filter=Q(interviews__status="DONE"), distinct=True),
                               avg=Avg("card__score"))
            rows.append({"vacancy": job.title, "applied": agg["n"], "interviewed": agg["interviewed"], "hired": agg["hired"],
                         "rejected": agg["rejected"],
                         "average_score": round(float(agg["avg"]), 1) if agg["avg"] is not None else None})
        reserve = CandidateCard.objects.using(alias).filter(candidate__job__isnull=True, origin__in=["TELEGRAM", "HH"])
        by_origin = [{"origin": r["origin"], "count": r["n"]}
                     for r in reserve.values("origin").annotate(n=Count("id")).order_by("origin")]
        contacts = OutreachContact.objects.using(alias)
        said_no = {p or k for k, p in contacts.filter(declined_at__isnull=False).values_list("key", "person")}
        declined = set()                                    # every key of a person who said no, under any identity
        for key, alt in contacts.filter(Q(declined_at__isnull=False) | Q(person__in=said_no)).values_list("key", "alt_key"):
            declined.update(k for k in (key, alt) if k)
        secret = salt(alias)
        contactable = sum(1 for u, i in reserve.filter(origin="TELEGRAM").values_list("telegram_username", "telegram_user_id")
                          if (u or i) and not (set(_keys(u, i, secret=secret)) & declined))
        return clean({"vacancies": rows, "reserve": {"total": reserve.count(), "by_origin": by_origin, "contactable": contactable}})


def _candidates(alias: str):
    from ..models import Candidate
    return (Candidate.objects.using(alias).filter(card__isnull=False)
            .select_related("job", "stage", "card").prefetch_related("evaluations", "interviews"))


def candidate_list(vacancy: str = "", pool: str = "", min_score: Optional[float] = None, limit: int = 10) -> Dict[str, Any]:
    if STORE is None:
        return _unavailable()
    try:
        limit = max(1, min(20, int(limit or 10)))
    except (TypeError, ValueError):
        limit = 10
    with STORE.using() as alias:
        qs = _candidates(alias)
        if pool == "inbound":
            qs = qs.filter(job__isnull=False)
        elif pool == "reserve":
            qs = qs.filter(job__isnull=True, card__origin__in=["TELEGRAM", "HH"])
        if vacancy:
            qs = qs.filter(job__title__icontains=str(vacancy)[:80])
        if min_score not in (None, ""):
            try:
                qs = qs.filter(card__score__gte=float(min_score))
            except (TypeError, ValueError):
                pass
        from django.db.models import F
        best = qs.order_by(F("card__score").desc(nulls_last=True), "-id")       # "not scored" never ahead of a score
        rows: List[Dict[str, Any]] = [_row(c) for c in best[:limit]]
    rows.sort(key=lambda r: -(r["score"] if r["score"] is not None else -1))
    return clean({"candidates": rows})


def candidate_detail(ref: str = "") -> Dict[str, Any]:
    if STORE is None:
        return _unavailable()
    found = REF.match(str(ref or ""))
    if not found:
        return {"error": "Give a candidate reference like K-12 (candidate_list gives them)."}
    with STORE.using() as alias:
        c = _candidates(alias).filter(id=int(found.group(1))).first()
        if c is None:
            return {"error": f"No candidate {ref.strip()}."}
        out = _row(c)
        from ..yollash_models import InterviewSession
        session = InterviewSession.objects.using(alias).filter(candidate_id=c.id).order_by("-started_at").first()
        answers = list(session.answers.all()) if session else []
        hide = _without(c.first_name, c.last_name)
        from .privacy import looks_like_instructions

        def reason(a) -> str:                               # the grader's words, steerable by the candidate: never
            text = hide(without_protected_facts(a.rationale[:160]))     # when the answer tried to steer, or they
            return "" if a.flagged or looks_like_instructions(text) else text     # read as orders; no protected fact
        out["answers"] = [{"question": a.question[:300], "criterion": a.criterion[:200], "points": a.points,
                           "max_points": a.max_points, "rationale": reason(a), "flagged": a.flagged}
                          for a in answers]
    return clean(out)
