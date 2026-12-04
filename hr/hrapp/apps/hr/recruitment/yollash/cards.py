"""The web side of recruiting (/api/hr/recruitment/inbound, reserve, cards, outreach, bot/settings, sources).

Only people decide: `decide` (hire or reject) is reached only from a signed-in person's request (views.py, with
`hr.recruitment.edit`); no agent tool and no model output leads here. On hire the candidate moves to HIRED through the
recruitment module's own `transition`, onboarding is started (yollash/onboarding.py) and the bot tells the person; on
reject the reason is kept and the data is deleted after the retention days.
"""

from __future__ import annotations

import os
import re
from datetime import time
from typing import Any, Dict, List, Optional

from django.db import transaction
from django.db.models import Q, QuerySet

from hrapp.apps.hr.access import HrCaller, HrError

from .. import services as rs
from ..models import Candidate, CandidateTag, Job, JobStatus, RecruitmentStage, StageKind
from ..yollash_models import (CandidateCard, Decision, InterviewSession, OutreachMessage, OutreachMode, OutreachStatus, Origin,
                              RecruitingEvent, SourceKind, SourcingSource)
from . import holat, limits, onboarding, outreach, records, sozlar, tajriba, tg_account, topish, vacancies
from .bot import TOKEN_ENV
from .privacy import clean

OUTBOUND_ORIGINS = (Origin.TELEGRAM, Origin.HH, Origin.SITE)
# the reserve list: found outside, plus people HR added by hand without a Telegram username (agents/reserve.py, 20.11)
RESERVE_ORIGINS = OUTBOUND_ORIGINS + (Origin.MANUAL,)


def _iso(value) -> Optional[str]:
    return value.isoformat() if value is not None else None


def _card(c: Candidate) -> CandidateCard:
    card = getattr(c, "card", None)
    if card is None:
        raise rs.not_found()
    return card


def _interview_state(c: Candidate) -> str:
    sessions = list(c.interviews.all())
    if not sessions:
        return "NONE"
    return "ACTIVE" if any(s.status == "ACTIVE" for s in sessions) else "DONE"


def row_out(c: Candidate) -> Dict[str, Any]:
    card = _card(c)
    latest = max(c.evaluations.all(), key=lambda e: (e.at, e.id), default=None)
    ai = next((e for e in sorted(c.evaluations.all(), key=lambda e: (e.at, e.id), reverse=True)
               if e.reviewer_id is None and e.reviewer_user_id is None), None)
    contactable = card.origin in (Origin.TELEGRAM, Origin.SITE) and bool(card.telegram_username or card.telegram_user_id)
    declined = False
    if contactable:                                         # the person's "no", given under any of their identities
        declined = outreach.declined(outreach._keys(card.telegram_username, card.telegram_user_id))
    return {
        "id": c.id, "key": rs._own(c), "firstName": c.first_name, "lastName": c.last_name, "jobId": c.job_id,
        "jobTitle": c.job.title if c.job else None, "stageId": c.stage_id, "stageName": c.stage.name, "stageKind": c.stage.kind,
        "origin": card.origin, "headline": card.headline, "city": card.city, "skills": card.skills,
        "score": float(card.score) if card.score is not None else None, "scoreMax": card.score_max,
        "aiRating": ai.rating if ai else None, "rating": latest.rating if latest else None, "decision": card.decision,
        "interview": _interview_state(c), "createdAt": _iso(card.created_at),
        "tags": [link.tag.name for link in c.tag_links.all()], "contactable": contactable and not declined, "declined": declined,
        "vacancyId": card.vacancy_id, "vacancyTitle": card.vacancy.title if card.vacancy_id else None,
        "vacancyOpen": bool(card.vacancy_id) and card.vacancy.status == JobStatus.ACTIVE, "matchReason": card.match_reason,
    }


def _qs() -> QuerySet:
    return (Candidate.objects.filter(card__isnull=False)
            .select_related("job", "stage", "card", "card__vacancy").prefetch_related("evaluations", "interviews", "tag_links__tag"))


def outreach_out(m: OutreachMessage) -> Dict[str, Any]:
    c = m.candidate
    card = getattr(c, "card", None)
    return {"id": m.id, "candidateId": c.id, "candidateName": c.full_name, "headline": card.headline if card else "",
            "text": m.text, "status": m.status, "createdAt": _iso(m.created_at), "approvedAt": _iso(m.approved_at),
            "sentAt": _iso(m.sent_at), "error": m.error, "hozir": m.hozir_at is not None, "hozirAt": _iso(m.hozir_at)}


# ------------------------------------------------------------------ lists

def inbound(params) -> List[Dict[str, Any]]:
    """Everyone on a vacancy who came through the bot's conversation: the candidate bot's own applicants and the
    people the company account interviewed (recruiter.py: same steps, origin TELEGRAM/HH/MANUAL). Before e2e 18.11
    the latter were in neither list — the reserve is only the cards not on a vacancy."""
    qs = _qs().filter(job__isnull=False).filter(Q(card__origin=Origin.BOT) | Q(interviews__isnull=False)).distinct()
    if params.get("jobId"):
        qs = qs.filter(job=rs._pk(Job, params["jobId"]))
    status = (params.get("status") or "").lower()
    if status == "pending":
        qs = qs.filter(card__decision="")
    elif status == "hired":
        qs = qs.filter(card__decision=Decision.HIRED)
    elif status == "rejected":
        qs = qs.filter(card__decision=Decision.REJECTED)
    q = (params.get("search") or "").strip()[:80]
    if q:
        qs = qs.filter(Q(first_name__icontains=q) | Q(last_name__icontains=q) | Q(job__title__icontains=q))
    rows = [row_out(c) for c in qs.order_by("-card__created_at", "-id")[:500]]
    rows.sort(key=lambda r: (r["decision"] != "", -(r["score"] if r["score"] is not None else -1)))
    return rows


def reserve(params) -> Dict[str, Any]:
    """Outbound candidates (and those HR added by hand), not yet on a vacancy. A person's age and sex are never filters (Labour Code)."""
    qs = _qs().filter(card__origin__in=RESERVE_ORIGINS, job__isnull=True)
    vacancy = str(params.get("vacancyId") or "").strip()
    if vacancy == "none":                                   # found before the vacancy rule (19.11): no vacancy
        qs = qs.filter(card__vacancy__isnull=True)
    elif vacancy:
        qs = qs.filter(card__vacancy=rs._pk(Job, vacancy))
    origin = (params.get("origin") or "").upper()
    if origin in RESERVE_ORIGINS:
        qs = qs.filter(card__origin=origin)
    if params.get("city"):
        qs = qs.filter(card__city__iexact=str(params["city"])[:80])
    if params.get("skill"):
        skill = str(params["skill"])[:80]
        qs = qs.filter(Q(card__skills__icontains=skill) | Q(card__headline__icontains=skill))
    q = (params.get("search") or "").strip()[:80]
    ranked: List[int] = []
    if q:                                       # the candidate index: every word in any script, role synonyms, endings
        from ..candidate_search import ranked_ids
        ranked = ranked_ids(q, pool="reserve")
        qs = qs.filter(Q(id__in=ranked) | Q(first_name__icontains=q) | Q(card__headline__icontains=q)
                       | Q(card__skills__icontains=q) | Q(card__summary__icontains=q))
    cities = sorted({c for c in CandidateCard.objects.filter(origin__in=RESERVE_ORIGINS, candidate__job__isnull=True)
                     .exclude(city="").values_list("city", flat=True)})
    found_for = (CandidateCard.objects.filter(origin__in=RESERVE_ORIGINS, candidate__job__isnull=True)
                 .values_list("vacancy_id", "vacancy__title", "vacancy__status"))
    groups: Dict[Any, Dict[str, Any]] = {}
    for vid, title, status in found_for:              # the reserve under each vacancy it was found for
        g = groups.setdefault(vid, {"id": vid, "title": title, "open": status == JobStatus.ACTIVE, "count": 0})
        g["count"] += 1
    items = list(qs.order_by("-card__created_at", "-id")[:500])
    if ranked:                                  # best match first; the plain-text matches after, newest first
        place = {cid: i for i, cid in enumerate(ranked)}
        items.sort(key=lambda c: place.get(c.id, len(place)))
    return {"items": [row_out(c) for c in items], "cities": cities,
            "vacancies": sorted(groups.values(), key=lambda g: (g["id"] is None, not g["open"], -g["count"])),
            "openVacancies": vacancies.summary_out(vacancies.open_vacancies()), "searchPaused": outreach.paused() or ""}


def card_detail(candidate_id) -> Dict[str, Any]:
    c = _qs().filter(id=rs._pk(Candidate, candidate_id).id).first()
    if c is None:
        raise rs.not_found()
    card = _card(c)
    out = row_out(c)
    session = InterviewSession.objects.filter(candidate=c).order_by("-started_at").first()
    answers = list(session.answers.all()) if session else []
    now = holat.overview(c)        # the card's first screen (01.12): status, contacts, the live talk, duplicates
    out.update({
        "phone": c.phone, "email": c.email, "telegramUsername": card.telegram_username, "externalUrl": card.external_url,
        "summary": card.summary, "age": card.age, "gender": card.gender, "language": card.language,
        "consentAt": _iso(card.consent_at), "rejectReason": c.reject_reason,
        "onboarding": {"status": card.onboarding_status, "link": card.onboarding_link, "note": card.onboarding_note},
        "answers": [{"position": a.position + 1, "question": a.question, "criterion": a.criterion, "weight": a.weight,
                     "answer": a.answer, "via": a.via, "points": a.points, "maxPoints": a.max_points,
                     "rationale": a.rationale, "flagged": a.flagged} for a in answers],
        "outreach": [outreach_out(m) for m in c.outreach.select_related("candidate__card").order_by("-created_at")[:20]],
        "events": [{"kind": e.kind, "at": _iso(e.at), "detail": e.detail}
                   for e in RecruitingEvent.objects.filter(candidate=c).order_by("-at", "-id")[:50]],
        "dialog": now["dialog"], "now": now,
        # 01.12: where they live, office or online, the recruiter's own view, the online interview's review, the last
        # invitation's way (online link, the day the candidate asked for)
        "homeArea": card.home_area, "prefers": card.prefers, "opinion": card.opinion or None,
        "meetOpinion": card.meet_opinion or None, "invite": _invite_out(c),
    })
    return out


def live(candidate_id) -> Dict[str, Any]:
    """GET recruitment/cards/<id>/live: the card's first screen for ANY candidate (the drawer of the pipeline opens
    people added by hand too, who have no recruiting card): who they are, where they are in the recruiter's work, the
    contacts and channel, the conversation, the interview, the score and opinion, the invitation, the duplicates. The
    page asks again every holat.LIVE_SECONDS while it is open."""
    c = (Candidate.objects.select_related("job", "stage").prefetch_related("evaluations")
         .filter(id=rs._pk(Candidate, candidate_id).id).first())
    if c is None:
        raise rs.not_found()
    out = holat.overview(c)
    ai = next((e for e in sorted(c.evaluations.all(), key=lambda e: (e.at, e.id), reverse=True)
               if e.reviewer_id is None and e.reviewer_user_id is None), None)
    out.update({"id": c.id, "name": c.full_name, "jobTitle": c.job.title if c.job_id else None,
                "stageName": c.stage.name if c.stage_id else None, "stageKind": c.stage.kind if c.stage_id else None,
                "aiRating": ai.rating if ai else None, "passScore": records.settings().pass_score,
                "origin": getattr(getattr(c, "card", None), "origin", None) if out["hasCard"] else None,
                # the first messages the account sent: the conversation starts with them (RecruiterTalk)
                "outreach": [outreach_out(m) for m in c.outreach.select_related("candidate__card").order_by("-created_at")[:20]]})
    return out


def find_telegram(caller: HrCaller, candidate_id) -> Dict[str, Any]:
    """«Telegramni topish»: the recruiter account looks this phone up on its next beat (topish.py). The answer is the
    card's first screen with `asked`: asked | already | known | no_phone."""
    c = rs._pk(Candidate, candidate_id)
    result = topish.ask(c, by_user=caller.user_id)
    if result == "no_phone":
        raise HrError("no phone Telegram could look up", "no_phone", 409)
    out = live(c.id)
    out["asked"] = result
    return out


def _invite_out(c: Any) -> Optional[Dict[str, Any]]:
    from ..yollash_models import InterviewInvite
    row = InterviewInvite.objects.filter(candidate=c).order_by("-id").first()
    if row is None:
        return None
    return {"status": row.status, "mode": row.mode, "day": row.day.isoformat() if row.day else None,
            "at": row.at.strftime("%H:%M") if row.at else None, "meetLink": row.meet_link or None,
            "meetDemo": row.meet_demo, "wishDay": row.wish_day.isoformat() if row.wish_day else None,
            "wishAt": row.wish_at.strftime("%H:%M") if row.wish_at else None}


def _dialog(card: CandidateCard) -> List[Dict[str, Any]]:
    """The recruiter's conversation with this person, for HR: who said what, when, the questions passed on to HR
    (`forHr`) and the channel. Both doors (the candidate bot and the recruiter account, yollash/recruiter.py) keep it on
    one chat row per Telegram person, so it is read for every origin (01.12, holat.py): found by the card's
    Telegram id, else by the chat that made this card. Empty when the chat is gone (/stop, a «no», retention)."""
    return holat.talk_of(card, holat.chat_of(card, card.candidate_id))


# ------------------------------------------------------------------ the human decision

@transaction.atomic
def decide(caller: HrCaller, candidate_id, body: dict) -> Dict[str, Any]:
    if caller.user_id is None and not caller.is_operator:
        raise HrError("a person decides", "forbidden", 403)
    c = Candidate.objects.select_for_update(of=("self",)).select_related("job", "stage").get(id=rs._pk(Candidate, candidate_id).id)
    card = CandidateCard.objects.select_for_update().filter(candidate=c).first()
    if card is None:
        raise rs.not_found()
    if card.decision:
        raise HrError("already decided", "state", 409)
    if c.job is None:
        raise HrError("put the candidate on a vacancy first", "state", 409)
    what = str(body.get("decision") or "").lower()
    if what not in ("hire", "reject"):
        raise HrError("bad decision", "validation", 400, {"decision": "hire | reject"})
    reason = rs._text(body, "reason", limit=400)
    kind = StageKind.HIRED if what == "hire" else StageKind.REJECTED
    rs.ensure_system_stages()
    stage = RecruitmentStage.objects.get(kind=kind)
    if not c.job.stage_links.filter(stage=stage).exists():
        from ..models import JobStage
        JobStage.objects.get_or_create(job=c.job, stage=stage, defaults={"sort_order": stage.sort_order})
    rs.transition(caller, c, stage, reason if kind == StageKind.REJECTED else "")   # records the decision (on_stage)
    return card_detail(c.id)


@transaction.atomic
def on_stage(caller: HrCaller, c: Candidate, kind: str) -> None:
    """Called by services.transition for EVERY stage change of a candidate with a recruiting card — this page's buttons
    and the pipeline board alike — so a hire always starts onboarding, a rejection is always deleted after the retention
    days, and the bot always tells its applicant. A rejected candidate moved back into the pipeline is undecided again."""
    card = CandidateCard.objects.select_for_update().filter(candidate=c).first()
    if card is None:
        return
    if kind not in (StageKind.HIRED, StageKind.REJECTED):
        if card.decision == Decision.REJECTED:
            card.decision, card.retain_until, card.notice, card.decided_at, card.decided_by_id = "", None, "", None, None
            card.save(update_fields=["decision", "retain_until", "notice", "decided_at", "decided_by", "updated_at"])
            records.event("decision.reopened", candidate=c, detail=f"user {caller.user_id}")
        return
    if card.decision:
        return
    card.decision = Decision.HIRED if kind == StageKind.HIRED else Decision.REJECTED
    card.decided_by_id, card.decided_at = caller.user_id, records.now()
    if card.telegram_user_id and (card.origin == Origin.BOT or card.consent_at is not None):
        card.notice = card.decision      # the bot, or the company account that interviewed them, tells the person
    if kind == StageKind.HIRED:
        started = onboarding.start(c, c.job.title if c.job else "")       # its HR record, then the lesson
        card.onboarding_status, card.onboarding_link, card.onboarding_note = started["status"], started["link"], started["note"]
        records.event("decision.hired", candidate=c, detail=f"user {caller.user_id}; onboarding {started['status']}")
    else:
        card.retain_until = records.retain_until(rs.today(), limits.retention_days())
        records.event("decision.rejected", candidate=c, detail=f"user {caller.user_id}")
    card.save()


@transaction.atomic
def assign(caller: HrCaller, candidate_id, body: dict) -> Dict[str, Any]:
    """A reserve candidate onto a vacancy's pipeline (Applied). It leaves the reserve; its card and origin stay."""
    c = Candidate.objects.select_for_update().get(id=rs._pk(Candidate, candidate_id).id)
    _card(c)
    if c.job_id is not None:
        raise HrError("already on a vacancy", "state", 409)
    job = rs._pk(Job, body.get("jobId"))
    if job.status != JobStatus.ACTIVE:
        raise HrError("the job is not active", "state", 409)
    rs.ensure_system_stages()
    c.job, c.stage = job, RecruitmentStage.objects.get(kind=StageKind.APPLIED)
    c.save(update_fields=["job", "stage", "updated_at"])
    CandidateTag.objects.filter(candidate=c, tag=records.reserve_tag()).delete()
    CandidateCard.objects.filter(candidate=c).update(retain_until=None)    # on a vacancy: kept like any applicant
    records.created(c, f"rezervdan: {job.title[:60]}")
    records.event("reserve.assigned", candidate=c, detail=f"job {job.id}; user {caller.user_id}")
    return card_detail(c.id)


def make_draft(caller: HrCaller, candidate_id, model=None) -> Dict[str, Any]:
    c = rs._pk(Candidate, candidate_id)
    try:
        msg = outreach.draft(c, model, by_user=caller.user_id, auto_ok=False)      # a person asked: HR approves it
    except outreach.Refused as exc:
        card = CandidateCard.objects.filter(candidate=c).first()
        if exc.code == "no_contact" and not topish.known(card) and topish.telegram_phone(c.phone):
            # only a phone: the recruiter account finds their Telegram first (topish.py), then HR drafts again
            asked = topish.ask(c, by_user=caller.user_id, why="draft")
            raise HrError("their Telegram is being looked up by the phone", "lookup_asked", 409,
                          {"lookup": asked}) from None
        raise HrError(str(exc), "state", 409) from None
    return outreach_out(msg)


def mark_declined(caller: HrCaller, candidate_id) -> Dict[str, Any]:
    """HR's «Rad etdi / Отказался»: the person said no (in the conversation, or some other way). A reserve card is
    deleted at once (only the do-not-write hash stays), an applicant's card stays, never written to again."""
    c = rs._pk(Candidate, candidate_id)
    card = CandidateCard.objects.filter(candidate=c).first()
    if card is None or not (card.telegram_username or card.telegram_user_id or
                            (card.origin == Origin.HH and card.external_ref)):
        raise HrError("no contact to stop", "state", 409)
    if outreach.mark_declined(c, by_user=caller.user_id):
        return {"id": c.id, "deleted": True}
    return card_detail(c.id)


# ------------------------------------------------------------------ the outreach queue

def queue(params) -> Dict[str, Any]:
    outreach.unstick()                                      # a send left in SENDING by a crash: HR can settle it
    # the rows of a person who is gone (said no, retention) stay only for the limits, without person or text
    qs = OutreachMessage.objects.filter(candidate__isnull=False).select_related("candidate__card")
    status = (params.get("status") or "").upper()
    if status == OutreachStatus.SENT:
        qs = qs.filter(status__in=[OutreachStatus.SENDING, OutreachStatus.SENT])        # handed over: one tab
    elif status in OutreachStatus.values:
        qs = qs.filter(status=status)
    return {"items": [outreach_out(m) for m in qs.order_by("-created_at", "-id")[:500]], "limits": outreach.counts(),
            "mode": records.settings().outreach_mode}


def _ids(body: dict) -> List[int]:
    ids = body.get("ids")
    if not isinstance(ids, list) or not ids or len(ids) > 200:
        raise HrError("ids", "validation", 400, {"ids": "a list of 1–200 ids"})
    try:
        return [int(i) for i in ids]
    except (TypeError, ValueError):
        raise HrError("ids", "validation", 400, {"ids": "numbers"}) from None


def approve(caller: HrCaller, body: dict) -> Dict[str, int]:
    return {"approved": outreach.approve(_ids(body), caller.user_id)}


def send_now(caller: HrCaller, body: dict) -> Dict[str, int]:
    """«Hozir yubor / Отправить сейчас»: sent as soon as the limits allow, the quiet hours and the night included."""
    return {"sent_now": outreach.send_now(_ids(body), caller.user_id)}


def cancel(body: dict) -> Dict[str, int]:
    return {"cancelled": outreach.cancel(_ids(body))}


def settle(caller: HrCaller, body: dict, delivered: bool) -> Dict[str, int]:
    """HR's decision on sends whose outcome is unknown: delivered, or not (then the person may be written to again)."""
    return outreach.settle(_ids(body), delivered, caller.user_id)


# ------------------------------------------------------------------ settings and sources

def _env() -> Dict[str, str]:
    env = dict(os.environ)
    try:
        from django.conf import settings as dj
        if getattr(dj, "COMPANY_DIR", None):
            from hrapp.envfile import read_env
            env.update({k: v for k, v in read_env(dj.COMPANY_DIR / ".env").items() if v})
    except Exception:  # noqa: BLE001
        pass
    return env


def recruiter_link() -> str:
    from .recruiter import link
    return link()


def _hh_connected() -> bool:
    """hh.uz connected: our own employer sign-in (Sozlamalar → hh.uz, or `hrapp hh login`) in the company's folder, or —
    while the company reads the other system's sign-in (HH_TOKEN_SOURCE=rauf) — that one has a token."""
    import os
    from pathlib import Path
    from hrapp.hh.client import HhError, Settings, own_connected
    folder = os.environ.get("COMPANY_DIR")
    if not folder:
        return False
    if own_connected(Path(folder)):
        return True
    try:
        s = Settings.load(Path(folder))
        if not s.borrowed:
            return False
        from hrapp.hh.rauf import DEFAULT_DB, RaufTokenStore
        return bool(RaufTokenStore(s.rauf_db or DEFAULT_DB).load().get("access_token"))
    except HhError:
        return False


def settings_out() -> Dict[str, Any]:
    s, env = records.settings(), _env()
    return {"outreachMode": s.outreach_mode, "perHour": s.per_hour, "perDay": s.per_day, "hardPerHour": limits.HARD_PER_HOUR,
            "hardPerDay": limits.HARD_PER_DAY, "quietFrom": s.quiet_from.strftime("%H:%M"), "quietTo": s.quiet_to.strftime("%H:%M"),
            "quietOn": s.quiet_on, "hardNightOn": s.hard_night_on,
            "retentionDays": s.retention_days, "passScore": s.pass_score, "botConfigured": bool(env.get(TOKEN_ENV)),
            "botEnvVar": TOKEN_ENV, "accountConfigured": tg_account.configured(env), "accountEnvVars": list(tg_account.ENV),
            "telethonInstalled": tg_account.installed(), "hhConfigured": _hh_connected(),
            "autoJoinFound": s.auto_join_found, "searchPaused": outreach.paused() or "",
            # the Telegram search's one switch (off by default, the owner 30.11): who switched it last, and when
            "tgSearchOn": s.tg_search_on, "tgSearchChangedAt": _iso(s.tg_search_changed_at),
            "tgSearchChangedBy": _who(s.tg_search_changed_by_id),
            # where candidates write (vacancy texts, posts): the recruiter account's own chat, read from the account
            "recruiterLink": recruiter_link(),
            # the recruiter's everyday words, the competitors and the company's own meeting link (04.12)
            "recruiterWords": sozlar.configured(), "competitors": tajriba.clean_competitors(s.competitors),
            "meetLink": s.meet_link,
            "openVacancies": vacancies.summary_out(vacancies.open_vacancies())}


def _whole(body: dict, key: str, lo: int, hi: int) -> int:
    try:
        value = int(body.get(key))
    except (TypeError, ValueError):
        raise HrError("bad value", "validation", 400, {key: f"a whole number {lo}–{hi}"}) from None
    if not lo <= value <= hi:
        raise HrError("bad value", "validation", 400, {key: f"a whole number {lo}–{hi}"})
    return value


def _clock(body: dict, key: str) -> time:
    try:
        hh, mm = str(body.get(key) or "").split(":")
        return time(int(hh), int(mm))
    except (TypeError, ValueError):
        raise HrError("bad time", "validation", 400, {key: "HH:MM"}) from None


def _who(user_id: Optional[int]) -> str:
    """The web account's shown name (who last switched something), or "" (nobody yet, or the account is gone)."""
    if not user_id:
        return ""
    from django.contrib.auth import get_user_model
    user = get_user_model().objects.filter(pk=user_id).first()
    return str(getattr(user, "display_name", "") or getattr(user, "username", "") or "") if user else ""


def save_settings(body: dict, user_id: Optional[int] = None) -> Dict[str, Any]:
    """HR's recruiting settings; `user_id` is the web account that saves them (kept with the Telegram search's switch)."""
    s = records.settings()
    if "outreachMode" in body:
        mode = str(body.get("outreachMode") or "").upper()
        if mode not in OutreachMode.values:
            raise HrError("bad mode", "validation", 400, {"outreachMode": "APPROVE | AUTO"})
        if s.outreach_mode == OutreachMode.AUTO and mode != OutreachMode.AUTO:
            outreach.auto_off()                             # what AUTO approved by itself waits for a person again
        s.outreach_mode = mode
    if "perHour" in body:
        s.per_hour = _whole(body, "perHour", 0, limits.HARD_PER_HOUR)
    if "perDay" in body:
        s.per_day = _whole(body, "perDay", 0, limits.HARD_PER_DAY)
    if "quietFrom" in body:
        s.quiet_from = _clock(body, "quietFrom")
    if "quietTo" in body:
        s.quiet_to = _clock(body, "quietTo")
    if s.quiet_from == s.quiet_to:                          # any window (27.11), but not an empty one: switch it off
        raise HrError("quiet hours", "validation", 400,
                      {"quietTo": "the start and the end are the same: switch the quiet hours off instead"})
    for key, field in (("quietOn", "quiet_on"), ("hardNightOn", "hard_night_on")):
        if key in body:
            if not isinstance(body.get(key), bool):
                raise HrError("bad value", "validation", 400, {key: "true | false"})
            setattr(s, field, body[key])
    if "retentionDays" in body:
        s.retention_days = _whole(body, "retentionDays", limits.RETENTION_MIN, limits.RETENTION_MAX)
    if "passScore" in body:
        s.pass_score = _whole(body, "passScore", 0, 100)
    if "autoJoinFound" in body:
        if not isinstance(body.get("autoJoinFound"), bool):
            raise HrError("bad value", "validation", 400, {"autoJoinFound": "true | false"})
        s.auto_join_found = body["autoJoinFound"]
    if "recruiterWords" in body:
        if not isinstance(body.get("recruiterWords"), dict):
            raise HrError("bad value", "validation", 400, {"recruiterWords": "{uz: [...], ru: [...], address: [...]}"})
        s.recruiter_words = sozlar.clean_setting(body["recruiterWords"])
    if "competitors" in body:
        if not isinstance(body.get("competitors"), (list, str)):
            raise HrError("bad value", "validation", 400, {"competitors": "a list of names"})
        s.competitors = tajriba.clean_competitors(body["competitors"])
    if "meetLink" in body:
        link = str(body.get("meetLink") or "").strip()
        if link and (not re.fullmatch(r"https://[^\s<>\"']{4,290}", link)):
            raise HrError("bad link", "validation", 400, {"meetLink": "https://… (Google Meet, Zoom…)"})
        s.meet_link = link
    tg_switched = False
    if "tgSearchOn" in body:
        if not isinstance(body.get("tgSearchOn"), bool):
            raise HrError("bad value", "validation", 400, {"tgSearchOn": "true | false"})
        if body["tgSearchOn"] != s.tg_search_on:            # who and when only on a real change
            s.tg_search_on, tg_switched = body["tgSearchOn"], True
            s.tg_search_changed_by_id, s.tg_search_changed_at = user_id, records.now()
    s.save()
    if tg_switched:
        records.event("sourcing.tg_on" if s.tg_search_on else "sourcing.tg_off",
                      detail="Telegram groups and channels are searched too" if s.tg_search_on
                      else "the reserve is searched on hh only: no Telegram group is found, joined or read")
    records.event("settings.saved", detail=f"mode {s.outreach_mode}; {s.per_hour}/h {s.per_day}/d; quiet "
                  f"{'on ' + s.quiet_from.strftime('%H:%M') + '-' + s.quiet_to.strftime('%H:%M') if s.quiet_on else 'off'}; "
                  f"night {'on' if s.hard_night_on else 'off'}")
    return settings_out()


def source_out(s: SourcingSource) -> Dict[str, Any]:
    return {"id": s.id, "kind": s.kind, "handle": s.handle, "title": s.title, "enabled": s.enabled, "note": s.note,
            "joined": s.joined_at is not None, "lastCheckedAt": _iso(s.last_checked_at)}


def sources() -> List[Dict[str, Any]]:
    return [source_out(s) for s in SourcingSource.objects.order_by("kind", "handle")]


def add_source(body: dict) -> Dict[str, Any]:
    kind = str(body.get("kind") or "").upper()
    if kind not in SourceKind.values:
        raise HrError("bad kind", "validation", 400, {"kind": " | ".join(SourceKind.values)})
    handle = clean(body.get("handle") or "", 200)
    if not handle:
        raise HrError("required", "validation", 400, {"handle": "required"})
    if kind in (SourceKind.TG_CHANNEL, SourceKind.TG_GROUP):
        name = tg_account.public_handle(handle)
        if name is None:
            raise HrError("public only", "validation", 400,
                          {"handle": "a public @channel or t.me/name — private invite links are not open sources"})
        handle = f"@{name}"
    if SourcingSource.objects.filter(kind=kind, handle__iexact=handle).exists():
        raise HrError("already exists", "conflict", 409, {"handle": "already exists"})
    note = clean(body.get("note") or "", 400)
    if kind == SourceKind.OTHER and not note:
        note = "Nomaʼlum manba — aniqlashtirish kerak (masalan, «cloz»). Ishga tushirilmaydi."
    s = SourcingSource.objects.create(kind=kind, handle=handle, title=clean(body.get("title") or "", 120), note=note,
                                      enabled=kind != SourceKind.OTHER)
    records.event("sources.added", source=s, detail=kind)
    return source_out(s)


def source_action(source_id, action: str) -> Dict[str, Any]:
    s = rs._pk(SourcingSource, source_id)
    if action == "toggle":
        if s.kind == SourceKind.OTHER and not s.enabled:
            raise HrError("an unknown source is clarified first", "state", 409)
        s.enabled = not s.enabled
        s.save(update_fields=["enabled"])
        records.event("sources.toggled", source=s, detail=str(s.enabled))
        return source_out(s)
    if action == "delete":
        records.event("sources.deleted", detail=f"{s.kind} {s.id}")
        s.delete()
        return {"ok": True}
    raise HrError("not found", "not_found", 404)
