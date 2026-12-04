"""Тесты верификатора чисел.

Защита от сочинённых чисел: любая сумма, выведенная по тексту, а не
расчётом, выглядит правдоподобно и глазами не ловится.

Чего эти тесты НЕ проверяют: что число стоит у правильного товара.
Перестановка значений между позициями верификатор пройдёт.

Тест 17 ТЗ: число, которого нет в расчёте, заменяет текст шаблоном.
"""
from __future__ import annotations

import pathlib
import sys
from decimal import Decimal

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from taminot.render import verify  # noqa: E402


def test_clean_text_passes():
    ok, bad = verify.verify("Заказать 387 мешков на 32,6 млн",
                            [387, Decimal("32600000")])
    assert ok, bad


def test_invented_number_caught():
    """Тест 17 ТЗ: «19 кун» в тексте, которого нет в расчёте."""
    ok, bad = verify.verify("Хватит на 19 кун", [Decimal("4.3")])
    assert not ok
    assert Decimal("19") in bad


def test_millions_match_full_sum():
    """«81,0 млн» должно сойтись с 81 034 500."""
    ok, _ = verify.verify("Заказ на 81,0 млн", [Decimal("81034500")])
    assert ok


def test_dates_and_times_ignored():
    ok, bad = verify.verify("Остатки на 2026-10-17, отчёт в 08:05", [])
    assert ok, bad


def test_negative_numbers_are_signed():
    """Минус обязан учитываться: −59 000 это не 59 000.

    Поймано на живых данных: прибыль убыточных позиций отрицательная,
    и без знака верификатор считал её чужим числом.
    """
    ok, _ = verify.verify("Прибыль -59 000", [Decimal("-59000")])
    assert ok
    ok2, _ = verify.verify("Прибыль -59 000", [Decimal("59000")])
    assert not ok2


def test_product_names_are_masked():
    """Цифры внутри названия товара не проверяются.

    «Nurofen Case 4 for Nurofen 200 mg» содержит 4 и 16, и это не
    посчитанные величины. Без маскировки верификатор ругался на
    собственные отчёты.
    """
    text = "Nurofen Case 4 for Nurofen 200 mg — 2 шт"
    ok_without, _ = verify.verify(text, [Decimal("2")])
    assert not ok_without
    ok_with, _ = verify.verify(text, [Decimal("2")],
                               ignore=["Nurofen Case 4 for Nurofen 200 mg"])
    assert ok_with


def test_safe_text_falls_back():
    out = verify.safe_text("Хватит на 19 кун", [Decimal("4.3")], "Шаблон.")
    assert out.startswith("Шаблон.")
    assert "которых нет в расчёте" in out


def test_safe_text_keeps_good_text():
    good = "Хватит на 4,3 дня"
    assert verify.safe_text(good, [Decimal("4.3")], "Шаблон.") == good


def test_tolerance_allows_rounding():
    """Округление до одного знака ошибкой не считается."""
    ok, _ = verify.verify("4,3 дня", [Decimal("4.28")])
    assert ok


def test_deterministic():
    """Одинаковый вход — одинаковый вердикт, сто раз подряд."""
    text = "Заказ 387 шт на 32,6 млн, хватит на 4,3 дня"
    nums = [387, Decimal("32600000"), Decimal("4.3")]
    first = verify.verify(text, nums)
    for _ in range(100):
        assert verify.verify(text, nums) == first
