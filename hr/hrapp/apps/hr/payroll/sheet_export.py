"""The month's payroll sheet as an Excel file (owner 20.11: «excel отчет этого месяца по выбранным фильтрам»).

The same numbers as the page, from the same `sheet.sheet()` (the caller's scope, the month's own columns, the filters):
the visible columns in the page's order with Qoʻlga last, one row per employee, the total row of the same values, and a
second sheet with the totals by branch. Money stays a number (so Excel adds it up), shown to the soʻm. Reads only.
"""

from __future__ import annotations

from datetime import date
from typing import Dict, List, Optional

from hrapp.apps.hr.access import HrCaller
from hrapp.runtime.clock import company_now

from . import sheet, xlsx

TEXT = {
    "uz": {"title": "Xodimlar ish haqi", "no": "№", "name": "Xodim", "tabel": "Tabel №", "total": "Jami",
           "people": "xodim", "filters": "Filtr", "all": "barcha xodimlar", "closed": "yopilgan", "open": "ochiq oy",
           "edited": "tahrirlangan", "made": "Tuzildi", "som": "summalar soʻmda", "byFilial": "Filiallar boʻyicha",
           "filial": "Filial", "count": "Xodimlar", "sheet": "Ish haqi"},
    "ru": {"title": "Зарплата сотрудников", "no": "№", "name": "Сотрудник", "tabel": "Таб. №", "total": "Итого",
           "people": "сотр.", "filters": "Фильтр", "all": "все сотрудники", "closed": "закрыт", "open": "открытый месяц",
           "edited": "исправлен", "made": "Сформирован", "som": "суммы в сумах", "byFilial": "По филиалам",
           "filial": "Филиал", "count": "Сотрудников", "sheet": "Зарплата"},
}
WIDTH = {"text": 22, "money": 15, "int": 9, "percent": 9, "number": 11}


def _cols(data: dict) -> List[dict]:
    shown = [c for c in data["columns"] if not c.get("hidden")]
    return [c for c in shown if c["key"] != "qolga"] + [c for c in shown if c["key"] == "qolga"]   # as on the page


def _label(c: dict, lang: str) -> str:
    return str(c.get(lang) or c.get("uz") or c["key"])


def build(caller: Optional[HrCaller], month: date, filters: Dict[str, str], lang: str = "uz") -> tuple:
    """(file bytes, file name, rows) of the month's sheet as the page shows it with these filters."""
    lang = lang if lang in TEXT else "uz"
    tx = TEXT[lang]
    data = sheet.sheet(caller, month, filters)
    cols = _cols(data)
    label = data["label"][lang]

    main = xlsx.Sheet(tx["sheet"], widths=[5, 28, 10] + [WIDTH.get(c["type"], 14) for c in cols])
    main.add([(f'{tx["title"]} — {label}', xlsx.STYLE_TITLE)])
    state = tx["closed"] if data["status"] == "CLOSED" else tx["open"]
    if data.get("edited"):
        state += f' · {tx["edited"]}'
    chosen = [f"{v}" for k in sheet.FILTERS if (v := (filters.get(k) or "").strip())]
    main.add([(f'{data["count"]} {tx["people"]} · {state} · {tx["som"]}', xlsx.STYLE_MUTED)])
    main.add([(f'{tx["filters"]}: {", ".join(chosen) if chosen else tx["all"]}', xlsx.STYLE_MUTED)])
    main.add([(f'{tx["made"]}: {company_now().strftime("%d.%m.%Y %H:%M")}', xlsx.STYLE_MUTED)])
    main.add()
    head = [tx["no"], tx["name"], tx["tabel"]] + [_label(c, lang) for c in cols]
    main.header_row = main.add([(h, xlsx.STYLE_HEAD) for h in head])
    main.filter_cols = len(head)
    for i, r in enumerate(data["rows"], start=1):
        cells = [(i, xlsx.STYLE_INT), r["name"], r["employeeNo"]]
        for c in cols:
            v = r["values"].get(c["key"])
            cells.append((v, xlsx.style_of(c["type"])) if c["type"] in sheet.NUMERIC_TYPES else (v or ""))
        main.add(cells)
    totals = data["totals"]
    main.add([(tx["total"], xlsx.STYLE_TOTAL_TEXT), (f'{data["count"]} {tx["people"]}', xlsx.STYLE_TOTAL_TEXT),
              ("", xlsx.STYLE_TOTAL_TEXT)]
             + [(totals.get(c["key"]) if c["type"] in sheet.NUMERIC_TYPES else "", xlsx.style_of(c["type"], total=True))
                for c in cols])

    money = [c for c in cols if c["type"] == "money"]
    by = xlsx.Sheet(tx["byFilial"], widths=[24, 11] + [15] * len(money))
    by.add([(f'{tx["byFilial"]} — {label}', xlsx.STYLE_TITLE)])
    by.add()
    head2 = [tx["filial"], tx["count"]] + [_label(c, lang) for c in money]
    by.header_row = by.add([(h, xlsx.STYLE_HEAD) for h in head2])
    for g in data["byFilial"]:
        by.add([g["name"], (g["count"], xlsx.STYLE_INT)] + [(g["totals"].get(c["key"]), xlsx.STYLE_MONEY) for c in money])
    by.add([(tx["total"], xlsx.STYLE_TOTAL_TEXT), (data["count"], xlsx.STYLE_TOTAL_INT)]
           + [(totals.get(c["key"]), xlsx.STYLE_TOTAL_MONEY) for c in money])

    tail = "-".join(v.replace(" ", "_") for v in chosen)[:60]
    name = f'ish-haqi-{data["month"]}{"-" + tail if tail else ""}.xlsx'
    return xlsx.workbook([main, by]), name, data["count"]
