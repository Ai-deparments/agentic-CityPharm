"""What an agent may see of hh's answers, and what only the HR cabinet sees.

Agents (the recruiter, the head of HR) get (decisions/018): a resume's title, city,
years of experience, last positions (company and role), key skills, education level, the salary asked, the response's
state and dates, hh's link. Never: names, contacts, age or birth date, gender, photo, citizenship, family, the resume's
free text (it may hold any of these), hh's `actions` links (they open contacts and spend them). Every field is picked
here by name: what hh adds tomorrow does not reach an agent by default. The runtime's masking (runtime/masking.py)
still reads every tool's answer after this.

`for_hr_cabinet` is the full resume for the HR staff's own page (the backend checks the person's HR role first):
hh's resume as it came, without `actions`/`download`/contact links. It is never given to a model.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from ..apps.hr.recruitment.yollash.privacy import redact, without_protected_facts

MAX_POSITIONS = 3
MAX_SKILLS = 15


def salary(s: Optional[Dict[str, Any]]) -> Optional[str]:
    if not isinstance(s, dict):
        return None
    lo, hi, cur = s.get("from"), s.get("to"), s.get("currency") or ""
    amount = s.get("amount")
    if amount:
        return f"{amount} {cur}".strip()
    if lo and hi:
        return f"{lo}–{hi} {cur}".strip()
    if lo:
        return f"from {lo} {cur}".strip()
    return f"up to {hi} {cur}".strip() if hi else None


def _name(x: Any) -> Optional[str]:
    return x.get("name") if isinstance(x, dict) else None


def _work_text(value: Any, limit: int = 120) -> Optional[str]:
    """A short work label (a position, a company, a skill): contacts and protected facts cut, bounded."""
    if not value:
        return None
    text = without_protected_facts(redact(str(value)))
    return text.strip()[:limit] or None


def _years(resume: Dict[str, Any]) -> Optional[float]:
    months = (resume.get("total_experience") or {}).get("months") if isinstance(resume.get("total_experience"), dict) else None
    return round(months / 12, 1) if months else None


def _positions(resume: Dict[str, Any]) -> List[Dict[str, Any]]:
    out = []
    for job in (resume.get("experience") or [])[:MAX_POSITIONS]:
        if not isinstance(job, dict):
            continue
        out.append({"company": _work_text(job.get("company"), 80), "position": _work_text(job.get("position"), 80),
                    "start": (job.get("start") or "")[:7] or None, "end": (job.get("end") or "")[:7] or None})
    return out


def _last_job(resume: Dict[str, Any]) -> Optional[str]:
    jobs = resume.get("experience") or []
    if jobs and isinstance(jobs[0], dict):
        return ", ".join(x for x in (_work_text(jobs[0].get("company"), 80), _work_text(jobs[0].get("position"), 80)) if x) or None
    last = resume.get("last_experience") or resume.get("last_employer")
    if isinstance(last, dict):
        return ", ".join(x for x in (_work_text(last.get("company"), 80), _work_text(last.get("position"), 80)) if x) or None
    return None


def resume_card(resume: Dict[str, Any]) -> Dict[str, Any]:
    """A resume as a search hit or inside a response: work only."""
    resume = resume if isinstance(resume, dict) else {}
    return {"resume_id": str(resume.get("id") or "") or None, "title": _work_text(resume.get("title"), 160),
            "city": _name(resume.get("area")), "experience_years": _years(resume), "salary": salary(resume.get("salary")),
            "last_job": _last_job(resume), "url": resume.get("alternate_url"), "source": "hh.uz"}


def resume_summary(resume: Dict[str, Any]) -> Dict[str, Any]:
    """One resume for an agent: its card plus positions, skills and education level — still no person in it."""
    card = resume_card(resume)
    skills = [s for s in (_work_text(x, 40) for x in (resume.get("skill_set") or [])[:MAX_SKILLS]) if s]
    education = resume.get("education") or {}
    level = _name(education.get("level")) if isinstance(education, dict) else None
    langs = [f"{_name(lang)} ({_name(lang.get('level'))})" for lang in (resume.get("language") or [])[:5]
             if isinstance(lang, dict) and _name(lang)]
    return dict(card, positions=_positions(resume), skills=skills, education_level=level, languages=langs,
                employment=[_name(x) for x in (resume.get("employments") or []) if _name(x)][:4],
                schedule=[_name(x) for x in (resume.get("schedules") or []) if _name(x)][:4],
                note="no names, contacts, age, photo or the resume's own text: HR opens the full resume in the HR cabinet")


def response_row(item: Dict[str, Any]) -> Dict[str, Any]:
    item = item if isinstance(item, dict) else {}
    return {"response_id": str(item.get("id") or "") or None, "state": _name(item.get("state")),
            "created": (item.get("created_at") or "")[:10] or None, "updated": (item.get("updated_at") or "")[:10] or None,
            "has_updates": bool(item.get("has_updates")), "resume": resume_card(item.get("resume") or {})}


def vacancy_row(v: Dict[str, Any]) -> Dict[str, Any]:
    v = v if isinstance(v, dict) else {}
    counters = v.get("counters") or {}
    return {"vacancy_id": str(v.get("id") or "") or None, "title": v.get("name"), "city": _name(v.get("area")),
            "salary": salary(v.get("salary") or v.get("salary_range")), "published": (v.get("published_at") or "")[:10] or None,
            "employer": _name(v.get("employer")),
            "responses": counters.get("responses") if isinstance(counters, dict) else None,
            "new_responses": (counters.get("unread_responses") if isinstance(counters, dict) else None),
            "url": v.get("alternate_url"), "source": "hh.uz"}


DROP_FOR_CABINET = ("actions", "download", "owner", "creds", "paid_services")


def for_hr_cabinet(resume: Dict[str, Any]) -> Dict[str, Any]:
    """The full resume for HR's own page (never a model): as hh gave it, minus links that act on hh."""
    return {k: v for k, v in (resume or {}).items() if k not in DROP_FOR_CABINET}
