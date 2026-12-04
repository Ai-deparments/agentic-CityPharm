"""Свои отчёты из группы (scripts/hisobotlar.py, ask.sh hisobot yangi).

Просьба клиента 27.10: «отправь в 13:00 отчёт только по ABC и всё»,
«менять формат отчёта полностью через группу». Числа отчёта — из готовых
разделов (закон 9), агент только выбирает их; здесь разделы подменены.
"""
import importlib.util
import json
import os
import shutil
from datetime import datetime

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _mod(name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, "scripts", name + ".py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


HB = _mod("hisobotlar")


@pytest.fixture
def root(tmp_path):
    shutil.copytree(os.path.join(ROOT, "config"), tmp_path / "config",
                    ignore=shutil.ignore_patterns("*.override.json*", "*.hisobotlar.json*"))
    return str(tmp_path)


def test_yangi_i_proverki(root):
    r = HB.yangi("citypharm", {"nom": "ABC", "vaqt": "13:00", "bloklar": "abc", "format": "excel"}, "Aziz (guruh)", root)
    assert r["id"] == "abc" and r["kunlar"] == list(range(7)) and r["bloklar"] == ["abc"]
    d = json.load(open(HB.put("citypharm", root)))
    assert d["reports"][0]["by"] == "Aziz (guruh)"
    # второй с тем же именем — свой id
    assert HB.yangi("citypharm", {"nom": "ABC", "vaqt": "9:05", "bloklar": "abc"}, "x", root)["id"] == "abc-2"
    for plohoe in ({"nom": "X", "vaqt": "25:00", "bloklar": "abc"},
                   {"nom": "X", "vaqt": "10:00", "bloklar": "nimadir"},
                   {"nom": "X", "vaqt": "10:00", "bloklar": "abc", "format": "pdf"},
                   {"nom": "X", "vaqt": "10:00", "bloklar": "abc", "top": 500},
                   {"nom": "X", "vaqt": "10:00", "bloklar": "abc", "sarlavha": "Sotuv 35 mln"},
                   {"nom": "X", "vaqt": "10:00"}):
        with pytest.raises(HB.Otkaz):
            HB.yangi("citypharm", plohoe, "x", root)


def test_sinonimy_i_dni():
    assert HB.bloki("filiallar, harakatsiz abc") == ["filialy", "dead", "abc"]
    assert HB.kunlar("du,chor,ju") == [0, 2, 4]
    assert HB.kunlar("пн,пт") == [0, 4]
    assert HB.kunlar("ish-kunlari") == list(range(6))


def test_ozgartir_ochir(root):
    HB.yangi("citypharm", {"nom": "Kechki", "vaqt": "18:00", "bloklar": "itog"}, "x", root)
    r = HB.ozgartir("citypharm", "kechki", {"vaqt": "19:30", "bloklar": "itog,debts", "til": "ru"}, "y", root)
    assert (r["vaqt"], r["bloklar"], r["til"], r["by"]) == ("19:30", ["itog", "debts"], "ru", "y")
    HB.ozgartir("citypharm", "kechki", {"yoqilgan": False}, "y", root)
    assert HB.nayti("citypharm", "kechki", root)["yoqilgan"] is False
    HB.ochir("citypharm", "kechki", "y", root)
    assert HB.chitat("citypharm", root) == []
    with pytest.raises(HB.Otkaz):
        HB.ochir("citypharm", "kechki", "y", root)


def test_sobrat_tolko_vybrannoe(monkeypatch):
    vyzvany = []
    monkeypatch.setattr(HB, "tekst_bloka", lambda b, *a: vyzvany.append(b) or "текст " + b)
    monkeypatch.setattr(HB, "fayl_bloka", lambda b, db, cfg, lang, nom: "/x/{}.xlsx".format(nom))
    r = {"id": "abc", "nom": "ABC", "bloklar": ["abc"], "format": "excel", "top": 10, "til": "uz", "sarlavha": ""}
    tekst, fayly = HB.sobrat(r, "db", {})
    assert vyzvany == [] and fayly == [("/x/abc-abc.xlsx", HB.BLOKLAR["abc"][1])]
    # раздел, который файлом не бывает, при format=excel уходит текстом, а не пропадает
    r.update(bloklar=["abc", "debts"], format="excel")
    tekst, fayly = HB.sobrat(r, "db", {})
    assert vyzvany == ["debts"] and "текст debts" in tekst and len(fayly) == 1
    r.update(bloklar=["dead", "abc"], format="matn")
    tekst, _ = HB.sobrat(r, "db", {})
    assert tekst.index("текст dead") < tekst.index("текст abc")      # порядок — как попросили


def test_pusto_ne_shlyom(monkeypatch):
    monkeypatch.setattr(HB, "tekst_bloka", lambda *a: "")
    r = {"id": "z", "nom": "Z", "bloklar": ["zakazy"], "format": "matn", "top": 10, "til": "uz"}
    assert HB.sobrat(r, "db", {}) == ("", [])


def test_kuski():
    t = "\n\n".join(["a" * 2000, "b" * 2000, "c" * 100])
    k = HB.kuski(t)
    assert len(k) == 2 and all(len(x) <= HB.MAX_TG for x in k)
    assert len(HB.kuski("x" * 8000)) == 3


def test_raspisanie_po_dnyam(root, monkeypatch, tmp_path):
    R = _mod("raspisanie")
    HB.yangi("citypharm", {"nom": "ABC", "vaqt": "13:00", "bloklar": "abc", "kunlar": "du"}, "x", root)
    import hisobotlar
    rows = HB.chitat("citypharm", root)
    monkeypatch.setattr(hisobotlar, "chitat", lambda client, root_=None: rows)
    ushlo = []
    monkeypatch.setattr(hisobotlar, "otpravit", lambda r, db, cfg, chat: ushlo.append(r["id"]) or "ok")
    monkeypatch.setattr(R, "metka", lambda key, day: str(tmp_path / "{}-{}".format(key, day)))
    vt = datetime(2026, 10, 27, 13, 1)          # вторник — не его день
    assert R.svoi("db", "citypharm", {}, 1, True, vt) == [] and ushlo == []
    pn = datetime(2026, 10, 26, 13, 1)
    assert R.svoi("db", "citypharm", {}, 1, True, pn) == [("svoy:abc", "ok")]
    assert R.svoi("db", "citypharm", {}, 1, True, pn) == []            # второй раз за день — нет
    assert ushlo == ["abc"]
