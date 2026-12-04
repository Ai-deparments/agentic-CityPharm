"""The cabinet's side of the reserve from job sites (views.py: /api/hr/recruitment/zaxira…).

- «Zaxira uchun» vacancies: the list (with how many reserve people fit each now), add, change, switch off / on;
- the sources: each adapter's switch, HR's own cap a day, the Telegram channels' list, what the last run did, and the
  facts behind it (official API or public pages, robots.txt, the terms) — the sites that may not be read are listed
  too, with why and the lawful way;
- the digest: on / off, the time, how many people, the lowest score; the reserve's keeping days;
- «Zaxiraga qoʻshish»: a resume HR opened anywhere (the link and its text, pasted or sent by the bookmark) — read
  by rules (matn.py), shown to HR to check, then kept (collect.keep) as one more source, «manual».
"""

from __future__ import annotations

from datetime import time
from typing import Any, Dict, List, Optional

from django.db import transaction

from hrapp.apps.hr.access import HrError

from ..yollash import records
from ..yollash.privacy import clean
from ..zaxira_models import ReserveOffer, ReserveProfile, ReserveSite
from . import collect, digest, matn
from . import score as S
from .sites import registry


def _bad(field: str, why: str) -> HrError:
    return HrError(field, "validation", 400, {field: why})


def _int(body: Dict[str, Any], key: str, lo: int, hi: int) -> Optional[int]:
    raw = body.get(key)
    if raw in (None, ""):
        return None
    try:
        value = int(float(str(raw).replace(" ", "").replace(",", ".")))
    except (TypeError, ValueError):
        raise _bad(key, "a number") from None
    if not lo <= value <= hi:
        raise _bad(key, f"{lo}–{hi}")
    return value


def _text(body: Dict[str, Any], key: str, limit: int) -> str:
    return clean(str(body.get(key) or ""), limit)


# ------------------------------------------------------------------ «Zaxira uchun» vacancies

def profile_out(p: ReserveProfile, fit: Optional[int] = None) -> Dict[str, Any]:
    return {"id": p.id, "title": p.title, "city": p.city, "district": p.district, "experienceMin": p.experience_min,
            "experienceMax": p.experience_max, "salaryFrom": p.salary_from, "salaryTo": p.salary_to,
            "keywords": p.keywords, "mustHave": p.must_have, "note": p.note, "enabled": p.enabled,
            "fits": fit, "createdAt": p.created_at.isoformat() if p.created_at else None,
            "updatedAt": p.updated_at.isoformat() if p.updated_at else None}


def fits_count(p: ReserveProfile, min_score: int) -> int:
    t = S.of_profile(p)
    n = 0
    for c in digest.pool().select_related("resume_facts"):
        got = S.fit(t, S.of_card(c.card, getattr(c, "resume_facts", None)))
        n += got is not None and got[0] >= min_score
    return n


def profiles() -> Dict[str, Any]:
    floor = records.settings().digest_min_score
    rows = list(ReserveProfile.objects.all())
    return {"items": [profile_out(p, fits_count(p, floor) if p.enabled else None) for p in rows]}


def profile(profile_id: Any) -> Dict[str, Any]:
    p = _get(profile_id)
    return profile_out(p, fits_count(p, records.settings().digest_min_score))


def _get(profile_id: Any) -> ReserveProfile:
    if not str(profile_id).isdigit():
        raise HrError("not found", "not_found", 404)
    p = ReserveProfile.objects.filter(id=int(profile_id)).first()
    if p is None:
        raise HrError("not found", "not_found", 404)
    return p


def _fields(body: Dict[str, Any], partial: bool = False) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    if not partial or "title" in body:
        title = _text(body, "title", 120)
        if len(title) < 2:
            raise _bad("title", "required")
        out["title"] = title
    for key, attr, limit in (("city", "city", 80), ("district", "district", 80), ("keywords", "keywords", 2000),
                             ("mustHave", "must_have", 2000), ("note", "note", 2000)):
        if not partial or key in body:
            out[attr] = _text(body, key, limit)
    for key, attr, lo, hi in (("experienceMin", "experience_min", 0, 50), ("experienceMax", "experience_max", 0, 50),
                              ("salaryFrom", "salary_from", 0, 2_000_000_000), ("salaryTo", "salary_to", 0, 2_000_000_000)):
        if not partial or key in body:
            out[attr] = _int(body, key, lo, hi)
    if "enabled" in body:
        out["enabled"] = bool(body.get("enabled"))
    lo, hi = out.get("experience_min"), out.get("experience_max")
    if lo is not None and hi is not None and hi < lo:
        raise _bad("experienceMax", "not less than the least")
    lo, hi = out.get("salary_from"), out.get("salary_to")
    if lo is not None and hi is not None and hi < lo:
        raise _bad("salaryTo", "not less than the least")
    return out


def create(body: Dict[str, Any], user_id: Optional[int]) -> Dict[str, Any]:
    p = ReserveProfile.objects.create(created_by_id=user_id, **_fields(body))
    records.event("rezerv.profile_added", detail=f"profile {p.id}")
    return profile_out(p)


def update(profile_id: Any, body: Dict[str, Any]) -> Dict[str, Any]:
    p = _get(profile_id)
    fields = _fields(body, partial=True)
    merged = {f: fields.get(f, getattr(p, f)) for f in ("experience_min", "experience_max", "salary_from", "salary_to")}
    if merged["experience_min"] is not None and merged["experience_max"] is not None \
            and merged["experience_max"] < merged["experience_min"]:
        raise _bad("experienceMax", "not less than the least")
    if merged["salary_from"] is not None and merged["salary_to"] is not None and merged["salary_to"] < merged["salary_from"]:
        raise _bad("salaryTo", "not less than the least")
    for k, v in fields.items():
        setattr(p, k, v)
    p.save()
    records.event("rezerv.profile_changed", detail=f"profile {p.id}: {', '.join(sorted(fields))}"[:200])
    return profile_out(p)


def matches(profile_id: Any, limit: int = 20) -> Dict[str, Any]:
    """Who in the reserve fits this «Zaxira uchun» vacancy now, best first, with why (what the digest would offer)."""
    p = _get(profile_id)
    t = S.of_profile(p)
    rows = []
    for c in digest.pool().select_related("resume_facts"):
        got = S.fit(t, S.of_card(c.card, getattr(c, "resume_facts", None)))
        if got is not None:
            rows.append((got[0], c, got[1]))
    rows.sort(key=lambda x: (x[0], x[1].id), reverse=True)
    offered = {o.candidate_id: o.status for o in ReserveOffer.objects.filter(candidate_id__in=[c.id for _, c, _ in rows])}
    return {"total": len(rows), "items": [
        {"id": c.id, "name": c.full_name, "headline": c.card.headline, "city": c.card.city, "score": s,
         "why": S.why_text(why, "uz"), "whyRu": S.why_text(why, "ru"), "from": digest.sites_of(c),
         "url": digest.resume_url(c), "offered": offered.get(c.id)} for s, c, why in rows[:limit]]}


# ------------------------------------------------------------------ the sources and the digest's settings

def _clock(value: Any) -> time:
    try:
        hh, mm = str(value).split(":")[:2]
        return time(int(hh), int(mm))
    except (TypeError, ValueError):
        raise _bad("digestAt", "HH:MM") from None


def site_out(info: Dict[str, Any], row: Optional[ReserveSite]) -> Dict[str, Any]:
    return {**info, "enabled": bool(row and row.enabled), "dayLimit": row.day_limit if row else None,
            "requestsToday": row.requests if row and row.day == collect.company_date() else 0,
            "lastRunAt": row.last_run_at.isoformat() if row and row.last_run_at else None,
            "lastResult": row.last_result if row else "", "channels": row.channels if row else "",
            "pausedUntil": row.paused_until.isoformat() if row and row.paused_until else None}


def settings_out() -> Dict[str, Any]:
    st = records.settings()
    rows = {r.key: r for r in ReserveSite.objects.all()}
    from .sites.base import proxy
    return {"digestOn": st.digest_on, "digestAt": st.digest_at.strftime("%H:%M"), "digestSize": st.digest_size,
            "digestMinScore": st.digest_min_score, "reserveDays": st.reserve_days,
            "digestLastDay": st.digest_last_day.isoformat() if st.digest_last_day else None,
            "proxy": bool(proxy()),
            "sites": [site_out(info, rows.get(info["key"])) for info in registry.catalog()],
            "notAllowed": registry.not_allowed()}


def save_settings(body: Dict[str, Any], user_id: Optional[int]) -> Dict[str, Any]:
    st = records.settings()
    fields = []
    if "digestOn" in body:
        st.digest_on = bool(body["digestOn"])
        fields.append("digest_on")
    if "digestAt" in body:
        st.digest_at = _clock(body["digestAt"])
        fields.append("digest_at")
    if "digestSize" in body:
        st.digest_size = _int(body, "digestSize", 1, 10) or 5
        fields.append("digest_size")
    if "digestMinScore" in body:
        st.digest_min_score = _int(body, "digestMinScore", 0, 100) or 0
        fields.append("digest_min_score")
    if "reserveDays" in body:
        st.reserve_days = _int(body, "reserveDays", 7, 730) or 180
        fields.append("reserve_days")
    if fields:
        st.save(update_fields=fields + ["updated_at"])
    for item in body.get("sites") or []:
        if not isinstance(item, dict):
            continue
        key = str(item.get("key") or "")
        info = registry.info(key)
        if info is None:
            raise _bad("sites", f"unknown source {key[:20]}")
        with transaction.atomic():
            row = collect.site_row(key)
            changed = []
            if "enabled" in item:
                on = bool(item["enabled"])
                if on and not info["allowed"]:
                    raise _bad("sites", f"{key}: may not be read ({info['why']})")
                if on != row.enabled:
                    row.enabled, row.changed_by_id, row.changed_at = on, user_id, records.now()
                    changed += ["enabled", "changed_by", "changed_at"]
            if "dayLimit" in item:
                row.day_limit = _int(item, "dayLimit", 0, int(info["hardCap"]))
                changed.append("day_limit")
            if "channels" in item and key == "telegram":
                row.channels = clean(str(item.get("channels") or ""), 2000)
                changed.append("channels")
            if changed:
                row.save(update_fields=changed)
                records.event("rezerv.source_changed", detail=f"{key}: {', '.join(changed)}; user {user_id}"[:200])
    return settings_out()


# ------------------------------------------------------------------ «Zaxiraga qoʻshish»

def read_manual(body: Dict[str, Any]) -> Dict[str, Any]:
    """The pasted resume read by rules: what will be kept, for HR to check (and correct) before saving."""
    url = _text(body, "url", 500)
    text = str(body.get("text") or "")[:20000]
    if url and not url.startswith(("https://", "http://")):
        raise _bad("url", "a link (https://…)")
    if len(text.strip()) < 20 and not url:
        raise _bad("text", "the resume's text")
    r = matn.parse(text, site="manual", ref=matn.ref_of(url, text), url=url)
    return {"parsed": matn.preview(r), "summary": r.summary[:600]}


def save_manual(body: Dict[str, Any], user_id: Optional[int]) -> Dict[str, Any]:
    """HR's checked fields → the reserve (one more source, «manual»): the same person found by the same rules."""
    url = _text(body, "url", 500)
    text = str(body.get("text") or "")[:20000]
    fields = body.get("fields") if isinstance(body.get("fields"), dict) else {}
    r = matn.parse(text, site="manual", ref=matn.ref_of(url, text), url=url)
    title = clean(str(fields.get("title", r.title) or ""), 120)
    if len(title) < 2:
        raise _bad("title", "required")
    r.title = title
    r.name = clean(str(fields.get("name", r.name) or ""), 80)
    r.city = clean(str(fields.get("city", r.city) or ""), 80)
    r.district = clean(str(fields.get("district", r.district) or ""), 80)
    years = fields.get("experienceYears")
    if years not in (None, ""):
        y = matn.number(years)
        if y is None or not 0 <= y <= 50:
            raise _bad("experienceYears", "0–50")
        r.experience_months = int(float(str(years).replace(",", ".")) * 12)
    salary = fields.get("salary")
    if salary not in (None, ""):
        r.salary_from = matn.number(salary)
    if "skills" in fields:
        r.skills = [clean(s, 40) for s in str(fields.get("skills") or "").split(",") if s.strip()][:20]
    if "phone" in fields:
        r.phone = clean(str(fields.get("phone") or ""), 40)
    if "telegram" in fields:
        r.telegram = clean(str(fields.get("telegram") or ""), 64).lstrip("@")
    outcome = collect.keep(r)
    from ..zaxira_models import ResumeSighting
    seen = ResumeSighting.objects.filter(site="manual", ref=r.ref).first()
    records.event("rezerv.manual", candidate=seen.candidate if seen else None, detail=f"{outcome}; user {user_id}")
    return {"outcome": outcome, "candidateId": seen.candidate_id if seen else None}
