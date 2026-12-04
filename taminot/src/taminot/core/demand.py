"""Дневные продажи товара.

Правило ТЗ, раздел «Ҳисоблаш қоидалари»:
  * база — среднее за последние 30 дней
  * если среднее за 14 дней выше 30-дневного в 1,2 раза и больше,
    берём 14-дневное: спрос вырос, старое среднее занижает заказ
  * если история длиннее 365 дней и прошлогодний тот же период выше
    в 1,15 раза и больше, берём прошлогодний: сезон

Проверки на числах — tests/test_core_math.py.

ОТКРЫТЫЙ ВОПРОС к заказчику (не включать без согласования).
ТЗ делит продажи на календарные дни окна. Но если товара не было на
складе часть дней, продавать его физически не могли, и среднее выходит
заниженным. Занижен спрос → меньше заказ → снова дефицит → спрос
занижается ещё сильнее. Петля, которая сама себя кормит.
Правильнее делить на дни, когда остаток был больше нуля. Параметр
stockout_days для этого уже принимается, но по умолчанию не влияет —
иначе приёмочные тесты разойдутся с engine-reference.js заказчика.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Optional

from .money import ZERO, Number, money, round_to

SPIKE_14D = Decimal("1.20")
SPIKE_YOY = Decimal("1.15")

BASIS_30D = "30d"
BASIS_14D = "14d"
BASIS_YOY = "yoy"


@dataclass(frozen=True)
class DailySales:
    """Результат расчёта. frozen — чтобы никто не правил постфактум."""
    value: Decimal          # штук в день
    basis: str              # "30d" | "14d" | "yoy"
    reason: str             # почему именно это основание, человеческим языком
    stockout_days: int = 0  # дней без товара в окне, справочно

    def __str__(self) -> str:
        return "{} шт/день ({})".format(self.value, self.reason)


def _avg(qty: Number, days: int, stockout_days: int = 0,
         adjust: bool = False) -> Decimal:
    """Среднее за окно. При adjust делим на дни, когда товар был в наличии."""
    effective = days - stockout_days if adjust else days
    if effective <= 0:
        return ZERO
    return money(qty) / Decimal(effective)


def daily_sales(qty_30d: Number,
                qty_14d: Number,
                qty_last_year: Optional[Number] = None,
                history_days: int = 0,
                stockout_days_30d: int = 0,
                stockout_days_14d: int = 0,
                adjust_for_stockout: bool = False,
                places: int = 2) -> DailySales:
    """Дневные продажи и основание выбора.

    qty_* — сколько штук продано за окно.
    history_days — сколько дней истории есть по товару вообще.
    adjust_for_stockout — включает поправку из ОТКРЫТОГО ВОПРОСА выше.
                          По умолчанию выключена, см. докстринг модуля.

    Округление одно и в конце, до places знаков.
    """
    avg30 = _avg(qty_30d, 30, stockout_days_30d, adjust_for_stockout)
    avg14 = _avg(qty_14d, 14, stockout_days_14d, adjust_for_stockout)

    value, basis, reason = avg30, BASIS_30D, "среднее за 30 дней"

    if avg30 > ZERO and avg14 >= avg30 * SPIKE_14D:
        value, basis = avg14, BASIS_14D
        reason = "за последние 14 дней продаётся в {} раза быстрее".format(
            round_to(avg14 / avg30, 2))
    elif avg30 == ZERO and avg14 > ZERO:
        # За 30 дней ноль, за 14 что-то есть — товар только появился.
        value, basis, reason = avg14, BASIS_14D, "товар новый, считаем по 14 дням"

    if qty_last_year is not None and history_days > 365:
        avg_yoy = _avg(qty_last_year, 30)
        if value > ZERO and avg_yoy >= value * SPIKE_YOY:
            ratio = round_to(avg_yoy / value, 2)
            value, basis = avg_yoy, BASIS_YOY
            reason = "год назад в это время продавалось в {} раза больше, сезон".format(ratio)

    return DailySales(
        value=round_to(value, places),
        basis=basis,
        reason=reason,
        stockout_days=stockout_days_30d,
    )
