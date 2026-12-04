"""Что делается сразу после выгрузки из учёта.

Importers: scripts/ask.sh (sync), scripts/zakaz.py (match).

1. Схема базы — до нужной версии (новые таблицы заказов, без потери данных).
2. Приходы Billz сверяются с нашими заказами: пришло всё — заказ сам
   переходит в «пришёл», и отсюда настоящий срок поставки.
3. Прогноз дневных продаж записывается на сегодня. Через неделю его
   сверяем с тем, что продали на деле, — так видно, врёт ли прогноз.
   Одна запись на товар в день: повторный запуск перезаписывает.
"""
from __future__ import annotations

from datetime import date
from typing import Dict

from ..core import demand as dem
from ..core.money import ZERO
from ..db import orders as O
from ..db import queries as q


def log_forecast(con, day: str = "") -> int:
    day = day or date.today().isoformat()
    stock = q.stock_by_item(con)
    s30, s14 = q.sold_qty(con, 30, day), q.sold_qty(con, 14, day)
    n = 0
    for pid in set(s30) | set(s14):
        a, b = s30.get(pid, {}).get("qty", ZERO), s14.get(pid, {}).get("qty", ZERO)
        if a <= ZERO and b <= ZERO:
            continue
        d = dem.daily_sales(a, b).value
        con.execute("INSERT OR REPLACE INTO forecast_log(calc_date, item_id, daily, stock) "
                    "VALUES(?,?,?,?)", (day, pid, float(d),
                                        float(stock.get(pid, {}).get("qty", ZERO))))
        n += 1
    con.commit()
    return n


def run(db_path: str) -> Dict:
    con = O.connect(db_path)
    try:
        got = O.match_arrivals(con)
        n = log_forecast(con)
    finally:
        con.close()
    return {"orders_received": [c["order"] for c in got if c["ok"]], "forecast_items": n}
