"""Oʻqish (onboarding lessons and their tests): the score of each lesson finished in the month (0–100, computed by the
lessons' own code when the test ended). Score = their average. No lesson finished in the month → no data (a lesson still
running is shown, not scored)."""

from __future__ import annotations

from collections import defaultdict
from typing import Dict

from hrapp.apps.hr.onboarding.models import OPEN, Lesson, LessonStatus

from ..registry import NO_DATA, OK, Axis, Context, Result, fact, pct, register


def collect_lessons(ctx: Context) -> Dict[int, Result]:
    done = defaultdict(list)
    start, stop = ctx.bounds(ctx.month, ctx.end)
    for emp_id, score, passed in (Lesson.objects.filter(employee_id__in=ctx.ids, status=LessonStatus.DONE,
                                                        finished_at__gte=start, finished_at__lt=stop,
                                                        score__isnull=False)
                                  .values_list("employee_id", "score", "passed")):
        done[emp_id].append((score, bool(passed)))
    open_now = defaultdict(int)
    for emp_id in Lesson.objects.filter(employee_id__in=ctx.ids, status__in=OPEN).values_list("employee_id", flat=True):
        open_now[emp_id] += 1
    out: Dict[int, Result] = {}
    for emp_id in ctx.ids:
        mine = done.get(emp_id, [])
        opened = fact("open", "Hozir oʻqiyapti", "Сейчас проходит", open_now.get(emp_id, 0))
        if not mine:
            out[emp_id] = Result(NO_DATA, facts=[opened] if open_now.get(emp_id) else [],
                                 note={"uz": "Bu oy tugagan dars yoʻq", "ru": "Пройденных уроков в этом месяце нет"})
            continue
        facts = [fact("finished", "Tugagan darslar", "Пройдено уроков", len(mine)),
                 fact("passed", "Testdan oʻtgan", "Тест сдан", sum(1 for _, p in mine if p)),
                 fact("avg", "Oʻrtacha ball", "Средний балл", pct(sum(s for s, _ in mine), len(mine) * 100), "percent"),
                 opened]
        out[emp_id] = Result(OK, pct(sum(s for s, _ in mine), len(mine) * 100), facts)
    return out


register(Axis(
    key="oqish", module="lessons",
    label={"uz": "Oʻqish", "ru": "Обучение"},
    formula={"uz": "Shu oy tugagan darslar testining oʻrtacha bali: 80 va 90 ball → 85.",
             "ru": "Средний балл тестов по урокам, пройденным в этом месяце: 80 и 90 → 85."},
    permission="hr.checklists.view", collect=collect_lessons, link="/materiallar/darslar"))
