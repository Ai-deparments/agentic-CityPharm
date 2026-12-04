"""«Что будет, если купить сейчас N штук»: core/esli.py и ask.sh esli.

Каждое ожидание посчитано руками в комментарии рядом. Числа взяты
похожими на настоящие, но синтетические: настоящие цифры клиента
в репозиторий не кладём.
"""
import random
import sys
from datetime import date, timedelta
from decimal import Decimal

import pytest

from src.taminot.core import esli as E
from src.taminot.db import orders as O

D = Decimal
BASE = dict(lead_days=7, safety_days=4, cover_after_days=14)


def test_buy_now_sell_all_or_nothing():
    r = E.kupit(826, 25750, 40000, stock=10, daily=15, min_price=24500, **BASE)
    assert r.pay == D(21269500)            # 826 × 25 750
    assert r.revenue == D(33040000)        # 826 × 40 000
    assert r.profit == D(11770500)         # 826 × 14 250
    assert r.margin == D(14250)
    assert r.breakeven_qty == D(532)       # 21 269 500 / 40 000 = 531,74 → 532
    # не продали — эти же деньги лежат в товаре, порог мёртвого стока 60 дней
    assert r.dead_days == 60 and not r.no_sales


def test_timeline_old_stock_sells_first_and_empty_days_are_not_saved():
    r = E.kupit(826, 25750, 40000, stock=10, daily=15, **BASE)
    assert r.empty_in == D("0.7")          # 10 / 15 = 0,67
    assert r.empty_before_arrival == D("6.3")   # 7 − 0,67
    assert r.lost_before_arrival == D(1353750)  # 6,33 × 15 = 95 шт × 14 250
    assert r.start_in == D("7.0")          # остаток кончится раньше прихода
    assert r.sold_out_in == D("62.1")      # 7 + 826 / 15 = 62,07
    assert r.sold_out_in_slow == D("117.1")     # 7 + 826 / 7,5 = 117,13


def test_against_order_formula_extra_and_short():
    r = E.kupit(826, 25750, 40000, stock=10, daily=15, **BASE)
    assert r.rec_qty == 365                # 15 × (7 + 4 + 14) − 10
    assert r.extra_qty == D(461) and r.short_qty == 0
    assert r.extra_money == D(11870750)    # 461 × 25 750
    r = E.kupit(100, 25750, 40000, stock=10, daily=15, **BASE)
    assert r.extra_qty == 0 and r.short_qty == D(265)
    assert E.kupit(365, 25750, 40000, stock=10, daily=15, **BASE).extra_qty == 0


def test_overpay_against_cheapest_purchase_of_the_year():
    r = E.kupit(826, 25750, 40000, stock=10, daily=15, min_price=24500, **BASE)
    assert r.overpay == D(1032500)         # (25 750 − 24 500) × 826
    assert E.kupit(10, 24000, 40000, stock=0, daily=1, min_price=24500, **BASE).overpay == 0
    assert E.kupit(10, 24000, 40000, stock=0, daily=1, **BASE).overpay is None


def test_item_that_does_not_sell_goes_to_dead_stock():
    r = E.kupit(50, 39440, 48000, stock=400, daily=0, **BASE)
    assert r.no_sales and r.pay == D(1972000)
    assert r.empty_in is None and r.sold_out_in is None and r.sold_out_in_slow is None
    assert r.rec_qty == 0 and r.extra_qty == 50 and r.extra_money == D(1972000)
    assert r.lost_before_arrival == 0
    assert any("мёртвый сток" in n for n in r.notes)


def test_selling_below_cost_never_pays_back_and_loses_no_profit_when_empty():
    r = E.kupit(10, 50000, 40000, stock=0, daily=2, **BASE)
    assert r.profit == D(-100000) and r.margin == D(-10000)
    assert r.breakeven_qty == D(13)        # 500 000 / 40 000 = 12,5 → 13 > 10
    assert any("не вернём 100 000 сум" in n for n in r.notes)
    # 7 пустых дней у товара в минус — это не потеря прибыли, а не отрицательное число
    assert r.empty_before_arrival == D("7.0") and r.lost_before_arrival == 0


def test_unknown_prices_are_not_invented():
    r = E.kupit(10, None, 40000, stock=0, daily=1, min_price=100, **BASE)
    assert r.pay is None and r.profit is None and r.margin is None
    assert r.breakeven_qty is None and r.extra_money is None and r.overpay is None
    assert r.lost_before_arrival is None and r.revenue == D(400000)
    assert any("закупочной цены нет" in n for n in r.notes)
    r = E.kupit(10, 0, None, stock=0, daily=1, **BASE)
    assert r.buy_price is None and r.revenue is None
    assert any("цены продажи нет" in n for n in r.notes)


def test_stock_that_outlasts_delivery():
    r = E.kupit(100, 1000, 1500, stock=300, daily=10, **BASE)
    assert r.empty_in == D("30.0") and r.empty_before_arrival == 0
    assert r.lost_before_arrival == 0
    assert r.start_in == D("30.0")         # наша партия ждёт, пока уйдут 300 старых
    assert r.sold_out_in == D("40.0")      # 30 + 100 / 10
    assert r.sold_out_in_slow == D("80.0")  # 300 / 5 + 100 / 5
    assert r.rec_qty == 0 and r.extra_qty == 100


def test_in_transit_sells_before_this_purchase():
    r = E.kupit(50, 1000, 1500, stock=5, daily=5, in_transit=20, **BASE)
    assert r.have == D(25) and r.empty_in == D("5.0")
    assert r.empty_before_arrival == D("2.0")
    assert r.lost_before_arrival == D(5000)     # 2 дня × 5 шт × 500
    assert r.sold_out_in == D("17.0")      # 7 + 50 / 5
    assert r.sold_out_in_slow == D("30.0")  # max(7, 25 / 2,5) + 50 / 2,5
    assert r.rec_qty == 100 and r.short_qty == D(50)   # 125 − 5 − 20


def test_weighted_goods_fractional_qty():
    r = E.kupit("12.5", "7925.5", 11000, stock=0, daily=1, **BASE)
    assert r.buy_price == D(7926)          # дробных сумов нет: 7 925,5 → 7 926
    assert r.pay == D(99075)               # 7 926 × 12,5
    assert r.profit == D(38425)            # 137 500 − 99 075
    assert r.breakeven_qty == D("9.01")    # 99 075 / 11 000 = 9,0068 → вверх до сотых


def test_negative_stock_counts_as_zero():
    r = E.kupit(5, 1000, 1500, stock=-3, daily=1, **BASE)
    assert r.have == 0 and r.empty_in == D("0.0")
    assert any("отрицательный (-3) — по срокам считаю как ноль" in n for n in r.notes)
    # заказ по формуле — как утренний: закрывает и минус 3 шт
    r0 = E.kupit(5, 1000, 1500, stock=0, daily=1, **BASE)
    assert r.rec_qty == r0.rec_qty + 3


@pytest.mark.parametrize("bad", [0, -3, "0"])
def test_quantity_must_be_positive(bad):
    with pytest.raises(ValueError):
        E.kupit(bad, 1000, 1500, stock=0, daily=1, **BASE)


def test_price_times_qty_is_the_sum_to_the_som():
    """Цена штуки целая, сумма = цена × количество: в бумаге всё сходится."""
    rnd = random.Random(20261024)
    for _ in range(500):
        n = rnd.randint(1, 5000)
        buy = round(rnd.uniform(1, 500000), 2)
        sell = round(buy * rnd.uniform(0.7, 2.0), 2)
        r = E.kupit(n, buy, sell, stock=rnd.randint(0, 300), daily=rnd.randint(0, 40), **BASE)
        assert r.buy_price == r.buy_price.to_integral_value()
        assert r.pay == r.buy_price * n
        assert r.revenue == r.sell_price * n
        assert r.profit == r.margin * n
        assert r.breakeven_qty * r.sell_price >= r.pay
        assert (r.breakeven_qty - 1) * r.sell_price < r.pay


# ─────────────────────────── ask.sh esli ───────────────────────────

TODAY = date.today()


@pytest.fixture
def db(tmp_path):
    path = str(tmp_path / "t.db")
    con = O.connect(path)
    con.execute("INSERT INTO stores(id, name) VALUES('s1', 'Магазин')")
    for sid, name in (("p1", "BETA"), ("p2", "ALFA")):
        con.execute("INSERT INTO suppliers(id, name) VALUES(?, ?)", (sid, name))
    for iid, bc, name in (("bc:111", "111", "Цемент M400 50 кг"),
                          ("bc:222", "222", "Цемент M500 50 кг"),
                          ("bc:333", "333", "Клей плиточный 25 кг")):
        con.execute("INSERT INTO items(id, barcode, name_raw, name_key, unit) VALUES(?,?,?,?, 'шт')",
                    (iid, bc, name, name.lower()))
    for iid, qty, cost, price in (("bc:111", 10, 25750, 40000), ("bc:222", 50, 25000, 38000),
                                  ("bc:333", 400, 39000, 48000)):
        con.execute("INSERT INTO stock_snapshots VALUES(?, 's1', ?, ?, ?, ?)",
                    (TODAY.isoformat(), iid, qty, cost, price))
    for k in range(1, 31):       # M400 по 15 в день, M500 по 5, клей не продаётся; 30 полных дней
        d = (TODAY - timedelta(days=k)).isoformat()
        con.execute("INSERT INTO sales(sale_date, store_id, item_id, qty, total) VALUES(?, 's1', 'bc:111', 15, 600000)", (d,))
        con.execute("INSERT INTO sales(sale_date, store_id, item_id, qty, total) VALUES(?, 's1', 'bc:222', 5, 190000)", (d,))
    for d, sid, iid, qty, price in ((40, "p1", "bc:111", 200, 24500),     # самая дешёвая за год
                                    (500, "p1", "bc:111", 200, 20000),    # старше года — не в счёт
                                    (2, "p2", "bc:111", 300, 25750)):     # последний приход
        con.execute("INSERT INTO purchases(purchase_date, supplier_id, item_id, qty, price, price_uzs) "
                    "VALUES(?,?,?,?,?,?)", ((TODAY - timedelta(days=d)).isoformat(), sid, iid, qty, price, price))
    con.commit()
    con.close()
    return path


@pytest.fixture(autouse=True)
def _pravila_po_umolchaniyu(monkeypatch):
    # правила по умолчанию (7 + 4 + 14 дней), чтобы ожидаемые числа
    # не зависели от сроков конкретного заказчика
    sys.path.insert(0, "scripts")
    import esli
    monkeypatch.setattr(esli, "settings", lambda client: {})


def _run(db, *args, capsys):
    sys.path.insert(0, "scripts")
    import esli
    code = esli.main(list(args) + ["--db", db])
    return code, capsys.readouterr().out


def test_cli_buy_named_item(db, capsys):
    code, out = _run(db, "M400", "826", capsys=capsys)
    assert code == 0
    assert "Платим сейчас 21 269 500 сум: 826 шт по 25 750 сум" in out
    assert "у ALFA" in out                          # цена — последний приход, не остаток
    assert "прибыль 11 770 500 сум" in out
    assert "надо продать 532 из 826" in out
    assert "сверх неё 461 шт на 11 870 750 сум" in out
    # самая дешёвая — 24 500 за год; 20 000 полуторагодовой давности не считается
    assert "24 500 сум (BETA" in out and "переплата 1 032 500 сум" in out


def test_cli_quoted_price_overrides_last_purchase(db, capsys):
    code, out = _run(db, "111", "100", "--cena", "26000", capsys=capsys)
    assert code == 0 and "Платим сейчас 2 600 000 сум" in out
    assert "цена, которую назвал поставщик" in out


def test_cli_price_not_understood_is_not_zero(db, capsys):
    code, out = _run(db, "111", "100", "--cena", "25 тыс", capsys=capsys)
    assert code == 2 and "Цену не понял" in out and "Платим" not in out


def test_cli_without_qty_takes_order_formula(db, capsys):
    code, out = _run(db, "M400", capsys=capsys)
    assert code == 0 and "если купить 365 шт" in out     # 15 × 25 − 10
    assert "ровно столько, сколько велит формула" in out


def test_cli_ambiguous_and_missing_items(db, capsys):
    code, out = _run(db, "Цемент", "10", capsys=capsys)
    assert code == 3 and "подходит 2 товара" in out and "штрихкод 111" in out
    code, out = _run(db, "Гвоздь", "10", capsys=capsys)
    assert code == 3 and "Не нашёл" in out


def test_cli_item_that_does_not_sell(db, capsys):
    code, out = _run(db, "Клей", "50", capsys=capsys)
    assert code == 0 and "мёртвый сток" in out
    assert "закупочная цена остатка из учёта" in out          # приходов нет — берём остаток
    code, out = _run(db, "Клей", capsys=capsys)
    assert code == 0 and "покупать сейчас не нужно" in out
