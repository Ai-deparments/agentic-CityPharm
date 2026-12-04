"""Слушает кнопку «Тасдиқлаш» и отдаёт готовую заявку в группу.

Importers: никто. Это отдельный долгоживущий процесс:

    ./start_agents.sh            поднимает его вместе с агентами
    .venv/bin/python scripts/button_worker.py --once   один круг, для проверки

Почему отдельный процесс, а не агентская сессия. Нажатие кнопки надо
поймать за секунды и ответить файлом — это механика, а не разговор.
Держать ради неё языковую модель незачем, и она не должна быть
единственной точкой отказа: кнопка работает, даже когда все сессии
погашены.

Что делает по нажатию: зовёт scripts/document.py, кладёт в группу
PDF и Excel. Наружу — ничего (закон 3), в учёте — ничего (закон 2).

С 22.10 нажатие ещё и записывает заказ (db/orders.py) — иначе агент не
знает, что товар уже заказан, и назавтра предлагает его снова. Кто
нажал — берётся из самого Telegram (from.id), не из текста:

  * у нажавшего есть право на эту сумму (users: роль и лимит, тест 15
    ТЗ) — заказ сразу подтверждён и считается «в пути»;
  * права нет или его нет в списке — заказ ждёт, а в группу уходит
    кнопка «Утвердить» для того, у кого право есть;
  * второе нажатие на тот же заказ — отказ (тест 16 ТЗ).

Кнопки: make_doc — переспросить «точно?» (с 29.10, только в день
мажлиса); make_doc:da:<from.id> — оформить заявку, засчитывается тому
же человеку; make_doc:net — вернуть кнопку; ok:N — утвердить заказ N;
no:N — отклонить заказ N; zayavka:TA-… — утвердить заявку, которую
главный собрал в чате (scripts/say.py --document вешает её под PDF).
У make_doc и zayavka путь после записи один и тот же — _itog.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import traceback

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import document as doc_mod                              # noqa: E402
import load_env                                         # noqa: E402
from src.taminot.agents import BOSHLIQ, tg                        # noqa: E402
from src.taminot.core.money import fmt_auto              # noqa: E402
from src.taminot.db import orders as O                   # noqa: E402
from src.taminot.web.state import settings               # noqa: E402

# Заявку оформляет главный агент: Документоведа с 20.10 в отделе нет.
HUJJAT = BOSHLIQ
OFFSET_FILE = os.path.join(ROOT, ".telegram-state", "button-offset")


# Какой бот слушает нажатия: тот, от чьего имени ушла кнопка.
BTN_TOKEN = tg.token_for(BOSHLIQ)


def _offset() -> int:
    try:
        return int(open(OFFSET_FILE).read().strip())
    except Exception:
        return 0


def _save_offset(v: int) -> None:
    os.makedirs(os.path.dirname(OFFSET_FILE), exist_ok=True)
    with open(OFFSET_FILE, "w") as fh:
        fh.write(str(v))


def _buttons(oid: int, rev: int = 0) -> list:
    """Ряд кнопок под одним заказом: в итоге их столько, сколько черновиков.
    Формат один — db/orders.knopki (с версией черновика): его же ставит
    повторная карточка (ask.sh zakaz karta N), все кнопки ловит decide."""
    return O.knopki(oid, rev)


def record(db: str, client: str, items: list, tg_id, who: str, doc_no: str,
           day: str = None) -> list:
    """Записать заявку как заказы (по поставщику на заказ) и сразу
    подтвердить, если у нажавшего есть право. Возвращает, что вышло.

    Сначала записываются ВСЕ заказы заявки, потом подтверждаются: право
    проверяется на сумму всей бумаги (O.approve), и пока часть заказов
    не записана, первая часть прошла бы по своей маленькой сумме.
    """
    cfg = settings(client)
    fallback = ((cfg.get("document") or {}).get("default_supplier") or {}).get("name") or "—"
    con = O.connect(db)
    try:
        last = O.last_supplier_by_item(con)
        groups: dict = {}
        for r in items:
            groups.setdefault(last.get(r["id"]) or fallback, []).append(r)
        drafts = []
        for sup, rows in groups.items():
            d = O.create_draft(con, rows, sup, tg_id, who, day=day,
                               note=O.ZAYAVKA_NOTE.format(doc_no))
            if d["id"]:
                drafts.append((sup, d))
        out = []
        for sup, d in drafts:
            # rev=0: бумага — это черновик, каким его записали. Его поправили
            # после бумаги (zakaz miqdor) — по бумаге не утверждаем (24.11).
            a = O.approve(con, d["id"], tg_id, cfg, rev=0) if d["status"] == "draft" else \
                {"ok": False, "reason": "заказ №{} уже {}".format(d["id"], O.L.NAMES_RU[d["status"]])}
            now = con.execute("SELECT rev, total_uzs FROM orders WHERE id=?", (d["id"],)).fetchone()
            rev = int(now["rev"] or 0) if now else 0
            # Поправленный черновик: кнопку под бумагой не даём (на бумаге —
            # старые строки), а шлём его карточку со строками и своей кнопкой.
            k = O.karta(con, d["id"]) if rev and not a["ok"] else None
            out.append({"id": d["id"], "supplier": sup,
                        "total": O.money(now["total_uzs"]) if now else d["total"], "new": d["new"],
                        "status": d["status"], "rev": rev, "karta": k if k and k["ok"] else None,
                        "approved": a["ok"], "reason": a["reason"]})
        return out
    finally:
        con.close()


def decide(cb: dict, db: str, client: str) -> None:
    """Нажали «Утвердить» или «Отклонить» под заказом."""
    chat = cb["message"]["chat"]["id"]
    k = O.razobrat_knopku(cb["data"])
    if not k:
        return
    kind, n, rev = k
    who = cb["from"].get("first_name") or cb["from"].get("username") or "человек"
    con = O.connect(db)
    try:
        # rev — версия черновика, которую человек видел под этой кнопкой
        r = (O.approve(con, n, cb["from"]["id"], settings(client), rev=rev) if kind == "ok"
             else O.reject(con, n, cb["from"]["id"], "кнопкой в группе"))
    finally:
        con.close()
    tg.call("answerCallbackQuery", _token=BTN_TOKEN, callback_query_id=cb["id"],
            text=("Готово" if r["ok"] else r["reason"])[:190],
            show_alert=None if r["ok"] else "true")
    if r["ok"]:
        # Сумму — ту, что утвердили на деле: черновик могли поправить после
        # старой карточки (24.11), и группа должна видеть, что ушло в путь.
        na = (" на " + fmt_auto(r["total"])) if kind == "ok" and r.get("total") else ""
        tg.say(chat, HUJJAT, ("{} утвердил заказ №{}{}. Считаю его в пути — завтра "
                              "этот товар повторно не предложу.".format(who, n, na)) if kind == "ok"
               else "{} отклонил заказ №{}.".format(who, n), silent=True)


def zayavka(cb: dict, db: str, client: str) -> None:
    """Нажали «Утвердить заявку» под бумагой из чата.

    Заказ пишется по составу, сохранённому вместе с бумагой, а не по
    новому расчёту: утверждают то, что человек видел в PDF. День берём
    из бумаги — тогда повторное нажатие назавтра найдёт тот же заказ,
    а не заведёт второй.
    """
    chat = cb["message"]["chat"]["id"]
    who = cb["from"].get("first_name") or cb["from"].get("username") or "человек"
    nomer = cb["data"].partition(":")[2]
    sostav = doc_mod.load_items(nomer)
    if not sostav or sostav.get("for_supplier"):
        tg.call("answerCallbackQuery", _token=BTN_TOKEN, callback_query_id=cb["id"],
                text="Не нашёл заявку {} — попросите собрать заново".format(nomer)[:190],
                show_alert="true")
        return
    tg.call("answerCallbackQuery", _token=BTN_TOKEN, callback_query_id=cb["id"],
            text="Записываю заказ…")
    try:
        res = record(db, client, sostav["items"], cb["from"].get("id"), who, nomer,
                     day=sostav.get("day"))
    except Exception:
        tg.say(chat, HUJJAT, "Заказ по заявке {} не записал — завтра агент может "
               "предложить его снова:\n{}".format(nomer, traceback.format_exc()[-400:]))
        return
    _itog(chat, res, who)


def _itog(chat, res: list, who: str) -> None:
    """Что вышло после записи заказа — одинаково для обеих кнопок.

    Одним сообщением. 29.10 заявка разложилась на трёх поставщиков, и в
    группу ушло три «записан, но не подтверждён» подряд — со стороны
    это выглядело как бот, который отвечает невпопад.
    """
    stroki, knopki, prichiny, karty = [], [], [], []
    v_puti = False
    for o in res:
        # Сумма 0 — у строк нет закупочной цены: «на 0 сум» читалось бы
        # как «бесплатно».
        na = ("на " + fmt_auto(o["total"]) if o["total"] and o["total"] > 0
              else "(цены закупки нет, сумма не посчитана)")
        if o["approved"]:
            v_puti = True
            stroki.append("Заказ №{} у {} {} подтвердил {}.".format(
                o["id"], o["supplier"], na, who))
        elif o.get("karta"):
            stroki.append("Заказ №{} у {} поправили после этой бумаги — теперь он {}. Утверждать — "
                          "по его карточке ниже, там новые строки.".format(o["id"], o["supplier"], na))
            karty.append(o["karta"])
        elif o["status"] == "draft":
            stroki.append("Заказ №{} у {} {} записан, но не подтверждён.".format(
                o["id"], o["supplier"], na))
            knopki.append(_buttons(o["id"], o.get("rev", 0)))
            if o["reason"] not in prichiny:
                prichiny.append(o["reason"])
        else:
            stroki.append(o["reason"].capitalize() + ".")
    if not stroki:
        return
    if v_puti:
        stroki.append("Подтверждённые считаю в пути — завтра этот товар повторно не предложу.")
    if knopki:
        stroki.append("Почему не подтверждены: {}. Утвердить может тот, у кого есть "
                      "право на эту сумму.".format("; ".join(prichiny)))
        tg.send(chat, tg._esc("\n".join(stroki)), _token=tg.token_for(HUJJAT),
                reply_markup=json.dumps({"inline_keyboard": knopki}))
    else:
        tg.say(chat, HUJJAT, "\n".join(stroki), silent=True)
    for k in karty:
        tg.send(chat, tg._esc(k["text"]), _token=tg.token_for(HUJJAT), reply_markup=k["markup"])


# Кнопка мажлиса висит в группе весь день. 29.10 одно нажатие с телефона
# (кнопка стоит прямо над полем ввода, человек в это время спрашивал про
# поставщиков) собрало заявку и три заказа — пять сообщений не по теме.
# Поэтому кнопка живёт только в день мажлиса, а первое нажатие ничего не
# оформляет: переспрашивает того же человека.

def _den(ts: float) -> str:
    return time.strftime("%Y-%m-%d", time.localtime(ts))


def _ustarela(cb: dict) -> bool:
    """Кнопка с мажлиса другого дня: цифры с тех пор поменялись."""
    ts = (cb.get("message") or {}).get("date")
    if not ts or _den(ts) == _den(time.time()):
        return False
    tg.call("answerCallbackQuery", _token=BTN_TOKEN, callback_query_id=cb["id"],
            text=("Это кнопка с мажлиса {} — цифры с тех пор поменялись. Попросите "
                  "главного собрать заявку заново.".format(
                      time.strftime("%d.%m", time.localtime(ts))))[:190],
            show_alert="true")
    return True


def _klaviatura(cb: dict, markup: dict) -> None:
    """Переставить кнопки под тем же сообщением мажлиса."""
    m = cb.get("message") or {}
    if not m.get("message_id"):
        return
    try:
        tg.call("editMessageReplyMarkup", _token=BTN_TOKEN, chat_id=m["chat"]["id"],
                message_id=m["message_id"], reply_markup=json.dumps(markup))
    except Exception as e:
        print("кнопку не переставил:", e)


def _ishodnaya() -> dict:
    import majlis
    return majlis.BUTTON


def _sprosit(cb: dict) -> None:
    """Первое нажатие «Тасдиқлаш»: в группу ничего, спрашиваем «точно?»."""
    if _ustarela(cb):
        return
    _klaviatura(cb, {"inline_keyboard": [[
        {"text": "✅ Да, оформить заявку",
         "callback_data": "make_doc:da:{}".format(cb["from"]["id"])},
        {"text": "✖ Нет", "callback_data": "make_doc:net"}]]})
    tg.call("answerCallbackQuery", _token=BTN_TOKEN, callback_query_id=cb["id"],
            text="Точно оформить заявку? Нажмите «Да» под мажлисом.")


def _otmena(cb: dict) -> None:
    _klaviatura(cb, _ishodnaya())
    tg.call("answerCallbackQuery", _token=BTN_TOKEN, callback_query_id=cb["id"],
            text="Не оформляю.")


def _podtverdil(cb: dict) -> bool:
    """«Да» засчитывается только тому, кто нажал «Тасдиқлаш» первым."""
    if str(cb["from"]["id"]) != cb["data"].rpartition(":")[2]:
        tg.call("answerCallbackQuery", _token=BTN_TOKEN, callback_query_id=cb["id"],
                text="Подтверждает тот, кто нажал «Тасдиқлаш».", show_alert="true")
        return False
    if _ustarela(cb):
        return False
    _klaviatura(cb, _ishodnaya())
    return True


def handle(cb: dict, db: str, client: str) -> None:
    data = cb.get("data") or ""
    if data.startswith(("ok:", "no:")):
        return decide(cb, db, client)
    if data.startswith("zayavka:"):
        return zayavka(cb, db, client)
    if data == "make_doc":
        return _sprosit(cb)
    if data == "make_doc:net":
        return _otmena(cb)
    if not _podtverdil(cb):
        return
    chat = cb["message"]["chat"]["id"]
    who = cb["from"].get("first_name") or cb["from"].get("username") or "человек"

    # «Принял, оформляю» в группу больше не пишем: нажавший видит это во
    # всплывашке, остальным хватит самой заявки.
    tg.call("answerCallbackQuery", _token=BTN_TOKEN,
            callback_query_id=cb["id"],
            text="Собираю заявку…")

    try:
        r = doc_mod.make(db, client)
    except Exception:
        tg.say(chat, HUJJAT, "Не смог собрать документ:\n"
               + traceback.format_exc()[-600:])
        return

    if not r["rows"]:
        tg.say(chat, HUJJAT, "Оформлять нечего — заказ пустой.")
        return

    files = r["files"]
    caption = ("Заявка № {} — {} позиций.\n"
               "Подписывают трое: составил, проверил, утвердил.\n"
               "Это бумага, а не заказ: поставщику ничего не ушло."
               .format(r["number"], r["rows"]))
    sent = False
    for kind in ("pdf", "xlsx"):
        path = files.get(kind)
        if path and os.path.exists(path):
            tg.say_document(chat, HUJJAT, path, caption if not sent else "")
            sent = True
    if not sent:
        tg.say(chat, HUJJAT, "Файлы не собрались. HTML лежит тут: "
               + str(files.get("html")))

    try:
        res = record(db, client, r.get("items") or [], cb["from"].get("id"), who, r["number"])
    except Exception:
        tg.say(chat, HUJJAT, "Бумага готова, но заказ не записал — завтра агент может "
               "предложить его снова:\n" + traceback.format_exc()[-400:])
        return
    _itog(chat, res, who)


def loop(db: str, client: str, once: bool = False) -> None:
    offset = _offset()
    print("слушаю кнопку, offset", offset)
    while True:
        try:
            # Кнопку вешает начальник смены — значит и нажатие
            # прилетает ему, а не общему боту отдела.
            ups = tg.call("getUpdates", _token=BTN_TOKEN,
                          offset=offset or None, timeout=25,
                           allowed_updates=json.dumps(["callback_query"]))
        except Exception as e:
            print("getUpdates:", e)
            time.sleep(5)
            if once:
                return
            continue

        for u in ups:
            offset = u["update_id"] + 1
            _save_offset(offset)
            cb = u.get("callback_query")
            data = (cb or {}).get("data") or ""
            if not cb or not (data == "make_doc" or data.startswith(
                    ("make_doc:", "ok:", "no:", "zayavka:"))):
                continue
            print("нажата кнопка от", cb["from"].get("username"))
            try:
                handle(cb, db, client)
            except Exception:
                traceback.print_exc()
        if once:
            return


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=os.path.join(ROOT, "data", "taminot.db"))
    ap.add_argument("--client", default=os.environ.get("CLIENT", "citypharm"))
    ap.add_argument("--once", action="store_true")
    a = ap.parse_args()
    load_env.load()
    loop(a.db, a.client, a.once)
