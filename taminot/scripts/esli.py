"""Что будет, если купить сейчас N штук товара.

Importers: scripts/ask.sh (esli). Агент зовёт так:

    scripts/ask.sh esli "Nurofen Grip 3" 30
    scripts/ask.sh esli KI1603POTH 30 --cena 250000
    scripts/ask.sh esli "Paratsetamol"       без числа — сколько велит формула

Считает core/esli.py, здесь только найти товар, достать из базы то же,
что берёт ask.sh order, и сказать словами. Товар ищется по штрихкоду,
по ключу из заказа или по словам названия: все слова должны найтись в
имени, регистр не важен. Нашлось несколько — печатаем кандидатов и
выходим с кодом 3: угадывать, о каком товаре речь, нельзя.

Закупочная цена — последний приход (средняя по партиям того дня), если
поставщик назвал новую — --cena. Цена продажи — с карточки в остатках.
Самая дешёвая закупка — за 365 дней, без приходов с ценой-опечаткой
(pages._suspect), иначе «переплата» выходит к нулю, которого не было.
"""
from __future__ import annotations

import argparse
import os
import sys
from datetime import date, timedelta

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from src.taminot.core import demand as dem                          # noqa: E402
from src.taminot.core import esli as E                              # noqa: E402
from src.taminot.core.money import ZERO, days as d_fmt, fmt, money  # noqa: E402
from src.taminot.core.money import plural, qty as q_fmt             # noqa: E402
from src.taminot.core.order import terms                           # noqa: E402
from src.taminot.db import queries as q                             # noqa: E402
from src.taminot.web import pages                                   # noqa: E402
from src.taminot.web.state import settings                          # noqa: E402


def _norm(s: str) -> str:
    return (s or "").casefold().replace("ё", "е")


def nayti(con, zapros: str, stock, s30):
    """(ключ, имя) или кандидаты [(ключ, имя, штрихкод)], если однозначно не нашлось."""
    rows = con.execute("SELECT {} AS id, i.id AS card, i.barcode AS bc, i.name_raw AS name "
                       "FROM items i".format(q.MERGE_KEY)).fetchall()
    z = zapros.strip()
    exact = {r["id"]: r["name"] for r in rows
             if z in (r["id"], r["card"], r["bc"], "bc:" + (r["bc"] or "-"))}
    if len(exact) == 1:
        return next(iter(exact.items()))
    slova = _norm(z).split()
    hit, bc = {}, {}
    for r in rows:
        if slova and all(w in _norm(r["name"]) for w in slova):
            hit.setdefault(r["id"], r["name"])
            if r["bc"]:
                bc.setdefault(r["id"], r["bc"])
    if len(hit) == 1:
        return next(iter(hit.items()))
    # Сначала то, что лежит и продаётся: о нём спрашивают чаще. Штрихкод —
    # чтобы агент повторил запрос им: ключ склейки бывает длинным именем.
    return sorted(((k, name, bc.get(k) or k) for k, name in hit.items()),
                  key=lambda x: (-(stock.get(x[0], {}).get("qty") or ZERO),
                                 -(s30.get(x[0], {}).get("qty") or ZERO), x[1]))


def zakupka(bs, today: date):
    """Последний приход и самая дешёвая закупка за год. bs — pages._batches()[ключ]."""
    if not bs:
        return None, None
    d = bs[-1]["d"]
    den = [b for b in bs if b["d"] == d]
    qty = sum((b["qty"] for b in den), ZERO)
    last = {"price": sum((b["total"] for b in den), ZERO) / qty, "d": d,
            "supplier": den[0]["supplier"] if len(den) == 1 else "несколько поставщиков"}
    god = (today - timedelta(days=365)).isoformat()
    ok = [b for b in bs if b["d"] >= god and not pages._suspect(b["price"], last["price"])]
    lo = min(ok, key=lambda b: b["price"]) if ok else None
    return last, lo


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="что будет, если купить N штук товара")
    ap.add_argument("tovar")
    ap.add_argument("skolko", nargs="?")
    ap.add_argument("--cena", help="закупочная цена за штуку, если поставщик назвал новую")
    ap.add_argument("--db", default=os.environ.get("TAMINOT_DB", os.path.join(ROOT, "data", "taminot.db")))
    ap.add_argument("--client", default=os.environ.get("CLIENT", "citypharm"))
    a = ap.parse_args(argv)

    c = settings(a.client)
    lead, safety, after = terms(c)
    con = q.connect(a.db)
    try:
        stock = q.stock_for_order(con)
        s30, s14 = q.sold_qty(con, 30), q.sold_qty(con, 14)
        way = q.in_transit(con)[0]
        found = nayti(con, a.tovar, stock, s30)
        if isinstance(found, list):
            if not found:
                print("Не нашёл товар «{}». Назови точнее или дай штрихкод.".format(a.tovar))
                return 3
            print("Под «{}» подходит {} {}, нужен один. Повтори со штрихкодом:".format(
                a.tovar, len(found), plural(len(found), "товар", "товара", "товаров")))
            for k, name, kod in found[:10]:
                print("  {} — остаток {}, продано за 30 дн. {}, штрихкод {}".format(
                    name, q_fmt(stock.get(k, {}).get("qty") or ZERO),
                    q_fmt(s30.get(k, {}).get("qty") or ZERO), kod))
            return 3
        key, name = found
        last, lo = zakupka(pages._batches(con).get(key), date.today())
    finally:
        con.close()

    st = stock.get(key, {})
    daily = dem.daily_sales(s30.get(key, {}).get("qty", ZERO), s14.get(key, {}).get("qty", ZERO))
    if a.cena:
        buy, otkuda = money(a.cena), "цена, которую назвал поставщик"
        if buy <= ZERO:          # «25 тыс», опечатка — не считать с ценой 0
            print("Цену не понял: «{}». Напиши числом в сумах, например --cena 25000.".format(a.cena))
            return 2
    elif last:
        buy, otkuda = last["price"], "последний приход {} у {}".format(last["d"], last["supplier"])
    elif st.get("cost"):
        buy, otkuda = st["cost"], "закупочная цена остатка из учёта — приходов в базе нет"
    else:
        buy, otkuda = None, ""
    on_hand, in_tr = st.get("qty", ZERO), way.get(key, ZERO)

    if a.skolko:
        n = money(a.skolko)
    else:
        n = money(E.kupit(1, buy, st.get("price"), on_hand, daily.value, lead, safety, after,
                          in_transit=in_tr).rec_qty)
        if n <= ZERO:
            left = on_hand + in_tr
            print("{}: по формуле заказа покупать сейчас не нужно — лежит и едет {} шт, "
                  "а {}. Назови количество — посчитаю, что будет.".format(
                      name, q_fmt(left),
                      "продаж за 30 дней нет" if daily.value <= ZERO else
                      "хватит на {} дн. при поставке за {} дн. и запасе {} дн.".format(
                          d_fmt(left / daily.value), lead, safety)))
            return 0
    try:
        r = E.kupit(n, buy, st.get("price"), on_hand, daily.value, lead, safety, after,
                    in_transit=in_tr, min_price=lo["price"] if lo else None)
    except ValueError as e:
        print(e)
        return 2

    s = lambda v: fmt(v) + " сум"
    out = ["{}: что будет, если купить {} шт сейчас".format(name, q_fmt(r.qty)), ""]
    if r.pay is not None:
        out.append("Платим сейчас {}: {} шт по {} ({}).".format(s(r.pay), q_fmt(r.qty), s(r.buy_price), otkuda))
    if r.profit is not None:
        out.append("Продадим всё — выручка {}, прибыль {}: по {} с каждой штуки (цена на карточке {}).".format(
            s(r.revenue), s(r.profit), s(r.margin), s(r.sell_price)))
        if r.breakeven_qty <= r.qty:
            out.append("Чтобы вернуть {}, надо продать {} из {}; всё, что сверх, — прибыль.".format(
                s(r.pay), q_fmt(r.breakeven_qty), q_fmt(r.qty)))
    if r.pay is not None:
        out.append("Не продадим — {} лежат в товаре; {} дней без продаж — и это мёртвый сток.".format(
            s(r.pay), r.dead_days))
    out.append("")
    if not r.no_sales:
        lezhit = "лежит {} шт".format(q_fmt(on_hand)) + (", едет ещё {}".format(q_fmt(in_tr)) if in_tr > ZERO else "")
        out.append("Продаём по {} шт в день ({}). Сейчас {} — кончится через {} дн., "
                   "партия придёт через {} дн.".format(q_fmt(r.daily), daily.reason, lezhit,
                                                       d_fmt(r.empty_in), r.arrive_in))
        if r.empty_before_arrival > ZERO:
            out.append("До прихода {} дн. без товара{} — эта покупка их уже не вернёт.".format(
                d_fmt(r.empty_before_arrival),
                ", это {} прибыли".format(s(r.lost_before_arrival)) if r.lost_before_arrival else ""))
        out.append("Наша партия начнёт продаваться через {} дн. и уйдёт вся через {} дн. от сегодня. "
                   "Если продажи упадут вдвое — через {} дн.".format(
                       d_fmt(r.start_in), d_fmt(r.sold_out_in), d_fmt(r.sold_out_in_slow)))
    if r.extra_qty > ZERO:
        out.append("По формуле заказа нужно {} шт: сверх неё {} шт{}.".format(
            r.rec_qty, q_fmt(r.extra_qty), " на " + s(r.extra_money) if r.extra_money is not None else ""))
    elif r.short_qty > ZERO:
        out.append("По формуле заказа нужно {} шт: эта покупка на {} шт меньше.".format(
            r.rec_qty, q_fmt(r.short_qty)))
    else:
        out.append("Это ровно столько, сколько велит формула заказа.")
    if r.overpay:
        out.append("Самая дешёвая закупка за год — {} ({}, {}): к ней переплата {}.".format(
            s(r.min_price), lo["supplier"], lo["d"], s(r.overpay)))
    elif r.overpay is not None:
        out.append("Дешевле, чем {}, за год не покупали.".format(s(r.buy_price)))
    for x in r.notes:
        out.append("Важно: " + x + ".")
    print("\n".join(out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
