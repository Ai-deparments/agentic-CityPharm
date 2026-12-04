"""Spreadsheets as a data source: a company's own Excel or CSV file, read as a typed table. The `spreadsheets`
package's connector `sheets` answers the agents' sales and stock questions from it; the monitor's Spreadsheets page
maps it (docs/data.md).

What each kind of table holds (sales, stock, products, purchases) and which columns the agents' questions need is in
the package's tables.yaml. Which file, sheet and columns are the company's own is in company.yaml:

    packages:
      spreadsheets:
        config:
          tables:
            sales: {file: savdo.xlsx, sheet: Sotuv, columns: {date: Sana, product: Mahsulot, revenue: Summa}}

The files live in the company's sheets/ folder. A table is read when it is asked for, and read again only when its
file changes; nothing is copied anywhere. Values are typed the way people write them: numbers with spaces or commas
("12 500,50", "1,250.5", "(300)", "15 000 so'm"), and dates as Excel stores them or written like 06.10.2025.

Rows that do not come from a file (a Google sheet, read by the package's connector) are typed by `typed`, the same way.
"""

from __future__ import annotations

import re
import threading
from collections import OrderedDict
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import yaml

from .catalog import DEFAULT_MARKETPLACE
from .files import TABLE_TYPES, FileError, Table, plain, read_tables

FOLDER = "sheets"                                  # inside the company folder
HEADER_SCAN = 30                                   # the header row is looked for in the first rows only
KEEP = 6                                           # files and tables kept read in memory (the newest)
TOTALS = {"jami", "итого", "всего", "total", "totals", "grandtotal", "hammasi", "umumiy", "итог", "subtotal"}


class SheetError(ValueError):
    """A table that cannot be read the way it is set. `code` is a setup_text key (sheet.*), `values` fill it in."""

    def __init__(self, code: str, **values: Any):
        super().__init__(code)
        self.code, self.values = code, values


def google(marketplace: str = str(DEFAULT_MARKETPLACE)):
    """The package's Google Sheets reader (connectors/sheets/gsheets.py), for the Spreadsheets and Connections pages."""
    return google_at(Path(marketplace) / "packages" / "spreadsheets" / "connectors" / "sheets" / "gsheets.py")


def google_at(path: Path):
    """gsheets.py loaded once per process, under one name per file: the connector's pos and stock copies and the pages
    share its tokens and the rows it read (Google allows 60 reads a minute per account)."""
    import hashlib
    import importlib.util
    import sys
    path = Path(path).resolve()
    name = "agentco_sheets_google_" + hashlib.sha1(str(path).encode("utf-8")).hexdigest()[:10]
    with _load_lock:
        if name not in sys.modules:
            spec = importlib.util.spec_from_file_location(name, path)
            module = importlib.util.module_from_spec(spec)
            sys.modules[name] = module                               # before it runs: its dataclasses look it up
            try:
                spec.loader.exec_module(module)  # type: ignore[union-attr]
            except BaseException:
                del sys.modules[name]
                raise
        return sys.modules[name]


_load_lock = threading.RLock()


@lru_cache(maxsize=4)
def kinds(marketplace: str = str(DEFAULT_MARKETPLACE)) -> Dict[str, Dict[str, Any]]:
    """The package's tables.yaml: kind → label, hint, capability, main, fields (type, required, label, guess)."""
    path = Path(marketplace) / "packages" / "spreadsheets" / "tables.yaml"
    return yaml.safe_load(path.read_text(encoding="utf-8")) or {}


def tables_of(config: Optional[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    """The tables a company set, from the package's settings."""
    tables = (config or {}).get("tables") or {}
    return {k: v for k, v in tables.items() if isinstance(v, dict)}


def label(value: Any, lang: str = "en") -> str:
    if isinstance(value, dict):
        return str(value.get(lang) or value.get("en") or next(iter(value.values()), ""))
    return str(value or "")


def message(exc: SheetError, lang: str = "en", marketplace: str = str(DEFAULT_MARKETPLACE)) -> str:
    """A SheetError in words (EN/UZ), with the kind of table and its field named the way the page names them."""
    from .setup_text import text as say
    values = dict(exc.values)
    spec = kinds(marketplace).get(str(values.get("kind") or ""), {})
    if "kind" in values:
        values["kind"] = label(spec.get("label"), lang) or values["kind"]
    if "field_id" in values:
        values["field"] = label(((spec.get("fields") or {}).get(values["field_id"]) or {}).get("label"), lang) or values["field_id"]
    if values.get("why"):
        values["why"] = say(values["why"], lang)
    return say(exc.code, lang, **values)


# ------------------------------------------------------------------ values
_SPACE = re.compile(r"[\s   '’`ʼ]")
_AROUND = re.compile(r"^[^\d+\-.,]+|[^\d.,]+$")
_ISO = re.compile(r"(\d{4})[./-](\d{1,2})[./-](\d{1,2})(?:[ T].*)?$")
_DMY = re.compile(r"(\d{1,2})[./-](\d{1,2})[./-](\d{2}|\d{4})(?:[ T,].*)?$")


def number(value: Any) -> Optional[float]:
    """A number however it was typed: 12500, "12 500,50", "1,250.50", "1.250.000", "(300)" = -300, "15 000 so'm".
    None when it is not one."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return None if value != value else value                     # NaN
    s = str(value).strip().replace("−", "-")
    negative = s.startswith("(") and s.endswith(")")
    if negative:
        s = s[1:-1]
    s = _SPACE.sub("", _AROUND.sub("", s))
    if s.startswith(("-", "+")):
        negative, s = negative != s.startswith("-"), s[1:]
    if not s or not re.fullmatch(r"[\d.,]+", s) or not re.search(r"\d", s):
        return None
    if "," in s and "." in s:                                        # the last of the two is the decimal mark
        s = s.replace(".", "").replace(",", ".") if s.rfind(",") > s.rfind(".") else s.replace(",", "")
    elif "," in s:
        whole, _, rest = s.partition(",")
        thousands = s.count(",") > 1 or (len(rest) == 3 and whole not in ("", "0"))
        s = s.replace(",", "") if thousands else s.replace(",", ".")
    elif s.count(".") > 1:
        s = s.replace(".", "")
    try:
        n = float(s)
    except ValueError:
        return None
    n = -n if negative else n
    return int(n) if n.is_integer() and abs(n) < 2 ** 53 else n


def day(value: Any) -> Optional[date]:
    """A date from Excel (an ISO text from files.read_tables, or its day number) or typed: 2025-10-06, 06.10.2025,
    6/10/25 (day first, as in Uzbekistan). None when it is not one."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, (int, float)):                              # an Excel day number written into a CSV
        return (datetime(1899, 12, 30) + timedelta(days=float(value))).date() if 20000 <= value <= 80000 else None
    s = str(value).strip()
    m = _ISO.match(s)
    if m:
        y, mo, d = (int(x) for x in m.groups())
    else:
        m = _DMY.match(s)
        if not m:
            return None
        d, mo, y = (int(x) for x in m.groups())
        y += 2000 if y < 100 else 0
    try:
        return date(y, mo, d)
    except ValueError:
        return None


def text(value: Any) -> Optional[str]:
    if value is None:
        return None
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    s = " ".join(str(value).split())
    return s or None


def key(value: Any) -> str:
    """For matching names: letters and digits of any alphabet, case and spaces ignored ("Do'kon №" → "dokon")."""
    return re.sub(r"[\W_]", "", str(value or "").casefold())


TYPED = {"number": number, "date": day, "text": text}


# ------------------------------------------------------------------ the header and the columns
def _filled(cell: Any) -> bool:
    return cell is not None and str(cell).strip() != ""


def _wordy(cell: Any) -> bool:
    return isinstance(cell, str) and _filled(cell) and number(cell) is None and day(cell) is None


def header_row(rows: List[List[Any]]) -> int:
    """Where the header is (0-based): the first row near the top with about as many cells as the widest row there,
    nearly all of them words. A title line above it has one cell; data rows have numbers and dates."""
    top = rows[:HEADER_SCAN]
    counts = [sum(_filled(c) for c in row) for row in top]
    if not counts or max(counts) == 0:
        return 0
    need = max(2, -(-max(counts) * 6 // 10)) if max(counts) >= 2 else 1
    for i, row in enumerate(top):
        cells = [c for c in row if _filled(c)]
        if len(cells) >= need and sum(_wordy(c) for c in cells) >= 0.8 * len(cells):
            return i
    return 0


def headers(rows: List[List[Any]], at: int) -> List[str]:
    """The column names of the header row; a column without one is "(3)", a repeated name gets " (2)"."""
    row = rows[at] if at < len(rows) else []
    width = max([len(row)] + [len(r) for r in rows[at + 1:at + 200]])
    out: List[str] = []
    seen: Dict[str, int] = {}
    for i in range(width):
        name = " ".join(str(row[i]).split()) if i < len(row) and _filled(row[i]) else f"({i + 1})"
        seen[name] = seen.get(name, 0) + 1
        out.append(name if seen[name] == 1 else f"{name} ({seen[name]})")
    return out


def guess(kind: Dict[str, Any], names: List[str]) -> Dict[str, str]:
    """The column each field most likely is, from the header names (English, Uzbek, Russian): exact names first, then
    names that contain one ("Sotuv summasi" → revenue). Each column is used once."""
    keys = {n: key(n) for n in names}
    out: Dict[str, str] = {}
    used: set = set()
    for exact in (True, False):
        for fname, spec in (kind.get("fields") or {}).items():
            if fname in out:
                continue
            wanted = [key(g) for g in spec.get("guess") or []]
            for n in names:
                k = keys[n]
                if n in used or not k:
                    continue
                if (k in wanted) if exact else any(len(w) >= 3 and (k.startswith(w) or w in k) for w in wanted):
                    out[fname] = n
                    used.add(n)
                    break
    return out


# ------------------------------------------------------------------ reading a table
@dataclass
class Loaded:
    kind: str
    file: str
    sheet: str
    updated: float                                       # the file's modification time
    rows: List[Dict[str, Any]]                           # field → typed value, for rows with every required field
    mapped: List[str]                                    # fields that have a column
    skipped: int = 0                                     # rows left out: a required field empty or unreadable, or a total
    bad: Dict[str, int] = field(default_factory=dict)    # field → values that are not of its type
    first_bad: Dict[str, int] = field(default_factory=dict)   # field → the first such row (as numbered in the file)
    origin: Dict[str, Any] = field(default_factory=dict) # rows not from a file: where they came from ({} for a file)


_lock = threading.Lock()
_files: "OrderedDict[tuple, List[Table]]" = OrderedDict()
_tables: "OrderedDict[tuple, Loaded]" = OrderedDict()


def _remember(cache: OrderedDict, k: tuple, value: Any) -> Any:
    with _lock:
        cache[k] = value
        cache.move_to_end(k)
        while len(cache) > KEEP:
            cache.popitem(last=False)
    return value


def path_of(company_dir: Path, name: Any) -> Path:
    """A file in the company's sheets/ folder: a plain name of an .xlsx or .csv, nothing else."""
    name = str(name or "")
    if not name or "/" in name or "\\" in name or "\0" in name or name.startswith(".") or Path(name).suffix.lower() not in TABLE_TYPES:
        raise SheetError("sheet.bad_name", file=name)
    return Path(company_dir) / FOLDER / name


def read_file(path: Path) -> List[Table]:
    """Every sheet of a file, kept until the file changes."""
    if not path.is_file():
        raise SheetError("sheet.no_file", file=path.name)
    st = path.stat()
    k = (str(path), st.st_mtime_ns, st.st_size)
    with _lock:
        if k in _files:
            _files.move_to_end(k)
            return _files[k]
    try:
        tables = read_tables(path.read_bytes(), path.name)
    except FileError as exc:
        raise SheetError("sheet.unreadable", file=path.name, why=exc.code) from None
    return _remember(_files, k, tables)


def pick(tables: List[Table], name: Optional[str], file: str = "") -> Table:
    if name:
        found = next((t for t in tables if t.name == name), None) or next((t for t in tables if t.name.casefold() == str(name).casefold()), None)
        if found is None:
            raise SheetError("sheet.no_sheet", file=file, sheet=name, sheets=", ".join(t.name for t in tables))
        return found
    return next((t for t in tables if any(any(_filled(c) for c in r) for r in t.rows)), tables[0] if tables else Table("", []))


def load(company_dir: Path, table: Dict[str, Any], kind: str, marketplace: str = str(DEFAULT_MARKETPLACE)) -> Loaded:
    """One table as the company set it: {file, sheet, header_row, columns: {field: column name}} → typed rows."""
    spec = kinds(marketplace).get(kind)
    if spec is None:
        raise SheetError("sheet.kind", kind=kind)
    path = path_of(company_dir, table.get("file"))
    fields = spec.get("fields") or {}
    columns = {f: str(c) for f, c in (table.get("columns") or {}).items() if c and f in fields}
    tables = read_file(path)                                          # raises sheet.no_file / sheet.unreadable
    st = path.stat()
    k = (str(path), st.st_mtime_ns, st.st_size, str(table.get("sheet") or ""), int(table.get("header_row") or 0),
         tuple(sorted(columns.items())), kind)
    with _lock:
        if k in _tables:
            _tables.move_to_end(k)
            return _tables[k]
    sheet = pick(tables, table.get("sheet"), path.name)
    return _remember(_tables, k, _typed(kind, fields, table, columns, sheet.rows, path.name, sheet.name, st.st_mtime))


def typed(kind: str, table: Dict[str, Any], rows: List[List[Any]], file: str, sheet: str = "", updated: float = 0.0,
          version: Any = None, first_row: int = 1, origin: Optional[Dict[str, Any]] = None,
          marketplace: str = str(DEFAULT_MARKETPLACE)) -> Loaded:
    """Rows that did not come from a file in sheets/ (a Google sheet: the spreadsheets package's connector), typed
    exactly like a file's: the same header row, columns, types, totals and rows left out. `file` names them in messages,
    `first_row` is the sheet's own number of the first row given (a range may start lower), `version` names this copy
    of the rows (kept typed while it is the same; None = not kept), `origin` says where they came from."""
    spec = kinds(marketplace).get(kind)
    if spec is None:
        raise SheetError("sheet.kind", kind=kind)
    fields = spec.get("fields") or {}
    columns = {f: str(c) for f, c in (table.get("columns") or {}).items() if c and f in fields}
    offset = max(0, int(first_row or 1) - 1)
    if table.get("header_row") and int(table["header_row"]) <= offset:   # a header row above the range: its first row
        table = dict(table, header_row=offset + 1)
    k = None
    if version is not None:
        k = ("rows", version, int(table.get("header_row") or 0), tuple(sorted(columns.items())), kind)
        with _lock:
            if k in _tables:
                _tables.move_to_end(k)
                return _tables[k]
    loaded = _typed(kind, fields, table, columns, rows, file, sheet, updated, offset)
    loaded.origin = dict(origin or {})
    return _remember(_tables, k, loaded) if k else loaded


def _typed(kind: str, fields: Dict[str, Any], table: Dict[str, Any], columns: Dict[str, str], rows: List[List[Any]],
           file: str, sheet: str, updated: float, offset: int = 0) -> Loaded:
    """Rows → typed records by the table's columns. `offset`: rows of the sheet above the first row given."""
    at = int(table["header_row"]) - 1 - offset if table.get("header_row") else header_row(rows)
    names = headers(rows, at)
    needed = [f for f, s in fields.items() if s.get("required") and f not in columns]
    if needed:
        raise SheetError("sheet.field_needed", kind=kind, field_id=needed[0])
    index: Dict[str, int] = {}
    for f, col in columns.items():
        if col not in names:
            raise SheetError("sheet.no_column", kind=kind, field_id=f, file=file, column=col)
        index[f] = names.index(col)
    named = [f for f in index if (fields[f].get("type") or "text") == "text" and fields[f].get("required")]
    out: List[Dict[str, Any]] = []
    skipped, bad, first = 0, {}, {}
    for n, row in enumerate(rows[at + 1:], start=at + 2 + offset):
        if not any(_filled(c) for c in row):
            continue
        rec: Dict[str, Any] = {}
        keep = True
        for f, i in index.items():
            raw = row[i] if i < len(row) else None
            value = TYPED[fields[f].get("type") or "text"](raw)
            if value is None and _filled(raw):
                bad[f] = bad.get(f, 0) + 1
                first.setdefault(f, n)
            if value is None and fields[f].get("required"):
                keep = False
            rec[f] = value
        if keep and any(key(rec[f]) in TOTALS for f in named):          # "Jami" / "Итого" lines are not products
            keep = False
        if keep:
            out.append(rec)
        else:
            skipped += 1
    return Loaded(kind, file, sheet, updated, out, sorted(index), skipped, bad, first)


def summary(t: Loaded) -> Dict[str, Any]:
    """What the page says about a table: rows read and left out, dates covered, how many branches and products."""
    dates = [r["date"] for r in t.rows if r.get("date")]
    out: Dict[str, Any] = {"rows": len(t.rows), "skipped": t.skipped, "bad": t.bad, "first_bad": t.first_bad,
                           "file": t.file, "sheet": t.sheet, "updated": t.updated}
    if t.origin:
        out["source"] = dict(t.origin)
    if dates:
        out["from"], out["until"] = min(dates).isoformat(), max(dates).isoformat()
    for f, name in (("branch", "branches"), ("product", "products"), ("document", "documents"), ("supplier", "suppliers")):
        if f in t.mapped:
            out[name] = len({key(r[f]) for r in t.rows if r.get(f)})
    return out


def preview(company_dir: Path, name: str, sheet: Optional[str] = None, header: Optional[int] = None, n: int = 6) -> Dict[str, Any]:
    """A file as the page shows it before its columns are chosen: its sheets, the header row found, the column names,
    the first rows and a few values of each column."""
    path = path_of(company_dir, name)
    tables = read_file(path)
    t = pick(tables, sheet, path.name)
    return {"file": path.name, "sheets": [x.name for x in tables], "sheet": t.name, **preview_rows(t.rows, header, n)}


def preview_rows(rows: List[List[Any]], header: Optional[int] = None, n: int = 6, first_row: int = 1) -> Dict[str, Any]:
    """Rows as the page shows them before their columns are chosen (a file's sheet, or a Google sheet's range): the
    header row (numbered as in the sheet: `first_row` is the sheet's number of rows[0], as in `typed`), the column names,
    the first rows and a few values of each column."""
    offset = max(0, int(first_row or 1) - 1)
    at = max(0, int(header) - 1 - offset) if header else header_row(rows)
    names = headers(rows, at)
    body = [r for r in rows[at + 1:] if any(_filled(c) for c in r)]
    samples: Dict[str, List[Any]] = {}
    for i, col in enumerate(names):
        seen: List[Any] = []
        for r in body:
            v = plain(r[i]) if i < len(r) else None
            if _filled(v) and v not in seen:
                seen.append(v)
            if len(seen) == 3:
                break
        samples[col] = seen
    return {"header_row": at + 1 + offset, "headers": names,
            "rows": [[plain(r[i]) if i < len(r) else None for i in range(len(names))] for r in body[:n]], "total": len(body),
            "samples": samples}


def files(company_dir: Path) -> List[Dict[str, Any]]:
    folder = Path(company_dir) / FOLDER
    if not folder.is_dir():
        return []
    return [{"name": f.name, "size": f.stat().st_size, "modified": f.stat().st_mtime}
            for f in sorted(folder.iterdir()) if f.is_file() and not f.name.startswith(".") and f.suffix.lower() in TABLE_TYPES]
