"""Вкл/выкл у каждого пункта расписания (просьба 28.10: «чтобы их можно было
выключать и включать… и чтобы агент тоже их мог менять, во всех дашбордах»).

Флаг — в настройках клиента рядом со временем (web/nastroyki.py, ключ
<время>_on), меняют дашборд (POST /api/settings) и агент (ask.sh jadval /
hisobot off|on). scripts/raspisanie.py выключенное не шлёт и пишет в лог
одну строку в его время.
"""
import importlib.util
import json
import os
import shutil
import sys
import types
from datetime import datetime

import pytest

from src.taminot.web import nastroyki as N
from src.taminot.web import state as STATE

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CLIENT = os.path.basename(sorted(
    f for f in os.listdir(os.path.join(ROOT, "config", "clients")) if f.endswith(".yaml")
    and not f.startswith("_"))[0])[:-5]


def _mod(name):
    spec = importlib.util.spec_from_file_location(name + "_j", os.path.join(ROOT, "scripts", name + ".py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


@pytest.fixture
def root(tmp_path, monkeypatch):
    shutil.copytree(os.path.join(ROOT, "config"), tmp_path / "config",
                    ignore=shutil.ignore_patterns("*.override.json*", "*.hisobotlar.json*"))
    monkeypatch.setattr(N, "ROOT", str(tmp_path))
    monkeypatch.setattr(STATE, "ROOT", str(tmp_path))
    return tmp_path


def _row(key, lang="ru"):
    return next(x for x in N.stranica(CLIENT, lang) if x["key"] == key)


# ─────────────────────────── настройка ───────────────────────────

def test_kazhdaya_stroka_vremeni_s_pereklyuchatelem(root):
    for r in N.stranica(CLIENT, "ru"):
        if r.get("type") == "time":
            assert r["on"] is True and r["on_key"] == r["key"] + N.VKL


def test_vykl_ne_teryaet_vremya(root):
    N.izmenit(CLIENT, "report_noon", "13:30", "x")
    r = N.izmenit(CLIENT, "report_noon_on", False, "Aziz")
    assert r["value"] is False
    cfg = STATE.settings(CLIENT)
    assert cfg["report_noon"] == "13:30" and not N.vklyuchen(cfg, "report_noon")
    row = _row("report_noon")
    assert (row["on"], row["time"], row["on_by"]) == (False, "13:30", "Aziz")
    N.izmenit(CLIENT, "report_noon_on", "on", "Aziz")
    cfg = STATE.settings(CLIENT)
    assert cfg["report_noon"] == "13:30" and N.vklyuchen(cfg, "report_noon")
    # мажлис: флаг сверху, время внутри majlis — тоже работает
    N.izmenit(CLIENT, "majlis_time_on", False, "x")
    assert not N.vklyuchen(STATE.settings(CLIENT), "majlis_time")


@pytest.mark.parametrize("v", ["может", 5, None.__class__, "", [1]])
def test_plohoy_flag(root, v):
    with pytest.raises(N.Otkaz) as e:
        N.izmenit(CLIENT, "report_morning_on", v if v is not None.__class__ else {}, "x")
    assert e.value.code == 400


def test_staroe_off_vklyuchaetsya_flagom(root):
    N.izmenit(CLIENT, "report_evening", "off", "x")        # как выключали до 28.10
    assert _row("report_evening")["on"] is False
    N.izmenit(CLIENT, "report_evening_on", True, "x")
    cfg = STATE.settings(CLIENT)
    assert cfg["report_evening"] == "18:00" and N.vklyuchen(cfg, "report_evening")


def test_vygruzka_tolko_u_ox(root):
    keys = {r["key"] for r in N.stranica(CLIENT, "ru")}
    assert ("sync_time" in keys) == (STATE.settings(CLIENT).get("source") == "ox")


# ─────────────────────────── свои отчёты из группы ───────────────────────────

def test_svoy_otchet_v_jadval(root):
    HB = N._hb()
    HB.yangi(CLIENT, {"nom": "ABC", "vaqt": "13:00", "bloklar": "abc"}, "Aziz (guruh)", str(root))
    row = _row("hisobot:abc", "uz")
    assert (row["group"], row["time"], row["on"], row["on_key"], row["svoy"]) == \
        ("schedule", "13:00", True, "hisobot_on:abc", True)
    r = N.izmenit(CLIENT, "hisobot_on:abc", False, "Dilshod")
    assert r["value"] is False and HB.nayti(CLIENT, "abc", str(root))["yoqilgan"] is False
    assert N.izmenit(CLIENT, "hisobot:abc", "14:10", "Dilshod")["value"] == "14:10"
    assert _row("hisobot:abc")["on"] is False and _row("hisobot:abc")["time"] == "14:10"
    with pytest.raises(N.Otkaz):
        N.izmenit(CLIENT, "hisobot_on:netu", True, "x")
    with pytest.raises(N.Otkaz):
        N.izmenit(CLIENT, "hisobot:abc", "25:00", "x")


# ─────────────────────────── отправка ───────────────────────────

@pytest.fixture
def R(tmp_path, monkeypatch):
    m = _mod("raspisanie")
    cfg = {"source": "ox", "report_morning": "08:05", "report_noon": "13:00", "report_evening": "18:00",
           "majlis": {"time": "09:00", "chat_id": -1}}
    sent = []
    monkeypatch.setattr(m, "settings", lambda client: cfg)
    monkeypatch.setattr(m, "metka", lambda key, day: str(tmp_path / "{}-{}".format(key, day)))
    monkeypatch.setattr(m, "tekst", lambda kind, db, c: "текст " + kind)
    monkeypatch.setattr(m.tg, "say", lambda chat, agent, text: sent.append((agent.key, text)))
    fake = types.ModuleType("majlis")
    fake.run = lambda db, client, send: {"sent": 5}
    monkeypatch.setitem(sys.modules, "majlis", fake)
    hb = types.ModuleType("hisobotlar")
    hb.chitat = lambda client: []
    monkeypatch.setitem(sys.modules, "hisobotlar", hb)
    m.t_cfg, m.t_sent = cfg, sent
    return m


def _at(h, mi):
    return datetime(2026, 10, 28, h, mi)


def test_vyklyuchennyy_ne_uhodit_i_pishet_v_log_odin_raz(R):
    R.t_cfg["report_morning_on"] = False
    assert dict(R.run("db", CLIENT, False))["report_morning"] == "08:05 выключен"
    assert R.run("db", CLIENT, True, now=_at(8, 5)) == [("report_morning", "выключен — не шлю")]
    assert R.run("db", CLIENT, True, now=_at(8, 6)) == []
    assert R.t_sent == []
    # включили в окне догона — уходит в тот же день
    R.t_cfg["report_morning_on"] = True
    assert R.run("db", CLIENT, True, now=_at(8, 20)) == [("report_morning", "отправлен")]


def test_sboy_odnogo_ne_valit_drugie(R, monkeypatch):
    R.t_cfg["report_noon"] = "09:00"

    def tekst(kind, db, c):
        if kind == "obed":
            raise RuntimeError("Telegram 502")
        return "текст " + kind
    monkeypatch.setattr(R, "tekst", tekst)
    out = dict(R.run("db", CLIENT, True, now=_at(9, 0)))
    assert out["report_noon"].startswith("упал: Telegram 502") and out["majlis_time"] == "мажлис: 5"
    monkeypatch.setattr(R, "tekst", lambda kind, db, c: "текст " + kind)
    # отметки у упавшего нет — через минуту уходит
    assert R.run("db", CLIENT, True, now=_at(9, 1)) == [("report_noon", "отправлен")]


def test_ne_ox_bez_vygruzki(R):
    R.t_cfg["sync_time"] = "07:30"
    assert "sync_time" in dict(R.run("db", CLIENT, False))
    R.t_cfg["source"] = "billz"
    assert "sync_time" not in dict(R.run("db", CLIENT, False))
    assert R.run("db", CLIENT, True, now=_at(7, 30)) == []


# ─────────────────────────── агент: ask.sh jadval ───────────────────────────

def test_agent_jadval(root, capsys):
    H = _mod("hisobot")
    r = str(root)
    assert H.main(["time", "kechki", "19:15", "--kto", "Aziz", "--root", r, "--client", CLIENT]) == 0
    H.main(["off", "kechki", "--kto", "Aziz", "--root", r, "--client", CLIENT])
    out = capsys.readouterr().out
    assert "выкл., 19:15" in out
    row = _row("report_evening")
    assert (row["on"], row["time"], row["on_by"]) == (False, "19:15", "Aziz (guruh)")
    with pytest.raises(SystemExit):              # без имени — не пишем
        H.main(["on", "kechki", "--root", r, "--client", CLIENT])
