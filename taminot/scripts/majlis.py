#!/opt/citypharm-taminot/.venv/bin/python
# Шебанг и бит исполнения стоят затем, чтобы агент звал этот файл
# напрямую, а не через интерпретатор. Разрешение «запускать python
# с любыми аргументами» разрешает запустить что угодно и делает
# остальной список deny декоративным.
"""Провести мажлис: посчитать, напечатать и отправить в группу.

Importers: никто. Запускается по расписанию и руками:

    .venv/bin/python scripts/majlis.py              # показать, не отправляя
    .venv/bin/python scripts/majlis.py --send       # отправить в группу

Без --send ничего наружу не уходит. Это не осторожность ради
осторожности: мажлис читают люди, и отправить его дважды хуже, чем
не отправить совсем.
"""
from __future__ import annotations

import argparse
import datetime
import json
import random
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import load_env                                           # noqa: E402
from src.taminot.agents import BOSHLIQ
from src.taminot.agents import majlis as M                # noqa: E402
from src.taminot.agents import tg                         # noqa: E402
from src.taminot.web.state import settings                # noqa: E402

BUTTON = {"inline_keyboard": [[
    {"text": "📄 Тасдиқлаш — оформить заявку",
     "callback_data": "make_doc"}]]}


def _metka(day) -> str:
    """Файл-отметка «сегодня мажлис уже ушёл».

    Расписание launchd повторяет пропущенный запуск, когда ноутбук
    просыпается, а главного агента могут попросить провести мажлис
    руками в тот же день. Без отметки группа получила бы его дважды —
    это хуже, чем не получить совсем.
    """
    return os.path.join(ROOT, ".telegram-state",
                        "majlis-sent-{}".format(day.isoformat()))


def run(db: str, client: str, send: bool, silent: bool = False,
        force: bool = False) -> dict:
    cfg = settings(client)
    mj = M.build(db, cfg)

    if not send:
        print("═" * 64)
        print("МАЖЛИС {}  ({} реплик)".format(M.date_ru(mj.date), len(mj.turns)))
        print("═" * 64)
        for t in mj.turns:
            print()
            print(t.agent.signature())
            print(t.text)
        print()
        print("═" * 64)
        print("кнопка нужна:", "да" if mj.needs_button else "нет")
        return {"sent": 0, "turns": len(mj.turns)}

    metka = _metka(mj.date)
    if os.path.exists(metka) and not force:
        print("мажлис за {} уже отправлен — второй раз не шлю "
              "(--force, если правда нужно)".format(mj.date))
        return {"sent": 0, "turns": len(mj.turns), "skipped": True}

    chat = (cfg.get("majlis") or {}).get("chat_id")
    if not chat:
        raise SystemExit("Нет majlis.chat_id в config/clients/{}.yaml".format(client))

    head = ("<b>👔 Boshliq</b>\nМажлис, {}. Начинаем."
            .format(M.date_ru(mj.date)))
    # Шапку открывает начальник смены: это он собирает мажлис.
    tg.send(chat, head, silent=silent, _token=tg.token_for(BOSHLIQ))
    sent = 1
    for t in mj.turns[:-1]:
        # Пауза, чтобы Telegram не склеил реплики в одну простыню и
        # чтобы в группе это читалось как разговор, а не как выгрузка.
        time.sleep(random.uniform(5, 9))
        tg.say(chat, t.agent, t.text, silent=True)
        sent += 1

    last = mj.turns[-1]
    time.sleep(random.uniform(5, 9))
    # Своего бота подписывать не надо — его имя уже стоит над репликой.
    body = tg._esc(last.text)
    if tg.bot_of(last.agent) is None:
        body = "<b>{}</b>\n{}".format(last.agent.signature(), body)
    if mj.needs_button:
        tg.send(chat, body, _token=tg.token_for(last.agent),
                reply_markup=json.dumps(BUTTON))
    else:
        tg.send(chat, body, _token=tg.token_for(last.agent))
    sent += 1
    os.makedirs(os.path.dirname(metka), exist_ok=True)
    with open(metka, "w") as fh:
        fh.write(time.strftime("%H:%M"))
    # Черновики, о которых диспетчер сейчас напомнил: до перемены или до
    # понедельника о них молчим (jobs/zakazy.py, 24.11). Сбой отметки
    # мажлис не валит — худшее, напомнят завтра ещё раз.
    try:
        from src.taminot.jobs import zakazy
        zakazy.eslatma_otmetit(db, mj.eslatma, mj.date)
    except Exception as e:  # noqa: BLE001
        print("отметку напоминания о черновиках не поставил:", e)
    return {"sent": sent, "turns": len(mj.turns),
            "order_total": str(mj.order_total)}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=os.path.join(ROOT, "data", "taminot.db"))
    ap.add_argument("--client", default=os.environ.get("CLIENT", "citypharm"))
    ap.add_argument("--send", action="store_true",
                    help="отправить в группу (без флага только печатает)")
    ap.add_argument("--silent", action="store_true")
    ap.add_argument("--force", action="store_true",
                    help="отправить, даже если сегодня мажлис уже был")
    a = ap.parse_args()
    load_env.load()
    r = run(a.db, a.client, a.send, a.silent, a.force)
    if a.send:
        print("отправлено реплик:", r["sent"])
