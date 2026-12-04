"""Проверка денег 24.10.2026: каждая правка — свой пример.

Числа в ожиданиях посчитаны руками в комментариях, а не списаны с
вывода кода: тест, скопированный с результата, ничего не проверяет.
Своя маленькая база на каждый тест — так видно, из чего число.
"""
import os
from datetime import date, timedelta
from decimal import Decimal
from types import SimpleNamespace

import pytest

from src.taminot.core import coverage as cov
from src.taminot.core import propis
from src.taminot.core import urgent
from src.taminot.core.money import ZERO, fmt_auto
from src.taminot.core.order import COVER_AFTER_DAYS, LEAD_DAYS, SAFETY_DAYS
from src.taminot.db import orders as O
from src.taminot.db import queries as q
from src.taminot.jobs import analyze, zakazy as Z
from src.taminot.render import verify as V
from src.taminot.render.document import Party, build as build_doc

TODAY = date.today()
CFG = {"lead_days": 21, "safety_days": 3, "cover_after_days": 14,
       "big_order_uzs": 50_000_000, "storekeeper_limit_uzs": 5_000_000}


def D(k: int) -> str:
    return (TODAY - timedelta(days=k)).isoformat()


@pytest.fixture
def db(tmp_path):
    path = str(tmp_path / "t.db")
    con = O.connect(path)
    con.execute("INSERT INTO stores(id, name) VALUES('s1', 'Магазин')")
    con.execute("INSERT INTO stores(id, name) VALUES('s2', 'Склад')")
    for sid, name in (("p1", "DELTA"), ("p2", "ALFA"), ("355", "—")):
        con.execute("INSERT INTO suppliers(id, name) VALUES(?, ?)", (sid, name))
    O.set_user(con, 1, "Директор", "director")
    O.set_user(con, 2, "Кладовщик", "storekeeper")
    yield path, con
    con.close()


def item(con, iid, name, article=""):
    con.execute("INSERT INTO items(id, article, barcode, name_raw, name_key, unit) "
                "VALUES(?, ?, '', ?, ?, 'шт')", (iid, article, name, name.lower()))


def stock(con, iid, qty, cost, price, store="s1", day=None):
    con.execute("INSERT INTO stock_snapshots(snapshot_date, store_id, item_id, qty, cost_price, "
                "sell_price) VALUES(?, ?, ?, ?, ?, ?)",
                (day or TODAY.isoformat(), store, iid, qty, cost, price))


def sale(con, k, iid, qty, total, cost=None, profit=None):
    con.execute("INSERT INTO sales(sale_date, store_id, item_id, qty, total, cost, profit) "
                "VALUES(?, 's1', ?, ?, ?, ?, ?)", (D(k), iid, qty, total, cost, profit))


def buy(con, k, sid, iid, qty, price):
    con.execute("INSERT INTO purchases(purchase_date, supplier_id, item_id, qty, price, price_uzs) "
                "VALUES(?, ?, ?, ?, ?, ?)", (D(k), sid, iid, qty, price, price))


# ─────────────────────────── остаток и продажи ───────────────────────────

def test_stock_cost_is_weighted_by_qty(db):
    p, con = db
    item(con, "a", "Цемент")
    stock(con, "a", 1, 10000, 15000)               # партия в 1 шт по 10 000
    stock(con, "a", 499, 2000, 3000, store="s2")   # партия в 499 шт по 2 000
    item(con, "m", "Минус")
    stock(con, "m", -2, 5000, 0)
    stock(con, "m", -1, 7000, 0, store="s2")
    st = q.stock_by_item(con)
    # (1 × 10 000 + 499 × 2 000) / 500 = 1 008 000 / 500 = 2 016; простое среднее дало бы 6 000
    assert st["цемент"]["qty"] == 500 and st["цемент"]["cost"] == 2016
    assert st["цемент"]["qty"] * st["цемент"]["cost"] == 1_008_000     # = сумма закупки строк
    # продажная: (1 × 15 000 + 499 × 3 000) / 500 = 1 512 000 / 500 = 3 024
    assert st["цемент"]["price"] == 3024
    # всё в минусе — весов нет, простое среднее: (5 000 + 7 000) / 2 = 6 000
    assert st["минус"]["qty"] == -3 and st["минус"]["cost"] == 6000


def test_shared_article_of_different_goods_does_not_merge(db):
    p, con = db
    item(con, "k1", "Ключ 12", "KLYUCH18")
    item(con, "k2", "Ключ 18", "KLYUCH18")
    item(con, "d1", "Товар", "ART1")
    item(con, "d2", "Товар", "ART1")
    for iid, n in (("k1", 3), ("k2", 5), ("d1", 2), ("d2", 4)):
        stock(con, iid, n, 1000, 2000)
    st = q.stock_by_item(con)
    # разные имена под одним артикулом — два разных товара
    assert st["ключ 12"]["qty"] == 3 and st["ключ 18"]["qty"] == 5
    # одно имя под одним артикулом — дубль: 2 + 4 = 6 шт, две карточки
    assert st["ART1"]["qty"] == 6 and st["ART1"]["cards"] == 2
    # 4 карточки, 3 товара — лишняя одна
    assert q.extra_cards(con)["extra"] == 1


def test_sales_window_is_30_full_days_before_snapshot(db):
    p, con = db
    item(con, "a", "a")
    stock(con, "a", 10, 1000, 2000)
    sale(con, 0, "a", 100, 1)              # день выгрузки — неполный, в окно не входит
    for k in range(1, 31):
        sale(con, k, "a", 1, 1)
    sale(con, 31, "a", 50, 1)              # 31-й день — за окном
    item(con, "r", "r")
    stock(con, "r", 1, 1000, 2000)
    sale(con, 1, "r", 2, 4000)
    sale(con, 2, "r", -5, -10000)
    assert q.window(con, 30) == (D(30), D(0))
    sold = q.sold_qty(con, 30)
    assert sold["a"]["qty"] == 30                         # 30 дней × 1 шт
    assert sold["r"]["qty"] == 0                          # 2 − 5 = −3 → не минус, а ноль


def test_window_follows_stale_snapshot(db):
    p, con = db
    item(con, "a", "a")
    stock(con, "a", 1, 1, 1, day=D(5))
    # выгрузка пятидневной давности: окно кончается в её день, а не сегодня
    assert q.window(con, 30) == (D(35), D(5))


def test_profit_only_from_rows_with_cost(db):
    p, con = db
    item(con, "p", "Плитка")
    stock(con, "p", 10, 1000, 2000)
    sale(con, 1, "p", 2, 20000, cost=12000, profit=8000)
    sale(con, 2, "p", 1, 10000)                           # себестоимости нет
    sale(con, 3, "p", 3, 0, cost=6000, profit=-6000)      # ушло без денег
    s = next(i for i in q.item_stats(con, 30) if i.product_id == "плитка")
    # прибыль и себестоимость — по строкам с себестоимостью: 8 000 − 6 000; 12 000 + 6 000
    assert s.profit == 2000 and s.cost == 18000
    # выручка тех же строк 20 000 + 0, всего 30 000
    assert s.costed_revenue == 20000 and s.revenue == 30000
    assert not s.cost_known and s.cost_partly and not s.profit_unknown
    # наценка 20 000 / 18 000 = 1,11; прибыль от выручки 2 000 / 20 000 = 10%
    assert s.markup == Decimal("1.11") and s.margin_pct == 10
    assert s.free_qty == 3 and s.free_cost == 6000


def test_last_purchase_price_weighted_over_last_day(db):
    p, con = db
    item(con, "a", "a")
    buy(con, 10, "p1", "a", 100, 1000)
    buy(con, 2, "p1", "a", 10, 1200)
    buy(con, 2, "p2", "a", 30, 1000)
    lp = q.last_purchase_price(con)["a"]
    # последний день D(2): (10 × 1 200 + 30 × 1 000) / 40 = 42 000 / 40 = 1 050
    assert (lp["price"], lp["date"], lp["qty"]) == (1050, D(2), 40)


def test_dead_stock_skips_fresh_and_sold(db):
    p, con = db
    for iid in ("m1", "m2", "m3", "m4"):
        item(con, iid, iid)
        stock(con, iid, 5, 1000, 2000)
    buy(con, 3, "p1", "m2", 5, 1000)                      # привезли на днях
    sale(con, 10, "m3", 1, 2000)                          # продали и вернули — но покупают
    sale(con, 9, "m3", -1, -2000)
    sale(con, 0, "m4", 1, 2000)                           # продали в день выгрузки
    con.commit()
    rep = analyze.dead_stock(p)
    assert [r["id"] for r in rep.rows] == ["m1"]
    assert rep.rows[0]["money"] == 5000                   # 5 шт × 1 000


# ─────────────────────────── утренний заказ ───────────────────────────

def _cement(con):
    item(con, "a", "Цемент")
    stock(con, "a", 10, 900, 1500)
    for k in range(1, 31):
        sale(con, k, "a", 5, 7500)
    buy(con, 40, "p1", "a", 100, 900)
    buy(con, 35, "p1", "a", 10, 1200)
    buy(con, 35, "p2", "a", 30, 1000)
    con.commit()


def test_order_price_is_last_purchase_and_line_is_price_times_qty(db):
    p, con = db
    _cement(con)
    rep = analyze.morning_order(p, 21, 3, 14)
    r = rep.rows[0]
    # 5 в день × (21 + 3 + 14) = 190, на складе 10 → 180
    assert r["order_qty"] == 180
    # последняя закупка D(35): (12 000 + 30 000) / 40 = 1 050 — не себестоимость остатка 900
    assert r["price"] == 1050 and r["price_from"] == "purchase"
    assert r["cost_total"] == 189_000                     # 180 × 1 050
    assert r["margin"] == 450                             # 1 500 − 1 050
    # хватит на 10 / 5 = 2 дня, везут 21 → 19 дней без товара × 5 шт × 450.
    # Страховые 3 дня — запас, а не пустая полка: раньше было 22 дня и 49 500
    assert r["empty_days"] == 19 and r["lost_profit"] == 42_750
    assert "заказать 180 шт по 1 050 сум — 189 000 сум" in rep.text
    assert "Весь заказ — 189 000 сум за 1 позицию" in rep.text


def test_goods_on_the_way_cut_empty_days_and_loss(db):
    p, con = db
    _cement(con)
    d = O.create_draft(con, [{"id": "цемент", "name": "Цемент", "order_qty": 100, "price": 1050}],
                       "DELTA", 1)
    assert O.approve(con, d["id"], 1, CFG)["ok"]
    r = analyze.morning_order(p, 21, 3, 14).rows[0]
    # 190 − 10 − 100 в пути = 80
    assert r["in_transit"] == 100 and r["order_qty"] == 80
    # с едущим хватит на (10 + 100) / 5 = 22 дня: до прихода (21) дотянет,
    # пустой полки нет, потери нет — но запаса на 3 дня тоже нет, заказ нужен
    assert r["empty_days"] == 0 and r["lost_profit"] == 0
    rep = analyze.morning_order(p, 21, 3, 14)
    assert "до прихода дотянет, но без запаса на 3 дн." in rep.text
    assert "простоим 0" not in rep.text
    assert V.verify(rep.text, rep.numbers, rep.names)[0]


def test_no_loss_from_selling_at_a_loss():
    assert urgent.lost_profit(10, 5, -100) == 0          # маржа в минус — непроданное бережёт
    assert urgent.lost_profit(Decimal("2.5"), 4, 300) == 3000   # 2,5 × 4 × 300


def test_risk_from_exact_days_not_rounded():
    c = cov.coverage(Decimal("54.975"), 5, 8, 3)
    # 54,975 / 5 = 10,995 дня: на экране «11,00», но это меньше 8 + 3 = 11
    assert c.days_left == Decimal("11.00") and c.at_risk
    # до прихода (8 дней) хватает: полка не пустеет, тает только запас
    assert c.empty_days == ZERO and "без запаса на 3 дн." in c.reason
    c = cov.coverage(Decimal("39.975"), 5, 8, 3)
    # 7,995 дня: на экране «8,00», но до прихода не дотянет —
    # без товара 8 − 7,995 = 0,005 → 0,01 (округление одно, в конце)
    assert c.days_left == Decimal("8.00") and c.empty_days == Decimal("0.01")


def test_empty_days_are_until_arrival_not_safety():
    # пример ТЗ: 18 / 5,21 = 3,45 дня, везут 21 → «дыра примерно 17 дней»
    c = cov.coverage(18, Decimal("5.21"), 21, 3)
    assert c.days_left == Decimal("3.45") and c.empty_days == Decimal("17.55")   # 21 − 3,4549
    # минус в учёте — для дней ноль: дыра на весь срок, а не больше срока
    c = cov.coverage(-10, 5, 21, 3)
    assert c.days_left == ZERO and c.empty_days == 21 and c.at_risk


def test_money_units_chosen_after_rounding():
    assert fmt_auto(Decimal("999999999.6")) == "1,00 млрд"      # не «1000,0 млн»
    assert fmt_auto(Decimal("999950000")) == "1,00 млрд"        # 999,95 → 1000,0 млн
    assert fmt_auto(Decimal("999949999")) == "999,9 млн"
    assert fmt_auto(Decimal("999999.5")) == "1,0 млн"           # не «1 000 000 сум»
    assert fmt_auto(Decimal("999499")) == "999 499 сум"


@pytest.mark.parametrize("raw, num", [
    ("1 200,5", "1200.5"), ("1\u00a0200", "1200"), ("1,234.5", "1234.5"), ("12,5", "12.5"),
    ("abc", "0"), ("nan", "0"), (float("inf"), "0"), ("", "0")])
def test_money_reads_spaces_and_separators(raw, num):
    from src.taminot.core.money import money
    assert money(raw) == Decimal(num)


def test_words_rounded_like_digits():
    # цифрами 1 000,50 — это 1 001, прописью было «одна тысяча»
    assert propis.uzs(Decimal("1000.5")) == propis.uzs(1001)
    assert propis.uzs(Decimal("1000.49")) == propis.uzs(1000)
    assert propis.uzs_uz(Decimal("1000.5")) == propis.uzs_uz(1001)


def test_default_terms_match_settings():
    import yaml
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    with open(os.path.join(root, "config", "settings.default.yaml"), encoding="utf-8") as f:
        y = yaml.safe_load(f)
    assert (LEAD_DAYS, SAFETY_DAYS, COVER_AFTER_DAYS) == \
        (y["lead_days"], y["safety_days"], y["cover_after_days"])


# ─────────────────────────── ABC ───────────────────────────

def test_abc_keeps_goods_without_cost_apart(db):
    p, con = db
    for iid in ("a", "b", "c"):
        item(con, iid, iid)
        stock(con, iid, 10, 1000, 2000)
    sale(con, 1, "a", 10, 20000, cost=10000, profit=10000)
    sale(con, 1, "b", 5, 4000, cost=5000, profit=-1000)
    sale(con, 2, "b", 1, 1000, cost=3000, profit=-2000)   # b: −1 000 − 2 000 = −3 000 за 6 шт
    sale(con, 1, "c", 3, 9000)                            # себестоимости нет совсем
    con.commit()
    rep = analyze.abc_report(p)
    assert "У 1 товара нет закупочной цены за год" in rep.text
    assert "выручка 9 000 сум" in rep.text
    # в «не зарабатывают» — только b; c там нет: его прибыль не ноль, а неизвестна
    assert "Продаются, но не зарабатывают — 1 позиция" in rep.text
    assert "  b — 6 шт, прибыль -3 000 сум" in rep.text
    assert "  c —" not in rep.text
    # заработали 10 000 − 3 000 = 7 000; класс A (10 000) больше — объясняем почему
    assert ("заработали 7 000 сум: прибыльные товары дали 10 000 сум, "
            "убыточные съели 3 000 сум.") in rep.text
    assert V.verify(rep.text, rep.numbers, rep.names)[0]


def test_abc_profit_matches_tile_with_services(db, monkeypatch):
    # Плитка «Прибыль 30 дн.» считает и услуги, ABC — только товары.
    # Прибыль услуг называем отдельно, чтобы две цифры сходились.
    SERVICES_DDL = "CREATE TABLE IF NOT EXISTS services (item_id TEXT PRIMARY KEY)"
    from src.taminot.web import state as S
    p, con = db
    for iid in ("a", "c", "dlv", "ust"):
        item(con, iid, iid)
    stock(con, "a", 10, 1000, 2000)
    sale(con, 1, "a", 10, 20000, cost=10000, profit=10000)
    sale(con, 1, "c", 3, 9000)                            # товар без закупочной цены
    sale(con, 1, "dlv", 1, 3000, cost=2500, profit=500)   # услуга
    sale(con, 1, "ust", 1, 7000)                          # услуга без закупки — так и должно быть
    con.execute(SERVICES_DDL)
    con.executemany("INSERT INTO services(item_id) VALUES(?)", [("dlv",), ("ust",)])
    con.commit()
    rep = analyze.abc_report(p)
    assert ("на товарах заработали 10 000 сум. Ещё 500 сум — на услугах, "
            "в разбор по товарам они не входят.") in rep.text
    assert V.verify(rep.text, rep.numbers, rep.names)[0]
    monkeypatch.setattr(S, "readiness", lambda: {"modules": [], "ready": 0, "total": 0, "tests": {}})
    monkeypatch.setattr(S, "team", lambda: {"members": [], "alive": 0})
    kpi = {k["id"]: k for k in S.collect(p, "citypharm", "ru")["kpi"]}
    assert kpi["profit30"]["v"]["raw"] == 10500           # 10 000 товары + 500 услуги
    # подсказка — про товар c; услуга без закупки — не «товар без цены»
    assert "у 1 тов. нет закупочной цены" in kpi["profit30"]["hint"]


def test_pareto_when_nothing_earned():
    from src.taminot.core import abc
    items = [abc.ItemStat("a", "a", qty=Decimal(2), revenue=Decimal(100), profit=Decimal(-50))]
    p = abc.pareto(items)
    # раньше: «0 приносят 80% прибыли… остальные 1 дают оставшиеся 100%»
    assert p.human() == "Из 1 товара ни один не принёс прибыли за период."


def test_abc_without_any_cost_does_not_say_no_sales(db):
    p, con = db
    item(con, "c", "c")
    stock(con, "c", 10, 0, 2000)
    sale(con, 1, "c", 3, 9000)
    con.commit()
    text = analyze.abc_report(p).text
    assert "Продаж за период нет" not in text
    assert text.startswith("Прибыль не посчитать: у 1 товара с продажами нет закупочной цены")


# ─────────────────────────── заказы ───────────────────────────

def test_draft_line_in_whole_som_and_sum_is_exact(db):
    p, con = db
    item(con, "a", "Ибупрофен")
    item(con, "b", "Плитка")
    rows = [{"id": "ибупрофен", "name": "Ибупрофен", "order_qty": 3, "price": "33333.4", "cost_total": "100000.2"},
            {"id": "плитка", "name": "Плитка", "order_qty": 7, "cost_total": "100000"}]  # бумага без price
    d = O.create_draft(con, rows, "DELTA", 1)
    lines = con.execute("SELECT qty, price FROM order_lines WHERE order_id=? ORDER BY id",
                        (d["id"],)).fetchall()
    # 33 333,4 → 33 333; без price: 100 000 / 7 = 14 285,71 → 14 286
    assert [(l["qty"], l["price"]) for l in lines] == [(3, 33333), (7, 14286)]
    # 3 × 33 333 + 7 × 14 286 = 99 999 + 100 002 = 200 001
    assert d["total"] == 200_001
    assert con.execute("SELECT total_uzs FROM orders WHERE id=?", (d["id"],)).fetchone()[0] == 200_001


def test_limit_is_for_the_whole_paper(db):
    p, con = db
    ids = []
    for i, sup in enumerate(("DELTA", "ALFA", "BETA")):
        item(con, "i%d" % i, "Товар %d" % i)
        d = O.create_draft(con, [{"id": "товар %d" % i, "name": "Товар", "order_qty": 4,
                                  "price": 1_000_000}], sup, 1,
                           note=O.ZAYAVKA_NOTE.format("TA-20261024-01"))
        ids.append(d["id"])
    # каждый заказ 4 × 1 000 000 = 4 млн — ниже предела кладовщика 5 млн, а вся заявка 12 млн
    r = O.approve(con, ids[0], 2, CFG)
    assert not r["ok"] and "одна заявка из 3 заказов" in r["reason"]
    # две части отклонили — осталась одна на 4 млн, это кладовщику можно
    assert O.reject(con, ids[1], 1)["ok"] and O.reject(con, ids[2], 1)["ok"]
    assert O.approve(con, ids[0], 2, CFG)["ok"]


def test_line_without_price_only_director(db):
    # строка без цены даёт в сумму 0: бумага на «1 млн» стоит больше,
    # и сколько — не знает никто
    p, con = db
    item(con, "a", "Цемент")
    item(con, "b", "Клей")
    rows = [{"id": "цемент", "name": "Цемент", "order_qty": 1, "price": 1_000_000},
            {"id": "клей", "name": "Клей", "order_qty": 500, "price": 0}]
    d = O.create_draft(con, rows, "DELTA", 1, note=O.ZAYAVKA_NOTE.format("TA-20261024-07"))
    assert d["total"] == 1_000_000
    r = O.approve(con, d["id"], 2, CFG)
    assert not r["ok"] and "строки без цены (1)" in r["reason"] and "только директор" in r["reason"]
    assert O.approve(con, d["id"], 1, CFG)["ok"]


def test_limit_is_per_day_not_per_paper(db):
    # «document --limit 3»: 6 млн режут на три бумаги по 2 млн, и каждая
    # проходила под пределом кладовщика 5 млн
    p, con = db
    ids = []
    for i in range(3):
        item(con, "i%d" % i, "Товар %d" % i)
        d = O.create_draft(con, [{"id": "товар %d" % i, "name": "Товар", "order_qty": 2,
                                  "price": 1_000_000}], "DELTA", 1,
                           note=O.ZAYAVKA_NOTE.format("TA-20261024-1%d" % i))
        ids.append(d["id"])
    assert O.approve(con, ids[0], 2, CFG)["ok"]
    assert O.approve(con, ids[1], 2, CFG)["ok"]               # 4 млн за день — ещё можно
    r = O.approve(con, ids[2], 2, CFG)
    assert not r["ok"]
    assert r["reason"].startswith("сегодня вы уже подтвердили на 4,0 млн, с этой бумагой выходит 6,0 млн.")
    assert O.approve(con, ids[2], 1, CFG)["ok"]               # директору предел не нужен
    # вчерашнее в дневной предел не идёт
    con.execute("UPDATE orders SET approved_at = ? WHERE id IN (?, ?)", (D(1) + "T10:00:00", ids[0], ids[1]))
    item(con, "j", "Ещё товар")
    d = O.create_draft(con, [{"id": "ещё товар", "name": "Ещё товар", "order_qty": 2,
                              "price": 1_000_000}], "DELTA", 1)
    assert O.approve(con, d["id"], 2, CFG)["ok"]


def test_arrival_without_supplier_closes_order(db):
    p, con = db
    item(con, "a", "Ибупрофен")
    stock(con, "a", 1, 1000, 3000)
    buy(con, 20, "p1", "a", 5, 900)                       # раньше брали у DELTA
    d = O.create_draft(con, [{"id": "ибупрофен", "name": "Ибупрофен", "order_qty": 10, "price": 1000}],
                       "DELTA", 1)
    assert O.approve(con, d["id"], 1, CFG)["ok"]
    con.execute("UPDATE orders SET approved_at=? WHERE id=?", (D(5) + "T10:00:00", d["id"]))
    buy(con, 2, "355", "a", 10, 1000)                     # в Billz поставщик не указан («—»)
    con.commit()
    # «Без поставщика» — не поставщик: последний настоящий — DELTA
    assert O.last_supplier_by_item(con)["ибупрофен"] == "DELTA"
    assert O.match_arrivals(con) == [{"order": d["id"], "received": D(2), "ok": True}]


def test_order_to_unknown_supplier_closes_on_any_arrival(db):
    p, con = db
    item(con, "a", "Ибупрофен")
    d = O.create_draft(con, [{"id": "ибупрофен", "name": "Ибупрофен", "order_qty": 10, "price": 1000}], "—", 1)
    assert O.approve(con, d["id"], 1, CFG)["ok"]
    con.execute("UPDATE orders SET approved_at=? WHERE id=?", (D(5) + "T10:00:00", d["id"]))
    buy(con, 2, "p2", "a", 10, 1000)
    con.commit()
    assert O.match_arrivals(con) == [{"order": d["id"], "received": D(2), "ok": True}]


def test_order_keeps_its_item_after_rename(db):
    p, con = db
    item(con, "a", "Ибупрофен старый")
    stock(con, "a", 1, 1000, 3000)
    d = O.create_draft(con, [{"id": "ибупрофен старый", "name": "Ибупрофен", "order_qty": 10, "price": 1000}],
                       "DELTA", 1)
    assert O.approve(con, d["id"], 1, CFG)["ok"]
    # в учёте товар переименовали — ключ по имени сменился
    con.execute("UPDATE items SET name_raw='Ибупрофен новый', name_key='ибупрофен новый' WHERE id='a'")
    con.commit()
    assert O.in_transit(con) == {"ибупрофен новый": 10}
    assert q.in_transit(con) == ({"ибупрофен новый": 10}, {"ибупрофен новый": [d["id"]]})
    assert Z.watch(p, CFG)["orders"][0]["lines"][0]["item_id"] == "ибупрофен новый"


def test_on_the_way_sum_is_only_what_has_not_come(db):
    p, con = db
    item(con, "a", "Ибупрофен")
    item(con, "b", "Плитка")
    d = O.create_draft(con, [{"id": "ибупрофен", "name": "Ибупрофен", "order_qty": 10, "price": 1000},
                             {"id": "плитка", "name": "Плитка", "order_qty": 5, "price": 2000}],
                       "DELTA", 1)
    assert O.approve(con, d["id"], 1, CFG)["ok"]
    con.execute("UPDATE order_lines SET received_qty = CASE item_key WHEN 'ибупрофен' THEN 4 ELSE 5 END "
                "WHERE order_id=?", (d["id"],))
    con.commit()
    o = Z.watch(p, CFG)["orders"][0]
    # весь заказ 10 × 1 000 + 5 × 2 000 = 20 000; едет (10 − 4) × 1 000 + 0 = 6 000
    assert o["total"] == 20_000 and o["left_sum"] == 6_000


# ─────────────────────────── бланк заявки ───────────────────────────

def _row(**kw):
    r = {"daily": 1, "stock": 1, "days_left": 1, "empty_days": 0, "lost_profit": 0}
    r.update(kw)
    return r


def test_paper_qty_times_price_is_line_sum(tmp_path):
    rows = [_row(id="a", name="Ибупрофен", order_qty=3, price="33333.4", cost_total="100000.2"),
            _row(id="b", name="Плитка", order_qty=7, cost_total="100000"),
            _row(id="c", name="Клей", order_qty=1, price=500, cost_total=500,
                 empty_days=2, lost_known=False)]
    doc = build_doc(rows, Party("Мы"), Party("Они"), str(tmp_path))
    # 3 × 33 333 = 99 999; 7 × 14 286 = 100 002; 1 × 500
    assert [(l.qty, l.price, l.total) for l in doc.lines] == \
        [(3, 33333, 99_999), (7, 14286, 100_002), (1, 500, 500)]
    assert doc.total == 200_501                            # 99 999 + 100 002 + 500
    # цены нет — потерю не знаем: «потеря 0 сум» было бы неправдой
    assert "простой 2 дн." in doc.lines[2].basis and "потеря" not in doc.lines[2].basis


def test_paper_weight_qty_has_two_decimals_in_excel(tmp_path):
    openpyxl = pytest.importorskip("openpyxl")
    from src.taminot.render.document import write_xlsx
    doc = build_doc([_row(id="a", name="Гвозди", order_qty=Decimal("12.5"), price=3333, cost_total=0)],
                    Party("Мы"), Party("Они"), str(tmp_path))
    assert doc.lines[0].total == 41_663                    # 12,5 × 3 333 = 41 662,5 → 41 663
    ws = openpyxl.load_workbook(write_xlsx(doc, str(tmp_path))).active
    cell = next(c for row in ws.iter_rows() for c in row if c.column == 5 and c.value == 12.5)
    assert cell.number_format == "# ##0.00"               # «# ##0» напечатал бы 13


# ─────────────────────────── страница поставщиков ───────────────────────────

def _pages(p, order_rows=()):
    from src.taminot.web import pages
    from src.taminot.web.state import _date_ru, _m, _n
    empty = SimpleNamespace(rows=[])
    return pages.build(p, "ru", _m, _n, _date_ru, SimpleNamespace(rows=list(order_rows)),
                       empty, empty, dict(CFG, client="citypharm"))


def test_price_rise_by_day_and_typos_not_summed(db):
    p, con = db
    for iid in ("x", "y", "z"):
        item(con, iid, iid)
    buy(con, 20, "p1", "x", 10, 1000)
    buy(con, 5, "p1", "x", 10, 1100)        # x: +100 за штуку × 10 = 1 000 сверху
    buy(con, 20, "p1", "y", 10, 1)
    buy(con, 5, "p1", "y", 10, 40000)       # y: «рост» с 1 сума — опечатка прихода
    buy(con, 20, "p1", "z", 40, 1750)
    buy(con, 5, "p1", "z", 10, 1000)        # z в один день от двух поставщиков:
    buy(con, 5, "p2", "z", 30, 2000)        # (10 000 + 60 000) / 40 = 1 750 — не дорожал
    con.commit()
    out = _pages(p)
    up = {r["name"]: r for r in out["qimmat"]["rows"]}
    assert set(up) == {"x", "y"} and up["y"]["suspect"] and not up["x"]["suspect"]
    assert out["qimmat"]["text"].startswith(
        "Последняя закупка дороже предыдущей у 1 товара. На последних партиях это 1 000 сум сверху.")
    assert "Ещё у 1 товара прошлая цена в учёте похожа на ошибку" in out["qimmat"]["text"]
    # в план — только настоящий рост, и сумма та же
    plan = next(x for x in out["plan"]["rows"] if x["kind"] == "price")
    assert plan["title"] == "Поговорить о цене: 1 товар дороже прошлой закупки"
    assert plan["sum"]["raw"] == 1000


def test_plan_sum_is_whole_order(db):
    p, con = db
    con.commit()
    rows = [{"cost_total": 1000, "lost_profit": 0} for _ in range(13)]
    plan = next(x for x in _pages(p, rows)["plan"]["rows"] if x["kind"] == "order")
    assert plan["sum"]["raw"] == 13_000                    # все 13, а не верхние 12
    assert plan["title"] == "Заказать то, что кончается: 13 товаров"


# ─────────────────────────── проверка чисел в тексте ───────────────────────────

def test_verify_checks_money_units():
    full = [Decimal("81034500")]
    assert V.verify("Заказ на 81,0 млн", full)[0]
    assert V.verify("Заказ на 0,08 млрд", full)[0]        # 0,0810345 → 0,08
    assert V.verify("Заказ на 81 034 500 сум", full)[0]
    assert V.verify("Buyurtma 81,0 mln soʻm", full)[0]
    # ошибка в тысячу раз раньше проходила: 81,0 есть среди миллионов
    assert V.verify("Заказ на 81,0 млрд", full) == (False, [Decimal("81.0")])
    assert not V.verify("Buyurtma 81,0 mlrd", full)[0]
    assert not V.verify("Заказ на 81 034 500 млн", full)[0]
    assert V.verify("450 тыс", [450_000])[0] and not V.verify("450 тыс", [450_000_000])[0]
    # «суммарно» — не единица: число рядом без масштаба
    assert V.extract_amounts("12 000 суммарно") == [(Decimal("12000"), None)]
    assert V.extract_amounts("12 000 сум.") == [(Decimal("12000"), Decimal(1))]


def test_verify_units_written_as_words():
    # «тысяч», «миллиона», «mlnlik», «soʻmdan» раньше не были единицей:
    # число шло голым и сходилось в любом масштабе
    full = [Decimal("81034500")]
    assert V.verify("Заказ на 81 миллион", full)[0]
    assert V.verify("Заказ на 81 034,5 тысяч", full)[0]
    assert not V.verify("Заказ на 81 тысяч", full)[0]
    assert not V.verify("Заказ на 81 миллиарда", full)[0]
    assert V.verify("Buyurtma 81 mlnlik", full)[0] and not V.verify("Buyurtma 81 mlrdlik", full)[0]
    assert V.verify("25 000 soʻmdan", [25000])[0] and not V.verify("25 soʻmdan", [25000])[0]
    assert V.extract_amounts("12 000 суммарно") == [(Decimal("12000"), None)]


def test_verify_money_tolerance_is_shown_digits():
    # допуск был 0,05 в единицах текста: «1,45 млрд» проходило против
    # 1,40 млрд — 50 млн разницы
    assert not V.verify("Лежит 1,45 млрд", [1_400_000_000])[0]
    assert V.verify("Лежит 1,45 млрд", [1_449_000_000])[0]
    assert V.verify("Лежит 1,4 млрд", [1_449_000_000])[0]
    assert V.verify("Лежит 1 млрд", [1_449_000_000])[0]
    assert not V.verify("Лежит 2 млрд", [1_449_000_000])[0]


def test_verify_does_not_glue_neighbour_numbers():
    # «№5 12 шт» раньше читалось как 512
    assert V.verify("заказ №5 12 шт", [5, 12])[0]
    # и «№5 120 сум» — как 5120
    assert V.extract_amounts("заказ №5 120 сум") == [(Decimal("5"), None), (Decimal("120"), Decimal(1))]
    assert V.extract_amounts("17.10.2026 1 234 сум") == [(Decimal("1234"), Decimal(1))]
    assert V.extract_numbers("1 234 567,5 и 12 345") == [Decimal("1234567.5"), Decimal("12345")]


def test_chat_answer_units_checked_against_screen():
    from src.taminot.web import sprosit as S
    screen = ["Мёртвый сток 626,9 млн, позиций 2011"]
    assert S.chuzhie("Лежит 626,9 млн, это 0,63 млрд.", screen) == []
    assert S.chuzhie("Лежит 626,9 млрд.", screen) == [Decimal("626.9")]
    # число без единицы на экране — масштаб неизвестен, сходится как есть
    assert S.chuzhie("Позиций 2011.", screen) == []


@pytest.mark.parametrize("with_cost", [True, False])
def test_majlis_says_only_numbers_it_computed(db, with_cost):
    from src.taminot.agents import majlis as M
    p, con = db
    _cement(con)
    if with_cost:                                            # себестоимость 900 × 5 шт
        con.execute("UPDATE sales SET cost = 4500, profit = 3000 WHERE item_id = 'a'")
    item(con, "c", "Клей")                                   # продаётся, цены нет нигде
    stock(con, "c", 1, 0, 0)
    for k in range(1, 31):
        sale(con, k, "c", 2, 0)
    item(con, "d1", "Товар", "ART1")                         # дубль карточки
    item(con, "d2", "Товар", "ART1")
    stock(con, "d1", 5, 1000, 2000)
    stock(con, "d2", 7, 1000, 2000)
    con.commit()
    mj = M.build(p, CFG)
    for t in mj.turns:
        ok, strangers = V.verify(t.text, t.numbers, t.names)
        assert ok, (t.agent.key, strangers, t.text)
    last = mj.turns[-1].text
    # у клея цены нет: сумма заявки — без него, и это сказано
    assert "по 2 позициям — у 1 из них закупочной цены нет" in last
