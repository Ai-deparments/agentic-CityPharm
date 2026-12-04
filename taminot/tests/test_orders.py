"""Путь заказа после «да»: в пути, приход, срок, опоздание, платежи.

Своя маленькая база: один товар продаётся по 5 штук в день, на складе 18,
везут 21 день. Числа в ожиданиях посчитаны руками в комментариях.
"""
from datetime import date, timedelta

import pytest

from src.taminot.core import leadtime as LT
from src.taminot.core import lifecycle as L
from src.taminot.db import orders as O
from src.taminot.jobs import analyze, posle_sync, zakazy as Z

TODAY = date.today()
CFG = {"lead_days": 21, "safety_days": 3, "cover_after_days": 14,
       "big_order_uzs": 50_000_000, "storekeeper_limit_uzs": 5_000_000,
       "suppliers_lead_days": {"import": 7, "distributor": 21}}


@pytest.fixture
def db(tmp_path):
    path = str(tmp_path / "t.db")
    con = O.connect(path)
    con.execute("INSERT INTO stores(id, name) VALUES('s1', 'Магазин')")
    con.execute("INSERT INTO suppliers(id, name) VALUES('p1', 'DELTA')")
    con.execute("INSERT INTO items(id, article, name_raw, name_key, unit) "
                "VALUES('i1', 'A1', 'Ибупрофен 200 мг №20', 'ибупрофен 200 мг №20', 'шт')")
    con.execute("INSERT INTO stock_snapshots VALUES(?, 's1', 'i1', 18, 100000, 300000)",
                (TODAY.isoformat(),))
    for k in range(1, 31):     # 30 полных дней до дня выгрузки: его продажи неполные
        con.execute("INSERT INTO sales(sale_date, store_id, item_id, qty, total) "
                    "VALUES(?, 's1', 'i1', 5, 1500000)", ((TODAY - timedelta(days=k)).isoformat(),))
    con.commit()
    O.set_user(con, 1, "Директор", "director")
    O.set_user(con, 2, "Кладовщик", "storekeeper")
    con.close()
    return path


def _morning(db):
    return analyze.morning_order(db, 21, 3, 14)


def _order(db, who=1):
    rep = _morning(db)
    con = O.connect(db)
    d = O.create_draft(con, rep.rows, "DELTA", who, "Директор")
    a = O.approve(con, d["id"], who, CFG)
    con.close()
    return d, a, rep


def test_in_transit_not_ordered_twice(db):
    rep = _morning(db)
    # 5 в день × (21 + 3 + 14) = 190, на складе 18 → 172
    assert rep.rows[0]["order_qty"] == 172
    d, a, _ = _order(db)
    assert a["ok"]
    again = _morning(db)
    assert again.rows == []                       # 18 + 172 в пути — хватает
    assert "уже едут" in again.text


def test_partial_transit_orders_only_the_rest(db):
    con = O.connect(db)
    d = O.create_draft(con, [{"id": "A1", "name": "Ибупрофен", "order_qty": 100,
                              "cost_total": 10_000_000}], "DELTA", 1)
    assert O.approve(con, d["id"], 1, CFG)["ok"]
    con.close()
    rep = _morning(db)
    # 190 − 18 − 100 в пути = 72
    assert rep.rows[0]["order_qty"] == 72
    assert rep.rows[0]["in_transit"] == 100
    assert "№{}".format(d["id"]) in rep.text


def test_rights_and_human_only_steps(db):
    rep = _morning(db)
    con = O.connect(db)
    d = O.create_draft(con, rep.rows, "DELTA", 2, "Кладовщик")
    r = O.approve(con, d["id"], 2, CFG)          # 172 × 100 000 = 17,2 млн > 5 млн
    assert not r["ok"] and "директор" in r["reason"]
    assert not O.approve(con, d["id"], 999, CFG)["ok"]                    # не в списке
    assert not O.move(con, d["id"], "approved", "agent")["ok"]            # агент не подтверждает
    assert not O.move(con, d["id"], "shipped", "agent")["ok"]             # из черновика нельзя
    assert O.approve(con, d["id"], 1, CFG)["ok"]
    assert O.move(con, d["id"], "shipped", "Snabjenets", TODAY, "AWB-1")["ok"]
    assert not O.move(con, d["id"], "sent", "agent")["ok"]                # назад нельзя
    con.close()


def test_arrival_closes_order_and_teaches_lead_time(db):
    d, a, _ = _order(db)
    con = O.connect(db)
    approved = (TODAY - timedelta(days=12)).isoformat()
    con.execute("UPDATE orders SET approved_at=? WHERE id=?", (approved + "T10:00:00", d["id"]))
    # приход двумя партиями: 100 через 9 дней, 72 через 10 — заказ пришёл за 10 дней
    for k, n in ((3, 100), (2, 72)):
        con.execute("INSERT INTO purchases(purchase_date, supplier_id, item_id, qty, price, price_uzs) "
                    "VALUES(?, 'p1', 'i1', ?, 100000, 100000)", ((TODAY - timedelta(days=k)).isoformat(), n))
    # приход до подтверждения не считается
    con.execute("INSERT INTO purchases(purchase_date, supplier_id, item_id, qty, price, price_uzs) "
                "VALUES(?, 'p1', 'i1', 50, 100000, 100000)", ((TODAY - timedelta(days=20)).isoformat(),))
    con.commit()
    con.close()
    r = posle_sync.run(db)
    assert r["orders_received"] == [d["id"]]
    assert posle_sync.run(db)["orders_received"] == []                    # повтор ничего не меняет
    con = O.connect(db)
    s = O.lead_stats(con, CFG)
    con.close()
    assert (s.n, s.p50, s.worst) == (1, 10, 10)
    assert s.by_tz == 21 and s.from_settings                              # меньше 3 заказов — ТЗ берёт настройку

    # «Путь заказа» на дашборде: пришедший уходит из открытых в «приход сделан»
    w = Z.watch(db, CFG)
    assert w["orders"] == [] and [o["id"] for o in w["arrived"]] == [d["id"]]
    assert w["arrived"][0]["received"] == TODAY - timedelta(days=2)
    # через ARRIVED_DAYS дней он из пути пропадает
    con = O.connect(db)
    con.execute("UPDATE orders SET received_date=? WHERE id=?",
                ((TODAY - timedelta(days=Z.ARRIVED_DAYS + 1)).isoformat(), d["id"]))
    con.commit()
    con.close()
    assert Z.watch(db, CFG)["arrived"] == []


def test_lead_time_rule_and_stats():
    hist = [{"ordered": "2026-01-01", "received": (date(2026, 1, 1) + timedelta(days=d)).isoformat()}
            for d in (18, 20, 21, 25, 40)]
    assert LT.real_lead_time(hist, 21) == 40                              # ТЗ: максимум
    s = LT.lead_time_stats(hist, 21)
    assert (s.p50, s.p80, s.worst) == (21, 25, 40)
    assert LT.real_lead_time(hist[:2], 21) == 21                          # мало истории


def test_watch_flags_item_running_out_before_arrival(db):
    d, a, _ = _order(db)
    con = O.connect(db)
    O.move(con, d["id"], "shipped", "Snabjenets", TODAY, "AWB-1", eta=TODAY + timedelta(days=10))
    con.close()
    w = Z.watch(db, CFG)
    o = w["orders"][0]
    assert o["basis"] == "promised" and o["to_go"] == 10
    r = o["risk"][0]
    # хватит на 18 / 5 = 3,6 дня, придёт через 10 → не хватит 5 × 10 − 18 = 32
    assert r["extra_qty"] == 32
    assert r["alternative"]["name"] == "import"                           # 7 дней < 10


def test_dispatcher_speaks_in_majlis_only_with_numbers_it_computed(db):
    from src.taminot.agents import majlis
    from src.taminot.render.verify import verify
    quiet = majlis.build(db, CFG)
    assert "kuzatuvchi" not in [t.agent.key for t in quiet.turns]    # заказов нет — молчит
    d, a, _ = _order(db)
    con = O.connect(db)
    O.move(con, d["id"], "shipped", "Snabjenets", TODAY, "AWB-1", eta=TODAY + timedelta(days=10))
    con.close()
    m = majlis.build(db, CFG)
    t = next(t for t in m.turns if t.agent.key == "kuzatuvchi")
    assert "№{}".format(d["id"]) in t.text and "не хватит 32 шт" in t.text and "import" in t.text
    ok, strangers = verify(t.text, t.numbers, t.names)
    assert ok, strangers


def test_payments_by_terms(db):
    d, a, _ = _order(db)
    cfg = dict(CFG, payment_terms={"default": [{"pct": 30, "when": "approved"},
                                               {"pct": 70, "when": "shipped"}]})
    p = Z.payments(db, cfg)
    soon = [r for r in p["soon"] if r["source"] == "terms"]
    later = [r for r in p["later"] if r["source"] == "terms"]
    # 172 × 100 000 = 17 200 000: 30% сегодня, 70% к оценке отгрузки (через 21 день)
    assert soon[0]["sum"] == 5_160_000 and soon[0]["basis"] == "terms"
    assert later[0]["sum"] == 12_040_000 and later[0]["basis"] == "estimate"
    assert Z.payments(db, CFG)["no_terms"][0]["id"] == d["id"]            # без условий — не планируем


def test_old_database_is_migrated(tmp_path):
    import sqlite3
    path = str(tmp_path / "old.db")
    con = sqlite3.connect(path)
    con.executescript("""
        CREATE TABLE suppliers (id TEXT PRIMARY KEY, name TEXT NOT NULL);
        CREATE TABLE orders (id INTEGER PRIMARY KEY, supplier_id TEXT NOT NULL,
            created_at TIMESTAMP NOT NULL, status TEXT NOT NULL DEFAULT 'draft'
            CHECK (status IN ('draft','approved','rejected','sent','received','cancelled')),
            approved_by INTEGER, approved_at TIMESTAMP, promised_date DATE,
            received_date DATE, total_uzs REAL NOT NULL DEFAULT 0);
        CREATE TABLE order_lines (id INTEGER PRIMARY KEY, order_id INTEGER NOT NULL,
            item_id TEXT NOT NULL, qty REAL NOT NULL, price REAL NOT NULL,
            currency TEXT NOT NULL DEFAULT 'UZS', reason TEXT);
        INSERT INTO suppliers VALUES('p1', 'DELTA');
        INSERT INTO orders(id, supplier_id, created_at, status) VALUES(7, 'p1', '2026-10-01', 'sent');
    """)
    con.close()
    con = O.connect(path)
    assert con.execute("SELECT status FROM orders WHERE id=7").fetchone()[0] == "sent"
    assert O.move(con, 7, "shipped", "agent")["ok"]                       # новый шаг доступен
    assert "received_qty" in O._cols(con, "order_lines")


def test_budget_takes_best_value_first_and_splits_one():
    from src.taminot.core.budget import fit
    rows = [  # потери на сум: a 2,0; b 0,5; c 3,0
        {"id": "a", "order_qty": 10, "cost_total": 1_000_000, "lost_profit": 2_000_000},
        {"id": "b", "order_qty": 10, "cost_total": 2_000_000, "lost_profit": 1_000_000},
        {"id": "c", "order_qty": 10, "cost_total": 500_000, "lost_profit": 1_500_000},
    ]
    f = fit(rows, 2_000_000)
    # c (0,5 млн) + a (1,0 млн) целиком, от b на оставшиеся 0,5 млн — 2 шт по 200 000
    assert [(r["id"], r["take_qty"], r["partial"]) for r in f.take] == \
        [("c", 10, False), ("a", 10, False), ("b", 2, True)]
    assert f.spent == 1_900_000 and f.cut == []
    g = fit(rows, 400_000)
    assert [(r["id"], r["take_qty"]) for r in g.take] == [("c", 8)]
    assert {r["id"] for r in g.cut} == {"a", "b"} and g.cut_lost == 3_000_000


# ─────────────── кнопка под заявкой, собранной в чате (24.10) ───────────────

@pytest.fixture
def knopki(db, tmp_path, monkeypatch):
    """Бумага из чата + перехват Telegram: что ушло бы в группу."""
    import sys
    sys.path.insert(0, "scripts")
    import button_worker as bw
    import document as doc_mod
    import say
    out = str(tmp_path / "documents")
    import os
    os.makedirs(out)
    monkeypatch.setattr(doc_mod, "render_all", lambda d, o: {"html": None, "pdf": None, "xlsx": None})
    real_load = doc_mod.load_items
    monkeypatch.setattr(doc_mod, "load_items", lambda n, o="": real_load(n, o or out))
    sent = []
    monkeypatch.setattr(bw.tg, "call", lambda *a, **k: sent.append(("call", a, k)) or {})
    monkeypatch.setattr(bw.tg, "say", lambda chat, ag, text, **k: sent.append(("say", text, k)) or {})
    monkeypatch.setattr(bw.tg, "send", lambda chat, text, **k: sent.append(("send", text, k)) or {})
    r = doc_mod.make(db, "citypharm", out_dir=out)
    return bw, say, r, sent, out


def _nazhat(bw, db, nomer, who):
    cb = {"id": "q", "data": "zayavka:" + nomer, "message": {"chat": {"id": -1}},
          "from": {"id": who, "first_name": "Т"}}
    bw.handle(cb, db, "citypharm")


def test_chat_application_has_approve_button(knopki):
    import json
    import os
    _, say, r, _, out = knopki
    k = json.loads(say.knopka(os.path.join(out, r["number"] + ".pdf")))
    assert k["inline_keyboard"][0][0]["callback_data"] == "zayavka:" + r["number"]


def test_supplier_blank_has_no_button(db, knopki):
    import os
    _, say, _, _, out = knopki
    import document as doc_mod
    zp = doc_mod.make(db, "citypharm", out_dir=out, for_supplier=True)
    assert zp["number"].startswith("ZP-")
    assert say.knopka(os.path.join(out, zp["number"] + ".pdf")) == ""


def test_button_records_exactly_the_printed_order_once(db, knopki):
    bw, _, r, sent, _ = knopki
    _nazhat(bw, db, r["number"], 1)            # директор — право есть
    _nazhat(bw, db, r["number"], 1)            # второе нажатие
    con = O.connect(db)
    rows = con.execute("SELECT status, total_uzs FROM orders").fetchall()
    con.close()
    assert [x["status"] for x in rows] == ["approved"]
    assert rows[0]["total_uzs"] == float(r["total"])
    assert any("подтвердил" in x[1] for x in sent if x[0] == "say")


def test_button_without_rights_leaves_draft_with_approve_buttons(db, knopki):
    bw, _, r, sent, _ = knopki
    _nazhat(bw, db, r["number"], 999)          # нет в списке
    con = O.connect(db)
    st = [x["status"] for x in con.execute("SELECT status FROM orders")]
    con.close()
    assert st == ["draft"]
    assert any(x[0] == "send" and "ok:" in x[2].get("reply_markup", "") for x in sent)


def test_button_number_cannot_escape_documents_folder(knopki):
    import document as doc_mod
    assert doc_mod.load_items("../../config/clients/citypharm") is None
    assert doc_mod.load_items("TA-20261024-02/../../x") is None


# ───────── кнопка мажлиса: переспрос и срок (29.10, случайное нажатие) ─────────

def _majlis(bw, db, data, who, date=None):
    import time
    cb = {"id": "q", "data": data, "from": {"id": who, "first_name": "Т"},
          "message": {"chat": {"id": -1}, "message_id": 7,
                      "date": int(time.time()) if date is None else date}}
    bw.handle(cb, db, "citypharm")


def _sdelal_zayavku(bw, monkeypatch):
    zvali = []
    monkeypatch.setattr(bw.doc_mod, "make", lambda db, client: zvali.append(1) or
                        {"rows": 0, "files": {}, "number": "TA-x"})
    return zvali


def test_majlis_first_press_only_asks_nothing_in_group(db, knopki, monkeypatch):
    bw, _, _, sent, _ = knopki
    zvali = _sdelal_zayavku(bw, monkeypatch)
    _majlis(bw, db, "make_doc", 5)
    assert zvali == []
    assert not [x for x in sent if x[0] in ("say", "send")]
    edit = [x for x in sent if x[0] == "call" and x[1][0] == "editMessageReplyMarkup"]
    assert edit and "make_doc:da:5" in edit[0][2]["reply_markup"]


def test_majlis_yes_by_same_person_builds_once(db, knopki, monkeypatch):
    bw, _, _, sent, _ = knopki
    zvali = _sdelal_zayavku(bw, monkeypatch)
    _majlis(bw, db, "make_doc:da:5", 5)
    assert zvali == [1]
    assert not any(x[0] == "say" and "принял" in x[1] for x in sent)


def test_majlis_yes_by_other_person_is_refused(db, knopki, monkeypatch):
    bw, _, _, sent, _ = knopki
    zvali = _sdelal_zayavku(bw, monkeypatch)
    _majlis(bw, db, "make_doc:da:5", 6)
    assert zvali == []
    alert = [x for x in sent if x[0] == "call" and x[1][0] == "answerCallbackQuery"]
    assert alert and alert[0][2].get("show_alert") == "true"


def test_majlis_button_from_another_day_is_stale(db, knopki, monkeypatch):
    import time
    bw, _, _, sent, _ = knopki
    zvali = _sdelal_zayavku(bw, monkeypatch)
    vchera = int(time.time()) - 2 * 86400
    _majlis(bw, db, "make_doc", 5, date=vchera)
    _majlis(bw, db, "make_doc:da:5", 5, date=vchera)
    assert zvali == []
    assert not any(x[0] == "call" and x[1][0] == "editMessageReplyMarkup" for x in sent)


def test_majlis_no_restores_button(db, knopki, monkeypatch):
    bw, _, _, sent, _ = knopki
    zvali = _sdelal_zayavku(bw, monkeypatch)
    _majlis(bw, db, "make_doc:net", 5)
    assert zvali == []
    edit = [x for x in sent if x[0] == "call" and x[1][0] == "editMessageReplyMarkup"]
    assert edit and '"make_doc"' in edit[0][2]["reply_markup"]


def test_drafts_of_one_application_come_in_one_message(knopki):
    bw, _, _, sent, _ = knopki
    res = [{"id": n, "supplier": s, "total": 1_000_000, "new": True, "status": "draft",
            "approved": False, "reason": "вас нет в списке"} for n, s in ((1, "A"), (2, "B"), (3, "C"))]
    bw._itog(-1, res, "Т")
    msgs = [x for x in sent if x[0] in ("say", "send")]
    assert len(msgs) == 1
    assert msgs[0][1].count("вас нет в списке") == 1
    for n in (1, 2, 3):
        assert "ok:{}".format(n) in msgs[0][2]["reply_markup"]
