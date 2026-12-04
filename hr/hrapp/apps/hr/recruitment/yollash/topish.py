"""A candidate's Telegram found by their phone (the owner, 01.12: «рекрутер сам должен выяснять: сохраняет в контакты и
берёт юзернейм, потом контакт удаляет, если известен только его номер, а юзера нету»).

Only through the company's recruiter account (tg_account.py: Telegram's official client API, MTProto): the number is
imported as a contact (contacts.importContacts), the user it names is read (id and @username), and the contact is
deleted at once (contacts.deleteContacts). A number that is already one of the account's own contacts is only read:
it is never imported over (that would rename it) and never deleted. What Telegram shows is only what the person allows
(«who can find me by my number»): nobody found is an answer, not an error.

Who asks: HR's «Telegramni topish» on the card (`ask`), and the cabinet's «Birinchi xabar» when the card has a phone
but no Telegram (cards.make_draft): both only queue it (`telegram.lookup_asked`). The account lives in the runtime's
outbound thread (runner.outbound_loop), never in the web process — two connections with one session would burn it —
so that thread does the lookups (`tick`), one at a time, within the limits below, all in code:
- at most `per_day()` lookups a company day (HR_TG_LOOKUP_PER_DAY in the company's .env, default 20, never above 50);
- GAP_SECONDS between two lookups;
- after Telegram refused one (a flood wait, a privacy or spam limit) nothing for PAUSE_SECONDS, or the flood wait
  Telegram named if it is longer: the lookup is skipped quietly and its event says why (HR may ask again later).

What is kept: the @username and the Telegram id on the candidate's card (CandidateCard.telegram_username /
telegram_user_id, both there already: no new column). A card added by HR without a username (origin MANUAL) becomes a
TELEGRAM card, as agents/reserve.py makes it when HR gives a username. The log (RecruitingEvent) keeps the outcome and
the @username, never the phone or the id; nothing prints a phone.
"""

from __future__ import annotations

import os
import re
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

from django.db import transaction

from hrapp.runtime.clock import company_now, company_tz

from ..models import Candidate
from ..yollash_models import CandidateCard, Origin, RecruitingEvent
from . import limits, records

ASKED = "telegram.lookup_asked"
FOUND = "telegram.found"
NOT_FOUND = "telegram.not_found"
SKIPPED = "telegram.lookup_skipped"      # Telegram refused or failed: nothing learnt, quietly
CLOSED = "telegram.lookup_closed"        # not needed any more (a Telegram became known meanwhile): no call made
CALLS = (FOUND, NOT_FOUND, SKIPPED)      # a lookup Telegram was asked: these count against the day
KINDS = (ASKED, *CALLS, CLOSED)

PER_DAY_ENV = "HR_TG_LOOKUP_PER_DAY"
DEFAULT_PER_DAY, HARD_PER_DAY = 20, 50
GAP_SECONDS = 60
PAUSE_SECONDS = 3600


def telegram_phone(raw: Any) -> Optional[str]:
    """The number as Telegram wants it (+ and digits), or None. Nine digits are an Uzbek mobile number without 998."""
    digits = re.sub(r"\D", "", str(raw or ""))
    if len(digits) == 9:
        return "+998" + digits
    if 10 <= len(digits) <= 15:
        return "+" + digits
    return None


def known(card: Optional[CandidateCard]) -> bool:
    return bool(card is not None and (card.telegram_username or card.telegram_user_id))


def per_day(env: Optional[Dict[str, str]] = None) -> int:
    raw = (env if env is not None else os.environ).get(PER_DAY_ENV, "")
    try:
        value = int(str(raw).strip()) if str(raw).strip() else DEFAULT_PER_DAY
    except ValueError:
        value = DEFAULT_PER_DAY
    return max(0, min(HARD_PER_DAY, value))


def _day_start() -> datetime:
    local = limits.day_start(company_now())
    zone = company_tz()
    return local.replace(tzinfo=zone) if zone else local.astimezone()


def used_today() -> int:
    return RecruitingEvent.objects.filter(kind__in=CALLS, at__gte=_day_start()).count()


def _last(candidate_id: int) -> Optional[RecruitingEvent]:
    return RecruitingEvent.objects.filter(candidate_id=candidate_id, kind__in=KINDS).order_by("-at", "-id").first()


def state(candidate_id: int) -> Dict[str, Any]:
    """The card's lookup as HR sees it: {state: "" | asked | found | not_found | skipped | closed, at, username}."""
    last = _last(candidate_id)
    if last is None:
        return {"state": "", "at": None, "username": ""}
    name = last.detail if last.kind == FOUND and last.detail.startswith("@") else ""
    return {"state": last.kind.split(".")[-1].replace("lookup_", ""), "at": last.at.isoformat(), "username": name}


def ask(candidate: Candidate, *, by_user: Optional[int] = None, why: str = "") -> str:
    """Queue a lookup for this candidate. Returns "asked", "already" (one is waiting), "known" (the card has a
    Telegram) or "no_phone" (no number Telegram could read)."""
    card = CandidateCard.objects.filter(candidate=candidate).first()
    if known(card):
        return "known"
    if telegram_phone(candidate.phone) is None:
        return "no_phone"
    last = _last(candidate.id)
    if last is not None and last.kind == ASKED:
        return "already"
    records.event(ASKED, candidate=candidate, detail=f"user {by_user}" if by_user else why)
    return "asked"


def waiting() -> List[int]:
    """The candidates whose last lookup event is a request, oldest request first."""
    rows = (RecruitingEvent.objects.filter(kind__in=KINDS, candidate__isnull=False)
            .order_by("candidate_id", "-at", "-id").distinct("candidate_id").values_list("candidate_id", "kind", "at"))
    return [cid for cid, kind, _ in sorted((r for r in rows if r[1] == ASKED), key=lambda r: r[2])]


def _paused(instant: datetime) -> bool:
    last = RecruitingEvent.objects.filter(kind=SKIPPED).order_by("-at", "-id").first()
    if last is None:
        return False
    found = re.match(r"flood (\d+)", last.detail or "")
    wait = max(PAUSE_SECONDS, int(found.group(1)) if found else 0)
    return instant - last.at < timedelta(seconds=wait)


def _why(exc: BaseException) -> str:
    from .tg_account import refused
    seconds = getattr(exc, "seconds", None)
    if isinstance(seconds, int) and seconds > 0:
        return f"flood {seconds}"
    return f"{'refused' if refused(exc) else 'failed'} {type(exc).__name__}"[:60]


def tick(account: Any, moment: Optional[datetime] = None) -> str:
    """At most ONE lookup, if the limits allow it now. Returns what happened (for the runtime's log: never a phone)."""
    find = getattr(account, "find_by_phone", None) if account is not None else None
    if find is None:
        return "no account"
    queue = waiting()
    if not queue:
        return "nothing"
    instant = moment or records.now()
    if used_today() >= per_day():
        return "limit"
    last = RecruitingEvent.objects.filter(kind__in=CALLS).order_by("-at", "-id").values_list("at", flat=True).first()
    if last is not None and instant - last < timedelta(seconds=GAP_SECONDS):
        return "gap"
    if _paused(instant):
        return "paused"
    for cid in queue:
        c = Candidate.objects.filter(id=cid).first()
        if c is None:
            continue
        card = CandidateCard.objects.filter(candidate=c).first()
        phone = telegram_phone(c.phone)
        if known(card) or phone is None:
            records.event(CLOSED, candidate=c, detail="known" if known(card) else "no phone")
            continue
        try:
            found = find(phone)
        except Exception as exc:  # noqa: BLE001 — Telegram refused or is away: skipped quietly, said in the log
            records.event(SKIPPED, candidate=c, detail=_why(exc))
            return "skipped"
        if not found or not found.get("id"):
            records.event(NOT_FOUND, candidate=c)
            return "not_found"
        save(c, int(found["id"]), str(found.get("username") or ""))
        if found.get("contact_left"):                       # the delete failed: a person removes it on the account
            records.event("telegram.contact_left", candidate=c, detail=str(found["contact_left"])[:60])
        return "found"
    return "nothing"


@transaction.atomic
def save(c: Candidate, user_id: int, username: str) -> None:
    """The found Telegram onto the card (made for a candidate who had none: HR's own, MANUAL), never over one known."""
    username = username.lstrip("@")[:64]
    card = CandidateCard.objects.select_for_update().filter(candidate=c).first()
    if card is None:
        from ..services import today
        retain = None if c.job_id else records.retain_until(today(), limits.RESERVE_DAYS)
        card = CandidateCard.objects.create(candidate=c, origin=Origin.MANUAL, retain_until=retain)
    fields = []
    if not card.telegram_user_id:
        card.telegram_user_id = user_id
        fields.append("telegram_user_id")
    if username and not card.telegram_username:
        card.telegram_username = username
        fields.append("telegram_username")
    if card.origin == Origin.MANUAL and fields:
        card.origin = Origin.TELEGRAM               # as agents/reserve.py makes a card HR gives a username for
        fields.append("origin")
    if fields:
        card.save(update_fields=[*fields, "updated_at"])
    records.event(FOUND, candidate=c, detail=f"@{username}" if username else "")


__all__ = ["ask", "tick", "state", "save", "waiting", "per_day", "used_today", "telegram_phone", "KINDS"]
