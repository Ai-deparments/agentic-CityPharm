#!/opt/citypharm-taminot/.venv/bin/python
"""Заказы после «да»: где они, что опаздывает, какой срок, когда платить.

Importers: никто. Агент зовёт через scripts/ask.sh zakaz ..., человек — напрямую.

    zakaz.py list [--all]          открытые заказы (с --all — и закрытые)
    zakaz.py show N                заказ целиком: строки, что пришло, шаги, документы
    zakaz.py step N ШАГ [--date Д] [--doc №] [--eta Д] [--by ИМЯ] [--note ...]
                                   отметить факт: sent | confirmed | shipped | received |
                                   closed | cancelled. Дата — по документу, не по пересылке.
    zakaz.py eta N Д [--doc №] [--by ИМЯ]   поставщик назвал дату прихода
    zakaz.py match                 сверить с приходами Billz (пришло всё — «пришёл» сам)
    zakaz.py late                  что опаздывает и что кончится до прихода
    zakaz.py srok                  срок поставки: по ТЗ, обычный, 4 из 5, худший; по этапам
    zakaz.py tolov [--days 7]      платежи поставщикам: просрочено, на неделю, без даты
    zakaz.py foyda                 польза агента: дни без товара, точность прогноза
    zakaz.py pismo N [--lang en|ru]  текст письма поставщику — НАРУЖУ НЕ УХОДИТ, отдать человеку
    zakaz.py karta N               прислать в группу карточку черновика N с кнопками
                                   «✅ Утвердить / ✖ Отклонить» (спросили «где кнопка?»)
    zakaz.py miqdor N СТРОКА ШТ --kto ID --msg M [--sabab "..."]
                                   поправить количество в строке черновика (номер строки —
                                   как в карточке и в show). ID и M — из строки inbox
                                   «(id …, msg …)» человека, который попросил; в его
                                   сообщении должно быть это число. Заказ НЕ утверждается:
                                   новая карточка уходит в группу, «да» — кнопкой человека,
                                   старые карточки после правки не утверждают.

Подтвердить или отклонить заказ отсюда нельзя: это решение о деньгах,
его принимает человек кнопкой в Telegram (закон 5 и тест 15 ТЗ).
"""
from __future__ import annotations

import argparse
import os
import sys
from datetime import date

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from src.taminot import outbox                                    # noqa: E402
from src.taminot.core import lifecycle as L                      # noqa: E402
from src.taminot.core.money import fmt_auto, qty as q_fmt        # noqa: E402
from src.taminot.db import orders as O                           # noqa: E402
from src.taminot.jobs import posle_sync, zakazy as Z             # noqa: E402
from src.taminot.web.state import settings                       # noqa: E402

RU = L.NAMES_RU


def _line(o) -> str:
    got = sum(float(l["received_qty"]) for l in o["lines"])
    need = sum(float(l["qty"]) for l in o["lines"])
    s = "№{} · {} · {} · {} · {} строк".format(
        o["id"], RU.get(o["status"], o["status"]), o["supplier"], fmt_auto(o["total_uzs"]),
        len(o["lines"]))
    if got:
        s += " · пришло {} из {}".format(q_fmt(got), q_fmt(need))
    if o.get("promised_date"):
        s += " · обещали к {}".format(o["promised_date"][:10])
    return s


def cmd_list(con, a, cfg):
    st = None if a.all else ("draft",) + L.OPEN
    rows = O.listing(con, st)
    if not rows:
        print("Открытых заказов нет." if not a.all else "Заказов ещё не было.")
        return
    for o in rows:
        print(_line(o))


def cmd_show(con, a, cfg):
    rows = [o for o in O.listing(con, None, 10 ** 6) if o["id"] == a.n]
    if not rows:
        sys.exit("Нет заказа №{}".format(a.n))
    o = rows[0]
    print(_line(o))
    print()
    for i, l in enumerate(o["lines"], 1):
        print("  {}. {} — {} шт по {}{}".format(
            i, l["name"] or l["item_id"], q_fmt(l["qty"]), fmt_auto(l["price"]),
            ", пришло {}".format(q_fmt(l["received_qty"])) if l["received_qty"] else ""))
    print()
    for e in o["events"]:
        print("  {} {} — {}{}{}".format(
            e["event_date"], RU.get(e["status"], e["status"]), e["actor"] or "",
            ", документ {}".format(e["doc"]) if e["doc"] else "",
            ", {}".format(e["note"]) if e["note"] else ""))


def cmd_step(con, a, cfg):
    r = O.move(con, a.n, a.shag, _kto(a), a.date, a.doc or "", a.note or "", a.eta)
    print("Готово: заказ №{} — {}.".format(a.n, RU.get(a.shag, a.shag)) if r["ok"]
          else "Не сделал: " + r["reason"])


def cmd_eta(con, a, cfg):
    r = O.set_eta(con, a.n, a.data, _kto(a), a.doc or "")
    print("Готово: заказ №{} ждём к {}.".format(a.n, a.data) if r["ok"] else "Не сделал: " + r["reason"])


def cmd_match(con, a, cfg):
    r = posle_sync.run(a.db)
    if r["orders_received"]:
        print("Пришли целиком по приходам учёта: " +
              ", ".join("№{}".format(x) for x in r["orders_received"]))
    else:
        print("Новых полностью пришедших заказов нет.")


def _kto(a) -> str:
    """Кто сделал отметку. Команду зовёт агент через ask.sh, кнопок у неё
    нет — поэтому в журнале «агент», а человек, приславший бумагу, —
    «со слов». Иначе история выглядела бы так, будто отметил сам снабженец."""
    return "агент, со слов {}".format(a.by) if a.by else "агент"


def cmd_late(con, a, cfg):
    w = Z.watch(a.db, cfg)
    if w["drafts"]:
        for d in w["drafts"]:
            print("Ждёт подтверждения: заказ №{} на {}, {} дн.".format(
                d["id"], fmt_auto(d["total"]), d["age"]))
    if not w["orders"]:
        print("Открытых заказов нет — следить не за чем.")
        return
    for o in w["orders"]:
        how = "обещали" if o["basis"] == "promised" else "по сроку {} дн.".format(w["lead"].by_tz)
        head = "№{} ({}) — ждём {} ({})".format(o["id"], RU[o["status"]], o["expected"], how)
        if o["late"]:
            head += ", опаздывает на {} дн.".format(o["late"])
        print(head)
        for r in o["risk"]:
            print("   {} кончится через {} дн., а заказ через {} дн. — {}".format(
                r["name"], r["days_left"], o["horizon"], r["reason"]))
    if not w["at_risk"]:
        print("Под риском ничего: всё, что едет, успевает.")


def cmd_srok(con, a, cfg):
    s = O.lead_stats(con, cfg)
    if s.n == 0:
        print("Закрытых заказов ещё нет — срок беру из настроек: {} дн. "
              "Настоящий посчитается сам, когда первые заказы придут.".format(s.by_tz))
    else:
        print("По {} закрытым заказам: обычно {} дн., 4 из 5 — не дольше {} дн., "
              "худший {} дн.".format(s.n, s.p50, s.p80, s.worst))
        print("В расчёт заказа идёт {} дн. — {}.".format(
            s.by_tz, "из настроек, истории мало" if s.from_settings else "худший из последних, так велит ТЗ"))
    for k, v in Z.stages(a.db).items():
        print("  этап {}: обычно {} дн., худший {} дн. ({} заказов)".format(k, v["p50"], v["worst"], v["n"]))


def cmd_tolov(con, a, cfg):
    p = Z.payments(a.db, cfg, horizon=a.days)
    lab = {"billz": "дата из учёта", "billz_nodate": "принят в учёте, оплата не отмечена",
           "terms": "по условиям", "estimate": "оценка",
           "ox_overdue": "OX: просрочено", "ox_due": "OX: ближайший срок оплаты",
           "ox_nodate": "OX: срок оплаты не задан",
           "overpaid": "переплатили", "returned": "вернули товар после оплаты",
           "returned_all": "вернули весь заказ после оплаты — проверить, не исправление ли в учёте",
           "advance": "оплатили, а товар не принят — едет или принят другим заказом, проверить",
           "ox_advance": "OX: наш аванс"}
    for name, key in (("Просрочено", "overdue"), ("На {} дн.".format(a.days), "soon"),
                      ("Позже", "later"), ("Без даты", "nodate")):
        rows = p[key]
        if not rows:
            continue
        print("{} — {}:".format(name, fmt_auto(p["sum_" + key])))
        for r in rows[:15]:
            print("  {} {} {} — {} ({}){}".format(
                r["date"] or "—", r["supplier"], r["doc"], fmt_auto(r["sum"]), lab.get(r["basis"], r["basis"]),
                "; поставщик должен нам {} — зачёт по поставщику целиком, см. «Зачёт» ниже".format(
                    fmt_auto(r["zachet"]))
                if r.get("zachet") else ""))
    if p["zachet"]:
        # Долги в обе стороны: сколько платить, если зачесть.
        print("Зачёт — суммы групп выше даны без него:")
        for z in p["zachet"][:15]:
            net = z["net"]
            print("  {}: к оплате {}, он должен нам {} → {}".format(
                z["supplier"], fmt_auto(z["pay"]), fmt_auto(z["owed"]),
                "платить {}".format(fmt_auto(net)) if net > 0 else
                "он должен нам {}".format(fmt_auto(-net)) if net < 0 else "квиты"))
    if p["owed"]:
        # Платить не надо — наоборот. По заказам, до зачёта.
        print("Поставщики должны нам по заказам — {} (после зачёта — {}, поставщиков: {}):".format(
            fmt_auto(p["sum_owed"]), fmt_auto(p["owed_net"]), p["n_owed_net"]))
        for r in p["owed"][:15]:
            print("  {} {} — {} ({}{})".format(r["supplier"], r["doc"], fmt_auto(r["sum"]),
                                             lab.get(r["basis"], r["basis"]),
                                             ", с {}".format(r["date"]) if r["date"] else ""))
    if p["check"]:
        # Под вопросом: ни платить, ни зачитывать, пока не проверят (core/dolg.py).
        print("Под вопросом — {}, в платежи и зачёт не входит, сначала проверить:".format(fmt_auto(p["sum_check"])))
        for r in p["check"][:15]:
            print("  {} {} — {} ({}{})".format(r["supplier"], r["doc"], fmt_auto(r["sum"]),
                                             lab.get(r["basis"], r["basis"]),
                                             ", с {}".format(r["date"]) if r["date"] else ""))
    if p["no_terms"]:
        print("Условия оплаты не заданы (payment_terms в настройках) — по заказам " +
              ", ".join("№{}".format(x["id"]) for x in p["no_terms"]) + " платежи не планирую.")


def cmd_foyda(con, a, cfg):
    u = Z.usefulness(a.db)
    print("Снимков остатков за {} дн.: {} (копятся с {}).".format(u["window"], u["snap_days"], u["since"]))
    if u["stockout"]:
        print("Главные товары стояли с нулём:")
        for r in u["stockout"][:10]:
            print("  {} — {} дн.".format(r["name"], r["days"]))
    else:
        print("Из {} главных товаров ни один не стоял с нулём в снимках.".format(u["top"]))
    if u["bias"]:
        b = u["bias"]
        print("Прогноз за {} нед.: ждали {}, продали {} — {} на {}%.".format(
            b["weeks"], q_fmt(b["forecast"]), q_fmt(b["actual"]),
            "завышает" if b["pct"] > 0 else "занижает", abs(b["pct"])))
    else:
        print("Точность прогноза: ещё не посчитана — нужна неделя записей (пишутся с {}).".format(
            u["forecast_since"] or "первой выгрузки"))
    if u["on_time"]:
        print("Пришли вовремя: {} из {} заказов.".format(u["on_time"]["ok"], u["on_time"]["n"]))


# ─────────────── карточка черновика и правка количества (24.11) ───────────────

# Сколько минут назад человек должен был написать в группу, чтобы его
# просьбу о правке засчитать: id берётся из inbox, а проверяет его код
# по журналу группы — агент не может сослаться на того, кто не писал.
ZAPROS_MIN = 180


def _v_gruppu(cfg, text: str, markup: str):
    """Карточку кладёт бот главного: под его сообщениями кнопки ловит
    button_worker (BTN_TOKEN = бот главного)."""
    sys.path.insert(0, os.path.join(ROOT, "scripts"))
    import load_env
    load_env.load()
    from src.taminot.agents import BOSHLIQ, tg
    chat = (cfg.get("majlis") or {}).get("chat_id")
    if not chat:
        raise SystemExit("Нет majlis.chat_id в настройках клиента — карточку слать некуда.")
    return tg.send(chat, tg._esc(text), _token=tg.token_for(BOSHLIQ), reply_markup=markup)


def _karta(con, n: int, cfg) -> bool:
    k = O.karta(con, n)
    if not k["ok"]:
        print("Карточку не прислал: " + k["reason"] + ".")
        return False
    try:
        _v_gruppu(cfg, k["text"], k["markup"])
    except Exception as e:  # noqa: BLE001 — сеть: сказать как есть, не делать вид
        print("Карточку заказа №{} в группу не отправил: {}".format(n, str(e)[:200]))
        return False
    print("Прислал в группу карточку заказа №{} с кнопками «✅ Утвердить заказ №{}» и "
          "«✖ Отклонить». Старые кнопки тоже работают, дважды не утвердится.".format(n, n))
    return True


def cmd_karta(con, a, cfg):
    _karta(con, a.n, cfg)


def _prosba(cfg, kto, mid, soni, now: float = None):
    """Сообщение mid в журнале группы: от человека kto, впущенного, не старше
    ZAPROS_MIN минут, и в нём есть новое количество числом. Возвращает
    строку журнала или текст отказа.

    Журнал пишет inbox (dir=in, from_id из Telegram) — агент его не правит.
    Так агент не может сослаться на хозяина, который писал о другом, и
    не может приписать человеку число, которого тот не называл.
    """
    import re
    import time
    from src.taminot.agents import tg
    chat = (cfg.get("majlis") or {}).get("chat_id")
    now = time.time() if now is None else now
    row = None
    for r in tg.istoriya(chat, 400):
        if str(r.get("mid")) == str(mid) and r.get("dir") == "in":
            row = r
    if row is None:
        return "в журнале группы нет сообщения человека с номером {} — правку делаю только по " \
               "сообщению из группы (номер — «msg» в строке inbox)".format(mid)
    try:
        ot = int(row.get("from_id") or 0)
    except (TypeError, ValueError):
        ot = 0
    if ot != int(kto):
        return "сообщение {} написал не id {}".format(mid, kto)
    if row.get("allowed") is False:
        return "сообщение {} — от человека не из списка группы".format(mid)
    if float(row.get("ts") or 0) < now - ZAPROS_MIN * 60:
        return "сообщение {} старше {} мин — пусть напишет заново".format(mid, ZAPROS_MIN)
    # Число само по себе: не «6-qator», не «№6», не «6:30», не «1.6».
    if not re.search(r"(?<![\d№#:/.,-]){}(?![\d:/.,-])".format(re.escape(str(soni).strip())),
                     str(row.get("text") or "")):
        return ("в сообщении {} нет числа {} — правлю только на то количество, которое человек "
                "написал сам (голосовое — попроси написать число текстом)").format(mid, soni)
    return row


def cmd_miqdor(con, a, cfg):
    sys.path.insert(0, os.path.join(ROOT, "scripts"))
    import access
    from src.taminot import zashita
    mj = cfg.get("majlis") or {}
    if not mj.get("chat_id"):
        print("Не поправил: нет majlis.chat_id в настройках клиента — новую карточку слать некуда.")
        return
    u = O.user(con, a.kto) if str(a.kto or "").lstrip("-").isdigit() else None
    ok, why = zashita.zakaz_pravka(mj, a.kto, access.allowed(mj), u["role"] if u else None)
    if not ok:
        print("Не поправил: " + why + ".")
        return
    row = _prosba(cfg, a.kto, a.msg, a.soni)
    if isinstance(row, str):
        print("Не поправил: " + row + ".")
        return
    # Имя — из списка людей или журнала Telegram, не из слов агента.
    imya = u["name"] if u else access.kto(int(a.kto))
    slova = " ".join(str(row.get("text") or "").split())[:200]
    sabab = "«{}»".format(slova) + ("; агент: {}".format(a.sabab.strip()[:150]) if a.sabab else "")
    r = O.set_line_qty(con, a.n, a.stroka, a.soni, "агент, со слов {}".format(imya), int(a.kto), sabab,
                       extra={"msg": str(a.msg), "agent_by": a.by or ""})
    if not r["ok"]:
        print("Не поправил: " + r["reason"] + ".")
        return
    print("Поправил черновик №{}: {} — {} → {} шт, сумма {} → {}. Заказ НЕ утверждён — "
          "ждёт «да» кнопкой; кнопки старых карточек его больше не утвердят.".format(
              a.n, r["name"], r["old"], r["new"], fmt_auto(r["old_total"]), fmt_auto(r["total"])))
    _karta(con, a.n, cfg)


LETTER = {
    "en": ("Purchase order No. {n}", "Hello!\n\nPlease confirm the following order:\n\n{rows}\n\n"
           "Please send the proforma invoice with prices and the expected shipping date.\n\n"
           "Thank you!", "{name} — {qty} pcs"),
    "ru": ("Заказ № {n}", "Здравствуйте!\n\nПросим подтвердить заказ:\n\n{rows}\n\n"
           "Пришлите, пожалуйста, инвойс с ценами и ожидаемую дату отгрузки.\n\nСпасибо!",
           "{name} — {qty} шт"),
}


def cmd_pismo(con, a, cfg):
    rows = [o for o in O.listing(con, None, 10 ** 6) if o["id"] == a.n]
    if not rows:
        sys.exit("Нет заказа №{}".format(a.n))
    o = rows[0]
    if o["status"] in ("draft", "rejected", "cancelled"):
        sys.exit("Заказ №{} {} — письмо поставщику пишут только по подтверждённому.".format(
            a.n, RU[o["status"]]))
    subj, body, row = LETTER[a.lang]
    text = body.format(rows="\n".join("{}. {}".format(i, row.format(
        name=l["name"] or l["item_id"], qty=int(float(l["qty"]))))
        for i, l in enumerate(o["lines"], 1)))
    r = outbox.send(con, cfg, "supplier", o["supplier"], subj.format(n=o["id"]), text, o["id"])
    print(subj.format(n=o["id"]))
    print()
    print(text)
    print()
    print("— {}".format(r["reason"]))


def main(argv=None):
    ap = argparse.ArgumentParser(prog="zakaz")
    ap.add_argument("--db", default=os.path.join(ROOT, "data", "taminot.db"))
    ap.add_argument("--client", default=os.environ.get("CLIENT", "citypharm"))
    sub = ap.add_subparsers(dest="cmd")
    p = sub.add_parser("list"); p.add_argument("--all", action="store_true")
    p = sub.add_parser("show"); p.add_argument("n", type=int)
    p = sub.add_parser("step"); p.add_argument("n", type=int)
    p.add_argument("shag", choices=[s for s in L.ALL if s not in L.HUMAN_ONLY + ("draft",)])
    for f in ("--date", "--doc", "--eta", "--by", "--note"):
        p.add_argument(f)
    p = sub.add_parser("eta"); p.add_argument("n", type=int); p.add_argument("data")
    p.add_argument("--doc"); p.add_argument("--by")
    sub.add_parser("match"); sub.add_parser("late"); sub.add_parser("srok"); sub.add_parser("foyda")
    p = sub.add_parser("tolov"); p.add_argument("--days", type=int, default=7)
    p = sub.add_parser("pismo"); p.add_argument("n", type=int)
    p.add_argument("--lang", choices=["en", "ru"], default="en")
    p = sub.add_parser("karta"); p.add_argument("n", type=int)
    p = sub.add_parser("miqdor"); p.add_argument("n", type=int); p.add_argument("stroka", type=int)
    p.add_argument("soni"); p.add_argument("--sabab", default="")
    p.add_argument("--kto", required=True); p.add_argument("--msg", required=True)
    p.add_argument("--by")
    sub.add_parser("help")
    a = ap.parse_args(argv)
    if a.cmd in (None, "help"):
        print(__doc__)
        return
    for f in ("date", "eta"):
        v = getattr(a, f, None)
        if v:
            try:
                date.fromisoformat(v)
            except ValueError:
                sys.exit("Дата {} — не ГГГГ-ММ-ДД".format(v))
    if a.cmd == "eta":
        date.fromisoformat(a.data)
    cfg = settings(a.client)
    con = O.connect(a.db)
    try:
        globals()["cmd_" + a.cmd](con, a, cfg)
    finally:
        con.close()


if __name__ == "__main__":
    main()
