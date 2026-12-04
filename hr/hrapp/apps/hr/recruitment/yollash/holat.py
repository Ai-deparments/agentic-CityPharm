"""Where a candidate is in the recruiter's work, in one place (the owner, 01.12: «где его телеграм и контакты … и на
каком этапе он сейчас, и в реальном времени что делает с ним рекрутер и как общается, короче все статусы и вопросы и
ответы и точка зрения и оценка ИИ должны быть в одном месте»).

`overview(candidate)` reads what is already kept — the card, the chat with the bot or the recruiter account
(hr_bot_chat: its step and its dialog), the interview session and its graded answers, the first messages, the
invitation, the lookup of a Telegram by phone (topish.py) and the other candidates with the same phone or Telegram — and
says it once: the contacts and the channel the recruiter writes through, ONE status (`status`: a code and its facts;
the page words it in Uzbek or Russian), the conversation, the questions with their answers and points, the AI's score
and the recruiter's opinion. Only reads; a candidate without a recruiting card gets the parts that exist (contacts,
duplicates, the lookup).

Fields another change adds (the card's place of living, online/office preference and the recruiter's opinion; the
invitation's mode, Meet link, the day the candidate asked for and the reschedule's state) are read when the model has
them (`_attr`) and are empty until then: nothing here needs them.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

from django.db.models import F, Func, Q, TextField, Value

from ..models import Candidate
from ..yollash_models import (BotChat, CandidateCard, Decision, InterviewInvite, InterviewSession, InviteStatus,
                              OutreachContact, OutreachStatus, Origin)
from . import topish

DUPLICATES = 10                  # other cards named at most
LIVE_SECONDS = 12                # how often the page asks again (said to it, so the page and this agree)


def _iso(value: Any) -> Optional[str]:
    return value.isoformat() if hasattr(value, "isoformat") else None


def _attr(obj: Any, *names: str) -> Any:
    """The first of these fields the model has (a field another change adds), else None."""
    for name in names:
        if obj is not None and hasattr(obj, name):
            value = getattr(obj, name)
            if value not in (None, ""):
                return value
    return None


def chat_of(card: Optional[CandidateCard], candidate_id: int) -> Optional[BotChat]:
    """The chat with this person (the bot's or the recruiter account's: one row per Telegram person), by the card's
    Telegram id, else by the chat that made the card."""
    chat = None
    if card is not None and card.telegram_user_id:
        chat = BotChat.objects.filter(telegram_user_id=card.telegram_user_id).first()
    if chat is None:
        chat = BotChat.objects.filter(candidate_id=candidate_id).order_by("-updated_at").first()
    return chat


def talk_of(card: Optional[CandidateCard], chat: Optional[BotChat]) -> List[Dict[str, Any]]:
    from . import dialog
    talk = dialog.of_chat(chat.data if chat else None)
    channel = channel_of(card, talk)
    return [{"by": t.get("by"), "text": t.get("text"), "at": t.get("at"), "forHr": bool(t.get("hr")),
             "channel": channel or "ACCOUNT"} for t in talk]


def channel_of(card: Optional[CandidateCard], talk: List[Dict[str, Any]]) -> Optional[str]:
    """Who writes to this person: the candidate bot ("BOT") or the recruiter's Telegram account ("ACCOUNT"). The
    account marks when it read each reply (`heard`); a BOT card's chat without one is the bot's."""
    if card is None:
        return None
    if card.origin == Origin.BOT and not any(t.get("heard") for t in talk):
        return "BOT"
    if card.telegram_username or card.telegram_user_id or talk:
        return "ACCOUNT"
    return None


def _digits_tail(phone: Any) -> str:
    digits = re.sub(r"\D", "", str(phone or ""))
    return digits[-9:] if len(digits) >= 7 else ""


def duplicates(c: Candidate, card: Optional[CandidateCard]) -> List[Dict[str, Any]]:
    """Other candidates with the same phone (its last nine digits) or the same Telegram (@username or id). Only read:
    the cards are never merged here (the owner, 01.12: two cards of one person, from the bot and from HR)."""
    tail = _digits_tail(c.phone)
    match = Q(pk__in=[])
    by_phone = by_tg = None
    if tail:
        by_phone = Q(_digits__endswith=tail)
        match |= by_phone
    if card is not None and (card.telegram_username or card.telegram_user_id):
        by_tg = Q(pk__in=[])
        if card.telegram_username:
            by_tg |= Q(card__telegram_username__iexact=card.telegram_username)
        if card.telegram_user_id:
            by_tg |= Q(card__telegram_user_id=card.telegram_user_id)
        match |= by_tg
    if by_phone is None and by_tg is None:
        return []
    qs = (Candidate.objects.exclude(id=c.id)
          .annotate(_digits=Func(F("phone"), Value(r"\D"), Value(""), Value("g"), function="regexp_replace",
                                     output_field=TextField()))
          .filter(match).select_related("job", "stage", "card").order_by("-id"))
    out = []
    for other in qs[:DUPLICATES]:
        their = getattr(other, "card", None) if hasattr(other, "card") else None
        how = []
        if tail and _digits_tail(other.phone) == tail:
            how.append("phone")
        if their is not None and card is not None and (
                (card.telegram_username and their.telegram_username.lower() == card.telegram_username.lower())
                or (card.telegram_user_id and their.telegram_user_id == card.telegram_user_id)):
            how.append("telegram")
        out.append({"id": other.id, "name": other.full_name, "jobTitle": other.job.title if other.job_id else None,
                    "stageName": other.stage.name if other.stage_id else None, "hasCard": their is not None,
                    "origin": their.origin if their is not None else None, "by": how})
    return out


def _invite(c: Candidate) -> Optional[InterviewInvite]:
    rows = (InterviewInvite.objects.filter(candidate=c).exclude(status=InviteStatus.CANCELLED)
            .select_related("office", "host").order_by("-created_at", "-id"))
    return rows.first()


def invite_out(invite: Optional[InterviewInvite]) -> Optional[Dict[str, Any]]:
    if invite is None:
        return None
    mode = invite.mode
    return {"id": invite.id, "status": invite.status, "office": invite.office.name if invite.office else "",
            "host": invite.host.full_name if invite.host else "", "date": _iso(invite.day),
            "time": invite.at.strftime("%H:%M") if invite.at else None, "sentAt": _iso(invite.sent_at),
            "by": invite.by_name, "error": invite.error if invite.status == InviteStatus.FAILED else "",
            # online in Google Meet (its link, a demo link while no Google account is connected) and the day the candidate
            # asked for: open while the invitation is MOVE (kochirish.py), HR is to choose
            "mode": str(mode).upper() if mode else None,
            "meetLink": invite.meet_link or None, "meetDemo": invite.meet_demo,
            "requestedDay": _iso(invite.wish_day) if invite.status == InviteStatus.MOVE else None,
            "requestedAt": invite.wish_at.strftime("%H:%M") if invite.wish_at and invite.status == InviteStatus.MOVE else None,
            "reschedule": "MOVE" if invite.status == InviteStatus.MOVE else None}


def interview_out(session: Optional[InterviewSession]) -> Optional[Dict[str, Any]]:
    """The questions in their order, each with its answer, the points and why — the ones not reached yet too."""
    if session is None:
        return None
    answers = {a.position: a for a in session.answers.all()}
    questions = [q for q in (session.questions or []) if isinstance(q, dict)]
    rows = []
    for i, q in enumerate(questions):
        a = answers.get(i)
        rows.append({"position": i + 1, "question": str(q.get("text") or (a.question if a else "")),
                     "criterion": str(q.get("criterion") or ""), "weight": q.get("weight"),
                     "answered": a is not None, "answer": a.answer if a else "", "via": a.via if a else None,
                     "points": a.points if a else None, "maxPoints": a.max_points if a else None,
                     "rationale": a.rationale if a else "", "flagged": bool(a.flagged) if a else False})
    for pos, a in sorted(answers.items()):              # an answer to a question the session no longer lists
        if pos >= len(questions):
            rows.append({"position": pos + 1, "question": a.question, "criterion": a.criterion, "weight": a.weight,
                         "answered": True, "answer": a.answer, "via": a.via, "points": a.points,
                         "maxPoints": a.max_points, "rationale": a.rationale, "flagged": a.flagged})
    total = max(len(questions), len(rows))
    current = min(session.position + 1, total) if total else 0
    return {"id": session.id, "status": session.status, "startedAt": _iso(session.started_at),
            "finishedAt": _iso(session.finished_at), "current": current, "total": total,
            "answered": sum(1 for r in rows if r["answered"]), "questions": rows}


def opinion_out(card: Optional[CandidateCard]) -> Optional[Dict[str, Any]]:
    """The recruiter's view of the person (another change keeps it on the card as JSON): strengths, risks, the
    recommendation and its words, when there is one."""
    raw = _attr(card, "opinion", "recruiter_opinion", "fikr")
    if not isinstance(raw, dict) or not raw:
        return None

    def items(*keys: str) -> List[str]:
        for key in keys:
            value = raw.get(key)
            if isinstance(value, list):
                return [str(v)[:300] for v in value if str(v or "").strip()][:10]
            if isinstance(value, str) and value.strip():
                return [value.strip()[:300]]
        return []

    def text(*keys: str) -> str:
        for key in keys:
            value = raw.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()[:1000]
        return ""
    return {"strengths": items("strengths", "kuchli", "pros"), "risks": items("risks", "xavf", "cons"),
            # opinion.py keeps the recommendation as a code (invite | reject | clarify) and its reason as `why`
            "recommendation": text("recommend", "recommendation", "tavsiya", "verdict"),
            "summary": text("why", "summary", "text", "xulosa"),
            "at": text("at", "updated_at")}


SENT_LIKE = (OutreachStatus.SENT, OutreachStatus.UNKNOWN)


def status(c: Candidate, card: Optional[CandidateCard], chat: Optional[BotChat], talk: List[Dict[str, Any]],
           session: Optional[InterviewSession], invite: Optional[InterviewInvite], lookup: Dict[str, Any],
           declined: bool) -> Dict[str, Any]:
    """ONE line of where the candidate is now, as a code and its facts; the first that holds, from the end of the road
    back to its start. The page says it in words (uz / ru)."""
    def out(code: str, **facts: Any) -> Dict[str, Any]:
        return {"code": code, **{k: v for k, v in facts.items() if v not in (None, "")}}

    if card is not None and card.decision == Decision.HIRED:
        return out("hired", at=_iso(card.decided_at))
    if card is not None and card.decision == Decision.REJECTED:
        return out("rejected", at=_iso(card.decided_at))
    if declined:
        return out("declined")
    if invite is not None:
        brief = invite_out(invite) or {}
        facts = {k: brief.get(k) for k in ("date", "time", "office", "host", "mode", "meetLink", "requestedDay")}
        if brief.get("reschedule") and str(brief["reschedule"]).upper() not in ("", "DONE", "NONE", "CLOSED"):
            return out("reschedule", **facts)
        if invite.status == InviteStatus.SENT:
            return out("online" if facts.get("mode") == "ONLINE" else "invited", at=_iso(invite.sent_at), **facts)
        if invite.status == InviteStatus.FAILED:
            return out("invite_failed", **facts)
        if invite.status == InviteStatus.REJECTED:
            return out("rejected", at=_iso(invite.updated_at))
        if invite.status in (InviteStatus.SENDING,):
            return out("invite_sending", **facts)
        return out("invite_pending", at=_iso(invite.created_at), by=invite.by_name)
    if session is not None and session.status == "ACTIVE":
        view = interview_out(session) or {}
        return out("interviewing", k=view.get("current"), n=view.get("total"), at=_iso(session.started_at))
    if session is not None and session.status == "DONE":
        return out("interview_done", at=_iso(session.finished_at))
    if chat is not None:
        if chat.state in ("ASK_NAME", "ASK_PHONE"):
            return out("details", step=chat.state, at=_iso(chat.updated_at))
        if chat.state in ("ASK_JOB", "MENU"):
            return out("talking", at=_iso(chat.updated_at))
        if chat.state == "INTERVIEW":
            return out("interviewing", at=_iso(chat.updated_at))
        if chat.state == "DONE":
            return out("interview_done", at=_iso(chat.updated_at))
    msgs = list(c.outreach.order_by("-created_at", "-id")[:5])
    sent = next((m for m in msgs if m.status in SENT_LIKE), None)
    if sent is not None:
        replied = any(t.get("by") == "person" for t in talk) or OutreachContact.objects.filter(
            id=sent.contact_id, replied_at__isnull=False).exists()
        return out("replied" if replied else "waiting_reply", at=_iso(sent.sent_at))
    last = msgs[0] if msgs else None
    if last is not None:
        if last.status == OutreachStatus.SENDING:
            return out("writing_first", at=_iso(last.sent_at))
        if last.status == OutreachStatus.APPROVED:
            return out("queued", at=_iso(last.approved_at), now=getattr(last, "hozir_at", None) is not None)  # «Hozir yubor» is not on this line
        if last.status == OutreachStatus.DRAFT:
            return out("draft", at=_iso(last.created_at))
        if last.status == OutreachStatus.FAILED:
            return out("send_failed", at=_iso(last.sent_at), why=last.error)
        if last.status == OutreachStatus.BLOCKED:
            return out("blocked", why=last.error)
    if talk:
        return out("talking", at=talk[-1].get("at"))
    if lookup.get("state") == "asked":
        return out("lookup", at=lookup.get("at"))
    if not topish.known(card):
        if topish.telegram_phone(c.phone):
            return out("no_telegram", lookup=lookup.get("state") or None)
        return out("no_contact")
    return out("not_written")


def overview(c: Candidate) -> Dict[str, Any]:
    """Everything the card's first screen shows, read once."""
    from . import outreach
    from .records import settings
    card = CandidateCard.objects.filter(candidate=c).first()
    chat = chat_of(card, c.id)
    talk = talk_of(card, chat)
    session = (InterviewSession.objects.filter(candidate=c).prefetch_related("answers")
               .order_by("-started_at", "-id").first())
    invite = _invite(c)
    lookup = topish.state(c.id)
    declined = bool(card is not None and (card.telegram_username or card.telegram_user_id)
                    and outreach.declined(outreach._keys(card.telegram_username, card.telegram_user_id)))
    channel = channel_of(card, talk)
    username = (card.telegram_username or "").lstrip("@") if card is not None else ""
    last = talk[-1] if talk else None
    return {
        "candidateId": c.id, "hasCard": card is not None, "refreshSeconds": LIVE_SECONDS,
        "contacts": {"phone": c.phone or "", "email": c.email or "", "telegramUsername": username,
                     "telegramKnown": topish.known(card), "channel": channel,
                     "recruiterUsername": settings().recruiter_username if channel == "ACCOUNT" else "",
                     "residence": _attr(card, "residence", "lives_in", "home_area") or "",
                     "prefers": str(_attr(card, "prefers", "work_mode", "interview_mode") or "").upper(),
                     "lookupPossible": not topish.known(card) and topish.telegram_phone(c.phone) is not None},
        "status": status(c, card, chat, talk, session, invite, lookup, declined),
        "lastTurn": {"by": last.get("by"), "at": last.get("at")} if last else None,
        "dialog": talk,
        "interview": interview_out(session),
        "score": float(card.score) if card is not None and card.score is not None else None,
        "scoreMax": card.score_max if card is not None else 100,
        "opinion": opinion_out(card),
        "invite": invite_out(invite),
        "lookup": lookup,
        "duplicates": duplicates(c, card),
        "declined": declined,
    }


__all__ = ["overview", "status", "duplicates", "interview_out", "invite_out", "opinion_out", "chat_of", "talk_of",
           "channel_of", "LIVE_SECONDS"]
