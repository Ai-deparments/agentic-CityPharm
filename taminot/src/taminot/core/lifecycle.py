"""Путь заказа и правила вокруг него: кто подтверждает, что считается
«в пути», что делать при опоздании.

Importers: taminot.db.orders, tests.

Путь заказа:

    draft → approved → sent → confirmed → shipped → received → closed
      ↘ rejected       ↘ cancelled (из любого открытого шага)

    draft      — агент предложил, человек нажал «оформить заявку»
    approved   — подтвердил человек с правом на эту сумму (тест 15 ТЗ)
    sent       — снабженец отправил поставщику (сам, агент наружу не пишет)
    confirmed  — поставщик подтвердил: инвойс, PI
    shipped    — отгружено: накладная, AWB
    received   — пришло на склад: сам находится по приходам учёта
    closed     — разобрали расхождения, заказ закрыт

Шаги sent/confirmed/shipped — факты, а не решения: их отмечает агент,
когда снабженец перешлёт документ в группу. Шаг approved — решение о
деньгах, его ставит только человек кнопкой в Telegram (закон 5).

Так устроены все ERP, на которые я смотрел (Odoo, ERPNext, OpenBoxes,
frePPLe): система сама создаёт только первую ступень, дальше — человек
или факт прихода.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, ROUND_CEILING
from typing import Dict, Optional, Sequence

from .money import ZERO, Number, fmt_auto, money, round_to

STEPS = ("draft", "approved", "sent", "confirmed", "shipped", "received", "closed")
ALL = STEPS + ("rejected", "cancelled")

# Что уже заказано и ещё едет — вычитается из следующего заказа.
OPEN = ("approved", "sent", "confirmed", "shipped")

# Куда можно перейти. Назад нельзя: ошибся — отмени и оформи заново,
# иначе журнал перестаёт объяснять, что было на самом деле.
NEXT: Dict[str, tuple] = {
    "draft":     ("approved", "rejected", "cancelled"),
    "approved":  ("sent", "confirmed", "shipped", "received", "cancelled"),
    "sent":      ("confirmed", "shipped", "received", "cancelled"),
    "confirmed": ("shipped", "received", "cancelled"),
    "shipped":   ("received", "cancelled"),
    "received":  ("closed",),
    "closed":    (),
    "rejected":  (),
    "cancelled": (),
}

# Решения о деньгах — только кнопкой человека, не командой агента.
HUMAN_ONLY = ("approved", "rejected")

NAMES_RU = {
    "draft": "ждёт подтверждения", "approved": "подтверждён",
    "sent": "отправлен поставщику", "confirmed": "поставщик подтвердил",
    "shipped": "в дороге", "received": "пришёл", "closed": "закрыт",
    "rejected": "отклонён", "cancelled": "отменён",
}
NAMES_UZ = {
    "draft": "tasdiq kutmoqda", "approved": "tasdiqlandi",
    "sent": "yetkazib beruvchiga yuborildi", "confirmed": "yetkazib beruvchi tasdiqladi",
    "shipped": "yoʻlda", "received": "keldi", "closed": "yopildi",
    "rejected": "rad etildi", "cancelled": "bekor qilindi",
}


@dataclass(frozen=True)
class Verdict:
    ok: bool
    reason: str


def can_move(old: str, new: str) -> Verdict:
    if new not in ALL:
        return Verdict(False, "нет такого шага: {}".format(new))
    if old == new:
        return Verdict(False, "заказ уже в этом статусе — {}".format(NAMES_RU.get(old, old)))
    if new not in NEXT.get(old, ()):
        return Verdict(False, "из «{}» в «{}» перейти нельзя".format(
            NAMES_RU.get(old, old), NAMES_RU.get(new, new)))
    return Verdict(True, "")


def can_approve(role: Optional[str], amount: Number, big_order: Number,
                storekeeper_limit: Number, personal_limit: Number = 0) -> Verdict:
    """Может ли человек с этой ролью подтвердить заказ на эту сумму.

    Тест 15 ТЗ: кладовщик не подтверждает 81,0 млн, директор подтверждает.

    director    — любую сумму
    supply      — до личного лимита, если задан, иначе до big_order
    storekeeper — до storekeeper_limit
    accountant  — никогда: бухгалтер платит, а не заказывает
    Выше big_order — только директор, какой бы ни был личный лимит.
    """
    a, big = money(amount), money(big_order)
    if role == "director":
        return Verdict(True, "")
    if role not in ("supply", "storekeeper"):
        return Verdict(False, "подтверждать заказы может директор, снабженец или кладовщик")
    if a > big:
        return Verdict(False, "заказ больше {} — подтверждает только директор".format(fmt_auto(big)))
    if role == "storekeeper":
        lim = money(storekeeper_limit)
    else:
        lim = money(personal_limit) if money(personal_limit) > ZERO else big
    if a > lim:
        return Verdict(False, "ваш предел {} — этот заказ подтверждает директор".format(fmt_auto(lim)))
    return Verdict(True, "")


@dataclass(frozen=True)
class DelayCheck:
    left_at_arrival: Decimal     # сколько останется к опоздавшему приходу
    covered: bool                # хватит ли остатка на дни опоздания
    extra_qty: int               # сколько докупить, чтобы не простаивать
    alternative: Optional[Dict]  # у кого докупить, если не хватает
    reason: str


def delay_check(stock_at_due: Number, daily: Number, delay_days: int,
                alternatives: Sequence[Dict] = ()) -> DelayCheck:
    """Поставщик опаздывает: хватит ли того, что останется к сроку.

    stock_at_due — остаток на день, когда поставка должна была прийти
    alternatives — [{"name", "lead_days"}] — кто может довезти быстрее

    Пример: осталось 24, продаём 18,7 в день. Опоздание 1 день — останется
    5, докупать не нужно; 2 дня — уйдём в минус, предлагаем другого.
    """
    left = money(stock_at_due) - money(daily) * Decimal(delay_days)
    if left >= ZERO:
        return DelayCheck(round_to(left, 0), True, 0, None,
                          "к приходу останется {} — дополнительная закупка не нужна"
                          .format(round_to(left, 0)))
    gap = (-left).quantize(Decimal("1"), rounding=ROUND_CEILING)
    alt = None
    fits = [a for a in alternatives if a.get("lead_days") is not None
            and int(a["lead_days"]) < int(delay_days)]
    pool = fits or list(alternatives)
    if pool:
        alt = min(pool, key=lambda a: (int(a.get("lead_days") or 10 ** 6), str(a.get("name"))))
    reason = "не хватит {} шт на дни опоздания".format(int(gap))
    if alt:
        reason += " — докупить у «{}», везёт {} дн.".format(alt.get("name"), alt.get("lead_days"))
    return DelayCheck(round_to(left, 0), False, int(gap), alt, reason)
