"""Выгрузка таблиц дашборда (web/eksport.py, POST /api/export).

Главное — файл не врёт и не вредит: в Excel уходит число из расчёта, а
не подпись «1,2 mln soʻm»; дробное количество не становится целым (F18);
имя товара «=…» из OX не превращается в формулу; в PDF не исполняется
разметка из имён. Сеть не нужна: сервер на 127.0.0.1, свободный порт.

Запуск:  pytest tests/test_eksport.py -v
"""
import http.client
import io
import json
import os
import secrets
import threading
from datetime import datetime
from http.server import ThreadingHTTPServer

import pytest

from src.taminot.web import eksport as E
from src.taminot.web import server as srv

ZAPROS = {
    "fmt": "xlsx", "title": "Nima xarid qilish", "sub": "yangilandi 24.10.2026 14:51 · 3 qator",
    "cols": [{"h": "Tovar"}, {"h": "Qoldiq", "r": True}, {"h": "Summa", "r": True}],
    "rows": [
        [{"t": "Sement M400"}, {"t": "12,5 kg", "n": 12.5}, {"t": "1 250 000 soʻm", "n": 1250000}],
        [{"t": "=HYPERLINK(\"x\")"}, {"t": "3 dona", "n": 3}, {"t": "—", "n": None}],
        [{"t": "<b>Nurofen</b>"}, {"t": "0", "n": 0}, {"t": "-1 500 soʻm", "n": -1500}],
    ],
}


def _d(**kw):
    z = json.loads(json.dumps(ZAPROS))
    z.update(kw)
    return E.razobrat(z)


# ── проверка запроса ──

@pytest.mark.parametrize("bad", [
    None, [], {"fmt": "docx", "cols": [{"h": "a"}], "rows": []},
    {"fmt": "csv", "cols": [], "rows": []},
    {"fmt": "csv", "cols": [{"h": "a"}] * (E.MAX_KOLONOK + 1), "rows": []},
    {"fmt": "csv", "cols": [{"h": "a"}, {"h": "b"}], "rows": [[{"t": "x"}]]},
    {"fmt": "csv", "cols": [{"h": "a"}], "rows": "строки"},
])
def test_plohoi_zapros(bad):
    with pytest.raises(E.Oshibka):
        E.razobrat(bad)


def test_chislo_tolko_nastoyaschee():
    d = E.razobrat({"fmt": "csv", "cols": [{"h": "a"}] * 5, "rows": [[
        {"t": "1", "n": True}, {"t": "2", "n": "3"}, {"t": "3", "n": float("nan")},
        {"t": "4", "n": float("inf")}, {"t": "5", "n": 7}]]})
    assert [c["n"] for c in d["rows"][0]] == [None, None, None, None, 7.0]


def test_dlinnyi_tekst_obrezan():
    d = E.razobrat({"fmt": "csv", "cols": [{"h": "a"}], "rows": [[{"t": "я" * 5000}]]})
    assert len(d["rows"][0][0]["t"]) == E.MAX_TEKST


# ── CSV ──

def test_csv_dlya_excel_s_russkoy_lokalyu():
    import csv
    b = E.v_csv(_d(fmt="csv"))
    assert b.startswith("﻿".encode("utf-8"))
    stroki = b.decode("utf-8-sig").split("\r\n")
    assert stroki[0] == "Tovar;Qoldiq;Summa"
    assert stroki[1] == "Sement M400;12,5;1250000"            # число из расчёта, запятая в дроби
    yacheyki = list(csv.reader(io.StringIO(b.decode("utf-8-sig")), delimiter=";"))
    assert yacheyki[2] == ["'=HYPERLINK(\"x\")", "3", "—"]     # не формула; нет числа — подпись
    assert yacheyki[3] == ["<b>Nurofen</b>", "0", "-1500"]    # отрицательное — число, без апострофа


# ── Excel ──

def test_xlsx_chisla_chislami_drob_ne_okruglyaetsya():
    from openpyxl import load_workbook
    wb = load_workbook(io.BytesIO(E.v_xlsx(_d())))
    ws = wb.active
    assert ws.title == "Nima xarid qilish"
    assert [c.value for c in ws[1]] == ["Tovar", "Qoldiq", "Summa"] and ws["A1"].font.b
    assert (ws["B2"].value, ws["B2"].number_format) == (12.5, "#,##0.0##")   # F18: не «13»
    assert (ws["C2"].value, ws["C2"].number_format) == (1250000, "#,##0")
    assert ws["A3"].value == "=HYPERLINK(\"x\")" and ws["A3"].data_type == "s"
    assert ws["C3"].value == "—"
    assert ws["C4"].value == -1500
    assert ws.freeze_panes == "A2" and ws.auto_filter.ref == "A1:C4"


def test_xlsx_imya_lista_bez_zapreschyonnyh_znakov():
    from openpyxl import load_workbook
    ws = load_workbook(io.BytesIO(E.v_xlsx(_d(title="Qarzlar: 90/kun [OX]?")))).active
    assert ws.title == "Qarzlar  90 kun  OX"


# ── PDF ──

def test_html_ekraniruet_imena():
    h = E.v_html(_d(fmt="pdf"))
    assert "<b>Nurofen</b>" not in h and "&lt;b&gt;Nurofen&lt;/b&gt;" in h
    assert "default-src 'none'" in h                         # скрипты и загрузки запрещены
    assert "A4 portrait" in h
    assert "A4 landscape" in E.v_html(_d(cols=[{"h": str(i)} for i in range(6)],
                                         rows=[[{"t": "x"}] * 6]))


@pytest.mark.skipif(not os.path.exists(E.CHROME), reason="нет Chrome")
def test_pdf_pechataet_chrome():
    assert E.v_pdf(_d(fmt="pdf"))[:5] == b"%PDF-"


def test_pdf_bez_chrome_govorit_pryamo():
    with pytest.raises(RuntimeError, match="нет Chrome"):
        E.v_pdf(_d(fmt="pdf"), chrome="/net/takogo/chrome")


# ── имя файла ──

def test_imya_fayla():
    now = datetime(2026, 10, 24, 15, 0)
    assert E.imya_fayla("Nima xarid qilish", "xlsx", now) == "Nima-xarid-qilish-2026-10-24.xlsx"
    assert E.imya_fayla("Toʻlovlar", "csv", now) == "Toʻlovlar-2026-10-24.csv"
    assert E.imya_fayla("«»", "pdf", now) == "hisobot-2026-10-24.pdf"
    d = E.disposition("Что заказать-2026-10-24.xlsx")
    assert 'filename="hisobot-2026-10-24.xlsx"' in d
    assert "filename*=UTF-8''%D0%A7%D1%82%D0%BE" in d


# ── POST /api/export ──

@pytest.fixture
def api(tmp_path, monkeypatch):
    sol = secrets.token_bytes(16)
    put = tmp_path / "auth.json"
    put.write_text(json.dumps({"key": secrets.token_hex(32), "users": {
        "ega": {"salt": sol.hex(), "iter": 1, "hash": srv.auth._hash("p", sol, 1)}}}))
    monkeypatch.setattr(srv.auth, "PUT", str(put))
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), srv.Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    cookie = "{}={}".format(srv.auth.COOKIE, srv.auth.vydat("ega"))

    def post(body, cookie=cookie, headers=None, raw=None):
        c = http.client.HTTPConnection("127.0.0.1", httpd.server_address[1], timeout=60)
        h = {"Content-Type": "application/json", **(headers or {})}
        if cookie:
            h["Cookie"] = cookie
        c.request("POST", "/api/export", body=raw if raw is not None else json.dumps(body), headers=h)
        r = c.getresponse()
        out = r.status, dict(r.getheaders()), r.read()
        c.close()
        return out

    yield post
    httpd.shutdown()


def test_api_bez_vhoda_nichego(api):
    code, _, body = api(dict(ZAPROS), cookie=None)
    assert code == 401 and b"PK" not in body


def test_api_chuzhoi_origin(api):
    code, _, _ = api(dict(ZAPROS), headers={"Origin": "http://evil.example", "Host": "127.0.0.1:3310"})
    assert code == 403


def test_api_otdayot_fayl(api):
    code, h, body = api(dict(ZAPROS, fmt="csv"))
    assert code == 200
    assert h["Content-Type"].startswith("text/csv")
    assert "Nima-xarid-qilish-" in h["Content-Disposition"] and h["Content-Disposition"].startswith("attachment")
    assert body.decode("utf-8-sig").startswith("Tovar;Qoldiq;Summa")
    code, h, body = api(dict(ZAPROS))
    assert code == 200 and body[:2] == b"PK"                  # xlsx — это zip


def test_api_plohoi_zapros_400(api):
    code, _, body = api(dict(ZAPROS, fmt="exe"))
    assert code == 400 and "xlsx" in json.loads(body)["error"]
    code, _, _ = api(None, raw="{не json".encode("utf-8"))
    assert code == 400
