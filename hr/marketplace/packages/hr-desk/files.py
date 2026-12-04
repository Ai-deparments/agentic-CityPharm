"""«В любом типе» (the owner, 30.11: «давать любую инфу в любом типе и в любых стилях»): one way for HR's agent to hand
the person who asked a file — PDF, Excel, CSV or a picture of a table — sent with its answer in the chat.

    hr_make_file(format, sql, title, text, name)

The rows come straight from one hr_db_query SELECT run here (the same checks, read only), so every number in the file
is the database's own — sums, averages, groupings and comparisons are written in the SQL; `text` is the agent's own
words around them (a summary, a heading). Nothing in the database changes. The file goes to the person through the
platform (media.keep_file → the tool's `document`), never to the model: the model gets the counts and the columns only,
so the masking of personal data before the model is untouched.
"""

from __future__ import annotations

import csv
import io
import re
from pathlib import Path
from typing import Any, Dict, List, Optional

FORMATS = ("pdf", "xlsx", "csv", "png")
FILE_ROWS = 5000
PICTURE_ROWS = 300
PDF_ROWS = 1000                        # ~20 A4 pages held in memory while the PDF is written
DRAWN_COLUMNS = 30
DRAWN_TEXT_LINES = 80
FONTS = ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/dejavu/DejaVuSans.ttf",
         "/System/Library/Fonts/Supplemental/Arial Unicode.ttf", "/Library/Fonts/Arial Unicode.ttf",
         "/System/Library/Fonts/Supplemental/Arial.ttf")


def _name(name: str, title: str, fmt: str) -> str:
    base = re.sub(r"\.(pdf|xlsx|csv|png)$", "", str(name or title or "hr").strip(), flags=re.I) or "hr"
    return f"{base[:80]}.{fmt}"


def _cell(v: Any) -> str:
    return "" if v is None else str(v)


def _safe(v: Any) -> str:
    """A text cell that starts like a formula (= + - @) is kept as text: Excel must not run what a candidate wrote."""
    s = _cell(v)
    return "'" + s if isinstance(v, str) and s[:1] in ("=", "+", "-", "@", "\t", "\r") else s


def _csv(columns: List[str], rows: List[Dict[str, Any]]) -> bytes:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow([_safe(c) for c in columns])
    for r in rows:
        w.writerow([_safe(r.get(c)) for c in columns])
    return ("﻿" + buf.getvalue()).encode("utf-8")          # the BOM: Excel opens Cyrillic right


def _xlsx(title: str, columns: List[str], rows: List[Dict[str, Any]], text: str) -> bytes:
    from hrapp.xlsx import Sheet, build
    sheets = [Sheet((title or "HR")[:31], columns, [[r.get(c) for c in columns] for r in rows])]
    if text:
        sheets.append(Sheet("Izoh", ["Izoh"], [[line] for line in text.splitlines() if line.strip()]))
    return build(sheets)


def _font(size: int):
    from PIL import ImageFont
    for path in FONTS:
        if Path(path).exists():
            try:
                return ImageFont.truetype(path, size)
            except OSError:
                continue
    try:
        return ImageFont.load_default(size)
    except TypeError:
        return ImageFont.load_default()


def _wrap(text: str, width: int) -> List[str]:
    out: List[str] = []
    for para in str(text or "").splitlines() or [""]:
        line = ""
        for word in para.split(" "):
            if len(line) + len(word) + 1 > width and line:
                out.append(line)
                line = word
            else:
                line = f"{line} {word}".strip()
        out.append(line)
    return out


def _pages(title: str, columns: List[str], rows: List[Dict[str, Any]], text: str, one_page: bool):
    """The table drawn as A4 pages at 150 dpi (a picture: one tall page)."""
    from PIL import Image, ImageDraw
    columns = columns[:DRAWN_COLUMNS]
    W, H, M = 1240, 1754, 60
    f_title, f_text, f_cell = _font(34), _font(22), _font(18)
    line_h = 30
    widths = []
    for c in columns:
        longest = max([len(c)] + [len(_cell(r.get(c))) for r in rows[:500]])
        widths.append(max(4, min(40, longest)))
    scale = (W - 2 * M) / max(1, sum(widths))
    xs = [M]
    for w in widths:
        xs.append(xs[-1] + int(w * scale))
    cap = [max(3, int(w * scale / 10)) for w in widths]

    def cut(v: str, n: int) -> str:
        return v if len(v) <= n else v[:max(1, n - 1)] + "…"

    head = (_wrap(text, 95) if text else [])[:DRAWN_TEXT_LINES]
    height = H if not one_page else M * 2 + 60 + len(head) * line_h + (len(rows) + 2) * line_h
    pages, page, draw, y = [], None, None, 0

    def new_page(first: bool):
        nonlocal page, draw, y
        page = Image.new("RGB", (W, height), "white")
        draw = ImageDraw.Draw(page)
        y = M
        if first:
            draw.text((M, y), title or "HR", fill="black", font=f_title)
            y += 60
            for line in head:
                draw.text((M, y), line, fill="black", font=f_text)
                y += line_h
            y += 10
        for i, c in enumerate(columns):
            draw.text((xs[i] + 4, y), cut(c, cap[i]), fill="black", font=f_cell)
        y += line_h
        draw.line((M, y - 4, W - M, y - 4), fill="black", width=2)
        pages.append(page)

    new_page(True)
    for n, r in enumerate(rows):
        if not one_page and y + line_h > height - M:
            new_page(False)
        if n % 2:
            draw.rectangle((M, y - 2, W - M, y + line_h - 4), fill=(242, 242, 242))
        for i, c in enumerate(columns):
            draw.text((xs[i] + 4, y), cut(_cell(r.get(c)), cap[i]), fill="black", font=f_cell)
        y += line_h
    return pages


def _pdf(title, columns, rows, text) -> bytes:
    pages = _pages(title, columns, rows, text, one_page=False)
    buf = io.BytesIO()
    pages[0].save(buf, "PDF", resolution=150, save_all=True, append_images=pages[1:], title=title or "HR")
    return buf.getvalue()


def _png(title, columns, rows, text) -> bytes:
    buf = io.BytesIO()
    _pages(title, columns, rows[:PICTURE_ROWS], text, one_page=True)[0].save(buf, "PNG")
    return buf.getvalue()


def make(sqlro: Any, db: str, fmt: str = "pdf", sql: str = "", title: str = "", text: str = "",
         name: str = "") -> Dict[str, Any]:
    """The file made from one checked SELECT (and/or the agent's text), kept for the chat: {document, …} or an error."""
    from hrapp.runtime import media
    fmt = str(fmt or "pdf").strip().lower().lstrip(".")
    fmt = {"excel": "xlsx", "xls": "xlsx", "image": "png", "picture": "png", "jpg": "png", "rasm": "png"}.get(fmt, fmt)
    if fmt not in FORMATS:
        return {"error": f"format is one of {', '.join(FORMATS)}"}
    title, text = str(title or "")[:200], str(text or "")[:6000]
    columns: List[str] = []
    rows: List[Dict[str, Any]] = []
    total = 0
    if str(sql or "").strip():
        got = sqlro.query(db, str(sql), row_cap=FILE_ROWS, whole=True)
        if got.get("error"):
            return got
        columns, rows = list(got["columns"]), list(got["rows"])
        total = int(got["page"]["total"])
    elif not text:
        return {"error": "give `sql` (the rows) and/or `text`"}
    if fmt in ("pdf", "png"):
        try:
            import PIL  # noqa: F401
        except ImportError:
            return {"error": "PDF and pictures need Pillow on this server; xlsx or csv work now"}
    if fmt == "csv":
        if not columns:
            return {"error": "csv needs `sql`"}
        data = _csv(columns, rows)
    elif fmt == "xlsx":
        data = _xlsx(title, columns or ["Izoh"], rows, text if columns else "") if columns else \
            _xlsx(title, ["Izoh"], [{"Izoh": line} for line in text.splitlines() if line.strip()], "")
    elif fmt == "pdf":
        data = _pdf(title, columns, rows[:PDF_ROWS], text)
    else:
        data = _png(title, columns, rows, text)
    path = media.keep_file(_name(name, title, fmt), data)
    out: Dict[str, Any] = {"document": path, "format": fmt, "rows_in_file": len(rows), "rows_total": total,
                           "columns": columns, "note": "The file goes to the person with your answer; the data was not changed."}
    if total > len(rows):
        out["cut"] = f"the file holds the first {len(rows)} of {total} rows: say so, or narrow / aggregate the SELECT"
    if fmt == "pdf" and len(rows) > PDF_ROWS:
        out["cut"] = f"the PDF shows {PDF_ROWS} of {len(rows)} rows: Excel or csv hold them all"
    if fmt in ("pdf", "png") and len(columns) > DRAWN_COLUMNS:
        out["cut_columns"] = f"the first {DRAWN_COLUMNS} of {len(columns)} columns are drawn: Excel holds them all"
    if fmt == "png" and len(rows) > PICTURE_ROWS:
        out["cut"] = f"the picture shows {PICTURE_ROWS} of {len(rows)} rows: a PDF or Excel holds them all"
    return out
