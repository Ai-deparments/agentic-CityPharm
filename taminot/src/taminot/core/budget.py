"""Уложить заказ в бюджет.

Importers: taminot.web.pages, scripts/zakaz.py, tests.

В ТЗ бюджета нет, но у снабженца он есть всегда: денег на всё не
хватает, и вопрос «что взять первым» решается каждый раз в голове.
Так делают Lokad и Inventory Planner: строки ранжируются по тому,
сколько прибыли спасает каждый вложенный сум, и берутся сверху, пока
не кончатся деньги.

    ценность строки = упущенная прибыль / стоимость строки

Строку, которая целиком не влезает, берём частично — сколько штук
помещается в остаток денег: половина партии лучше пустой полки. Сколько
прибыли спасёт часть, не считаем — потери не делятся пропорционально
(первые штуки закрывают самые ранние пустые дни), и честнее сказать
«частично», чем подставить правдоподобное число (закон 9).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal, ROUND_FLOOR
from typing import Dict, List

from .money import ZERO, Number, money, round_to


@dataclass
class Fit:
    budget: Decimal
    take: List[Dict] = field(default_factory=list)    # строки с qty и cost, partial
    cut: List[Dict] = field(default_factory=list)     # не вошли совсем
    spent: Decimal = ZERO
    cut_cost: Decimal = ZERO
    cut_lost: Decimal = ZERO                           # потери по тому, что не вошло совсем
    partial: int = 0


def fit(rows: List[Dict], budget: Number) -> Fit:
    """rows — строки утреннего расчёта: order_qty, cost_total, lost_profit."""
    b = money(budget)
    out = Fit(budget=b)
    def worth(r):
        c = money(r["cost_total"])
        return (money(r["lost_profit"]) / c) if c > ZERO else Decimal(10 ** 9)
    left = b
    for r in sorted(rows, key=lambda r: (-worth(r), str(r.get("id")))):
        cost, q = money(r["cost_total"]), int(r["order_qty"])
        if q <= 0:
            continue
        if cost <= left:
            out.take.append(dict(r, take_qty=q, take_cost=cost, partial=False))
            left -= cost
            continue
        unit = cost / Decimal(q)
        k = int((left / unit).to_integral_value(rounding=ROUND_FLOOR)) if unit > ZERO else 0
        if k > 0:
            c = round_to(unit * k, 0)
            out.take.append(dict(r, take_qty=k, take_cost=c, partial=True))
            left -= c
            out.partial += 1
        else:
            out.cut.append(r)
            out.cut_cost += cost
            out.cut_lost += money(r["lost_profit"])
    out.spent = round_to(b - left, 0)
    out.cut_cost = round_to(out.cut_cost, 0)
    out.cut_lost = round_to(out.cut_lost, 0)
    return out
