"""Баги из живой группы отдела 24.11 (шаблон).

1. «Qani u?» — кнопка «Утвердить заказ №2» висела под сообщением 26-дневной
   давности: карточку с теми же кнопками можно прислать заново (zakaz karta).
2. «Настоящее количество — 6, а не 5»: черновик можно поправить (zakaz miqdor),
   правка не утверждает и пишется в историю заказа.
3. «Ждёт «да»… N дн. без решения» дважды в день 26 дней подряд и «решений
   не было» каждый вечер: напоминание — только утренний мажлис и только по делу.
4. «Tibbiy niqob теперь 10 шт 8 шт»: было → стало приходит готовыми полями и
   стрелкой, персона не советует зачёркивание.

Своя маленькая база, как в test_orders: один товар по 5 штук в день, на складе 18.
"""
import json
import os
import sys
import time
from datetime import date, timedelta

import pytest

from src.taminot.db import orders as O
from src.taminot.jobs import analyze, zakazy as Z

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

TODAY = date.today()
CHAT = -100500
OWNER, SNAB, STRANGER, SKLAD = 111, 222, 333, 444
CFG = {"lead_days": 21, "safety_days": 3, "cover_after_days": 14,
       "big_order_uzs": 50_000_000, "storekeeper_limit_uzs": 5_000_000,
       "draft_reminder_weekday": "Mon", "draft_reminder_max_days": 7,
       "majlis": {"chat_id": CHAT, "listen": {"owners": [OWNER], "allow": [OWNER], "pul": []}}}


@pytest.fixture
def db(tmp_path):
    path = str(tmp_path / "t.db")
    con = O.connect(path)
    con.execute("INSERT INTO stores(id, name) VALUES('s1', 'Магазин')")
    con.execute("INSERT INTO suppliers(id, name) VALUES('p1', 'DELTA')")
    con.execute("INSERT INTO items(id, article, name_raw, name_key, unit) "
                "VALUES('i1', 'A1', 'Desview teleprompter', 'desview teleprompter', 'шт')")
    con.execute("INSERT INTO stock_snapshots VALUES(?, 's1', 'i1', 18, 100000, 300000)",
                (TODAY.isoformat(),))
    for k in range(1, 31):
        con.execute("INSERT INTO sales(sale_date, store_id, item_id, qty, total) "
                    "VALUES(?, 's1', 'i1', 5, 1500000)", ((TODAY - timedelta(days=k)).isoformat(),))
    con.commit()
    O.set_user(con, 1, "Директор", "director")
    O.set_user(con, SNAB, "Snabjenets", "supply", 5_000_000)
    O.set_user(con, SKLAD, "Кладовщик", "storekeeper", 1_000)
    con.close()
    return path


def _draft(db, qty=5, price=1_200_000, day=None):
    con = O.connect(db)
    d = O.create_draft(con, [{"id": "A1", "name": "Desview teleprompter", "order_qty": qty,
                              "price": price}], "DELTA", None, "агент", day=day)
    con.close()
    assert d["id"], d
    return d["id"]


@pytest.fixture
def gruppa(tmp_path, monkeypatch):
    """Перехват Telegram и журнал группы во временной папке."""
    from src.taminot.agents import tg
    import access
    import load_env
    import zakaz
    import button_worker as bw
    monkeypatch.setattr(tg, "CHAT_LOG", str(tmp_path / "chat.jsonl"))
    monkeypatch.setattr(access, "GRANTS", str(tmp_path / "grants.json"))
    monkeypatch.setattr(access, "SEEN", str(tmp_path / "seen.json"))
    monkeypatch.setattr(load_env, "load", lambda *a, **k: None)
    monkeypatch.setattr(zakaz, "settings", lambda client: CFG)
    monkeypatch.setattr(bw, "settings", lambda client: CFG)
    sent = []

    def send(chat, text, **k):
        sent.append({"chat": chat, "text": text, **k})
        return {"message_id": len(sent)}
    monkeypatch.setattr(tg, "send", send)
    monkeypatch.setattr(tg, "token_for", lambda ag: "0:proba")
    monkeypatch.setattr(bw.tg, "call", lambda *a, **k: sent.append({"call": a, **k}) or {})
    monkeypatch.setattr(bw.tg, "say", lambda chat, ag, text, **k: sent.append({"say": text}) or {})
    return zakaz, bw, sent


_MID = [100]


def _skazal(uid, text="aslida 6 ta, 3 tadan qutida", allowed=True):
    """Человек написал в группу — строка журнала, как пишет inbox. Возвращает номер сообщения."""
    from src.taminot.agents import tg
    _MID[0] += 1
    tg.zapisat(CHAT, "Snabjenets", text, _MID[0], dir="in", from_id=uid, allowed=allowed)
    return _MID[0]


def _status(db, oid):
    con = O.connect(db)
    try:
        return con.execute("SELECT status, total_uzs, rev FROM orders WHERE id=?", (oid,)).fetchone()
    finally:
        con.close()


def _cb(data, who, msg_id=1):
    return {"id": "q", "data": data, "from": {"id": who, "first_name": "Т"},
            "message": {"chat": {"id": CHAT}, "message_id": msg_id, "date": time.time()}}


def _miqdor(zakaz, db, oid, soni, kto, mid, stroka=1, **kw):
    argv = ["--db", db, "miqdor", str(oid), str(stroka), str(soni), "--kto", str(kto), "--msg", str(mid)]
    for k, v in kw.items():
        argv += ["--" + k, v]
    zakaz.main(argv)


def _answers(sent):
    return [x["text"] for x in sent if x.get("call") == ("answerCallbackQuery",)]


# ───────────────────────────── 1. карточка заново ─────────────────────────────

def test_karta_reposts_draft_with_the_same_buttons(db, gruppa, capsys):
    zakaz, bw, sent = gruppa
    oid = _draft(db)
    zakaz.main(["--db", db, "karta", str(oid)])
    card = [x for x in sent if "reply_markup" in x]
    assert len(card) == 1 and card[0]["chat"] == CHAT
    kb = json.loads(card[0]["reply_markup"])["inline_keyboard"]
    # тот же формат, что у кнопок под заявкой — их ловит button_worker
    assert kb == [bw._buttons(oid)] == [O.knopki(oid, 0)]
    assert [b["callback_data"] for b in kb[0]] == ["ok:{}:0".format(oid), "no:{}".format(oid)]
    assert "Desview teleprompter — 5 шт" in card[0]["text"] and "6,0 млн" in card[0]["text"]
    assert "Прислал в группу карточку" in capsys.readouterr().out


def test_karta_of_approved_order_sends_nothing(db, gruppa, capsys):
    zakaz, _, sent = gruppa
    oid = _draft(db)
    con = O.connect(db)
    assert O.approve(con, oid, 1, CFG)["ok"]
    con.close()
    zakaz.main(["--db", db, "karta", str(oid)])
    assert not sent
    assert "уже подтверждён" in capsys.readouterr().out


def test_old_and_new_card_approve_only_once(db, gruppa):
    zakaz, bw, sent = gruppa
    oid = _draft(db)
    zakaz.main(["--db", db, "karta", str(oid)])
    data = json.loads(sent[-1]["reply_markup"])["inline_keyboard"][0][0]["callback_data"]
    bw.handle(_cb(data, 1, msg_id=99), db, "citypharm")              # новая карточка
    bw.handle(_cb("ok:{}".format(oid), 1, msg_id=7), db, "citypharm")  # старая, 29.10
    assert _status(db, oid)["status"] == "approved"
    con = O.connect(db)
    n = con.execute("SELECT COUNT(*) FROM audit_log WHERE action='order_approved'").fetchone()[0]
    con.close()
    assert n == 1
    assert _answers(sent)[-1].startswith("заказ №{} уже подтверждён".format(oid))


def test_old_button_works_while_draft_unchanged(db, gruppa):
    _, bw, _ = gruppa
    oid = _draft(db)
    bw.handle(_cb("ok:{}".format(oid), 1, msg_id=7), db, "citypharm")  # кнопка 29.10 без версии
    assert _status(db, oid)["status"] == "approved"


def test_card_button_still_checks_rights(db, gruppa):
    _, bw, _ = gruppa
    oid = _draft(db)
    ok = O.knopki(oid)[0]["callback_data"]                      # кнопка новой карточки
    bw.handle(_cb(ok, SKLAD), db, "citypharm")       # предел 1000 сум
    bw.handle(_cb(ok, STRANGER), db, "citypharm")    # нет в списке
    assert _status(db, oid)["status"] == "draft"


# ───────────────────────────── 2. правка количества ─────────────────────────────

def test_miqdor_edits_draft_logs_and_reposts_card_without_approving(db, gruppa, capsys):
    zakaz, _, sent = gruppa
    oid = _draft(db, qty=5, price=1_200_000)
    import access
    access.grant(SNAB, OWNER)
    mid = _skazal(SNAB)
    _miqdor(zakaz, db, oid, 6, SNAB, mid, sabab="в коробке по 3", by="Директор")
    out = capsys.readouterr().out
    assert "5 → 6 шт" in out and "НЕ утверждён" in out
    st = _status(db, oid)
    assert st["status"] == "draft" and st["rev"] == 1
    assert st["total_uzs"] == 7_200_000            # 1,2 млн × 6 — тем же правилом, что create_draft
    con = O.connect(db)
    q = con.execute("SELECT qty FROM order_lines WHERE order_id=?", (oid,)).fetchone()[0]
    ev = con.execute("SELECT actor, note FROM order_events WHERE order_id=? ORDER BY id DESC",
                     (oid,)).fetchone()
    au = con.execute("SELECT actor, before_json, after_json FROM audit_log "
                     "WHERE action='order_qty_edit'").fetchone()
    con.close()
    assert q == 6
    # имя — из списка людей, а не из --by агента; причина — слова человека
    assert "Snabjenets" in ev["actor"] and "Директор" not in ev["actor"]
    assert "5 → 6 шт" in ev["note"] and "aslida 6 ta" in ev["note"] and "в коробке по 3" in ev["note"]
    after = json.loads(au["after_json"])
    assert au["actor"] == SNAB and json.loads(au["before_json"])["qty"] == 5
    assert after["qty"] == 6 and after["msg"] == str(mid) and after["agent_by"] == "Директор"
    card = [x for x in sent if "reply_markup" in x]
    assert len(card) == 1 and "ok:{}:1".format(oid) in card[0]["reply_markup"]
    assert "Desview teleprompter — 6 шт" in card[0]["text"] and "7,2 млн" in card[0]["text"]
    assert "5 → 6 шт" in card[0]["text"] and "aslida" not in card[0]["text"]  # причина — в истории


def test_miqdor_needs_money_right(db, gruppa, capsys):
    zakaz, _, sent = gruppa
    oid = _draft(db)
    import access
    access.grant(SKLAD, OWNER)                 # впущен, но кладовщик — права менять деньги нет
    access.grant(STRANGER, OWNER)              # впущен, в users нет
    for kto in (SKLAD, STRANGER):
        _miqdor(zakaz, db, oid, 6, kto, _skazal(kto))
        assert "Не поправил" in capsys.readouterr().out
    # директор из users, но не впущен в группу (выгнан /deny) — тоже нет
    _miqdor(zakaz, db, oid, 6, 1, _skazal(1))
    assert "Не поправил" in capsys.readouterr().out
    assert _status(db, oid)["total_uzs"] == 6_000_000 and not sent


def test_miqdor_needs_the_persons_own_message_with_that_number(db, gruppa, capsys):
    zakaz, _, sent = gruppa
    oid = _draft(db)
    import access
    access.grant(SKLAD, OWNER)
    # 1) сообщения нет в журнале
    _miqdor(zakaz, db, oid, 6, OWNER, 999)
    assert "нет сообщения человека с номером 999" in capsys.readouterr().out
    # 2) кладовщик попросил 100, агент сослался на хозяина и номер сообщения кладовщика
    mid = _skazal(SKLAD, "aslida 100 ta")
    _miqdor(zakaz, db, oid, 100, OWNER, mid)
    assert "написал не id" in capsys.readouterr().out
    # 3) хозяин писал о другом — числа в его сообщении нет
    mid = _skazal(OWNER, "salom, qalaysiz")
    _miqdor(zakaz, db, oid, 6, OWNER, mid)
    assert "нет числа 6" in capsys.readouterr().out
    # 4) старое сообщение
    from src.taminot.agents import tg
    tg.zapisat(CHAT, "x", "6 ta", 555, dir="in", from_id=OWNER, allowed=True)
    rows = [json.loads(l) for l in open(tg.CHAT_LOG, encoding="utf-8")]
    rows[-1]["ts"] -= 4 * 3600
    with open(tg.CHAT_LOG, "w", encoding="utf-8") as fh:
        fh.writelines(json.dumps(r, ensure_ascii=False) + "\n" for r in rows)
    _miqdor(zakaz, db, oid, 6, OWNER, 555)
    assert "старше" in capsys.readouterr().out
    assert _status(db, oid)["total_uzs"] == 6_000_000 and not sent


def test_miqdor_refuses_approved_order_and_bad_qty(db, gruppa, capsys):
    zakaz, _, _ = gruppa
    oid = _draft(db)
    for bad in ("0", "-3", "6.5", "много"):
        _miqdor(zakaz, db, oid, bad, OWNER, _skazal(OWNER, "kerak {} ta".format(bad)))
        assert "Не поправил" in capsys.readouterr().out
    # правка — не новый заказ: 5 → 5000 не правкой
    _miqdor(zakaz, db, oid, 5000, OWNER, _skazal(OWNER, "5000 ta"))
    assert "другой заказ" in capsys.readouterr().out
    con = O.connect(db)
    assert O.approve(con, oid, 1, CFG)["ok"]
    con.close()
    _miqdor(zakaz, db, oid, 6, OWNER, _skazal(OWNER))
    assert "только черновик" in capsys.readouterr().out
    assert _status(db, oid)["total_uzs"] == 6_000_000


def test_old_button_after_edit_does_not_approve_new_card_does_once(db, gruppa):
    zakaz, bw, sent = gruppa
    oid = _draft(db)
    zakaz.main(["--db", db, "karta", str(oid)])                    # карточка версии 0
    v0 = json.loads(sent[-1]["reply_markup"])["inline_keyboard"][0][0]["callback_data"]
    con = O.connect(db)
    assert O.set_line_qty(con, oid, 1, 6, "Snabjenets", SNAB, "в коробке по 3")["ok"]
    con.close()
    for data in ("ok:{}".format(oid), v0):                         # кнопка 29.10 и карточка до правки
        bw.handle(_cb(data, 1, msg_id=7), db, "citypharm")
        assert _status(db, oid)["status"] == "draft"
        assert "поправили после этой карточки" in _answers(sent)[-1]
    zakaz.main(["--db", db, "karta", str(oid)])                    # новая карточка версии 1
    v1 = json.loads(sent[-1]["reply_markup"])["inline_keyboard"][0][0]["callback_data"]
    assert v1 == "ok:{}:1".format(oid)
    bw.handle(_cb(v1, 1, msg_id=99), db, "citypharm")
    bw.handle(_cb(v1, 1, msg_id=99), db, "citypharm")
    assert _status(db, oid)["status"] == "approved"
    said = [x["say"] for x in sent if "say" in x]
    assert len(said) == 1 and "7,2 млн" in said[0]      # группа видит, какую сумму утвердили


def test_zayavka_button_does_not_approve_draft_edited_after_the_paper(db, gruppa):
    _, bw, sent = gruppa
    items = [{"id": "A1", "name": "Desview teleprompter", "order_qty": 5, "price": 1_200_000}]
    res = bw.record(db, "citypharm", items, 999, "Чужой", "TA-1")      # права нет — черновик
    oid = res[0]["id"]
    con = O.connect(db)
    assert O.set_line_qty(con, oid, 1, 6, "Snabjenets", SNAB, "x")["ok"]
    con.close()
    res = bw.record(db, "citypharm", items, 1, "Директор", "TA-1")     # та же бумага, директор
    assert not res[0]["approved"] and "поправили" in res[0]["reason"] and res[0]["rev"] == 1
    assert _status(db, oid)["status"] == "draft"
    bw._itog(CHAT, res, "Директор")
    assert "ok:{}:1".format(oid) in [x for x in sent if "reply_markup" in x][-1]["reply_markup"]


def test_edit_waits_for_approval_lock(db, monkeypatch):
    """Правка не вклинивается между проверкой права и записью «да»."""
    import sqlite3
    oid = _draft(db)
    real = O.user
    vklinilos = []

    def user_and_edit(con, tg_id):
        u = real(con, tg_id)
        c2 = sqlite3.connect(db, timeout=0.2)
        c2.row_factory = sqlite3.Row
        try:
            O.set_line_qty(c2, oid, 1, 50, "Snabjenets", SNAB, "x")
            vklinilos.append(True)
        except sqlite3.OperationalError:          # замок «да» держит базу
            pass
        c2.close()
        return u
    monkeypatch.setattr(O, "user", user_and_edit)
    con = O.connect(db)
    r = O.approve(con, oid, 1, CFG)
    con.close()
    assert r["ok"] and not vklinilos
    st = _status(db, oid)
    assert st["status"] == "approved" and st["total_uzs"] == 6_000_000


def test_zero_price_line_edit_changes_version(db):
    oid = _draft(db, price=0)
    con = O.connect(db)
    assert O.set_line_qty(con, oid, 1, 9, "Snabjenets", SNAB, "x")["ok"]
    r = O.approve(con, oid, 1, CFG, rev=0)        # кнопка до правки — сумма та же (0), но версия нет
    con.close()
    assert not r["ok"] and _status(db, oid)["rev"] == 1


def test_zashita_who_may_edit_order():
    from src.taminot import zashita as Z2
    mj = CFG["majlis"]
    assert Z2.zakaz_pravka(mj, OWNER, [OWNER], None)[0]
    assert Z2.zakaz_pravka(mj, SNAB, [OWNER, SNAB], "supply")[0]
    assert not Z2.zakaz_pravka(mj, SNAB, [OWNER], "supply")[0]          # не впущен
    assert not Z2.zakaz_pravka(mj, SKLAD, [OWNER, SKLAD], "storekeeper")[0]
    assert Z2.zakaz_pravka(dict(mj, listen=dict(mj["listen"], pul=[SKLAD])), SKLAD,
                           [OWNER, SKLAD], "storekeeper")[0]
    assert not Z2.zakaz_pravka(mj, "Snabjenets", [OWNER], None)[0]


def test_boshliq_persona_reposts_card_and_edits_via_commands(tmp_path, monkeypatch):
    import make_personas as mp
    monkeypatch.setattr(mp, "HOME", str(tmp_path))
    mp.write()
    b = (tmp_path / "boshliq" / "CLAUDE.md").read_text(encoding="utf-8")
    assert "ask.sh zakaz karta 2" in b and "Qani u" in b
    assert "ask.sh zakaz miqdor 2 1 6 --kto 123456789 --msg 4521" in b and "не\nутверждает" in b


def test_inbox_shows_message_number():
    import inbox
    out = inbox.render([{"at": "10:00", "who": "Snabjenets", "user_id": SNAB, "mid": 4521,
                         "text": "aslida 6 ta", "to": [], "unknown": []}])
    assert "Snabjenets (id {}, msg 4521) → тебе".format(SNAB) in out


# ───────────────────────────── 3. меньше шума ─────────────────────────────

def _monday_after(d):
    return d + timedelta(days=(7 - d.weekday()) % 7 or 7)


def test_kogo_napomnit_rule():
    d = [{"id": 1, "fp": "a"}, {"id": 2, "fp": "b"}, {"id": 3, "fp": "c"}]
    tue = date(2026, 11, 24)                      # вторник
    mem = {1: {"fp": "a", "day": "2026-11-23"}, 2: {"fp": "OLD", "day": "2026-11-23"}}
    got = {x["id"]: x["why"] for x in Z.kogo_napomnit(d, mem, tue, 0, 7)}
    assert got == {2: "changed", 3: "new"}        # №1 без перемен — до понедельника молчим
    mon = date(2026, 11, 30)
    mem = {1: {"fp": "a", "day": "2026-11-24"}}
    assert [x["why"] for x in Z.kogo_napomnit(d[:1], mem, mon, 0, 7)] == ["weekly"]
    # понедельник пропустили (мажлиса не было) — не реже раза в 7 дней
    mem = {1: {"fp": "a", "day": "2026-11-17"}}
    assert [x["why"] for x in Z.kogo_napomnit(d[:1], mem, tue, 0, 7)] == ["weekly"]
    # сегодня уже напоминали — второй раз нет, даже в понедельник
    mem = {1: {"fp": "a", "day": "2026-11-30"}}
    assert Z.kogo_napomnit(d[:1], mem, mon, 0, 7) == []


def test_reminder_only_when_something_changed_or_weekly(db):
    a, b = _draft(db, qty=5), _draft(db, qty=7)
    tue = _monday_after(TODAY) + timedelta(days=1)
    r1 = Z.report(db, CFG, tue, drafts="reminder")
    assert r1.text.count("Ждёт «да»") == 2
    Z.eslatma_otmetit(db, r1.extra["eslatma"], tue)
    wed = tue + timedelta(days=1)
    r2 = Z.report(db, CFG, wed, drafts="reminder")
    assert "Ждёт «да»" not in r2.text and r2.extra["eslatma"] == []
    con = O.connect(db)
    assert O.set_line_qty(con, b, 1, 9, "Snabjenets", SNAB, "x")["ok"]
    con.close()
    r3 = Z.report(db, CFG, wed, drafts="reminder")
    assert "заказ №{} поменяли".format(b) in r3.text and "№{}".format(a) not in r3.text.split("Ещё")[0]
    assert "Ещё 1 черновик без изменений — напомню в понедельник." in r3.text
    from src.taminot.render.verify import verify
    ok, strangers = verify(r3.text, r3.numbers, r3.names)
    assert ok, strangers
    Z.eslatma_otmetit(db, r3.extra["eslatma"], wed)
    mon = _monday_after(wed)
    r4 = Z.report(db, CFG, mon, drafts="reminder")
    assert r4.text.count("Ждёт «да»") == 2 and "дн. без решения" in r4.text


def test_noon_report_and_custom_block_do_not_repeat_drafts(db, monkeypatch):
    import hisobotlar
    import raspisanie
    _draft(db)
    assert "Ждёт «да»" in Z.report(db, CFG).text            # по вопросу — как раньше
    assert "Ждёт «да»" not in raspisanie.tekst("obed", db, CFG)
    assert "Ждёт «да»" not in hisobotlar.tekst_bloka("zakazy", db, CFG, 10, "ru")


def test_majlis_send_marks_reminded_drafts(db, tmp_path, monkeypatch):
    import majlis as MJ
    from src.taminot.agents import majlis as M
    oid = _draft(db)
    monkeypatch.setattr(MJ, "settings", lambda client: CFG)
    monkeypatch.setattr(MJ, "_metka", lambda day: str(tmp_path / "metka-{}".format(day)))
    monkeypatch.setattr(MJ.time, "sleep", lambda s: None)
    monkeypatch.setattr(MJ.tg, "send", lambda *a, **k: {"message_id": 1})
    monkeypatch.setattr(MJ.tg, "say", lambda *a, **k: {"message_id": 1})
    shown = M.build(db, CFG)
    assert [x["id"] for x in shown.eslatma] == [oid]
    MJ.run(db, "citypharm", send=False)                         # показ — не напоминание
    assert Z._pamyat(db) == {}
    MJ.run(db, "citypharm", send=True)
    assert list(Z._pamyat(db)) == [oid]
    nxt = M.build(db, CFG, TODAY + timedelta(days=1))
    if (TODAY + timedelta(days=1)).weekday() != 0:
        assert "kuzatuvchi" not in [t.agent.key for t in nxt.turns]


def test_evening_itog_silent_when_nothing_changed(db):
    oid = _draft(db)
    t = Z.itog(db).text                         # черновик записали сегодня — есть о чём
    assert t.startswith("За день решений по заказам не было.") and "Ждут «да»" in t
    assert Z.itog(db, TODAY + timedelta(days=1)).text == ""     # назавтра без перемен — молчим
    con = O.connect(db)
    assert O.set_line_qty(con, oid, 1, 6, "Snabjenets", SNAB, "x")["ok"]
    con.close()
    assert "Ждут «да»" in Z.itog(db).text


def test_reminder_defaults_in_config():
    from src.taminot.web.state import settings
    cfg = settings("citypharm", override=False)
    assert cfg["draft_reminder_weekday"] == "Mon" and cfg["draft_reminder_max_days"] == 7
    assert Z.eslatma_sozlama(cfg) == (0, 7)
    assert Z.eslatma_sozlama({"draft_reminder_weekday": "", "draft_reminder_max_days": 0}) == (None, None)


# ───────────────────────────── 4. было → стало ─────────────────────────────

def test_morning_order_gives_old_and_new_qty_with_arrow(db):
    from src.taminot.render.verify import verify
    oid = _draft(db, qty=10)
    rep = analyze.morning_order(db, 21, 3, 14)
    row = rep.rows[0]
    assert row["draft_orders"] == [oid] and row["draft_qty"] == 10 and row["order_qty"] == 172
    assert "в черновике №{} (ждёт «да») стоит 10 шт, сегодня нужно 172: было 10 → стало 172 шт".format(
        oid) in rep.text
    ok, strangers = verify(rep.text, rep.numbers, rep.names)
    assert ok, strangers


def test_persona_says_arrow_not_strikethrough(tmp_path, monkeypatch):
    import make_personas as mp
    monkeypatch.setattr(mp, "HOME", str(tmp_path))
    mp.write()
    for p in tmp_path.glob("*/CLAUDE.md"):
        t = p.read_text(encoding="utf-8")
        assert "~~12 шт~~ 8 шт" not in t.replace("`~~12 шт~~ 8 шт`", ""), p.parent.name
        assert "«было 12 → стало 8 шт»" in t, p.parent.name



# ───────────────────── 6. «@Nazarov701» без слов — не отвечаем ─────────────────────

from test_fayl import _msg, _telegram, papki  # noqa: E402,F401


@pytest.mark.parametrize("text,entities,tishla", [
    ("@Nazarov701", None, True),
    ("  @Nazarov701 @ali_bek ", None, True),
    ("@Nazarov701 !", None, True),
    ("Nazarov", [{"type": "text_mention", "offset": 0, "length": 7, "user": {"id": 5}}], True),
    ("@Nazarov701 qarang, zakaz qani?", None, False),        # есть вопрос — отдаём главному
    ("@citypharm_tahlilchi_bot", None, False),                 # позвали нашего агента
    ("@tahlilchi @Nazarov701", None, False),
    ("salom", None, False),
])
def test_only_human_mentions_detected(text, entities, tishla, monkeypatch):
    import inbox
    monkeypatch.setattr(inbox.tg, "bots", lambda: {"tahlilchi": {"username": "citypharm_tahlilchi_bot"}})
    msg = {"text": text}
    if entities:
        msg["entities"] = entities
    assert inbox.tolko_chuzhie_upominaniya(msg) is tishla


def test_bare_mention_of_a_person_does_not_reach_the_agent(papki, monkeypatch):
    import inbox
    monkeypatch.setattr(inbox.tg, "bots", lambda: {})
    zhurnal = []
    monkeypatch.setattr(inbox.tg, "zapisat", lambda *a, **k: zhurnal.append(a[2]))
    _telegram(monkeypatch, [[{"update_id": 1, "message": _msg(10, text="@Nazarov701")},
                             {"update_id": 2, "message": _msg(11, text="@Nazarov701 zakaz qani?")}]], {})
    rows = inbox.collect("citypharm", once=True, wait=0)
    assert [r["text"] for r in rows] == ["@Nazarov701 zakaz qani?"]
    assert "@Nazarov701" in zhurnal                       # в журнале группы оно есть


# ───────────────────── 7. продажи за период — из Billz, не из таблицы ─────────────────────

@pytest.fixture
def savdo_db(tmp_path):
    """Снимок как у шаблона: продажи с 21.07, две точки, два товара, возврат, неполный последний день."""
    path = str(tmp_path / "s.db")
    con = O.connect(path)
    con.executemany("INSERT INTO stores(id, name) VALUES(?, ?)", [("s1", "Магазин"), ("s2", "Склад-витрина")])
    con.executemany("INSERT INTO items(id, article, name_raw, name_key, unit) VALUES(?,?,?,?, 'шт')",
                    [("i1", "A1", "Desview teleprompter", "desview teleprompter"),
                     ("i2", "B2", "Tibbiy niqob", "tibbiy niqob")])
    d = date(2026, 7, 21)
    chek = 0
    while d <= date(2026, 11, 24):
        nov = d >= date(2026, 11, 1)
        chek += 1
        con.execute("INSERT INTO sales(sale_date, store_id, item_id, qty, total, cost, profit, check_no) "
                    "VALUES(?, 's1', 'i1', ?, ?, ?, ?, ?)",
                    (d.isoformat(), 2 if nov else 1, 2_000_000 if nov else 1_000_000,
                     1_200_000 if nov else 600_000, 800_000 if nov else 400_000, "c%d" % chek))
        chek += 1
        con.execute("INSERT INTO sales(sale_date, store_id, item_id, qty, total, cost, profit, check_no) "
                    "VALUES(?, 's2', 'i2', 1, 500000, 300000, 200000, ?)", (d.isoformat(), "c%d" % chek))
        d += timedelta(days=1)
    con.execute("INSERT INTO sales(sale_date, store_id, item_id, qty, total, cost, profit, check_no) "
                "VALUES('2026-11-10', 's2', 'i2', -1, -500000, -300000, -200000, 'v1')")
    con.commit()
    con.close()
    return path


BUGUN = date(2026, 11, 24)


def test_savdo_period_from_billz(savdo_db):
    import savdo
    out = savdo.hisobot(savdo_db, "01.11.2026", "24.11.2026", bugun=BUGUN)
    # 24 дня: i1 по 2 млн + i2 по 0,5 млн в день, минус возврат 0,5 млн = 59,5 млн
    assert out.startswith("Продажи по данным учёта за 01.11.2026 — 24.11.2026 (24 дня), все точки")
    assert "Выручка: 59,5 млн. Продано: 71 шт." in out
    assert "Прибыль по данным учёта: 23,8 млн — 40,0% от выручки." in out
    assert "Возвраты отдельными строками (уже вычтены): 1 шт на 500 000 сум." in out
    assert "24.11.2026 — день последней выгрузки" in out
    # сравнение — по полным дням: 01–23.11 (23 × 2,5 − 0,5 = 57 млн) против 09–31.10 (23 × 1,5 = 34,5)
    assert ("По полным дням 01.11.2026 — 23.11.2026 против прошлых 09.10.2026 — 31.10.2026: "
            "выручка была 34,5 млн → стала 57,0 млн (+65,2%).") in out
    assert "• Магазин: 48,0 млн (80,7%), 48 шт" in out
    assert "1. Desview teleprompter — 48 шт, 48,0 млн" in out
    assert "слабый: 10.11.2026 — 2,0 млн" in out


def test_savdo_clamps_to_snapshot_and_filters_store(savdo_db):
    import savdo
    out = savdo.hisobot(savdo_db, "01.07", "31.07", bugun=BUGUN)
    assert "начинаются с 21.07.2026 — считаю с этой даты" in out
    assert "(11 дней)" in out and "не сравниваю" in out
    # снимок отстал: дальше 20.11 продаж нет — не «падение», а «нет данных»
    import sqlite3
    con = sqlite3.connect(savdo_db)
    con.execute("DELETE FROM sales WHERE sale_date > '2026-11-20'")
    con.commit()
    con.close()
    out = savdo.hisobot(savdo_db, "01.11.2026", "24.11.2026", bugun=BUGUN)
    assert "Продажи в снимке есть по 20.11.2026 — дальше данных нет" in out
    assert "(20 дней)" in out and "-" not in out.split("против прошлых")[1].split("\n")[0]
    out = savdo.hisobot(savdo_db, "2026-11-01", "2026-11-05", nuqta="склад", bugun=BUGUN)
    assert "точка: Склад-витрина" in out and "Выручка: 2,5 млн" in out and "По точкам" not in out
    assert "Точки «Юнусабад» нет" in savdo.hisobot(savdo_db, "01.11", "05.11", nuqta="Юнусабад", bugun=BUGUN)
    assert "Даты не понял" in savdo.hisobot(savdo_db, "ноябрь", bugun=BUGUN)
    assert "позже конца" in savdo.hisobot(savdo_db, "10.11", "01.11", bugun=BUGUN)


def test_savdo_numbers_pass_law_9_check(savdo_db):
    """Каждое число в ответе — из расчёта: сверяем выручку и сравнение с прямой суммой в базе."""
    import sqlite3
    import savdo
    out = savdo.hisobot(savdo_db, "01.11.2026", "24.11.2026", bugun=BUGUN)
    con = sqlite3.connect(savdo_db)
    rev = con.execute("SELECT SUM(total) FROM sales WHERE sale_date BETWEEN '2026-11-01' AND '2026-11-24'"
                      ).fetchone()[0]
    con.close()
    from src.taminot.core.money import fmt_auto
    assert "Выручка: {}.".format(fmt_auto(rev)) in out


def test_ask_sh_has_savdo_command():
    src = open(os.path.join(ROOT, "scripts", "ask.sh"), encoding="utf-8").read()
    assert 'savdo|sales) shift; svezhest; "$PY" scripts/savdo.py --db "$DB" "$@"' in src








def test_zayavka_after_edit_sends_card_not_bare_button(db, gruppa):
    _, bw, sent = gruppa
    items = [{"id": "A1", "name": "Desview teleprompter", "order_qty": 5, "price": 1_200_000}]
    oid = bw.record(db, "citypharm", items, 999, "Чужой", "TA-2")[0]["id"]
    con = O.connect(db)
    assert O.set_line_qty(con, oid, 1, 6, "Snabjenets", SNAB, "x")["ok"]
    con.close()
    res = bw.record(db, "citypharm", items, 1, "Директор", "TA-2")
    bw._itog(CHAT, res, "Директор")
    s = [x for x in sent if "reply_markup" in x]
    assert len(s) == 1 and "Desview teleprompter — 6 шт" in s[0]["text"]      # карточка со строками
    assert "ok:{}:1".format(oid) in s[0]["reply_markup"]
    assert any("поправили после этой бумаги" in (x.get("say") or "") for x in sent)


def test_miqdor_number_must_stand_alone(db, gruppa, capsys):
    zakaz, _, _ = gruppa
    oid = _draft(db)
    for text in ("6-qatorni 10 ta qil", "№6 kerak", "soat 6:30 da", "1.6 dona"):
        _miqdor(zakaz, db, oid, 6, OWNER, _skazal(OWNER, text))
        assert "нет числа 6" in capsys.readouterr().out, text
    _miqdor(zakaz, db, oid, 6, OWNER, _skazal(OWNER, "aslida 6 ta"))
    assert "Поправил" in capsys.readouterr().out


@pytest.mark.parametrize("msg,tishla", [
    ({"text": "@Nazarov701", "reply_to_message": {"from": {"is_bot": True, "id": 7}}}, False),
    ({"text": "@tahlilci"}, False),
])
def test_mention_answer_to_bot_or_typo_reaches_agent(msg, tishla, monkeypatch):
    import inbox
    monkeypatch.setattr(inbox.tg, "bots", lambda: {})
    assert inbox.tolko_chuzhie_upominaniya(msg) is tishla


def test_persona_routes_period_sales_to_savdo(tmp_path, monkeypatch):
    # City Pharm (04.12): Google-таблицы и полной выгрузки чеков нет —
    # продажи за период только `savdo` по нашему снимку, «не могу» не бывает.
    import make_personas as mp
    monkeypatch.setattr(mp, "HOME", str(tmp_path))
    mp.write()
    b = (tmp_path / "boshliq" / "CLAUDE.md").read_text(encoding="utf-8")
    assert "**Продажи за период — одна команда `savdo`, по нашему снимку учёта.**" in b
    assert "ask.sh savdo 01.11.2026 24.11.2026" in b
    assert "«Не могу» на вопрос о продажах\nне бывает" in b
    for net in ("ask.sh sheets", "ask.sh sotuv", "ask.sh mijoz", "ask.sh voice"):
        assert net not in b, net
    t = (tmp_path / "tahlilchi" / "CLAUDE.md").read_text(encoding="utf-8")
    assert "ask.sh savdo" in t
