"""Intizom (discipline): the fines written for the person in the month in payroll (Ish haqi → Jarima va bonuslar),
by HR or by an agent on an approval. Automatic lateness fines are left out: lateness is the punctuality axis already.

Score = 100 − 20 for each fine (0 at five). A company that has never written such a fine has no discipline data for
anyone (the module is not in use, so a clean month means nothing). Payroll data: hr.payroll.view only."""

from __future__ import annotations

from collections import defaultdict
from typing import Dict

from django.db.models import Q

from hrapp.apps.hr.payroll.models import AdjustmentKind, AdjustmentSource, AdjustmentStatus, PayrollAdjustment

from ..registry import NO_DATA, OK, Axis, Context, Result, fact, register

STEP = 20
MANUAL = (AdjustmentSource.MANUAL, AdjustmentSource.AGENT)


def collect_fines(ctx: Context) -> Dict[int, Result]:
    fines = PayrollAdjustment.objects.filter(kind=AdjustmentKind.FINE, source__in=MANUAL, status=AdjustmentStatus.ACTIVE)
    if not fines.exists():
        note = {"uz": "Kompaniyada qoʻlda jarima yozilmagan", "ru": "В компании штрафы вручную не ставились"}
        return {emp_id: Result(NO_DATA, note=note) for emp_id in ctx.ids}
    rows = defaultdict(list)
    in_month = (Q(occurred_on__gte=ctx.month, occurred_on__lte=ctx.end)
                | Q(occurred_on__isnull=True, period__period_start__lte=ctx.end, period__period_end__gte=ctx.month))
    for emp_id, amount, effective in (fines.filter(in_month, employee_id__in=ctx.ids)
                                      .values_list("employee_id", "amount", "effective_amount")):
        rows[emp_id].append(abs(effective) if effective is not None else amount)
    out: Dict[int, Result] = {}
    for emp_id in ctx.ids:
        mine = rows.get(emp_id, [])
        facts = [fact("fines", "Jarimalar", "Штрафов", len(mine)),
                 fact("sum", "Jarima summasi", "Сумма штрафов", sum(mine) // 100, "money")]
        out[emp_id] = Result(OK, max(0, 100 - STEP * len(mine)), facts)
    return out


register(Axis(
    key="intizom", module="payroll",
    label={"uz": "Intizom", "ru": "Дисциплина"},
    formula={"uz": "100 dan har bir jarima uchun 20 ayriladi (kechikish jarimasi hisoblanmaydi — u punktuallikda): "
                   "1 ta jarima → 80.",
             "ru": "100 минус 20 за каждый штраф месяца (штраф за опоздание не считается — он в пунктуальности): "
                   "1 штраф → 80."},
    permission="hr.payroll.view", money=True, collect=collect_fines, link="/payroll/adjustments"))
