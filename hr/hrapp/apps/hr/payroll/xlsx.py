"""A small .xlsx writer for the payroll exports (the platform carries no Excel library).

A workbook is a list of Sheet; a sheet is rows of cells; a cell is a value (str / int / float / Decimal / None) or a
(value, style) pair. Strings go inline, numbers stay numbers so Excel can add them up. The styles (STYLE_*) are fixed:
a title, a muted line, the header, money (#,##0), a whole number, a percent, and the same in bold for the total row.
A table's header row can be frozen and filtered.
"""

from __future__ import annotations

import io
import zipfile
from decimal import Decimal
from typing import Any, Iterable, List, Sequence
from xml.sax.saxutils import escape

(STYLE_TEXT, STYLE_TITLE, STYLE_MUTED, STYLE_HEAD, STYLE_MONEY, STYLE_INT, STYLE_PERCENT, STYLE_NUMBER,
 STYLE_TOTAL_TEXT, STYLE_TOTAL_MONEY, STYLE_TOTAL_INT, STYLE_TOTAL_PERCENT, STYLE_TOTAL_NUMBER) = range(13)

_STYLES = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
<numFmts count="2"><numFmt numFmtId="164" formatCode="#,##0"/><numFmt numFmtId="165" formatCode="0.0#"/></numFmts>
<fonts count="4">
<font><sz val="11"/><name val="Calibri"/></font>
<font><b/><sz val="14"/><name val="Calibri"/></font>
<font><sz val="10"/><color rgb="FF6B7280"/><name val="Calibri"/></font>
<font><b/><sz val="11"/><name val="Calibri"/></font>
</fonts>
<fills count="4">
<fill><patternFill patternType="none"/></fill>
<fill><patternFill patternType="gray125"/></fill>
<fill><patternFill patternType="solid"><fgColor rgb="FFF1F3F7"/><bgColor indexed="64"/></patternFill></fill>
<fill><patternFill patternType="solid"><fgColor rgb="FFE8EEFC"/><bgColor indexed="64"/></patternFill></fill>
</fills>
<borders count="3">
<border><left/><right/><top/><bottom/><diagonal/></border>
<border><left/><right/><top/><bottom style="thin"><color rgb="FFC9CFDB"/></bottom><diagonal/></border>
<border><left/><right/><top style="thin"><color rgb="FF8A93A6"/></top><bottom/><diagonal/></border>
</borders>
<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>
<cellXfs count="13">
<xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>
<xf numFmtId="0" fontId="1" fillId="0" borderId="0" xfId="0" applyFont="1"/>
<xf numFmtId="0" fontId="2" fillId="0" borderId="0" xfId="0" applyFont="1"/>
<xf numFmtId="0" fontId="3" fillId="2" borderId="1" xfId="0" applyFont="1" applyFill="1" applyBorder="1" applyAlignment="1"><alignment wrapText="1" vertical="center"/></xf>
<xf numFmtId="164" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/>
<xf numFmtId="1" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/>
<xf numFmtId="165" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/>
<xf numFmtId="4" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/>
<xf numFmtId="0" fontId="3" fillId="3" borderId="2" xfId="0" applyFont="1" applyFill="1" applyBorder="1"/>
<xf numFmtId="164" fontId="3" fillId="3" borderId="2" xfId="0" applyNumberFormat="1" applyFont="1" applyFill="1" applyBorder="1"/>
<xf numFmtId="1" fontId="3" fillId="3" borderId="2" xfId="0" applyNumberFormat="1" applyFont="1" applyFill="1" applyBorder="1"/>
<xf numFmtId="165" fontId="3" fillId="3" borderId="2" xfId="0" applyNumberFormat="1" applyFont="1" applyFill="1" applyBorder="1"/>
<xf numFmtId="4" fontId="3" fillId="3" borderId="2" xfId="0" applyNumberFormat="1" applyFont="1" applyFill="1" applyBorder="1"/>
</cellXfs>
<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles>
</styleSheet>"""

_BAD = {c for c in range(32) if c not in (9, 10, 13)}
_NS = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'
_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_HEAD = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'


def _clean(text: str) -> str:
    return escape("".join(ch for ch in text if ord(ch) not in _BAD))


def col_letter(index: int) -> str:
    """0 → A, 25 → Z, 26 → AA."""
    out, index = "", index + 1
    while index:
        index, rem = divmod(index - 1, 26)
        out = chr(65 + rem) + out
    return out


def style_of(kind: str, total: bool = False) -> int:
    """The style of a sheet column type (money / int / percent / number / text), plain or in the total row."""
    plain = {"money": STYLE_MONEY, "int": STYLE_INT, "percent": STYLE_PERCENT, "number": STYLE_NUMBER}
    bold = {"money": STYLE_TOTAL_MONEY, "int": STYLE_TOTAL_INT, "percent": STYLE_TOTAL_PERCENT, "number": STYLE_TOTAL_NUMBER}
    return (bold if total else plain).get(kind, STYLE_TOTAL_TEXT if total else STYLE_TEXT)


class Sheet:
    def __init__(self, name: str, widths: Sequence[float] = ()):
        self.name = "".join(ch for ch in name if ch not in "[]:*?/\\")[:31] or "Sheet"   # Excel's limits
        self.widths = list(widths)
        self.rows: List[List[Any]] = []
        self.header_row = 0     # 1-based row of the table header: frozen and filtered; 0 — none
        self.filter_cols = 0

    def add(self, cells: Iterable[Any] = ()) -> int:
        self.rows.append(list(cells))
        return len(self.rows)

    @staticmethod
    def _cell(ref: str, cell: Any) -> str:
        value, style = cell if isinstance(cell, tuple) else (cell, STYLE_TEXT)
        s = f' s="{style}"' if style else ""
        if value is None or value == "":
            return f'<c r="{ref}"{s}/>' if style else ""
        if isinstance(value, bool):
            value = int(value)
        if isinstance(value, (int, float, Decimal)):
            return f'<c r="{ref}"{s}><v>{value}</v></c>'
        return f'<c r="{ref}"{s} t="inlineStr"><is><t xml:space="preserve">{_clean(str(value))}</t></is></c>'

    def xml(self) -> str:
        out = [_HEAD, f"<worksheet {_NS}>", '<sheetPr><pageSetUpPr fitToPage="1"/></sheetPr>']
        if self.header_row:
            h = self.header_row
            out.append(f'<sheetViews><sheetView workbookViewId="0"><pane xSplit="1" ySplit="{h}" topLeftCell="B{h + 1}" '
                       'activePane="bottomRight" state="frozen"/></sheetView></sheetViews>')
        if self.widths:
            out.append("<cols>" + "".join(f'<col min="{i}" max="{i}" width="{w}" customWidth="1"/>'
                                          for i, w in enumerate(self.widths, start=1)) + "</cols>")
        out.append("<sheetData>")
        for r, row in enumerate(self.rows, start=1):
            height = ' ht="34" customHeight="1"' if r == self.header_row else ""
            out.append(f'<row r="{r}"{height}>' + "".join(self._cell(f"{col_letter(c)}{r}", v) for c, v in enumerate(row)) + "</row>")
        out.append("</sheetData>")
        if self.header_row and self.filter_cols:
            out.append(f'<autoFilter ref="A{self.header_row}:{col_letter(self.filter_cols - 1)}{self.header_row}"/>')
        out.append('<pageMargins left="0.4" right="0.4" top="0.5" bottom="0.5" header="0.3" footer="0.3"/>')
        out.append('<pageSetup orientation="landscape" fitToWidth="1" fitToHeight="0"/></worksheet>')
        return "".join(out)


def workbook(sheets: List[Sheet]) -> bytes:
    n = len(sheets)
    types = (_HEAD + '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
             '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
             '<Default Extension="xml" ContentType="application/xml"/>'
             '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
             '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
             + "".join(f'<Override PartName="/xl/worksheets/sheet{i}.xml" '
                       'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>' for i in range(1, n + 1))
             + "</Types>")
    rels = (_HEAD + '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            f'<Relationship Id="rId1" Type="{_REL}/officeDocument" Target="xl/workbook.xml"/></Relationships>')
    book = (_HEAD + f"<workbook {_NS}><sheets>"
            + "".join(f'<sheet name="{_clean(s.name)}" sheetId="{i}" r:id="rId{i}"/>' for i, s in enumerate(sheets, start=1))
            + "</sheets></workbook>")
    book_rels = (_HEAD + '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                 + "".join(f'<Relationship Id="rId{i}" Type="{_REL}/worksheet" Target="worksheets/sheet{i}.xml"/>' for i in range(1, n + 1))
                 + f'<Relationship Id="rId{n + 1}" Type="{_REL}/styles" Target="styles.xml"/></Relationships>')
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", types)
        z.writestr("_rels/.rels", rels)
        z.writestr("xl/workbook.xml", book)
        z.writestr("xl/_rels/workbook.xml.rels", book_rels)
        z.writestr("xl/styles.xml", _STYLES)
        for i, s in enumerate(sheets, start=1):
            z.writestr(f"xl/worksheets/sheet{i}.xml", s.xml())
    return buf.getvalue()
