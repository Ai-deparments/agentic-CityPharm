"""Oylik (salary): the person's row of the month's payroll sheet (Ish haqi → Xodimlar ish haqi), the same numbers the
sheet shows — its own `compute`, a closed month from its snapshot.

Score = (salary by attendance + bonus) ÷ the salary due for the days they were employed, at most 100: what the person
kept of it after the deduction for absent days, raised by a bonus (someone hired mid-month is not marked down for the
days before they came). The KPI percent is a payroll setting, not a result: shown, not scored. No salary
set → no data. Payroll data: hr.payroll.view only."""

from __future__ import annotations

from typing import Dict

from hrapp.apps.hr.payroll import sheet

from ..registry import NO_DATA, OK, Axis, Context, Result, fact, pct, register


def collect_salary(ctx: Context) -> Dict[int, Result]:
    wanted = set(ctx.ids)
    closed = sheet._month_row(ctx.month)
    if closed is not None and closed.status == sheet.SheetMonthStatus.CLOSED:
        inputs, custom, _hidden, _closed = sheet.state_of(ctx.month)       # the snapshot, as the sheet shows it
    else:                                                                   # open: only the people asked, same rules
        inputs = sheet.build_inputs(ctx.month, people=ctx.people)
        custom = sheet.scoped(list(sheet.config().custom_columns), ctx.month)
    mine = [i for i in inputs if i["employeeId"] in wanted]
    employed = {i["employeeId"]: i.get("employedDays") for i in mine}
    rows = {r["employeeId"]: dict(r, _employed=employed.get(r["employeeId"])) for r in sheet.compute(mine, custom)}
    out: Dict[int, Result] = {}
    for emp_id in ctx.ids:
        r = rows.get(emp_id)
        v = r["values"] if r else {}
        oklad = int(v.get("oklad") or 0)
        if r is None or oklad <= 0:
            out[emp_id] = Result(NO_DATA, note={"uz": "Oklad kiritilmagan", "ru": "Оклад не указан"})
            continue
        facts = [fact("oklad", "Oklad", "Оклад", oklad, "money"),
                 fact("ushlanma", "Davomat ushlanmasi", "Удержано за пропуски", int(v.get("ushlanma") or 0), "money"),
                 fact("bonus", "Bonus", "Бонус", int(v.get("bonus") or 0), "money"),
                 fact("kpi", "KPI", "KPI", int(v.get("kpi") or 0), "money"),
                 fact("qolga", "Qoʻlga (jami)", "На руки (итого)", int(v.get("qolga") or 0), "money")]
        if r.get("noAttendance"):
            facts.append(fact("noAttendance", "Davomat", "Посещаемость", "not_kept", "text"))
        ish_kuni = int(v.get("ish_kuni") or 0)
        employed = r.get("_employed")
        due = oklad if not ish_kuni or employed is None else round(oklad * min(employed, ish_kuni) / ish_kuni)
        if due <= 0:
            out[emp_id] = Result(NO_DATA, facts=facts, note={"uz": "Bu oy ishlagan kuni yoʻq", "ru": "В этом месяце не работал"})
            continue
        if due != oklad:
            facts.insert(1, fact("due", "Shu oy uchun oklad", "Оклад за отработанный период", due, "money"))
        kept = int(v.get("oklad_davomat") or 0) + int(v.get("bonus") or 0)
        out[emp_id] = Result(OK, pct(kept, due), facts)
    return out


register(Axis(
    key="oylik", module="payroll",
    label={"uz": "Oylik", "ru": "Зарплата"},
    formula={"uz": "(Davomat boʻyicha oklad + bonus) ÷ ishlagan kunlari uchun oklad, 100 dan oshmaydi: oklad 6 000 000, ushlanma 300 000 → 95.",
             "ru": "(Оклад по посещаемости + бонус) ÷ оклад за отработанный период, не больше 100: оклад 6 000 000, удержано 300 000 → 95."},
    permission="hr.payroll.view", money=True, collect=collect_salary, link="/payroll/employee?month={month}"))
