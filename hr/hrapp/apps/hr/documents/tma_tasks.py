"""The Mini App's tasks (03.12): a person's own tasks — the open ones and the done ones of the last 30 days — and
«Bajarildi». The same identity as the rest of the Mini App (attendance/tma.py: Telegram initData → the staff list's
bound account), never the web session. Only one's own tasks: anybody else's is «not found».

    GET  /api/hr/tma/tasks                → {"open": [Task], "done": [Task]}
    POST /api/hr/tma/tasks/<id>/done      → Task            (404 when it is not theirs)
"""

from __future__ import annotations

from django.http import HttpRequest

from hrapp.apps.core.http import methods
from hrapp.apps.hr.access import HrError
from hrapp.apps.hr.attendance.tma import TmaCaller, tma_view

from . import vazifalar


@methods("GET")
@tma_view()
def tasks(request: HttpRequest, who: TmaCaller, body: dict) -> dict:
    return vazifalar.tma_list(who.employee)


@methods("POST")
@tma_view()
def task_done(request: HttpRequest, who: TmaCaller, body: dict, task_id: int) -> dict:
    row, status = vazifalar.tma_done(who.employee, int(task_id))
    if status != 200:
        raise HrError("not found", "not_found", 404)
    return row
