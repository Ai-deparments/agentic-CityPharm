"""Vazifalar (checklists): the tasks given to the person, and their own onboarding.

- vazifalar: checklist tasks whose assignee is the person and whose due date fell in the month before today (a task due
  today counts only once done: the day is not over); done on time = completed on or before the due date. A task the
  person was never told about in the bot (`notified_at` empty) counts only when they did it on time anyway (03.12).
  No task due → no data.
- moslashuv: the person's own onboarding checklist that was open during the month (started by its end, not finished
  before it began): its tasks done by the end of the month ÷ all its tasks. No such run → no data.
"""

from __future__ import annotations

from collections import defaultdict
from typing import Dict

from django.db.models import Q

from hrapp.apps.hr.documents.models import ChecklistKind, ChecklistRun, ChecklistRunTask

from ..registry import NO_DATA, OK, Axis, Context, Result, fact, pct, register


def collect_tasks(ctx: Context) -> Dict[int, Result]:
    rows = defaultdict(list)
    for emp_id, due, done, done_on, told in (ChecklistRunTask.objects
                                             .filter(assignee_id__in=ctx.ids, due_date__gte=ctx.month, due_date__lte=ctx.cutoff,
                                                     archived_at__isnull=True)                   # archived: not counted
                                             .filter(Q(due_date__lt=ctx.today) | Q(completed=True))
                                             .values_list("assignee_id", "due_date", "completed", "completed_at", "notified_at")):
        on_time = done and done_on is not None and done_on <= due
        if told is None and not on_time:
            continue                    # never told in the bot: a task they did not know of is not held against them
        rows[emp_id].append((due, done, done_on))
    out: Dict[int, Result] = {}
    for emp_id in ctx.ids:
        mine = rows.get(emp_id, [])
        if not mine:
            out[emp_id] = Result(NO_DATA, note={"uz": "Bu oy muddati kelgan vazifa yoʻq", "ru": "Задач со сроком в этом месяце нет"})
            continue
        on_time = sum(1 for due, done, done_on in mine if done and done_on is not None and done_on <= due)
        done_late = sum(1 for due, done, done_on in mine if done and not (done_on is not None and done_on <= due))
        facts = [fact("due", "Muddati kelgan", "Со сроком в месяце", len(mine)),
                 fact("onTime", "Vaqtida bajarilgan", "Сделано в срок", on_time),
                 fact("late", "Kech bajarilgan", "Сделано с опозданием", done_late),
                 fact("open", "Bajarilmagan", "Не сделано", len(mine) - on_time - done_late)]
        out[emp_id] = Result(OK, pct(on_time, len(mine)), facts)
    return out


def collect_onboarding(ctx: Context) -> Dict[int, Result]:
    runs = {}
    for run in (ChecklistRun.objects.filter(employee_id__in=ctx.ids, kind=ChecklistKind.ONBOARDING, key_date__lte=ctx.end)
                .filter(Q(completed_at__isnull=True) | Q(completed_at__gte=ctx.bounds(ctx.month, ctx.end)[0]))
                .order_by("employee_id", "-key_date", "-id")):
        runs.setdefault(run.employee_id, run)                     # the latest one per person
    counts = defaultdict(lambda: [0, 0])
    for run_id, done, done_on in (ChecklistRunTask.objects.filter(run_id__in=[r.id for r in runs.values()], archived_at__isnull=True)
                                  .values_list("run_id", "completed", "completed_at")):
        counts[run_id][0] += 1
        if done and (done_on is None or done_on <= ctx.end):
            counts[run_id][1] += 1
    out: Dict[int, Result] = {}
    for emp_id in ctx.ids:
        run = runs.get(emp_id)
        total, done = counts[run.id] if run else (0, 0)
        if run is None or total == 0:
            out[emp_id] = Result(NO_DATA, note={"uz": "Bu oy ochiq moslashuv roʻyxati yoʻq", "ru": "Открытого онбординга в этом месяце нет"})
            continue
        facts = [fact("start", "Boshlangan sana", "Дата начала", run.key_date.isoformat(), "date"),
                 fact("tasks", "Vazifalar", "Задач", total),
                 fact("done", "Bajarilgan", "Сделано", done)]
        out[emp_id] = Result(OK, pct(done, total), facts)
    return out


register(Axis(
    key="vazifalar", module="checklists",
    label={"uz": "Vazifalar", "ru": "Задачи"},
    formula={"uz": "Muddatida bajarilgan vazifalar ÷ shu oy muddati kelgan vazifalar: 5 tadan 4 tasi vaqtida → 80.",
             "ru": "Задачи, сделанные в срок ÷ задачи со сроком в этом месяце: 4 из 5 в срок → 80."},
    permission="hr.checklists.view", collect=collect_tasks, link="/checklist/todos"))

register(Axis(
    key="moslashuv", module="checklists",
    label={"uz": "Moslashuv", "ru": "Онбординг"},
    formula={"uz": "Moslashuv roʻyxatida bajarilgan vazifalar ÷ hammasi: 10 tadan 7 tasi → 70.",
             "ru": "Сделанные пункты онбординга ÷ все пункты: 7 из 10 → 70."},
    permission="hr.checklists.view", collect=collect_onboarding, link="/checklist/onboarding"))
