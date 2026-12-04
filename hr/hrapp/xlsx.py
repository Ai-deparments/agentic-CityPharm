"""A spreadsheet (.xlsx) the agents give people: sheets of a header and rows, numbers as numbers (a person sorts and
sums them in Excel), the header bold and frozen with a filter on it, columns as wide as their text. Standard library
only (a zip of XML); hrapp/files.py reads it back. The packages' `excel` tools (ombor-desk, taminot-desk) write
their lists with it and hand the file over through hrapp.runtime.media.keep_file.

    build([Sheet("Lying", ["Product", "Qty"], [["Gel", 2], ["Mask", 170]])])  →  the .xlsx bytes

A sheet may name a grade column (cells "A" / "B" / "C" take green, amber, red) and a total row (bold, under the data, outside
the filter), for the lists a person sorts by class and sums (ABC).

A cell: int / float / Decimal = a number; None = empty; bool = "+" or empty (a column a person filters); anything
else = its text (a date as ISO). Text loses the characters XML cannot carry and is cut at Excel's 32 767.
"""

from __future__ import annotations

import io
import re
import zipfile

from datetime import date, datetime
from decimal import Decimal
from typing import Any, List, Optional, Sequence
from xml.sax.saxutils import escape

MAX_ROWS = 1_048_575                     # Excel's sheet, under the header
MAX_TEXT = 32_767
BAD_XML = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f￾￿]")
BAD_SHEET = re.compile(r"[\[\]:*?/\\]")
WIDTH = (8, 60)                          # a column's width in characters: at least, at most

INT, DEC, HEAD = 1, 2, 3                 # styles.xml cellXfs: a whole number, a fraction, the header
GRADE = {"A": 4, "B": 5, "C": 6}         # the class cells: green, amber, red
TOT_TEXT, TOT_INT, TOT_DEC = 7, 8, 9     # the total row: bold with a line above


class Sheet:
    """One sheet: its name, the header row and the rows under it."""

    def __init__(self, name: str, header: Sequence[str], rows: Sequence[Sequence[Any]] = (),
                 grade: Optional[int] = None, total: Optional[Sequence[Any]] = None):
        self.name, self.header, self.rows = name, list(header), list(rows)
        self.grade = grade if isinstance(grade, int) and not isinstance(grade, bool) and grade >= 0 else None
        self.total = list(total) if total else None


def _col(i: int) -> str:
    """0 → A, 25 → Z, 26 → AA."""
    out = ""
    i += 1
    while i:
        i, r = divmod(i - 1, 26)
        out = chr(65 + r) + out
    return out


def _text(value: Any) -> str:
    if isinstance(value, (date, datetime)):
        value = value.isoformat()
    return BAD_XML.sub("", str(value))[:MAX_TEXT]


def _cell(ref: str, value: Any, header: bool = False, text_style: int = 0, total: bool = False) -> str:
    if value is None or value == "":
        return f'<c r="{ref}" s="{text_style}"/>' if text_style else ""
    if isinstance(value, bool):
        value = "+" if value else ""
        if not value:
            return ""
    if not header and isinstance(value, (int, float, Decimal)):
        number = Decimal(str(value))
        if not number.is_finite():
            return ""
        whole = number == number.to_integral_value()
        shown = format(number.quantize(Decimal(1)) if whole else number.normalize(), "f")
        style = (TOT_INT if whole else TOT_DEC) if total else (INT if whole else DEC)
        return f'<c r="{ref}" s="{style}"><v>{shown}</v></c>'
    style = f' s="{HEAD}"' if header else f' s="{text_style}"' if text_style else ""
    return f'<c r="{ref}" t="inlineStr"{style}><is><t xml:space="preserve">{escape(_text(value))}</t></is></c>'


def _width(value: Any) -> int:
    if value is None:
        return 0
    if isinstance(value, (int, float, Decimal)) and not isinstance(value, bool):
        return len(f"{value:,}") + 1
    return max((len(part) for part in _text(value).splitlines()), default=0)


def _sheet_xml(sheet: Sheet) -> str:
    header = list(sheet.header)
    rows = [list(r) for r in list(sheet.rows)[:MAX_ROWS]]
    total = list(sheet.total or [])
    ncols = max([len(header)] + [len(r) for r in rows] + [len(total)]) or 1
    widths = [max([_width(header[i]) + 2 if i < len(header) else 0]
                  + [_width(r[i]) for r in rows + [total] if i < len(r)]) for i in range(ncols)]
    cols = "".join(f'<col min="{i + 1}" max="{i + 1}" width="{min(max(w + 1, WIDTH[0]), WIDTH[1])}" customWidth="1"/>'
                   for i, w in enumerate(widths))
    lines = []
    for n, row in enumerate([header] + rows, start=1):
        cells = "".join(_cell(f"{_col(i)}{n}", v, header=n == 1,
                              text_style=GRADE.get(str(v).strip().upper(), 0) if sheet.grade == i and n > 1 else 0)
                        for i, v in enumerate(row))
        lines.append(f'<row r="{n}">{cells}</row>')
    last = f"{_col(ncols - 1)}{len(rows) + 1}"                      # the filter covers the data only
    end = f"{_col(ncols - 1)}{len(rows) + 1 + (1 if total else 0)}"
    if total:
        n = len(rows) + 2
        cells = "".join(_cell(f"{_col(i)}{n}", total[i] if i < len(total) else None, text_style=TOT_TEXT, total=True) for i in range(ncols))
        lines.append(f'<row r="{n}">{cells}</row>')
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            f'<dimension ref="A1:{end}"/>'
            '<sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" '
            'state="frozen"/></sheetView></sheetViews>'
            f'<cols>{cols}</cols><sheetData>{"".join(lines)}</sheetData>'
            f'<autoFilter ref="A1:{last}"/></worksheet>')


def _names(sheets: Sequence[Sheet]) -> List[str]:
    """Sheet names Excel accepts: no []:*?/\\, at most 31 characters, none twice (case aside)."""
    out: List[str] = []
    for i, s in enumerate(sheets, start=1):
        base = BAD_SHEET.sub(" ", _text(s.name)).strip().strip("'")[:31] or f"Sheet{i}"
        name, n = base, 2
        while name.lower() in (x.lower() for x in out):
            tail = f" ({n})"
            name, n = base[:31 - len(tail)] + tail, n + 1
        out.append(name)
    return out


STYLES = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
          '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
          '<numFmts count="1"><numFmt numFmtId="164" formatCode="#,##0.0##"/></numFmts>'
          '<fonts count="3"><font><sz val="11"/><name val="Calibri"/></font>'
          '<font><b/><sz val="11"/><name val="Calibri"/></font>'
          '<font><b/><sz val="11"/><color rgb="FFFFFFFF"/><name val="Calibri"/></font></fonts>'
          '<fills count="6"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill>'
          '<fill><patternFill patternType="solid"><fgColor rgb="FFEDEDED"/><bgColor indexed="64"/></patternFill></fill>'
          '<fill><patternFill patternType="solid"><fgColor rgb="FF3CB371"/><bgColor indexed="64"/></patternFill></fill>'
          '<fill><patternFill patternType="solid"><fgColor rgb="FFF0B429"/><bgColor indexed="64"/></patternFill></fill>'
          '<fill><patternFill patternType="solid"><fgColor rgb="FFD64545"/><bgColor indexed="64"/></patternFill></fill></fills>'
          '<borders count="2"><border><left/><right/><top/><bottom/><diagonal/></border>'
          '<border><left/><right/><top style="thin"><color auto="1"/></top><bottom/><diagonal/></border></borders>'
          '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
          '<cellXfs count="10"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>'
          '<xf numFmtId="3" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/>'
          '<xf numFmtId="164" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/>'
          '<xf numFmtId="0" fontId="1" fillId="2" borderId="0" xfId="0" applyFont="1" applyFill="1"/>'
          '<xf numFmtId="0" fontId="1" fillId="3" borderId="0" xfId="0" applyFont="1" applyFill="1" applyAlignment="1"><alignment horizontal="center"/></xf>'
          '<xf numFmtId="0" fontId="1" fillId="4" borderId="0" xfId="0" applyFont="1" applyFill="1" applyAlignment="1"><alignment horizontal="center"/></xf>'
          '<xf numFmtId="0" fontId="2" fillId="5" borderId="0" xfId="0" applyFont="1" applyFill="1" applyAlignment="1"><alignment horizontal="center"/></xf>'
          '<xf numFmtId="0" fontId="1" fillId="0" borderId="1" xfId="0" applyFont="1" applyBorder="1"/>'
          '<xf numFmtId="3" fontId="1" fillId="0" borderId="1" xfId="0" applyNumberFormat="1" applyFont="1" applyBorder="1"/>'
          '<xf numFmtId="164" fontId="1" fillId="0" borderId="1" xfId="0" applyNumberFormat="1" applyFont="1" applyBorder="1"/></cellXfs>'
          '<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles></styleSheet>')


def build(sheets: Sequence[Sheet]) -> bytes:
    """The .xlsx bytes of these sheets (at least one: an empty book is no file a person can open)."""
    sheets = list(sheets) or [Sheet("Sheet1", [])]
    names = _names(sheets)
    n = len(sheets)
    overrides = "".join(f'<Override PartName="/xl/worksheets/sheet{i}.xml" ContentType="application/'
                        'vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>' for i in range(1, n + 1))
    filters = "".join(
        f'<definedName name="_xlnm._FilterDatabase" localSheetId="{i}" hidden="1">'
        f"{escape(chr(39) + names[i].replace(chr(39), chr(39) * 2) + chr(39))}!$A$1:"
        f"${_col(max([len(s.header)] + [len(r) for r in s.rows] or [1]) - 1)}${len(list(s.rows)[:MAX_ROWS]) + 1}"
        "</definedName>" for i, s in enumerate(sheets))
    parts = {
        "[Content_Types].xml": '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/xl/workbook.xml" ContentType="application/'
            'vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
            '<Override PartName="/xl/styles.xml" ContentType="application/'
            f'vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>{overrides}</Types>',
        "_rels/.rels": '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/'
            'officeDocument" Target="xl/workbook.xml"/></Relationships>',
        "xl/workbook.xml": '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
            '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets>'
            + "".join(f'<sheet name="{escape(names[i - 1], {chr(34): "&quot;"})}" sheetId="{i}" r:id="rId{i}"/>'
                      for i in range(1, n + 1))
            + f"</sheets><definedNames>{filters}</definedNames></workbook>",
        "xl/_rels/workbook.xml.rels": '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            + "".join(f'<Relationship Id="rId{i}" Type="http://schemas.openxmlformats.org/officeDocument/2006/'
                      f'relationships/worksheet" Target="worksheets/sheet{i}.xml"/>' for i in range(1, n + 1))
            + f'<Relationship Id="rId{n + 1}" Type="http://schemas.openxmlformats.org/officeDocument/2006/'
              'relationships/styles" Target="styles.xml"/></Relationships>',
        "xl/styles.xml": STYLES,
    }
    for i, s in enumerate(sheets, start=1):
        parts[f"xl/worksheets/sheet{i}.xml"] = _sheet_xml(s)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, xml in parts.items():
            z.writestr(name, xml.encode("utf-8"))
    return buf.getvalue()
