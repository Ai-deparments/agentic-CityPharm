"""A list a person sees on a page, as an Excel file (the Excel button of the pages' tables).

    POST /api/lists/xlsx         the rows a person sees on the seller's pages (the leads), as an .xlsx
"""

from __future__ import annotations

import re
from urllib.parse import quote

from django.http import HttpRequest, HttpResponse

from agentco import xlsx
from agentco.apps.accounts.access import forbidden, guard
from agentco.apps.core.http import BodyError, answer, json_body, methods
from agentco.apps.core.middleware import body_limit

XLSX_BYTES = 8 * 2 ** 20             # a list of a page: the pages send at most a few hundred rows
XLSX_ROWS, XLSX_COLS, XLSX_CELL = 5000, 40, 2000
XLSX_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
# who may take a page's list away as a file: those who may see a page that has one
LIST_VIEWERS = ("seller.view",)


def _plain_cell(value: object) -> object:
    """A cell as the page sent it: a number stays a number, anything else is short text, never a formula's start."""
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        return value
    text = str(value)[:XLSX_CELL]
    return "'" + text if text[:1] in ("=", "+", "-", "@") else text


@methods("POST")
@body_limit(XLSX_BYTES)
def list_xlsx(request: HttpRequest) -> HttpResponse:
    """The rows a person is looking at (found and sorted as on the page) as an .xlsx: the server counts nothing here, it
    writes what that person's page already shows, for those who may see a page with such a list (the seller's leads as
    sheets)."""
    person, refusal = guard(request)
    if refusal is not None:
        return refusal
    if not any(person.can(p) for p in LIST_VIEWERS):
        return forbidden(request, LIST_VIEWERS[0])
    try:
        body = json_body(request)
    except BodyError:
        return answer({"error": "bad json"}, 400)
    header, rows = body.get("header"), body.get("rows")
    if not isinstance(header, list) or not isinstance(rows, list) or not header or len(header) > XLSX_COLS or len(rows) > XLSX_ROWS \
            or not all(isinstance(r, list) and len(r) <= XLSX_COLS for r in rows):
        return answer({"error": "bad list"}, 400)
    name = re.sub(r"[^\w.\- ]+", "_", str(body.get("name") or "list")).strip(" ._")[:80] or "list"
    data = xlsx.build([xlsx.Sheet(name[:31], [str(h)[:XLSX_CELL] for h in header],
                                  [[_plain_cell(c) for c in r] for r in rows])])
    response = HttpResponse(data, content_type=XLSX_TYPE)
    response["Content-Disposition"] = f"attachment; filename*=UTF-8''{quote(name)}.xlsx"
    return response
