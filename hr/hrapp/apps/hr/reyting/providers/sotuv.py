"""Sotuv (sales): a person's sales of the month, from the sales file imported in payroll (Ish haqi → Qoidalar → Sotuv
importi: the seller matched to an employee by name, employee number or e-mail). The accounting system itself (1C or
another) is not connected: until a file is imported the axis says «ulanmagan / не подключено» — never 0, never in a
total — with the person's seller code (what the import matches them by) to put in that system's seller column.

Score = the person's sales ÷ the month's best seller's sales among the people the caller may see (never someone
outside their scope: a team lead's best is their team's best, and the place is in the team). Sales are money: hr.payroll.view only."""

from __future__ import annotations

from typing import Dict

from hrapp.apps.hr.payroll.models import SalesFigure

from ..registry import NO_DATA, NOT_CONNECTED, OK, Axis, Context, Result, fact, pct, register


def seller_code(person) -> str:
    """What the sales import matches a seller by besides the name and e-mail (payroll v2 `_employee_index`): the
    person's legacy id, else their id — the code to put in the accounting system's seller column."""
    return person.legacy_id or str(person.id)


def collect_sales(ctx: Context) -> Dict[int, Result]:
    codes = {p.id: seller_code(p) for p in ctx.people}
    if not SalesFigure.objects.exists():
        note = {"uz": "Sotuv tizimi ulanmagan: Ish haqi → Qoidalar → Sotuv importi orqali yuklang",
                "ru": "Учёт продаж не подключён: загрузите файл в Зарплата → Правила → Импорт продаж"}
        return {emp_id: Result(NOT_CONNECTED, facts=[fact("seller", "Sotuvchi kodi", "Код продавца", codes[emp_id], "text")],
                               note=note) for emp_id in ctx.ids}
    figures = SalesFigure.objects.filter(month=ctx.month)
    if ctx.scope is not None:
        figures = figures.filter(employee_id__in=ctx.scope)
    month = {e: a for e, a in figures.values_list("employee_id", "amount")}
    best = max(month.values(), default=0)
    ranked = sorted(month.values(), reverse=True)
    out: Dict[int, Result] = {}
    for emp_id in ctx.ids:
        amount = month.get(emp_id)
        code = fact("seller", "Sotuvchi kodi", "Код продавца", codes[emp_id], "text")
        if amount is None or best <= 0:
            out[emp_id] = Result(NO_DATA, facts=[code], note={"uz": "Bu oy sotuv yuklanmagan", "ru": "Продажи за месяц не загружены"})
            continue
        facts = [fact("amount", "Sotuv summasi", "Сумма продаж", amount // 100, "money"),
                 fact("place", "Oʻrni", "Место", f"{ranked.index(amount) + 1} / {len(ranked)}", "text"), code]
        out[emp_id] = Result(OK, pct(amount, best), facts)
    return out


register(Axis(
    key="sotuv", module="sales",
    label={"uz": "Sotuv", "ru": "Продажи"},
    formula={"uz": "Xodimning oylik sotuvi ÷ oyning eng yaxshi sotuvchisi (sizga koʻrinadiganlar ichida): 40 mln va 50 mln → 80.",
             "ru": "Продажи сотрудника за месяц ÷ лучший продавец месяца (среди видимых вам): 40 млн и 50 млн → 80."},
    permission="hr.payroll.view", money=True, collect=collect_sales, link="/payroll/rules"))
