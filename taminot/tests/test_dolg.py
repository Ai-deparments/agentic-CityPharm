"""Долги с поставщиками в обе стороны (core/dolg.py) и где они видны.

Требование 26.10.2026: за приход должны были 200 млн, заплатили 250 —
поставщик должен нам 50, и это видно на дашборде и у агента. До этого
переплату и возврат товара после оплаты расчёт молча отбрасывал.
"""
import os
import sqlite3
import subprocess
import sys
from datetime import date, timedelta
from decimal import Decimal
from types import SimpleNamespace

import pytest

from src.taminot.core import dolg as DL
from src.taminot.db import orders as O
from src.taminot.jobs import zakazy as Z

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TODAY = date.today()
CFG = {"lead_days": 21, "safety_days": 3, "cover_after_days": 14,
       "big_order_uzs": 50_000_000, "storekeeper_limit_uzs": 5_000_000}
MLN = 1_000_000


def D(k: int) -> str:
    return (TODAY - timedelta(days=k)).isoformat()


# ─────────────────────────── расчёт по заказу ───────────────────────────

def test_overpaid_200_paid_250_supplier_owes_us_50():
    o = DL.ostatok(DL.Zakaz("ALFA", "№1", total=200 * MLN, paid=250 * MLN))
    assert (o.side, o.amount, o.why) == (DL.ON, 50 * MLN, DL.OVERPAID)


def test_underpaid_we_owe_the_rest():
    o = DL.ostatok(DL.Zakaz("ALFA", "№1", total=200 * MLN, paid=150 * MLN))
    assert (o.side, o.amount, o.why) == (DL.MY, 50 * MLN, DL.UNPAID)


def test_return_after_full_payment_supplier_owes_us():
    z = DL.Zakaz("ALFA", total=100, paid=100, returned=30,
                 accepted_at="2026-10-01T10:00:00", returned_at="2026-10-05T09:00:00")
    o = DL.ostatok(z)
    # платёж не больше заказа — долг дал возврат товара, а не лишний платёж;
    # висит со дня возврата, а не приёмки
    assert (o.side, o.amount, o.why, o.since) == (DL.ON, 30, DL.RETURNED, "2026-10-05T09:00:00")


def test_overpaid_and_returned_counts_as_overpaid():
    o = DL.ostatok(DL.Zakaz("ALFA", total=100, paid=120, returned=30))
    assert (o.side, o.amount, o.why) == (DL.ON, 50, DL.OVERPAID)


def test_refund_closes_the_return():
    # поставщик вернул деньги, и Billz это отметил — квиты
    assert DL.ostatok(DL.Zakaz("ALFA", total=100, paid=100, returned=30, refunded=30)) is None


def test_advance_on_not_accepted_order():
    z = DL.Zakaz("ALFA", total=500, paid=200, accepted=False, created_at="2026-10-02T08:00:00")
    o = DL.ostatok(z)
    assert (o.side, o.amount, o.why, o.since) == (DL.ON, 200, DL.ADVANCE, "2026-10-02T08:00:00")
    assert o.vopros                      # под вопросом: едет или принят другим заказом
    # непринятый без оплаты — не долг ни в одну сторону
    assert DL.ostatok(DL.Zakaz("ALFA", total=500, accepted=False)) is None


def test_return_document_itself_is_skipped():
    assert DL.ostatok(DL.Zakaz("ALFA", total=30, paid=30, accepted=False, kind=DL.VOZVRAT)) is None


def test_remainder_rounded_to_som():
    assert DL.ostatok(DL.Zakaz("ALFA", total="100.4", paid=100)) is None     # 0,4 сума — квиты
    assert DL.ostatok(DL.Zakaz("ALFA", total="100.6", paid=100)).amount == 1


# ─────────────────────────── зачёт по поставщику ───────────────────────────

def test_netting_per_supplier():
    rows = DL.ostatki([DL.Zakaz("A", "1", total=130, paid=100),     # мы A: 30
                       DL.Zakaz("A", "2", total=100, paid=150),     # A нам: 50
                       DL.Zakaz("B", "3", total=100, paid=60),      # мы B: 40
                       DL.Zakaz("C", "4", total=50, paid=50)])      # квиты
    sv = {s.name: s for s in DL.svod(rows)}
    assert set(sv) == {"A", "B"}
    a = sv["A"]
    # «мы ему 30, он нам 50» — это «он должен нам 20», а не две суммы
    assert (a.my, a.on, a.net, a.side, a.left) == (30, 50, -20, DL.ON, 20)
    assert (sv["B"].side, sv["B"].left) == (DL.MY, 40)
    it = DL.itogi(DL.svod(rows))
    assert (it["my"], it["on"], it["n_my"], it["n_on"]) == (40, 20, 1, 1)


def test_fully_netted_supplier_in_neither_total():
    rows = DL.ostatki([DL.Zakaz("A", "1", total=130, paid=100), DL.Zakaz("A", "2", total=100, paid=130)])
    assert len(rows) == 2
    it = DL.itogi(DL.svod(rows))
    assert (it["my"], it["on"], it["n_my"], it["n_on"]) == (0, 0, 0, 0)


def test_advance_and_full_return_stay_out_of_netting():
    # Ревью 26.10: аванс за непринятый товар зачитывался против долга за
    # принятый, и настоящий долг пропадал из «мы должны».
    rows = DL.ostatki([DL.Zakaz("A", "1", total=100, paid=0),                     # мы A: 100
                       DL.Zakaz("A", "2", total=500, paid=100, accepted=False),   # аванс 100
                       DL.Zakaz("A", "3", total=40, paid=40, returned=40)])       # вернули весь: 40
    a = DL.svod(rows)[0]
    assert (a.my, a.on, a.side, a.left, a.vopros, a.n_vopros) == (100, 0, DL.MY, 100, 140, 2)
    it = DL.itogi([a])
    assert (it["my"], it["on"], it["n_my"], it["n_on"]) == (100, 0, 1, 0)


def test_ox_cards_rounded_then_merged():
    # Ревью 26.10: страница долгов округляла после склейки, платежи — по
    # карточкам, и аванс расходился на сумы. Теперь одна функция на обе.
    rows = [{"name": "A", "docs": 1, "total": 100.4, "overdue": 100.4, "b90_plus": 0},
            {"name": "A", "docs": 2, "total": -0.6, "overdue": 0, "b90_plus": 0},
            {"name": None, "docs": 1, "total": -5.5, "overdue": 0},
            {"name": "C", "docs": 1, "total": 0.3, "overdue": 0.3}]
    dolgi, avansy = DL.ox_kartochki(rows)
    # A: 100 − 1 = 99, просрочка не больше долга; C до сума — ноль, квиты
    assert [(d["name"], d["total"], d["overdue"], d["docs"]) for d in dolgi] == [("A", 99, 99, 3)]
    assert [(d["name"], d["total"]) for d in avansy] == [("—", -6)]


# ─────────────────────────── строки Billz ───────────────────────────

def test_billz_rows_return_not_counted_twice_and_dates_it():
    rows = [{"id": "o1", "supplier_name": "ALFA", "name": "Заказ 1", "accepted_at": "2026-09-01T10:00:00",
             "created_at": "2026-09-01T09:00:00", "accepted_qty": 10, "supply_sum": 100, "paid": 100,
             "returned": 30, "type": "supplier_order", "original_id": None, "refunded": 0},
            # сам возврат: его 30 уже сидят в returned исходного заказа
            {"id": "r1", "supplier_name": "ALFA", "name": "Возврат", "accepted_at": "",
             "created_at": "2026-09-10T11:00:00", "accepted_qty": 0, "supply_sum": 30, "paid": 0,
             "returned": 0, "type": DL.VOZVRAT, "original_id": "o1", "refunded": 0}]
    out = DL.ostatki(DL.iz_billz(rows))
    assert [(o.zakaz.doc, o.side, o.amount, o.why, o.since) for o in out] == \
        [("Заказ 1", DL.ON, 30, DL.RETURNED, "2026-09-10T11:00:00")]


def test_billz_rows_from_old_base_without_new_columns():
    # база до 26.10.2026: нет type/original_id/refunded — возврат узнаётся
    # по нулю принятого, оплат у него нет, остатка не даёт
    rows = [{"id": "o1", "supplier_name": "ALFA", "name": "Заказ 1", "accepted_at": "2026-09-01T10:00:00",
             "created_at": None, "accepted_qty": 10, "supply_sum": 100, "paid": 100, "returned": 30},
            {"id": "r1", "supplier_name": "ALFA", "name": "Возврат", "accepted_at": "", "created_at": None,
             "accepted_qty": 0, "supply_sum": 30, "paid": 0, "returned": 0}]
    out = DL.ostatki(DL.iz_billz(rows))
    assert [(o.zakaz.doc, o.side, o.amount, o.why) for o in out] == [("Заказ 1", DL.ON, 30, DL.RETURNED)]


OLD_DDL = """CREATE TABLE billz_supplier_orders (
    id TEXT PRIMARY KEY, supplier_id TEXT, supplier_name TEXT, name TEXT,
    created_at TEXT, accepted_at TEXT, payment_date TEXT, qty REAL,
    accepted_qty REAL, supply_sum REAL, paid REAL, returned REAL)"""








# ─────────────────────────── дашборд и платежи ───────────────────────────

@pytest.fixture
def db(tmp_path):
    path = str(tmp_path / "t.db")
    con = O.connect(path)
    for sid, name in (("p1", "DELTA"), ("p2", "ALFA"), ("p3", "BETA"), ("p4", "GAMMA")):
        con.execute("INSERT INTO suppliers(id, name) VALUES(?, ?)", (sid, name))
    yield path, con
    con.close()


def zakaz(con, oid, sup, total, paid, k=10, returned=0, accepted=True, due=None, kind="supplier_order",
          orig=None, refunded=0):
    con.execute(
        "INSERT INTO billz_supplier_orders(id, supplier_id, supplier_name, name, created_at, accepted_at, "
        "payment_date, qty, accepted_qty, supply_sum, paid, returned, type, original_id, refunded) "
        "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (oid, None, sup, "Заказ " + oid, D(k + 1) + "T09:00:00", D(k) + "T10:00:00" if accepted else "",
         due, 10, 10 if accepted else 0, total, paid, returned, kind, orig, refunded))


def _fill(con):
    zakaz(con, "o1", "ALFA", 200 * MLN, 250 * MLN)                          # ALFA нам 50 млн
    zakaz(con, "o2", "DELTA", 100, 40, due=D(-3))                          # мы DELTA 60
    zakaz(con, "o3", "DELTA", 100, 100, k=20, returned=30)                 # DELTA нам 30
    zakaz(con, "r3", "DELTA", 30, 0, k=3, accepted=False, kind=DL.VOZVRAT, orig="o3")
    zakaz(con, "o4", "BETA", 500, 20, k=5, accepted=False)                  # аванс: BETA нам 20
    con.commit()


def _pages(path):
    from src.taminot.web import pages
    from src.taminot.web.state import _date_ru, _m, _n
    empty = SimpleNamespace(rows=[])
    return pages.build(path, "ru", _m, _n, _date_ru, empty, empty, empty, dict(CFG, client="citypharm"))


def test_debts_page_both_sides(db):
    path, con = db
    _fill(con)
    d = _pages(path)["dolgi"]
    # после зачёта: DELTA 60 − 30 = мы должны 30; нам — ALFA; аванс BETA под вопросом
    assert d["unpaid_total"]["raw"] == 30 and d["owed_total"]["raw"] == 50 * MLN
    assert (d["we_n"], d["owed_n"]) == (1, 1)
    assert (d["check_total"]["raw"], d["check_n"]) == (20, 1)
    rows = {r["order"]: r for r in d["rows"]}
    assert set(rows) == {"Заказ o1", "Заказ o2", "Заказ o3", "Заказ o4"}     # возврат r3 — не строка
    o1, o3 = rows["Заказ o1"], rows["Заказ o3"]
    assert (o1["side"], o1["left"]["raw"], o1["why"]) == ("they", 50 * MLN, "overpaid")
    assert (o3["sum"]["raw"], o3["returned"]["raw"], o3["paid"]["raw"], o3["left"]["raw"]) == (100, 30, 100, 30)
    assert (o3["why"], o3["days"]) == ("returned", 4)                      # со дня возврата
    assert (rows["Заказ o4"]["why"], rows["Заказ o4"]["side"], rows["Заказ o4"]["vopros"]) == ("advance", "they", True)
    assert rows["Заказ o1"]["vopros"] is False
    sup = {r["supplier"]: r for r in d["by_supplier"]}
    assert (sup["DELTA"]["we"]["raw"], sup["DELTA"]["they"]["raw"], sup["DELTA"]["net"]["raw"],
            sup["DELTA"]["side"]) == (60, 30, 30, "we")
    assert (sup["ALFA"]["side"], sup["ALFA"]["net"]["raw"]) == ("they", 50 * MLN)
    assert (sup["BETA"]["side"], sup["BETA"]["they"]["raw"], sup["BETA"]["check"]["raw"]) == ("", 0, 20)
    assert d["note"].startswith("Мы должны 1 поставщику 30 сум. 1 поставщик должен нам 50,0 млн.")
    assert "Под вопросом 1 заказ на 20 сум — в итоги и зачёт не входит" in d["note"]
    assert "1 заказ оплатили, а товар не принят" in d["note"]
    assert "Сам учёт в карточке поставщика долг не ведёт" in d["note"]


def test_suppliers_and_plan_show_both_sides(db):
    path, con = db
    _fill(con)
    out = _pages(path)
    post = {r["name"]: r for r in out["postavshiki"]["rows"]}
    assert (post["DELTA"]["unpaid"]["raw"], post["DELTA"]["owes_us"]["raw"], post["DELTA"]["orders"]) == (30, 0, 2)
    assert (post["ALFA"]["unpaid"]["raw"], post["ALFA"]["owes_us"]["raw"]) == (0, 50 * MLN)
    assert (post["BETA"]["owes_us"]["raw"], post["BETA"]["check"]["raw"]) == (0, 20)
    assert post["GAMMA"]["orders"] == 0                    # заказов нет — «квиты» не скажешь
    plan = {r["kind"]: r for r in out["plan"]["rows"]}
    assert plan["debt"]["title"] == "Рассчитаться с поставщиками: мы должны 1 поставщику"
    assert plan["debt"]["sum"]["raw"] == 30
    assert plan["owed"]["title"] == "Вернуть деньги: 1 поставщик должен нам"
    assert (plan["owed"]["sum"]["raw"], plan["owed"]["urgency"]) == (50 * MLN, "mid")
    # под вопросом — своим пунктом, не в «вернуть деньги»
    assert plan["check"]["title"] == "Проверить 1 заказ под вопросом"
    assert plan["check"]["sum"]["raw"] == 20 and "оплатили, а товар не принят" in plan["check"]["detail"]


def test_debts_page_all_settled(db):
    path, con = db
    zakaz(con, "o1", "ALFA", 100, 100)
    con.commit()
    out = _pages(path)
    assert out["dolgi"]["rows"] == [] and out["dolgi"]["owed_total"]["raw"] == 0
    assert "никто никому не должен" in out["dolgi"]["note"]
    assert not {"debt", "owed"} & {r["kind"] for r in out["plan"]["rows"]}


def test_debts_page_empty_base_is_not_all_settled(db):
    # Ревью 26.10: без единого заказа писали «никто никому не должен».
    path, con = db
    out = _pages(path)
    d = out["dolgi"]
    assert d["empty"] == "Заказов поставщикам в учёте нет — считать долги не из чего."
    assert d["note"].startswith(d["empty"]) and "никто никому" not in d["note"]
    assert (d["unpaid_total"]["fmt"], d["owed_total"]["fmt"]) == ("—", "—")
    assert not {"debt", "owed", "check"} & {r["kind"] for r in out["plan"]["rows"]}


def test_debts_page_ox_client_before_first_sync(db):
    # клиент на OX до первой выгрузки долгов: не «квиты», а «не выгружены»
    from src.taminot.web import pages
    from src.taminot.web.state import _date_ru, _m, _n
    path, con = db
    empty = SimpleNamespace(rows=[])
    d = pages.build(path, "ru", _m, _n, _date_ru, empty, empty, empty,
                    dict(CFG, client="citypharm", source="ox"))["dolgi"]
    assert d["empty"].startswith("Долги из OX ещё не выгружены")
    assert "Billz" not in d["note"]


def test_payments_list_owed_and_mark_offset(db):
    path, con = db
    zakaz(con, "o1", "ALFA", 130, 100, due=D(-3))          # платить ALFA 30 через 3 дня
    zakaz(con, "o2", "ALFA", 100, 150)                     # а ALFA должен нам 50
    zakaz(con, "o3", "DELTA", 100, 60)                    # DELTA: 40, даты нет
    con.commit()
    p = Z.payments(path, CFG)
    soon = {r["doc"]: r for r in p["soon"]}
    assert soon["Заказ o1"]["sum"] == 30 and soon["Заказ o1"]["zachet"] == 50
    assert [(r["doc"], r["sum"], r["basis"]) for r in p["owed"]] == [("Заказ o2", 50, "overpaid")]
    assert p["sum_owed"] == 50 and p["sum_soon"] == 30      # группы — без зачёта
    assert "zachet" not in p["nodate"][0]                    # DELTA нам ничего не должен


def test_offset_mark_once_per_supplier(db):
    # Ревью 26.10: «можно зачесть» стояло на каждой строке поставщика —
    # читалось как «с каждого платежа вычесть 50».
    path, con = db
    zakaz(con, "o1", "ALFA", 130, 100, due=D(-3))          # платить 30 через 3 дня
    zakaz(con, "o5", "ALFA", 140, 100, due=D(5))           # и 40 — просрочено
    zakaz(con, "o2", "ALFA", 100, 150)                     # ALFA должен нам 50
    con.commit()
    p = Z.payments(path, CFG)
    marked = [(r["doc"], r.get("zachet")) for g in ("overdue", "soon", "later", "nodate") for r in p[g]]
    assert marked == [("Заказ o5", 50), ("Заказ o1", None)]


def test_agent_debts_command_prints_both_sides(db):
    path, con = db
    _fill(con)
    env = dict(os.environ, TELEGRAM_BOT_TOKEN="test-dummy", PYTHONDONTWRITEBYTECODE="1")
    out = subprocess.run([sys.executable, "scripts/postavshiki.py", "debts", path], cwd=ROOT, env=env,
                         capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr[-500:]
    text = out.stdout
    assert "Итог после зачёта: мы должны 30 сум (1 пост.), поставщики должны нам 50,0 млн (1 пост.)." in text
    assert "Под вопросом — 20 сум (1 зак.), в итоги и зачёт не входит" in text
    assert "BETA: по заказам мы должны 0 сум, он нам 0 сум → итог: точных долгов нет; под вопросом 20 сум" in text
    assert "под вопросом 20 сум — оплатили, а товар в учёте не принят" in text
    assert "DELTA: по заказам мы должны 60 сум, он нам 30 сум → итог: мы должны 30 сум" in text
    assert "ALFA · " in text and "он должен нам 50,0 млн — переплатили" in text
    assert "вернули товаром 30 сум" in text
    out = subprocess.run([sys.executable, "scripts/postavshiki.py", "suppliers", path], cwd=ROOT, env=env,
                         capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr[-500:]
    beta = [l for l in out.stdout.splitlines() if l.startswith("  BETA")]
    assert beta and "под вопросом 20 сум — оплатили без приёмки или вернули весь заказ, проверить" in beta[0]


# ─────────────────────────── вернули весь заказ ───────────────────────────

def test_full_return_after_payment_is_flagged():
    # весь заказ вернули после оплаты — в Billz так часто исправляют ошибку
    vse = DL.ostatok(DL.Zakaz("ALFA", total=100, paid=100, returned=100))
    chast = DL.ostatok(DL.Zakaz("ALFA", total=100, paid=100, returned=30))
    assert (vse.why, vse.amount, vse.ves) == (DL.RETURNED, 100, True)
    assert (chast.why, chast.ves) == (DL.RETURNED, False)
    assert DL.ostatok(DL.Zakaz("ALFA", total=100, paid=120)).ves is False


def test_debts_page_asks_to_check_full_returns_first(db):
    path, con = db
    zakaz(con, "o1", "ALFA", 100, 100, returned=100)
    con.commit()
    out = _pages(path)
    row = out["dolgi"]["rows"][0]
    assert row["ves"] is True and row["vopros"] is True
    assert row["why_t"].startswith("вернули весь заказ после оплаты")
    assert "1 заказ вернули целиком после оплаты" in out["dolgi"]["note"]
    # пока не проверили — не «поставщик должен нам»
    assert out["dolgi"]["owed_total"]["raw"] == 0
    assert "Точных долгов по отметкам учёта нет" in out["dolgi"]["note"]
    plan = {r["kind"]: r for r in out["plan"]["rows"]}
    assert "owed" not in plan and "вернули целиком" in plan["check"]["detail"]


# ─────────────────────────── зачёт на «Платежах» и «Сегодня» ───────────────────────────

def _zakaz_page(path):
    from src.taminot.web import pages_zakaz
    from src.taminot.web.state import _date_ru, _m, _n
    return pages_zakaz.build(path, "ru", _m, _n, _date_ru, SimpleNamespace(rows=[]), dict(CFG, client="citypharm"))


def test_payments_offset_and_net_owed(db):
    path, con = db
    zakaz(con, "o1", "ALFA", 130, 100, due=D(-3))          # платить ALFA 30
    zakaz(con, "o2", "ALFA", 100, 150)                     # ALFA должен нам 50
    zakaz(con, "o3", "DELTA", 100, 60)                    # DELTA: платить 40
    zakaz(con, "o4", "BETA", 100, 100, returned=100)       # BETA: весь заказ вернули — под вопросом
    con.commit()
    p = Z.payments(path, CFG)
    assert [(z["supplier"], z["pay"], z["owed"], z["net"]) for z in p["zachet"]] == [("ALFA", 30, 50, -20)]
    # как на странице долгов: после зачёта нам должен ALFA 20; BETA — не в зачёте
    assert (p["owed_net"], p["n_owed_net"]) == (20, 1) and p["sum_owed"] == 50
    assert {r["doc"]: r["basis"] for r in p["owed"]} == {"Заказ o2": "overpaid"}
    assert [(r["doc"], r["basis"], r["sum"]) for r in p["check"]] == [("Заказ o4", "returned_all", 100)]
    assert p["sum_check"] == 100
    out = _zakaz_page(path)
    pay = out["bugun"]["pay"]
    assert (pay["owed"]["raw"], pay["n_owed"]) == (20, 1)
    assert out["tolov"]["zachet"][0]["side"] == "they" and out["tolov"]["zachet"][0]["net"]["raw"] == 20
    assert out["tolov"]["owed"]["sum"]["raw"] == 50
    assert out["tolov"]["check"]["sum"]["raw"] == 100
    assert out["tolov"]["check"]["rows"][0]["basis_t"].startswith("вернули весь заказ после оплаты")
    note = out["tolov"]["note"]
    assert "По 1 заказу поставщики должны нам 50 сум" in note and "остаётся 20 сум" in note
    assert "У 1 поставщика долги в обе стороны" in note
    assert "Ещё 1 заказ на 100 сум под вопросом" in note


def test_overview_one_row_per_supplier_name(db, monkeypatch):
    # Ревью 26.10: «Обзор» брал карточки справочника как есть — две
    # карточки одного имени давали две строки, каждую со своим долгом.
    from src.taminot.web import state as S
    path, con = db
    _fill(con)
    con.execute("INSERT INTO suppliers(id, name) VALUES('p3b', 'BETA')")
    con.commit()
    # готовность гоняет весь набор тестов, команда — живые сессии: здесь не нужны
    monkeypatch.setattr(S, "readiness", lambda: {"modules": [], "ready": 0, "total": 0, "tests": {}})
    monkeypatch.setattr(S, "team", lambda: {"members": [], "alive": 0})
    st = S.collect(path, "citypharm", "ru")["suppliers"]
    assert [r["name"] for r in st].count("BETA") == 1
    sup = {r["name"]: r for r in st}
    assert (sup["ALFA"]["they"]["raw"], sup["BETA"]["they"]["raw"], sup["BETA"]["check"]["raw"]) == (50 * MLN, 0, 20)
