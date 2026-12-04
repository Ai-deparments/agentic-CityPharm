"""Срочная часть заказа и упущенная прибыль.

Правила ТЗ:
    упущенная прибыль = пустые дни × дневные продажи × (цена − себестоимость)
    срочную часть рекомендуем, если сохранённая прибыль больше переплаты

Формул разбивки в ТЗ словами нет — есть только ожидаемые числа в тестах
9 и 10. Восстановил из них и проверил арифметикой:

    срочная часть   = daily × (срок основного − срок быстрого + запас), вверх
                      5,21 × (21 − 7 + 3) = 88,57 → 89     ✓ тест 9
    основная часть  = общий объём − срочная
                      181 − 89 = 92                        ✓ тест 9
    сохранено штук  = (срок основного − срок быстрого) × daily
                      14 × 5,21 = 72,94 → 73               ✓ тест 10
    переплата       = срочная часть × разница цен
                      89 × 55 500 = 4,94 млн               ✓ тест 10
    сохранённая прибыль = сохранено штук × маржа
                      73 × 191 900 = 14,0 млн              ✓ тест 10
    вывод           = сохранённая прибыль > переплата → да ✓ тест 10

Если остатка хватает до прихода основного поставщика, быстрый не
предлагается — риска нет.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, ROUND_CEILING
from typing import Optional

from .money import ZERO, Number, fmt_mln, money, round_to


@dataclass(frozen=True)
class UrgentSplit:
    """Разбивка заказа между быстрым и основным поставщиком."""
    fast_qty: int
    main_qty: int
    saved_units: Decimal        # сколько штук успеем продать благодаря срочной части
    overpay: Decimal            # во сколько обойдётся срочность, сум
    saved_profit: Decimal       # сколько прибыли спасаем, сум
    recommend: bool
    reason: str

    def __str__(self) -> str:
        if not self.recommend:
            return "срочная часть не нужна"
        return "{} срочно + {} обычным путём".format(self.fast_qty, self.main_qty)


def lost_profit(empty_days: Number, daily: Number, margin_per_unit: Number) -> Decimal:
    """Упущенная прибыль за дни без товара.

    Это не «недополученная выручка», а именно прибыль: клиент ушёл,
    и мы не заработали маржу на каждой непроданной штуке.

    Маржа ноль или минус — потери нет: непроданная штука в минус денег
    не отнимает, а бережёт. Раньше выходило «потеряем −1,9 млн», и
    такая строка ещё и уменьшала общий итог «потеряем».
    """
    margin = money(margin_per_unit)
    if margin <= ZERO:
        return ZERO
    units = money(empty_days) * money(daily)
    return round_to(units * margin, 0)


def split_urgent(total_qty: int,
                 daily: Number,
                 fast_lead: int,
                 main_lead: int,
                 safety_days: int,
                 fast_price: Number,
                 main_price: Number,
                 margin_per_unit: Number,
                 at_risk: bool = True) -> UrgentSplit:
    """Разделить заказ между быстрым и основным поставщиком.

    total_qty       — весь объём заказа, из order.order_qty()
    daily           — дневные продажи
    fast_lead       — срок быстрого поставщика (например, импорт самолётом)
    main_lead       — срок основного (дистрибьютор)
    safety_days     — страховой запас
    fast_price      — цена быстрого за штуку, в сумах
    main_price      — цена основного за штуку, в сумах
    margin_per_unit — прибыль с одной проданной штуки
    at_risk         — есть ли вообще риск остаться без товара

    Нет риска или быстрый не быстрее основного — разбивка не нужна,
    весь объём идёт обычным путём (тест 11).
    """
    d = money(daily)
    gain_days = Decimal(main_lead - fast_lead)

    if not at_risk or gain_days <= ZERO or d <= ZERO:
        return UrgentSplit(
            fast_qty=0, main_qty=int(total_qty), saved_units=ZERO,
            overpay=ZERO, saved_profit=ZERO, recommend=False,
            reason="риска нет, успеваем обычной поставкой",
        )

    # Срочная часть закрывает разрыв до прихода основной плюс запас.
    fast_raw = d * (gain_days + Decimal(safety_days))
    fast_qty = int(fast_raw.quantize(Decimal("1"), rounding=ROUND_CEILING))
    fast_qty = min(fast_qty, int(total_qty))
    main_qty = int(total_qty) - fast_qty

    # Сколько штук успеем продать за выигранные дни.
    saved_units = round_to(gain_days * d, 2)

    diff = money(fast_price) - money(main_price)
    overpay = round_to(Decimal(fast_qty) * diff, 0) if diff > ZERO else ZERO
    saved_profit = lost_profit(gain_days, d, margin_per_unit)

    recommend = saved_profit > overpay

    if recommend:
        reason = ("берём {} шт у быстрого поставщика — переплатим {}, "
                  "зато не потеряем {} прибыли").format(
            fast_qty, fmt_mln(overpay), fmt_mln(saved_profit))
    else:
        reason = ("срочность не окупается: переплата {} против {} спасённой "
                  "прибыли — ждём обычную поставку").format(
            fmt_mln(overpay), fmt_mln(saved_profit))

    return UrgentSplit(fast_qty=fast_qty, main_qty=main_qty,
                       saved_units=saved_units, overpay=overpay,
                       saved_profit=saved_profit, recommend=recommend,
                       reason=reason)
