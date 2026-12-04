"""Расписание отчётов и мажлиса: время из настроек, раз в день, догон.

Просьба 24.10: в настройках менять, когда уходят утренний, обеденный и
вечерний отчёты и во сколько мажлис. Время — тип «ЧЧ:ММ» в
web/nastroyki.py, отправка — scripts/raspisanie.py.
"""
import importlib.util
import os
import shutil
import sys
import types
from datetime import date, datetime

import pytest

from src.taminot.db import orders as O
from src.taminot.jobs import zakazy as Z
from src.taminot.web import nastroyki as N
from src.taminot.web import state as STATE

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CLIENT = "citypharm"


@pytest.fixture
def root(tmp_path, monkeypatch):
    cfg = tmp_path / "config" / "clients"
    cfg.mkdir(parents=True)
    shutil.copy(os.path.join(ROOT, "config", "settings.default.yaml"), tmp_path / "config")
    shutil.copy(os.path.join(ROOT, "config", "clients", CLIENT + ".yaml"), cfg)
    monkeypatch.setattr(N, "ROOT", str(tmp_path))
    monkeypatch.setattr(STATE, "ROOT", str(tmp_path))
    return tmp_path


# ─────────────────────────── настройка «время» ───────────────────────────

def test_time_setting_is_saved_and_shown(root):
    r = N.izmenit(CLIENT, "report_noon", "9:30", "x")
    assert (r["value"], r["value_fmt"], r["overridden"]) == ("09:30", "09:30", True)
    assert STATE.settings(CLIENT)["report_noon"] == "09:30"
    row = next(x for x in N.stranica(CLIENT, "ru") if x["key"] == "report_noon")
    assert (row["type"], row["group"], row["time"], row["editable"]) == ("time", "schedule", "09:30", True)
    assert row["default"] == "13:00"


def test_majlis_time_goes_inside_majlis_block(root):
    chat = STATE.settings(CLIENT)["majlis"]["chat_id"]
    N.izmenit(CLIENT, "majlis_time", "07:45", "x")
    mj = STATE.settings(CLIENT)["majlis"]
    # время поменялось, а группа и остальное из yaml на месте
    assert mj["time"] == "07:45" and mj["chat_id"] == chat
    assert "majlis_time" not in STATE.settings(CLIENT)
    r = N.izmenit(CLIENT, "majlis_time", None, "x")
    assert r["value"] == STATE.settings(CLIENT, override=False)["majlis"]["time"]
    assert STATE.settings(CLIENT)["majlis"]["time"] == r["value"]


@pytest.mark.parametrize("value", ["25:00", "08:60", "8", "", 805, "8:5", "08:05:00"])
def test_bad_time_refused(root, value):
    with pytest.raises(N.Otkaz) as e:
        N.izmenit(CLIENT, "report_morning", value, "x")
    assert e.value.code == 400
    assert STATE.settings(CLIENT)["report_morning"] == "08:05"


def test_hand_edited_bad_time_ignored(root):
    import json
    with open(N.put(CLIENT), "w", encoding="utf-8") as fh:
        json.dump({"values": {"report_evening": "вечером", "majlis_time": "06:00"}}, fh)
    cfg = STATE.settings(CLIENT)
    assert cfg["report_evening"] == "18:00"
    assert cfg["majlis"]["time"] == "06:00"


# ─────────────────────────── отправка по расписанию ───────────────────────────

def _rasp():
    p = os.path.join(ROOT, "scripts", "raspisanie.py")
    spec = importlib.util.spec_from_file_location("raspisanie_t", p)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


@pytest.fixture
def R(tmp_path, monkeypatch):
    m = _rasp()
    cfg = {"report_morning": "08:05", "report_noon": "13:00", "report_evening": "18:00",
           "majlis": {"time": "09:00", "chat_id": -1}}
    sent, majlis = [], []
    monkeypatch.setattr(m, "settings", lambda client: cfg)
    monkeypatch.setattr(m, "metka", lambda key, day: str(tmp_path / "{}-{}".format(key, day)))
    monkeypatch.setattr(m, "tekst", lambda kind, db, c: "" if kind == "obed" else "текст " + kind)
    monkeypatch.setattr(m.tg, "say", lambda chat, agent, text: sent.append((agent.key, text)))
    fake = types.ModuleType("majlis")
    fake.run = lambda db, client, send: majlis.append(send) or {"sent": 5}
    monkeypatch.setitem(sys.modules, "majlis", fake)
    m.t_cfg, m.t_sent, m.t_majlis = cfg, sent, majlis
    return m


def _at(h, mi):
    return datetime(2026, 10, 26, h, mi)


def test_report_goes_once_a_day(R):
    assert R.run("db", CLIENT, True, now=_at(8, 4)) == []          # ещё рано
    R.run("db", CLIENT, True, now=_at(8, 5))
    R.run("db", CLIENT, True, now=_at(8, 6))
    assert R.t_sent == [("tahlilchi", "текст utro")]


def test_late_wakeup_catches_up_but_not_forever(R):
    R.run("db", CLIENT, True, now=_at(9, 30))      # мак проснулся: утро догоняем
    assert [k for k, _ in R.t_sent] == ["tahlilchi"]
    assert R.t_majlis == [True]
    R.t_sent.clear()
    R.run("db", CLIENT, True, now=_at(19, 40))     # вечер опоздал на 100 мин — молчим
    assert R.t_sent == []


def test_empty_report_is_not_sent_and_not_retried(R):
    out = R.run("db", CLIENT, True, now=_at(13, 0))
    assert out == [("report_noon", "нечего сказать")] and R.t_sent == []
    assert R.run("db", CLIENT, True, now=_at(13, 1)) == []


def test_majlis_marked_before_sending(R):
    def boom(db, client, send):
        raise RuntimeError("сеть")
    sys.modules["majlis"].run = boom
    # сбой одного пункта — строкой в лог, остальные пункты идут дальше
    assert ("majlis_time", "упал: сеть") in R.run("db", CLIENT, True, now=_at(9, 0))
    # сбой посередине — второго мажлиса через минуту не будет
    assert R.run("db", CLIENT, True, now=_at(9, 1)) == []


def test_time_from_dashboard_is_used_and_can_be_off(R):
    R.t_cfg["report_evening"] = "20:15"
    R.t_cfg["report_morning"] = ""
    show = dict(R.run("db", CLIENT, False))
    assert show["report_evening"] == "20:15" and show["report_morning"] == "выключен"
    R.run("db", CLIENT, True, now=_at(18, 0))
    assert R.t_sent == []
    R.run("db", CLIENT, True, now=_at(20, 15))
    assert R.t_sent == [("boshliq", "текст vecher")]


def test_show_sends_nothing(R):
    R.run("db", CLIENT, False)
    assert R.t_sent == [] and R.t_majlis == []


# ─────────────────────────── вечерний итог ───────────────────────────

@pytest.fixture
def db(tmp_path):
    path = str(tmp_path / "t.db")
    con = O.connect(path)
    con.execute("INSERT INTO suppliers(id, name) VALUES('p1', 'DELTA')")
    con.execute("INSERT INTO items(id, article, name_raw, name_key, unit) "
                "VALUES('i1', 'A1', 'Ибупрофен', 'ибупрофен', 'шт')")
    con.commit()
    O.set_user(con, 1, "Директор", "director")
    con.close()
    return path


def _draft(db, cost, qty=10):
    con = O.connect(db)
    d = O.create_draft(con, [{"id": "A1", "name": "Ибупрофен", "order_qty": qty,
                              "cost_total": cost}], "DELTA", 1)
    con.close()
    assert d["id"], d
    return d["id"]


def test_evening_silent_on_empty_day(db):
    assert Z.itog(db).text == ""


def test_evening_counts_today(db):
    a = _draft(db, 2_000_000)
    _draft(db, 1_000_000, qty=5)   # другой расчёт — другой черновик
    con = O.connect(db)
    assert O.approve(con, a, 1, {"big_order_uzs": 50_000_000})["ok"]
    con.close()
    t = Z.itog(db).text
    assert "Сегодня подтвердили 1 заказ на 2,0 млн." in t
    assert "Ждут «да»: 1 заказ на 1,0 млн." in t
    assert "Фикрим:" in t
    # другой день, за который ничего не поменялось: молчим (24.11) — о
    # черновиках утром скажет мажлис, «решений не было» каждый вечер — шум
    assert Z.itog(db, date(2099, 1, 1)).text == ""
