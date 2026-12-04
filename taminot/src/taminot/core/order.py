"""Сколько заказать.

Правило ТЗ:
    объём = дневные продажи × (срок доставки + страховой запас
            + период покрытия) − текущий остаток, округление ВВЕРХ

Округление вверх принципиально: заказать 386,4 мешка нельзя, а округлив
вниз до 386, на 0,4 мешка не хватит — примерно полдня дефицита. Лишний
мешок дешевле пустой полки.

Проверки на числах — tests/test_core_math.py.

Два случая, которых в ТЗ нет, но на реальных данных они будут:
  * остатка уже больше, чем нужно на весь период — заказывать нечего,
    возвращаем 0, а не отрицательное число
  * минимальная партия поставщика: если он возит коробками по 20,
    просить 7 штук бессмысленно
  * товар уже в пути: одобренный, но не пришедший заказ. Без него
    агент на следующее утро предложил бы заказать то же самое второй
    раз. Так считают все ERP (ERPNext «прогнозный остаток», DDMRP
    «net flow»): остаток + в пути. В ТЗ этого нет, но на демо-файлах
    в пути ноль, и числа тестов не меняются.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, ROUND_CEILING
from typing import Optional

from .money import ZERO, Number, money, round_to

# Сроки по умолчанию, когда настройку не передали. Те же, что в
# config/settings.default.yaml — расходиться им не даёт тест
# test_default_terms_match_settings. Раньше в разных местах стояли 21/3/14
# (срок дистрибьютора первого клиента) и 7/4/14, и один и тот же расчёт
# без настройки давал разные заказы на дашборде, в мажлисе и в бланке.
LEAD_DAYS, SAFETY_DAYS, COVER_AFTER_DAYS = 7, 4, 14


def terms(cfg) -> tuple:
    """(срок доставки, страховой запас, покрытие после прихода) из настроек."""
    cfg = cfg or {}
    return (int(cfg.get("lead_days", LEAD_DAYS)), int(cfg.get("safety_days", SAFETY_DAYS)),
            int(cfg.get("cover_after_days", COVER_AFTER_DAYS)))


@dataclass(frozen=True)
class OrderQty:
    qty: int                 # сколько заказать, штук
    need_total: Decimal      # сколько нужно на весь период
    cover_days: int          # на сколько дней считали
    rounded_up_by: Decimal   # сколько добавило округление вверх
    min_batch_applied: bool  # пришлось ли догонять до минимальной партии
    reason: str

    def __str__(self) -> str:
        return "{} шт".format(self.qty)


def order_qty(daily: Number, lead_days: int, safety_days: int,
              cover_after_days: int, stock: Number,
              min_batch: Optional[int] = None,
              in_transit: Number = 0) -> OrderQty:
    """Объём заказа по формуле ТЗ.

    daily            — дневные продажи, из demand.daily_sales()
    lead_days        — срок доставки
    safety_days      — страховой запас
    cover_after_days — на сколько дней вперёд закрываемся после прихода
    stock            — текущий остаток
    min_batch        — минимальная партия поставщика, если есть
    in_transit       — уже заказано и ещё не пришло
    """
    d = money(daily)
    cover = lead_days + safety_days + cover_after_days
    need = d * Decimal(cover)
    way = money(in_transit)
    raw = need - money(stock) - way

    if raw <= ZERO:
        reason = ("остатка хватает на все {} дн., заказывать не нужно".format(cover)
                  if way == ZERO else
                  "с учётом {} шт в пути хватает на все {} дн., заказывать не нужно"
                  .format(way, cover))
        return OrderQty(
            qty=0, need_total=round_to(need, 2), cover_days=cover,
            rounded_up_by=ZERO, min_batch_applied=False, reason=reason,
        )

    # Округление вверх до целой штуки.
    up = raw.quantize(Decimal("1"), rounding=ROUND_CEILING)
    added = round_to(up - raw, 2)
    qty = int(up)
    min_applied = False

    if min_batch and qty < min_batch:
        qty = int(min_batch)
        min_applied = True

    if min_applied:
        reason = "нужно {} шт, но поставщик возит партиями по {} — берём {}".format(
            int(up), min_batch, qty)
    elif way > ZERO:
        reason = "на {} дн. нужно {} шт, на складе {}, в пути {} — заказываем {}".format(
            cover, round_to(need, 1), money(stock), way, qty)
    else:
        reason = "на {} дн. нужно {} шт, на складе {} — заказываем {}".format(
            cover, round_to(need, 1), money(stock), qty)

    return OrderQty(qty=qty, need_total=round_to(need, 2), cover_days=cover,
                    rounded_up_by=added, min_batch_applied=min_applied,
                    reason=reason)
