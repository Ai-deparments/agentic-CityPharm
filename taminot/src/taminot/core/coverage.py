"""На сколько дней хватит остатка и есть ли риск остаться без товара.

Правила ТЗ:
    дней хватит = остаток / дневные продажи
    риск        = дней хватит < срок доставки + страховой запас

Пример: 80 упаковок / 18,67 в день = 4,3 дня (tests/test_core_math.py).

Дни без товара — это дни до прихода поставки, когда полка пустая:
срок доставки минус «хватит на». Страховой запас в них не входит: это
запас на случай опоздания, а не дни без товара. Пример ТЗ: хватит на
3,45 дня, везут 21 — «дыра примерно 17 дней». Раньше к ним прибавлялись
и страховые дни, и потеря прибыли завышалась (ревью 24.10). Риск
по-прежнему — меньше, чем срок плюс запас: заказывать надо и тогда,
когда до прихода дотянем, но без запаса.

Отрицательный остаток в учёте (продали раньше, чем оприходовали) для
дней считаем нулём: меньше нуля на полке не бывает. Заказ по формуле
ТЗ берёт остаток как есть и закрывает и этот минус (core/order.py).

Отдельный случай, про который ТЗ молчит: продаж ноль. Делить нельзя,
а «хватит навсегда» — неправильный ответ. Товар, который не продаётся,
это не изобилие, а замороженные деньги. Возвращаем None и отдельный
признак, чтобы такие позиции ушли в разбор мёртвого стока, а не в заказ.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Optional

from .money import ZERO, Number, money, round_to


@dataclass(frozen=True)
class Coverage:
    days_left: Optional[Decimal]   # None, если продаж нет
    at_risk: bool
    empty_days: Decimal            # сколько дней до прихода полка пустая, без запаса
    no_sales: bool                 # продаж ноль — повод смотреть мёртвый сток
    reason: str

    def __str__(self) -> str:
        if self.no_sales:
            return "не продаётся"
        return "хватит на {} дн.".format(self.days_left)


def days_until_empty(stock: Number, daily: Number,
                     places: int = 2) -> Optional[Decimal]:
    """Сколько дней хватит. None, если продаж нет — делить не на что."""
    d = money(daily)
    if d <= ZERO:
        return None
    return round_to(money(stock) / d, places)


def is_at_risk(days_left: Optional[Number], lead_days: int,
               safety_days: int) -> bool:
    """Риск, если остатка не хватает до прихода следующей поставки.

    Продаж нет — значит и риска остаться без товара нет.
    """
    if days_left is None:
        return False
    return money(days_left) < Decimal(lead_days + safety_days)


def coverage(stock: Number, daily: Number, lead_days: int,
             safety_days: int, places: int = 2) -> Coverage:
    """Полная картина по одной позиции."""
    d = money(daily)
    if d <= ZERO:
        return Coverage(
            days_left=None, at_risk=False, empty_days=ZERO, no_sales=True,
            reason="продаж нет, считать нечего — смотреть в мёртвом стоке",
        )

    raw = max(money(stock), ZERO) / d
    left = round_to(raw, places)
    need = Decimal(lead_days + safety_days)
    # Риск — по точному числу, а не по округлённому для показа: 10,995
    # дня при сроке 11 округлялись до «11,00», товар выпадал из заказа,
    # а в «скоро кончится» (jobs/zakazy.py считает без округления) не
    # попадал тоже — заказ откладывался на день.
    risk = raw < need
    # Дни без товара — тоже от точного числа, округление одно, в конце.
    # Только до прихода: страховые дни — запас, а не пустая полка.
    empty = max(round_to(Decimal(lead_days) - raw, places), ZERO) if risk else ZERO

    if empty > ZERO:
        reason = ("хватит на {} дн., а поставка идёт {} дн. — "
                  "около {} дн. без товара").format(left, lead_days, empty)
    elif risk:
        reason = ("хватит на {} дн., поставка за {} дн. успевает, "
                  "но без запаса на {} дн.").format(left, lead_days, safety_days)
    else:
        reason = "хватит на {} дн., поставка успевает".format(left)

    return Coverage(days_left=left, at_risk=risk, empty_days=empty,
                    no_sales=False, reason=reason)
