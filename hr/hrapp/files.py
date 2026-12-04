"""Reading the files a company gives its agents: documents as text (the knowledge package reads them) and spreadsheets
as tables (spreadsheet data sources). Standard library only, except PDF text (pypdf, a runtime dependency).

    read_text(path)   .md .txt .csv .docx .xlsx .pdf  →  plain text (Markdown-ish: headings, tables as rows)
    read_tables(data, name)   .xlsx .csv              →  [Table(name, rows)]: each row a list of cell values

Files come from people, so they are read defensively: an .xlsx or .docx is a zip, and its size once unpacked is
limited (a small file that unpacks into gigabytes is refused); its XML may carry no DOCTYPE (no entity tricks); a CSV
in Windows-1251 (Excel's default for Cyrillic) is read as such.
"""

from __future__ import annotations

import csv
import io
import re
import zipfile
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional, Union
from xml.etree import ElementTree as ET

TEXT_TYPES = (".md", ".txt", ".csv")
DOCUMENT_TYPES = TEXT_TYPES + (".docx", ".xlsx", ".pdf")       # what the knowledge package reads
TABLE_TYPES = (".xlsx", ".csv")                                # what a spreadsheet data source reads
MAX_UNPACKED = 200 * 2 ** 20                                   # an Office file's XML, all parts together
MAX_ROWS = 200_000
NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
      "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
      "pr": "http://schemas.openxmlformats.org/package/2006/relationships",
      "w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
DATE_FORMATS = set(range(14, 23)) | {45, 46, 47}               # Excel's built-in date and time number formats


class FileError(ValueError):
    """A file that cannot be read; `code` is a setup_text key (file.bad, file.big, file.pdf …)."""

    def __init__(self, code: str, detail: str = ""):
        super().__init__(detail or code)
        self.code, self.detail = code, detail


@dataclass
class Table:
    name: str
    rows: List[List[Any]] = field(default_factory=list)


# ------------------------------------------------------------------ text
def decode(data: bytes) -> str:
    """UTF-8 (with or without its BOM), else Windows-1251: what Excel and Notepad save Cyrillic in."""
    if data.startswith(b"\xef\xbb\xbf"):
        data = data[3:]
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return data.decode("cp1251", errors="replace")


def read_text(path: Union[str, Path]) -> str:
    """A document as plain text, whatever its type (DOCUMENT_TYPES)."""
    path = Path(path)
    suffix = path.suffix.lower()
    data = path.read_bytes()
    if suffix in TEXT_TYPES:
        return decode(data)
    if suffix == ".docx":
        return _docx_text(data)
    if suffix == ".xlsx":
        return "\n\n".join(f"## {t.name}\n" + "\n".join(" | ".join(_cell_text(v) for v in row) for row in t.rows if any(
            v not in (None, "") for v in row)) for t in read_tables(data, path.name))
    if suffix == ".pdf":
        return _pdf_text(data)
    raise FileError("file.type", suffix)


def _cell_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def _pdf_text(data: bytes) -> str:
    try:
        from pypdf import PdfReader
    except ImportError:
        raise FileError("file.pdf", "pypdf is not installed (make install)") from None
    try:
        reader = PdfReader(io.BytesIO(data))
        return "\n\n".join((page.extract_text() or "").strip() for page in reader.pages)
    except Exception as exc:  # noqa: BLE001 — a damaged or encrypted PDF
        raise FileError("file.bad", f"PDF: {type(exc).__name__}") from None


# ------------------------------------------------------------------ Office files (zip + XML)
def _zip(data: bytes) -> zipfile.ZipFile:
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        raise FileError("file.bad", "not an Office file") from None
    if sum(i.file_size for i in z.infolist()) > MAX_UNPACKED:
        raise FileError("file.big", "unpacks to more than 200 MB")
    return z


def _xml(z: zipfile.ZipFile, name: str) -> Optional[ET.Element]:
    try:
        raw = z.read(name)
    except KeyError:
        return None
    if b"<!DOCTYPE" in raw[:4096] or b"<!ENTITY" in raw:
        raise FileError("file.bad", "XML with a DOCTYPE")
    return ET.fromstring(raw)


def _docx_text(data: bytes) -> str:
    z = _zip(data)
    root = _xml(z, "word/document.xml")
    if root is None:
        raise FileError("file.bad", "no word/document.xml")
    w = "{%s}" % NS["w"]
    out: List[str] = []

    def para(p: ET.Element) -> str:
        parts = []
        for node in p.iter():
            if node.tag == w + "t" and node.text:
                parts.append(node.text)
            elif node.tag == w + "tab":
                parts.append("\t")
            elif node.tag in (w + "br", w + "cr"):
                parts.append("\n")
        text = "".join(parts).strip()
        style = p.find(f"{w}pPr/{w}pStyle")
        level = re.search(r"(\d)$", style.get(w + "val", "")) if style is not None and "eading" in style.get(w + "val", "") else None
        return ("#" * int(level.group(1)) + " " + text) if (level and text) else text

    body = root.find(w + "body")
    for block in (body if body is not None else []):
        if block.tag == w + "p":
            text = para(block)
            if text:
                out.append(text)
        elif block.tag == w + "tbl":
            for tr in block.iter(w + "tr"):
                cells = [" ".join(para(p) for p in tc.iter(w + "p")).strip() for tc in tr.iter(w + "tc")]
                if any(cells):
                    out.append(" | ".join(cells))
    return "\n\n".join(out)


def _column(ref: str) -> int:
    n = 0
    for ch in re.match(r"[A-Z]+", ref).group(0):
        n = n * 26 + (ord(ch) - 64)
    return n - 1


def _excel_date(serial: float, epoch1904: bool) -> str:
    base = datetime(1904, 1, 1) if epoch1904 else datetime(1899, 12, 30)
    moment = base + timedelta(days=serial)
    return moment.date().isoformat() if moment.time() == datetime.min.time() else moment.isoformat(sep=" ", timespec="minutes")


def _xlsx_tables(data: bytes) -> List[Table]:
    z = _zip(data)
    m, r = "{%s}" % NS["m"], "{%s}" % NS["r"]
    book = _xml(z, "xl/workbook.xml")
    if book is None:
        raise FileError("file.bad", "no xl/workbook.xml")
    pr = book.find(f"{m}workbookPr")
    epoch1904 = pr is not None and pr.get("date1904") in ("1", "true")
    links = _xml(z, "xl/_rels/workbook.xml.rels")
    rels = {rel.get("Id"): rel.get("Target") for rel in links} if links is not None else {}
    strings: List[str] = []
    shared = _xml(z, "xl/sharedStrings.xml")
    for si in (shared if shared is not None else []):
        strings.append("".join(t.text or "" for t in si.iter(m + "t")))
    dated: set = set()                                         # style indexes that show a date
    styles = _xml(z, "xl/styles.xml")
    if styles is not None:
        custom = {int(f.get("numFmtId")): f.get("formatCode", "") for f in styles.iter(m + "numFmt")}
        xfs = styles.find(f"{m}cellXfs")
        for i, xf in enumerate(xfs if xfs is not None else []):
            fid = int(xf.get("numFmtId") or 0)
            code = re.sub(r'"[^"]*"|\[[^\]]*\]', "", custom.get(fid, "")).lower()
            if fid in DATE_FORMATS or (fid in custom and re.search(r"[dy]", code)):
                dated.add(i)
    tables = []
    for sheet in book.iter(m + "sheet"):
        target = rels.get(sheet.get(r + "id"), "")
        target = target.lstrip("/") if target.startswith("/") else "xl/" + target
        root = _xml(z, target)
        if root is None:
            continue
        rows: List[List[Any]] = []
        for row in root.iter(m + "row"):
            values: Dict[int, Any] = {}
            for c in row.iter(m + "c"):
                kind, ref = c.get("t", "n"), c.get("r") or ""
                v = c.find(m + "v")
                text = v.text if v is not None else None
                if kind == "s" and text is not None:
                    value: Any = strings[int(text)] if int(text) < len(strings) else ""
                elif kind == "inlineStr":
                    value = "".join(t.text or "" for t in c.iter(m + "t"))
                elif kind == "b":
                    value = text == "1"
                elif kind in ("str", "e"):
                    value = text
                elif text is None:
                    value = None
                else:
                    number = float(text)
                    style = int(c.get("s") or 0)
                    value = _excel_date(number, epoch1904) if style in dated else (int(number) if number.is_integer() else number)
                col = _column(ref) if ref else len(values)
                values[col] = value
            if values:
                index = int(row.get("r") or len(rows) + 1) - 1
                while len(rows) < index:                       # rows Excel left out are empty rows
                    rows.append([])
                rows.append([values.get(i) for i in range(max(values) + 1)])
            if len(rows) > MAX_ROWS:
                raise FileError("file.big", f"more than {MAX_ROWS} rows")
        tables.append(Table(sheet.get("name") or f"Sheet{len(tables) + 1}", rows))
    return tables


def _csv_table(data: bytes, name: str) -> Table:
    text = decode(data)
    try:
        dialect = csv.Sniffer().sniff(text[:20000], delimiters=",;\t|")
    except csv.Error:
        dialect = csv.excel
    rows = [row for row in csv.reader(io.StringIO(text), dialect)]
    if len(rows) > MAX_ROWS:
        raise FileError("file.big", f"more than {MAX_ROWS} rows")
    return Table(Path(name).stem, rows)


def read_tables(data: bytes, name: str) -> List[Table]:
    """Every sheet of a spreadsheet: .xlsx (each sheet), .csv (one)."""
    suffix = Path(name).suffix.lower()
    if suffix == ".xlsx":
        return _xlsx_tables(data)
    if suffix == ".csv":
        return [_csv_table(data, name)]
    raise FileError("file.type", suffix)


def plain(value: Any) -> Any:
    """A cell value JSON can carry."""
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    return value
