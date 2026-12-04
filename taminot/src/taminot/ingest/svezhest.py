"""Насколько свежи данные в базе — словами для страницы, агента и отчётов.

Importers:
  web/server.py   — /api/state: перед сбором состояния (dlya_stranicy);
  web/state.py    — метка «данные на ЧЧ:ММ» в шапке (sostoyanie);
  jobs/analyze.py — та же метка в «можно ли доверять данным»;
  scripts/ask.sh  — первой строкой перед каждым расчётом агента.

Источник данных у City Pharm ещё не выбран (Billz, 1C или другое — спросить
клиента). Пока база заполнена демо-выгрузкой (ingest/demo.py), рядом с ней
лежит файл <db>.demo, и метка говорит это прямо: «демо-данные, учёт не
подключён». Чисел не придумываем (закон 9): метка не обещает больше, чем
записано в ingest_log.

Когда появится настоящий адаптер (`ingest/<учёт>.py`), он пишет строку в
ingest_log после каждой выгрузки, а «живое» чтение в момент запроса, если
оно нужно, подключается в dlya_stranicy — сейчас это пустой шаг.
"""
from __future__ import annotations

import argparse
import os
import sqlite3
import sys
import time
from datetime import date, datetime
from typing import Dict, Optional

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))


def demo(db_path: str) -> bool:
    """База собрана демо-выгрузкой (рядом лежит <db>.demo)."""
    return bool(db_path) and os.path.exists(db_path + ".demo")


def dlya_stranicy(db_path: str, wait: float = 0) -> None:  # noqa: ARG001
    """Освежить данные перед /api/state. Пока источника нет — ничего не делает."""
    return None


def _posl_vygruzka(con) -> Optional[datetime]:
    try:
        r = con.execute("SELECT received_at FROM ingest_log WHERE status = 'ok' "
                        "ORDER BY id DESC LIMIT 1").fetchone()
    except sqlite3.OperationalError:
        return None
    if not r or not r[0]:
        return None
    try:
        return datetime.fromisoformat(str(r[0]))
    except ValueError:
        return None


def freshness(db_path: str) -> Dict:
    """Насколько свежи данные и сколько дней истории накоплено.

    ТЗ требует бить тревогу, если данные перестали приходить: без этого
    можно неделю считать по старым остаткам и не заметить. Не зависит от
    того, какой учёт заполняет таблицы.
    """
    con = sqlite3.connect(db_path)
    try:
        cur = con.cursor()
        last_stock = cur.execute("SELECT MAX(snapshot_date) FROM stock_snapshots").fetchone()[0]
        last_sale = cur.execute("SELECT MAX(sale_date) FROM sales").fetchone()[0]
        days_of_stock = cur.execute("SELECT COUNT(DISTINCT snapshot_date) FROM stock_snapshots").fetchone()[0]
        last_run = cur.execute("SELECT received_at, status FROM ingest_log ORDER BY id DESC LIMIT 1").fetchone()
    finally:
        con.close()
    stale_days = None
    if last_stock:
        stale_days = (date.today() - datetime.strptime(last_stock, "%Y-%m-%d").date()).days
    return {
        "последний снимок остатков": last_stock,
        "дней истории остатков": days_of_stock,
        "последняя продажа": last_sale,
        "снимку дней": stale_days,
        "последняя загрузка": last_run[0] if last_run else None,
        "статус последней загрузки": last_run[1] if last_run else None,
        "тревога": bool(stale_days is not None and stale_days > 1),
    }


def sostoyanie(db_path: str, lang: str = "ru") -> Dict:
    """Метка свежести: поля для страницы и готовый текст на языке страницы."""
    uz = lang == "uz"
    out = {"enabled": False, "ok": True, "live": False, "at": None, "hm": "",
           "age_min": None, "busy": False, "text": "", "error": "", "demo": False}
    if not db_path or not os.path.exists(db_path):
        return out
    con = sqlite3.connect(db_path, timeout=30)
    try:
        vygr = _posl_vygruzka(con)
    finally:
        con.close()
    if vygr:
        out["at"] = vygr.timestamp()
        today = date.today()
        out["hm"] = vygr.strftime("%H:%M") if vygr.date() == today else vygr.strftime("%d.%m.%Y %H:%M")
        out["age_min"] = int((time.time() - out["at"]) // 60)
    if demo(db_path):
        out["demo"] = True
        out["text"] = ("Demo maʼlumot — hisob tizimi hali ulanmagan" if uz
                       else "Демо-данные — учётная система ещё не подключена")
        return out
    out["enabled"] = True
    if out["hm"]:
        out["live"] = True
        out["text"] = ("Maʼlumot {} holatiga".format(out["hm"]) if uz
                       else "Данные на {}".format(out["hm"]))
    else:
        out["ok"] = False
        out["text"] = ("Yuklama hali boʻlmagan — raqam koʻrsatmayman" if uz
                       else "Выгрузки ещё не было — чисел не показываю")
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Напечатать, на какое время данные в базе")
    ap.add_argument("--db", default=os.environ.get("TAMINOT_DB") or os.path.join(ROOT, "data", "taminot.db"))
    ap.add_argument("--lang", default="ru")
    ap.add_argument("--tiho", action="store_true", help="не печатать, если всё в порядке")
    a = ap.parse_args(argv)
    st = sostoyanie(os.path.abspath(a.db), a.lang)
    if st["text"] and not (a.tiho and st["live"] and st["ok"]):
        print(("[{}]" if st["ok"] and st["live"] else "[⚠ {}]").format(st["text"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
