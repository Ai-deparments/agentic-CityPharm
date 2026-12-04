"""Taʼtil (time off): the leave of the month — approved days, requests waiting. Facts only, never a score: taking the
leave one is entitled to is not a mark (the axis is `info`, outside the total)."""

from __future__ import annotations

from collections import defaultdict
from datetime import timedelta
from typing import Dict

from hrapp.apps.hr.time_off.models import LeaveRequest

from ..registry import INFO, Axis, Context, Result, fact, register


def collect_leave(ctx: Context) -> Dict[int, Result]:
    approved, pending = defaultdict(int), defaultdict(int)
    for emp_id, status, start, end in (LeaveRequest.objects.filter(employee_id__in=ctx.ids, status__in=("APPROVED", "PENDING"),
                                                                   date_from__lte=ctx.end, date_to__gte=ctx.month)
                                       .values_list("employee_id", "status", "date_from", "date_to")):
        days = (min(end, ctx.end) - max(start, ctx.month)).days + 1      # calendar days of it inside the month
        if status == "APPROVED":
            approved[emp_id] += days
        else:
            pending[emp_id] += 1
    return {emp_id: Result(INFO, facts=[fact("approved", "Tasdiqlangan kunlar (kalendar)", "Одобрено, календарных дней", approved.get(emp_id, 0)),
                                        fact("pending", "Kutilayotgan soʻrovlar", "Заявок ждут", pending.get(emp_id, 0))])
            for emp_id in ctx.ids}


register(Axis(
    key="tatil", module="time_off",
    label={"uz": "Taʼtil", "ru": "Отпуск"},
    formula={"uz": "Ball bermaydi: shu oydagi tasdiqlangan taʼtil kunlari va kutilayotgan soʻrovlar koʻrsatiladi "
                   "(masalan, 3 kun taʼtil).",
             "ru": "Без балла: показаны одобренные дни отпуска в этом месяце и ждущие заявки (например, 3 дня отпуска)."},
    permission="hr.time_off.view", scored=False, collect=collect_leave, link="/time-off/requests"))
