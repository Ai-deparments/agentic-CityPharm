"""Тесты расчётного ядра: точность и воспроизводимость.

Отвечают на два вопроса:
  1. Не ошибается ли расчёт хотя бы на один сум?
  2. Даёт ли один и тот же вход один и тот же результат?

Второе проверяется не на глаз, а прогоном по сто раз с перемешиванием
входа: если где-то закралась зависимость от порядка словаря или
сортировка без устойчивого ключа, тест это поймает.

Запуск:  pytest tests/test_core_math.py -v
"""
from __future__ import annotations

import pathlib
import random
import sys
from decimal import Decimal

import pytest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from taminot.core import abc, coverage, demand, money, order, overpay, urgent  # noqa: E402


# ═══════════════════════ деньги: ни одного сума мимо ═══════════════════════

def test_float_problem_is_real():
    """Напоминание, зачем здесь Decimal."""
    assert 0.1 + 0.2 != 0.3
    assert money.money("0.1") + money.money("0.2") == money.money("0.3")


def test_sum_of_many_rows_is_exact():
    """369 строк — ровно, без дрейфа. Тот самый случай «ни на 1 сум».

    Ожидаемое значение здесь посчитано самим Decimal, а не в уме:
    первая версия теста содержала 328 042 121,77 — я ошибся на тысячу,
    складывая в голове. Код оказался прав, тест был неправ.
    """
    rows = [money.money("889000.33") for _ in range(369)]
    total = sum(rows, money.ZERO)
    assert total == Decimal("889000.33") * 369
    assert total == Decimal("328041121.77")
    assert money.to_som(total) == Decimal("328041122")


def test_float_input_does_not_poison():
    """Даже если данные пришли float, в Decimal они входят чисто."""
    assert money.money(0.1) == Decimal("0.1")
    assert money.money(889000.5) == Decimal("889000.5")


def test_rounding_half_up():
    """0,5 всегда вверх, как в бухгалтерии, а не банковское округление."""
    assert money.to_som("0.5") == Decimal("1")
    assert money.to_som("1.5") == Decimal("2")
    assert money.to_som("2.5") == Decimal("3")


def test_pct_handles_zero():
    assert money.pct(10, 0) == money.ZERO
    assert money.pct(25, 100) == Decimal("25.0")


def test_rate_on_date_not_today():
    """Курс берётся на дату операции, а не последний."""
    rates = {"2026-01-01": 11800, "2026-06-01": 12000, "2026-10-01": 12700}
    assert money.rate_for_date(rates, "2026-03-15") == Decimal("11800")
    assert money.rate_for_date(rates, "2026-07-01") == Decimal("12000")
    assert money.rate_for_date(rates, "2026-10-16") == Decimal("12700")


def test_rate_missing_raises():
    """Нет курса и нет запасного — ошибка, а не молчаливая единица."""
    with pytest.raises(ValueError):
        money.rate_for_date({"2026-06-01": 12000}, "2026-01-01")


# ═══════════════════════ формулы ТЗ ═══════════════════════

def test_daily_sales_30d_basis():
    """Клей: 560 мешков за 30 дней → 18,67 в день."""
    r = demand.daily_sales(qty_30d=560, qty_14d=200)
    assert r.value == Decimal("18.67")
    assert r.basis == demand.BASIS_30D


def test_daily_sales_switches_to_14d_on_spike():
    """Всплеск спроса — основание «последние 14 дней»."""
    r = demand.daily_sales(qty_30d=3000, qty_14d=2592)
    assert r.basis == demand.BASIS_14D
    assert r.value == Decimal("185.14")


def test_daily_sales_promax():
    """Тест 8 ТЗ: 73 / 14 = 5,21 шт в день."""
    r = demand.daily_sales(qty_30d=100, qty_14d=73)
    assert r.basis == demand.BASIS_14D
    assert r.value == Decimal("5.21")


def test_coverage_promax():
    """Тест 8 ТЗ: остаток 18 при 5,21 в день → 3,45 дня."""
    c = coverage.coverage(stock=18, daily="5.21", lead_days=21, safety_days=3)
    assert c.days_left == Decimal("3.45")
    assert c.at_risk is True


def test_coverage_no_sales_is_not_infinite():
    """Товар без продаж — не «хватит навсегда», а отдельный случай."""
    c = coverage.coverage(stock=50, daily=0, lead_days=7, safety_days=4)
    assert c.days_left is None
    assert c.no_sales is True
    assert c.at_risk is False


def test_order_rounds_up_never_down():
    """Округление вверх: 386,4 превращается в 387, а не в 386."""
    r = order.order_qty(daily="18.67", lead_days=7, safety_days=4,
                        cover_after_days=14, stock=80)
    assert r.qty == 387
    assert r.rounded_up_by > money.ZERO


def test_order_zero_when_enough():
    """Остатка хватает — ноль, а не отрицательное число."""
    r = order.order_qty(daily=1, lead_days=7, safety_days=4,
                        cover_after_days=14, stock=1000)
    assert r.qty == 0


def test_order_respects_min_batch():
    r = order.order_qty(daily="0.1", lead_days=7, safety_days=3,
                        cover_after_days=14, stock=0, min_batch=20)
    assert r.qty == 20
    assert r.min_batch_applied is True


# ═══════════════════════ срочная часть ═══════════════════════

def test_urgent_split_matches_spec():
    """Тесты 9 и 10 ТЗ: 181 шт = быстрый поставщик 89 + дистрибьютор 92.

    Переплата 4,9 млн, сохранённая прибыль 14,0 млн, вывод «да».
    Числа заданы в ТЗ, формулы восстановлены из них.
    """
    r = urgent.split_urgent(
        total_qty=181, daily="5.21",
        fast_lead=7, main_lead=21, safety_days=3,
        fast_price=Decimal("36.07") * 12700,
        main_price=Decimal("31.70") * 12700,
        margin_per_unit=191900,
    )
    assert r.fast_qty == 89
    assert r.main_qty == 92
    assert r.saved_units == Decimal("72.94")
    assert money.round_to(r.overpay / 1000000, 1) == Decimal("4.9")
    assert money.round_to(r.saved_profit / 1000000, 1) == Decimal("14.0")
    assert r.recommend is True


def test_urgent_not_offered_without_risk():
    """Тест 11 ТЗ: риска нет — быстрый поставщик не предлагается."""
    r = urgent.split_urgent(
        total_qty=54, daily=3, fast_lead=7, main_lead=21, safety_days=3,
        fast_price=500000, main_price=380000, margin_per_unit=100000,
        at_risk=False,
    )
    assert r.fast_qty == 0
    assert r.main_qty == 54
    assert r.recommend is False


def test_urgent_declined_when_overpay_exceeds_gain():
    """Переплата больше спасённой прибыли — не рекомендуем."""
    r = urgent.split_urgent(
        total_qty=100, daily=1, fast_lead=7, main_lead=21, safety_days=3,
        fast_price=1000000, main_price=100000, margin_per_unit=1000,
    )
    assert r.recommend is False
    assert "не окупается" in r.reason


def test_lost_profit():
    """17 пустых дней × 5,21 в день × 191 900 маржи.

    Ожидаемое значение посчитано самим Decimal, а не в уме: первая
    версия теста содержала 17 000 206 — я округлил в голове и ошибся
    на 3 623 сума. Код был прав. Уже второй такой случай за сессию,
    и это ровно тот аргумент, почему числа считает код.
    """
    expected = Decimal("17") * Decimal("5.21") * Decimal("191900")
    assert urgent.lost_profit("17", "5.21", 191900) == money.round_to(expected, 0)
    assert urgent.lost_profit("17", "5.21", 191900) == Decimal("16996583")


# ═══════════════════════ переплата ═══════════════════════

def purchases_sample():
    from datetime import date as _d
    P = overpay.Purchase
    return [
        P(_d(2026, 3, 1), "cement", "Цемент", "Qizilqum", Decimal("1000"),
          Decimal("12000"), "o1"),
        P(_d(2026, 3, 10), "cement", "Цемент", "Boshqa", Decimal("1000"),
          Decimal("10000"), "o2"),
        P(_d(2026, 8, 1), "cement", "Цемент", "Dalyok", Decimal("1000"),
          Decimal("5000"), "o3"),   # вне окна 30 дней, не должен учитываться
    ]


def test_overpay_uses_window():
    """Цена вне окна ±30 дней не берётся за эталон."""
    res = overpay.find_overpay(purchases_sample())
    assert len(res) == 1
    o = res[0]
    assert o.best_price == Decimal("10000")     # не 5000 из августа
    assert o.diff_per_unit == Decimal("2000")
    assert o.amount == Decimal("2000000")
    assert o.diff_pct == Decimal("20.0")


def test_overpay_respects_threshold():
    """Расхождение ниже порога в отчёт не идёт."""
    from datetime import date as _d
    P = overpay.Purchase
    rows = [
        P(_d(2026, 3, 1), "x", "Товар", "A", Decimal("100"), Decimal("1010"), "a"),
        P(_d(2026, 3, 2), "x", "Товар", "B", Decimal("100"), Decimal("1000"), "b"),
    ]
    assert overpay.find_overpay(rows, threshold_pct=2) == []
    assert len(overpay.find_overpay(rows, threshold_pct="0.5")) == 1


def test_overpay_flags_duplicates():
    """Повторное проведение помечается, а не выбрасывается молча."""
    from datetime import date as _d
    P = overpay.Purchase
    rows = [
        P(_d(2026, 2, 17), "y", "Товар", "A", Decimal("10"), Decimal("2000"), "d1"),
        P(_d(2026, 2, 17), "y", "Товар", "A", Decimal("10"), Decimal("2000"), "d2"),
        P(_d(2026, 2, 18), "y", "Товар", "B", Decimal("10"), Decimal("1000"), "d3"),
    ]
    res = overpay.find_overpay(rows)
    assert len(res) == 2
    assert all(o.is_duplicate for o in res)
    assert overpay.total_overpay(res) == Decimal("20000")
    assert overpay.total_overpay(res, skip_duplicates=True) == Decimal("0")


def test_overpay_order_is_stable():
    """Отчёт не меняет порядок между прогонами."""
    rows = purchases_sample()
    rnd = random.Random(99)
    base = None
    for _ in range(30):
        shuffled = rows[:]
        rnd.shuffle(shuffled)
        res = overpay.find_overpay(shuffled)
        snap = tuple((o.purchase.order_id, o.amount) for o in res)
        if base is None:
            base = snap
        assert snap == base


# ═══════════════════════ ABC и 80/20 ═══════════════════════

def sample_sales():
    """Синтетические продажи. Настоящие данные в тесты не кладём."""
    return [
        {"product_id": "p1", "product_name": "Ибупрофен A",
         "sold_measurement_value": 10, "returned_measurement_value": 0,
         "net_sales": "8890000", "net_profit": "5116000", "sold_supply_sum": "3774000"},
        {"product_id": "p2", "product_name": "Ибупрофен B",
         "sold_measurement_value": 5, "returned_measurement_value": 0,
         "net_sales": "4000000", "net_profit": "1000000", "sold_supply_sum": "3000000"},
        {"product_id": "p3", "product_name": "Ибупрофен C",
         "sold_measurement_value": 3, "returned_measurement_value": 1,
         "net_sales": "1000000", "net_profit": "100000", "sold_supply_sum": "900000"},
        {"product_id": "p4", "product_name": "Подарок",
         "sold_measurement_value": 2, "returned_measurement_value": 0,
         "net_sales": "0", "net_profit": "-400000", "sold_supply_sum": "400000"},
    ]


def test_returns_are_subtracted():
    """Возврат вычитается, а не складывается с продажей."""
    items = dict((i.product_id, i) for i in abc.aggregate_sales(sample_sales()))
    assert items["p3"].qty == Decimal("2")   # 3 продано минус 1 возврат


def test_free_giveaways_counted_separately():
    """Товар, отданный по нулю, виден отдельно, а не растворён в марже."""
    items = dict((i.product_id, i) for i in abc.aggregate_sales(sample_sales()))
    assert items["p4"].free_qty == Decimal("2")
    assert items["p4"].free_cost == Decimal("400000")


def test_abc_classes():
    items = abc.aggregate_sales(sample_sales())
    rows = abc.classify_abc(items, "profit")
    by_id = dict((r.item.product_id, r) for r in rows)
    assert by_id["p1"].abc_class == "A"
    assert by_id["p4"].abc_class == "C"     # отрицательная прибыль


def test_pareto_shape():
    items = abc.aggregate_sales(sample_sales())
    p = abc.pareto(items, "profit")
    assert p.items_total == 4
    assert p.top_items == 1                 # p1 один даёт больше 80%
    # прибыльные 5 116 000 + 1 000 000 + 100 000 = 6 216 000; p1 — 82,3%, остальные 17,7%.
    # p4 в минус: раньше он сидел в «остальные 3 дают оставшиеся 17,7%»
    assert (p.tail_items, p.loss_items, p.zero_items) == (2, 1, 0)
    assert p.human() == ("Из 4 товаров 1 приносит 82,3% прибыли. Это 25,0% ассортимента. "
                         "Ещё 2 товара в плюс дают оставшиеся 17,7%. 1 товар — в минус.")
    assert p.human_uz().endswith("Yana 2 ta tovar plyusda — qolgan 17,7% ni beradi. 1 tasi zararda.")


def test_dead_stock_finds_frozen_money():
    items = abc.aggregate_sales(sample_sales())
    dead = abc.dead_stock(items, stock={"p9": 10}, cost_per_unit={"p9": "500000"})
    assert len(dead) == 1
    assert dead[0]["frozen_money"] == Decimal("5000000")


# ═══════════════════════ ВОСПРОИЗВОДИМОСТЬ ═══════════════════════

def test_same_input_same_output_100_runs():
    """Сто прогонов на одних данных — результат обязан совпасть до цифры."""
    rows = sample_sales()
    first = None
    for _ in range(100):
        items = abc.aggregate_sales(rows)
        p = abc.pareto(items, "profit")
        snapshot = (p.total, p.top_items, p.top_items_pct,
                    p.top_value_pct, p.tail_items,
                    tuple((r.item.product_id, r.abc_class, r.share, r.rank)
                          for r in p.rows))
        if first is None:
            first = snapshot
        assert snapshot == first, "результат изменился между прогонами"


def test_row_order_does_not_change_result():
    """Перемешивание входных строк не меняет итог.

    Ловит зависимость от порядка: неустойчивую сортировку, накопление
    с потерей точности, случайный обход словаря.
    """
    rows = sample_sales() * 5
    rnd = random.Random(12345)
    base = None
    for _ in range(50):
        shuffled = rows[:]
        rnd.shuffle(shuffled)
        items = abc.aggregate_sales(shuffled)
        p = abc.pareto(items, "profit")
        snapshot = (p.total, p.top_items, p.top_value_pct,
                    tuple((r.item.product_id, r.abc_class, r.rank) for r in p.rows))
        if base is None:
            base = snapshot
        assert snapshot == base, "результат зависит от порядка строк"


def test_ties_are_ordered_deterministically():
    """Два товара с одинаковой прибылью всегда идут в одном порядке."""
    rows = [
        {"product_id": "b", "product_name": "Б", "sold_measurement_value": 1,
         "net_sales": "1000", "net_profit": "500", "sold_supply_sum": "500"},
        {"product_id": "a", "product_name": "А", "sold_measurement_value": 1,
         "net_sales": "1000", "net_profit": "500", "sold_supply_sum": "500"},
    ]
    seen = set()
    rnd = random.Random(7)
    for _ in range(30):
        shuffled = rows[:]
        rnd.shuffle(shuffled)
        res = abc.classify_abc(abc.aggregate_sales(shuffled), "profit")
        seen.add(tuple(r.item.product_id for r in res))
    assert len(seen) == 1, "при равной прибыли порядок плавает: {}".format(seen)


def test_formulas_are_pure():
    """Повторный вызов с теми же аргументами даёт тот же результат."""
    for _ in range(50):
        assert demand.daily_sales(560, 200).value == Decimal("18.67")
        assert coverage.coverage(18, "5.21", 21, 3).days_left == Decimal("3.45")
        assert order.order_qty("18.67", 7, 4, 14, 80).qty == 387
