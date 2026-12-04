"""Продажи за период — по нашему снимку учёта (таблица sales).

    ask.sh savdo ДАТА1 ДАТА2 [--nuqta ТОЧКА] [--top N]
    ask.sh savdo ДАТА1                 с ДАТА1 по сегодня

Даты: 01.11.2026, 01.11 (текущий год) или 2026-11-01; обе включительно.

Зачем (24.11): человек спросил голосом «анализ продаж за 1–24 ноября»,
агент пошёл в Google-таблицу (вписать даты во вкладку Sales), Google
не дал записать — и человек получил «не могу». А продажи по дням,
точкам и товарам у нас свои, из учёта, с 21.07.2026. Таблица — только
если просят именно таблицу (make_personas.py, «Продажи за период»);
не записалась она — scripts/sheets.py сам отвечает этим отчётом.

Только чтение. Числа — суммы строк sales как есть (выручка net_sales,
прибыль net_profit — у учёта, не выводим); товары склеены по артикулу
или имени, как во всех отчётах (queries.MERGE_KEY). День выгрузки
неполный — так и пишем. Сравнение с прошлым таким же периодом — только
если он целиком лежит в снимке.
"""
from __future__ import annotations

import argparse
import os
import re
import sqlite3
import sys
from datetime import date, timedelta
from decimal import Decimal
from typing import Dict, List, Optional

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from src.taminot.core.money import ZERO, fmt_auto, money, plural, qty, round_to  # noqa: E402
from src.taminot.db import queries as q  # noqa: E402


def sana(v: str, bugun: date) -> Optional[date]:
    """«01.11.2026», «1.11», «2026-11-01» → date. Непонятное — None."""
    v = (v or "").strip()
    m = re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})", v)
    try:
        if m:
            return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        m = re.fullmatch(r"(\d{1,2})[./](\d{1,2})(?:[./](\d{2}|\d{4}))?", v)
        if m:
            y = int(m.group(3)) if m.group(3) else bugun.year
            return date(y + 2000 if y < 100 else y, int(m.group(2)), int(m.group(1)))
    except ValueError:
        return None
    return None


def _d(x: date) -> str:
    return x.strftime("%d.%m.%Y")


def _jami(con, d1: date, d2: date, nuqta: Optional[List[str]]) -> Dict:
    sql = ("SELECT COALESCE(SUM(total),0) rev, COALESCE(SUM(qty),0) q, COUNT(*) n, "
           "COUNT(profit) n_pr, COALESCE(SUM(profit),0) pr, "
           "COUNT(DISTINCT CASE WHEN check_no <> '' AND qty > 0 THEN check_no END) cheki, "
           "COALESCE(SUM(CASE WHEN qty < 0 THEN -qty END),0) voz_q, "
           "COALESCE(SUM(CASE WHEN qty < 0 THEN total END),0) voz_rev "
           "FROM sales WHERE sale_date >= ? AND sale_date <= ? AND ")
    opt_sql, opt_args = q.opt_shart(con, alias="")
    sql += opt_sql
    args: list = [d1.isoformat(), d2.isoformat()] + opt_args
    if nuqta is not None:
        sql += " AND store_id IN ({})".format(",".join("?" * len(nuqta)))
        args += nuqta
    return dict(con.execute(sql, args).fetchone())


def hisobot(db: str, dan: str, gacha: Optional[str] = None, nuqta: str = "", top: int = 10,
            bugun: Optional[date] = None) -> str:
    """Текст отчёта. Ошибки ввода — тоже текстом: агент передаёт их людям."""
    bugun = bugun or date.today()
    d1 = sana(dan, bugun)
    d2 = sana(gacha, bugun) if gacha else bugun
    if not d1 or not d2:
        return "Даты не понял: нужно ДД.ММ.ГГГГ, ДД.ММ или ГГГГ-ММ-ДД."
    if d1 > d2:
        return "Начало {} позже конца {}.".format(_d(d1), _d(d2))
    if not os.path.exists(db):
        return "Базы {} нет — продаж посчитать не по чему.".format(db)
    con = sqlite3.connect("file:{}?mode=ro".format(db), uri=True)
    con.row_factory = sqlite3.Row
    try:
        return _hisobot(con, d1, d2, nuqta, max(int(top), 1), bugun)
    finally:
        con.close()


def _hisobot(con, d1: date, d2: date, nuqta: str, top: int, bugun: date) -> str:
    bmin, bmax = con.execute("SELECT MIN(sale_date), MAX(sale_date) FROM sales").fetchone()
    if not bmin:
        return "В снимке учёта продаж нет совсем — выгрузка ещё не прошла (ask.sh sync)."
    smin, smax = date.fromisoformat(bmin[:10]), date.fromisoformat(bmax[:10])
    out: List[str] = []
    if d2 > bugun:
        d2 = bugun
    if d1 < smin:
        out.append("Продажи в нашем снимке учёта начинаются с {} — считаю с этой даты.".format(_d(smin)))
        d1 = smin
    if d1 > smax:
        return "За {} — {} продаж в снимке нет: последняя продажа в нём — {}.".format(
            _d(d1), _d(d2), _d(smax))
    if d2 > smax:
        # Снимок отстал (или сегодня ещё не продавали): дни после smax не
        # нули, а «не знаем» — их в период не берём, иначе выйдет ложное падение.
        out.append("Продажи в снимке есть по {} — дальше данных нет, считаю по эту дату.".format(_d(smax)))
        d2 = smax

    stores = {r["id"]: r["name"] for r in con.execute("SELECT id, name FROM stores")}
    tanlov = None
    if nuqta:
        k = nuqta.strip().lower()
        tanlov = [i for i, n in stores.items() if k in (n or "").lower() or k == str(i).lower()]
        if not tanlov:
            return "Точки «{}» нет. Есть: {}.".format(nuqta, ", ".join(sorted(n for n in stores.values() if n)))

    j = _jami(con, d1, d2, tanlov)
    # Передача по себестоимости — не продажа (разбор 02.12): из всех чисел
    # отчёта её убрали (queries.opt_shart), здесь говорим, что убрали.
    for o in q.opt_kunlar(con):
        if d1.isoformat() <= o["sale_date"][:10] <= d2.isoformat() and (tanlov is None or o["store_id"] in tanlov):
            out.append("Не считаю продажей: {} {} — {} шт почти по себестоимости (передача или опт без наценки).".format(
                o["store"] or "точка", _d(date.fromisoformat(o["sale_date"][:10])), qty(o["qty"])))
    kun = (d2 - d1).days + 1
    sarlavha = "Продажи по данным учёта за {} — {} ({} {}){}".format(
        _d(d1), _d(d2), kun, plural(kun, "день", "дня", "дней"),
        ", точка: " + ", ".join(stores[i] for i in tanlov) if tanlov else ", все точки")
    out.insert(0, sarlavha)
    if not j["n"]:
        out.append("За этот период продаж в снимке нет.")
        return "\n".join(out)
    if d2 == smax:
        out.append("{} — день последней выгрузки: его продажи неполные, до времени выгрузки.".format(_d(smax)))
    rev, sold = money(j["rev"]), money(j["q"])
    line = "Выручка: {}. Продано: {} шт.".format(fmt_auto(rev), qty(sold))
    if j["cheki"]:
        line += " Чеков: {}, средний чек {}.".format(j["cheki"], fmt_auto(rev / j["cheki"]))
    out.append(line)
    if j["n_pr"] == j["n"]:
        pr = money(j["pr"])
        # Billz отдаёт прибыль числом и там, где себестоимости нет (0) —
        # поэтому «по Billz», а не наш расчёт.
        out.append("Прибыль по данным учёта: {}{}.".format(
            fmt_auto(pr), " — {}% от выручки".format(str(round_to(pr * 100 / rev, 1)).replace(".", ","))
            if rev > ZERO else ""))
    else:
        out.append("Прибыль не считаю: у {} из {} строк продаж учёта не дал прибыль.".format(
            j["n"] - j["n_pr"], j["n"]))
    if money(j["voz_q"]) > ZERO:
        out.append("Возвраты отдельными строками (уже вычтены): {} шт на {}.".format(
            qty(j["voz_q"]), fmt_auto(-money(j["voz_rev"]))))

    # Средний день и сравнение — только по полным дням: день выгрузки неполный.
    full_end = min(d2, smax - timedelta(days=1))
    full = (full_end - d1).days + 1
    if full > 0:
        jf = _jami(con, d1, full_end, tanlov)
        frev = money(jf["rev"])
        out.append("В среднем за полный день: {}.".format(fmt_auto(frev / full)))
        p2 = d1 - timedelta(days=1)
        p1 = p2 - timedelta(days=full - 1)
        if p1 >= smin:
            prev = money(_jami(con, p1, p2, tanlov)["rev"])
            if prev > ZERO:
                pct = round_to((frev - prev) * 100 / prev, 1)
                out.append("По полным дням {} — {} против прошлых {} — {}: выручка была {} → стала {} "
                           "({}{}%).".format(_d(d1), _d(full_end), _d(p1), _d(p2), fmt_auto(prev),
                                             fmt_auto(frev), "+" if pct > 0 else "", str(pct).replace(".", ",")))
        else:
            out.append("С прошлым таким же периодом не сравниваю: его начала ({}) в снимке нет.".format(_d(p1)))
    else:
        out.append("Полных дней в периоде нет — среднее и сравнение не считаю.")

    opt_sql, opt_args = q.opt_shart(con)
    where = "s.sale_date >= ? AND s.sale_date <= ? AND " + opt_sql
    args: list = [d1.isoformat(), d2.isoformat()] + opt_args
    if tanlov is not None:
        where += " AND s.store_id IN ({})".format(",".join("?" * len(tanlov)))
        args += tanlov
    if tanlov is None or len(tanlov) > 1:
        out.append("")
        out.append("По точкам:")
        for r in con.execute("SELECT s.store_id st, SUM(s.total) rev, SUM(s.qty) q FROM sales s WHERE "
                             + where + " GROUP BY s.store_id ORDER BY SUM(s.total) DESC", args):
            v = money(r["rev"] or 0)
            out.append("  • {}: {} ({}%), {} шт".format(
                stores.get(r["st"]) or r["st"], fmt_auto(v),
                str(round_to(v * 100 / rev, 1)).replace(".", ",") if rev > ZERO else "—", qty(r["q"] or 0)))
    out.append("")
    out.append("Топ-{} товаров по выручке:".format(top))
    for i, r in enumerate(con.execute(
            "SELECT {key} k, MAX(i.name_raw) name, SUM(s.qty) q, SUM(s.total) rev FROM sales s "
            "LEFT JOIN items i ON i.id = s.item_id WHERE {w} GROUP BY {key} "
            "ORDER BY SUM(s.total) DESC LIMIT ?".format(key=q.MERGE_KEY, w=where), args + [top]), 1):
        out.append("  {}. {} — {} шт, {}".format(i, r["name"] or r["k"], qty(r["q"] or 0),
                                                fmt_auto(money(r["rev"] or 0))))
    dni = list(con.execute("SELECT s.sale_date d, SUM(s.total) rev FROM sales s WHERE " + where
                           + " AND s.sale_date < ? GROUP BY s.sale_date", args + [smax.isoformat()]))
    if len(dni) > 1:
        hi = max(dni, key=lambda r: money(r["rev"] or 0))
        lo = min(dni, key=lambda r: money(r["rev"] or 0))
        out.append("")
        out.append("Лучший день: {} — {}; слабый: {} — {} (полные дни).".format(
            _d(date.fromisoformat(hi["d"][:10])), fmt_auto(money(hi["rev"] or 0)),
            _d(date.fromisoformat(lo["d"][:10])), fmt_auto(money(lo["rev"] or 0))))
    return "\n".join(out)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="ask.sh savdo")
    ap.add_argument("--db", default=os.environ.get("TAMINOT_DB") or os.path.join(ROOT, "data", "taminot.db"))
    ap.add_argument("dan")
    ap.add_argument("gacha", nargs="?")
    ap.add_argument("--nuqta", default="")
    ap.add_argument("--top", type=int, default=10)
    a = ap.parse_args(argv)
    print(hisobot(a.db, a.dan, a.gacha, a.nuqta, a.top))
    return 0


if __name__ == "__main__":
    sys.exit(main())
