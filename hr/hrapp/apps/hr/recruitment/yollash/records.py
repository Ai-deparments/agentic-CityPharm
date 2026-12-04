"""Small shared writes of recruiting: the source and reserve tags, the settings row, the log, the timeline, the purge."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Optional

from django.db import transaction
from django.utils import timezone

from ..models import (ActivityKind, Candidate, CandidateActivity, RecruitmentStage, RecruitmentTag, StageKind, TagKind)
from ..yollash_models import CandidateCard, Decision, OutreachMessage, RecruitingEvent, RecruitingSettings, SourcingSource

INBOUND, OUTBOUND, RESERVE = "inbound", "outbound", "rezerv"


def now():
    return timezone.now()


def source_tag(name: str) -> RecruitmentTag:
    """The SOURCE tag `inbound` (the bot, a vacancy's pipeline) or `outbound` (the reserve)."""
    tag = RecruitmentTag.objects.filter(kind=TagKind.SOURCE, name=name).first()
    return tag or RecruitmentTag.objects.create(kind=TagKind.SOURCE, name=name, legacy_id=f"src-{name}")


def reserve_tag() -> RecruitmentTag:
    tag = RecruitmentTag.objects.filter(kind=TagKind.TAG, name=RESERVE).first()
    return tag or RecruitmentTag.objects.create(kind=TagKind.TAG, name=RESERVE, legacy_id=f"tag-{RESERVE}")


def applied_stage() -> RecruitmentStage:
    from ..services import ensure_system_stages
    ensure_system_stages()
    return RecruitmentStage.objects.get(kind=StageKind.APPLIED)


def settings() -> RecruitingSettings:
    row = RecruitingSettings.objects.order_by("id").first()
    return row or RecruitingSettings.objects.create()


def tg_search_on() -> bool:
    """HR's one switch of the Telegram search (RecruitingSettings.tg_search_on, off by default): off, no group is found,
    joined or read and no reserve card comes from a post. Replies to people who write first are never behind it."""
    return bool(settings().tg_search_on)


def event(kind: str, *, candidate: Optional[Candidate] = None, message: Optional[OutreachMessage] = None,
          source: Optional[SourcingSource] = None, detail: str = "") -> RecruitingEvent:
    return RecruitingEvent.objects.create(kind=kind[:60], candidate=candidate, message=message, source=source,
                                          detail=str(detail)[:500], at=now())


def activity(candidate: Candidate, kind: str, detail: str = "", **fields) -> CandidateActivity:
    """The candidate's timeline, written by recruiting itself (no actor: the bot, the outreach)."""
    return CandidateActivity.objects.create(candidate=candidate, job_id=candidate.job_id, kind=kind, at=now(),
                                            detail=str(detail)[:200], **fields)


def created(candidate: Candidate, detail: str) -> None:
    activity(candidate, ActivityKind.CREATED, detail)


def purge_expired(today: date) -> int:
    """Rejected candidates, and reserve candidates (RESERVE_DAYS after they were found), whose `retain_until` has passed
    are deleted with everything about them (answers, card, messages); the log keeps the event without the person. A
    reserve candidate who said "no" is not waited for: deleted at once (outreach._decline). The keys of declined
    contacts stay, so they are never written to again. Bot chats that never became an application are forgotten after
    the retention days, and the dialog kept on any chat (`data["talk"]`, yollash/dialog.py) after the same idle days. Run by its own thread (runner.retention_loop), whatever else is switched off."""
    from django.db.models import Q

    from . import limits
    count = 0
    expired = CandidateCard.objects.filter(Q(decision=Decision.REJECTED) | Q(candidate__job__isnull=True), retain_until__lt=today)
    for card in expired.select_related("candidate"):
        with transaction.atomic():
            event("retention.purged", detail=f"card {card.id}")
            card.candidate.delete()
        count += 1
    from ..yollash_models import BotChat
    idle = now() - timedelta(days=limits.retention_days())
    BotChat.objects.filter(candidate__isnull=True, updated_at__lt=idle).delete()
    # the dialog of a chat that stays (an application, a hire) goes after the same idle days: the card keeps the answers
    for chat in BotChat.objects.filter(updated_at__lt=idle, data__has_key="talk").only("id", "data"):
        data = {k: v for k, v in (chat.data or {}).items() if k != "talk"}
        BotChat.objects.filter(id=chat.id).update(data=data)                    # update(): its idle date stays
    return count


def retain_until(today: date, days: int) -> date:
    return today + timedelta(days=max(1, int(days)))
