"""The hand-over of a hired candidate to onboarding (decisions/018 → How the lines meet).

On a person's Hire (cards.on_stage, inside its transaction):
1. `hire_record` — the hired candidate gets an HR record once, the same rows the Employees page makes
   (employees.services.create): the staff list row and the HR profile in ONBOARDING with the vacancy's title,
   department and office, today as the hire date, the phone the candidate gave, legacy id `cand-<id>`. Nothing else of
   the candidate is copied (no answers, scores or Telegram account: binding the staff bot stays the one-time
   `/start emp_…` link from the Staff page). HR completes the record on the Employees page.
2. The materials line's `onboarding.start_for_new_hire("cand-<id>", <the vacancy's title>)` assigns a lesson of that
   title's onboarding materials (else the general ones); the onboarding agent teaches it in the person's private chat
   with the staff bot once they are bound there.

Never raises: a hire is never undone by onboarding. Each step runs in a savepoint, so a failure leaves the hire and the
card as they are and says why (`status` FAILED or PENDING, `note` in Uzbek for HR). `use(start)` replaces step 2
(tests); a start that answers a link (a string, or a dict's `link`/`url`) keeps the old contract: only https is sent.
"""

from __future__ import annotations

import re
from typing import Any, Callable, Dict, Optional, Tuple

Start = Callable[[str, str], Any]
_start: Optional[Start] = None

NOTES = {   # what HR reads on the card after a hire (the materials line's reasons → a next step)
    "started": "{role} boʻyicha onboarding darsi tayinlandi (#{lesson}). Xodim staff botga ulanganida "
               "(Xodimlar sahifasidagi /start emp_… havolasi) onboarding agenti darsni boshlaydi.",
    "open_lesson": "Xodimda ochiq onboarding darsi bor{lesson}: yangisi tayinlanmadi.",
    "no_materials": "«{role}» uchun onboarding materiallari yoʻq: Materiallar sahifasiga yuklang, keyin Darslar "
                    "sahifasida dars tayinlang.",
    "no_role": "Vakansiyada lavozim nomi yoʻq: darsni Darslar sahifasida qoʻlda tayinlang.",
    "not_found": "Xodim yozuvi topilmadi: Xodimlar sahifasida yarating, keyin Darslar sahifasida dars tayinlang.",
    "inactive": "Xodim faol emas: onboarding boshlanmadi.",
    "record": "Xodim yozuvini yaratib boʻlmadi ({error}): Xodimlar sahifasida qoʻlda yarating.",
    "refused": "Onboarding boshlanmadi ({error}): Darslar sahifasida qoʻlda tayinlang.",
    "missing": "Onboarding moduli oʻrnatilmagan: darsni qoʻlda boshlang.",
}


def use(start: Optional[Start]) -> None:
    global _start
    _start = start


def _real() -> Optional[Start]:
    """The materials line's entry (hrapp/apps/hr/onboarding/__init__.py, docs/hr-materials.md)."""
    try:
        from hrapp.apps.hr.onboarding import start_for_new_hire
    except Exception:  # noqa: BLE001 — not installed
        return None
    return start_for_new_hire


def employee_ref(candidate_id: int) -> str:
    """The hired candidate's HR record: its `legacy_id`, which `start_for_new_hire` accepts as an employee reference."""
    return f"cand-{candidate_id}"


def phone_of(raw: Any) -> Optional[str]:
    """The staff list's form of a phone (+ and 7–15 digits; a local 9-digit number gets 998), else None."""
    digits = re.sub(r"\D", "", str(raw or ""))
    digits = "998" + digits if len(digits) == 9 else digits
    return f"+{digits}" if 7 <= len(digits) <= 15 else None


def same_phone(raw: Any) -> Any:
    """A person still on the staff list (not left) with this phone, if any."""
    from hrapp.apps.hr.core.models import EmployeeProfile, EmployeeStatus
    phone = phone_of(raw)
    if phone is None:
        return None
    return (EmployeeProfile.objects.filter(employee__phone=phone).exclude(status=EmployeeStatus.INACTIVE)
            .order_by("id").first())


def after_hire(caller: Any, candidate: Any) -> Any:
    """Every hire, whatever brought the candidate (03.12). One added by hand in the cabinet has no recruiting card, so
    `cards.on_stage` did nothing for them: here they get the same HR record and lesson (`start`). Then the person's
    onboarding and probation checklists start by themselves (documents/vazifalar.on_hired), once. Never raises."""
    from django.db import transaction
    from hrapp.apps.hr.core.models import EmployeeProfile
    from ..yollash_models import CandidateCard
    from hrapp.apps.hr.documents.vazifalar import on_hired
    if not CandidateCard.objects.filter(candidate_id=candidate.id).exists():
        start(candidate, candidate.job.title if candidate.job_id else "")       # savepoints of its own, never raises
    try:
        with transaction.atomic():                     # a savepoint: a failure here leaves the hire as it is
            profile = (EmployeeProfile.objects.filter(legacy_id=employee_ref(candidate.id)).first()
                       or same_phone(candidate.phone))
            if profile is not None:
                on_hired(profile, caller)
            return profile
    except Exception:  # noqa: BLE001 — a hire is never undone by its checklists
        return None


def hire_record(candidate: Any) -> Tuple[Any, bool]:
    """(the HR profile, made now) for a hired candidate: found by `cand-<id>`, else made like employees.create."""
    from hrapp.apps.hr.core.models import Department, EmployeeProfile, EmployeeStatus, EmploymentType
    from hrapp.apps.hr.employees import services as emp
    from hrapp.apps.hr.employees.models import EmployeeAddress, EmployeeCard, JobTimelineEvent, PersonalInfo
    from hrapp.apps.staff.models import Employee

    ref = employee_ref(candidate.id)
    found = EmployeeProfile.objects.filter(legacy_id=ref).first()
    if found is not None:
        return found, False
    same = same_phone(candidate.phone)
    if same is not None:                       # already on the staff list by this phone: no second record (03.12)
        return same, False
    job = candidate.job
    department = (job.department_ref if job is not None and job.department_ref_id else
                  Department.objects.filter(name=job.department).first() if job is not None and job.department else None)
    office = job.office_ref if job is not None and job.office_ref_id else None
    title = emp.job_title_named(" ".join((job.title if job is not None else "").split())[:120], department)
    first = " ".join(str(candidate.first_name or "").split())[:80] or "Nomzod"
    last = " ".join(str(candidate.last_name or "").split())[:80]
    name = f"{first} {last}".strip()
    hired = emp.today()
    phone = phone_of(candidate.phone)                 # a local number as the candidate bot reads it; the staff list's rule
    registry = Employee.objects.create(full_name=name, position=(title.name if title else "")[:100],
                                       department=department.key if department else None,
                                       phone=phone, start_date=hired, status="active")
    profile = EmployeeProfile.objects.create(employee=registry, first_name=first, last_name=last,
                                             handle=emp.handle_of(name), job_title=title, department=department,
                                             office=office, employment_type=EmploymentType.FULLTIME,
                                             status=EmployeeStatus.ONBOARDING, hired_at=hired, legacy_id=ref)
    EmployeeCard.objects.create(profile=profile, employee_no=emp.next_employee_no(),
                                avatar_tint=candidate.avatar_tint or emp.TINTS[0])
    PersonalInfo.objects.create(profile=profile, phone=phone or str(candidate.phone or "")[:40], legal_name=name)
    EmployeeAddress.objects.create(profile=profile)
    JobTimelineEvent.objects.create(profile=profile, effective_date=hired, job_title=title.name if title else "",
                                    employment_type=EmploymentType.FULLTIME)
    return profile, True


def _outcome(out: Any, role: str) -> Dict[str, str]:
    """The start's answer as {status, link, note}: the materials line's {"ok", "lesson", "reason", …}, or a link."""
    if isinstance(out, dict) and "ok" in out:
        role = str(out.get("role") or role or "")
        if out.get("ok"):
            return {"status": "STARTED", "link": "",
                    "note": NOTES["started"].format(role=role or "Lavozim", lesson=out.get("lesson") or "?")}
        reason = str(out.get("reason") or "")
        if reason == "open_lesson":
            lesson = f" (#{out['lesson']})" if out.get("lesson") else ""
            return {"status": "STARTED", "link": "", "note": NOTES["open_lesson"].format(lesson=lesson)}
        status = "PENDING" if reason in ("no_materials", "no_role", "not_found") else "FAILED"
        note = (NOTES[reason].format(role=role) if reason in ("no_materials", "no_role", "not_found", "inactive")
                else NOTES["refused"].format(error=reason or "?"))
        return {"status": status, "link": "", "note": note}
    link = out if isinstance(out, str) else (out.get("link") or out.get("url") or "") if isinstance(out, dict) else ""
    link = str(link or "").strip()
    if link and not link.startswith("https://"):
        return {"status": "STARTED", "link": "", "note": "onboarding answered without an https link"}
    return {"status": "STARTED", "link": link[:500], "note": ""}


def start(candidate: Any, job_title: str) -> Dict[str, str]:
    """{status: STARTED | PENDING | FAILED, link, note}. `candidate` is the hired Candidate (or its id, then no HR
    record is made: the start alone). Never raises."""
    from django.db import IntegrityError, transaction

    candidate_id = getattr(candidate, "id", candidate)
    if not isinstance(candidate, (int, str)):
        for attempt in range(3):              # two hires at once may take the same employee number: take the next
            try:
                with transaction.atomic():
                    hire_record(candidate)
                break
            except IntegrityError as exc:
                if attempt == 2:
                    return {"status": "FAILED", "link": "", "note": NOTES["record"].format(error=type(exc).__name__)}
            except Exception as exc:  # noqa: BLE001 — the hire stands; HR makes the record by hand
                return {"status": "FAILED", "link": "", "note": NOTES["record"].format(error=type(exc).__name__)}
    fn = _start or _real()
    if fn is None:
        return {"status": "PENDING", "link": "", "note": NOTES["missing"]}
    try:
        with transaction.atomic():
            out = fn(employee_ref(candidate_id), job_title)
    except Exception as exc:  # noqa: BLE001
        return {"status": "FAILED", "link": "", "note": NOTES["refused"].format(error=type(exc).__name__)}
    return _outcome(out, job_title)


def onboarding_front(data: Dict[str, Any]) -> str:
    """The bot that teaches the lessons, where employees write (groups.employees_front): the hr-materials package's
    `front` when the company has it, else the onboarding bot when there is one, else the main bot."""
    from hrapp.groups import employees_front
    return employees_front(data)


def invite_link(candidate: Any, company_dir: Any = None, *, front: str = "",
                telegram: Optional[Callable[..., Any]] = None, tokens: Optional[Dict[str, str]] = None) -> Optional[str]:
    """The hired person's one-time `/start emp_…` link to the onboarding bot: the Staff page's own invite
    (EmployeeManager.invite: only the token's hash is kept, INVITE_DAYS days, a newer link replaces an older one) for the
    staff list row `hire_record` made, on the bot of `front` (onboarding_front). None — and HR sends the Staff page's
    link by hand — when there is no such row, it is bound already or has left, or the bot cannot be reached. Never a
    link made up: Telegram's getMe gives the bot's name."""
    import os
    import secrets as _tokens
    from datetime import timedelta
    from pathlib import Path

    from django.utils import timezone

    from hrapp.apps.hr.core.models import EmployeeProfile
    from hrapp.apps.pages.services.staff import INVITE_DAYS
    from hrapp.apps.staff.models import Employee
    from hrapp.groups import token_env

    profile = (EmployeeProfile.objects.filter(legacy_id=employee_ref(getattr(candidate, "id", candidate)))
               .select_related("employee").first())
    row = profile.employee if profile is not None else None
    if row is None or row.status != "active" or row.telegram_id is not None:
        return None
    data: Dict[str, Any] = {}
    if company_dir:
        from hrapp import companyfile
        try:
            data = companyfile.read(Path(company_dir) / "company.yaml")[1] or {}
        except Exception:  # noqa: BLE001 — no company file: the main bot
            data = {}
    front = front or onboarding_front(data)
    var = (token_env(data, front) if data.get("fronts") or front == "main"
           else f"{front.upper().replace('-', '_')}_BOT_TOKEN")           # resolver's default name for a front's token
    if not var:
        return None
    if tokens is None:
        tokens = dict(os.environ)
        if company_dir:
            from hrapp.envfile import read_env
            tokens = {**read_env(Path(company_dir) / ".env"), **{k: v for k, v in tokens.items() if v}}
    token = str(tokens.get(var) or "")
    if not token:
        return None
    if telegram is None:
        from hrapp.runtime.telegram import tg_call as telegram
    me = telegram(token, "getMe") or {}
    username = str(me.get("username") or "") if isinstance(me, dict) else ""
    if not re.fullmatch(r"[A-Za-z0-9_]{4,64}", username):
        return None
    code = _tokens.token_urlsafe(24)
    if Employee.objects.invite(row.id, code, timezone.now() + timedelta(days=INVITE_DAYS)) is None:
        return None
    return f"https://t.me/{username}?start=emp_{code}"
