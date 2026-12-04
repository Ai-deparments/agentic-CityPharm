"""Сказать ответственному: что-то сломалось, постучался чужой, нужен человек.

Importers: scripts/ask.sh (masul). Агент зовёт так:

    scripts/ask.sh masul boshliq "qorovul не отвечает третий раз"

Писать в сессию ответственного по имени нельзя: имена интерактивных
сессий Claude Code выдаются сами и меняются при перезапуске, жалоба
теряется.

Поэтому два шага, и первый не зависит ни от каких сессий:

  1. запись в .telegram-state/masul.jsonl — не теряется никогда;
  2. личка от бота главного всем owners из конфига клиента. Бот может
     написать только тому, кто сам нажал у него Start, — не вышло,
     скрипт так и говорит, и агент ищет сессию ответственного через
     ListAgents.

Адресаты — только owners из config/clients/<клиент>.yaml. Аргументом
адрес не передаётся нарочно: иначе это стало бы «написать кому угодно».
"""
from __future__ import annotations

import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import access                                          # noqa: E402
import load_env                                        # noqa: E402
from src.taminot.agents import BOSHLIQ, BY_KEY, tg     # noqa: E402
from src.taminot.web.state import settings             # noqa: E402

ZHURNAL = os.path.join(ROOT, ".telegram-state", "masul.jsonl")


def skazat(kto: str, text: str, client: str = "citypharm") -> dict:
    agent = BOSHLIQ if kto == "boshliq" else BY_KEY.get(kto)
    imya = agent.signature() if agent is not None else kto
    os.makedirs(os.path.dirname(ZHURNAL), exist_ok=True)
    with open(ZHURNAL, "a", encoding="utf-8") as fh:
        fh.write(json.dumps({"at": time.strftime("%Y-%m-%d %H:%M:%S"), "kto": kto,
                             "text": text}, ensure_ascii=False) + "\n")
    doshlo, oshibki = [], []
    for uid in access.owners(settings(client).get("majlis") or {}):
        # Сначала бот главного, потом боты специалистов: Start ответственный
        # мог нажать у любого. С 11.11 по 02.12 все 20 писем главного легли
        # только в журнал — «chat not found» у бота главного (разбор 02.12).
        last = ""
        for tok in _tokeny():
            try:
                tg.send(uid, "<b>{}</b>\n{}".format(tg._esc(imya), tg._esc(text)), _token=tok)
                doshlo.append(uid)
                break
            except Exception as e:
                last = str(e)[:120]
        else:
            oshibki.append("{}: {}".format(uid, last or "нет ни одного бота"))
    return {"doshlo": doshlo, "oshibki": oshibki}


def _tokeny() -> list:
    out = []
    for a in [BOSHLIQ] + list(BY_KEY.values()):
        try:
            t = tg.token_for(a)
        except Exception:
            continue
        if t and t not in out:
            out.append(t)
    return out


if __name__ == "__main__":
    if len(sys.argv) < 3 or not " ".join(sys.argv[2:]).strip():
        raise SystemExit('Как: ask.sh masul <твой ключ> "что случилось"')
    load_env.load()
    r = skazat(sys.argv[1], " ".join(sys.argv[2:]).strip(),
               os.environ.get("CLIENT", "citypharm"))
    print("записал в журнал .telegram-state/masul.jsonl")
    if r["doshlo"]:
        print("ушло ответственному в личку от бота главного")
    else:
        print("НЕ ДОШЛО в личку ({}): ни один бот отдела не может ему написать — "
              "он не нажимал у них Start. Лежит только в журнале, его могут не "
              "прочитать сегодня.\n"
              "В группе НЕ пиши «передал ответственному» и не обещай, что «откроют» "
              "или «добавят»: это неправда. Скажи, что сделать сейчас нельзя и почему, "
              "и дай то, что можно посчитать уже сейчас (ask.sh help).\n"
              "Можно ещё: ListAgents → интерактивная сессия ответственного → SendMessage."
              .format("; ".join(r["oshibki"]) or "owners пуст"))
