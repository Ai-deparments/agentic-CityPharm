"""Onboarding lessons: assigning them (the web, the recruiting line), moving them through their states (the runtime's
minute tick, marketplace/packages/hr-materials), and what the web shows (per person, per department).

Who sees what: a lesson, its answers and its score are a person's results — only HR roles see them, within their scope
(`HrCaller.visible()`: ALL everyone, TEAM their team; an employee's role has no `hr.checklists.view` and sees none, not
even their own here; they hear their own result from the bot in their private chat). Agents never read a score of a
named person: the HBB report and the agent tools are counts (report.py). The onboarding agent knows only the lesson of
the person it is talking to, and only while it is open (docs/decisions/018-hr-agents-v2.md).

Every moment is timezone-aware (`now()` reads the company's clock, so a test that moves that clock moves the lessons).
"""

from __future__ import annotations

import secrets
from datetime import datetime, timedelta
from typing import Any, Dict, Iterable, List, Optional, Sequence

from django.db import IntegrityError, transaction
from django.db.models import Q

from hrapp.apps.hr.access import HrCaller, HrError
from hrapp.apps.hr.core.models import Department, EmployeeProfile, EmployeeStatus, JobTitle
from hrapp.apps.hr.materials.models import AgentMaterial, MaterialAgent, MaterialStatus
from hrapp.apps.hr.materials.services import alias, manager, role_key
from hrapp.runtime import clock

from . import quiz
from .models import (DURATION_MAX, DURATION_MIN, OPEN, Lesson, LessonMaterial, LessonQuestion, LessonStatus,
                     QuestionKind, Verdict)

DEFAULT_DURATION = 180            # minutes (3 hours), when nobody says
DEFAULT_PASS = 70                 # a score below it is weak
TEST_HOURS = 24                   # a test not finished by then is scored as it stands (unanswered = 0)
QUESTIONS, SITUATIONS = 3, 2      # a test: knowledge questions + workplace situations
MAX_TEST_TRIES = 3                # the model's test refused this many times: the lesson ends without a score
LESSON_KINDS = ("lesson", "skills", "requirements")      # what a lesson is made of (scripts are the agent's own)
TITLE_MAX = 200


def now() -> datetime:
    """Now, timezone-aware, on the company's clock."""
    local = clock.company_now()
    zone = clock.company_tz()
    return local.replace(tzinfo=zone) if zone else local.astimezone()


def _duration(value: Any) -> int:
    try:
        minutes = int(value if value not in (None, "") else DEFAULT_DURATION)
    except (TypeError, ValueError):
        raise HrError("durationMinutes: a whole number of minutes", "validation", 400, {"durationMinutes": "number"})
    if not DURATION_MIN <= minutes <= DURATION_MAX:
        raise HrError(f"durationMinutes: {DURATION_MIN}–{DURATION_MAX}", "validation", 400, {"durationMinutes": "range"})
    return minutes


# ------------------------------------------------------------------ which employee, which materials
def find_employee(ref: Any, db: Optional[str] = None) -> EmployeeProfile:
    """An HR employee by reference, wherever they came from (the Employees page, an import, the recruiting line): an
    EmployeeProfile, its id (int or digits), the staff list's row (`staff.Employee`) or "staff:<its id>", or its
    legacy id ("cand-<id>" for someone hired through the recruiter). HrError not_found otherwise."""
    from hrapp.apps.staff.models import Employee
    if isinstance(ref, EmployeeProfile):
        return ref
    qs = manager(EmployeeProfile, db).select_related("employee", "department", "job_title")
    if isinstance(ref, Employee):
        ref = f"staff:{ref.pk}"
    text = str(ref if ref is not None else "").strip()
    found = None
    if text.isdigit():
        found = qs.filter(id=int(text)).first()
    elif text.startswith("staff:") and text[6:].isdigit():
        found = qs.filter(employee_id=int(text[6:])).first()
    elif text:
        found = qs.filter(legacy_id=text).first()
    if found is None:
        raise HrError("no such employee", "not_found", 404)
    return found


def role_materials(role: Any, general: bool = True, db: Optional[str] = None) -> List[AgentMaterial]:
    """The onboarding agent's ready materials for a role (lesson, skills, requirements), and — with `general` — its
    lessons for every role (no role set)."""
    key = role_key(role)
    match = Q(role_key=key) if key else Q(pk__in=[])
    if general:
        match |= Q(role_key="", kind="lesson")
    return list(manager(AgentMaterial, db).filter(match, active=True, status=MaterialStatus.READY,
                                                  agent=MaterialAgent.ONBOARDING, kind__in=LESSON_KINDS)
                .order_by("-role_key", "id"))


def chosen_materials(ids: Iterable[Any], db: Optional[str] = None) -> List[AgentMaterial]:
    try:
        wanted = {int(i) for i in ids}
    except (TypeError, ValueError):
        raise HrError("materialIds: numbers", "validation", 400, {"materialIds": "number"})
    found = list(manager(AgentMaterial, db).filter(id__in=wanted, active=True, status=MaterialStatus.READY,
                                                   agent=MaterialAgent.ONBOARDING, kind__in=LESSON_KINDS).order_by("id"))
    if len(found) != len(wanted):
        raise HrError("a lesson is made of the onboarding agent's ready lesson materials", "validation", 400,
                      {"materialIds": "not_lesson_material"})
    return found


# ------------------------------------------------------------------ assigning
def assign(employees: Sequence[EmployeeProfile], *, role: Any = "", material_ids: Optional[Iterable[Any]] = None,
           duration_minutes: Any = None, title: Any = "", department: Optional[Department] = None,
           assigned_by: Optional[int] = None, previous: Optional[Lesson] = None, pass_score: int = DEFAULT_PASS,
           db: Optional[str] = None) -> Dict[str, Any]:
    """One lesson for each of `employees` made of the role's materials (or the chosen ones). Someone with an open lesson,
    or who no longer works here, is skipped with the reason. {"created": [ids], "skipped": [{employee, reason}]}."""
    minutes = _duration(duration_minutes)
    role_text = " ".join(str(role or "").split())[:80]
    materials = chosen_materials(material_ids, db) if material_ids else role_materials(role_text, db=db)
    if not materials:
        raise HrError("there are no lesson materials for this role yet", "validation", 400, {"role": "no_materials"})
    name = " ".join(str(title or "").split())[:TITLE_MAX] or role_text or materials[0].title
    batch = secrets.token_hex(6) if (department is not None or len(employees) > 1) else ""
    created: List[int] = []
    skipped: List[Dict[str, Any]] = []
    for emp in employees:
        if emp.status == EmployeeStatus.INACTIVE or getattr(emp.employee, "status", "active") != "active":
            skipped.append({"employee": emp.id, "reason": "inactive"})
            continue
        try:
            with transaction.atomic(using=alias(db)):
                if manager(Lesson, db).filter(employee=emp, status__in=OPEN).exists():
                    skipped.append({"employee": emp.id, "reason": "open_lesson"})
                    continue
                lesson = manager(Lesson, db).create(
                    employee=emp, title=name, role=role_text if not material_ids else "", batch=batch,
                    department=department, duration_minutes=minutes, pass_score=pass_score,
                    attempt=(previous.attempt + 1) if previous else 1, previous=previous, assigned_by_id=assigned_by)
                manager(LessonMaterial, db).bulk_create([LessonMaterial(lesson=lesson, material=m) for m in materials])
                created.append(lesson.id)
        except IntegrityError:                     # another open lesson made at the same moment
            skipped.append({"employee": emp.id, "reason": "open_lesson"})
    return {"created": created, "skipped": skipped, "materials": len(materials), "durationMinutes": minutes}


def start_for_new_hire(employee_ref: Any, job_title: Any = None, *, duration_minutes: Any = None,
                       assigned_by: Optional[int] = None, db: Optional[str] = None) -> Dict[str, Any]:
    """A lesson of `job_title`'s materials (else the person's own title) for one employee, delivered by the onboarding
    agent as soon as they can be reached: the recruiting line's call when a candidate is hired ("cand-<id>"), and the
    same for anyone on the staff list (`find_employee`: an HR id, "staff:<id>", a legacy id) — docs/hr-materials.md. Never raises for an expected
    case; returns {"ok": True, "lesson", "status", "role", "materials", "durationMinutes"} or
    {"ok": False, "reason": not_found | no_role | no_materials | open_lesson | inactive, ...}."""
    try:
        emp = find_employee(employee_ref, db)
    except HrError:
        return {"ok": False, "reason": "not_found"}
    role = ""
    if isinstance(job_title, JobTitle):
        role = job_title.name
    elif isinstance(job_title, int) or (isinstance(job_title, str) and job_title.strip().isdigit()):
        found = manager(JobTitle, db).filter(id=int(job_title)).first()
        role = found.name if found else ""
    elif job_title:
        role = str(job_title)
    else:
        role = (emp.job_title.name if emp.job_title_id else "") or str(getattr(emp.employee, "position", "") or "")
    role = " ".join(role.split())[:80]
    if not role:
        return {"ok": False, "reason": "no_role"}
    if not role_materials(role, general=False, db=db) and not role_materials(role, db=db):
        return {"ok": False, "reason": "no_materials", "role": role}
    try:
        out = assign([emp], role=role, duration_minutes=duration_minutes, assigned_by=assigned_by, db=db)
    except HrError as exc:
        return {"ok": False, "reason": "no_materials" if exc.fields.get("role") else "invalid", "role": role,
                "error": str(exc)}
    if not out["created"]:
        reason = out["skipped"][0]["reason"] if out["skipped"] else "invalid"
        lesson = manager(Lesson, db).filter(employee=emp, status__in=OPEN).values_list("id", flat=True).first()
        return {"ok": False, "reason": reason, **({"lesson": lesson} if lesson else {})}
    return {"ok": True, "lesson": out["created"][0], "status": LessonStatus.WAITING.value, "role": role,
            "materials": out["materials"], "durationMinutes": out["durationMinutes"]}


def reassign(lesson: Lesson, duration_minutes: Any = None, assigned_by: Optional[int] = None,
             db: Optional[str] = None) -> Dict[str, Any]:
    """The same lesson again (its materials that are still there), as the next attempt."""
    if lesson.status in OPEN:
        raise HrError("this lesson is still open", "state", 409)
    ids = list(manager(LessonMaterial, db).filter(lesson=lesson, material__active=True, material__status=MaterialStatus.READY)
               .values_list("material_id", flat=True))
    if not ids:
        raise HrError("the lesson's materials were removed", "validation", 400, {"materialIds": "gone"})
    out = assign([lesson.employee], material_ids=ids, duration_minutes=duration_minutes or lesson.duration_minutes,
                 title=lesson.title, assigned_by=assigned_by, previous=lesson, pass_score=lesson.pass_score, db=db)
    if out["created"] and lesson.role:
        manager(Lesson, db).filter(id=out["created"][0]).update(role=lesson.role)
    return out


def cancel(lesson: Lesson, db: Optional[str] = None) -> Lesson:
    """HR stops an open lesson: the agent stops teaching it at once, no test, no score."""
    with transaction.atomic(using=alias(db)):
        locked = manager(Lesson, db).select_for_update().get(id=lesson.id)
        if locked.status not in OPEN:
            raise HrError("this lesson is already over", "state", 409)
        locked.status, locked.finished_at = LessonStatus.CANCELLED, now()
        locked.save(update_fields=["status", "finished_at", "updated_at"])
    return locked


# ------------------------------------------------------------------ the runtime's side (the package's minute tick)
def open_lesson(staff_employee_id: Any, db: Optional[str] = None) -> Optional[Lesson]:
    """The open lesson of the person behind a Telegram account (staff.Employee id), or None."""
    if staff_employee_id in (None, ""):
        return None
    return (manager(Lesson, db).select_related("employee").filter(employee__employee_id=staff_employee_id, status__in=OPEN)
            .order_by("-id").first())


def teaching(lesson: Optional[Lesson], at: Optional[datetime] = None) -> bool:
    """Whether the lesson's material may be given to its trainee right now: active and its time not up. The minute
    tick takes it away; this check holds even between two ticks."""
    return bool(lesson and lesson.status == LessonStatus.ACTIVE and lesson.ends_at and (at or now()) < lesson.ends_at)


def material_ids(lesson: Lesson, db: Optional[str] = None) -> frozenset:
    return frozenset(manager(LessonMaterial, db).filter(lesson=lesson).values_list("material_id", flat=True))


def waiting(db: Optional[str] = None) -> List[Lesson]:
    return list(manager(Lesson, db).select_related("employee", "employee__employee").filter(status=LessonStatus.WAITING)
                .order_by("id")[:200])


def hold(lesson: Lesson, reason: str, db: Optional[str] = None) -> bool:
    """A waiting lesson that cannot be delivered yet, with why (the web shows it). True when the reason changed."""
    if lesson.waiting_reason == reason:
        return False
    manager(Lesson, db).filter(id=lesson.id, status=LessonStatus.WAITING).update(waiting_reason=reason)
    lesson.waiting_reason = reason
    return True


def deliver(lesson: Lesson, at: datetime, language: str, db: Optional[str] = None) -> Optional[Lesson]:
    """waiting → active: the clock starts now. None when it was no longer waiting (cancelled meanwhile)."""
    with transaction.atomic(using=alias(db)):
        locked = manager(Lesson, db).select_for_update().filter(id=lesson.id, status=LessonStatus.WAITING).first()
        if locked is None:
            return None
        locked.status, locked.started_at = LessonStatus.ACTIVE, at
        locked.ends_at = at + timedelta(minutes=locked.duration_minutes)
        locked.waiting_reason, locked.language = "", language if language in quiz.LANGUAGE else "uz"
        locked.save(update_fields=["status", "started_at", "ends_at", "waiting_reason", "language", "updated_at"])
    return locked


def undeliver(lesson: Lesson, reason: str, db: Optional[str] = None) -> None:
    """active → waiting again: the first message did not reach the person (they never opened the bot), so the clock
    has not started for them."""
    (manager(Lesson, db).filter(id=lesson.id, status=LessonStatus.ACTIVE)
     .update(status=LessonStatus.WAITING, started_at=None, ends_at=None, waiting_reason=reason))


def due_for_test(at: datetime, db: Optional[str] = None) -> List[Lesson]:
    return list(manager(Lesson, db).select_related("employee", "employee__employee")
                .filter(status=LessonStatus.ACTIVE, ends_at__lte=at).order_by("ends_at", "id")[:200])


def revoke(lesson: Lesson, at: datetime, test_hours: int = TEST_HOURS, db: Optional[str] = None) -> Optional[Lesson]:
    """active → testing: from this moment the agent gets none of the lesson's material for this person."""
    with transaction.atomic(using=alias(db)):
        locked = manager(Lesson, db).select_for_update().filter(id=lesson.id, status=LessonStatus.ACTIVE).first()
        if locked is None:
            return None
        locked.status, locked.test_started_at = LessonStatus.TESTING, at
        locked.test_ends_at = at + timedelta(hours=max(1, int(test_hours)))
        locked.save(update_fields=["status", "test_started_at", "test_ends_at", "updated_at"])
    return locked


def without_test(db: Optional[str] = None) -> List[Lesson]:
    """Testing lessons whose questions are not made yet."""
    return list(manager(Lesson, db).select_related("employee", "employee__employee")
                .filter(status=LessonStatus.TESTING, questions__isnull=True).distinct().order_by("id")[:50])


def test_passages(lesson: Lesson, limit: int = 8, db: Optional[str] = None) -> List[Dict[str, Any]]:
    """The passages a test is made from: spread over the lesson's materials (round robin), at most `limit`."""
    from hrapp.apps.hr.materials.models import MaterialChunk
    by_material: Dict[int, List[Any]] = {}
    for chunk in manager(MaterialChunk, db).filter(material_id__in=material_ids(lesson, db), material__active=True,
                                                   material__status=MaterialStatus.READY).order_by("material_id", "seq"):
        by_material.setdefault(chunk.material_id, []).append(chunk)
    out: List[Dict[str, Any]] = []
    queues = [list(v) for v in by_material.values()]
    while queues and len(out) < limit:
        for q in list(queues):
            if q:
                c = q.pop(0)
                if len(c.body.strip()) >= 40:            # a heading alone makes no question
                    out.append({"material": c.material_id, "seq": c.seq, "text": c.body})
            if not q:
                queues.remove(q)
            if len(out) >= limit:
                break
    return out


def set_questions(lesson: Lesson, items: Sequence[Dict[str, Any]], db: Optional[str] = None) -> List[LessonQuestion]:
    with transaction.atomic(using=alias(db)):
        locked = manager(Lesson, db).select_for_update().filter(id=lesson.id, status=LessonStatus.TESTING).first()
        if locked is None or manager(LessonQuestion, db).filter(lesson=locked).exists():
            return []
        return manager(LessonQuestion, db).bulk_create([
            LessonQuestion(lesson=locked, seq=i + 1, kind=item["kind"] if item["kind"] in QuestionKind.values else "question",
                           text=item["text"], reference=item["reference"]) for i, item in enumerate(items)])


def test_not_made(lesson: Lesson, at: datetime, db: Optional[str] = None) -> Lesson:
    """The model's test could not be used: tried again on the next tick; after MAX_TEST_TRIES the lesson ends without a
    score (problem `test.not_made`) and HR sees it to give it again."""
    with transaction.atomic(using=alias(db)):
        locked = manager(Lesson, db).select_for_update().get(id=lesson.id)
        locked.test_tries += 1
        fields = ["test_tries", "updated_at"]
        if locked.test_tries >= MAX_TEST_TRIES and locked.status == LessonStatus.TESTING:
            locked.status, locked.finished_at, locked.problem = LessonStatus.DONE, at, "test.not_made"
            fields += ["status", "finished_at", "problem"]
        locked.save(update_fields=fields)
    return locked


def questions(lesson: Lesson, db: Optional[str] = None) -> List[LessonQuestion]:
    return list(manager(LessonQuestion, db).filter(lesson=lesson).order_by("seq"))


def current_question(lesson: Lesson, db: Optional[str] = None) -> Optional[LessonQuestion]:
    return manager(LessonQuestion, db).filter(lesson=lesson, verdict="").order_by("seq").first()


def record_answer(question: LessonQuestion, answer: str, verdict: str, feedback: str, at: datetime,
                  db: Optional[str] = None, message_id: Optional[int] = None) -> Optional[LessonQuestion]:
    """One answer kept with its verdict; its points are the code's (quiz.POINTS); `message_id`: the person's message
    that carried it. None when the question was answered meanwhile, or its lesson is no longer being tested."""
    verdict = verdict if verdict in Verdict.values else Verdict.UNGRADED
    with transaction.atomic(using=alias(db)):
        locked = (manager(LessonQuestion, db).select_for_update()
                  .filter(id=question.id, verdict="", lesson__status=LessonStatus.TESTING).first())
        if locked is None:
            return None
        locked.answer = str(answer or "")[:quiz.ANSWER_MAX]
        locked.verdict, locked.points = verdict, quiz.points_of(verdict)
        locked.feedback, locked.answered_at = str(feedback or "")[:quiz.FEEDBACK_MAX], at
        locked.answer_message_id = message_id
        locked.save(update_fields=["answer", "verdict", "points", "feedback", "answered_at", "answer_message_id"])
    return locked


def finish(lesson: Lesson, at: datetime, db: Optional[str] = None) -> Optional[Lesson]:
    """testing → done: the score from the points (unanswered = 0), passed = score ≥ the lesson's pass score."""
    with transaction.atomic(using=alias(db)):
        locked = manager(Lesson, db).select_for_update().filter(id=lesson.id, status=LessonStatus.TESTING).first()
        if locked is None:
            return None
        rows = list(manager(LessonQuestion, db).filter(lesson=locked).values_list("points", flat=True))
        if rows:
            locked.score = quiz.score(rows, len(rows))
            locked.passed = locked.score >= locked.pass_score
        else:                                     # its time ran out before a test could be made: no score, HR sees why
            locked.problem = "test.not_made"
        locked.status, locked.finished_at = LessonStatus.DONE, at
        locked.save(update_fields=["score", "passed", "status", "finished_at", "problem", "updated_at"])
    return locked


def tests_over(at: datetime, db: Optional[str] = None) -> List[Lesson]:
    return list(manager(Lesson, db).select_related("employee", "employee__employee")
                .filter(status=LessonStatus.TESTING, test_ends_at__lte=at).order_by("id")[:200])


def last_answered(lesson: Lesson, db: Optional[str] = None) -> Optional[LessonQuestion]:
    """The question answered last (the highest number with a verdict), or None."""
    return manager(LessonQuestion, db).filter(lesson=lesson).exclude(verdict="").order_by("-seq").first()


def answered_by(staff_employee_id: Any, message_id: Optional[int], db: Optional[str] = None) -> Optional[LessonQuestion]:
    """The question of this person's lesson whose answer that message carried, or None."""
    if staff_employee_id in (None, "") or message_id is None:
        return None
    return (manager(LessonQuestion, db).select_related("lesson")
            .filter(answer_message_id=message_id, lesson__employee__employee_id=staff_employee_id).first())


# ------------------------------------------------------------------ the bot's message that did not go
def mark_unsent(lesson: Lesson, at: datetime, db: Optional[str] = None) -> None:
    """The bot's message of this test did not reach the person: the minute tick sends what they should see again
    (`unsent`). The first moment it failed is kept."""
    manager(Lesson, db).filter(id=lesson.id, unsent_at__isnull=True).update(unsent_at=at)


def mark_sent(lesson: Lesson, db: Optional[str] = None) -> None:
    manager(Lesson, db).filter(id=lesson.id).update(unsent_at=None)


def unsent(db: Optional[str] = None) -> List[Lesson]:
    """Lessons whose bot message has not reached the person (testing or done), oldest first."""
    return list(manager(Lesson, db).select_related("employee", "employee__employee")
                .filter(unsent_at__isnull=False).order_by("unsent_at", "id")[:100])


# ------------------------------------------------------------------ what the web shows (HR roles only)
def _iso(moment: Optional[datetime]) -> Optional[str]:
    return moment.isoformat() if moment else None


def row(lesson: Lesson, counts: Optional[Dict[str, int]] = None) -> Dict[str, Any]:
    emp = lesson.employee
    return {"id": lesson.id, "title": lesson.title, "role": lesson.role, "batch": lesson.batch,
            "employee": {"id": emp.id, "name": emp.full_name, "departmentId": emp.department_id,
                         "department": emp.department.name if emp.department_id else None,
                         "jobTitle": emp.job_title.name if emp.job_title_id else None,
                         "telegram": bool(getattr(emp.employee, "telegram_id", None))},
            "status": lesson.status, "waitingReason": lesson.waiting_reason, "durationMinutes": lesson.duration_minutes,
            "assignedAt": _iso(lesson.assigned_at), "startedAt": _iso(lesson.started_at), "endsAt": _iso(lesson.ends_at),
            "testEndsAt": _iso(lesson.test_ends_at), "finishedAt": _iso(lesson.finished_at),
            "score": lesson.score, "passed": lesson.passed, "weak": lesson.weak, "passScore": lesson.pass_score,
            "attempt": lesson.attempt, "problem": lesson.problem, "unsent": lesson.unsent_at is not None,
            "questions": (counts or {}).get("questions", 0), "answered": (counts or {}).get("answered", 0)}


def _visible_lessons(caller: HrCaller):
    return (Lesson.objects.select_related("employee", "employee__department", "employee__job_title", "employee__employee")
            .filter(employee__in=caller.visible()))


def _counts(ids: Sequence[int]) -> Dict[int, Dict[str, int]]:
    out: Dict[int, Dict[str, int]] = {}
    for lesson_id, verdict in LessonQuestion.objects.filter(lesson_id__in=ids).values_list("lesson_id", "verdict"):
        c = out.setdefault(lesson_id, {"questions": 0, "answered": 0})
        c["questions"] += 1
        c["answered"] += 1 if verdict else 0
    return out


def lessons(caller: HrCaller, params: Any) -> List[Dict[str, Any]]:
    qs = _visible_lessons(caller)
    status = str(params.get("status") or "")
    if status == "weak":
        qs = qs.filter(status=LessonStatus.DONE, passed=False)
    elif status:
        if status not in LessonStatus.values:
            raise HrError("unknown status", "validation", 400, {"status": "choice"})
        qs = qs.filter(status=status)
    dept = str(params.get("department") or "")
    if dept.isdigit():
        qs = qs.filter(employee__department_id=int(dept))
    if str(params.get("latest") or "") in ("1", "true"):
        latest = {}
        for lesson_id, emp_id in qs.order_by("employee_id", "-id").values_list("id", "employee_id"):
            latest.setdefault(emp_id, lesson_id)
        qs = qs.filter(id__in=latest.values())
    items = list(qs.order_by("-assigned_at", "-id")[:500])
    counts = _counts([x.id for x in items])
    return [row(x, counts.get(x.id)) for x in items]


def summary(caller: HrCaller) -> Dict[str, Any]:
    """Per department: each person counted once, by their latest lesson; the average of the scored ones."""
    latest: Dict[int, Lesson] = {}
    for lesson in _visible_lessons(caller).order_by("employee_id", "-id"):
        latest.setdefault(lesson.employee_id, lesson)
    groups: Dict[Any, Dict[str, Any]] = {}
    for lesson in latest.values():
        emp = lesson.employee
        key = emp.department_id or 0
        g = groups.setdefault(key, {"departmentId": emp.department_id, "department": emp.department.name if emp.department_id else None,
                                    "people": 0, "waiting": 0, "active": 0, "testing": 0, "passed": 0, "weak": 0,
                                    "cancelled": 0, "noScore": 0, "_scores": []})
        g["people"] += 1
        if lesson.status == LessonStatus.DONE:
            if lesson.score is None:
                g["noScore"] += 1
            else:
                g["_scores"].append(lesson.score)
                g["passed" if lesson.passed else "weak"] += 1
        else:
            g[lesson.status] += 1
    out = []
    for g in sorted(groups.values(), key=lambda x: (x["department"] or "~")):
        scores = g.pop("_scores")
        g["avgScore"] = round(sum(scores) / len(scores)) if scores else None
        out.append(g)
    return {"departments": out}


def visible_lesson(caller: HrCaller, lesson_id: int) -> Lesson:
    lesson = _visible_lessons(caller).filter(id=lesson_id).first()
    if lesson is None:
        raise HrError("not found", "not_found", 404)
    return lesson


def studying(employee: Optional[EmployeeProfile], db: Optional[str] = None) -> frozenset:
    """The materials of this person's own open lesson (waiting, being taught or in its test): while it is open, its
    answer key — those materials' passages — is closed to them everywhere on the web. Empty for an account that is
    nobody on the staff list."""
    if employee is None:
        return frozenset()
    return frozenset(manager(LessonMaterial, db).filter(lesson__employee=employee, lesson__status__in=OPEN)
                     .values_list("material_id", flat=True))


def references_shown(caller: HrCaller, lesson: Lesson, reads_materials: bool, db: Optional[str] = None) -> bool:
    """Whether this caller may read a lesson's answer key (each question's reference passage): only once the lesson is
    over, never the person who takes it, only someone who may read the materials themselves (`hr.settings.view`) —
    the key is the material — and never while the caller's own lesson on any of the same materials is open: a
    department's lessons are tested from the same passages, so a colleague's finished lesson would be the key to one's
    own running test. A line manager with her own lesson, or one of her team's running, never sees it."""
    own = caller.employee is not None and lesson.employee_id == caller.employee.id
    if not reads_materials or own or lesson.status in OPEN:
        return False
    if caller.employee is None:
        return True
    if studying(caller.employee, db) & material_ids(lesson, db):
        return False
    # the same passages by another way (a material uploaded twice): a reference of their own running test
    theirs = manager(LessonQuestion, db).filter(lesson=lesson).exclude(reference="").values_list("reference", flat=True)
    return not (manager(LessonQuestion, db).filter(lesson__employee=caller.employee, lesson__status__in=OPEN,
                                                   reference__in=list(theirs)).exists())


def detail(caller: HrCaller, lesson_id: int, reads_materials: bool = False) -> Dict[str, Any]:
    """One lesson with its questions. The answer key only as `references_shown` allows (else `reference` is None); the
    person's own lesson while it runs shows only the questions already put to them, never the ones to come."""
    lesson = visible_lesson(caller, lesson_id)
    qs = questions(lesson)
    out = row(lesson, {"questions": len(qs), "answered": sum(1 for q in qs if q.verdict)})
    out["materials"] = [{"id": m.id, "title": m.title, "kind": m.kind, "active": m.active} for m in
                        AgentMaterial.objects.filter(id__in=material_ids(lesson)).order_by("id")]
    shown = references_shown(caller, lesson, reads_materials)
    if caller.employee is not None and lesson.employee_id == caller.employee.id and lesson.status in OPEN:
        current = next((q.seq for q in qs if not q.verdict), None)
        qs = [q for q in qs if q.verdict or q.seq == current]
    out["referencesShown"] = shown
    out["items"] = [{"seq": q.seq, "kind": q.kind, "text": q.text, "reference": q.reference if shown else None,
                     "answer": q.answer, "verdict": q.verdict, "points": q.points, "feedback": q.feedback,
                     "answeredAt": _iso(q.answered_at)} for q in qs]
    return out


def options(caller: HrCaller) -> Dict[str, Any]:
    """What the assign form offers: the people this account sees, their departments, the roles with materials and the
    onboarding agent's lesson materials."""
    from hrapp.apps.hr.materials.services import roles
    people = list(caller.visible().select_related("department", "job_title", "employee")
                  .exclude(status=EmployeeStatus.INACTIVE).order_by("last_name", "first_name")[:2000])
    open_ids = set(Lesson.objects.filter(employee__in=people, status__in=OPEN).values_list("employee_id", flat=True))
    depts = {p.department_id: p.department.name for p in people if p.department_id}
    mats = AgentMaterial.objects.filter(active=True, status=MaterialStatus.READY, agent=MaterialAgent.ONBOARDING,
                                        kind__in=LESSON_KINDS).order_by("role_key", "title")
    return {"employees": [{"id": p.id, "name": p.full_name, "departmentId": p.department_id,
                           "department": p.department.name if p.department_id else None,
                           "jobTitle": p.job_title.name if p.job_title_id else None,
                           "telegram": bool(getattr(p.employee, "telegram_id", None)), "openLesson": p.id in open_ids}
                          for p in people],
            "departments": [{"id": k, "name": v} for k, v in sorted(depts.items(), key=lambda kv: kv[1])],
            "roles": [r for r in roles() if r["materials"]],
            "materials": [{"id": m.id, "title": m.title, "kind": m.kind, "role": m.role} for m in mats],
            "defaults": {"durationMinutes": DEFAULT_DURATION, "passScore": DEFAULT_PASS, "min": DURATION_MIN,
                         "max": DURATION_MAX}}


def targets(caller: HrCaller, body: Dict[str, Any]) -> tuple:
    """(employees, department) an assignment names: `employeeIds` or one `departmentId` — only people this account
    sees (anyone else is 404, as if not there)."""
    visible = caller.visible().select_related("employee")
    if body.get("departmentId") not in (None, ""):
        try:
            dept_id = int(body["departmentId"])
        except (TypeError, ValueError):
            raise HrError("departmentId: a number", "validation", 400, {"departmentId": "number"})
        dept = Department.objects.filter(id=dept_id).first()
        people = list(visible.filter(department_id=dept_id).exclude(status=EmployeeStatus.INACTIVE))
        if dept is None or not people:
            raise HrError("not found", "not_found", 404)
        return people, dept
    ids = body.get("employeeIds")
    if not isinstance(ids, list) or not ids:
        raise HrError("employeeIds or departmentId", "validation", 400, {"employeeIds": "required"})
    try:
        wanted = {int(i) for i in ids}
    except (TypeError, ValueError):
        raise HrError("employeeIds: numbers", "validation", 400, {"employeeIds": "number"})
    people = list(visible.filter(id__in=wanted))
    if len(people) != len(wanted):
        raise HrError("not found", "not_found", 404)
    return people, None
