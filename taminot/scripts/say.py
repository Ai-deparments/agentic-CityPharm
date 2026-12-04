#!/opt/citypharm-taminot/.venv/bin/python
# Шебанг и бит исполнения стоят затем, чтобы агент звал этот файл
# напрямую, а не через интерпретатор. Разрешение «запускать python
# с любыми аргументами» разрешает запустить что угодно и делает
# остальной список deny декоративным.
"""Одна реплика одного агента в группу.

Importers: никто. Этим пользуются агентские сессии:

    .venv/bin/python scripts/say.py taminotchi "текст реплики"
    .venv/bin/python scripts/say.py boshliq --file /path/text.txt
    .venv/bin/python scripts/say.py boshliq --document data/documents/TA-...pdf \
        "Заявка на подпись"

Отдельная команда, а не вызов API из сессии: так в одном месте и
подпись агента, и единственный разрешённый адресат — своя группа.

Почему отправка файла ограничена одной папкой. Агентам разрешён
`say.py` с любыми аргументами (agents/settings.json), и без границы
«отправь файл» означало бы «отправь в Telegram что угодно с диска» —
файл с токенами ботов, базу с закупочными ценами клиента. Поэтому
отправляются только готовые бумаги из data/documents/ и только тех
расширений, которые этот отдел делает сам.
"""
from __future__ import annotations

import argparse
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import document as doc_mod                             # noqa: E402
import load_env                                        # noqa: E402
from src.taminot.agents import BOSHLIQ, BY_KEY  # noqa: E402
from src.taminot.agents import tg                      # noqa: E402
from src.taminot.web.state import settings             # noqa: E402


BUMAGI = os.path.join(ROOT, "data", "documents")
VIDY = (".pdf", ".xlsx", ".html")


def proverit_bumagu(put: str) -> str:
    """Вернуть путь к бумаге или объяснить, почему её нельзя отправить."""
    polny = os.path.realpath(put if os.path.isabs(put)
                             else os.path.join(ROOT, put))
    papka = os.path.realpath(BUMAGI)
    if os.path.commonpath([polny, papka]) != papka:
        raise SystemExit(
            "Отправлять можно только бумаги из data/documents/.\n"
            "Этот файл лежит в другом месте: {}\n"
            "Собрать заявку: scripts/ask.sh document".format(put))
    if not polny.lower().endswith(VIDY):
        raise SystemExit("Можно отправлять только {}, а это {}"
                         .format(", ".join(VIDY), os.path.basename(polny)))
    if not os.path.isfile(polny):
        raise SystemExit("Файла нет: {}\n"
                         "Сначала собери заявку: scripts/ask.sh document"
                         .format(put))
    return polny


def knopka(bumaga: str) -> str:
    """Кнопка «Утвердить» под внутренней заявкой, собранной в чате.

    Без неё 24.10 утвердить такую заявку было нечем: главный писал
    «утвердите кнопкой», а кнопки не было. Нажатие ловит
    scripts/button_worker.py и записывает заказ по составу бумаги
    (data/documents/<номер>.json) с проверкой прав нажавшего. Под
    бланком поставщику (ZP-) кнопки нет: это копия для пересылки.
    """
    nomer = os.path.splitext(os.path.basename(bumaga))[0]
    sostav = doc_mod.load_items(nomer, os.path.dirname(bumaga))
    if not sostav or sostav.get("for_supplier") or not sostav.get("items"):
        return ""
    return json.dumps({"inline_keyboard": [[
        {"text": "✅ Утвердить заявку {}".format(nomer),
         "callback_data": "zayavka:" + nomer}]]})


def chat_id(client: str = "citypharm"):
    cid = (settings(client).get("majlis") or {}).get("chat_id")
    if not cid:
        raise SystemExit("В config/clients/{}.yaml нет majlis.chat_id — "
                         "группа не привязана.".format(client))
    return cid


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("agent", help="ключ агента: " +
                    ", ".join(list(BY_KEY) + ["boshliq"]))
    ap.add_argument("text", nargs="*", default=[])
    ap.add_argument("--file", default="", help="взять текст из файла")
    ap.add_argument("--document", default="",
                    help="отправить бумагу из data/documents/ "
                         "(текст станет подписью под файлом)")
    ap.add_argument("--client", default=os.environ.get("CLIENT", "citypharm"))
    ap.add_argument("--silent", action="store_true", help="без звука")
    ap.add_argument("--sticker", default="",
                    help="стикер после реплики: " + ", ".join(tg.NASTROENIE))
    ap.add_argument("--eshe", action="store_true",
                    help="это расписка, ответ впереди — «печатает…» не гасить")
    a = ap.parse_intermixed_args()  # подпись после --document (разбор 02.12: 4 отказа argparse)

    load_env.load()
    # Главный агент живёт вне ROSTER: в реестре специалисты, а он над
    # ними. Говорит в группу больше всех, поэтому зовётся отдельно.
    osobye = {"boshliq": BOSHLIQ}
    agent = osobye.get(a.agent) or BY_KEY.get(a.agent)
    if agent is None:
        raise SystemExit("Нет такого агента: " + a.agent)

    text = (open(a.file, encoding="utf-8").read() if a.file
            else " ".join(a.text))

    # Клиенту людей нашей команды не называем: 24.10 главный написал в
    # группе «утвердить заявку можно через <имя>». Правило есть и в
    # персоне, но персону можно забыть, а мимо этой проверки реплика
    # не уйдёт.
    if tg.ichki_ism(text):
        raise SystemExit(
            "Не отправил: в реплике имя человека нашей команды. Клиенту "
            "людей не называем, для него есть только отдел. Перепиши без "
            "имени, например: «передал ответственному, ответ будет здесь».")

    if a.document:
        # Подпись у Telegram ограничена 1024 знаками, и обрезает он молча.
        # Длинный разбор уходит отдельной репликой следом, а под файлом
        # остаётся первая строка — чтобы человек видел, что ему прислали.
        bumaga = proverit_bumagu(a.document)
        podpis = text.strip()
        hvost = ""
        if len(podpis) > 1000:
            hvost = podpis
            podpis = podpis.split("\n")[0][:1000]
        r = tg.say_document(chat_id(a.client), agent, bumaga, podpis,
                            reply_markup=knopka(bumaga))
        print("бумага отправлена:", os.path.basename(bumaga),
              "message_id", r["message_id"])
        if hvost:
            r2 = tg.say(chat_id(a.client), agent, hvost, silent=True)
            print("разбор отправлен следом, message_id", r2["message_id"])
    elif text.strip():
        r = tg.say(chat_id(a.client), agent, text, silent=a.silent)
        print("отправлено, message_id", r["message_id"])
    elif not a.sticker:
        raise SystemExit("Пустая реплика — отправлять нечего.")

    # Стикер — после текста, а не вместо: сначала смысл, потом эмоция.
    if a.sticker:
        tg.stiker(chat_id(a.client), agent, a.sticker)
        print("стикер:", a.sticker)
    # Расписка «принял, считаю» погасила «печатает…» — включаем снова,
    # чтобы человек видел, что работа идёт, до самого ответа.
    if a.eshe:
        tg.nachat_pechatat(chat_id(a.client), agent.key)
