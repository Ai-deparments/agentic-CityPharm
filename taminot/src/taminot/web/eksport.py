"""Выгрузка таблицы дашборда: Excel, CSV, PDF.

Importers: taminot.web.server (POST /api/export).

Что выгружать, решает страница: она присылает ровно то, что человек
видит в таблице после поиска и фильтров, — заголовки, строки и у
числовых колонок само число из расчёта. Здесь только файл нужного
формата. Своих чисел модуль не считает и не округляет (закон 9): в
Excel уходит число из расчёта, в PDF — подпись, как на экране.

  xlsx — числа числами (Excel их сложит), шапка жирным, закреплена и
         с фильтром; дробное количество не печатается целым (F18);
  csv  — «;» и запятая в дробях, UTF-8 с BOM: так файл без мастера
         импорта открывает Excel с русской и узбекской локалью;
  pdf  — печатает Chrome, как заявку (render/document.py): отдельной
         библиотеки ради одной таблицы не ставим.

Запрос: {fmt, title, sub, cols: [{h, r}], rows: [[{t, n}]]}
  h — заголовок колонки, r — числовая (вправо);
  t — текст ячейки как на экране, n — число из расчёта или null.
"""
from __future__ import annotations

import csv
import html
import io
import math
import os
import re
import subprocess
import tempfile
from datetime import datetime
from typing import Any, Dict, Optional, Tuple
from urllib.parse import quote

from ..render.document import CHROME

TIPY = {
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "csv": "text/csv; charset=utf-8",
    "pdf": "application/pdf",
}
MAX_KOLONOK = 40
MAX_STROK = 20_000
MAX_TEKST = 2_000
MAX_TELO = 16 * 1024 * 1024        # байт в запросе: мёртвый сток на 1600 строк — около 400 КБ

# Ячейка CSV, которая начинается с этих знаков, Excel считает формулой.
# Имя товара «=1+1» или «@…» из учёта не должно ничего вычислять у снабженца.
FORMULA = ("=", "+", "-", "@", "\t", "\r")


class Oshibka(ValueError):
    """Запрос на выгрузку не годится — ответ 400 с этим текстом."""


def _tekst(x: Any, n: int = MAX_TEKST) -> str:
    s = "" if x is None else str(x)
    return s if len(s) <= n else s[:n - 1] + "…"


def _chislo(x: Any) -> Optional[float]:
    """Число из расчёта или None. Да/нет, строка, NaN — не число."""
    if isinstance(x, bool) or not isinstance(x, (int, float)):
        return None
    return float(x) if math.isfinite(x) else None


def razobrat(d: Any) -> Dict:
    """Проверить запрос и привести к виду, с которым работают форматы."""
    if not isinstance(d, dict):
        raise Oshibka("нужен объект с fmt, cols и rows")
    fmt = str(d.get("fmt") or "")
    if fmt not in TIPY:
        raise Oshibka("формат — xlsx, csv или pdf")
    cols = d.get("cols")
    if not isinstance(cols, list) or not cols or len(cols) > MAX_KOLONOK:
        raise Oshibka("колонок должно быть от 1 до {}".format(MAX_KOLONOK))
    kol = [{"h": _tekst(c.get("h") if isinstance(c, dict) else c, 200),
            "r": bool(isinstance(c, dict) and c.get("r"))} for c in cols]
    rows = d.get("rows")
    if not isinstance(rows, list) or len(rows) > MAX_STROK:
        raise Oshibka("строк должно быть не больше {}".format(MAX_STROK))
    out = []
    for row in rows:
        if not isinstance(row, list) or len(row) != len(kol):
            raise Oshibka("в строке не столько ячеек, сколько колонок")
        cells = []
        for c in row:
            c = c if isinstance(c, dict) else {"t": c}
            cells.append({"t": _tekst(c.get("t")), "n": _chislo(c.get("n"))})
        out.append(cells)
    return {"fmt": fmt, "title": _tekst(d.get("title"), 200).strip() or "Hisobot",
            "sub": _tekst(d.get("sub"), 400), "cols": kol, "rows": out}


# ── имя файла ──

def imya_fayla(title: str, fmt: str, now: Optional[datetime] = None) -> str:
    """«Nima xarid qilish» → «Nima-xarid-qilish-2026-10-24.xlsx»."""
    slug = re.sub(r"[^\w]+", "-", title).strip("-_")[:60].strip("-_") or "hisobot"
    return "{}-{}.{}".format(slug, (now or datetime.now()).strftime("%Y-%m-%d"), fmt)


def disposition(imya: str) -> str:
    """Имя по-узбекски или по-русски — в filename*, запасное — латиницей:
    старый браузер без filename* сохранит «hisobot-2026-10-24.xlsx»."""
    m = re.search(r"\d{4}-\d{2}-\d{2}\.\w+$", imya)
    zapas = imya if imya.isascii() else "hisobot-" + (m.group(0) if m else "fayl")
    zapas = re.sub(r'["\\\r\n]', "", zapas)
    return "attachment; filename=\"{}\"; filename*=UTF-8''{}".format(zapas, quote(imya, safe=""))


# ── CSV ──

def _csv_chislo(x: float) -> str:
    if x.is_integer() and abs(x) < 2 ** 53:
        return str(int(x))
    return "{:.10f}".format(x).rstrip("0").rstrip(".").replace(".", ",")


def _csv_tekst(s: str) -> str:
    return "'" + s if s.startswith(FORMULA) else s


def v_csv(d: Dict) -> bytes:
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";", lineterminator="\r\n")
    w.writerow([_csv_tekst(c["h"]) for c in d["cols"]])
    for row in d["rows"]:
        w.writerow([_csv_chislo(c["n"]) if c["n"] is not None else _csv_tekst(c["t"]) for c in row])
    return ("﻿" + buf.getvalue()).encode("utf-8")


# ── Excel ──

def _list(title: str) -> str:
    """Имя листа: до 31 знака, без []:*?/\\ — иначе Excel не откроет."""
    return re.sub(r"[\[\]:*?/\\]", " ", title).strip()[:31].strip() or "Hisobot"


def v_xlsx(d: Dict) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter

    wb = Workbook()
    ws = wb.active
    ws.title = _list(d["title"])
    wb.properties.title = d["title"]
    if d["sub"]:
        wb.properties.subject = d["sub"]
    shapka, fon = Font(bold=True), PatternFill("solid", fgColor="EEF1F6")
    niz = Border(bottom=Side(style="thin", color="B8C0CC"))
    vpravo = Alignment(horizontal="right")
    shir = []
    for j, c in enumerate(d["cols"], 1):
        cell = ws.cell(row=1, column=j, value=c["h"])
        cell.data_type = "s"
        cell.font, cell.fill, cell.border = shapka, fon, niz
        cell.alignment = Alignment(horizontal="right" if c["r"] else "left", vertical="center", wrap_text=True)
        shir.append(min(len(c["h"]), 24))
    for i, row in enumerate(d["rows"], 2):
        for j, c in enumerate(row, 1):
            cell = ws.cell(row=i, column=j)
            x = c["n"]
            if x is not None:
                cel = x.is_integer() and abs(x) < 2 ** 53
                cell.value = int(x) if cel else x
                # «# ##0» печатал 12,5 кг как 13 (F18): у дробного свой формат
                cell.number_format = "#,##0" if cel else "#,##0.0##"
                vid = len("{:,.3f}".format(x).rstrip("0").rstrip("."))
            else:
                cell.value = c["t"]
                cell.data_type = "s"       # «=…» из учёта — текст, а не формула
                if d["cols"][j - 1]["r"]:
                    cell.alignment = vpravo
                vid = max((len(s) for s in c["t"].split("\n")), default=0)
            shir[j - 1] = max(shir[j - 1], vid)
    for j, w in enumerate(shir, 1):
        ws.column_dimensions[get_column_letter(j)].width = min(max(8, w + 2), 60)
    ws.freeze_panes = "A2"
    if d["rows"]:
        ws.auto_filter.ref = ws.dimensions
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


# ── PDF ──

def v_html(d: Dict) -> str:
    """Страница для печати. Всё экранировано: имена товаров и поставщиков
    приходят из учёта, разметкой они стать не должны."""
    e = html.escape
    head = "".join('<th class="{}">{}</th>'.format("r" if c["r"] else "", e(c["h"])) for c in d["cols"])
    body = "".join(
        "<tr>" + "".join('<td class="{}">{}</td>'.format(
            "r" if k["r"] else "", e(c["t"]).replace("\n", "<br>")) for k, c in zip(d["cols"], row)) + "</tr>"
        for row in d["rows"])
    # Запрет скриптов и любых загрузок — второй замок после экранирования.
    # Флагом Chrome (--blink-settings=scriptEnabled=false) нельзя: с ним он
    # молча не печатает PDF (проверено 24.10).
    return """<!doctype html><html><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<title>{title}</title><style>
@page {{ size: A4 {orient}; margin: 12mm 10mm; }}
body {{ font: 10.5px/1.35 -apple-system, "Helvetica Neue", Arial, sans-serif; color: #111; margin: 0; }}
h1 {{ font-size: 16px; margin: 0 0 3px; }}
.sub {{ color: #555; margin: 0 0 10px; }}
table {{ width: 100%; border-collapse: collapse; }}
th {{ background: #eef1f6; text-align: left; font-weight: 600; border-bottom: 1px solid #b8c0cc; padding: 5px 6px; }}
td {{ padding: 4px 6px; border-bottom: 1px solid #e3e7ee; vertical-align: top; }}
.r {{ text-align: right; white-space: nowrap; }}
tr {{ break-inside: avoid; }}
</style></head><body><h1>{title}</h1>{sub}<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></body></html>""".format(
        title=e(d["title"]), orient="landscape" if len(d["cols"]) > 5 else "portrait",
        sub='<p class="sub">{}</p>'.format(e(d["sub"])) if d["sub"] else "", head=head, body=body)


def v_pdf(d: Dict, chrome: str = CHROME) -> bytes:
    """Печатает Chrome без окна. Свой временный профиль: иначе Chrome,
    открытый у человека, мог бы подхватить вызов вместо отдельного процесса."""
    if not os.path.exists(chrome):
        raise RuntimeError("на этой машине нет Chrome — PDF печатать нечем")
    with tempfile.TemporaryDirectory(prefix="taminot-eksport-") as tmp:
        src, pdf = os.path.join(tmp, "t.html"), os.path.join(tmp, "t.pdf")
        with open(src, "w", encoding="utf-8") as fh:
            fh.write(v_html(d))
        subprocess.run(
            [chrome, "--headless", "--disable-gpu", "--no-pdf-header-footer",
             "--user-data-dir=" + os.path.join(tmp, "profil"),
             "--print-to-pdf=" + pdf, "file://" + src],
            capture_output=True, timeout=120, check=False)
        if not os.path.exists(pdf) or os.path.getsize(pdf) == 0:
            raise RuntimeError("Chrome не напечатал PDF")
        with open(pdf, "rb") as fh:
            return fh.read()


def sobrat(d: Dict, now: Optional[datetime] = None) -> Tuple[bytes, str, str]:
    """Файл, его тип и имя. d — уже из razobrat()."""
    body = {"xlsx": v_xlsx, "csv": v_csv, "pdf": v_pdf}[d["fmt"]](d)
    return body, TIPY[d["fmt"]], imya_fayla(d["title"], d["fmt"], now)
