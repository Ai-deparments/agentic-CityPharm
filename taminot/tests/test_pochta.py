"""Почта отделов: склад пишет снабжению, снабжение отвечает."""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "pochta"))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import pochta  # noqa: E402


def _conn(tmp_path):
    return pochta.connect(str(tmp_path / "p.db"))


def test_povtor_klyucha_ne_plodit_dubley(tmp_path):
    """Утренний расчёт склада могут запустить дважды — письмо одно."""
    c = _conn(tmp_path)
    a = pochta.send("ombor", "taminot", "zakanchivaetsya", "x", {"a": 1}, "ombor-2026-10-20", conn=c)
    b = pochta.send("ombor", "taminot", "zakanchivaetsya", "x", {"a": 1}, "ombor-2026-10-20", conn=c)
    assert a["novoe"] and not b["novoe"] and a["id"] == b["id"]
    assert len(pochta.take("taminot", conn=c)) == 1


def test_broshennoe_pismo_prihodit_snova(tmp_path):
    """Агент взял письмо и упал — после перезапуска письмо не потеряно."""
    c = _conn(tmp_path)
    pochta.send("ombor", "taminot", "t", "x", conn=c)
    assert len(pochta.take("taminot", conn=c)) == 1
    assert pochta.take("taminot", conn=c) == []                  # пока взято — не дублируется
    again = pochta.take("taminot", conn=c, povtor=-1)            # срок вышел
    assert len(again) == 1 and again[0]["raz"] == 1              # raz читается до увеличения


def test_zakryt_mozhet_tolko_adresat(tmp_path):
    c = _conn(tmp_path)
    pid = pochta.send("ombor", "taminot", "t", "x", conn=c)["id"]
    assert not pochta.close(pid, "ombor", "чужое", conn=c)
    assert pochta.close(pid, "taminot", "сообщил в группу", conn=c)
    assert not pochta.close(pid, "taminot", "второй раз", conn=c)
    assert pochta.take("taminot", conn=c, povtor=-1) == []        # закрытое не возвращается
    assert pochta.spisok("ombor", conn=c)[0]["otvet"] == "сообщил в группу"


def test_inbox_pokazyvaet_pismo_i_kak_zakryt(monkeypatch, tmp_path):
    """Письмо попадает главному в тот же inbox, с номером и командой закрытия."""
    import inbox
    pis = {"id": 7, "ot": "ombor", "tip": "zakanchivaetsya", "raz": 1,
           "tema": "Скоро закончится 1 товар",
           "telo": {"tovary": [{"name": "Nurofen Grip 3", "cover_days": 4.5}]}}
    txt = inbox.render([{"_pismo": pis}])
    assert "[письмо 7]" in txt and "Nurofen Grip 3" in txt
    assert "ask.sh pochta close" in txt
    assert "Пусто" not in txt


def test_pochta_ne_ronyaet_gruppu(monkeypatch):
    """Файл почты сломан — отдел продолжает слушать людей."""
    import inbox

    def boom(_):
        raise OSError("disk")
    monkeypatch.setattr(inbox.pochta, "take", boom)
    assert inbox._pochta() == []
