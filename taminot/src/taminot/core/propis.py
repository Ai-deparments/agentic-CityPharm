"""Сумма прописью, по-русски и по-узбекски. Нужна накладной, больше нигде.

Importers: src/taminot/render/document.py

Официальный документ без суммы прописью подписывать не станут: цифру
можно дорисовать, слово — нет. Поэтому это часть документа, а не
украшение.

Числа сюда приходят уже посчитанными (Decimal из money.py); модуль
ничего не складывает, только читает вслух — закон 9 не нарушается.
"""
from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP
from typing import Tuple

ONES_M = ("", "один", "два", "три", "четыре", "пять", "шесть",
          "семь", "восемь", "девять")
ONES_F = ("", "одна", "две", "три", "четыре", "пять", "шесть",
          "семь", "восемь", "девять")
TEENS = ("десять", "одиннадцать", "двенадцать", "тринадцать",
         "четырнадцать", "пятнадцать", "шестнадцать", "семнадцать",
         "восемнадцать", "девятнадцать")
TENS = ("", "", "двадцать", "тридцать", "сорок", "пятьдесят",
        "шестьдесят", "семьдесят", "восемьдесят", "девяносто")
HUNDREDS = ("", "сто", "двести", "триста", "четыреста", "пятьсот",
            "шестьсот", "семьсот", "восемьсот", "девятьсот")

# разряд: (формы слова, женский ли род числительного в нём)
SCALES: Tuple[Tuple[Tuple[str, str, str], bool], ...] = (
    (("", "", ""), False),                            # единицы
    (("тысяча", "тысячи", "тысяч"), True),
    (("миллион", "миллиона", "миллионов"), False),
    (("миллиард", "миллиарда", "миллиардов"), False),
    (("триллион", "триллиона", "триллионов"), False),
)


def _plural(n: int, one: str, few: str, many: str) -> str:
    if n % 100 in (11, 12, 13, 14):
        return many
    tail = n % 10
    if tail == 1:
        return one
    if tail in (2, 3, 4):
        return few
    return many


def _triple(n: int, female: bool) -> str:
    """Читает группу из трёх цифр: 345 → «триста сорок пять»."""
    out = []
    if n >= 100:
        out.append(HUNDREDS[n // 100])
        n %= 100
    if 10 <= n <= 19:
        out.append(TEENS[n - 10])
        n = 0
    elif n >= 20:
        out.append(TENS[n // 10])
        n %= 10
    if n:
        out.append((ONES_F if female else ONES_M)[n])
    return " ".join(out)


def words(n: int) -> str:
    """Целое число словами. 1 234 567 → «один миллион двести…»."""
    n = int(n)
    if n == 0:
        return "ноль"
    sign = "минус " if n < 0 else ""
    n = abs(n)
    asked = n

    groups = []
    while n:
        groups.append(n % 1000)
        n //= 1000

    if len(groups) > len(SCALES):
        raise ValueError("число больше триллионов не читаем: " + str(asked))

    parts = []
    for idx in range(len(groups) - 1, -1, -1):
        g = groups[idx]
        if not g:
            continue
        forms, female = SCALES[idx]
        parts.append(_triple(g, female))
        if forms[0]:
            parts.append(_plural(g, *forms))
    return sign + " ".join(p for p in parts if p)


def uzs(value) -> str:
    """Сумма в сумах прописью, как её пишут в документе.

    Тийины не пишем: в учёте все суммы целые, а дробная часть в
    накладной на сумы только путает подписывающего.

        >>> uzs(Decimal("398900000"))
        'Триста девяносто восемь миллионов девятьсот тысяч сум 00 тийин'
    """
    # Округление то же, что у цифр рядом (money.to_som): без него
    # 1000,50 прописью было «одна тысяча», а цифрами — 1 001.
    d = Decimal(value).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    whole = int(d)
    text = words(whole)
    text = text[:1].upper() + text[1:]
    # «сум» в узбекских документах не склоняется — так во всех
    # накладных Billz и в счетах-фактурах.
    return "{} сум 00 тийин".format(text)


# ─────────────────────── узбекская пропись ───────────────────────
#
# Устроена проще русской: у числительных нет рода и нет форм
# множественного числа, поэтому ни ONES_F, ни _plural здесь не нужны —
# разряд пишется одним словом как есть. 1 664 667 читается
# «bir million olti yuz oltmish to'rt ming olti yuz oltmish yetti».

BIR = ("", "bir", "ikki", "uch", "to'rt", "besh",
       "olti", "yetti", "sakkiz", "to'qqiz")
UN = ("", "o'n", "yigirma", "o'ttiz", "qirq", "ellik",
      "oltmish", "yetmish", "sakson", "to'qson")
RAZRYAD = ("", "ming", "million", "milliard", "trillion")


def _uch_uz(n: int) -> str:
    """Группа до 999 по-узбекски."""
    out = []
    if n >= 100:
        out.append(BIR[n // 100])
        out.append("yuz")
        n %= 100
    if n >= 10:
        out.append(UN[n // 10])
        n %= 10
    if n:
        out.append(BIR[n])
    return " ".join(x for x in out if x)


def words_uz(n: int) -> str:
    """Целое число словами по-узбекски."""
    n = int(n)
    if n == 0:
        return "nol"
    znak = "minus " if n < 0 else ""
    n = abs(n)

    gruppy = []
    while n:
        gruppy.append(n % 1000)
        n //= 1000
    if len(gruppy) > len(RAZRYAD):
        raise ValueError("число больше триллионов не читаем")

    chasti = []
    for idx in range(len(gruppy) - 1, -1, -1):
        g = gruppy[idx]
        if not g:
            continue
        # «bir ming», а не просто «ming»: в счёте на подпись единица
        # должна быть произнесена, иначе прочтение расходится с цифрой.
        chasti.append(_uch_uz(g))
        if RAZRYAD[idx]:
            chasti.append(RAZRYAD[idx])
    return znak + " ".join(x for x in chasti if x)


def uzs_uz(value) -> str:
    """Сумма прописью по-узбекски, как её пишут в счёте.

        >>> uzs_uz(Decimal("1664667"))
        "Bir million olti yuz oltmish to'rt ming olti yuz oltmish yetti so'm 00 tiyin"
    """
    d = Decimal(value).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    text = words_uz(int(d))
    text = text[:1].upper() + text[1:]
    return "{} so'm 00 tiyin".format(text)
