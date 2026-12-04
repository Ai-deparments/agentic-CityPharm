"""What lies under a number on the procurement pages and the home page (GET /api/taminot/drill/<kind>?key=): a product,
a supplier, a branch, a day of sales, or one of the big numbers taken apart into its rows. Every number here is
counted on the server, from the same snapshot and with the same rules as the engine's pages (taminot/: its own rows
where it has them, its queries and windows where it does not), so a total under a tile is the tile. Read only: the
snapshot is opened read-only.

The answer is laid out for one generic panel: a title, an optional total and blocks (facts, tables, day columns), each
row that leads further carrying `_open` = {kind, key}. Labels come in the page's language (uz or ru)."""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from . import taminot as base

LABELS = {
    "item": ("Tovar", "Товар"), "supplier": ("Yetkazib beruvchi", "Поставщик"), "branch": ("Filial", "Филиал"),
    "day": ("Kun savdosi", "Продажи за день"), "kpi": ("Raqam tarkibi", "Из чего сложено число"),
    "stock": ("Qoldiq", "Остаток"), "stock_money": ("Qoldiq pulda", "Остаток в деньгах"),
    "sold30": ("Sotildi, 30 kun", "Продано за 30 дн."), "rev30": ("Tushum, 30 kun", "Выручка за 30 дн."),
    "profit30": ("Foyda, 30 kun", "Прибыль за 30 дн."), "abc": ("ABC sinfi", "Класс ABC"),
    "forecast": ("Prognoz, kuniga", "Прогноз в день"), "avg30": ("Oʻrtacha kuniga (30 kun)", "В среднем в день (30 дн.)"),
    "days_left": ("Necha kunga yetadi", "Хватит на дней"), "order_qty": ("Buyurtma qilish", "Заказать"),
    "order_sum": ("Buyurtma summasi", "Сумма заказа"), "lost": ("Buyurtmasiz yoʻqotamiz", "Потеряем без заказа"),
    "order_by": ("Qachongacha buyurtma", "Заказать до"), "no_order": ("Hozir buyurtma shart emas", "Сейчас заказывать не нужно"),
    "dead_days": ("Harakatsiz, kun", "Без движения, дней"),
    "by_branch": ("Filiallar boʻyicha", "По филиалам"), "sales_60": ("Kunlik savdo, 60 kun", "Продажи по дням, 60 дней"),
    "suppliers_prices": ("Yetkazib beruvchilar va narxlar", "Поставщики и цены"),
    "purchases": ("Xaridlar tarixi", "История закупок"), "branch_col": ("Filial", "Филиал"),
    "qty": ("Soni", "Кол-во"), "sum": ("Summa", "Сумма"), "price": ("Narx", "Цена"), "date": ("Sana", "Дата"),
    "last_price": ("Oxirgi narx", "Последняя цена"), "min_price": ("Eng arzon xarid", "Самая низкая закупка"),
    "times": ("Necha marta", "Раз"), "last_date": ("Oxirgi xarid", "Последняя закупка"),
    "over_best": ("Eng arzon narxdan farq", "Дороже лучшей цены"), "product": ("Tovar", "Товар"),
    "bought": ("Sotib olingan (yil)", "Куплено (год)"), "deliveries": ("Yetkazishlar", "Поставок"),
    "items_n": ("Tovar turlari", "Позиций"), "share": ("Ulush, %", "Доля, %"), "we_owe": ("Bizning qarzimiz", "Мы должны"),
    "they_owe": ("Ular bizga qarz", "Должны нам"), "items_prices": ("Tovarlar, narxlar va ortiqcha toʻlov", "Товары, цены и переплата"),
    "our_price": ("Bu yetkazib beruvchida", "У этого поставщика"), "best_other": ("Boshqada eng arzon", "Дешевле всего у других"),
    "who_cheaper": ("Kimda arzon", "У кого"), "diff_pct": ("Farq, %", "Разница, %"),
    "debts": ("Qarz hujjatlari", "Документы долга"), "doc": ("Hujjat", "Документ"), "paid": ("Toʻlangan", "Оплачено"),
    "left": ("Qoldi", "Осталось"), "days": ("Kun", "Дней"), "why": ("Sabab", "Почему"),
    "pay_due": ("Toʻlov muddatlari", "Сроки оплаты"), "dearer": ("Oldingidan qimmat xaridlar", "Закупки дороже прошлых"),
    "prev": ("Oldingi narx", "Прошлая цена"), "extra": ("Ortiqcha toʻlov", "Переплата"),
    "delivery_hist": ("Yetkazishlar tarixi", "История поставок"), "positions": ("Pozitsiya", "Позиций"),
    "per_day": ("Kuniga", "В день"), "out": ("Tugagan (talab bor)", "Кончилось при спросе"),
    "dead_n": ("Harakatsiz pozitsiya", "Позиций без движения"), "dead_sum": ("Harakatsiz pulda", "Без движения в деньгах"),
    "top_items": ("Eng koʻp sotilgan tovarlar, 30 kun", "Больше всего продано, 30 дней"),
    "deficit": ("Tugagan, lekin soʻraladigan", "Кончилось, а спрос есть"),
    "dead_list": ("60 kun sotilmagan tovar", "Не продавалось 60 дней"), "category": ("Turkum", "Категория"),
    "revenue": ("Tushum", "Выручка"), "checks": ("Cheklar", "Чеков"), "units": ("Dona", "Штук"),
    "by_item": ("Tovarlar boʻyicha", "По товарам"), "total": ("Jami", "Итого"),
    "rows_of": ("Shu raqamni tashkil etgan qatorlar", "Строки, из которых сложено число"),
    "net": ("Sof qarz", "Чистый долг"), "warehouse": ("Ombor (doʻkon emas)", "Склад, не магазин"),
    "money": ("Pulda", "В деньгах"), "arrived": ("Kelgan", "Пришёл"), "unit": ("Oʻlchov", "Ед."),
    "now_rows": ("Tugayotgan tovarlar (bugun buyurtma)", "Кончаются (заказать сегодня)"),
    "soon_rows": ("Yaqin kunlarda tugaydi", "Кончатся в ближайшие дни"),
    "order_rows": ("Buyurtma roʻyxati", "Список заказа"), "stock_items": ("Qoldiq pulda eng katta tovarlar", "Товары с самым большим остатком в деньгах"),
    "catalog": ("Katalogdagi tovarlar", "Товаров в каталоге"), "suppliers_debt": ("Yetkazib beruvchilar boʻyicha", "По поставщикам"),
    "no_rows": ("Qator yoʻq", "Строк нет"),
}


class Ctx:
    def __init__(self, lang: str, state):
        self.lang = lang
        self.m, self.n = state._m, state._n
        self.D = lambda iso, short=False: state._date_ru(iso, short, lang)

    def t(self, key: str) -> str:
        uz, ru = LABELS[key]
        return uz if self.lang == "uz" else ru

    def cols(self, *spec) -> List[Dict[str, Any]]:
        """("name", "product") or ("sum", "sum", True): a column's key, its label's key, whether it is a number."""
        return [{"key": s[0], "label": self.t(s[1]), **({"num": True} if len(s) > 2 and s[2] else {})} for s in spec]


def _connect(db: Path) -> sqlite3.Connection:
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    return con


def _in(values: List[Any]) -> str:
    return ",".join("?" * len(values))


def _days(start: str, end: str) -> List[str]:
    """Every day in [start, end)."""
    a, b = date.fromisoformat(start), date.fromisoformat(end)
    return [(a + timedelta(days=i)).isoformat() for i in range((b - a).days)]


def _bars(c: Ctx, rows: Dict[str, Any], start: str, end: str) -> List[Dict[str, Any]]:
    """A column per day of [start, end), a day without sales as 0: the days the snapshot holds."""
    return [{"date": c.D(d, True), "iso": d, "revenue": c.m(rows.get(d) or 0)} for d in _days(start, end)]


def _by_name(rows: List[Dict[str, Any]], name: str, key: str = "name") -> Optional[Dict[str, Any]]:
    return next((r for r in rows if r.get(key) == name), None)


def _rows(part: Any, key: str = "rows") -> List[Dict[str, Any]]:
    found = part.get(key) if isinstance(part, dict) else None
    return found if isinstance(found, list) else []


def _open(kind: str, key: Any) -> Dict[str, str]:
    return {"kind": kind, "key": str(key)}


def _with_item(rows: List[Dict[str, Any]], field: str = "name") -> List[Dict[str, Any]]:
    return [{**r, "_open": _open("item", r[field])} for r in rows if r.get(field)]


# ------------------------------------------------------------------ a product
def item(c: Ctx, con, q, full, name: str) -> Dict[str, Any]:
    keys = [r[0] for r in con.execute(f"SELECT DISTINCT {q.MERGE_KEY} FROM items i WHERE i.name_raw = ?", (name,))]
    if not keys:
        raise base.TaminotError("not found", 404)
    ids = [r[0] for r in con.execute(f"SELECT i.id FROM items i WHERE {q.MERGE_KEY} IN ({_in(keys)})", keys)]
    info = con.execute(f"SELECT MAX(unit) unit, MAX(category) cat FROM items WHERE id IN ({_in(ids)})", ids).fetchone()
    stock_date = q.latest_stock_date(con)
    s30, end = q.window(con, 30)
    s60, _ = q.window(con, 60)

    stock = {r["id"]: r for r in con.execute(
        f"""SELECT st.id, st.name, SUM(s.qty) qty, SUM(s.qty * COALESCE(s.cost_price, 0)) money
            FROM stock_snapshots s JOIN stores st ON st.id = s.store_id
            WHERE s.snapshot_date = ? AND s.item_id IN ({_in(ids)}) GROUP BY st.id""", [stock_date, *ids])}
    sold = {r["store_id"]: r for r in con.execute(
        f"""SELECT store_id, SUM(qty) qty, SUM(total) rev FROM sales
            WHERE item_id IN ({_in(ids)}) AND sale_date >= ? AND sale_date < ? GROUP BY store_id""", [*ids, s30, end])}
    stores = {r["id"]: r["name"] for r in con.execute("SELECT id, name FROM stores ORDER BY name")}
    branch_rows = []
    for sid, sname in stores.items():
        st, sl = stock.get(sid), sold.get(sid)
        if not st and not sl:
            continue
        branch_rows.append({"name": sname, "stock": c.n(max(st["qty"], 0) if st else 0),
                            "stock_money": c.m(max(st["money"], 0) if st else 0),
                            "sold30": c.n(sl["qty"] if sl else 0), "rev30": c.m(sl["rev"] if sl else 0),
                            "_open": _open("branch", sid)})
    total_stock = sum(max(r["qty"], 0) for r in stock.values())
    total_money = sum(max(r["money"], 0) for r in stock.values())
    sold30 = sum(r["qty"] or 0 for r in sold.values())
    rev30 = sum(r["rev"] or 0 for r in sold.values())

    daily = {r["d"]: r["v"] for r in con.execute(
        f"""SELECT sale_date d, SUM(total) v FROM sales WHERE item_id IN ({_in(ids)})
            AND sale_date >= ? AND sale_date < ? GROUP BY sale_date""", [*ids, s60, end])}

    buys = [dict(r) for r in con.execute(
        f"""SELECT p.purchase_date d, p.supplier_id sid, sp.name supplier, p.qty, p.price_uzs price
            FROM purchases p JOIN suppliers sp ON sp.id = p.supplier_id
            WHERE p.item_id IN ({_in(ids)}) ORDER BY p.purchase_date DESC, p.id DESC""", ids)]
    per: Dict[str, Dict[str, Any]] = {}
    for b in buys:                                           # newest first: the first seen is the last price
        s = per.setdefault(b["sid"], {"supplier": b["supplier"], "last": b["price"], "last_date": b["d"],
                                      "min": b["price"], "n": 0, "qty": 0.0, "sum": 0.0})
        s["min"] = min(s["min"], b["price"])
        s["n"] += 1
        s["qty"] += b["qty"]
        s["sum"] += b["qty"] * b["price"]
    best = min((s["last"] for s in per.values()), default=None)
    sup_rows = [{"supplier": s["supplier"], "last_price": c.m(s["last"]), "last_date": c.D(s["last_date"]),
                 "min_price": c.m(s["min"]), "times": s["n"], "qty": c.n(s["qty"]), "sum": c.m(s["sum"]),
                 "over_best": c.m(s["last"] - best) if best is not None else c.m(0),
                 "_open": _open("supplier", s["supplier"])}
                for s in sorted(per.values(), key=lambda s: s["last"])]
    hist = [{"date": c.D(b["d"]), "supplier": b["supplier"], "qty": c.n(b["qty"]), "price": c.m(b["price"]),
             "sum": c.m(b["qty"] * b["price"]), "_open": _open("supplier", b["supplier"])} for b in buys[:20]]

    order = _by_name(_rows(full.get("order")), name)
    soon = _by_name(_rows((full.get("bugun") or {}).get("soon")), name)
    abc = _by_name(_rows(full.get("abc")), name)
    dead = _by_name(_rows(full.get("dead")), name)
    facts = [
        {"label": c.t("stock"), "value": c.n(total_stock)},
        {"label": c.t("stock_money"), "value": c.m(total_money)},
        {"label": c.t("sold30"), "value": c.n(sold30)},
        {"label": c.t("rev30"), "value": c.m(rev30)},
    ]
    if abc:
        facts.append({"label": c.t("abc"), "value": abc["cls"]})
    if order:
        facts += [
            {"label": c.t("forecast"), "value": order["daily"]},
            {"label": c.t("days_left"), "value": order["days_left"], "tone": "bad"},
            {"label": c.t("order_qty"), "value": order["order_qty"], "tone": "good"},
            {"label": c.t("order_sum"), "value": order["cost_total"]},
            {"label": c.t("lost"), "value": order["lost_profit"], "tone": "bad"},
        ]
    else:
        avg = sold30 / 30
        facts += [{"label": c.t("avg30"), "value": c.n(avg, 2)},
                  {"label": c.t("days_left"), "value": c.n(total_stock / avg) if avg > 0 else c.n(None)}]
        if soon:
            facts.append({"label": c.t("order_by"), "value": soon.get("order_by") or "—", "tone": "bad"})
        else:
            facts.append({"label": c.t("order_qty"), "value": c.t("no_order")})
    if dead:
        facts.append({"label": c.t("dead_days"), "value": dead.get("days"), "tone": "bad"})

    return {
        "title": name, "subtitle": " · ".join(x for x in (c.t("item"), info["cat"], info["unit"]) if x),
        "blocks": [
            {"type": "facts", "items": facts},
            {"type": "table", "title": c.t("by_branch"), "rows": branch_rows,
             "cols": c.cols(("name", "branch_col"), ("stock", "stock", 1), ("stock_money", "stock_money", 1),
                            ("sold30", "sold30", 1), ("rev30", "rev30", 1))},
            {"type": "bars", "title": c.t("sales_60"), "points": _bars(c, daily, s60, end)},
            {"type": "table", "title": c.t("suppliers_prices"), "rows": sup_rows,
             "cols": c.cols(("supplier", "supplier"), ("last_price", "last_price", 1), ("over_best", "over_best", 1),
                            ("min_price", "min_price", 1), ("times", "times", 1), ("last_date", "last_date"))},
            {"type": "table", "title": c.t("purchases"), "rows": hist,
             "cols": c.cols(("date", "date"), ("supplier", "supplier"), ("qty", "qty", 1), ("price", "price", 1),
                            ("sum", "sum", 1))},
        ],
    }


# ------------------------------------------------------------------ a supplier
def supplier(c: Ctx, con, q, full, name: str) -> Dict[str, Any]:
    row = con.execute("SELECT id, name, deferral_days FROM suppliers WHERE name = ?", (name,)).fetchone()
    if not row:
        raise base.TaminotError("not found", 404)
    sid = row["id"]
    head = _by_name(_rows(full.get("postavshiki")), name) or {}
    net = _by_name((full.get("dolgi") or {}).get("by_supplier") or [], name, "supplier") or {}
    facts = [{"label": c.t("bought"), "value": head.get("bought")},
             {"label": c.t("deliveries"), "value": head.get("deliveries")},
             {"label": c.t("items_n"), "value": head.get("items")},
             {"label": c.t("last_date"), "value": head.get("last_date")},
             {"label": c.t("share"), "value": head.get("share")},
             {"label": c.t("we_owe"), "value": net.get("we") or head.get("unpaid"), "tone": "bad"},
             {"label": c.t("they_owe"), "value": net.get("they") or head.get("owes_us"), "tone": "good"}]
    facts = [f for f in facts if f["value"] is not None]

    mine: Dict[str, Dict[str, Any]] = {}
    for r in con.execute(
            f"""SELECT {q.MERGE_KEY} k, i.name_raw name, p.qty, p.price_uzs price, p.purchase_date d
                FROM purchases p JOIN items i ON i.id = p.item_id WHERE p.supplier_id = ?
                ORDER BY p.purchase_date DESC, p.id DESC""", (sid,)):
        s = mine.setdefault(r["k"], {"name": r["name"], "last": r["price"], "last_date": r["d"], "qty": 0.0, "sum": 0.0})
        s["qty"] += r["qty"]
        s["sum"] += r["qty"] * r["price"]
    others: Dict[str, Dict[str, Any]] = {}                  # each other supplier's last price for the same products
    if mine:
        keys = list(mine)
        seen = set()
        for r in con.execute(
                f"""SELECT {q.MERGE_KEY} k, sp.name supplier, p.supplier_id sid, p.price_uzs price
                    FROM purchases p JOIN items i ON i.id = p.item_id JOIN suppliers sp ON sp.id = p.supplier_id
                    WHERE p.supplier_id <> ? AND {q.MERGE_KEY} IN ({_in(keys)})
                    ORDER BY p.purchase_date DESC, p.id DESC""", [sid, *keys]):
            if (r["k"], r["sid"]) in seen:
                continue
            seen.add((r["k"], r["sid"]))
            best = others.get(r["k"])
            if best is None or r["price"] < best["price"]:
                others[r["k"]] = {"price": r["price"], "supplier": r["supplier"]}
    item_rows = []
    for k, s in sorted(mine.items(), key=lambda kv: -kv[1]["sum"]):
        o = others.get(k)
        diff = (s["last"] - o["price"]) / o["price"] * 100 if o and o["price"] else None
        item_rows.append({"name": s["name"], "qty": c.n(s["qty"]), "sum": c.m(s["sum"]), "our_price": c.m(s["last"]),
                          "best_other": c.m(o["price"]) if o else c.m(None), "who_cheaper": o["supplier"] if o else "—",
                          "diff_pct": c.n(diff) if diff is not None else c.n(None), "_open": _open("item", s["name"])})

    debts = [r for r in _rows(full.get("dolgi")) if r.get("supplier") == name]
    due = []
    for g in (full.get("tolov") or {}).get("groups") or []:
        due += [{**r, "group": g.get("title")} for r in _rows(g) if r.get("supplier") == name]
    dearer = _with_item([r for r in _rows(full.get("qimmat")) if r.get("supplier") == name])
    hist = [{"date": c.D(r["d"]), "positions": r["n"], "sum": c.m(r["s"])} for r in con.execute(
        """SELECT purchase_date d, COUNT(DISTINCT item_id) n, SUM(qty * price_uzs) s FROM purchases
           WHERE supplier_id = ? GROUP BY purchase_date ORDER BY purchase_date DESC LIMIT 40""", (sid,))]

    return {
        "title": name, "subtitle": c.t("supplier"),
        "blocks": [
            {"type": "facts", "items": facts},
            {"type": "table", "title": c.t("items_prices"), "rows": item_rows,
             "cols": c.cols(("name", "product"), ("our_price", "our_price", 1), ("best_other", "best_other", 1),
                            ("diff_pct", "diff_pct", 1), ("who_cheaper", "who_cheaper"), ("qty", "qty", 1), ("sum", "sum", 1))},
            {"type": "table", "title": c.t("debts"), "rows": debts,
             "cols": c.cols(("date", "date"), ("order", "doc"), ("sum", "sum", 1), ("paid", "paid", 1),
                            ("left", "left", 1), ("days", "days", 1), ("why_t", "why"))},
            {"type": "table", "title": c.t("pay_due"), "rows": due,
             "cols": c.cols(("group", "why"), ("date", "date"), ("doc", "doc"), ("sum", "sum", 1))},
            {"type": "table", "title": c.t("dearer"), "rows": dearer,
             "cols": c.cols(("name", "product"), ("prev", "prev", 1), ("last", "last_price", 1), ("pct", "diff_pct", 1),
                            ("extra", "extra", 1))},
            {"type": "table", "title": c.t("delivery_hist"), "rows": hist,
             "cols": c.cols(("date", "date"), ("positions", "positions", 1), ("sum", "sum", 1))},
        ],
    }


# ------------------------------------------------------------------ a branch
def branch(c: Ctx, con, q, full, sid: str) -> Dict[str, Any]:
    head = _by_name(_rows(full.get("filialy")), sid, "id")
    name_row = con.execute("SELECT name FROM stores WHERE id = ?", (sid,)).fetchone()
    if not name_row:
        raise base.TaminotError("not found", 404)
    head = head or {}
    s30, end = q.window(con, 30)
    s60, _ = q.window(con, 60)
    facts = [{"label": c.t("rev30"), "value": head.get("vyruchka")},
             {"label": c.t("profit30"), "value": head.get("pribyl")},
             {"label": c.t("per_day"), "value": head.get("v_den")},
             {"label": c.t("share"), "value": head.get("dolya")},
             {"label": c.t("stock_money"), "value": head.get("ostatok_sum")},
             {"label": c.t("positions"), "value": head.get("pozitsiy")},
             {"label": c.t("out"), "value": head.get("tugagan"), "tone": "bad"},
             {"label": c.t("dead_sum"), "value": head.get("mertvo_sum"), "tone": "bad"}]
    facts = [f for f in facts if f["value"] is not None]

    daily = {r["d"]: r["v"] for r in con.execute(
        "SELECT sale_date d, SUM(total) v FROM sales WHERE store_id = ? AND sale_date >= ? AND sale_date < ? GROUP BY sale_date",
        (sid, s60, end))}
    sold = {}
    for r in con.execute(
            f"""SELECT {q.MERGE_KEY} k, MAX(i.name_raw) name, SUM(s.qty) qty, SUM(s.total) rev, SUM(s.total - s.cost) profit
                FROM sales s LEFT JOIN items i ON i.id = s.item_id
                WHERE s.store_id = ? AND s.sale_date >= ? AND s.sale_date < ? GROUP BY k""", (sid, s30, end)):
        sold[r["k"]] = dict(r)
    top = [{"name": v["name"], "qty": c.n(v["qty"]), "rev": c.m(v["rev"]), "_open": _open("item", v["name"])}
           for v in sorted(sold.values(), key=lambda v: -(v["rev"] or 0))[:20] if v["name"]]

    ost = q.stock_by_item(con, store_id=sid)
    sold60 = {r[0] for r in con.execute(
        f"""SELECT DISTINCT {q.MERGE_KEY} FROM sales s LEFT JOIN items i ON i.id = s.item_id
            WHERE s.store_id = ? AND s.sale_date >= ? AND s.sale_date < ? AND s.qty > 0""", (sid, s60, end))}
    # the engine's own rules (pages._filialy): sold in 30 days with nothing left; on the shelf without a sale in 60
    deficit = [{"name": v["name"], "sold30": c.n(v["qty"]), "rev": c.m(v["rev"]), "_open": _open("item", v["name"])}
               for k, v in sold.items() if (v["qty"] or 0) > 0 and float((ost.get(k) or {}).get("qty") or 0) <= 0 and v["name"]]
    deficit.sort(key=lambda r: -(r["rev"]["raw"] or 0))
    warehouse = bool(head.get("sklad"))
    dead = [] if warehouse else sorted(
        ({"name": v["name"], "qty": c.n(float(v["qty"])), "money": c.m(float(v["qty"]) * float(v["cost"] or 0)),
          "_open": _open("item", v["name"])}
         for k, v in ost.items() if float(v["qty"]) > 0 and k not in sold60 and v.get("name")),
        key=lambda r: -(r["money"]["raw"] or 0))

    return {
        "title": name_row["name"], "subtitle": c.t("branch") + (" · " + c.t("warehouse") if warehouse else ""),
        "blocks": [
            {"type": "facts", "items": facts},
            {"type": "bars", "title": c.t("sales_60"), "points": _bars(c, daily, s60, end)},
            {"type": "table", "title": c.t("top_items"), "rows": top,
             "cols": c.cols(("name", "product"), ("qty", "qty", 1), ("rev", "revenue", 1))},
            {"type": "table", "title": c.t("deficit"), "rows": deficit,
             "cols": c.cols(("name", "product"), ("sold30", "sold30", 1), ("rev", "rev30", 1))},
            {"type": "table", "title": c.t("dead_list"), "rows": dead,
             "cols": c.cols(("name", "product"), ("qty", "stock", 1), ("money", "money", 1))},
        ],
    }


# ------------------------------------------------------------------ a day of sales
def day(c: Ctx, con, q, full, iso: str) -> Dict[str, Any]:
    try:
        iso = date.fromisoformat(iso).isoformat()
    except ValueError:
        raise base.TaminotError("not found", 404)
    tot = con.execute("SELECT SUM(total) v, SUM(qty) q FROM sales WHERE sale_date = ?",
                      (iso,)).fetchone()
    branches = [{"name": r["name"], "rev": c.m(r["v"]), "qty": c.n(r["q"]), "_open": _open("branch", r["id"])}
                for r in con.execute(
        """SELECT st.id, st.name, SUM(s.total) v, SUM(s.qty) q
           FROM sales s JOIN stores st ON st.id = s.store_id WHERE s.sale_date = ? GROUP BY st.id ORDER BY v DESC""", (iso,))]
    items = [{"name": r["name"], "qty": c.n(r["q"]), "rev": c.m(r["v"]), "_open": _open("item", r["name"])}
             for r in con.execute(
        f"""SELECT {q.MERGE_KEY} k, MAX(i.name_raw) name, SUM(s.qty) q, SUM(s.total) v
            FROM sales s LEFT JOIN items i ON i.id = s.item_id WHERE s.sale_date = ?
            GROUP BY k ORDER BY v DESC LIMIT 60""", (iso,)) if r["name"]]
    return {
        "title": c.D(iso), "subtitle": c.t("day"),
        "total": {"label": c.t("revenue"), "value": c.m(tot["v"] or 0)},
        "blocks": [
            {"type": "facts", "items": [{"label": c.t("revenue"), "value": c.m(tot["v"] or 0)},
                                        {"label": c.t("units"), "value": c.n(tot["q"] or 0)}]},
            {"type": "table", "title": c.t("by_branch"), "rows": branches,
             "cols": c.cols(("name", "branch_col"), ("rev", "revenue", 1), ("qty", "units", 1))},
            {"type": "table", "title": c.t("by_item"), "rows": items,
             "cols": c.cols(("name", "product"), ("qty", "units", 1), ("rev", "revenue", 1))},
        ],
    }


# ------------------------------------------------------------------ a big number taken apart
def kpi(c: Ctx, con, q, full, key: str) -> Dict[str, Any]:
    tiles = {k.get("id"): k for k in full.get("kpi") or []}
    bugun = full.get("bugun") or {}
    dolgi = full.get("dolgi") or {}
    order_cols = c.cols(("name", "product"), ("stock", "stock", 1), ("days_left", "days_left", 1),
                        ("order_qty", "order_qty", 1), ("cost_total", "order_sum", 1), ("lost_profit", "lost", 1))
    branch_rows = [{**r, "_open": _open("branch", r["id"])} for r in _rows(full.get("filialy"))]

    def tile(tid: str) -> Dict[str, Any]:
        k = tiles.get(tid) or {}
        return {"label": k.get("label") or "", "value": k.get("v")}

    if key in ("ending", "order_today", "lost"):
        title, total = tile(key)["label"], tile(key)
        blocks = [{"type": "table", "title": c.t("order_rows"), "rows": _with_item(_rows(full.get("order"))), "cols": order_cols}]
    elif key == "runout":
        now = bugun.get("now") or {}
        title, total = c.t("now_rows"), {"label": c.t("order_sum"), "value": now.get("total")}
        blocks = [{"type": "table", "title": c.t("now_rows"), "rows": _with_item(_rows(full.get("order"))), "cols": order_cols}]
    elif key == "soon":
        soon = bugun.get("soon") or {}
        title, total = c.t("soon_rows"), {"label": c.t("total"), "value": c.n(soon.get("count"), 0)}
        blocks = [{"type": "table", "title": c.t("soon_rows"), "rows": _with_item(_rows(soon, "all") or _rows(soon)),
                   "cols": c.cols(("name", "product"), ("days_left", "days_left", 1), ("order_by", "order_by"))}]
    elif key == "dead":
        dead = full.get("dead") or {}
        title, total = tile("dead")["label"], tile("dead")
        rows = [{**r, "_open": _open("item", r["name"])} for r in _rows(dead) if r.get("name")]
        blocks = [{"type": "table", "title": c.t("rows_of"), "rows": rows,
                   "cols": c.cols(("name", "product"), ("cat", "category"), ("supplier", "supplier"), ("qty", "qty", 1),
                                  ("money", "money", 1), ("days", "days", 1)),
                   "links": {"supplier": "supplier"}}]
    elif key in ("revenue30", "profit30"):
        s30, end = q.window(con, 30)
        title, total = tile(key)["label"], tile(key)
        items = [{"name": r["name"], "qty": c.n(r["q"]), "rev": c.m(r["v"]),
                  "profit": c.m(r["p"]) if r["nc"] == r["n"] else c.m(None), "_open": _open("item", r["name"])}
                 for r in con.execute(
            f"""SELECT {q.MERGE_KEY} k, MAX(i.name_raw) name, SUM(s.qty) q, SUM(s.total) v, SUM(s.total - s.cost) p,
                       COUNT(s.cost) nc, COUNT(*) n
                FROM sales s LEFT JOIN items i ON i.id = s.item_id WHERE s.sale_date >= ? AND s.sale_date < ?
                GROUP BY k ORDER BY {'v' if key == 'revenue30' else 'p'} DESC LIMIT 60""", (s30, end)) if r["name"]]
        blocks = [{"type": "table", "title": c.t("by_branch"), "rows": branch_rows,
                   "cols": c.cols(("name", "branch_col"), ("vyruchka", "rev30", 1), ("pribyl", "profit30", 1), ("dolya", "share", 1))},
                  {"type": "table", "title": c.t("top_items"), "rows": items,
                   "cols": c.cols(("name", "product"), ("qty", "qty", 1), ("rev", "revenue", 1), ("profit", "profit30", 1))}]
    elif key in ("stock_money", "catalog"):
        title, total = tile(key)["label"], tile(key)
        ost = q.stock_by_item(con)
        items = sorted(({"name": v["name"], "qty": c.n(float(v["qty"])),
                         "money": c.m(float(v["qty"]) * float(v["cost"] or 0)), "_open": _open("item", v["name"])}
                        for v in ost.values() if float(v["qty"]) > 0 and v.get("name")),
                       key=lambda r: -(r["money"]["raw"] or 0))
        blocks = [{"type": "table", "title": c.t("by_branch"), "rows": branch_rows,
                   "cols": c.cols(("name", "branch_col"), ("ostatok_sum", "stock_money", 1), ("pozitsiy", "positions", 1))},
                  {"type": "table", "title": c.t("stock_items"), "rows": items,
                   "cols": c.cols(("name", "product"), ("qty", "stock", 1), ("money", "money", 1))}]
    elif key in ("debt", "owed"):
        side = "they" if key == "owed" else "we"
        rows = [{**r, "_open": _open("supplier", r["supplier"])} for r in dolgi.get("by_supplier") or []
                if r.get("side") == side]                      # the total is each side's net: what we owe less what they owe
        title = c.t("they_owe" if key == "owed" else "we_owe")
        total = {"label": title, "value": dolgi.get("owed_total" if key == "owed" else "unpaid_total")}
        blocks = [{"type": "table", "title": c.t("suppliers_debt"), "rows": rows,
                   "cols": c.cols(("supplier", "supplier"), ("net", "net", 1), ("we", "we_owe", 1), ("they", "they_owe", 1))}]
    elif key.startswith("pay-"):                               # a group of what is due to be paid (overdue, this week…)
        group = next((g for g in (full.get("tolov") or {}).get("groups") or [] if f"pay-{g.get('key')}" == key), None)
        if not group:
            raise base.TaminotError("not found", 404)
        title, total = str(group.get("title") or ""), {"label": str(group.get("title") or ""), "value": group.get("sum")}
        blocks = [{"type": "table", "title": c.t("rows_of"), "rows": [{**r, "_open": _open("supplier", r["supplier"])}
                                                                    for r in _rows(group) if r.get("supplier")],
                   "cols": c.cols(("date", "date"), ("supplier", "supplier"), ("doc", "doc"), ("sum", "sum", 1))}]
    elif key == "price":
        qimmat = full.get("qimmat") or {}
        rows = _with_item(_rows(qimmat))
        title = c.t("dearer")
        total = {"label": c.t("extra"), "value": c.m(sum((r.get("extra") or {}).get("raw") or 0 for r in rows))}
        blocks = [{"type": "table", "title": c.t("rows_of"), "rows": rows, "links": {"supplier": "supplier"},
                   "cols": c.cols(("name", "product"), ("supplier", "supplier"), ("prev", "prev", 1), ("last", "last_price", 1),
                                  ("pct", "diff_pct", 1), ("extra", "extra", 1))}]
    else:
        raise base.TaminotError("not found", 404)
    return {"title": title, "subtitle": c.t("kpi"), "total": total, "blocks": blocks}


KINDS: Dict[str, Callable] = {"item": item, "supplier": supplier, "branch": branch, "day": day, "kpi": kpi}


def drill(company_dir: Path, kind: str, key: str, lang: str) -> Dict[str, Any]:
    if kind not in KINDS:
        raise base.TaminotError("not found", 404)
    key = (key or "").strip()[:300]
    if not key:
        raise base.TaminotError("key", 400)
    lang = "uz" if lang == "uz" else "ru"
    full = base.engine_answer(company_dir, lang)
    state = base._engine()
    from taminot.db import queries as q
    con = _connect(base.snapshot(company_dir))
    try:
        out = KINDS[kind](Ctx(lang, state), con, q, full, key)
    finally:
        con.close()
    out.update({"kind": kind, "key": key, "freshness": full.get("freshness"), "meta": full.get("meta")})
    return state._uz_fmt(out) if lang == "uz" else out
