"""Vazifalar: one task opened, edited and commented, and many changed at once (03.12, the owner's notes on the list).

- `detail`: the task with its journal (who changed what and when, comments) and what the caller may do with it.
- `edit`: one save from the task panel — name, description, to whom, about whom (a task given by hand only), due date,
  status (open | done | archived), an optional comment; one journal entry with what changed.
- `bulk`: one request for many tasks — done, reopen, due, assignee, archive, remind, delete — in one transaction, the
  right checked on every task; the answer says how many were changed and which were skipped and why. Each change is a
  journal entry of one `batch`, and `undo(batch)` puts back exactly what that batch changed (the «Bekor qilish» toast).

Who may do what (the rules of task_action, views.py, unchanged): `hr.checklists.edit` within one's scope changes
everything; a task's own assignee may only mark it done or open again (and comment); anyone else only looks.
Deleting is for a task given by hand (its run is `manual`): a template's task (onboarding, probation, offboarding) is
archived instead. «Botda eslatish» queues a reminder (`remind_asked_at`) that the bot's minute job sends to the
assignee (vazifalar.notify_new) — the same message and button as the daily reminders.

The undo is the one who did the batch, within UNDO_WINDOW, and only where the task is still as the batch left it: a task
changed since (by someone, by the bot) is skipped, never overwritten.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta
from typing import Any, Dict, Iterable, List, Optional, Set

from django.db import transaction
from django.utils import timezone

from hrapp.apps.hr.access import HrCaller, HrError
from hrapp.apps.hr.core.models import EmployeeProfile, Scope
from hrapp.runtime.clock import company_date

from .models import AssigneeMode, ChecklistKind, ChecklistRun, ChecklistRunTask, ChecklistTaskEvent

UNDO_WINDOW = timedelta(minutes=10)        # the toast shows «Bekor qilish» for ~6 s; the server allows a slow network
BULK_LIMIT = 500
ACTIONS = ("done", "reopen", "due", "assignee", "archive", "remind", "delete")
STATUSES = ("open", "done", "archived")
COMMENT_LIMIT = 2000

# the task's own columns an action may change — what the journal keeps as [before, after] and the undo puts back
STATE = ("name", "description", "assignee_id", "assignee_mode", "run_id", "due_date", "completed", "completed_at",
         "completed_by_id", "archived_at", "archived_by_id", "notified_at", "reminded_before", "reminded_due",
         "remind_asked_at")
DATES = {"due_date", "completed_at", "reminded_before", "reminded_due"}
DONE_FIELDS = {"completed", "completed_at", "completed_by_id"}
TIMES = {"archived_at", "notified_at", "remind_asked_at", "created_at"}


# ------------------------------------------------------------------ the journal

def _dump(value: Any) -> Any:
    return value.isoformat() if isinstance(value, (date, datetime)) else value


def _load(field: str, value: Any) -> Any:
    if value is None:
        return None
    if field in TIMES:
        return datetime.fromisoformat(value)
    if field in DATES:
        return date.fromisoformat(value)
    return value


def status_of(task: ChecklistRunTask) -> str:
    return "archived" if task.archived_at is not None else "done" if task.completed else "open"


def state(task: ChecklistRunTask) -> Dict[str, Any]:
    return {f: _dump(getattr(task, f)) for f in STATE}


def diff(before: Dict[str, Any], task: ChecklistRunTask, before_status: str) -> Dict[str, List[Any]]:
    after = state(task)
    out = {f: [before[f], after[f]] for f in STATE if before[f] != after[f]}
    if out and status_of(task) != before_status:
        out["_status"] = [before_status, status_of(task)]           # for the journal's reader; never put back
    return out


def who(user: Any) -> str:
    return (getattr(user, "display_name", "") or getattr(user, "username", "")) if user is not None else ""


def actor(caller: HrCaller) -> Any:
    """The web account acting (None: the operator's key, the bot) — what the journal names."""
    from hrapp.apps.accounts.models import WebUser
    return WebUser.objects.filter(id=caller.user_id).first() if caller.user_id else None


def record(task_id: int, kind: str, user_id: Optional[int], by_name: str, changes: Optional[dict] = None,
           batch: str = "", text: str = "") -> ChecklistTaskEvent:
    return ChecklistTaskEvent.objects.create(task_id=task_id, at=timezone.now(), by_id=user_id, by_name=by_name[:200],
                                             kind=kind, text=text, changes=changes or {}, batch=batch)


def _name(p: Optional[EmployeeProfile]) -> str:
    return f"{p.first_name} {p.last_name}".strip() if p is not None else ""


def event_json(e: ChecklistTaskEvent, people: Dict[int, str], abouts: Dict[int, str]) -> Dict[str, Any]:
    ch = e.changes or {}
    lines: List[Dict[str, Any]] = []
    if "_status" in ch:
        lines.append({"field": "status", "before": ch["_status"][0], "after": ch["_status"][1]})
    if "name" in ch:
        lines.append({"field": "name", "before": ch["name"][0], "after": ch["name"][1]})
    if "assignee_id" in ch:
        lines.append({"field": "assignee", "before": people.get(ch["assignee_id"][0], ""), "after": people.get(ch["assignee_id"][1], "")})
    if "run_id" in ch:
        lines.append({"field": "about", "before": abouts.get(ch["run_id"][0], ""), "after": abouts.get(ch["run_id"][1], "")})
    if "due_date" in ch:
        lines.append({"field": "due", "before": ch["due_date"][0], "after": ch["due_date"][1]})
    if "description" in ch:
        lines.append({"field": "description", "before": None, "after": None})
    if "remind_asked_at" in ch and ch["remind_asked_at"][1]:
        lines.append({"field": "remind", "before": None, "after": None})
    return {"id": e.id, "at": e.at.isoformat(), "by": e.by_name, "kind": e.kind, "text": e.text, "lines": lines,
            "undone": e.undone}


def journal(task_id: int, limit: int = 200, caller: Optional[HrCaller] = None) -> List[Dict[str, Any]]:
    events = list(ChecklistTaskEvent.objects.filter(task_id=task_id).order_by("-at", "-id")[:limit])
    people_ids: Set[int] = set()
    run_ids: Set[int] = set()
    for e in events:
        for value in (e.changes or {}).get("assignee_id", []):
            if value:
                people_ids.add(value)
        for value in (e.changes or {}).get("run_id", []):
            if value:
                run_ids.add(value)
    people = {p.id: _name(p) for p in EmployeeProfile.objects.filter(id__in=people_ids)}
    runs = ChecklistRun.objects.select_related("employee").filter(id__in=run_ids)
    if caller is not None:
        runs = runs.filter(employee__in=caller.visible())      # a lead does not learn who a task was moved from
    abouts = {r.id: _name(r.employee) for r in runs}
    return [event_json(e, people, abouts) for e in events]


# ------------------------------------------------------------------ who may

def _scope_runs(caller: HrCaller, run_ids: Iterable[int]) -> Set[int]:
    from .services import visible_runs
    return set(visible_runs(caller).filter(id__in=list(set(run_ids))).values_list("id", flat=True))


def rights(caller: HrCaller, task: ChecklistRunTask, may_edit: bool, in_scope: bool) -> Dict[str, bool]:
    own = caller.employee is not None and task.assignee_id == caller.employee.id
    edit = bool(may_edit and in_scope)
    manual = task.run.kind == ChecklistKind.MANUAL
    wide = caller.scope == Scope.ALL or caller.is_operator
    # an archived task leaves the rating: one's own task is put away only by someone who sees the whole company
    return {"edit": edit, "status": edit or own, "comment": edit or own, "delete": edit and manual, "about": edit and manual,
            "archive": edit and (wide or not own)}


def _visible(caller: HrCaller, ids: Iterable[int]) -> Set[int]:
    from .vazifalar import visible_tasks
    return set(visible_tasks(caller).filter(id__in=list(ids)).values_list("id", flat=True))


def _locked(ids: Iterable[int]) -> Dict[int, ChecklistRunTask]:
    rows = (ChecklistRunTask.objects.select_for_update(of=("self",)).select_related("run__employee", "assignee", "created_by")
            .filter(id__in=list(ids)).order_by("id"))
    return {t.id: t for t in rows}


def _refresh(run_ids: Iterable[int]) -> None:
    from .services import _refresh_run_status
    for run in ChecklistRun.objects.filter(id__in=list(set(run_ids))).order_by("id"):   # one order: no deadlock between two saves
        _refresh_run_status(run)


# ------------------------------------------------------------------ one task

def detail(caller: HrCaller, may_edit: bool, task_id: int) -> Dict[str, Any]:
    from .vazifalar import task_row, visible_tasks
    task = visible_tasks(caller).filter(id=task_id).first()
    if task is None:
        raise HrError("not found", "not_found", 404)
    in_scope = bool(_scope_runs(caller, [task.run_id]))
    return {"task": task_row(task), "events": journal(task.id, caller=caller), "can": rights(caller, task, may_edit, in_scope)}


def set_status(task: ChecklistRunTask, status: str, user_id: Optional[int]) -> None:
    """open: not done, not archived · done: done today (by `user_id`), out of the archive · archived: put away as it is."""
    if status == "open":
        task.completed, task.completed_at, task.completed_by_id = False, None, None
        task.archived_at, task.archived_by_id = None, None
    elif status == "done":
        if not task.completed:
            task.completed, task.completed_at, task.completed_by_id = True, company_date(), user_id
        task.archived_at, task.archived_by_id = None, None
    elif status == "archived" and task.archived_at is None:
        task.archived_at, task.archived_by_id = timezone.now(), user_id
        task.remind_asked_at = None


def _assign(task: ChecklistRunTask, person: EmployeeProfile) -> None:
    if task.assignee_id != person.id:
        task.assignee = person
        task.assignee_mode = AssigneeMode.SPECIFIC
        task.notified_at = None                        # the new assignee is told in the bot afresh (notify_new)
        task.reminded_before = task.reminded_due = None


def _due(task: ChecklistRunTask, due: Optional[date]) -> None:
    if task.due_date != due:
        task.due_date = due
        task.reminded_before = task.reminded_due = None


def _person_in_scope(caller: HrCaller, value: Any, field: str) -> EmployeeProfile:
    from .services import find_employee
    person = find_employee(value)
    if person is None:
        raise HrError(f"{field} is required", "validation", 400, {field: "required"})
    if not caller.visible().filter(id=person.id).exists():
        raise HrError("not found", "not_found", 404)
    return person


def edit(caller: HrCaller, may_edit: bool, task_id: int, body: dict) -> Dict[str, Any]:
    """One save from the task panel. Fields that did not change are not checked against the right: the assignee
    without `.edit` may send the whole form back and change only the status."""
    from .services import _date, _text, find_employee, models_max, sanitise_html
    from .vazifalar import manual_run, visible_tasks
    user = actor(caller)
    with transaction.atomic():
        task = _locked([task_id]).get(task_id)
        if task is None or not visible_tasks(caller).filter(id=task_id).exists():
            raise HrError("not found", "not_found", 404)
        can = rights(caller, task, may_edit, bool(_scope_runs(caller, [task.run_id])))
        before, before_status, old_run = state(task), status_of(task), task.run_id
        fields = 0
        if "name" in body:
            name = _text(body, "name", required=True, limit=300) or ""
            if name != task.name:
                task.name, fields = name, fields + 1
        if "description" in body:
            text = sanitise_html(str(body.get("description") or ""), 16 * 1024)
            if text != task.description:
                task.description, fields = text, fields + 1
        if "dueDate" in body:
            due = _date(body["dueDate"], "dueDate") if body.get("dueDate") else None
            if due != task.due_date:
                _due(task, due)
                fields += 1
        if body.get("assigneeId") not in (None, ""):
            person = find_employee(body["assigneeId"])
            if person is not None and person.id != task.assignee_id:
                if not can["edit"]:
                    raise HrError("not allowed", "forbidden", 403)
                _assign(task, _person_in_scope(caller, person.id, "assigneeId"))
                fields += 1
        if body.get("aboutId") not in (None, ""):
            about = find_employee(body["aboutId"])
            if about is not None and about.id != task.run.employee_id:
                if not can["about"]:
                    raise HrError("only a task given by hand moves to another person", "forbidden", 403)
                about = _person_in_scope(caller, about.id, "aboutId")
                run = manual_run(about)
                task.run = run
                task.order = (run.tasks.aggregate(m=models_max("order"))["m"] or 0) + 1
                fields += 1
        if fields and not can["edit"]:
            raise HrError("not allowed", "forbidden", 403)
        if "status" in body:
            status = str(body.get("status") or "")
            if status not in STATUSES:
                raise HrError("status: open | done | archived", "validation", 400, {"status": "choice"})
            if status != before_status:
                if not can["status"] or (status == "archived" or before_status == "archived") and not can["edit"] \
                        or status == "archived" and not can["archive"]:
                    raise HrError("not allowed", "forbidden", 403)
                set_status(task, status, getattr(user, "id", None))
        comment = " ".join(str(body.get("comment") or "").split())[:COMMENT_LIMIT]
        if comment and not can["comment"]:
            raise HrError("not allowed", "forbidden", 403)
        changes = diff(before, task, before_status)
        batch = ""
        if changes:
            task.save()
            _refresh([old_run, task.run_id])
            batch = uuid.uuid4().hex
            record(task.id, "edit", getattr(user, "id", None), who(user), changes, batch)
        if comment:
            record(task.id, "comment", getattr(user, "id", None), who(user), text=comment)
    return {**detail(caller, may_edit, task_id), "batch": batch}


def comment(caller: HrCaller, may_edit: bool, task_id: int, body: dict) -> Dict[str, Any]:
    from .vazifalar import visible_tasks
    task = visible_tasks(caller).filter(id=task_id).first()
    if task is None:
        raise HrError("not found", "not_found", 404)
    if not rights(caller, task, may_edit, bool(_scope_runs(caller, [task.run_id])))["comment"]:
        raise HrError("not allowed", "forbidden", 403)
    user = actor(caller)
    text = " ".join(str(body.get("text") or "").split())[:COMMENT_LIMIT]
    if not text:
        raise HrError("text is required", "validation", 400, {"text": "required"})
    record(task.id, "comment", getattr(user, "id", None), who(user), text=text)
    return detail(caller, may_edit, task_id)


# ------------------------------------------------------------------ many tasks at once

def _ids(body: dict) -> List[int]:
    raw = body.get("ids")
    if not isinstance(raw, list) or not raw:
        raise HrError("ids: the tasks to change", "validation", 400, {"ids": "list"})
    if len(raw) > BULK_LIMIT:
        raise HrError(f"ids: at most {BULK_LIMIT}", "validation", 400, {"ids": "too_many"})
    out: List[int] = []
    for value in raw:
        if not str(value).isdigit():
            raise HrError("ids: numbers", "validation", 400, {"ids": "list"})
        if int(value) not in out:
            out.append(int(value))
    return out


def _snapshot(task: ChecklistRunTask) -> Dict[str, Any]:
    return {f.attname: _dump(getattr(task, f.attname)) for f in ChecklistRunTask._meta.concrete_fields}


def bulk(caller: HrCaller, may_edit: bool, body: dict) -> Dict[str, Any]:
    """One action on many tasks, all or nothing on errors of the request itself (an unknown action, a bad date, a
    new assignee out of scope); per task, what may not be done is skipped and named."""
    from .services import _date
    from .vazifalar import telegram_of
    action = str(body.get("action") or "")
    if action not in ACTIONS:
        raise HrError("action: " + " | ".join(ACTIONS), "validation", 400, {"action": "choice"})
    ids = _ids(body)
    user = actor(caller)
    user_id = getattr(user, "id", None)
    due = person = None
    if action == "due":
        if not body.get("dueDate"):
            raise HrError("dueDate is required", "validation", 400, {"dueDate": "required"})
        due = _date(body["dueDate"], "dueDate")
    if action == "assignee":
        person = _person_in_scope(caller, body.get("assigneeId"), "assigneeId")
    batch = uuid.uuid4().hex
    done = 0
    skipped: List[Dict[str, Any]] = []
    with transaction.atomic():
        seen = _visible(caller, ids)
        tasks = _locked(seen)
        scope = _scope_runs(caller, [t.run_id for t in tasks.values()])
        runs: Set[int] = set()
        for task_id in ids:
            task = tasks.get(task_id)
            if task is None:
                skipped.append({"id": task_id, "name": "", "why": "not_found"})
                continue
            can = rights(caller, task, may_edit, task.run_id in scope)
            why = _why_not(action, task, can, telegram_of)
            if why:
                skipped.append({"id": task_id, "name": task.name, "why": why})
                continue
            before, before_status = state(task), status_of(task)
            if action == "delete":
                snap = _snapshot(task)
                runs.add(task.run_id)
                task.delete()
                record(task_id, "delete", user_id, who(user), {"snapshot": snap}, batch)
                done += 1
                continue
            if action in ("done", "reopen", "archive"):
                set_status(task, {"done": "done", "reopen": "open", "archive": "archived"}[action], user_id)
            elif action == "due":
                _due(task, due)
            elif action == "assignee":
                _assign(task, person)
            elif action == "remind":
                task.remind_asked_at = timezone.now()
            changes = diff(before, task, before_status)
            if not changes:
                skipped.append({"id": task_id, "name": task.name, "why": "already"})
                continue
            task.save()
            runs.add(task.run_id)
            record(task_id, action, user_id, who(user), changes, batch)
            done += 1
        _refresh(runs)
    return {"action": action, "batch": batch if done else "", "done": done, "skipped": skipped}


def _why_not(action: str, task: ChecklistRunTask, can: Dict[str, bool], telegram_of) -> str:
    if action in ("done", "reopen"):
        if not can["status"]:
            return "forbidden"
        if action == "reopen" and task.archived_at is not None and not can["edit"]:
            return "forbidden"
        if action == "done" and task.archived_at is not None:
            return "archived"
        if action == "done" and task.completed or action == "reopen" and status_of(task) == "open":
            return "already"
        return ""
    if not can["edit"]:
        return "forbidden"
    if action == "delete" and not can["delete"]:
        return "template"
    if action == "archive" and task.archived_at is not None:
        return "already"
    if action == "archive" and not can["archive"]:
        return "forbidden"
    if action in ("due", "assignee", "remind") and status_of(task) != "open":
        return "closed"
    if action == "remind" and telegram_of(task.assignee) is None:
        return "no_telegram"
    return ""


# ------------------------------------------------------------------ «Bekor qilish»

def undo(caller: HrCaller, may_edit: bool, body: dict) -> Dict[str, Any]:
    """Puts back what one batch changed: only its author, within UNDO_WINDOW, each task only if it is still as the
    batch left it, each with the right checked again."""
    batch = str(body.get("batch") or "").strip()
    if not batch or len(batch) > 64:
        raise HrError("batch is required", "validation", 400, {"batch": "required"})
    user = actor(caller)
    user_id = getattr(user, "id", None)
    done = 0
    skipped: List[Dict[str, Any]] = []
    with transaction.atomic():
        events = list(ChecklistTaskEvent.objects.select_for_update().filter(batch=batch).order_by("-id"))
        if not events:
            raise HrError("not found", "not_found", 404)
        if any(e.by_id != user_id or user_id is None for e in events):
            raise HrError("not allowed", "forbidden", 403)
        events = [e for e in events if not e.undone and e.kind != "comment"]
        if not events:
            raise HrError("already undone", "conflict", 409)
        if min(e.at for e in events) < timezone.now() - UNDO_WINDOW:
            raise HrError("too late to undo", "conflict", 409)
        tasks = _locked([e.task_id for e in events])
        scope = _scope_runs(caller, [t.run_id for t in tasks.values()] +
                            [int(e.changes["snapshot"]["run_id"]) for e in events if e.kind == "delete"])
        runs: Set[int] = set()
        for e in events:
            why = (_put_back_deleted(e, tasks, scope, may_edit) if e.kind == "delete"
                   else _put_back(e, tasks.get(e.task_id), caller, scope, may_edit))
            e.undone = True                                   # asked once: a skipped one is not tried again later
            e.save(update_fields=["undone"])
            if why:
                skipped.append({"id": e.task_id, "why": why})
                continue
            runs.add(int(e.changes["snapshot"]["run_id"]) if e.kind == "delete" else tasks[e.task_id].run_id)
            runs.update(int(v) for v in (e.changes.get("run_id") or []) if v)
            record(e.task_id, "undo", user_id, who(user), {}, "", text=e.kind)
            done += 1
        _refresh(runs)
    return {"done": done, "skipped": skipped}


def _put_back(e: ChecklistTaskEvent, task: Optional[ChecklistRunTask], caller: HrCaller, scope: Set[int],
              may_edit: bool) -> str:
    if task is None:
        return "not_found"
    can = rights(caller, task, may_edit, task.run_id in scope)
    fields = [f for f in e.changes if f in STATE]
    if not (can["status"] if set(fields) <= DONE_FIELDS else can["edit"]):     # the assignee undoes only a done / reopen
        return "forbidden"
    now = state(task)
    if any(now[f] != e.changes[f][1] for f in fields):
        return "changed"                                # someone (or the bot) changed it since: theirs stands
    for f in fields:
        setattr(task, f, _load(f, e.changes[f][0]))
    task.save(update_fields=fields)
    return ""


def _put_back_deleted(e: ChecklistTaskEvent, tasks: Dict[int, ChecklistRunTask], scope: Set[int], may_edit: bool) -> str:
    snap = dict(e.changes.get("snapshot") or {})
    if not snap or ChecklistRunTask.objects.filter(id=e.task_id).exists():
        return "changed"
    if not may_edit or int(snap["run_id"]) not in scope:
        return "forbidden"
    if not ChecklistRun.objects.filter(id=snap["run_id"]).exists():
        return "not_found"
    fields = {f.attname: f for f in ChecklistRunTask._meta.concrete_fields}
    values = {k: (_load(k, v) if k in DATES | TIMES else v) for k, v in snap.items() if k in fields}
    if values.get("legacy_id") and ChecklistRunTask.objects.filter(legacy_id=values["legacy_id"]).exists():
        return "changed"
    ChecklistRunTask.objects.create(**values)
    return ""
