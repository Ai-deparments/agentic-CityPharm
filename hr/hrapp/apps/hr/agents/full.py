"""Everything HR knows, for the people allowed to know it (the owner's words, 2026-11-19: «сделай чтобы он всё мог мне
давать и читать: от ЗП до сотрудников, давомат и даже резерв, полностью»).

data.py and recruitment/yollash/agent_view.py give HR's agents anonymized totals and candidate references: that stays
the rule for everyone else. This module gives the full records — candidates with their contacts, resume text, the
recruiter's dialog and the outreach messages; employees with their contacts; each person's pay, fines and bonuses;
attendance day by day; vacancies — but ONLY when the person whose question is being answered may see them, decided here
in code from who asked (`Engine.asker`, set by CompanyAPI from the sender's Telegram id, never from the prompt):

- the owner (company.yaml `people:` owner: true) — everything;
- a person whose `approver_for` names `hr` (or "*") — everything (they decide HR's approvals already);
- a person whose Telegram account is bound to an active HR web account: what that account may see on the HR pages —
  each section needs its page permission (staff `hr.personal_info.view`, payroll `hr.payroll.view`, attendance
  `hr.attendance.view`, recruiting `hr.recruitment.view`) and per-employee rows stay within its scope (ALL / TEAM / SELF:
  access.HrCaller.visible);
- nobody else, never a question asked in a group (a group's answer is read by everyone in it), and never a run nobody
  asked (a schedule, a follow-up): `{"error", "refused": true}` and nothing is read.

The platform's masking (runtime/masking.py) still replaces names and phones with placeholders on the way to the model and
puts the real values back in the answer the asker reads. A person's age and sex are never given (informational only, never a reason:
docs/hr-recruiting.md). Every answer is capped in size; money is in so'm (the tables keep tiyin).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any, Dict, Iterable, List, Optional

SECTIONS = {"staff": "hr.personal_info.view", "payroll": "hr.payroll.view", "attendance": "hr.attendance.view",
            "recruitment": "hr.recruitment.view"}
DECIDE = "hr.recruitment.edit"
LIMIT = 30
TEXT = 1500


@dataclass
class Access:
    everyone: bool                       # the owner or an HR approver: every employee
    caller: Any = None                   # the HR web account's scope (access.HrCaller), when that is the reason
    principal: Any = None
    user_id: Optional[int] = None        # the web account, for "approved by"
    name: str = ""

    def profiles(self):
        from hrapp.apps.hr.core.models import EmployeeProfile
        return EmployeeProfile.objects.all() if self.everyone else self.caller.visible()

    def may_decide(self) -> bool:
        return self.everyone or bool(self.principal is not None and self.principal.can(DECIDE))


def refusal(why: str) -> Dict[str, Any]:
    return {"error": why, "refused": True}


def access(asker: Optional[Dict[str, Any]], section: str) -> "Access | Dict[str, Any]":
    """Who may read `section` for this asker: an Access, or the refusal (a dict) to give back as the tool's answer."""
    if not asker:
        return refusal("Personal HR records are read only for a person's own question in a private chat (nobody asked here).")
    if asker.get("in_group"):
        return refusal("Asked in a group: personal HR records (pay, contacts, attendance) are given only in a private chat "
                       "with the bot. Ask me there.")
    web = None
    if asker.get("telegram_id"):
        try:
            from hrapp.apps.hr.payroll.agent import web_account_of
            web = web_account_of(asker.get("telegram_id"))
        except Exception:  # noqa: BLE001 — no HR tables: only the company.yaml reasons count
            web = None
    principal, caller = web if web else (None, None)
    user_id = getattr(principal, "id", None) if principal is not None and getattr(principal, "realm", "") == "staff" else None
    name = str(asker.get("name") or "")
    if asker.get("owner") or ({"hr", "*"} & set(asker.get("approver_for") or [])):
        return Access(True, caller, principal, user_id, name)
    if principal is not None and principal.can(SECTIONS[section]):
        from hrapp.apps.hr.core.models import Scope
        return Access(caller.scope == Scope.ALL or caller.is_operator, caller, principal, user_id, name)
    return refusal("This person may not see these HR records (only the owner, HR's approvers and HR web accounts with "
                   "this page's permission). Say so plainly; the totals (counts, sums over 3+ people) stay available.")


# ------------------------------------------------------------------------------------------------- helpers
def _iso(value: Any) -> Optional[str]:
    return value.isoformat() if hasattr(value, "isoformat") else (str(value) if value else None)


def _som(minor: Any) -> Optional[int]:
    return None if minor is None else int(round(int(minor) / 100))


def _cut(text: Any, limit: int = TEXT) -> str:
    text = str(text or "").strip()
    return text if len(text) <= limit else text[:limit].rsplit(" ", 1)[0] + " …"


def _words(query: str) -> List[str]:
    return [w for w in re.split(r"[\s,;]+", str(query or "").strip()) if len(w) >= 2][:6]


def _limit(value: Any, default: int = 15) -> int:
    try:
        return max(1, min(LIMIT, int(value or default)))
    except (TypeError, ValueError):
        return default


def _month(period: Any) -> tuple:
    """(first day, last day) of "YYYY-MM" (empty: this month on the company's clock)."""
    from hrapp.runtime.clock import company_date
    text = str(period or "").strip()
    start = date.fromisoformat(text[:7] + "-01") if re.match(r"^\d{4}-\d{2}", text) else company_date().replace(day=1)
    end = (start.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
    return start, end


def _find_profiles(acc: Access, who: str):
    """Employees (within the asker's scope) whose name, number, e-mail or handle matches every word of `who`."""
    from django.db.models import Q
    qs = acc.profiles().select_related("employee", "department", "job_title", "office", "manager")
    for w in _words(who):
        qs = qs.filter(Q(first_name__icontains=w) | Q(last_name__icontains=w) | Q(employee__full_name__icontains=w)
                       | Q(work_email__icontains=w) | Q(handle__icontains=w) | Q(legacy_id__iexact=w)
                       | Q(card__employee_no__iexact=w))
    return qs


def _employee_row(p) -> Dict[str, Any]:
    staff = getattr(p, "employee", None)
    personal = getattr(p, "personal", None) if hasattr(p, "personal") else None
    return {"employee": p.full_name, "employee_no": getattr(getattr(p, "card", None), "employee_no", None),
            "job_title": p.job_title.name if p.job_title_id else (getattr(staff, "position", "") or None),
            "department": p.department.name if p.department_id else None,
            "office": p.office.name if p.office_id else (getattr(staff, "branch", None)),
            "manager": p.manager.full_name if p.manager_id else None, "status": p.status,
            "hired_at": _iso(p.hired_at), "employment_type": p.employment_type,
            "phone": (getattr(staff, "phone", None) or (personal.phone if personal else "")) or None,
            "work_email": p.work_email or None,
            "telegram_linked": bool(getattr(staff, "telegram_id", None)),
            "telegram_name": getattr(staff, "telegram_name", None)}


# ------------------------------------------------------------------------------------------------- staff
def staff_list(acc: Access, query: str = "", department: str = "", status: str = "", limit: Any = 30) -> Dict[str, Any]:
    qs = _find_profiles(acc, query) if query else acc.profiles().select_related("employee", "department", "job_title",
                                                                                "office", "manager")
    if department:
        qs = qs.filter(department__name__icontains=str(department)[:80])
    if status:
        qs = qs.filter(status__iexact=str(status)[:20])
    total = qs.count()
    rows = [_employee_row(p) for p in qs.order_by("last_name", "first_name")[:_limit(limit, 30)]]
    return {"total": total, "shown": len(rows), "employees": rows}


def person(acc: Access, who: str) -> Dict[str, Any]:
    """One employee's whole card: job, contacts, base salary, the last payslips, this month's attendance."""
    found = list(_find_profiles(acc, who)[:5]) if _words(who) else []
    if not found:
        return {"error": f"No employee matches «{_cut(who, 60)}» among those this person may see."}
    if len(found) > 1:
        return {"error": "Several people match: say which one", "matches": [_employee_row(p) for p in found]}
    p = found[0]
    out = _employee_row(p)
    profile = getattr(p, "payroll_profile", None) if hasattr(p, "payroll_profile") else None
    out["base_salary_som"] = _som(profile.base_salary) if profile else None
    out["payslips"] = payroll(acc, who=p.full_name, months=3).get("records", [])
    start, end = _month("")
    out["attendance_this_month"] = attendance(acc, who=p.full_name, date_from=start.isoformat(),
                                              date_to=end.isoformat()).get("summary")
    return out


# ------------------------------------------------------------------------------------------------- payroll
def payroll(acc: Access, period: str = "", who: str = "", months: int = 1) -> Dict[str, Any]:
    """Each person's pay: base, gross, deductions, net, worked days, with fines and bonuses and their reasons. `period`
    YYYY-MM (empty: the latest periods); `who` narrows to one person."""
    from hrapp.apps.hr.payroll.models import PayrollAdjustment, PayrollPeriod, PayrollRecord
    periods = PayrollPeriod.objects.order_by("-period_start")
    if period:
        start, _ = _month(period)
        periods = periods.filter(period_start__year=start.year, period_start__month=start.month)
    periods = list(periods[:max(1, min(12, int(months or 1)))])
    if not periods:
        return {"error": f"No payroll period {period or 'yet'}."}
    people = _find_profiles(acc, who) if who else acc.profiles()
    ids = list(people.values_list("id", flat=True)[:500])
    recs = (PayrollRecord.objects.filter(period__in=periods, employee_id__in=ids)
            .select_related("period", "employee").order_by("-period__period_start", "employee__last_name"))
    adj = {}
    for a in (PayrollAdjustment.objects.filter(period__in=periods, employee_id__in=ids)
              .exclude(status="CANCELLED").select_related("type")):
        adj.setdefault((a.period_id, a.employee_id), []).append(
            {"kind": a.kind, "type": a.type.label if a.type_id else None,
             "amount_som": _som(a.effective_amount if a.effective_amount is not None else a.amount),
             "reason": _cut(a.reason, 200) or None, "on": _iso(a.occurred_on), "status": a.status})
    rows = [{"month": r.period.period_start.strftime("%Y-%m"), "period_status": r.period.status,
             "employee": r.employee.full_name, "base_salary_som": _som(r.base_salary), "actual_som": _som(r.actual),
             "gross_som": _som(r.gross), "deductions_som": _som(r.total_deductions), "net_som": _som(r.net),
             "worked_days": r.worked_days, "adjustments": adj.get((r.period_id, r.employee_id), [])}
            for r in recs[:LIMIT * 2]]
    return {"periods": [{"month": p.period_start.strftime("%Y-%m"), "status": p.status, "pay_date": _iso(p.pay_date)}
                        for p in periods],
            "records": rows, "total_net_som": sum(r["net_som"] or 0 for r in rows), "currency": "UZS"}


# ------------------------------------------------------------------------------------------------- attendance
def attendance(acc: Access, date_from: str = "", date_to: str = "", who: str = "", kind: str = "") -> Dict[str, Any]:
    """Attendance day by day (on time, late, absent, on leave), with minutes, for a range (default: this month)."""
    from hrapp.apps.hr.attendance.models import AttendanceRecord
    from hrapp.runtime.clock import company_date
    start, end = _month("")
    try:
        start = date.fromisoformat(str(date_from)[:10]) if date_from else start
        end = date.fromisoformat(str(date_to)[:10]) if date_to else min(end, company_date())
    except ValueError:
        return {"error": "Dates as YYYY-MM-DD."}
    if (end - start).days > 92:
        end = start + timedelta(days=92)
    people = _find_profiles(acc, who) if who else acc.profiles()
    qs = (AttendanceRecord.objects.filter(work_date__range=(start, end), employee__in=people)
          .select_related("employee").order_by("work_date", "employee__last_name"))
    if kind:
        qs = qs.filter(kind__iexact=str(kind)[:20])
    summary: Dict[str, Dict[str, Any]] = {}
    days = []
    for r in qs[:2000]:
        s = summary.setdefault(r.employee.full_name, {"employee": r.employee.full_name, "ON_TIME": 0, "LATE": 0,
                                                      "ABSENT": 0, "ON_LEAVE": 0, "HOLIDAY": 0, "logged_hours": 0.0})
        s[r.kind] = s.get(r.kind, 0) + 1
        s["logged_hours"] = round(s["logged_hours"] + (r.logged_min or 0) / 60, 1)
        if len(days) < 120 and (who or r.kind in ("LATE", "ABSENT")):
            days.append({"date": _iso(r.work_date), "employee": r.employee.full_name, "kind": r.kind,
                         "logged_min": r.logged_min, "schedule_min": r.schedule_min, "status": r.status})
    return {"date_from": _iso(start), "date_to": _iso(end), "summary": list(summary.values())[:LIMIT * 2],
            "days": days, "days_note": "every day of that person" if who else "late and absent days only"}


# ------------------------------------------------------------------------------------------------- vacancies
def vacancies(acc: Access, status: str = "") -> Dict[str, Any]:
    from django.db.models import Count, Q

    from hrapp.apps.hr.recruitment.models import Job
    qs = Job.objects.all() if not status else Job.objects.filter(status__iexact=str(status)[:20])
    qs = qs.annotate(applied=Count("candidates", distinct=True),
                     hired=Count("candidates", filter=Q(candidates__stage__kind="HIRED"), distinct=True))
    return {"vacancies": [{"title": j.title, "status": j.status, "department": j.department or None,
                           "office": j.office or None, "quantity": j.quantity, "closing_date": _iso(j.closing_date),
                           "applied": j.applied, "hired": j.hired, "description": _cut(re.sub(r"<[^>]+>", " ", j.description), 400)}
                          for j in qs.order_by("status", "title")[:LIMIT]]}


# ------------------------------------------------------------------------------------------------- candidates
def _cand_qs():
    from hrapp.apps.hr.recruitment.models import Candidate
    return Candidate.objects.select_related("job", "stage", "card", "source")


def _cand_row(c) -> Dict[str, Any]:
    card = getattr(c, "card", None) if hasattr(c, "card") else None
    return {"ref": f"K-{c.id}", "candidate": f"{c.first_name} {c.last_name}".strip(),
            "pool": "reserve" if c.job_id is None else "inbound", "vacancy": c.job.title if c.job_id else None,
            "stage": c.stage.name if c.stage_id else None, "phone": c.phone or None, "email": c.email or None,
            "telegram_username": (card.telegram_username or None) if card else None,
            "source": (card.origin if card else None) or (c.source.name if c.source_id else None),
            "source_link": (card.external_url or None) if card else None,
            "headline": _cut(card.headline, 160) if card else None, "city": (card.city or None) if card else None,
            "score": float(card.score) if card and card.score is not None else None,
            "decision": (card.decision or None) if card else None, "applied_at": _iso(c.applied_at)}


def find_candidates(who: str):
    """Candidates whose name, phone, @username, reference (K-12) or card text matches every word of `who`."""
    from django.db.models import Q
    qs = _cand_qs()
    ref = re.match(r"^\s*[Kk]-?(\d{1,12})\s*$", str(who or ""))
    if ref:
        return qs.filter(id=int(ref.group(1)))
    for w in _words(str(who).lstrip("@")):
        w = w.lstrip("@")
        qs = qs.filter(Q(first_name__icontains=w) | Q(last_name__icontains=w) | Q(phone__icontains=w)
                       | Q(email__icontains=w) | Q(card__telegram_username__iexact=w))
    return qs


def candidates(acc: Access, query: str = "", pool: str = "", stage: str = "", vacancy: str = "",
               limit: Any = 15) -> Dict[str, Any]:
    qs = find_candidates(query) if query else _cand_qs()
    if pool == "reserve":
        qs = qs.filter(job__isnull=True)
    elif pool == "inbound":
        qs = qs.filter(job__isnull=False)
    if stage:
        qs = qs.filter(stage__name__icontains=str(stage)[:40])
    if vacancy:
        qs = qs.filter(job__title__icontains=str(vacancy)[:80])
    total = qs.count()
    rows = [_cand_row(c) for c in qs.order_by("-id")[:_limit(limit)]]
    return {"total": total, "shown": len(rows), "candidates": rows}


def _dialog(card) -> List[Dict[str, Any]]:
    """The recruiter's conversation with this person (the candidate bot or the company account: hr_bot_chat)."""
    from hrapp.apps.hr.recruitment.yollash import dialog
    from hrapp.apps.hr.recruitment.yollash_models import BotChat
    if card is None or not card.telegram_user_id:
        return []
    chat = BotChat.objects.filter(telegram_user_id=card.telegram_user_id).only("data").first()
    return [{"by": "candidate" if t.get("by") == "person" else "recruiter", "text": _cut(t.get("text"), 400),
             "at": t.get("at")} for t in dialog.of_chat(chat.data if chat else None)][-30:]


def candidate(acc: Access, who: str) -> Dict[str, Any]:
    """One candidate's whole card: contacts, source, stage, score, the resume text, the interview answers, the
    recruiter's dialog, the outreach messages and what happened when."""
    from hrapp.apps.hr.recruitment.yollash_models import InterviewSession, RecruitingEvent
    found = list(find_candidates(who)[:5]) if str(who or "").strip() else []
    if not found:
        return {"error": f"No candidate matches «{_cut(who, 60)}» (searched name, phone, @username, K-reference). "
                         "Try hr_search with words from their resume."}
    if len(found) > 1:
        return {"error": "Several candidates match: say which one", "matches": [_cand_row(c) for c in found]}
    c = found[0]
    card = getattr(c, "card", None) if hasattr(c, "card") else None
    out = _cand_row(c)
    out.update({"skills": _cut(card.skills, 500) if card else None,
                "resume": _cut("\n".join(x for x in ((card.summary if card else ""), c.cover_letter) if x)) or None,
                "language": card.language if card else None, "consent_at": _iso(card.consent_at) if card else None,
                "reject_reason": c.reject_reason or None,
                "onboarding": ({"status": card.onboarding_status or None, "note": card.onboarding_note or None}
                               if card else None)})
    session = InterviewSession.objects.filter(candidate=c).order_by("-started_at").first()
    out["interview"] = None if session is None else {
        "status": session.status, "started": _iso(session.started_at), "finished": _iso(session.finished_at),
        "answers": [{"question": _cut(a.question, 200), "answer": _cut(a.answer, 500), "points": a.points,
                     "max_points": a.max_points, "why": _cut(a.rationale, 200)} for a in session.answers.order_by("position")]}
    out["outreach"] = [{"status": m.status, "text": _cut(m.text, 500), "created": _iso(m.created_at),
                        "approved": _iso(m.approved_at), "sent": _iso(m.sent_at), "error": m.error or None}
                       for m in c.outreach.order_by("-created_at")[:10]]
    out["dialog"] = _dialog(card)
    from hrapp.apps.hr.recruitment.yollash import holat         # the card's one line of where they are (01.12)
    now = holat.overview(c)
    out["now"] = now["status"]
    out["other_cards_same_person"] = [f"K-{d['id']}" for d in now["duplicates"]]
    out["events"] = [{"what": e.kind, "at": _iso(e.at), "detail": _cut(e.detail, 120)}
                     for e in RecruitingEvent.objects.filter(candidate=c).order_by("-at", "-id")[:20]]
    return out


# ------------------------------------------------------------------------------------------------- search
def search(acc: Access, words: str, limit: Any = 10, sections: Iterable[str] = ("recruitment", "staff")) -> Dict[str, Any]:
    """One fast search over HR's data: candidates (name, contacts, headline, skills, city, resume text, cover letter),
    employees (name, job, department, contacts) and HR's uploaded materials. PostgreSQL full-text (simple config, every
    word, prefixes) OR ILIKE on each word, ranked; no outside service."""
    terms = _words(words)
    if not terms:
        return {"error": "Give a few words to look for (a skill, a role, a name, a city)."}
    n = _limit(limit, 10)
    out: Dict[str, Any] = {"words": terms}
    sections = set(sections)
    if "recruitment" in sections:
        fields = ("first_name", "last_name", "phone", "email", "cover_letter", "card__headline", "card__skills",
                  "card__city", "card__summary", "card__telegram_username", "job__title")
        from hrapp.apps.hr.recruitment.candidate_search import search as index_search
        found = index_search(" ".join(terms), limit=n, mentions=n)     # the whole index, every candidate (2026-11-27)
        ids = [r["id"] for r in found["rows"] + found["mentions"]][:n]
        by_id = {c.id: c for c in _cand_qs().filter(id__in=ids)}
        hits = [by_id[i] for i in ids if i in by_id]
        out["candidates_total"] = found["total"] + found["mentions_total"]
        if not hits:                                   # a phone, an e-mail, a part of a word: any word, by ILIKE
            scored = []
            for c in _cand_qs().filter(_any(terms, fields)).distinct()[:200]:
                text = " ".join(str(_get(c, f) or "") for f in fields).lower()
                scored.append((sum(t.lower() in text for t in terms), c.id, c))
            hits = [c for _, _, c in sorted(scored, key=lambda x: (-x[0], -x[1]))[:n]]
        out["candidates"] = [{**_cand_row(c), "matched_in": _matched(c, terms, fields)} for c in hits]
    if "staff" in sections:
        fields = ("first_name", "last_name", "employee__full_name", "work_email", "employee__phone", "job_title__name",
                  "department__name", "employee__position")
        staff = acc.profiles().select_related("employee", "department", "job_title", "office", "manager")
        out["employees"] = [_employee_row(p) for p in staff.filter(_any(terms, fields)).distinct()[:n]]
    try:
        from hrapp.apps.hr.materials.models import MaterialChunk
        chunks = MaterialChunk.objects.filter(_any(terms, ("body",))).select_related("material")[:5]
        out["materials"] = [{"title": getattr(ch.material, "title", ""), "text": _cut(ch.body, 300)} for ch in chunks]
    except Exception:  # noqa: BLE001 — no materials table: the rest still answers
        pass
    return out


def _any(terms: List[str], fields: Iterable[str]):
    from django.db.models import Q
    q = Q()
    for t in terms:
        for f in fields:
            q |= Q(**{f"{f}__icontains": t})
    return q


def _get(obj: Any, path: str) -> Any:
    for part in path.split("__"):
        obj = getattr(obj, part, None) if obj is not None else None
    return obj


def _matched(c: Any, terms: List[str], fields: Iterable[str]) -> List[str]:
    names = {"card__headline": "headline", "card__skills": "skills", "card__city": "city", "card__summary": "resume",
             "cover_letter": "resume", "job__title": "vacancy"}
    found = []
    for f in fields:
        text = str(_get(c, f) or "").lower()
        if text and any(t.lower() in text for t in terms):
            found.append(names.get(f, "name/contact"))
    return sorted(set(found))


# ------------------------------------------------------------------------------------------------- write to a candidate
def write_to_candidate(acc: Access, who: str, approved: bool, model: Any = None) -> Dict[str, Any]:
    """The recruiter writes to this candidate from the company's Telegram account (and takes them through the interview
    when they answer «yes»): a first message is drafted (outreach.draft) and approved at once when the asker may approve
    (or this runs on an approval a person gave) — and then marked «send now» (outreach.send_now): a person asked for it,
    so the quiet hours do not hold it; else it stays a draft and the caller asks for an approval."""
    from hrapp.apps.hr.recruitment.yollash import outreach
    found = list(find_candidates(who)[:5]) if str(who or "").strip() else []
    if not found:
        return {"error": f"No candidate matches «{_cut(who, 60)}». Find them first (hr_candidates / hr_search)."}
    if len(found) > 1:
        return {"error": "Several candidates match: say which one", "matches": [_cand_row(c) for c in found]}
    c = found[0]
    try:
        msg = outreach.draft(c, model, by_user=acc.user_id, auto_ok=False)
    except outreach.Refused as exc:
        reasons = {"no_contact": "this candidate has no Telegram contact the company account can write to (only "
                                 "candidates found on Telegram); their phone, if any, is in the card",
                   "blocked": "this person said no or cannot be written to again",
                   "waiting": "a message to this person is already waiting to be sent"}
        return {"error": reasons.get(exc.code, str(exc)), "candidate": f"K-{c.id}"}
    if approved or acc.may_decide():
        # a person said «write to them» (or approved that call): sent now, the night included (the owner, 27.11:
        # «если человек сказал пиши — он несмотря на время напишет»); the caps, the gap and a "no" still hold
        outreach.send_now([msg.id], acc.user_id, by="agent: approval" if approved else "agent")
        msg.refresh_from_db()
        return {"done": True, "candidate": f"K-{c.id}", "status": msg.status, "text": msg.text,
                "message": "Approved to send now: the company Telegram account sends it within minutes, at night too, "
                           "within its per-hour and per-day limits. When they answer «yes», the recruiter runs the "
                           "interview in that chat by itself."}
    return {"done": False, "draft_id": msg.id, "candidate": f"K-{c.id}", "status": msg.status, "text": msg.text}
