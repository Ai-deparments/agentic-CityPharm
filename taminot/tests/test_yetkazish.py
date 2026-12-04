"""Свой срок доставки у поставщика (db/yetkazish.py, queries.lead_po_tovaru).

Просьба клиента 27.10.2026: «taminotchilar bo'yicha srok sozlash» — срок
задают в «Правилах» по поставщику, и заказ по его товарам считается с ним,
а не с общим lead_days. Числа придуманные.
"""
import json

import pytest

from src.taminot.db import orders as O
from src.taminot.db import queries as q
from src.taminot.db import yetkazish as YK


@pytest.fixture
def db(tmp_path):
    p = str(tmp_path / "t.db")
    con = O.connect(p)
    con.executemany("INSERT INTO suppliers(id, name) VALUES(?,?)", [("A", "Поставщик А"), ("B", "Поставщик Б")])
    con.executemany("INSERT INTO items(id, article, name_raw, name_key, unit) VALUES(?,?,?,?,'шт')",
                    [("1", "K-1", "Бинт", "бинт"), ("2", "Ch-2", "Ибупрофен", "ибупрофен")])
    # бинт брали у А, потом у Б — поставщик бинта Б; ибупрофен — только у А
    con.executemany("INSERT INTO purchases(purchase_date, supplier_id, item_id, qty, price, price_uzs) "
                    "VALUES(?,?,?,?,1000,1000)",
                    [("2026-09-01", "A", "1", 50), ("2026-10-01", "B", "1", 20), ("2026-09-15", "A", "2", 30)])
    con.commit()
    con.close()
    return p


def test_bez_sroka_tovarov_net(db):
    con = O.connect(db)
    assert q.lead_po_tovaru(con) == {}


def test_srok_beretsya_u_poslednego_postavshika(db):
    con = O.connect(db)
    YK.naznachit(con, "A", 45, "tester")
    v = q.lead_po_tovaru(con)
    assert v == {"Ch-2": {"days": 45, "supplier": "Поставщик А"}}   # бинт уже у Б, у Б срока нет
    YK.naznachit(con, "B", 10, "tester")
    assert q.lead_po_tovaru(con)["K-1"] == {"days": 10, "supplier": "Поставщик Б"}


def test_granicy_i_neizvestnyy(db):
    con = O.connect(db)
    for plohoe in (0, 121, "abc", None, 2.5):
        with pytest.raises(YK.Otkaz):
            YK.naznachit(con, "A", plohoe, "tester")
    with pytest.raises(YK.Otkaz):
        YK.naznachit(con, "нет такого", 10, "tester")


def test_snyat_i_zhurnal(db):
    con = O.connect(db)
    YK.naznachit(con, "A", 30, "tester")
    r = YK.snyat(con, "A", "tester")
    assert r["days"] is None
    assert q.lead_po_tovaru(con) == {}
    log = [json.loads(a) for (a,) in con.execute(
        "SELECT after_json FROM audit_log WHERE action='yetkazish_muddati' ORDER BY id")]
    assert [x["days"] for x in log] == [30, None] and log[0]["by"] == "tester"


def test_spisok(db):
    con = O.connect(db)
    YK.naznachit(con, "B", 7, "tester")
    rows = {r["id"]: r for r in YK.spisok(con)}
    assert rows["A"]["days"] is None and rows["B"]["days"] == 7
