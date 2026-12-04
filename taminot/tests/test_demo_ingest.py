"""Демо-сеть City Pharm (src/taminot/ingest/demo.py).

Пока учёт клиента не подключён, на демо держится всё: дашборд, агенты,
снимки экрана. Проверяем, что база выходит одной и той же при том же
seed, в ней есть всё, на чём видно работу отдела (сезон, мёртвый сток,
товар на исходе, долги в обе стороны), и что она честно помечена демо.
"""
import sqlite3
from datetime import date

import pytest

from src.taminot.ingest import demo, svezhest

TODAY = date(2026, 12, 4)


@pytest.fixture(scope="module")
def db(tmp_path_factory):
    p = str(tmp_path_factory.mktemp("demo") / "taminot.db")
    demo.build(p, today=TODAY)
    return p


def _q(p, sql):
    con = sqlite3.connect(p)
    try:
        return con.execute(sql).fetchall()
    finally:
        con.close()


def test_same_seed_same_numbers(db, tmp_path):
    p2 = str(tmp_path / "again.db")
    demo.build(p2, today=TODAY)
    for sql in ("SELECT COUNT(*), SUM(total) FROM sales",
                "SELECT COUNT(*), SUM(qty * price) FROM purchases",
                "SELECT SUM(supply_sum), SUM(paid) FROM billz_supplier_orders"):
        assert _q(db, sql) == _q(p2, sql), sql


def test_pharmacy_shape(db):
    assert 5 <= _q(db, "SELECT COUNT(*) FROM stores")[0][0] <= 8
    assert 150 <= _q(db, "SELECT COUNT(*) FROM items")[0][0] <= 300
    cats = {r[0] for r in _q(db, "SELECT DISTINCT lower(category) FROM items")}
    assert {"dori-darmon", "vitaminlar", "gigiyena", "tibbiy buyumlar", "bolalar uchun"} <= cats
    days = _q(db, "SELECT COUNT(DISTINCT sale_date) FROM sales")[0][0]
    assert days >= 170


def test_flu_season_visible(db):
    """Зимой лекарства от простуды продаются заметно больше, чем летом."""
    def avg(m1, m2):
        return _q(db, "SELECT SUM(s.qty) * 1.0 / COUNT(DISTINCT s.sale_date) FROM sales s "
                      "JOIN items i ON i.id = s.item_id WHERE lower(i.category) = 'dori-darmon' "
                      "AND s.sale_date BETWEEN '{}' AND '{}'".format(m1, m2))[0][0]
    assert avg("2026-11-05", "2026-12-04") > 1.2 * avg("2026-07-01", "2026-07-31")


def test_dead_stock_and_running_out_exist(db):
    dead = _q(db, "SELECT COUNT(*) FROM items i WHERE NOT EXISTS (SELECT 1 FROM sales s "
                  "WHERE s.item_id = i.id AND s.sale_date >= '2026-10-05')")[0][0]
    assert dead >= 5
    zero = _q(db, "SELECT COUNT(DISTINCT item_id) FROM stock_snapshots "
                  "WHERE snapshot_date = (SELECT MAX(snapshot_date) FROM stock_snapshots) AND qty <= 0")[0][0]
    assert zero >= 1


def test_debts_both_sides(db):
    from src.taminot.core import dolg as DL
    rows = _q(db, "SELECT supplier_name, supply_sum, paid, returned FROM billz_supplier_orders")
    owe = {}
    for name, s, paid, ret in rows:
        owe[name] = owe.get(name, 0) + (s or 0) - (ret or 0) - (paid or 0)
    assert any(v > 0 for v in owe.values()), "мы кому-то должны"
    assert any(v < 0 for v in owe.values()), "кто-то должен нам"
    assert DL is not None


def test_marked_as_demo(db):
    assert svezhest.demo(db)
    st = svezhest.sostoyanie(db, "uz")
    assert st["demo"] and "Demo" in st["text"]
    assert "Демо-данные" in svezhest.sostoyanie(db, "ru")["text"]
