"""ask.sh excel: список в xlsx в data/documents/, только чтение для sql."""
import os
import sqlite3
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))
import excel  # noqa: E402


def _baza(tmp_path):
    p = str(tmp_path / "t.db")
    c = sqlite3.connect(p)
    c.execute("CREATE TABLE items(article TEXT, name_raw TEXT)")
    c.executemany("INSERT INTO items VALUES(?,?)", [("A1", "Display & Gift Boxes"), ("B2", "Бинт")])
    c.commit(); c.close()
    return p


def test_sql_v_excel(tmp_path, monkeypatch):
    from openpyxl import load_workbook
    monkeypatch.setattr(excel, "BUMAGI", str(tmp_path / "documents"))
    db = _baza(tmp_path)
    assert excel.main(["sql", "SELECT article, name_raw FROM items ORDER BY article", "--nom", "royxat", "--db", db]) == 0
    fayl = os.listdir(tmp_path / "documents")[0]
    ws = load_workbook(tmp_path / "documents" / fayl).active
    assert ws["A3"].value == "Artikul" and ws["B4"].value == "Display & Gift Boxes"   # без &amp;
    assert ws.max_row == 5


def test_sql_tolko_select(tmp_path):
    db = _baza(tmp_path)
    for q in ("DELETE FROM items", "SELECT 1; " + "DELETE FROM items"):
        with pytest.raises(SystemExit):
            excel.main(["sql", q, "--db", db])
    assert sqlite3.connect(db).execute("SELECT count(*) FROM items").fetchone()[0] == 2


def test_vid_tablicy_ponyatnyy(tmp_path, monkeypatch):
    """2.11: «всё размазано, что-то не влезает» — шапка, сетка, разделители, «Jami»."""
    from openpyxl import load_workbook
    monkeypatch.setattr(excel, "BUMAGI", str(tmp_path / "documents"))
    stroki = [{"dokon": "CITY", "tovar": "Paratsetamol for Nurofen Air Black/Grey очень длинное имя товара " * 2,
               "kerak_dona": 4, "xarid_narx": 377400, "summa": 1509600},
              {"dokon": "SWS", "tovar": "Kabel", "kerak_dona": 3, "xarid_narx": 1000, "summa": 3000}]
    put = excel.zapisat("2-hafta", "2-hafta — 02.11.2026 09:24 (2 qator)",
                        list(stroki[0]), stroki, "uz")
    ws = load_workbook(put).active
    assert ws["A1"].value == "2 hafta" and "A1:E1" in [str(m) for m in ws.merged_cells.ranges]
    assert ws["A2"].value == "02.11.2026 09:24 (2 qator)"
    assert [c.value for c in ws[3]] == ["Do'kon", "Tovar", "Kerak, dona", "Xarid narxi", "Summa"]
    assert ws["A3"].fill.fgColor.rgb.endswith("1F3A5F") and ws["A3"].alignment.wrap_text
    assert ws["E4"].number_format == "#,##0" and ws["E4"].value == 1509600
    assert ws["B4"].alignment.wrap_text and ws.column_dimensions["B"].width <= 48
    assert ws["A6"].value == "Jami" and ws["C6"].value == "=SUBTOTAL(9,C4:C5)"
    assert ws["D6"].value is None                     # цену не складываем
    assert ws.freeze_panes == "A4" and ws.auto_filter.ref == "A3:E5"
