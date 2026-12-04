"""Сроки оплаты долгов, напоминание и история оплат (core/dolg.py, db/sroki.py).

Просьба 26.10.2026: долгу назначают срок, за 3 дня до него — напоминание
«срок близко, надо оплатить», и нужна история оплат. В OX сроков у
поставщиков нет, а дат оплат OX не отдаёт: оплаты видны только как
разница снимков накладных между выгрузками (ingest/ox.py). Числа
придуманные.
"""
import importlib.util
import os
from datetime import date, datetime, timedelta

import pytest

from src.taminot.core import dolg as DL
from src.taminot.db import orders as O
from src.taminot.db import sroki as SR
try:
    from src.taminot.ingest import ox
except ImportError:          # копия на Billz: выгрузки OX нет
    ox = None
from src.taminot.jobs import zakazy as Z

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TODAY = date.today()
MLN = 1_000_000
CFG = {"lead_days": 21, "safety_days": 3, "cover_after_days": 14,
       "big_order_uzs": 50_000_000, "storekeeper_limit_uzs": 5_000_000, "napominat_za_dney": 3}


def DD(k: int) -> str:
    return (TODAY + timedelta(days=k)).isoformat()


# ─────────────────────────── счёт ───────────────────────────

def S(srok=3, summa=None, napomnili=None, name="A"):
    return DL.Srok(supplier=name, srok=DD(srok), summa=summa, sozdano="2026-01-01T00:00:00",
                   napomnili=napomnili)


def test_k_oplate_sum_minus_paid_but_not_more_than_debt():
    assert DL.k_oplate(S(summa=50 * MLN), 200 * MLN, 20 * MLN) == 30 * MLN
    assert DL.k_oplate(S(summa=50 * MLN), 10 * MLN, 0) == 10 * MLN       # больше долга не платим
    assert DL.k_oplate(S(summa=50 * MLN), 200 * MLN, 60 * MLN) == 0
    assert DL.k_oplate(S(summa=None), 80 * MLN, 30 * MLN) == 80 * MLN   # весь долг — сам долг


def test_stadiya_by_days():
    for k, st in ((-1, DL.PROSROCHEN), (0, DL.SEGODNYA), (3, DL.SKORO), (4, DL.POZZHE)):
        assert DL.stadiya(S(srok=k, summa=10), 100, 0, TODAY, 3) == st
    assert DL.stadiya(S(srok=-5, summa=10), 100, 10, TODAY, 3) == DL.OPLACHEN


def test_two_reminders_at_most():
    dolgi, op = {"A": 100}, {}
    assert DL.komu_napomnit([S(srok=5, summa=10)], dolgi, op, TODAY, 3) == []
    (s, st, left), = DL.komu_napomnit([S(srok=3, summa=10)], dolgi, op, TODAY, 3)
    assert st == DL.SKORO and left == 10
    assert DL.komu_napomnit([S(srok=1, summa=10, napomnili=DL.SKORO)], dolgi, op, TODAY, 3) == []
    (s, st, _), = DL.komu_napomnit([S(srok=-1, summa=10, napomnili=DL.SKORO)], dolgi, op, TODAY, 3)
    assert st == DL.PROSROCHEN
    assert DL.komu_napomnit([S(srok=-1, summa=10, napomnili=DL.PROSROCHEN)], dolgi, op, TODAY, 3) == []
    assert DL.komu_napomnit([S(srok=1, summa=10)], dolgi, {"A": 10}, TODAY, 3) == []   # уже оплатили


def test_snapshot_diff_gives_oplaty():
    bylo = {"1": {"paid": 0, "outstanding": 100}, "2": {"paid": 50, "outstanding": 50},
            "3": {"paid": 10, "outstanding": 90}, "4": {"paid": 0, "outstanding": 40}}
    stalo = {"1": {"paid": 30, "outstanding": 70}, "2": {"paid": 50, "outstanding": 50},
             "3": {"paid": 0, "outstanding": 100}, "5": {"paid": 7, "outstanding": 3}}
    got = {(e["doc"], e["kak"]): e["summa"] for e in DL.sravnit_nakladnye(bylo, stalo)}
    assert got == {("1", DL.OPLATA): 30, ("3", DL.OTMENA): -10, ("5", DL.OPLATA): 7, ("4", DL.ZAKRYTA): 40}


# ─────────────────────────── база ───────────────────────────

@pytest.fixture
def db(tmp_path):
    if ox is None:
        pytest.skip("выгрузки OX в этой копии нет: сроки на долгах Billz проверены на стенде")
    p = str(tmp_path / "t.db")
    con = O.connect(p)
    con.execute(ox.DEBTS_DDL)
    con.executemany("INSERT INTO suppliers(id, name) VALUES(?,?)",
                    [("10", "Поставщик А"), ("11", "Поставщик Б"), ("12", "Поставщик А")])
    # у А две карточки: склеиваются по имени, 150 − 30 = 120
    con.executemany("INSERT INTO ox_supplier_debts(supplier_id, docs, total, overdue) VALUES(?,?,?,0)",
                    [("10", 2, 150 * MLN), ("12", 1, -30 * MLN), ("11", 1, 40 * MLN)])
    con.commit()
    con.close()
    return p


def test_naznachit_checks(db):
    con = O.connect(db)
    with pytest.raises(SR.Otkaz):
        SR.naznachit(con, "Нет такого", DD(5), None, "", "x")
    with pytest.raises(SR.Otkaz):
        SR.naznachit(con, "Поставщик А", DD(-1), None, "", "x")
    with pytest.raises(SR.Otkaz):
        SR.naznachit(con, "Поставщик А", DD(400), None, "", "x")
    with pytest.raises(SR.Otkaz):
        SR.naznachit(con, "Поставщик А", DD(5), 121 * MLN, "", "x")      # больше долга
    for bad in ("0", "-5", "много", True):
        with pytest.raises(SR.Otkaz):
            SR.naznachit(con, "Поставщик А", DD(5), bad, "", "x")
    with pytest.raises(SR.Otkaz):
        SR.naznachit(con, "Поставщик А", "завтра", None, "", "x")
    with pytest.raises(SR.Otkaz):
        SR.naznachit(con, "Поставщик А", DD(5), None, "я" * 201, "x")
    r = SR.naznachit(con, "Поставщик А", DD(5), "50 000 000", "  обещали  ", "x")
    assert r["summa"] == 50 * MLN and r["dolg"] == 120 * MLN
    # срок без суммы — на весь долг того дня; прежний срок закрыт
    r2 = SR.naznachit(con, "Поставщик А", DD(7), "", "", "x")
    assert r2["summa"] == 120 * MLN
    assert [(s.supplier, s.srok) for s in SR.aktivnye(con)] == [("Поставщик А", DD(7))]
    assert con.execute("SELECT status FROM dolg_sroki WHERE id=?", (r["id"],)).fetchone()[0] == "zamenyon"
    SR.snyat(con, "Поставщик А", "x")
    assert SR.aktivnye(con) == []
    with pytest.raises(SR.Otkaz):
        SR.snyat(con, "Поставщик А", "x")
    con.close()


def test_oplacheno_only_after_srok(db):
    con = O.connect(db)
    con.execute(ox.OPLATY_DDL)
    s = SR.naznachit(con, "Поставщик Б", DD(2), 30 * MLN, "", "x")
    created = con.execute("SELECT sozdano FROM dolg_sroki WHERE id=?", (s["id"],)).fetchone()[0]
    con.executemany("INSERT INTO ox_oplaty(supplier_id, doc_id, summa, zamecheno, kak) VALUES(?,?,?,?,?)",
                    [("11", "d1", 5 * MLN, "2000-01-01T00:00:00", "paid"),
                     ("11", "d1", 8 * MLN, created, "paid")])
    con.commit()
    v = SR.srez(con, TODAY, 3)["Поставщик Б"]
    assert v["oplacheno"] == 8 * MLN and v["ostalos"] == 22 * MLN and v["stadiya"] == DL.SKORO
    con.close()


# ─────────────────────────── выгрузка: оплаты по снимкам ───────────────────────────

class Src:
    """finance_debts по поставщику: накладные из self.docs."""

    def __init__(self, docs):
        self.docs, self.calls = docs, []

    def call(self, name, args):
        assert name == "finance_debts" and args["side"] == "payables"
        self.calls.append(args["supplier_id"])
        return {"currency": "UZS",
                "items": [dict(id=k, importId="N" + k, importTime="2026-09-0{} 10:00".format(k[-1]), dueTime=None, **v)
                          for k, v in self.docs.get(str(args["supplier_id"]), {}).items()]}


def _svod(docs):
    return [{"supplierId": int(sid), "count": len(d), "total": sum(x["outstanding"] for x in d.values())}
            for sid, d in docs.items() if d]


def _sync(con, docs, budget=40, now="2026-10-27T07:30:00"):
    src = Src(docs)
    n = ox.sync_oplaty(con.cursor(), src, _svod(docs), budget, now)
    con.commit()
    return n, src


def test_first_snapshot_is_base_then_oplaty_are_seen(db):
    con = O.connect(db)
    docs = {"10": {"1": {"debt": 100, "paid": 0, "outstanding": 100}, "2": {"debt": 50, "paid": 0, "outstanding": 50}}}
    n, _ = _sync(con, docs)
    assert n["oplaty_sobytiy"] == 0 and n["oplaty_sprosili"] == 1
    # та же сводка — не спрашиваем
    n, src = _sync(con, docs, now="2026-10-28T07:30:00")
    assert src.calls == [] and n["oplaty_sprosili"] == 0
    # оплатили 30 по первой, вторую закрыли целиком
    _sync(con, {"10": {"1": {"debt": 100, "paid": 30, "outstanding": 70}}}, now="2026-10-29T07:30:00")
    ev = con.execute("SELECT doc_id, summa, kak, zamecheno FROM ox_oplaty ORDER BY doc_id").fetchall()
    assert [tuple(r) for r in ev] == [("1", 30, "paid", "2026-10-29T07:30:00"),
                                      ("2", 50, "zakryta", "2026-10-29T07:30:00")]
    # поставщик пропал из сводки — закрыта и последняя, спрашивать нечего
    n, src = _sync(con, {}, now="2026-10-30T07:30:00")
    assert src.calls == []
    assert con.execute("SELECT COUNT(*) FROM ox_debt_docs").fetchone()[0] == 0
    assert con.execute("SELECT summa FROM ox_oplaty WHERE zamecheno LIKE '2026-10-30%'").fetchone()[0] == 70
    con.close()


def test_count_mismatch_writes_nothing(db):
    con = O.connect(db)
    _sync(con, {"10": {"1": {"debt": 100, "paid": 0, "outstanding": 100}}})
    src = Src({"10": {}})                       # ответ потерял накладную
    n = ox.sync_oplaty(con.cursor(), src, [{"supplierId": 10, "count": 1, "total": 60}], 40, "2026-10-28T07:30:00")
    assert n["oplaty_ne_soshlos"] == 1
    assert con.execute("SELECT COUNT(*) FROM ox_oplaty").fetchone()[0] == 0
    assert con.execute("SELECT COUNT(*) FROM ox_debt_docs").fetchone()[0] == 1
    con.close()


def test_budget_postpones_suppliers(db):
    con = O.connect(db)
    n, src = _sync(con, {"10": {"1": {"debt": 1, "paid": 0, "outstanding": 1}},
                         "11": {"2": {"debt": 1, "paid": 0, "outstanding": 1}}}, budget=-1)
    assert src.calls == [] and n["oplaty_ne_uspeli"] == 2
    con.close()


# ─────────────────────────── платежи и напоминание ───────────────────────────

def test_srok_gives_date_in_tolov(db):
    con = O.connect(db)
    SR.naznachit(con, "Поставщик А", DD(2), 50 * MLN, "", "x")
    con.close()
    p = getattr(Z, "pay" + "ments")(db, CFG)
    soon = [r for r in p["soon"] if r["supplier"] == "Поставщик А"]
    assert [(r["basis"], r["sum"]) for r in soon] == [("srok", 50 * MLN)]
    assert [r["sum"] for r in p["nodate"] if r["supplier"] == "Поставщик А"] == [70 * MLN]
    assert p["sum_soon"] + p["sum_nodate"] == 160 * MLN        # долг тот же, поменялась дата


def test_reminder_goes_once(db, tmp_path, monkeypatch):
    con = O.connect(db)
    SR.naznachit(con, "Поставщик А", DD(3), 50 * MLN, "", "x")
    SR.naznachit(con, "Поставщик Б", DD(20), 10 * MLN, "", "x")
    con.close()
    r, ids = Z.napominanie(db, CFG)
    assert "Поставщик А" in r.text and "через 3 дн." in r.text and "Поставщик Б" not in r.text
    assert "Решает человек" in r.text and len(ids) == 1

    spec = importlib.util.spec_from_file_location("raspisanie_s", os.path.join(ROOT, "scripts", "raspisanie.py"))
    R = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(R)
    cfg = dict(CFG, majlis={"chat_id": -1}, napominanie_time="09:00")
    sent = []
    monkeypatch.setattr(R, "settings", lambda client: cfg)
    # отметка дня каждый раз новая — второй раз держит только отметка срока в базе
    monkeypatch.setattr(R, "metka", lambda key, day: str(tmp_path / "{}-{}-{}".format(key, day, len(sent))))
    monkeypatch.setattr(R.tg, "say", lambda chat, agent, text: sent.append((agent.key, text)))
    at = datetime.combine(TODAY, datetime.min.time()).replace(hour=9)
    R.run(db, "citypharm", True, now=at)
    assert [k for k, _ in sent] == ["narxchi"]
    R.run(db, "citypharm", True, now=at)
    assert len(sent) == 1
