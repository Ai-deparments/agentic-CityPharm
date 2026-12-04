"""Апгрейд шаблона 02.12: каждый корень из разбора живой группы — свой тест.

Числа в ожиданиях посчитаны руками в комментариях.
"""
from datetime import date, timedelta

import os
import sqlite3

import pytest

from src.taminot.db import orders as O
from src.taminot.db import queries as q
from src.taminot.jobs import analyze

TODAY = date.today()


def D(k: int) -> str:
    return (TODAY - timedelta(days=k)).isoformat()


@pytest.fixture
def db(tmp_path):
    path = str(tmp_path / "t.db")
    con = O.connect(path)
    con.execute("INSERT INTO stores(id, name) VALUES('s1', 'Магазин')")
    con.execute("INSERT INTO stores(id, name) VALUES('wh', 'Склад')")
    con.execute("INSERT INTO suppliers(id, name) VALUES('p1', 'DELTA')")
    yield path, con
    con.close()


def item(con, iid, name, article=""):
    con.execute("INSERT INTO items(id, article, barcode, name_raw, name_key, unit) "
                "VALUES(?, ?, '', ?, ?, 'шт')", (iid, article, name, name.lower()))


def stock(con, iid, qty, cost, price, store="s1", day=None):
    con.execute("INSERT INTO stock_snapshots(snapshot_date, store_id, item_id, qty, cost_price, "
                "sell_price) VALUES(?, ?, ?, ?, ?, ?)",
                (day or TODAY.isoformat(), store, iid, qty, cost, price))


def sale(con, k, iid, qty, total, cost=None, profit=None, store="s1"):
    con.execute("INSERT INTO sales(sale_date, store_id, item_id, qty, total, cost, profit) "
                "VALUES(?, ?, ?, ?, ?, ?, ?)", (D(k), store, iid, qty, total, cost, profit))


def buy(con, k, iid, qty, price):
    con.execute("INSERT INTO purchases(purchase_date, supplier_id, item_id, qty, price, price_uzs) "
                "VALUES(?, 'p1', ?, ?, ?, ?)", (D(k), iid, qty, price, price))


# ───────────── 1. Кончившийся товар не выпадает из заказа ─────────────

def test_sold_out_item_stays_in_order(db):
    """12.11 Desview T12S, 29.11 Nurofen Milky Way: Billz не отдаёт нулевой
    остаток, и товар пропадал из заказа в день, когда кончался."""
    p, con = db
    item(con, "des", "Desview T12S")
    stock(con, "des", 1, 900, 1500, day=D(3))        # 3 дня назад была 1 шт
    for k in range(1, 31):
        sale(con, k, "des", 1, 1500)                  # 1 шт в день
    buy(con, 40, "des", 10, 1000)
    item(con, "x", "Другой товар")                    # снимок сегодня есть
    stock(con, "x", 100, 10, 20)
    con.commit()
    st = q.stock_for_order(con)
    assert st["desview t12s"]["qty"] == 0 and st["desview t12s"]["konchilsya"]
    assert st["desview t12s"]["cost"] == 1000          # последний приход
    assert st["desview t12s"]["price"] == 1500         # 30 × 1 500 / 30
    assert "desview t12s" not in q.stock_by_item(con)  # дашборд — как было
    rep = analyze.morning_order(p, 21, 3, 14)
    r = [x for x in rep.rows if x["id"] == "desview t12s"][0]
    # 1 в день × (21 + 3 + 14) = 38, остаток 0 → 38
    assert r["order_qty"] == 38 and r["stock"] == 0
    assert "Desview T12S — уже кончился" in rep.text


def test_not_sold_and_not_in_stock_is_not_ordered(db):
    p, con = db
    item(con, "old", "Старый")
    stock(con, "old", 5, 100, 200, day=D(40))
    sale(con, 35, "old", 1, 200)                     # продавался вне окна 30 дней
    item(con, "x", "Другой")
    stock(con, "x", 100, 10, 20)
    con.commit()
    assert "старый" not in q.stock_for_order(con)


# ───────────── 2. Передача по себестоимости — не спрос ─────────────

def _sklad_peredacha(con):
    item(con, "a", "Paratsetamol 500 mg №10")
    stock(con, "a", 10, 1000, 2000)
    for k in range(1, 31):
        sale(con, k, "a", 1, 2000, cost=1000, profit=1000)        # розница: 1 шт в день
    # 29.11-подобный день: склад отдал 1 000 шт по себестоимости
    sale(con, 2, "a", 1000, 1_005_000, cost=1_000_000, profit=5_000, store="wh")
    con.commit()


def test_bulk_at_cost_day_is_not_demand(db):
    p, con = db
    _sklad_peredacha(con)
    days = q.opt_kunlar(con)
    assert [(d["store"], d["qty"]) for d in days] == [("Склад", 1000)]
    # спрос — только розница: 30 шт за 30 дней, а не 1 030
    assert q.sold_qty(con, 30)["paratsetamol 500 mg №10"]["qty"] == 30
    st = {s.product_id: s for s in q.item_stats(con, 30)}
    assert st["paratsetamol 500 mg №10"].qty == 30
    r = analyze.morning_order(p, 21, 3, 14).rows[0]
    # 1 в день × 38 − 10 = 28; с передачей было бы ~34 в день и тысячи штук
    assert r["order_qty"] == 28


def test_wholesale_with_margin_stays_sales(db):
    p, con = db
    item(con, "a", "Ибупрофен")
    stock(con, "a", 10, 1000, 2000)
    # B2B 30.11: 173 шт с наценкой ~10% — это продажа, её не трогаем
    sale(con, 2, "a", 173, 190_300, cost=173_000, profit=17_300, store="wh")
    con.commit()
    assert q.opt_kunlar(con) == []
    assert q.sold_qty(con, 30)["ибупрофен"]["qty"] == 173


def test_savdo_report_names_excluded_transfer(db):
    import importlib.util, os
    p, con = db
    _sklad_peredacha(con)
    con.close()
    spec = importlib.util.spec_from_file_location(
        "savdo", os.path.join(os.path.dirname(__file__), "..", "scripts", "savdo.py"))
    savdo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(savdo)
    txt = savdo.hisobot(p, D(10), D(1))
    assert "Не считаю продажей: Склад" in txt and "1000 шт" in txt
    assert "Продано: 10 шт" in txt                       # 10 дней розницы по 1 шт


# ───────────── 3. Продажи по часам дня (02.12 «в разрезе часов») ─────────────



# ───────────── 4. ask.sh help знает все команды, sql не молчит об обрезке ─────────────

def _ask(db_path, *args):
    import os, subprocess
    root = os.path.join(os.path.dirname(__file__), "..")
    env = dict(os.environ, TAMINOT_DB=db_path, TAMINOT_LIVE="0")
    r = subprocess.run([os.path.join(root, "scripts", "ask.sh")] + list(args),
                       capture_output=True, text=True, env=env, timeout=60)
    return r.returncode, r.stdout + r.stderr


def test_help_lists_every_command(db):
    p, _ = db
    code, out = _ask(p, "help")
    assert code == 0
    # 24.11 help показывал 14 команд — агент не знал про savdo, excel, zakaz
    for cmd in ("order", "savdo", "excel", "zakaz", "hisobot", "masul", "debts", "sync"):
        assert cmd in out, cmd
    code, out = _ask(p, "nimadir")
    assert code == 2 and "Нет команды «nimadir»" in out and "savdo" in out


def test_sql_pragma_and_truncation_note(db):
    p, con = db
    item(con, "a", "A")
    for k in range(60):
        sale(con, k + 1, "a", 1, 100)
    con.commit()
    code, out = _ask(p, "sql", "PRAGMA table_info(sales)")
    assert code == 0 and "sale_date" in out
    code, out = _ask(p, "sql", "SELECT sale_date FROM sales")
    assert "показаны первые 50 строк" in out
    code, out = _ask(p, "sql", "DELETE FROM sales")
    assert code == 2 and "можно только SELECT" in out


# ───────────── 5. say.py: подпись после --document ─────────────

def test_say_caption_after_document_is_accepted():
    """14.11, 16.11, 29.11: «say.py boshliq --document F "подпись"» падал на
    argparse (unrecognized arguments), агент тратил круг на повтор."""
    import os, subprocess, sys
    root = os.path.join(os.path.dirname(__file__), "..")
    dead = "http://127.0.0.1:9"
    env = dict(os.environ, https_proxy=dead, HTTPS_PROXY=dead, http_proxy=dead,
               HTTP_PROXY=dead, no_proxy="", NO_PROXY="", TAMINOT_ICHKI_ISMLAR="рустам")
    r = subprocess.run([sys.executable, os.path.join(root, "scripts", "say.py"), "boshliq",
                        "--document", "data/documents/net.xlsx", "Файл для Рустама"],
                       cwd=root, env=env, capture_output=True, text=True, timeout=60)
    assert "unrecognized arguments" not in r.stderr
    # дальше сработал замок имени — значит, подпись разобрана как текст
    assert "Не отправил" in r.stderr


# ───────────── 6. masul: запасные боты и честный ответ о недоставке ─────────────

def test_masul_tries_every_bot_and_says_when_not_delivered(tmp_path, monkeypatch):
    import os, sys
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
    import masul as S
    monkeypatch.setattr(S, "ZHURNAL", str(tmp_path / "s.jsonl"))
    monkeypatch.setattr(S, "_tokeny", lambda: ["t-boshliq", "t-narxchi"])
    monkeypatch.setattr(S, "settings", lambda c: {"majlis": {"listen": {"owners": [100000001]}}})
    tried = []

    def send(uid, text, _token=None, **k):
        tried.append(_token)
        if _token == "t-boshliq":
            raise S.tg.TelegramError("sendMessage 400: chat not found")
        return {}
    monkeypatch.setattr(S.tg, "send", send)
    r = S.skazat("boshliq", "нужна команда по часам")
    assert tried == ["t-boshliq", "t-narxchi"] and r["doshlo"] == [100000001]

    def net(uid, text, _token=None, **k):
        raise S.tg.TelegramError("sendMessage 400: chat not found")
    monkeypatch.setattr(S.tg, "send", net)
    r = S.skazat("boshliq", "ещё")
    assert r["doshlo"] == [] and "chat not found" in r["oshibki"][0]


def test_masul_cli_warns_not_to_promise(tmp_path):
    src = open(os.path.join(os.path.dirname(__file__), "..", "scripts", "masul.py"),
               encoding="utf-8").read()
    assert "НЕ пиши «передал ответственному»" in src


# ───────────── 7. Персоны: проверить до «не могу», не обещать, копировать ─────────────

def test_personas_have_0212_rules(tmp_path, monkeypatch):
    import sys
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
    import make_personas as mp
    monkeypatch.setattr(mp, "HOME", str(tmp_path))
    assert mp.write() > 0
    for name in ("boshliq", "qorovul", "tahlilchi"):
        t = (tmp_path / name / "CLAUDE.md").read_text(encoding="utf-8")
        assert "Сначала проверь, потом говори «не могу»" in t
        assert "ask.sh savdo" in t and "ask.sh sotuv" not in t   # sotuv убран (City Pharm)
        assert "«НЕ ДОШЛО»" in t and "нет\nслов «передал ответственному»" in t
        assert "копией из вывода команды" in t
        assert "Одна команда — один вызов Bash" in t
        assert "{root}" not in t


def test_quality_names_transfer_day(db):
    p, con = db
    _sklad_peredacha(con)
    rep = analyze.data_quality(p)
    assert "Склад {}: 1 000 шт ушли почти по себестоимости".format(D(2)) in rep.text \
        or "Склад {}: 1000 шт ушли почти по себестоимости".format(D(2)) in rep.text
    assert "не беру" in rep.text


def test_quality_transfer_line_passes_number_check(db):
    from src.taminot.render import verify as V
    p, con = db
    _sklad_peredacha(con)
    rep = analyze.data_quality(p)
    assert V.verify(rep.text, rep.numbers, getattr(rep, "names", []) or [])[0]
