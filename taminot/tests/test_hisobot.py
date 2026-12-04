"""Расписание отчётов из группы (scripts/hisobot.py, просьба клиента 27.10).

Время и «выключен» пишутся туда же, куда раздел «Правила» дашборда, с
именем того, кто попросил; raspisanie.py «off» читает как «не слать».
"""
import importlib.util
import json
import os
import shutil

import pytest

from src.taminot.web import nastroyki as N

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _mod(name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, "scripts", name + ".py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


@pytest.fixture
def root(tmp_path):
    shutil.copytree(os.path.join(ROOT, "config"), tmp_path / "config",
                    ignore=shutil.ignore_patterns("*.override.json*"))
    return str(tmp_path)


def test_set_off_on(root, capsys):
    H = _mod("hisobot")
    assert H.main(["set", "ertalab", "07:45", "--kto", "Aziz", "--root", root]) == 0
    d = json.load(open(N.put("citypharm", root)))
    assert d["values"]["report_morning"] == "07:45"
    assert d["meta"]["report_morning"]["by"] == "Aziz (guruh)"
    H.main(["set", "tushlik", "13:30", "--kto", "Aziz", "--root", root])
    H.main(["off", "tushlik", "--kto", "Aziz", "--root", root])
    vals = json.load(open(N.put("citypharm", root)))["values"]
    # выключен флагом, время своё осталось (28.10: вкл/выкл не теряет время)
    assert vals["report_noon_on"] is False and vals["report_noon"] == "13:30"
    R = _mod("raspisanie")
    from src.taminot.web.state import settings
    cfg = settings("citypharm", root=root)
    assert not N.vklyuchen(cfg, "report_noon")               # выключен — не уходит
    assert str(R.vremya(cfg, "report_morning")) == "07:45:00"
    H.main(["on", "tushlik", "--kto", "Aziz", "--root", root])
    vals = json.load(open(N.put("citypharm", root)))["values"]
    assert vals["report_noon_on"] is True and vals["report_noon"] == "13:30"
    assert N.vklyuchen(settings("citypharm", root=root), "report_noon")
    out = capsys.readouterr().out
    assert "07:45" in out


def test_otkazy(root):
    H = _mod("hisobot")
    with pytest.raises(SystemExit):
        H.main(["set", "ertalab", "25:00", "--kto", "Aziz", "--root", root])
    with pytest.raises(SystemExit):
        H.main(["off", "nimadir", "--kto", "Aziz", "--root", root])
    with pytest.raises(SystemExit):                          # без имени — не пишем
        H.main(["off", "ertalab", "--root", root])


def test_abc_granicy(root):
    """Проценты ABC из «Правил» (просьба 27.10): A и B свои, C — остаток."""
    from decimal import Decimal
    from src.taminot.core import abc
    from src.taminot.web import nastroyki as N
    from src.taminot.web.state import settings
    assert abc.granicy({}) == (Decimal("0.80"), Decimal("0.95"))
    N.izmenit("citypharm", "abc_a_pct", 70, "x", root=root)
    N.izmenit("citypharm", "abc_b_pct", 20, "x", root=root)
    assert abc.granicy(settings("citypharm", root=root)) == (Decimal("0.70"), Decimal("0.90"))
    with pytest.raises(N.Otkaz):
        N.izmenit("citypharm", "abc_a_pct", 85, "x", root=root)         # 85 + 20 > 99 — классу C ничего
    items = [abc.ItemStat(product_id=str(i), name=str(i), profit=Decimal(v))
             for i, v in enumerate((50, 25, 15, 10))]
    kl = [r.abc_class for r in abc.classify_abc(items, "profit", Decimal("0.70"), Decimal("0.90"))]
    assert kl == ["A", "A", "B", "C"]
    kl = [r.abc_class for r in abc.classify_abc(items, "profit", Decimal("0.50"), Decimal("0.60"))]
    assert kl == ["A", "B", "C", "C"]
