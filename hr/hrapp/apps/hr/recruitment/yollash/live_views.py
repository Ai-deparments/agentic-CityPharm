"""/api/hr/recruitment/live — the cabinet's «Rekruter jonli» (yollash/live.py says what it is):

    GET live              the snapshot: the candidates the recruiter is busy with, by stage, and the last events
    GET live/<id>         one candidate's short panel: the last 4 lines of the conversation, the stage, the score
    GET live/stream       server-sent events: what the recruiter does now (LISTEN on live.CHANNEL)

Who sees what is the candidates section's rule (recruitment/views.reads, services.visible_candidates): `.view` sees
every candidate, a hiring-team member only their vacancies' candidates — in the snapshot, the panel and the stream.
Nothing here carries a phone, an e-mail, a Telegram id or a @username: the conversation's lines are masked.
"""

from __future__ import annotations

import re
import threading
import time
from datetime import timedelta
from typing import Any, Dict, Iterator, List, Optional, Tuple

from django.db import connections, router
from django.db.models import Max

from hrapp.apps.core.http import answer, event_stream, live_stream, methods, sse
from hrapp.apps.hr.access import HrError, hr_caller, refused

from .. import services
from ..models import Candidate
from ..views import reads
from ..yollash_models import (BotChat, CandidateCard, Decision, InterviewAnswer, InterviewInvite, InterviewSession,
                              OutreachContact, OutreachMessage, RecruitingEvent)
from . import live, records

WINDOW_DAYS = 14             # a candidate the recruiter has not touched for this long is not on the picture
PER_SECTOR = 12              # nodes per stage at most (the counts say how many there are)
FEED = 20                    # the last events under the picture
QUIET_MINUTES = 15           # a conversation silent this long is drawn grey
SECTORS = ("talk", "waiting", "hr", "invited")
FEED_KINDS = {"bot.applied", "bot.interview_done", "outreach.sent", "outreach.replied", "invite.told", "invite.sent",
              "invite.failed", "invite.confirmed", "decision.hired", "decision.rejected", "bot.question_for_hr",
              "reserve.assigned"}

PHONE = re.compile(r"\+?\d[\d\s\-().]{5,}\d")
HANDLE = re.compile(r"@[A-Za-z0-9_]{3,}")
EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
LINK = re.compile(r"(?i)\b(?:https?://|t\.me/)\S+")


def mask(text: Any, limit: int = 220) -> str:
    """A line of the conversation for the screen: phones, e-mails, @usernames and links out, cut short."""
    out = str(text or "")
    out = EMAIL.sub("•••", out)
    out = LINK.sub("•••", out)
    out = HANDLE.sub("@•••", out)
    out = PHONE.sub("•••", out)
    out = " ".join(out.split())
    return out if len(out) <= limit else out[:limit].rsplit(" ", 1)[0] + " …"


def short_name(c: Candidate) -> str:
    first = str(c.first_name or "").strip()
    last = str(c.last_name or "").strip()
    return (f"{first} {last[:1]}." if last else first) or "—"


def _iso(value: Any) -> Optional[str]:
    return value.isoformat() if value is not None else None


def _latest(rows, key: str) -> Dict[int, Any]:
    """The newest row per candidate of rows already ordered newest first."""
    out: Dict[int, Any] = {}
    for row in rows:
        out.setdefault(getattr(row, key), row)
    return out


# ------------------------------------------------------------------ the snapshot

def sector_of(session: Any, invite: Any, first: Any, replied: bool) -> Optional[str]:
    """The stage a candidate is drawn in: invited, in the conversation, waiting for HR, or waiting for their reply."""
    if invite is not None and invite.status == "SENT":
        return "invited"
    if session is not None and session.status == "ACTIVE":
        return "talk"
    if session is not None and session.status == "DONE":
        return "hr"
    if first is not None and session is None:
        return "talk" if replied else "waiting"
    return None


def snapshot(caller: Any, can_view: bool) -> Dict[str, Any]:
    since = records.now() - timedelta(days=WINDOW_DAYS)
    visible = services.visible_candidates(caller, can_view).filter(card__isnull=False).exclude(
        card__decision__in=[Decision.HIRED, Decision.REJECTED])
    from django.db.models import Q
    sessions = _latest(InterviewSession.objects.filter(candidate__in=visible)
                       .filter(Q(status="ACTIVE") | Q(started_at__gte=since) | Q(finished_at__gte=since))
                       .order_by("-started_at", "-id"), "candidate_id")
    invites = _latest(InterviewInvite.objects.filter(candidate__in=visible, updated_at__gte=since)
                      .order_by("-created_at", "-id"), "candidate_id")
    firsts = _latest(OutreachMessage.objects.filter(candidate__in=visible, sent_at__gte=since)
                     .order_by("-sent_at", "-id"), "candidate_id")
    ids = set(sessions) | set(invites) | set(firsts)
    replied = set(OutreachContact.objects.filter(candidate_id__in=ids, replied_at__isnull=False)
                  .values_list("candidate_id", flat=True))
    talked = dict(BotChat.objects.filter(candidate_id__in=ids).values("candidate_id")
                  .annotate(at=Max("updated_at")).values_list("candidate_id", "at"))
    answered = dict(InterviewAnswer.objects.filter(session_id__in=[s.id for s in sessions.values()])
                    .values("session__candidate_id").annotate(at=Max("created_at"))
                    .values_list("session__candidate_id", "at"))
    people = {c.id: c for c in Candidate.objects.filter(id__in=ids).select_related("job", "card")}
    nodes: List[Dict[str, Any]] = []
    for cid, cand in people.items():
        session, invite, first = sessions.get(cid), invites.get(cid), firsts.get(cid)
        sector = sector_of(session, invite, first, cid in replied)
        if sector is None:
            continue
        times = [t for t in (talked.get(cid), answered.get(cid), session.started_at if session else None,
                             session.finished_at if session else None, first.sent_at if first else None,
                             invite.updated_at if invite else None) if t is not None]
        card = getattr(cand, "card", None)
        nodes.append({
            "id": cid, "name": short_name(cand), "job": cand.job.title if cand.job_id else "",
            "sector": sector, "q": int(session.position) if session else 0,
            "of": len(session.questions or []) if session else 0,
            "score": float(card.score) if card is not None and card.score is not None else None,
            "scoreMax": card.score_max if card is not None else 100, "lastAt": _iso(max(times)) if times else None,
            "online": bool(getattr(invite, "online", False)) if invite is not None else False,
        })
    nodes.sort(key=lambda n: n["lastAt"] or "", reverse=True)
    counts = {s: sum(1 for n in nodes if n["sector"] == s) for s in SECTORS}
    shown: List[Dict[str, Any]] = []
    for s in SECTORS:
        shown += [n for n in nodes if n["sector"] == s][:PER_SECTOR]
    names = {n["id"]: n["name"] for n in nodes}
    feed = []
    for e in (RecruitingEvent.objects.filter(candidate__in=visible, kind__in=FEED_KINDS, at__gte=since)
              .select_related("candidate").order_by("-at", "-id")[:FEED]):
        feed.append({"kind": e.kind, "candidateId": e.candidate_id, "at": _iso(e.at),
                     "name": names.get(e.candidate_id) or (short_name(e.candidate) if e.candidate else "")})
    return {"nodes": shown, "counts": counts, "feed": feed, "quietMinutes": QUIET_MINUTES,
            "now": _iso(records.now()), "live": live.enabled()}


def detail(caller: Any, can_view: bool, candidate_id: Any) -> Dict[str, Any]:
    if not str(candidate_id).isdigit():
        raise HrError("not found", "not_found", 404)
    cand = (services.visible_candidates(caller, can_view).filter(id=int(candidate_id), card__isnull=False)
            .select_related("job", "stage", "card").first())
    if cand is None:
        raise HrError("not found", "not_found", 404)
    from .cards import _dialog
    card: CandidateCard = cand.card
    session = InterviewSession.objects.filter(candidate=cand).order_by("-started_at", "-id").first()
    lines = [{"by": t.get("by"), "text": mask(t.get("text")), "at": t.get("at")} for t in _dialog(card)[-4:]]
    return {"id": cand.id, "name": short_name(cand), "job": cand.job.title if cand.job_id else "",
            "stage": cand.stage.name, "score": float(card.score) if card.score is not None else None,
            "scoreMax": card.score_max, "q": int(session.position) if session else 0,
            "of": len(session.questions or []) if session else 0,
            "interview": session.status if session else "NONE", "lines": lines}


# ------------------------------------------------------------------ the views

@methods("GET")
@reads
def live_snapshot(request):
    caller = hr_caller(request)
    try:
        return answer(snapshot(caller, request.can_view))
    except HrError as exc:
        return refused(exc)


@methods("GET")
@reads
def live_card(request, candidate_id):
    caller = hr_caller(request)
    try:
        return answer(detail(caller, request.can_view, candidate_id))
    except HrError as exc:
        return refused(exc)


class _NoSite:
    """The places of live pages when no Site is installed (a test, a process serving only the HR pages)."""
    live_pages = threading.BoundedSemaphore(8)
    stopping = threading.Event()


RETRY = b"retry: 10000\n\n"          # EventSource waits this long before it reconnects


class Visibility:
    """Which events this person may hear: everything with `.view`; else only their vacancies' candidates (checked
    once per new id, the connection given back at once: a page open for hours holds no connection). An event about
    nobody yet (a person before their «yes») only with `.view`."""

    def __init__(self, caller: Any, can_view: bool, alias: str):
        self.all = bool(can_view or caller.is_operator)
        self.caller, self.can_view, self.alias = caller, can_view, alias
        self.known: Dict[int, Tuple[bool, float]] = {}

    def sees(self, cid: Optional[int]) -> bool:
        if self.all:
            return True
        if cid is None:
            return False
        seen = self.known.get(cid)
        if seen is not None and (seen[0] or time.monotonic() - seen[1] < 60):
            return seen[0]
        try:
            ok = services.visible_candidates(self.caller, self.can_view).filter(id=cid).exists()
        finally:
            connection = connections[self.alias]
            if not connection.in_atomic_block:
                connection.close()
        self.known[cid] = (ok, time.monotonic())
        return ok


def listen(alias: str):
    conn = live.connect(alias)
    conn.execute(f"LISTEN {live.CHANNEL}")
    return conn


@methods("GET")
@reads
def live_stream_view(request):
    from hrapp.apps.core.site import current
    site = current() or _NoSite
    caller = hr_caller(request)
    alias = router.db_for_read(Candidate) or "default"
    seeing = Visibility(caller, request.can_view, alias)

    def events() -> Iterator[bytes]:
        conn = None
        try:
            conn = listen(alias)
            first: Optional[bytes] = RETRY + sse({"type": "hello", "at": time.time()})
        except Exception:  # noqa: BLE001 — the page says it is not live; EventSource tries again
            first = RETRY + sse({"type": "problem"})

        def poll(seconds: float) -> Tuple[bytes, bool]:
            nonlocal first
            if first is not None:
                chunk, first = first, None
                return chunk, conn is None
            out: List[bytes] = []
            for note in conn.notifies(timeout=max(seconds, 0.01), stop_after=1):
                event = live.read(note.payload)
                if event is not None and seeing.sees(event.get("c")):
                    out.append(sse({"type": "live", **event}))
            return b"".join(out), False
        try:
            yield from live_stream(site.stopping, poll)
        finally:
            if conn is not None:
                try:
                    conn.close()
                except Exception:  # noqa: BLE001
                    pass
    return event_stream(request, site, events())
