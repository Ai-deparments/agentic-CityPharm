#!/opt/citypharm-taminot/.venv/bin/python
"""Кто подтверждает заказы: список людей с ролью и пределом суммы.

Importers: никто. Только для человека: в scripts/ask.sh этой команды нет
нарочно — агент, который сам себе раздаёт право подтверждать, делает
закон 5 декоративным.

    lyudi.py list
    lyudi.py set TG_ID "Имя" ROLE [--limit СУММА] [--prices]
        ROLE: director — любая сумма; supply — до --limit (или до big_order_uzs);
              storekeeper — до storekeeper_limit_uzs; accountant — не подтверждает
    lyudi.py off TG_ID               больше не подтверждает

Telegram id человека: пусть нажмёт кнопку под заявкой — отказ попадёт в
audit_log с его id (action = approve_denied).
"""
from __future__ import annotations

import argparse
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from src.taminot.core.money import fmt_auto          # noqa: E402
from src.taminot.db import orders as O               # noqa: E402

ROLES = ("director", "supply", "storekeeper", "accountant")

if __name__ == "__main__":
    ap = argparse.ArgumentParser(prog="lyudi")
    ap.add_argument("--db", default=os.path.join(ROOT, "data", "taminot.db"))
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list")
    s = sub.add_parser("set")
    s.add_argument("tg_id", type=int); s.add_argument("name"); s.add_argument("role", choices=ROLES)
    s.add_argument("--limit", type=float, default=0); s.add_argument("--prices", action="store_true")
    o = sub.add_parser("off"); o.add_argument("tg_id", type=int)
    a = ap.parse_args()
    con = O.connect(a.db)
    try:
        if a.cmd == "set":
            O.set_user(con, a.tg_id, a.name, a.role, a.limit, a.prices)
            print("Готово: {} — {}.".format(a.name, a.role))
        elif a.cmd == "off":
            con.execute("UPDATE users SET is_active=0 WHERE telegram_id=?", (a.tg_id,))
            O.audit(con, "user_off", after={"telegram_id": a.tg_id})
            con.commit()
            print("Готово: больше не подтверждает.")
        else:
            rows = con.execute("SELECT * FROM users ORDER BY is_active DESC, role").fetchall()
            if not rows:
                print("Пока никого — подтверждать заказы некому.")
            for r in rows:
                print("{} {} — {}{}{}".format(
                    r["telegram_id"], r["name"], r["role"],
                    ", до {}".format(fmt_auto(r["approve_limit_uzs"])) if r["approve_limit_uzs"] else "",
                    "" if r["is_active"] else " (выключен)"))
    finally:
        con.close()
