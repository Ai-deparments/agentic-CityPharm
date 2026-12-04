#!/opt/citypharm-taminot/.venv/bin/python
"""Держать «печатает…» у бота агента, пока он готовит ответ.

Importers: никто. Запускает src/taminot/agents/tg.py (nachat_pechatat)
отдельным процессом:

    scripts/pechataet.py <ключ агента> <chat_id>

Статус Telegram гаснет через пять секунд, поэтому его надо слать
заново. Живёт, пока есть свежая отметка .telegram-state/pechataet-<ключ>:
агент ответил — tg.say() её стёр — процесс выходит. Ответа нет три
минуты — тоже выходит: вечное «печатает» под молчащим агентом хуже,
чем его отсутствие.
"""
from __future__ import annotations

import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import load_env                                      # noqa: E402
from src.taminot.agents import tg                    # noqa: E402

SROK = 180          # секунд без продления — и хватит
SHAG = 4            # статус живёт 5 с, обновляем с запасом


def main(key: str, chat_id: str) -> None:
    load_env.load()
    rec = tg.bot_of(key)
    token = rec["token"] if rec else None
    put = tg._metka_pechati(key)
    while os.path.exists(put) and time.time() - os.path.getmtime(put) < SROK:
        try:
            tg.call("sendChatAction", _token=token, chat_id=chat_id,
                    action="typing")
        except Exception:
            pass                 # сеть моргнула — попробуем на следующем шаге
        time.sleep(SHAG)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
