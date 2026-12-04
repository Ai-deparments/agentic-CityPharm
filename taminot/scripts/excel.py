#!/usr/bin/env python3
"""Ro'yxatni Excel faylga chiqarish — guruhga fayl qilib berish uchun.
Importers: никто. Агент зовёт через scripts/ask.sh excel ..., человек — напрямую.
    excel.py dead  [--days 60]     мёртвый сток целиком (не только верхние 10)
    excel.py order                  что кончается и сколько заказать
    excel.py abc   [--days 30]      ABC: кто приносит деньги
    excel.py sql "SELECT ..." --nom ИМЯ   любой свой разрез (только чтение)
    общие: --lang uz|ru (заголовки), --db ПУТЬ
Файл ложится в data/documents/ и печатается его путь. Отправить в группу:
    scripts/say.py boshliq --document data/documents/<файл>.xlsx "подпись"
27.10 человек попросил «shu royxatni toliq exel formatda» — главный ответил,
что такой кнопки нет, и выложил 72 строки текстом. Теперь файл — одна команда.
Цифры берутся из тех же отчётов, что и текст агента: в файле ничего не
пересчитывается и не набирается руками.
"""
from __future__ import annotations

import argparse
import os
import re
import sqlite3
import sys
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
BUMAGI = os.path.join(ROOT, "data", "documents")


def zapisat(nom: str, sarlavha: str, kolonki, stroki, lang: str = "ru") -> str:
    """Таблица в xlsx. Вид — src/taminot/render/jadval.py: шапка, сетка, «Jami»."""
    from openpyxl import Workbook
    from src.taminot.render import jadval
    os.makedirs(BUMAGI, exist_ok=True)
    nom = re.sub(r"[^0-9A-Za-z_-]+", "-", nom).strip("-") or "royxat"
    put = os.path.join(BUMAGI, "{}-{}.xlsx".format(nom, datetime.now().strftime("%Y%m%d-%H%M")))
    wb = Workbook()
    ws = wb.active
    ws.title = nom[:31]
    # «Имя — 02.11.2026 09:24 (50 qator)»: имя крупно, когда и сколько — строкой ниже.
    glavnoe, _, ostalnoe = sarlavha.partition(" — ")
    jadval.oformit(ws, kolonki, [[r.get(k) for k in kolonki] for r in stroki],
                   # имя из --nom (латиница через дефис) — словами; своё название — как есть
                   sarlavha=(glavnoe.replace("-", " ") if glavnoe == nom else glavnoe).strip()
                   or sarlavha,
                   podpis=ostalnoe, lang=lang)
    wb.save(put)
    return put


def _iz_otcheta(rep, nom, lang):
    stroki = [dict(r) for r in rep.rows]
    if not stroki:
        raise SystemExit("Ro'yxat bo'sh — faylga chiqaradigan narsa yo'q.\n" + rep.text[:300])
    kolonki = list(stroki[0].keys())
    for r in stroki:
        for k in r:
            if k not in kolonki:
                kolonki.append(k)
    sarlavha = "{} — {} ({} qator)".format(rep.title, datetime.now().strftime("%d.%m.%Y %H:%M"), len(stroki))
    return zapisat(nom, sarlavha, kolonki, stroki, lang)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Ro'yxat → Excel (data/documents/)")
    ap.add_argument("chto", choices=("dead", "order", "abc", "sql"))
    ap.add_argument("zapros", nargs="?", default="", help="для sql: SELECT ...")
    ap.add_argument("--nom", default="", help="имя файла (латиница)")
    ap.add_argument("--days", type=int, default=0)
    ap.add_argument("--lang", default="uz", choices=("uz", "ru"))
    ap.add_argument("--db", default=os.environ.get("TAMINOT_DB") or os.path.join(ROOT, "data", "taminot.db"))
    a = ap.parse_args(argv)
    from src.taminot.jobs import analyze
    if a.chto == "dead":
        put = _iz_otcheta(analyze.dead_stock(a.db, days=a.days or 60, top=10 ** 6, lang=a.lang),
                          a.nom or "harakatsiz-tovar", a.lang)
    elif a.chto == "abc":
        put = _iz_otcheta(analyze.abc_report(a.db, days=a.days or 30, top=10 ** 6, lang=a.lang),
                          a.nom or "abc", a.lang)
    elif a.chto == "order":
        from src.taminot.core.order import terms
        from src.taminot.web.state import settings
        put = _iz_otcheta(analyze.morning_order(a.db, *terms(settings(os.environ.get("CLIENT") or "citypharm")),
                                                limit=10 ** 6, lang=a.lang), a.nom or "buyurtma", a.lang)
    else:
        q = (a.zapros or "").strip()
        if not re.match(r"(?is)^\s*(select|with)\b", q) or ";" in q.rstrip(";"):
            raise SystemExit("sql: faqat bitta SELECT (yoki WITH ... SELECT).")
        c = sqlite3.connect("file:{}?mode=ro".format(a.db), uri=True)
        try:
            cur = c.execute(q)
            kolonki = [d[0] for d in cur.description]
            stroki = [dict(zip(kolonki, r)) for r in cur.fetchall()]
        finally:
            c.close()
        if not stroki:
            raise SystemExit("So'rov bo'sh natija berdi — fayl qilinmadi.")
        put = zapisat(a.nom or "royxat", "{} — {} ({} qator)".format(
            a.nom or "Ro'yxat", datetime.now().strftime("%d.%m.%Y %H:%M"), len(stroki)),
            kolonki, stroki, a.lang)
    print(os.path.relpath(put, ROOT))
    print("Guruhga yuborish: scripts/say.py boshliq --document {} \"izoh\"".format(os.path.relpath(put, ROOT)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
