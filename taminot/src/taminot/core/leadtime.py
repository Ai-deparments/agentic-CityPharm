"""Реальный срок поставки.

Правило ТЗ: по последним 10 заказам берётся самый длинный срок;
при менее чем 3 заказах — значение из настроек.

ОТКРЫТЫЙ ВОПРОС: максимум из 10 слишком консервативен — один аномальный
случай (праздники, болезнь) навсегда задирает оценку и вызывает
систематический перезаказ. Предложение: медиана или 80-й перцентиль,
а максимум показывать отдельно как «худший случай».

Поэтому здесь две функции. real_lead_time — ровно правило ТЗ, им
считается заказ. lead_time_stats — медиана, 80-й перцентиль и худший
случай для показа рядом: заказчик видит обе цифры и решает сам, пока
вопрос не закрыт. Так же делают коммерческие системы (срок как
распределение, а не одно число), но в расчёт без согласования не идёт.

Срок — это дни от одобрения заказа до прихода на склад. Даты берутся
из наших заказов (orders.approved_at → received_date), не из учёта:
в учёте заказ создаётся в момент приёмки, и срок там всегда ноль.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from typing import Iterable, List, Optional, Sequence


@dataclass(frozen=True)
class LeadStats:
    n: int                  # по скольким закрытым заказам
    p50: Optional[int]      # медиана — обычный срок
    p80: Optional[int]      # 4 из 5 поставок приходят не позже
    worst: Optional[int]    # самый долгий — то, что берёт ТЗ
    by_tz: int              # срок по правилу ТЗ (или из настроек)
    from_settings: bool     # истории мало, взяли из настроек


def _d(v) -> date:
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    return date.fromisoformat(str(v)[:10])


def durations(orders: Iterable, sample: int = 10) -> List[int]:
    """Сроки последних `sample` закрытых заказов, от свежих к старым.

    orders — словари с ключами ordered и received (дата или строка ISO)
    либо готовые числа дней. Заказ без даты прихода не закрыт и в срок
    не идёт. Отрицательный срок — ошибка в датах, его не берём.
    """
    rows = []
    for o in orders:
        if isinstance(o, (int, float)):
            rows.append((None, int(o)))
            continue
        if not o.get("received") or not o.get("ordered"):
            continue
        days = (_d(o["received"]) - _d(o["ordered"])).days
        if days >= 0:
            rows.append((_d(o["received"]), days))
    rows.sort(key=lambda r: r[0] or date.min, reverse=True)
    return [d for _, d in rows[:sample]]


def real_lead_time(orders, default_days: int, min_orders: int = 3,
                   sample: int = 10) -> int:
    """Срок по правилу ТЗ: максимум из последних `sample`, иначе настройка."""
    ds = durations(orders, sample)
    if len(ds) < min_orders:
        return int(default_days)
    return max(ds)


def _rank(sorted_days: Sequence[int], q: float) -> int:
    """Перцентиль по ближайшему рангу: всегда один из настоящих сроков,
    без интерполяции — «14,6 дня» поставщик не возит."""
    k = max(1, -(-int(q * 100) * len(sorted_days) // 100))   # ceil(q·n)
    return sorted_days[k - 1]


def lead_time_stats(orders, default_days: int, min_orders: int = 3,
                    sample: int = 10) -> LeadStats:
    ds = durations(orders, sample)
    by_tz = real_lead_time(orders, default_days, min_orders, sample)
    if not ds:
        return LeadStats(0, None, None, None, by_tz, True)
    s = sorted(ds)
    return LeadStats(len(s), _rank(s, 0.5), _rank(s, 0.8), s[-1], by_tz,
                     len(s) < min_orders)
