"""Что происходит с заказами после «да»: где они, кто опаздывает, что
кончится до прихода, сколько и когда платить, какой на деле срок.

Importers: scripts/zakaz.py, taminot.web.pages.

Только чтение. Пишет в заказы db/orders.py; здесь — расчёт поверх.
Числа считает код (закон 9). Чего не знаем — помечаем, а не придумываем:
у каждой даты платежа есть пометка, откуда она (как в SKU.io: «по
условиям», «в учёте», «оценка»), у каждой даты прихода — «обещано» или
«по сроку».
"""
from __future__ import annotations

import sqlite3
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Dict, List, Optional

from ..core import coverage as cov
from ..core import demand as dem
from ..core import dolg as DL
from ..core import leadtime as LT
from ..core import lifecycle as L
from ..core.money import ZERO, money, plural, round_to, to_som
from ..core.order import LEAD_DAYS, terms
from ..db import queries as q
from ..db import sroki as SR


def _d(v) -> Optional[date]:
    if not v:
        return None
    return date.fromisoformat(str(v)[:10])


def _ro(db_path: str) -> sqlite3.Connection:
    con = sqlite3.connect("file:{}?mode=ro".format(db_path), uri=True, timeout=10)
    con.row_factory = sqlite3.Row
    return con


def _has(con, table: str, col: str = "") -> bool:
    if not con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
                       (table,)).fetchone():
        return False
    return not col or col in [r[1] for r in con.execute("PRAGMA table_info({})".format(table))]


def alternatives(cfg: Dict) -> List[Dict]:
    """Кто может довезти быстрее — из настроек клиента (suppliers_lead_days)."""
    return [{"name": k, "lead_days": int(v)}
            for k, v in (cfg.get("suppliers_lead_days") or {}).items()]


def _orders(con, statuses) -> List[Dict]:
    if not _has(con, "order_events") or not _has(con, "order_lines", "item_key"):
        return []
    st = list(statuses)
    rows = con.execute(
        "SELECT o.*, COALESCE(s.name, o.supplier_id) AS supplier FROM orders o "
        "LEFT JOIN suppliers s ON s.id = o.supplier_id WHERE o.status IN ({}) "
        "ORDER BY o.id".format(",".join("?" * len(st))), st).fetchall()
    out = []
    for o in rows:
        d = dict(o)
        # Ключ товара — нынешний ключ карточки (q.LINE_KEY), как у остатка
        # и продаж: иначе после склейки дублей или переименования строка
        # заказа не находила свой остаток и проверка «успеет ли» молчала.
        d["lines"] = [dict(r) for r in con.execute(
            "SELECT {} AS item_id, l.name, l.qty, l.price, l.received_qty "
            "FROM order_lines l LEFT JOIN items i ON i.id = l.item_id "
            "WHERE l.order_id=? ORDER BY l.id".format(q.LINE_KEY), (o["id"],))]
        d["events"] = [dict(r) for r in con.execute(
            "SELECT status, event_date, actor, doc, note FROM order_events "
            "WHERE order_id=? ORDER BY id", (o["id"],))]
        out.append(d)
    return out


def _history(con) -> List[Dict]:
    if not _has(con, "order_events"):
        return []
    return [{"ordered": r["approved_at"], "received": r["received_date"]} for r in con.execute(
        "SELECT approved_at, received_date FROM orders WHERE status IN ('received','closed') "
        "AND approved_at IS NOT NULL AND received_date IS NOT NULL")]


def lead(con, cfg: Dict) -> LT.LeadStats:
    return LT.lead_time_stats(_history(con), cfg.get("lead_days", LEAD_DAYS),
                              cfg.get("leadtime_min_orders", 3), cfg.get("leadtime_sample", 10))


def _demand(con):
    stock = q.stock_for_order(con)
    s30, s14 = q.sold_qty(con, 30), q.sold_qty(con, 14)
    daily = {}
    for pid in stock:
        a, b = s30.get(pid, {}).get("qty", ZERO), s14.get(pid, {}).get("qty", ZERO)
        daily[pid] = dem.daily_sales(a, b).value if (a > ZERO or b > ZERO) else ZERO
    return stock, daily


# ─────────────────────────── где заказы и что под риском ───────────────────────────

# Сколько дней пришедший заказ ещё виден в «Пути заказа» на дашборде:
# закупщику полезно видеть, что неделю назад приехало, а дальше — шум.
ARRIVED_DAYS = 14


def left_sum(lines: List[Dict]) -> Decimal:
    """Сколько денег ещё в дороге: недовезённое × цена строки, до сума.

    Сумма заказа целиком сюда не годится: у частично пришедшего заказа
    пришедшая часть уже на складе, а «едет на …» её считало повторно.
    """
    return to_som(sum((max(money(ln["qty"]) - money(ln["received_qty"]), ZERO) * money(ln["price"])
                       for ln in lines), ZERO))


def watch(db_path: str, cfg: Dict, today: Optional[date] = None) -> Dict:
    """Открытые заказы: когда ждём, опаздывают ли, что кончится до прихода.

    Дата прихода — обещанная поставщиком (из инвойса/накладной), а если её
    нет — дата подтверждения плюс срок по правилу ТЗ. Для каждой строки:
    хватит ли остатка до прихода (тесты 18–19 ТЗ, core.lifecycle.delay_check).
    Опоздавший заказ без новой даты проверяем на late_assume_days вперёд.
    """
    today = today or date.today()
    con = _ro(db_path)
    try:
        opened = _orders(con, L.OPEN)
        drafts = _orders(con, ("draft",))
        done = _orders(con, ("received", "closed"))
        lt = lead(con, cfg)
        stock, daily = _demand(con) if opened else ({}, {})
    finally:
        con.close()
    alts = alternatives(cfg)
    assume = int(cfg.get("late_assume_days", 7))
    rows = []
    for o in opened:
        if o["promised_date"]:
            exp, basis = _d(o["promised_date"]), "promised"
        else:
            exp, basis = _d(o["approved_at"]) + timedelta(days=lt.by_tz), "lead"
        to_go = (exp - today).days
        late = max(0, -to_go)
        horizon = to_go if to_go > 0 else assume
        risk = []
        got = ZERO
        need = ZERO
        for ln in o["lines"]:
            need += money(ln["qty"])
            got += money(ln["received_qty"])
            if money(ln["received_qty"]) >= money(ln["qty"]):
                continue
            st = stock.get(ln["item_id"], {}).get("qty", ZERO)
            dl = daily.get(ln["item_id"], ZERO)
            if dl <= ZERO:
                continue
            dc = L.delay_check(st, dl, horizon, alts)
            if not dc.covered:
                c = cov.coverage(st, dl, 0, 0)
                risk.append({"id": ln["item_id"], "name": ln["name"] or ln["item_id"],
                             "stock": st, "daily": dl, "days_left": c.days_left,
                             "extra_qty": dc.extra_qty, "alternative": dc.alternative,
                             "reason": dc.reason})
        rows.append({"id": o["id"], "status": o["status"], "supplier": o["supplier"],
                     "total": money(o["total_uzs"]), "left_sum": left_sum(o["lines"]),
                     "approved": _d(o["approved_at"]),
                     "expected": exp, "basis": basis, "to_go": to_go, "late": late,
                     "horizon": horizon, "qty": need, "received_qty": got,
                     "risk": risk, "events": o["events"], "lines": o["lines"]})
    waiting = [{"id": o["id"], "supplier": o["supplier"], "total": money(o["total_uzs"]),
                "created": _d(o["created_at"]), "age": (today - _d(o["created_at"])).days,
                "lines": len(o["lines"]), "fp": sostav(o)} for o in drafts]
    arrived = []
    for o in done:
        when = _d(o["received_date"])
        if not when or (today - when).days > ARRIVED_DAYS:
            continue
        arrived.append({"id": o["id"], "status": o["status"], "supplier": o["supplier"],
                        "total": money(o["total_uzs"]), "approved": _d(o["approved_at"]),
                        "received": when,
                        "qty": sum((money(l["qty"]) for l in o["lines"]), ZERO),
                        "received_qty": sum((money(l["received_qty"]) for l in o["lines"]), ZERO),
                        "events": o["events"]})
    return {"orders": rows, "drafts": waiting, "arrived": arrived, "lead": lt, "assume": assume,
            "at_risk": [r for r in rows if r["late"] or r["risk"]]}


def stages(db_path: str) -> Dict[str, Dict]:
    """Медиана по каждому этапу пути заказа, по датам из документов."""
    con = _ro(db_path)
    try:
        if not _has(con, "order_events"):
            return {}
        per: Dict[int, Dict[str, str]] = {}
        for r in con.execute("SELECT order_id, status, event_date FROM order_events ORDER BY id"):
            per.setdefault(r["order_id"], {}).setdefault(r["status"], r["event_date"])
    finally:
        con.close()
    out = {}
    for a, b in (("approved", "sent"), ("sent", "confirmed"), ("confirmed", "shipped"),
                 ("shipped", "received"), ("approved", "received")):
        ds = []
        for steps in per.values():
            if steps.get(a) and steps.get(b):
                d = (_d(steps[b]) - _d(steps[a])).days
                if d >= 0:
                    ds.append(d)
        if ds:
            s = sorted(ds)
            out["{}→{}".format(a, b)] = {"n": len(s), "p50": LT._rank(s, 0.5), "worst": s[-1]}
    return out


# ─────────────────────────── платежи ───────────────────────────

def payments(db_path: str, cfg: Dict, today: Optional[date] = None, horizon: int = 7) -> Dict:
    """Календарь платежей поставщикам.

    Источники, у каждой строки пометка, откуда дата:
      billz    — принятый в учёте заказ без отметки об оплате; дата — поле
                 «дата оплаты» в учёте, если стоит
      ox_overdue — просроченный долг поставщику по OX (finance_debts);
                 сроков по отдельным накладным OX не отдаёт, поэтому дата —
                 самая старая неоплаченная накладная
      ox_due   — непросроченный остаток долга по OX; дата — ближайший срок
                 оплаты, который OX называет для поставщика
      ox_nodate — то же, но срока оплаты в OX у поставщика не задано
      terms    — наш подтверждённый заказ, дата и доля — по условиям оплаты
                 из настроек (payment_terms); дата шага, если он уже был,
                 иначе оценка по сроку прихода
    Условий нет — сумму не планируем, а пишем, что условия не заданы.

    owed — обратная сторона: поставщик должен нам (core/dolg.py). basis —
    почему: overpaid, returned у учёта, ox_advance у OX; дата — с какого
    дня висит. Платить их не надо, а первой строке «к оплате» того же
    поставщика ставится zachet — сколько он должен нам: перед оплатой
    зачесть. Суммы групп и sum_owed остаются по заказам, без зачёта.

    check — под вопросом (core/dolg.py): advance — оплатили, а товар не
    принят; returned_all — вернули весь заказ после оплаты, часто это
    исправление в учёте. Ни в платежи, ни в owed, ни в зачёт не входят,
    пока человек не проверит.

    zachet — поставщики с долгами в обе стороны: к оплате по Billz/OX,
    сколько он должен нам и итог. owed_net и n_owed_net — сколько нам
    должны после зачёта и сколько поставщиков: то же, что на странице
    долгов. Наши подтверждённые заказы (terms) в зачёт не входят — их
    ещё нет в учёте. Карточки OX — склеенные по имени и округлённые, как
    на странице долгов (DL.ox_kartochki).
    """
    today = today or date.today()
    con = _ro(db_path)
    rows: List[Dict] = []
    owed: List[Dict] = []
    check: List[Dict] = []
    try:
        if _has(con, "billz_supplier_orders"):
            # как на странице долгов: тот же расчёт остатка по заказу
            for x in DL.ostatki(DL.iz_billz(con.execute("SELECT * FROM billz_supplier_orders"))):
                z = x.zakaz
                if x.vopros:
                    check.append({"source": "billz", "supplier": z.supplier, "doc": z.doc,
                                  "sum": x.amount, "date": _d(x.since),
                                  "basis": "returned_all" if x.ves else x.why})
                    continue
                if x.side == DL.ON:
                    owed.append({"source": "billz", "supplier": z.supplier, "doc": z.doc,
                                 "sum": x.amount, "date": _d(x.since), "basis": x.why})
                    continue
                rows.append({"source": "billz", "supplier": z.supplier, "doc": z.doc, "sum": x.amount,
                             "date": _d(z.due), "basis": "billz" if z.due else "billz_nodate"})
        if _has(con, "ox_supplier_debts"):
            dolgi, avansy = DL.ox_kartochki(con.execute(
                "SELECT d.*, s.name FROM ox_supplier_debts d "
                "LEFT JOIN suppliers s ON s.id = d.supplier_id WHERE d.total != 0"))
            for o in avansy:
                owed.append({"source": "ox", "supplier": o["name"], "doc": "",
                             "sum": -o["total"], "date": None, "basis": "ox_advance"})
            for o in dolgi:
                # просрочка уже не больше долга (DL.ox_kartochki)
                over = o["overdue"]
                rest = o["total"] - over
                name = o["name"]
                if over > ZERO:
                    rows.append({"source": "ox", "supplier": name, "doc": "", "sum": over,
                                 "date": _d(o["oldest"]), "basis": "ox_overdue"})
                if rest > ZERO:
                    due = _d(o["nearest_due"])
                    due = due if due and due >= today else None
                    rows.append({"source": "ox", "supplier": name, "doc": "", "sum": rest,
                                 "date": due, "basis": "ox_due" if due else "ox_nodate"})
        opened = _orders(con, L.OPEN + ("received",))
        lt = lead(con, cfg)
        srz = SR.srez(con, today, SR.za_dney(cfg))
    finally:
        con.close()
    # Срок, назначенный человеком (db/sroki.py), даёт дату долгу без даты:
    # сколько осталось заплатить к сроку — на день срока, остальное
    # остаётся «без даты». Источник строки тот же (billz/ox) — зачёт и
    # суммы по поставщику не меняются, меняется только дата.
    novye = []
    for name, v in sorted(srz.items()):
        left = v["ostalos"]
        for r in rows:
            if left <= ZERO:
                break
            if r["supplier"] == name and r["basis"] in ("ox_nodate", "billz_nodate") and r["sum"] > ZERO:
                take = min(left, r["sum"])
                r["sum"] -= take
                left -= take
                novye.append({"source": r["source"], "supplier": name, "doc": r["doc"], "sum": take,
                              "date": _d(v["srok"].srok), "basis": "srok"})
    rows = [r for r in rows if r["sum"] > ZERO] + novye
    terms = cfg.get("payment_terms") or {}
    no_terms = []
    for o in opened:
        t = terms.get(o["supplier"]) or terms.get("default")
        if not t:
            no_terms.append({"id": o["id"], "supplier": o["supplier"],
                             "total": money(o["total_uzs"])})
            continue
        steps = {e["status"]: _d(e["event_date"]) for e in o["events"]}
        exp = _d(o["promised_date"]) or (_d(o["approved_at"]) + timedelta(days=lt.by_tz))
        for part in t:                       # [{pct, when, days}]
            when = part.get("when", "approved")
            if when in steps:
                d, basis = steps[when], "terms"
            elif when in ("shipped", "received"):
                d, basis = exp, "estimate"
            else:
                d, basis = None, "estimate"
            if d is not None:
                d = d + timedelta(days=int(part.get("days", 0)))
            paid_step = part.get("paid") is True
            if paid_step:
                continue
            rows.append({"source": "terms", "supplier": o["supplier"],
                         "doc": "№{}".format(o["id"]),
                         "sum": round_to(money(o["total_uzs"]) * money(part.get("pct", 0)) / 100, 0),
                         "date": d, "basis": basis, "when": when})
    owed_by: Dict[str, Decimal] = {}
    for r in owed:
        owed_by[r["supplier"]] = owed_by.get(r["supplier"], ZERO) + r["sum"]
    pay_by: Dict[str, Decimal] = {}
    for r in rows:
        if r["source"] in ("billz", "ox"):
            pay_by[r["supplier"]] = pay_by.get(r["supplier"], ZERO) + r["sum"]
    zachet = [{"supplier": k, "pay": pay_by[k], "owed": v, "net": pay_by[k] - v}
              for k, v in owed_by.items() if pay_by.get(k, ZERO) > ZERO]
    zachet.sort(key=lambda r: (-r["owed"], r["supplier"]))
    net_owed = {k: v - pay_by.get(k, ZERO) for k, v in owed_by.items() if v > pay_by.get(k, ZERO)}
    owed.sort(key=lambda r: (-r["sum"], r["supplier"]))
    end = today + timedelta(days=horizon)
    overdue = [r for r in rows if r["date"] and r["date"] < today]
    soon = [r for r in rows if r["date"] and today <= r["date"] <= end]
    later = [r for r in rows if r["date"] and r["date"] > end]
    nodate = [r for r in rows if not r["date"]]
    for g in (overdue, soon, later):
        g.sort(key=lambda r: r["date"])
    # «Можно зачесть» — один раз на поставщика: на первой его строке к
    # оплате по Billz/OX, в порядке групп. На каждой строке это читалось
    # как «с каждого платежа вычесть столько» (ревью 26.10).
    seen = set()
    for r in overdue + soon + later + nodate:
        k = r["supplier"]
        if r["source"] in ("billz", "ox") and k in owed_by and k not in seen:
            r["zachet"] = owed_by[k]
            seen.add(k)
    check.sort(key=lambda r: (-r["sum"], r["supplier"]))
    s = lambda g: round_to(sum((r["sum"] for r in g), ZERO), 0)
    return {"overdue": overdue, "soon": soon, "later": later, "nodate": nodate,
            "sum_overdue": s(overdue), "sum_soon": s(soon), "sum_later": s(later),
            "sum_nodate": s(nodate), "no_terms": no_terms, "horizon": horizon,
            "owed": owed, "sum_owed": s(owed), "zachet": zachet,
            "owed_net": round_to(sum(net_owed.values(), ZERO), 0), "n_owed_net": len(net_owed),
            "check": check, "sum_check": s(check)}


def napominanie(db_path: str, cfg: Dict, today: Optional[date] = None):
    """Напоминание в группу о сроках оплаты: (Report, [(id срока, стадия)]).

    Importers: scripts/raspisanie.py — он же после отправки отмечает
    сроки (SR.otmetit), чтобы второй раз о той же стадии не писать
    (DL.komu_napomnit). Не о чем — текст пустой, в группу ничего не уходит.
    """
    from .analyze import Report, fmt_auto
    today = today or date.today()
    za = SR.za_dney(cfg)
    con = _ro(db_path)
    try:
        srz = SR.srez(con, today, za)
    finally:
        con.close()
    pora = DL.komu_napomnit([v["srok"] for v in srz.values()],
                            {k: v["dolg"] for k, v in srz.items()},
                            {k: v["oplacheno"] for k, v in srz.items()}, today, za)
    out: List[str] = []
    nums: List = []
    names: List[str] = []
    for s, st, left in pora:
        v = srz[s.supplier]
        dd = date.fromisoformat(s.srok[:10]).strftime("%d.%m")
        names += [s.supplier, dd]
        if st == DL.PROSROCHEN:
            out.append("{}: срок оплаты прошёл {}, {} дн. назад. Не заплатили {}.".format(
                s.supplier, dd, -v["dney"], fmt_auto(left)))
            nums += [-v["dney"], left]
        elif st == DL.SEGODNYA:
            out.append("{}: сегодня срок оплаты. Осталось заплатить {}.".format(s.supplier, fmt_auto(left)))
            nums.append(left)
        else:
            out.append("{}: срок оплаты {}, через {} дн. Осталось заплатить {}.".format(
                s.supplier, dd, v["dney"], fmt_auto(left)))
            nums += [v["dney"], left]
        if v["oplacheno"] > ZERO:
            out[-1] += " После назначения срока уже закрыли {}.".format(fmt_auto(v["oplacheno"]))
            nums.append(v["oplacheno"])
    if out:
        out.insert(0, "Сроки оплаты поставщикам:")
        out.append("Фикрим: заплатить к сроку или договориться о новом и поменять его в дашборде — "
                   "«Долги», карточка поставщика. Решает человек.")
    return (Report(title="Сроки оплаты", text="\n".join(out),
                   numbers=[money(x) for x in nums], names=names, rows=[]),
            [(s.id, st) for s, st, _ in pora])


def sroki(db_path: str, cfg: Dict, today: Optional[date] = None) -> Dict[str, Dict]:
    """Действующие сроки оплаты по поставщику (db/sroki.py.srez)."""
    con = _ro(db_path)
    try:
        return SR.srez(con, today or date.today(), SR.za_dney(cfg))
    finally:
        con.close()


# ─────────────────────────── польза ───────────────────────────

def usefulness(db_path: str, today: Optional[date] = None, days: int = 28,
               top: int = 20) -> Dict:
    """Помогает ли агент: еженедельные цифры «до/после».

      stockout   — сколько дней главные товары стояли с нулём (по снимкам
                   остатков; копится с первого снимка)
      bias       — врёт ли прогноз: прогноз дневных продаж (forecast_log)
                   против продаж следующих 7 дней. Плюс — завышает.
      on_time    — сколько наших заказов пришли не позже обещанного
    Долю спроса, отданного с полки, не считаем: нужен спрос, а у нас
    только продажи — при нуле на полке они не видят ушедшего покупателя.
    """
    today = today or date.today()
    con = _ro(db_path)
    try:
        start = (today - timedelta(days=days)).isoformat()
        snaps = [r[0] for r in con.execute(
            "SELECT DISTINCT snapshot_date FROM stock_snapshots WHERE snapshot_date >= ? "
            "ORDER BY 1", (start,))]
        first = con.execute("SELECT MIN(snapshot_date) FROM stock_snapshots").fetchone()[0]
        s30 = q.sold_qty(con, 30, today.isoformat())
        best = sorted(s30.items(), key=lambda kv: -kv[1]["revenue"])[:top]
        empty: Dict[str, int] = {}
        if snaps:
            marks = ",".join("?" * len(snaps))
            for r in con.execute(
                    "SELECT {key} AS id, s.snapshot_date AS d, SUM(s.qty) AS qty FROM stock_snapshots s "
                    "LEFT JOIN items i ON i.id = s.item_id WHERE s.snapshot_date IN ({m}) "
                    "GROUP BY {key}, s.snapshot_date".format(key=q.MERGE_KEY, m=marks), snaps):
                if money(r["qty"]) <= ZERO:
                    empty[r["id"]] = empty.get(r["id"], 0) + 1
        stockout = [{"id": pid, "name": v["name"], "days": empty.get(pid, 0)}
                    for pid, v in best if empty.get(pid, 0) > 0]
        stockout.sort(key=lambda r: -r["days"])

        bias = None
        if _has(con, "forecast_log"):
            cut = (today - timedelta(days=7)).isoformat()
            dates = [r[0] for r in con.execute(
                "SELECT DISTINCT calc_date FROM forecast_log WHERE calc_date <= ? "
                "ORDER BY 1 DESC LIMIT 4", (cut,))]
            fc = act = ZERO
            for d in dates:
                end = (_d(d) + timedelta(days=7)).isoformat()
                sold = q.sold_qty(con, 7, end)
                for r in con.execute("SELECT item_id, daily FROM forecast_log WHERE calc_date=?", (d,)):
                    fc += money(r["daily"]) * 7
                    act += sold.get(r["item_id"], {}).get("qty", ZERO)
            if dates and act > ZERO:
                bias = {"pct": round_to((fc - act) / act * 100, 1), "weeks": len(dates),
                        "forecast": round_to(fc, 0), "actual": round_to(act, 0)}
        first_fc = (con.execute("SELECT MIN(calc_date) FROM forecast_log").fetchone()[0]
                    if _has(con, "forecast_log") else None)

        on_time = None
        if _has(con, "order_events"):
            rows = con.execute("SELECT promised_date, received_date FROM orders "
                               "WHERE received_date IS NOT NULL AND promised_date IS NOT NULL").fetchall()
            if rows:
                ok = sum(1 for r in rows if r["received_date"][:10] <= r["promised_date"][:10])
                on_time = {"ok": ok, "n": len(rows)}
    finally:
        con.close()
    return {"snap_days": len(snaps), "window": days, "since": first, "top": top,
            "stockout": stockout, "bias": bias, "forecast_since": first_fc,
            "on_time": on_time}


# ─────────────────────────── скоро заказывать ───────────────────────────

def soon(db_path: str, cfg: Dict, horizon: int = 7, today: Optional[date] = None) -> List[Dict]:
    """Что ещё не в риске, но войдёт в него за `horizon` дней.

    Риск — то же правило ТЗ, что в утреннем заказе: хватит меньше, чем
    срок доставки + запас. Считаем вместе с тем, что уже едет. Дата
    «заказать до» — день, когда товар станет рискованным.
    """
    today = today or date.today()
    lead, safety, _ = terms(cfg)
    con = _ro(db_path)
    try:
        stock, daily = _demand(con)
        way, _ = q.in_transit(con)
    finally:
        con.close()
    out = []
    for pid, st in stock.items():
        dl = daily.get(pid, ZERO)
        if dl <= ZERO:
            continue
        net = st["qty"] + way.get(pid, ZERO)
        left = net / dl
        spare = left - Decimal(lead + safety)
        if ZERO < spare <= Decimal(horizon):
            out.append({"id": pid, "name": st["name"] or pid, "stock": st["qty"],
                        "in_transit": way.get(pid, ZERO), "daily": dl,
                        "days_left": round_to(left, 1), "spare": round_to(spare, 1),
                        "order_by": today + timedelta(days=int(spare))})
    out.sort(key=lambda r: (r["spare"], r["name"]))
    return out


# ─────────────────────── напоминание о черновиках (24.11) ───────────────────────
#
# 24.11 группа 26 дней подряд дважды в день читала «Ждёт «да»: заказ №1/2/3
# … N дн. без решения» (мажлис 09:00 и отчёт 13:00) и ещё «Ждут «да»» в 18:00.
# Теперь: о черновике говорит только утренний мажлис; повтор — если черновик
# новый или поменялся (состав, сумма), иначе раз в неделю (draft_reminder_weekday,
# по умолчанию понедельник; и не реже раза в draft_reminder_max_days дней —
# если в тот понедельник мажлиса не было). Что и когда напомнили — таблица
# draft_reminders, отметку ставит мажлис после отправки (scripts/majlis.py).

DNI = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
DNI_RU = ("в понедельник", "во вторник", "в среду", "в четверг", "в пятницу",
          "в субботу", "в воскресенье")


def sostav(o: Dict) -> str:
    """Отпечаток черновика: строки (товар, штуки, цена) и сумма. Поменялось
    хоть что-то — отпечаток другой, и о черновике напомнят снова."""
    import hashlib
    body = "|".join("{}:{}:{}".format(l["item_id"], money(l["qty"]), money(l["price"]))
                    for l in sorted(o["lines"], key=lambda l: str(l["item_id"])))
    return hashlib.sha1("{}#{}".format(body, money(o["total_uzs"])).encode()).hexdigest()[:16]


def eslatma_sozlama(cfg: Dict):
    """(номер дня недели или None, не реже чем раз в N дней или None) из настроек."""
    kun = str(cfg.get("draft_reminder_weekday", "Mon") or "").strip()[:3].title()
    try:
        maks = int(cfg.get("draft_reminder_max_days", 7) or 0) or None
    except (TypeError, ValueError):
        maks = 7
    return (DNI.index(kun) if kun in DNI else None), maks


def kogo_napomnit(drafts: List[Dict], pamyat: Dict[int, Dict], today: date,
                  weekday: Optional[int] = 0, max_days: Optional[int] = 7) -> List[Dict]:
    """Каким черновикам напомнить сегодня — чистая функция.

    pamyat: {id: {"fp", "day"}} — что было в прошлом напоминании.
    Возвращает черновики с полем why: new (не напоминали ни разу),
    changed (отпечаток другой), weekly (без изменений, но день недели
    или прошло max_days). Сегодня уже напоминали — повтора нет.
    """
    out = []
    for d in drafts:
        p = pamyat.get(d["id"])
        if p is None:
            why = "new"
        elif p["fp"] != d["fp"]:
            why = "changed"
        elif _d(p["day"]) >= today:
            continue
        elif (weekday is not None and today.weekday() == weekday) or \
                (max_days and (today - _d(p["day"])).days >= max_days):
            why = "weekly"
        else:
            continue
        out.append(dict(d, why=why))
    return out


def _pamyat(db_path: str) -> Dict[int, Dict]:
    con = _ro(db_path)
    try:
        if not _has(con, "draft_reminders"):
            return {}
        return {r["order_id"]: {"fp": r["fingerprint"], "day": r["reminded_on"]}
                for r in con.execute("SELECT * FROM draft_reminders")}
    finally:
        con.close()


def eslatma_otmetit(db_path: str, items: List[Dict], day: Optional[date] = None) -> None:
    """Напоминание ушло в группу — запомнить, каким был каждый черновик."""
    if not items:
        return
    from ..db import orders as O
    day = (day or date.today()).isoformat()
    con = O.connect(db_path)
    try:
        con.executemany(
            "INSERT INTO draft_reminders(order_id, fingerprint, reminded_on) VALUES(?,?,?) "
            "ON CONFLICT(order_id) DO UPDATE SET fingerprint=excluded.fingerprint, "
            "reminded_on=excluded.reminded_on",
            [(int(x["id"]), x["fp"], day) for x in items])
        con.commit()
    finally:
        con.close()


def report(db_path: str, cfg: Dict, today: Optional[date] = None, drafts: str = "all"):
    """Реплика диспетчера поставок: что едет, что опаздывает, что ждёт «да».

    Говорит, только когда есть о чём: нет открытых заказов и черновиков —
    текст пустой, и мажлис его пропускает. Числа — все, что попали в
    текст, для render/verify.py (закон 9).

    drafts — что говорить о черновиках, ждущих «да»:
      all      все, как раньше (по вопросу человека);
      reminder только те, кому пора напомнить (kogo_napomnit) — утренний
               мажлис; каким напомнили — в extra["eslatma"], отметку
               ставит тот, кто отправил (eslatma_otmetit);
      none     ничего — дневной отчёт: о черновиках уже сказал мажлис.
    """
    from .analyze import Report, fmt_auto
    today = today or date.today()
    w = watch(db_path, cfg, today)
    out: List[str] = []
    nums: List = []
    names: List[str] = []
    eslatma: List[Dict] = []
    if drafts == "all":
        for d in w["drafts"]:
            out.append("Ждёт «да»: заказ №{} на {}, {} дн. без решения — пока не подтвердят, "
                       "в пути его не считаю.".format(d["id"], fmt_auto(d["total"]), d["age"]))
            nums += [d["id"], d["total"], d["age"]]
    elif drafts == "reminder" and w["drafts"]:
        kun, maks = eslatma_sozlama(cfg)
        pora = kogo_napomnit(w["drafts"], _pamyat(db_path), today, kun, maks)
        for d in pora:
            if d["why"] == "new":
                out.append("Ждёт «да»: заказ №{} на {}, записан {} — пока не подтвердят, "
                           "в пути его не считаю.".format(d["id"], fmt_auto(d["total"]),
                                                          d["created"].strftime("%d.%m")))
                names.append(d["created"].strftime("%d.%m"))
                nums += [d["id"], d["total"]]
            elif d["why"] == "changed":
                out.append("Ждёт «да»: заказ №{} поменяли, теперь он на {} — пока не подтвердят, "
                           "в пути его не считаю.".format(d["id"], fmt_auto(d["total"])))
                nums += [d["id"], d["total"]]
            else:
                out.append("Ждёт «да»: заказ №{} на {}, {} дн. без решения — пока не подтвердят, "
                           "в пути его не считаю.".format(d["id"], fmt_auto(d["total"]), d["age"]))
                nums += [d["id"], d["total"], d["age"]]
            eslatma.append({"id": d["id"], "fp": d["fp"]})
        rest = len(w["drafts"]) - len(pora)
        if pora and rest:
            kogda = (DNI_RU[kun] if kun is not None else
                     "не реже раза в {} дн.".format(maks) if maks else "когда они поменяются")
            out.append("Ещё {} {} без изменений — напомню {}.".format(
                rest, plural(rest, "черновик", "черновика", "черновиков"), kogda))
            nums.append(rest)
            if kun is None and maks:
                nums.append(maks)
        if pora:
            out.append("Кнопка потерялась — скажите номер, пришлю карточку заново.")
    ok = [o for o in w["orders"] if not (o["late"] or o["risk"])]
    if ok:
        total = sum((o["left_sum"] for o in ok), ZERO)
        out.append("Едут {} {} на {} — успевают.".format(
            len(ok), plural(len(ok), "заказ", "заказа", "заказов"), fmt_auto(total)))
        nums += [len(ok), total]
    for o in w["at_risk"]:
        head = "№{} от {}".format(o["id"], o["supplier"])
        if o["late"]:
            head += " опаздывает на {} дн.".format(o["late"])
            nums.append(o["late"])
        else:
            dd = o["expected"].strftime("%d.%m")
            head += " придёт {}".format(dd)
            names.append(dd)                      # дата, а не посчитанное число
        nums.append(o["id"])
        out.append(head)
        for r in o["risk"]:
            out.append("   {} кончится через {} дн., а ждать ещё {} дн.: {}.".format(
                r["name"], r["days_left"], o["horizon"], r["reason"]))
            names.append(r["name"])
            nums += [r["days_left"], o["horizon"], r["extra_qty"]]
            if r["alternative"]:
                nums.append(r["alternative"].get("lead_days"))
    if w["at_risk"]:
        out.append("Фикрим: спросить у поставщика новую дату и отметить её "
                   "(zakaz eta), а недостающее докупить сейчас — решает человек.")
    return Report(title="Где заказы", text="\n".join(out),
                  numbers=[money(x) for x in nums if x is not None], names=names,
                  rows=w["at_risk"], extra={"eslatma": eslatma})


def itog(db_path: str, today: Optional[date] = None):
    """Вечерний итог дня: что подтвердили и отклонили, что пришло, что ждёт «да».

    Importers: scripts/raspisanie.py. Пустой день без черновиков — пустой
    текст, и в группу ничего не уходит. Числа — для render/verify.py.
    """
    from .analyze import Report, fmt_auto
    day = (today or date.today()).isoformat()
    con = _ro(db_path)
    try:
        if not _has(con, "orders"):
            return Report(title="Итог дня", text="")
        ok_n, ok_sum = con.execute(
            "SELECT COUNT(*), COALESCE(SUM(total_uzs),0) FROM orders "
            "WHERE substr(approved_at,1,10)=?", (day,)).fetchone()
        came = con.execute("SELECT COUNT(*) FROM orders WHERE received_date=?",
                           (day,)).fetchone()[0]
        no = 0
        if _has(con, "order_events"):
            no = con.execute("SELECT COUNT(DISTINCT order_id) FROM order_events "
                             "WHERE status='rejected' AND substr(ts,1,10)=?",
                             (day,)).fetchone()[0]
        wait_n, wait_sum = con.execute(
            "SELECT COUNT(*), COALESCE(SUM(total_uzs),0) FROM orders "
            "WHERE status='draft'").fetchone()
        # Черновики, которые сегодня записали или поправили (шаг draft в
        # журнале) — это тоже «что-то поменялось» за день.
        touched = 0
        if _has(con, "order_events"):
            touched = con.execute(
                "SELECT COUNT(DISTINCT e.order_id) FROM order_events e JOIN orders o ON o.id = e.order_id "
                "WHERE e.status='draft' AND o.status='draft' AND substr(e.ts,1,10)=?",
                (day,)).fetchone()[0]
    finally:
        con.close()
    # 24.11: «За день решений по заказам не было. Ждут «да»: 3 заказа…» шло
    # каждый вечер 26 дней подряд. За день ничего не поменялось — молчим:
    # о черновиках утром сказал мажлис (report, drafts="reminder").
    if not (ok_n or no or came or touched):
        return Report(title="Итог дня", text="")

    def zak(n):
        return "{} {}".format(n, plural(n, "заказ", "заказа", "заказов"))

    def na(v):
        # у заказа без цены закупки сумма 0 — не «на 0 сум», а без суммы
        return " на {}".format(fmt_auto(money(v))) if money(v) > 0 else ""

    out: List[str] = []
    nums: List = []
    if ok_n:
        out.append("Сегодня подтвердили {}{}.".format(zak(ok_n), na(ok_sum)))
        nums += [ok_n, ok_sum]
    if no:
        out.append("Отклонили {}.".format(zak(no)))
        nums.append(no)
    if came:
        out.append("Пришло {}.".format(zak(came)))
        nums.append(came)
    if wait_n:
        out.append("Ждут «да»: {}{}. Пока не подтвердят, товар не едет.".format(
            zak(wait_n), na(wait_sum)))
        nums += [wait_n, wait_sum]
    if out and not (ok_n or no or came):
        out.insert(0, "За день решений по заказам не было.")
    if wait_n:
        out.append("Фикрим: посмотреть черновики завтра с утра — решает человек.")
    return Report(title="Итог дня", text="\n".join(out),
                  numbers=[money(x) for x in nums])
