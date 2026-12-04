"""Что будет, если купить сейчас N штук товара X.

Importers: scripts/esli.py (ask.sh esli), tests/test_esli.py.

Вопрос 24.10: «что будет, если сейчас купить столько-то
товара, а потом не продать или продать». Один расчёт, несколько исходов
на одних и тех же числах:

  платим сейчас    N × закупочная цена
  продали всё      выручка N × цена продажи, прибыль N × (цена − закупка)
  продали часть    сколько штук продать, чтобы вернуть заплаченное
  не продали       деньги лежат в товаре; без продаж dead_days дней это
                   мёртвый сток — тот же порог, что в ask.sh dead
  когда продадим   по нынешнему темпу и если темп упадёт вдвое
  к рекомендации   сколько сверх заказа по формуле ТЗ и денег в этом
  к лучшей цене    переплата к самой дешёвой закупке за год

Партия приходит через lead_days и продаётся после того, что уже лежит и
едет: сначала уходит старый товар. Если старый кончится до прихода,
пустые дни до прихода не спасает никакое N — их потерю считаем
отдельно и в заслугу покупке не пишем.

Цена штуки — целые сумы (дробных сумов не бывает), сумма = цена ×
количество. Поэтому цена × количество всегда сходится с суммой до сума.
Дни округляются один раз, в конце.

Чего не знаем — не придумываем (закон 9): нет закупочной цены — нет
суммы и прибыли, нет цены продажи — нет выручки. Так и пишем в notes.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal, ROUND_CEILING
from typing import List, Optional

from .money import ZERO, Number, fmt, money, qty as q_fmt, round_to, to_som
from .order import order_qty

SLOW = Decimal("0.5")       # «если продажи упадут вдвое»


@dataclass(frozen=True)
class Esli:
    qty: Decimal                       # сколько покупаем
    buy_price: Optional[Decimal]       # закупка за штуку, целые сумы
    sell_price: Optional[Decimal]      # продажа за штуку, целые сумы
    pay: Optional[Decimal]             # платим сейчас
    revenue: Optional[Decimal]         # выручка, если продадим всё
    profit: Optional[Decimal]          # прибыль, если продадим всё
    margin: Optional[Decimal]          # прибыль с одной штуки
    breakeven_qty: Optional[Decimal]   # столько продать, чтобы вернуть pay
    daily: Decimal                     # темп продаж, штук в день
    have: Decimal                      # лежит + едет, без этой покупки
    empty_in: Optional[Decimal]        # через сколько дней кончится то, что есть
    arrive_in: int                     # партия придёт через столько дней
    empty_before_arrival: Decimal      # пустых дней до прихода
    lost_before_arrival: Optional[Decimal]  # прибыль за эти дни, покупка её не вернёт
    start_in: Optional[Decimal]        # с какого дня от сегодня продаётся наша партия
    sold_out_in: Optional[Decimal]     # через сколько дней от сегодня уйдёт вся партия
    sold_out_in_slow: Optional[Decimal]  # то же, если продажи упадут вдвое
    rec_qty: int                       # сколько заказать по формуле ТЗ
    extra_qty: Decimal                 # сверх рекомендации
    extra_money: Optional[Decimal]     # денег в этом лишнем
    short_qty: Decimal                 # недобор до рекомендации
    min_price: Optional[Decimal]       # самая дешёвая закупка за год
    overpay: Optional[Decimal]         # переплата к ней за всю партию
    dead_days: int
    no_sales: bool                     # за 30 дней не продано ни штуки
    notes: List[str] = field(default_factory=list)


def _price(v: Number) -> Optional[Decimal]:
    """Цена за штуку в целых сумах. Нет цены или она не больше нуля — None."""
    if v is None:
        return None
    p = to_som(v)
    return p if p > ZERO else None


def _up(v: Decimal, whole: bool) -> Decimal:
    """Вверх до целой штуки, у весового товара — до сотых."""
    return v.quantize(Decimal("1") if whole else Decimal("0.01"), rounding=ROUND_CEILING)


def kupit(qty: Number, buy_price: Number, sell_price: Number, stock: Number,
          daily: Number, lead_days: int, safety_days: int, cover_after_days: int,
          in_transit: Number = 0, min_price: Number = None,
          dead_days: int = 60, places: int = 1) -> Esli:
    """Исходы покупки qty штук сейчас.

    buy_price  — по скольку купим (последняя закупка или цена поставщика)
    sell_price — по скольку продаём (цена на карточке)
    stock      — остаток сейчас; отрицательный в учёте для сроков считаем
                 нулём, а заказ по формуле берёт как есть и закрывает минус
    daily      — дневные продажи из demand.daily_sales(), как в ask.sh order
    in_transit — уже заказано и едет: продаётся раньше нашей партии
    min_price  — самая дешёвая закупка за год, для переплаты
    """
    n = money(qty)
    if n <= ZERO:
        raise ValueError("сколько купить — больше нуля, получено {}".format(qty))
    whole = n == n.to_integral_value()
    notes: List[str] = []

    buy, sell = _price(buy_price), _price(sell_price)
    if buy is None:
        notes.append("закупочной цены нет — сколько заплатим и прибыль не посчитаны")
    if sell is None:
        notes.append("цены продажи нет — выручка и прибыль не посчитаны")

    stock_raw = money(stock)
    on_hand = max(stock_raw, ZERO)
    if stock_raw < ZERO:
        # Утренний заказ (jobs/analyze.py) закрывает минус: формула ТЗ
        # берёт остаток как есть. Раньше здесь заказ считался от нуля, и
        # «по формуле» выходило меньше, чем в утреннем заказе (ревью 24.10).
        notes.append("остаток в учёте отрицательный ({}) — по срокам считаю как ноль, "
                     "а заказ по формуле закрывает и этот минус".format(q_fmt(stock_raw)))
    way = max(money(in_transit), ZERO)
    have = on_hand + way
    d = max(money(daily), ZERO)

    pay = to_som(buy * n) if buy is not None else None
    revenue = to_som(sell * n) if sell is not None else None
    margin = sell - buy if buy is not None and sell is not None else None
    profit = revenue - pay if margin is not None else None

    breakeven = None
    if margin is not None:
        breakeven = _up(pay / sell, whole)
        if breakeven > n:
            # Сумма — как в остальных текстах, «100 000 сум», а не сырое
            # 100000. Ноль (копейки съело округление) не печатаем.
            notes.append("продаём дешевле, чем покупаем: даже продав всё, " + (
                "не вернём {} сум".format(fmt(-profit)) if profit < ZERO
                else "в плюс не выйдем"))

    lead = Decimal(lead_days)
    gap = ZERO
    empty_in = start = sold_out = sold_out_slow = None
    if d > ZERO:
        empty_in = have / d
        gap = max(lead - empty_in, ZERO)
        start = max(lead, empty_in)
        sold_out = start + n / d
        slow = d * SLOW
        sold_out_slow = max(lead, have / slow) + n / slow
    else:
        notes.append("за 30 дней не продано ни штуки: всё купленное ляжет на склад, "
                     "а {} дней без продаж — это мёртвый сток".format(dead_days))

    # Без товара прибыли нет только у того, что продаётся в плюс. Штука
    # в минус, которую не продали, денег не теряет, а бережёт.
    lost = None
    if margin is not None:
        lost = to_som(gap * d * margin) if margin > ZERO else ZERO

    rec = order_qty(d, lead_days, safety_days, cover_after_days, stock_raw,
                    in_transit=way).qty
    extra = max(n - Decimal(rec), ZERO)
    short = max(Decimal(rec) - n, ZERO)
    extra_money = to_som(buy * extra) if buy is not None else None

    lo = _price(min_price)
    overpay = None
    if buy is not None and lo is not None:
        overpay = to_som((buy - lo) * n) if buy > lo else ZERO

    r = lambda v: None if v is None else round_to(v, places)
    return Esli(qty=n, buy_price=buy, sell_price=sell, pay=pay, revenue=revenue,
                profit=profit, margin=margin, breakeven_qty=breakeven, daily=d,
                have=have, empty_in=r(empty_in), arrive_in=lead_days,
                empty_before_arrival=round_to(gap, places), lost_before_arrival=lost,
                start_in=r(start), sold_out_in=r(sold_out), sold_out_in_slow=r(sold_out_slow),
                rec_qty=rec, extra_qty=extra, extra_money=extra_money, short_qty=short,
                min_price=lo, overpay=overpay, dead_days=dead_days, no_sales=d == ZERO,
                notes=notes)
