"""Vazifalar — one task manager over the checklists (03.12).

A task is a `ChecklistRunTask`: who does it (`assignee`), by when (`due_date`), done or not, who gave it and about whom
(`run.employee`). Its **source** is what made it:

    onboarding | offboarding | probation   a run started from a template — by itself on a hire / a dismissal, or by HR
    manual                                 a task HR gave by hand (one open `manual` run per person it is about)
    agent                                  a task an HR agent gave (`created_by_agent`), on a person's approval

What starts by itself:
- a hire (recruitment.services.transition → HIRED, any candidate): the onboarding run and the probation run from the
  default templates (`ChecklistTemplate.is_default`, else the oldest of the kind), key dates = the hire date and the
  hire date + PROBATION_DAYS;
- a dismissal (employees.services.set_status → OFFBOARDING): the offboarding run, key date = today.
Never twice: a person with an unfinished run of that kind gets no second one. No template of a kind = nothing started.

The assignee is told in the bot once (`notify_new`, the hr-desk minute job) with a «Bajarildi» button (`press`), and
reminded the day before and on the due day (`remind`, daily). A task only counts against a person's rating once they
were told (`notified_at`): one they never heard of is not their fault (reyting/providers/vazifalar.py).
"""

from __future__ import annotations

import re
from datetime import date, timedelta
from typing import Any, Callable, Dict, List, Optional, Tuple

from django.db import transaction
from django.db.models import Q, QuerySet
from django.utils import timezone

from hrapp.apps.hr.access import HrCaller, HrError
from hrapp.apps.hr.core.models import EmployeeProfile, EmployeeStatus
from hrapp.runtime.clock import company_date

from .models import AssigneeMode, ChecklistKind, ChecklistRun, ChecklistRunTask, ChecklistTemplate, RunStatus

PROBATION_DAYS = 90             # the probation run's key date: hire date + this (hr-desk's probation_days says the same)
SOURCES = ("onboarding", "offboarding", "probation", "manual", "agent")
STATES = ("open", "overdue", "done", "all", "archived")      # all = everything but the archive
COMMAND = "vazifa"              # the hr-desk package's chat command: /vazifa, the «Bajarildi» button
ARG = re.compile(r"^(\d{1,9})\.([a-z])$")


# ------------------------------------------------------------------ who

def hr_person() -> Optional[EmployeeProfile]:
    """Who gets the tasks of the role «HR» when nobody started the run (a hire, a dismissal): the first active employee
    whose web account may edit checklists (HR's own role or the owner's '*')."""
    from hrapp.apps.accounts.models import RolePermission
    keys = ("*", "hr.*", "hr.checklists.*", "hr.checklists.edit")
    roles = RolePermission.objects.filter(permission__in=keys).values_list("role_id", flat=True)
    return (EmployeeProfile.objects.filter(web_user__isnull=False, web_user__role_links__role_id__in=list(roles))
            .exclude(status=EmployeeStatus.INACTIVE).order_by("id").first())


def resolve(mode: str, employee: EmployeeProfile, specific: Optional[EmployeeProfile],
            caller: Optional[HrCaller]) -> Optional[EmployeeProfile]:
    """The person behind an assignee role: the employee, their manager, a named person, or HR — the one who started
    the run when they have an employee card, else `hr_person()`."""
    hr = (caller.employee if caller is not None and caller.employee is not None else None)
    if mode == AssigneeMode.EMPLOYEE:
        return employee
    if mode == AssigneeMode.LINE_MANAGER:
        return employee.manager or hr or hr_person()
    if mode == AssigneeMode.SPECIFIC:
        return specific
    return hr or hr_person()


def telegram_of(profile: Optional[EmployeeProfile]) -> Optional[int]:
    """The Telegram account bound to a person on the staff list (the `/start emp_…` link), if any."""
    if profile is None or profile.employee_id is None:
        return None
    row = profile.employee
    return int(row.telegram_id) if row is not None and row.telegram_id and row.status == "active" else None


def profile_of_telegram(telegram_id: Any) -> Optional[EmployeeProfile]:
    if not str(telegram_id or "").strip().lstrip("-").isdigit():
        return None
    return (EmployeeProfile.objects.select_related("employee").filter(employee__telegram_id=int(telegram_id),
                                                                      employee__status="active").first())


# ------------------------------------------------------------------ what starts by itself

def default_template(kind: str) -> Optional[ChecklistTemplate]:
    qs = ChecklistTemplate.objects.filter(kind=kind)
    return qs.filter(is_default=True).order_by("created_at", "id").first() or qs.order_by("created_at", "id").first()


def has_open_run(employee: EmployeeProfile, kind: str) -> bool:
    return ChecklistRun.objects.filter(employee=employee, kind=kind).exclude(status=RunStatus.COMPLETED).exists()


@transaction.atomic
def start_from_template(employee: EmployeeProfile, template: Optional[ChecklistTemplate], kind: str, key: date,
                        caller: Optional[HrCaller] = None, auto: bool = False, office: str = "") -> ChecklistRun:
    """A run for one person: the template's tasks copied with their due dates and their people (resolve)."""
    from .services import _due_date
    user_id = caller.user_id if caller is not None else None
    run = ChecklistRun.objects.create(kind=kind, employee=employee, template=template, key_date=key, auto=auto,
                                      office=office or (employee.office.name if auto and employee.office_id else ""),
                                      status=RunStatus.NOT_STARTED, started_at=timezone.now(), started_by_id=user_id)
    if template is not None:
        now = timezone.now()
        ChecklistRunTask.objects.bulk_create([
            ChecklistRunTask(run=run, order=t.order, name=t.name, type=t.type, assignee_mode=t.assignee_mode,
                             assignee=resolve(t.assignee_mode, employee, t.assignee, caller),
                             due_date=_due_date(key, t.due_anchor, t.due_offset_days), description=t.description,
                             created_at=now, created_by_id=user_id)
            for t in template.tasks.select_related("assignee")])
    return run


def auto_start(employee: EmployeeProfile, kind: str, key: date, caller: Optional[HrCaller] = None) -> Optional[ChecklistRun]:
    """The default template's run of `kind` for this person, once: None when they already have an unfinished one or
    the company has no template of that kind."""
    if has_open_run(employee, kind):
        return None
    template = default_template(kind)
    if template is None:
        return None
    return start_from_template(employee, template, kind, key, caller, auto=True)


def on_hired(employee: EmployeeProfile, caller: Optional[HrCaller] = None) -> List[ChecklistRun]:
    """A hire: the onboarding and the probation runs (each once)."""
    hired = employee.hired_at or company_date()
    out = [auto_start(employee, ChecklistKind.ONBOARDING, hired, caller),
           auto_start(employee, ChecklistKind.PROBATION, hired + timedelta(days=PROBATION_DAYS), caller)]
    return [r for r in out if r is not None]


def on_leaving(employee: EmployeeProfile, caller: Optional[HrCaller] = None) -> Optional[ChecklistRun]:
    """A dismissal (OFFBOARDING): the offboarding run (once), key date today."""
    return auto_start(employee, ChecklistKind.OFFBOARDING, company_date(), caller)


# ------------------------------------------------------------------ the task list

def source_of(task: ChecklistRunTask) -> str:
    return "agent" if task.created_by_agent else task.run.kind


def _name(p: Optional[EmployeeProfile]) -> str:
    return f"{p.first_name} {p.last_name}".strip() if p is not None else ""


def task_row(task: ChecklistRunTask, today: Optional[date] = None) -> Dict[str, Any]:
    from .services import employee_ref, run_task_json
    today = today or company_date()
    by = task.created_by
    return {**run_task_json(task), "source": source_of(task), "runKind": task.run.kind, "runEmployeeId": employee_ref(task.run.employee),
            "aboutName": _name(task.run.employee), "assigneeName": _name(task.assignee),
            "overdue": bool(not task.completed and task.archived_at is None and task.due_date is not None and task.due_date < today),
            "notified": task.notified_at is not None, "createdByAgent": task.created_by_agent,
            "createdBy": (getattr(by, "display_name", "") or getattr(by, "username", "")) if by is not None else "",
            "createdAt": task.created_at.isoformat() if task.created_at else None,
            "status": "archived" if task.archived_at is not None else "done" if task.completed else "open",
            "archivedAt": task.archived_at.isoformat() if task.archived_at else None,
            "notifiedAt": task.notified_at.isoformat() if task.notified_at else None,
            "remindedBefore": task.reminded_before.isoformat() if task.reminded_before else None,
            "remindedDue": task.reminded_due.isoformat() if task.reminded_due else None,
            "remindAsked": task.remind_asked_at is not None,
            "deletable": task.run.kind == ChecklistKind.MANUAL}


def visible_tasks(caller: HrCaller) -> QuerySet:
    """The tasks a caller with the checklists right sees: about someone in their scope, or given to them."""
    qs = ChecklistRunTask.objects.select_related("run__employee", "assignee", "created_by")
    mine = Q(assignee_id=caller.employee.id) if caller.employee is not None else Q(pk__in=[])
    return qs.filter(Q(run__employee__in=caller.visible()) | mine)


def _filtered(qs: QuerySet, params, today: date) -> QuerySet:
    source = str(params.get("source") or "")
    if source:
        if source not in SOURCES:
            raise HrError("source: onboarding | offboarding | probation | manual | agent", "validation", 400, {"source": "choice"})
        qs = qs.exclude(created_by_agent="") if source == "agent" else qs.filter(run__kind=source, created_by_agent="")
    for key, field in (("assignee", "assignee"), ("about", "run__employee")):
        value = str(params.get(key) or "").strip()
        if value:
            from .services import find_employee
            qs = qs.filter(**{field: find_employee(value)})
    if params.get("q"):
        qs = qs.filter(name__icontains=str(params["q"]).strip()[:200])
    return qs


def list_tasks(caller: HrCaller, params) -> Dict[str, Any]:
    """Every task the caller may see, filtered (source, state, assignee, about, q), with the counts for the summary."""
    today = company_date()
    everything = _filtered(visible_tasks(caller), params, today)
    qs = everything.filter(archived_at__isnull=True)                # the archive: not open, not overdue, not counted
    week = today - timedelta(days=7)
    summary = {"open": qs.filter(completed=False).count(),
               "overdue": qs.filter(completed=False, due_date__lt=today).count(),
               "doneWeek": qs.filter(completed=True, completed_at__gte=week).count()}
    state = str(params.get("state") or "open")
    if state not in STATES:
        raise HrError("state: open | overdue | done | all | archived", "validation", 400, {"state": "choice"})
    if state == "open":
        qs = qs.filter(completed=False)
    elif state == "overdue":
        qs = qs.filter(completed=False, due_date__lt=today)
    elif state == "done":
        qs = qs.filter(completed=True)
    elif state == "archived":
        qs = everything.filter(archived_at__isnull=False)
    rows = [task_row(t, today) for t in qs.order_by("completed", "due_date", "id")[:1000]]
    return {"items": rows, "summary": summary}


def person_tasks(caller: HrCaller, employee: EmployeeProfile) -> Dict[str, Any]:
    """One person's page: the tasks given to them and the tasks about them, with their runs."""
    from .services import run_json
    today = company_date()
    qs = visible_tasks(caller)
    qs = qs.filter(archived_at__isnull=True)
    given = [task_row(t, today) for t in qs.filter(assignee=employee).order_by("completed", "due_date", "id")]
    about = [task_row(t, today) for t in qs.filter(run__employee=employee).order_by("completed", "due_date", "id")]
    runs = [run_json(r) for r in ChecklistRun.objects.filter(employee=employee).order_by("-key_date", "-id")]
    return {"given": given, "about": about, "runs": runs}


def manual_run(employee: EmployeeProfile) -> ChecklistRun:
    run = (ChecklistRun.objects.filter(employee=employee, kind=ChecklistKind.MANUAL)
           .exclude(status=RunStatus.COMPLETED).order_by("-id").first())
    if run is None:
        run = ChecklistRun.objects.create(kind=ChecklistKind.MANUAL, employee=employee, key_date=company_date(),
                                          status=RunStatus.NOT_STARTED, started_at=timezone.now())
    return run


@transaction.atomic
def create_task(caller: HrCaller, body: dict, agent: str = "") -> ChecklistRunTask:
    """A task by hand (HR) or by an agent: name, assignee (required), about whom (default: the assignee), due date,
    description. It goes into that person's open manual run."""
    from .services import _date, _refresh_run_status, _text, find_employee, models_max, sanitise_html
    name = _text(body, "name", required=True, limit=300) or ""
    assignee = find_employee(body.get("assigneeId"))
    if assignee is None:
        raise HrError("assigneeId is required", "validation", 400, {"assigneeId": "required"})
    about = find_employee(body.get("aboutId")) or assignee
    for person in {assignee.id: assignee, about.id: about}.values():
        if not caller.visible().filter(id=person.id).exists():
            raise HrError("not found", "not_found", 404)
    run = manual_run(about)
    task = ChecklistRunTask(run=run, order=(run.tasks.aggregate(m=models_max("order"))["m"] or 0) + 1, name=name,
                            assignee_mode=AssigneeMode.SPECIFIC, assignee=assignee,
                            due_date=_date(body["dueDate"], "dueDate") if body.get("dueDate") else None,
                            description=sanitise_html(str(body.get("description") or ""), 16 * 1024),
                            created_at=timezone.now(), created_by_id=caller.user_id, created_by_agent=str(agent or "")[:60])
    task.save()
    _refresh_run_status(run)
    from .vazifa_amallar import record, who
    record(task.id, "created", caller.user_id, str(agent or "")[:60] or who(task.created_by))
    return task


# ------------------------------------------------------------------ the bot

TEXT = {
    "uz": {"new": "Sizga yangi vazifa", "about": "Kim haqida", "due": "Muddat", "by": "Kim berdi",
           "tomorrow": "Eslatma: ertaga muddat", "today": "Eslatma: bugun muddat",
           "done.button": "✅ Bajarildi", "done": "Belgilandi: «{name}» bajarildi.", "already": "Bu vazifa allaqachon bajarilgan.",
           "not.yours": "Bu vazifa sizga berilmagan.", "none": "Sizda ochiq vazifa yoʻq.", "list": "Ochiq vazifalaringiz:",
           "unknown": "Siz xodimlar roʻyxatida topilmadingiz: HR dan botga ulanish havolasini soʻrang.",
           "nodue": "muddatsiz", "private": "Vazifalar faqat shaxsiy chatda.", "nudge": "Eslatma: vazifa sizni kutmoqda",
           "archived": "Bu vazifa arxivga olingan."},
    "ru": {"new": "Вам новая задача", "about": "О ком", "due": "Срок", "by": "Кто поставил",
           "tomorrow": "Напоминание: срок завтра", "today": "Напоминание: срок сегодня",
           "done.button": "✅ Выполнено", "done": "Отмечено: «{name}» выполнена.", "already": "Эта задача уже выполнена.",
           "not.yours": "Эта задача не ваша.", "none": "Открытых задач нет.", "list": "Ваши открытые задачи:",
           "unknown": "Вас нет в списке сотрудников: попросите у HR ссылку для привязки бота.",
           "nodue": "без срока", "private": "Задачи — только в личном чате.", "nudge": "Напоминание: задача ждёт вас",
           "archived": "Эта задача в архиве."},
}


def _say(lang: str, key: str, **kw: Any) -> str:
    words = TEXT.get(lang) or TEXT["uz"]
    return words[key].format(**kw) if kw else words[key]


def _lang(person: Optional[Dict[str, Any]], default: str = "uz") -> str:
    lang = str((person or {}).get("language") or default or "uz")
    return lang if lang in TEXT else "uz"


def _button(task: ChecklistRunTask, lang: str) -> List[List[Dict[str, str]]]:
    return [[{"text": _say(lang, "done.button"), "command": COMMAND, "arg": f"{task.id}.d"}]]


def message(task: ChecklistRunTask, lang: str, head: str) -> str:
    lines = [f"{head}: {task.name}"]
    if task.run.employee_id and task.run.employee_id != task.assignee_id:
        lines.append(f"{_say(lang, 'about')}: {_name(task.run.employee)}")
    lines.append(f"{_say(lang, 'due')}: {task.due_date.strftime('%d.%m.%Y') if task.due_date else _say(lang, 'nodue')}")
    by = task.created_by_agent or (getattr(task.created_by, "display_name", "") if task.created_by_id else "")
    if by:
        lines.append(f"{_say(lang, 'by')}: {by}")
    return "\n".join(lines)[:3500]


Tell = Callable[[int, str, Optional[List[List[Dict[str, str]]]]], bool]


def notify_new(tell: Tell, lang: str = "uz", limit: int = 30) -> int:
    """Each minute: every open task whose assignee has a bound Telegram account and was not told yet — told once,
    with the «Bajarildi» button. A task whose assignee has no Telegram stays untold (and so never counts against them).
    Then the reminders HR asked for on the page («Botda eslatish», `remind_asked_at`): sent once, the mark cleared."""
    went = 0
    with transaction.atomic():
        rows = list(ChecklistRunTask.objects.select_for_update(skip_locked=True, of=("self",))
                    .filter(completed=False, archived_at__isnull=True, notified_at__isnull=True, assignee__isnull=False,
                            assignee__employee__telegram_id__isnull=False, assignee__employee__status="active")
                    .select_related("run__employee", "assignee__employee", "created_by").order_by("id")[:limit])
        for task in rows:
            tid = telegram_of(task.assignee)
            if tid is None:
                continue
            if tell(tid, message(task, lang, _say(lang, "new")), _button(task, lang)):
                task.notified_at = timezone.now()
                task.remind_asked_at = None                  # the first message is the reminder asked for
                task.save(update_fields=["notified_at", "remind_asked_at"])
                went += 1
    with transaction.atomic():
        rows = list(ChecklistRunTask.objects.select_for_update(skip_locked=True, of=("self",))
                    .filter(remind_asked_at__isnull=False)
                    .select_related("run__employee", "assignee__employee", "created_by").order_by("id")[:limit])
        for task in rows:
            tid = telegram_of(task.assignee)
            if (tid is not None and not task.completed and task.archived_at is None and task.notified_at is not None
                    and tell(tid, message(task, lang, _say(lang, "nudge")), _button(task, lang))):
                went += 1
            task.remind_asked_at = None                      # tried once: a blocked bot is not asked again
            task.save(update_fields=["remind_asked_at"])
    return went


def remind(tell: Tell, today: Optional[date] = None, lang: str = "uz") -> int:
    """Once a day: the day before the due date and on the due day, to an assignee who was told about the task."""
    today = today or company_date()
    went = 0
    for when, field, key in ((today + timedelta(days=1), "reminded_before", "tomorrow"), (today, "reminded_due", "today")):
        with transaction.atomic():
            rows = list(ChecklistRunTask.objects.select_for_update(skip_locked=True, of=("self",))
                        .filter(completed=False, archived_at__isnull=True, due_date=when, notified_at__isnull=False)
                        .filter(Q(**{f"{field}__isnull": True}) | ~Q(**{field: when}))
                        .select_related("run__employee", "assignee__employee", "created_by")[:200])
            for task in rows:
                tid = telegram_of(task.assignee)
                if tid is not None and tell(tid, message(task, lang, _say(lang, key)), _button(task, lang)):
                    went += 1
                setattr(task, field, when)                     # tried once a day: a blocked bot is not asked again
                task.save(update_fields=[field])
    return went


def press(ctx: Dict[str, Any], default_lang: str = "uz") -> Dict[str, Any]:
    """/vazifa (a list of one's own open tasks, each with its button) or the button «Bajarildi» (`<id>.d`): only the
    task's own assignee — found by the Telegram account bound on the staff list — closes it."""
    lang = _lang(ctx.get("person"), ctx.get("lang") or default_lang)
    if ctx.get("chat_kind") != "private":
        return {"text": _say(lang, "private"), "buttons": []}
    me = profile_of_telegram(ctx.get("telegram_id"))
    if me is None:
        return {"text": _say(lang, "unknown"), "buttons": []}
    m = ARG.match(str(ctx.get("arg") or "").strip())
    if m and m.group(2) == "d":
        task = ChecklistRunTask.objects.select_related("run").filter(id=int(m.group(1))).first()
        if task is None or task.assignee_id != me.id:
            return {"text": _say(lang, "not.yours"), "buttons": []}
        if task.archived_at is not None:                   # an old button of a task HR has put away
            return {"text": _say(lang, "archived"), "buttons": []}
        if task.completed:
            return {"text": _say(lang, "already"), "buttons": []}
        close(task, me)
        return {"text": _say(lang, "done", name=task.name), "buttons": []}
    rows = list(ChecklistRunTask.objects.filter(assignee=me, completed=False, archived_at__isnull=True).select_related("run__employee")
                .order_by("due_date", "id")[:10])
    if not rows:
        return {"text": _say(lang, "none"), "buttons": []}
    lines = [_say(lang, "list")]
    buttons = []
    for i, t in enumerate(rows, start=1):
        due = t.due_date.strftime("%d.%m") if t.due_date else _say(lang, "nodue")
        lines.append(f"{i}. {t.name} — {due}")
        buttons.append([{"text": f"{i}. {_say(lang, 'done.button')}", "command": COMMAND, "arg": f"{t.id}.d"}])
    return {"text": "\n".join(lines), "buttons": buttons}


def close(task: ChecklistRunTask, by: Optional[EmployeeProfile] = None) -> ChecklistRunTask:
    """Done, by its assignee (the bot, the Mini App): the same as the page's «Bajarildi»; the journal says who."""
    from .services import set_task_completed
    from .vazifa_amallar import diff, record, state, status_of
    user_id = by.web_user_id if by is not None else None
    before, before_status = state(task), status_of(task)
    set_task_completed(task, {"completed": True}, user_id)
    record(task.id, "done", user_id, _name(by) or "bot", diff(before, task, before_status))
    return task


# ------------------------------------------------------------------ the Mini App (tma/tasks)

def tma_list(me: EmployeeProfile) -> Dict[str, Any]:
    today = company_date()
    qs = (ChecklistRunTask.objects.filter(assignee=me, archived_at__isnull=True).select_related("run__employee", "assignee", "created_by")
          .order_by("completed", "due_date", "id"))
    open_rows = [task_row(t, today) for t in qs.filter(completed=False)]
    done_rows = [task_row(t, today) for t in qs.filter(completed=True, completed_at__gte=today - timedelta(days=30))]
    return {"open": open_rows, "done": done_rows}


def tma_done(me: EmployeeProfile, task_id: int) -> Tuple[Dict[str, Any], int]:
    task = ChecklistRunTask.objects.select_related("run__employee", "assignee", "created_by").filter(id=task_id).first()
    if task is None or task.assignee_id != me.id:
        return {"error": "not found"}, 404
    if task.archived_at is not None:
        return {"error": "archived"}, 409
    if not task.completed:
        close(task, me)
    return task_row(task), 200


# ------------------------------------------------------------------ HR's agents (hr-desk: hr_tasks)

def find_person(caller: Optional[HrCaller], text: str) -> Tuple[Optional[EmployeeProfile], Optional[str]]:
    """A person by their id (emp-7, 12) or name words, within the caller's scope: (person, None) or (None, why)."""
    from .services import find_employee
    words = " ".join(str(text or "").split())
    if not words:
        return None, "nobody named"
    scope = caller.visible() if caller is not None else EmployeeProfile.objects.none()
    try:
        found = find_employee(words) if re.fullmatch(r"[A-Za-z]{0,6}-?\d{1,9}", words) else None
    except HrError:
        found = None
    if found is not None:
        return (found, None) if scope.filter(id=found.id).exists() else (None, f"«{words}»: not found")
    qs = scope.exclude(status=EmployeeStatus.INACTIVE)
    for w in words.split()[:4]:
        qs = qs.filter(Q(first_name__icontains=w) | Q(last_name__icontains=w))
    hits = list(qs.order_by("id")[:6])
    if len(hits) == 1:
        return hits[0], None
    if not hits:
        return None, f"«{words}»: nobody by that name"
    return None, f"«{words}»: several people — " + ", ".join(f"{_name(p)} ({p.legacy_id or p.id})" for p in hits[:5])


def _compact(row: Dict[str, Any]) -> Dict[str, Any]:
    return {"id": row["id"], "task": row["name"], "source": row["source"], "assignee": row["assigneeName"] or None,
            "about": row["aboutName"], "due": row["dueDate"], "overdue": row["overdue"], "done": row["completed"],
            "told_in_bot": row["notified"]}


def agent_tool(caller: Optional[HrCaller], me: Optional[EmployeeProfile], args: Dict[str, Any], agent: str,
               approved: bool, propose: Callable[[str], Optional[Dict[str, Any]]]) -> Dict[str, Any]:
    """One tool for tasks: action list (default) | create | done. HR (`caller`: a web account with the checklists
    right, the owner or HR's approver) lists the company's tasks and gives or closes them — a change only on a person's
    approval (`propose`) unless the call is that approval. Anyone else (`me`: the person writing, by their bound
    Telegram) sees and closes only their own tasks."""
    action = str(args.get("action") or "list").strip().lower()
    if caller is None and me is None:
        return {"error": "Tasks are read only for HR or for one's own tasks in a private chat.", "refused": True}
    if action == "list":
        if caller is None:
            return {"tasks": [_compact(r) for r in tma_list(me)["open"]], "only_own": True}
        params: Dict[str, Any] = {k: str(args.get(k) or "") for k in ("source", "state", "q")}
        for key in ("who", "about"):
            if args.get(key):
                person, why = find_person(caller, args[key])
                if person is None:
                    return {"error": why}
                params["assignee" if key == "who" else "about"] = str(person.id)
        out = list_tasks(caller, params)
        rows = out["items"]
        return {"summary": out["summary"], "found": len(rows), "tasks": [_compact(r) for r in rows[:50]],
                "note": "first 50 shown" if len(rows) > 50 else ""}
    if action == "done":
        task = ChecklistRunTask.objects.select_related("run__employee", "assignee", "created_by").filter(
            id=int(args["task"]) if str(args.get("task") or "").isdigit() else -1).first()
        if task is None:
            return {"error": "no such task: give its id from action=list"}
        own = me is not None and task.assignee_id == me.id
        if not own:
            if caller is None or not visible_tasks(caller).filter(id=task.id).exists():
                return {"error": "not your task", "refused": True}
            if not approved:
                waiting = propose(f"Vazifa bajarildi deb belgilansin: «{task.name}» ({_name(task.assignee)})")
                if waiting is not None:
                    return waiting
        if task.archived_at is not None:
            return {"error": "this task is archived: it is not done any more"}
        if not task.completed:
            close(task, me if own else None)
        return {"done": True, "task": _compact(task_row(task))}
    if action == "create":
        if caller is None:
            return {"error": "Only HR gives tasks.", "refused": True}
        assignee, why = find_person(caller, args.get("who"))
        if assignee is None:
            return {"error": f"who: {why}"}
        about = assignee
        if args.get("about"):
            about, why = find_person(caller, args["about"])
            if about is None:
                return {"error": f"about: {why}"}
        name = " ".join(str(args.get("name") or "").split())[:300]
        if not name:
            return {"error": "name: what is to be done"}
        due = str(args.get("due") or "").strip()[:10]
        if due and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", due):
            return {"error": "due: YYYY-MM-DD"}
        if not approved:
            waiting = propose(f"Yangi vazifa: «{name}» → {_name(assignee)}" + (f", {_name(about)} haqida" if about.id != assignee.id else "")
                              + (f", muddat {due}" if due else ""))
            if waiting is not None:
                return waiting
        task = create_task(caller, {"name": name, "assigneeId": assignee.id, "aboutId": about.id, "dueDate": due or None,
                                    "description": str(args.get("note") or "")[:2000]}, agent=agent or "agent")
        return {"done": True, "task": _compact(task_row(task)),
                "message": "The assignee is told in the bot within a minute (when their Telegram is bound)."}
    return {"error": "action: list | create | done"}
