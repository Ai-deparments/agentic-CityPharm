"""The collection run: every enabled resume source → the reserve (the runtime's hr-rezerv thread, every RUN_SECONDS).

What is looked for: the enabled «Zaxira uchun» vacancies and the open vacancies (their role and city) — nothing else,
so no source is read «just in case». Each source runs with its own limits (sites/*: requests a day, the pause, pages
a query) and HR's switch (ReserveSite.enabled, off by default); a source that stops (its day's cap, a guard, no paid
access, robots.txt) says why in `last_result` and the others go on.

Each resume: the person is found (dedupe.py) — a new one becomes a reserve card (outreach._reserve_card: origin SITE, or
HH for hh; the reserve tag; kept `reserve_days`), a known one gets the sighting and the facts it lacked. Someone who said
no to the company is never kept again (outreach's own rule). What is kept is only what `Resume` holds.
"""

from __future__ import annotations

import re

from datetime import timedelta
from typing import Any, Callable, Dict, Iterable, List, Optional

from django.db import transaction
from django.db.models import F

from hrapp.runtime.clock import company_date

from ..models import Candidate
from ..yollash import outreach, records, vacancies
from ..yollash.privacy import clean, without_protected_facts
from ..yollash_models import CandidateCard, Origin
from ..zaxira_models import ReserveProfile, ReserveResume, ReserveSite, ResumeSighting
from . import dedupe
from .sites import registry
from .sites.base import Adapter, Polite, Query, Resume, Stop

RUN_SECONDS = 1800
MAX_NEW_PER_RUN = 60                    # new reserve people one run may add, all sources together


def queries() -> List[Query]:
    """The enabled «Zaxira uchun» vacancies, then the open ones: their role (without the title's note) and city."""
    out: List[Query] = []
    seen = set()
    for p in ReserveProfile.objects.filter(enabled=True).order_by("id"):
        q = Query(" ".join(vacancies.NOTE.sub(" ", p.title).split()) or p.title, p.city)
        if (q.text.lower(), q.city.lower()) not in seen:
            seen.add((q.text.lower(), q.city.lower()))
            out.append(q)
    for v in vacancies.open_vacancies():
        q = Query(" ".join(vacancies.NOTE.sub(" ", v.title).split()) or v.title, v.city)
        if (q.text.lower(), q.city.lower()) not in seen:
            seen.add((q.text.lower(), q.city.lower()))
            out.append(q)
    return out[:20]


def site_row(key: str) -> ReserveSite:
    row, _ = ReserveSite.objects.get_or_create(key=key)
    return row


def day_cap(adapter: Adapter, row: ReserveSite) -> int:
    """Requests a day: HR's own number (the page's setting) or the adapter's default — never above its hard cap."""
    return max(0, min(adapter.hard_cap, row.day_limit if row.day_limit is not None else adapter.per_day))


def why_not_now(adapter: Adapter, row: ReserveSite, now=None) -> str:
    """Why this source is not read now ("" = it may be): it was limited by the site until a later day, or it is
    outside the working hours (public pages are read only then)."""
    from hrapp.runtime.clock import company_now
    now = now or company_now()
    if row.paused_until is not None and now.date() < row.paused_until:
        return f"paused until {row.paused_until.isoformat()} (the site limited us)"
    if adapter.hours and not (adapter.hours[0] <= now.hour < adapter.hours[1]):
        return "outside working hours"
    return ""


GUARD_WORDS = "Sayt cheklov qoʻydi (captcha yoki rad etish) — ertaga yana urinib koʻraman. / Сайт ограничил доступ " \
              "(капча или отказ) — попробую завтра."


def taker(adapter: Adapter) -> Callable[[], bool]:
    """One more request today for this source, if its cap allows: counted before the request, under a row lock."""
    def take() -> bool:
        today = company_date()
        with transaction.atomic():
            row = ReserveSite.objects.select_for_update().get(id=site_row(adapter.key).id)
            if row.day != today:
                row.day, row.requests = today, 0
            if row.requests >= day_cap(adapter, row):
                row.save(update_fields=["day", "requests"])
                return False
            row.requests = F("requests") + 1
            row.save(update_fields=["day", "requests"])
        return True
    return take


def _person_name(name: str) -> tuple:
    words = clean(name, 120).split()
    good = [w for w in words if outreach.good_name(w)]
    return ((good[0] if good else "")[:80], " ".join(good[1:])[:80])


def _facts(cand: Candidate, r: Resume) -> None:
    """The work facts: kept when new, filled where they were empty, the newer resume's date."""
    facts, _ = ReserveResume.objects.get_or_create(candidate=cand)
    changed = []
    for name in ("experience_months", "salary_from", "salary_to"):
        value = getattr(r, name)
        if value is not None and getattr(facts, name) is None:
            setattr(facts, name, value)
            changed.append(name)
    if r.positions and not facts.positions:
        facts.positions = [clean(without_protected_facts(p, ""), 120) for p in r.positions[:3]]
        changed.append("positions")
    if r.district and not facts.district:
        facts.district = clean(r.district, 80)
        changed.append("district")
    if r.resume_date and (facts.resume_date is None or r.resume_date > facts.resume_date):
        facts.resume_date = r.resume_date
        changed.append("resume_date")
    if changed:
        facts.save(update_fields=changed + ["updated_at"])


IDS = re.compile(r"(?i)(?:pasport|паспорт|passport|jshshir|пинфл|pinfl|id[\s-]*karta)?[\s:№#-]*"
                 r"(?:\b[A-Z]{2}\s?\d{7}\b|\b\d{14}\b|\b(?:\d{4}[\s-]?){3}\d{4}\b)")


def no_ids(text: str) -> str:
    """No passport series and number, no personal number (JShShIR / ПИНФЛ, 14 digits), no bank card — never kept."""
    return re.sub(r"[ \t]{2,}", " ", IDS.sub(" ", str(text or ""))).strip(" ,;")


def keep(r: Resume, *, days: Optional[int] = None) -> str:
    """One resume into the reserve: "new" | "known" (a sighting added to a person HR has) | "seen" (this very resume
    again) | "skipped" (said no before, or nothing to keep)."""
    if not r.ref or not (r.title or r.positions or r.skills):
        return "skipped"
    if ResumeSighting.objects.filter(site=r.site, ref=r.ref).exists():
        seen = ResumeSighting.objects.get(site=r.site, ref=r.ref)
        if r.resume_date and (seen.resume_date is None or r.resume_date > seen.resume_date):
            ResumeSighting.objects.filter(id=seen.id).update(resume_date=r.resume_date, seen_at=records.now())
            _facts(seen.candidate, r)
        return "seen"
    with transaction.atomic():
        person = dedupe.find(r)
        if person is not None:
            ResumeSighting.objects.create(candidate=person, site=r.site, ref=r.ref[:200], url=r.url[:500],
                                          seen_at=records.now(), resume_date=r.resume_date)
            _facts(person, r)
            records.event("rezerv.seen_again", candidate=person, detail=r.site)
            return "known"
        first, last = _person_name(r.name)
        title = clean(without_protected_facts(r.title, ""), 200)
        skills = clean(without_protected_facts(", ".join(r.skills[:20]), ""), 500)
        summary = clean(no_ids(without_protected_facts(r.summary)), 1200)
        cand = outreach._reserve_card(origin=Origin.HH if r.site == "hh" else Origin.SITE, ref=f"{r.site}:{r.ref}"[:300],
                                      url=r.url, first_name=first, headline=title, skills=skills,
                                      city=clean(r.city, 80), summary=summary, phone=clean(r.phone, 40),
                                      username=r.telegram.lstrip("@")[:64] if r.telegram else "",
                                      language=r.language if r.language in ("uz", "ru") else "uz")
        if cand is None:
            return "skipped"
        if last:
            Candidate.objects.filter(id=cand.id).update(last_name=last)
        keep_days = days if days is not None else int(records.settings().reserve_days or 180)
        CandidateCard.objects.filter(candidate=cand).update(
            retain_until=records.retain_until(company_date(), keep_days))
        ResumeSighting.objects.create(candidate=cand, site=r.site, ref=r.ref[:200], url=r.url[:500],
                                      seen_at=records.now(), resume_date=r.resume_date)
        _facts(cand, r)
    return "new"


def run_source(adapter: Adapter, qs: List[Query], *, http: Any = None, sleep: Any = None,
               budget: Optional[List[int]] = None, now=None) -> Dict[str, Any]:
    """One source's run: its resumes kept, what happened said in `last_result` (counts and why it stopped). A captcha
    or a refusal (403/429) stops the source until tomorrow and says so in the log HR reads — never around it."""
    row = site_row(adapter.key)
    wait = why_not_now(adapter, row, now)
    if wait:
        return {"new": 0, "known": 0, "seen": 0, "skipped": 0, "stopped": wait}
    kw = {} if sleep is None else {"sleep": sleep}
    get = Polite(adapter, taker(adapter), http=http, **kw)
    counts = {"new": 0, "known": 0, "seen": 0, "skipped": 0}
    why = ""
    budget = budget if budget is not None else [MAX_NEW_PER_RUN]
    try:
        for r in adapter.fetch(qs, get):
            if budget[0] <= 0:
                why = "run limit"
                break
            outcome = keep(r)
            counts[outcome] += 1
            if outcome == "new":
                budget[0] -= 1
    except Stop as stop:
        why = stop.why
    except Exception as exc:  # noqa: BLE001 — a page changed its shape: this source stops, the others go on
        why = f"error {type(exc).__name__}"
    text = f"new {counts['new']}, known {counts['known']}, seen {counts['seen']}" + (f" · {why}" if why else "")
    fields: Dict[str, Any] = {"last_run_at": records.now(), "last_result": text[:300]}
    if why.startswith("guard"):
        fields["paused_until"] = company_date() + timedelta(days=1)
        fields["last_result"] = f"{GUARD_WORDS} ({why})"[:300]
        records.event("rezerv.site_limited", detail=f"{adapter.key}: {why}")
    ReserveSite.objects.filter(key=adapter.key).update(**fields)
    records.event("rezerv.collected", detail=f"{adapter.key}: {text}"[:300])
    return {**counts, "stopped": why}


def run(adapters: Optional[Iterable[Adapter]] = None, *, http: Any = None, sleep: Any = None, now=None) -> Dict[str, Any]:
    """Every enabled source once (HR's switches), for the vacancies' queries. Nothing to look for → nothing is read.
    (The Telegram channels are read by the recruiter account's own thread: telegram.py.)"""
    qs = queries()
    if not qs:
        return {"paused": "no «Zaxira uchun» or open vacancy"}
    chosen = list(adapters) if adapters is not None else registry.adapters()
    on = set(ReserveSite.objects.filter(enabled=True).values_list("key", flat=True))
    out: Dict[str, Any] = {}
    budget = [MAX_NEW_PER_RUN]
    for adapter in chosen:
        if adapter.key not in on:
            continue
        out[adapter.key] = run_source(adapter, qs, http=http, sleep=sleep, budget=budget, now=now)
    return out


def purge_offers(today=None) -> int:
    """The digest's rows of people who are gone go with them (CASCADE); old rows of a decided offer stay a year."""
    from ..zaxira_models import ReserveOffer
    day = today or company_date()
    n, _ = ReserveOffer.objects.filter(day__lt=day - timedelta(days=365)).delete()
    return n
