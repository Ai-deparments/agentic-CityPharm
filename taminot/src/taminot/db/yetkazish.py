"""Срок доставки по поставщику, который задаёт человек: чтение и запись.
Importers: web/server.py (POST /api/yetkazish), web/pages.py (раздел
«Правила»), db/queries.py lead_po_tovaru (заказ берёт срок отсюда).

Просьба клиента 27.10: «taminotchilar bo'yicha srok sozlash» — у каждого
поставщика свой срок, а не один на всех. Срок лежит в
suppliers.default_lead_days: выгрузка Billz это поле не трогает (она
обновляет только имя, долг и телефон). Не задан — заказ считает по общему
сроку из настроек (lead_days). Каждое изменение — строка в audit_log:
кто, было, стало.
"""
from __future__ import annotations

import json
import sqlite3
from datetime import date, datetime, timedelta
from typing import Dict, List, Optional

MIN_DNEY, MAX_DNEY = 1, 120


class Otkaz(Exception):
    """Срок не принят: ru/uz — почему, для человека."""

    def __init__(self, ru: str, uz: str):
        super().__init__(ru)
        self.ru, self.uz = ru, uz


def spisok(con: sqlite3.Connection, today: Optional[date] = None) -> List[Dict]:
    """Поставщики, у которых брали за год, и те, кому срок уже задан."""
    today = today or date.today()
    god = (today - timedelta(days=365)).isoformat()
    rows = con.execute("""
        SELECT s.id, s.name, s.default_lead_days AS days,
               COUNT(DISTINCT p.purchase_date) AS prihodov, MAX(p.purchase_date) AS last,
               COUNT(DISTINCT p.item_id) AS tovarov
        FROM suppliers s
        LEFT JOIN purchases p ON p.supplier_id = s.id AND p.purchase_date >= ? AND p.qty > 0
        GROUP BY s.id
        HAVING prihodov > 0 OR s.default_lead_days IS NOT NULL
        ORDER BY prihodov DESC, s.name""", (god,))
    return [dict(r) for r in rows]


def _postavshik(con: sqlite3.Connection, sid) -> sqlite3.Row:
    r = con.execute("SELECT id, name, default_lead_days AS days FROM suppliers WHERE id = ?",
                    (str(sid or ""),)).fetchone()
    if r is None:
        raise Otkaz("Нет такого поставщика", "Bunday yetkazib beruvchi yoʻq")
    return r


def _zhurnal(con, kto: str, sid: str, bylo, stalo) -> None:
    con.execute("INSERT INTO audit_log(ts, actor, action, before_json, after_json) VALUES(?,?,?,?,?)",
                (datetime.now().isoformat(timespec="seconds"), None, "yetkazish_muddati",
                 json.dumps({"supplier": sid, "days": bylo}, ensure_ascii=False),
                 json.dumps({"supplier": sid, "days": stalo, "by": kto}, ensure_ascii=False)))


def naznachit(con: sqlite3.Connection, sid, dney, kto: str) -> Dict:
    try:
        d = int(str(dney).strip())
    except (TypeError, ValueError):
        raise Otkaz("Срок — целое число дней", "Muddat — butun kunlar soni")
    if not MIN_DNEY <= d <= MAX_DNEY:
        raise Otkaz("Срок от {} до {} дней".format(MIN_DNEY, MAX_DNEY),
                    "Muddat {} dan {} kungacha".format(MIN_DNEY, MAX_DNEY))
    r = _postavshik(con, sid)
    con.execute("UPDATE suppliers SET default_lead_days = ? WHERE id = ?", (d, r["id"]))
    _zhurnal(con, kto, r["id"], r["days"], d)
    con.commit()
    return {"id": r["id"], "supplier": r["name"], "days": d}


def snyat(con: sqlite3.Connection, sid, kto: str) -> Dict:
    r = _postavshik(con, sid)
    con.execute("UPDATE suppliers SET default_lead_days = NULL WHERE id = ?", (r["id"],))
    _zhurnal(con, kto, r["id"], r["days"], None)
    con.commit()
    return {"id": r["id"], "supplier": r["name"], "days": None}
