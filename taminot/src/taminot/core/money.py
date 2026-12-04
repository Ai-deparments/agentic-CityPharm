"""Деньги. Никаких float — только Decimal.

Почему это важно, а не педантизм:

    >>> 0.1 + 0.2 == 0.3
    False

Float хранит числа двоичной дробью, и 0,1 в ней непредставима точно.
На одной операции ошибка незаметна, на сотне строк продаж она копится.
Складывая 369 строк по 889 000 сум во float, легко получить расхождение
в несколько сум — а потом объяснять директору, почему в отчёте
300 600 000, а в кассе 300 599 998.

Decimal считает в десятичной системе, как человек на бумаге. Складывая
суммы в сумах, ошибки не будет вообще — ни на один сум.

Правила модуля:
  * любая сумма входит через money() и дальше живёт как Decimal
  * округление одно — ROUND_HALF_UP, как в бухгалтерии
  * округляем в конце, а не на каждом шаге
  * курс берётся на дату операции, не сегодняшний
"""
from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP, getcontext
from typing import Dict, Optional, Union

# 28 знаков с запасом: годовой оборот в сумах это 10–11 цифр.
getcontext().prec = 28

Number = Union[int, float, str, Decimal, None]

# Курс для приёмочных тестов ТЗ, дата расчёта 12.10.2026.
ACCEPTANCE_FX_RATE = Decimal("12700")

ZERO = Decimal("0")


def money(value: Number) -> Decimal:
    """Превратить что угодно в сумму.

    float принимается, но сразу переводится через str — иначе
    Decimal(0.1) даст 0.1000000000000000055511151231257827.
    """
    if value is None or value == "":
        return ZERO
    if isinstance(value, Decimal):
        return value
    if isinstance(value, float):
        d = Decimal(str(value))
        return d if d.is_finite() else ZERO
    if isinstance(value, int):
        return Decimal(value)
    # «1 200,5», «1\u00a0200» и «1,234.5» — тоже числа: раньше всё, кроме
    # обычного пробела и одной запятой, молча становилось нулём.
    t = str(value).strip()
    for sp in (" ", "\u00a0", "\u202f", "\t"):
        t = t.replace(sp, "")
    t = t.replace(",", "") if "," in t and "." in t else t.replace(",", ".")
    try:
        d = Decimal(t)
    except Exception:
        return ZERO
    return d if d.is_finite() else ZERO


def to_som(value: Number) -> Decimal:
    """Округлить до целого сума. Дробных сумов не бывает."""
    return money(value).quantize(Decimal("1"), rounding=ROUND_HALF_UP)


def round_to(value: Number, places: int = 2) -> Decimal:
    """Округлить до нужного знака. Для долей и процентов."""
    exp = Decimal(1).scaleb(-places)
    return money(value).quantize(exp, rounding=ROUND_HALF_UP)


def pct(part: Number, whole: Number, places: int = 1) -> Decimal:
    """Процент от целого. При нулевом знаменателе — ноль, а не падение."""
    w = money(whole)
    if w == ZERO:
        return ZERO
    return round_to(money(part) * Decimal(100) / w, places)


def convert(amount: Number, rate_on_date: Number) -> Decimal:
    """Перевести в сумы по курсу НА ДАТУ ОПЕРАЦИИ.

    Сегодняшним курсом исторические суммы пересчитывать нельзя: закупка
    в феврале по 12 000 и в октябре по 12 700 — разные деньги, и сравнение
    цен поедет, если это не учесть.
    """
    return to_som(money(amount) * money(rate_on_date))


def rate_for_date(rates: Dict[str, Number], date: str,
                  default: Optional[Number] = None) -> Decimal:
    """Курс, действовавший на дату.

    rates: {"ГГГГ-ММ-ДД": курс}. Берётся последняя дата, не превышающая
    искомую. Если такой нет — default; нет и его — это ошибка, а не повод
    молча подставить единицу.
    """
    applicable = [d for d in rates if d <= date]
    if applicable:
        return money(rates[max(applicable)])
    if default is not None:
        return money(default)
    raise ValueError("нет курса на дату " + date + " и не задан запасной")


def fmt(value: Number) -> str:
    """Сумма для человека: 300 600 000 вместо 300600000."""
    v = to_som(value)
    sign = "-" if v < 0 else ""
    return sign + "{:,}".format(abs(v)).replace(",", " ")


def fmt_mln(value: Number, places: int = 1) -> str:
    """Сумма в миллионах, как в ТЗ: «81,0 млн»."""
    v = round_to(money(value) / Decimal(1000000), places)
    return "{}".format(v).replace(".", ",") + " млн"


def plural(n, one: str, few: str, many: str) -> str:
    """Склонение после числа: 1 товар, 2 товара, 5 товаров.

    Без этого отчёт читается как машинный перевод: «2 товаров
    кончаются», «153 позиций не продавались». Директор это видит.
    """
    k = abs(int(money(n)))
    if k % 10 == 1 and k % 100 != 11:
        return one
    if 2 <= k % 10 <= 4 and not (12 <= k % 100 <= 14):
        return few
    return many


def qty(value: Number) -> str:
    """Количество без хвостового нуля: 3, а не 3.0; 2,5 остаётся 2,5."""
    d = round_to(value, 2).normalize()
    if d == d.to_integral_value():
        return str(int(d))
    return str(d).replace(".", ",")


def days(value: Number) -> str:
    """Дни с одним знаком: «17,0», а не «17.02» — последнее читается
    как дата 17 февраля."""
    return str(round_to(value, 1)).replace(".", ",")


def uz_units(s: str) -> str:
    """Те же цифры, единицы по-узбекски: «4,87 млрд» → «4,87 mlrd».
    Число не трогаем — только слово после него (закон 9)."""
    return (s.replace(" млрд", " mlrd").replace(" млн", " mln")
             .replace(" сум", " soʻm"))


def fmt_auto(value: Number) -> str:
    """Сумма в удобных единицах: миллиарды, миллионы или просто сумы.

    Единицу выбираем по уже округлённому числу. Иначе 999 999 999,6
    печаталось «1000,0 млн», а 999 999,5 — «1 000 000 сум»: граница
    стояла до округления, а цифра — после.
    """
    v = to_som(value)
    if abs(round_to(v / Decimal(1000000), 1)) >= Decimal(1000):
        return str(round_to(v / Decimal(1000000000), 2)).replace(".", ",") + " млрд"
    if abs(v) >= Decimal(1000000):
        return fmt_mln(v)
    return fmt(v) + " сум"
