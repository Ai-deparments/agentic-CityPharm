"""Чтение из базы в структуры расчётного ядра.

Здесь живёт весь SQL. Ядро про базу не знает и знать не должно: его
функции принимают числа и списки, а не курсоры. Поэтому ядро
тестируется без базы, а база меняется без переписывания формул.

ДВА МЕСТА, ГДЕ ЛЕГКО ПОСЧИТАТЬ НЕВЕРНО.

1. Дубли строк остатка. Один товар на одном складе встречается в
   отчёте Billz несколько раз: 527 строк против 463 уникальных пар
   «склад-товар». Количества надо складывать, иначе остаток занижен.

2. Дубли КАРТОЧЕК. Тот же товар заведён под разными product_id:
   25 артикулов имеют по несколько карточек, 20 названий повторяются.
   Пример с живых данных: Nurofen Grip 3 Sunset, артикул MGS2403 —
   карточка A с остатком 3 и нулём продаж, карточка B с остатком 3 и
   восемью продажами. Если группировать по product_id, один товар
   одновременно попадает и в «срочно заказать» (видно 3 штуки вместо
   6), и в «мёртвый сток» (карточка A «не продавалась ни разу»).

   Поэтому товары склеиваются по артикулу, а при его отсутствии — по
   нормализованному имени. Найдено агентом 17.10.2026 при проверке
   отчётов.

3. Неполный день. Выгрузка идёт посреди дня, и продажи дня выгрузки
   в базе неполные. Окно продаж поэтому заканчивается ДО него:
   [день снимка − N, день снимка) — ровно N полных дней. Раньше в
   «30 дней» попадал 31 день, из них последний обрезанный.
"""
from __future__ import annotations

import sqlite3
from datetime import date, timedelta
from decimal import Decimal
from typing import Dict, List, Optional, Set, Tuple

from ..core.abc import ItemStat
from ..core.money import ZERO, money


# Выражение ключа склейки: артикул, иначе нормализованное имя,
# иначе сам id. Используется и в остатках, и в продажах, чтобы обе
# стороны расчёта сходились по одному и тому же товару.
#
# Артикул склеивает, только если он у всех карточек одного товара.
# В учёте бывает один артикул у разных товаров (имена у всех разные),
# и склейка по нему складывала остатки и продажи разных вещей в одну
# строку. Такой артикул ничего не говорит — склеиваем по имени.
# Найдено на живой базе другой установки 24.10.2026.
MERGE_KEY = ("COALESCE(CASE WHEN NULLIF(i.article,'') IS NOT NULL AND NOT EXISTS ("
             "SELECT 1 FROM items j WHERE j.article = i.article AND j.name_key <> i.name_key) "
             "THEN i.article END, NULLIF(i.name_key,''), i.id)")


def connect(db_path: str) -> sqlite3.Connection:
    con = sqlite3.connect(db_path)
    con.row_factory = sqlite3.Row
    return con


def latest_stock_date(con: sqlite3.Connection) -> Optional[str]:
    row = con.execute("SELECT MAX(snapshot_date) AS d FROM stock_snapshots").fetchone()
    return row["d"] if row else None


def asof_date(con: sqlite3.Connection) -> str:
    """День, на который считаем: день последнего снимка остатков.

    Остаток — на момент выгрузки, и продажи надо брать до того же дня,
    а не до сегодняшнего: иначе при несвежей выгрузке окно уезжает в
    дни, по которым данных ещё нет, и спрос занижается.
    """
    return latest_stock_date(con) or date.today().isoformat()


def window(con: sqlite3.Connection, days: int,
           end: Optional[str] = None) -> Tuple[str, str]:
    """Окно продаж [start, end): ровно days полных дней перед end.

    end не входит в окно. По умолчанию это день
    выгрузки: его продажи неполные (см. пункт 3 в шапке модуля).
    """
    end = end or asof_date(con)
    start = (date.fromisoformat(end) - timedelta(days=days)).isoformat()
    return start, end


def _has(con: sqlite3.Connection, table: str) -> bool:
    return con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
                       (table,)).fetchone() is not None


def services(con: sqlite3.Connection) -> Set[str]:
    """Карточки услуг (доставка и т.п.), ключом склейки.

    Услуга продаётся, но на складе не лежит: заказывать её у поставщика
    и класть в мёртвый сток нельзя. Список — в настройке клиента
    services, в базу его кладёт выгрузка (таблица services).
    """
    if not _has(con, "services"):
        return set()
    return {r[0] for r in con.execute(
        "SELECT {key} FROM services v JOIN items i ON i.id = v.item_id".format(key=MERGE_KEY))}


def stock_by_item(con: sqlite3.Connection,
                  on_date: Optional[str] = None,
                  store_id: Optional[str] = None) -> Dict[str, Dict]:
    """Остаток по товарам на дату, со сложением дублирующих строк.

    Возвращает {ключ склейки: {qty, cost, price, name, unit, cards}}.

    Цена за штуку — средневзвешенная по количеству: (Σ кол-во × цена) /
    Σ кол-во по строкам, где есть и количество, и цена. Раньше бралось
    простое среднее цен строк, и партия в 1 штуку весила столько же,
    сколько партия в 500: остаток в деньгах выходил заметно выше суммы
    закупки в учёте (найдено 24.10.2026). Теперь кол-во × цена сходится
    с закупочной суммой.

    Считаем в Decimal по строкам, а не SUM/AVG в SQLite: там float.
    Услуги (services) не возвращаются — это не товар на складе.
    """
    on_date = on_date or latest_stock_date(con)
    if not on_date:
        return {}

    sql = """
        SELECT {key} AS id, s.item_id AS card, s.qty AS qty,
               s.cost_price AS cost, s.sell_price AS price,
               i.name_raw AS name, i.unit AS unit
        FROM stock_snapshots s
        LEFT JOIN items i ON i.id = s.item_id
        WHERE s.snapshot_date = ?
    """.format(key=MERGE_KEY)
    params = [on_date]
    if store_id:
        sql += " AND s.store_id = ?"
        params.append(store_id)
    skip = services(con)

    acc: Dict[str, Dict] = {}
    for r in con.execute(sql, params):
        if r["id"] in skip:
            continue
        a = acc.setdefault(r["id"], {
            "qty": ZERO, "cost_sum": ZERO, "cost_qty": ZERO, "costs": [],
            "price_sum": ZERO, "price_qty": ZERO, "prices": [],
            "name": "", "unit": "", "cards": set()})
        qty, cost, price = money(r["qty"]), money(r["cost"]), money(r["price"])
        a["qty"] += qty
        a["cards"].add(r["card"])
        a["name"] = max(a["name"], r["name"] or "")
        a["unit"] = max(a["unit"], r["unit"] or "")
        if cost > ZERO:
            a["costs"].append(cost)
            if qty > ZERO:
                a["cost_sum"] += qty * cost
                a["cost_qty"] += qty
        if price > ZERO:
            a["prices"].append(price)
            if qty > ZERO:
                a["price_sum"] += qty * price
                a["price_qty"] += qty

    def per_unit(total: Decimal, units: Decimal, values: List[Decimal]) -> Decimal:
        if units > ZERO:
            return total / units
        # Весов нет (всё количество в минусе) — простое среднее цен.
        return sum(values, ZERO) / len(values) if values else ZERO

    out = {}
    for key, a in acc.items():
        out[key] = {
            "qty": a["qty"],
            "cost": per_unit(a["cost_sum"], a["cost_qty"], a["costs"]),
            "price": per_unit(a["price_sum"], a["price_qty"], a["prices"]),
            "name": a["name"],
            "unit": a["unit"] or "шт",
            "cards": len(a["cards"]) or 1,
        }
    return out


# Передача по себестоимости, записанная в учёте как продажа (разбор 02.12):
# 29.11 «Склад» — 10 777 шт на 4,67 млрд при прибыли 0,5%, 17.08 — 3 223 шт
# при 0,07%. Это не спрос: попав в окно 30 дней, такой день раздул заказ до
# 7,8 млрд по 70 позициям (30.11–02.12). Признак — точка-день, где больше
# OPT_MIN_SHT штук ушло с наценкой меньше OPT_MARJA. Розница (по 1–2 шт в
# чеке, наценка ~50%) и B2B с наценкой (30.11: 173 шт, ~10%) не задеваются.
OPT_MIN_SHT = 50
OPT_MARJA = 0.03


def opt_kunlar(con: sqlite3.Connection) -> List[Dict]:
    """Точки-дни «передача по себестоимости, а не продажа»."""
    out = []
    for r in con.execute("""
            SELECT s.store_id AS store_id, s.sale_date AS sale_date, SUM(s.qty) AS qty,
                   SUM(s.total) AS total, SUM(s.profit) AS profit, COUNT(s.profit) AS n_pr,
                   MAX(st.name) AS store
            FROM sales s LEFT JOIN stores st ON st.id = s.store_id
            GROUP BY s.store_id, s.sale_date
            HAVING SUM(s.qty) >= ?""", (OPT_MIN_SHT,)):
        total = r["total"] or 0
        if not r["n_pr"] or total <= 0:
            continue
        if (r["profit"] or 0) / total < OPT_MARJA:
            out.append(dict(r))
    return out


def opt_shart(con: sqlite3.Connection, alias: str = "s") -> Tuple[str, List[str]]:
    """SQL-условие «без передач по себестоимости» и его параметры."""
    days = opt_kunlar(con)
    if not days:
        return "1=1", []
    col = alias + "." if alias else ""
    return ("({c}store_id || '|' || {c}sale_date) NOT IN ({q})".format(
        c=col, q=",".join("?" * len(days))),
        ["{}|{}".format(d["store_id"], d["sale_date"]) for d in days])


def stock_for_order(con: sqlite3.Connection, days: int = 30,
                    end: Optional[str] = None) -> Dict[str, Dict]:
    """Остаток для расчёта заказа: stock_by_item + товары, которые кончились.

    Billz не отдаёт строку остатка для товара с нулём (проверено на
    снимках 02.12: 561 строка, ни одной с qty=0). Поэтому товар выпадал
    из «что заказать» ровно в тот день, когда кончался: Desview T12S
    12.11, Nurofen Milky Way 29.11 (главный агент сам нашёл и писал
    ответственному). Теперь товар, который продавался за days дней, а
    строки остатка у него нет, идёт в расчёт с остатком 0.

    Цена закупки — последний приход, иначе последняя известная
    себестоимость из старых снимков; цена продажи — средняя по
    продажам окна. Флаг konchilsya = True, чтобы отчёт мог это назвать.
    """
    out = stock_by_item(con)
    start, stop = window(con, days, end)
    skip = services(con)
    opt_sql, opt_args = opt_shart(con)
    sold = con.execute("""
        SELECT {key} AS id, MAX(i.name_raw) AS name, MAX(i.unit) AS unit,
               SUM(s.qty) AS qty, SUM(s.total) AS total
        FROM sales s LEFT JOIN items i ON i.id = s.item_id
        WHERE s.sale_date >= ? AND s.sale_date < ? AND s.qty > 0 AND {opt}
        GROUP BY {key}""".format(key=MERGE_KEY, opt=opt_sql), [start, stop] + opt_args).fetchall()
    missing = [r for r in sold if r["id"] not in out and r["id"] not in skip]
    if not missing:
        return out
    last = last_purchase_price(con)
    old_cost: Dict[str, Tuple[str, Decimal]] = {}
    for r in con.execute("""
            SELECT {key} AS id, s.snapshot_date AS d, s.cost_price AS c
            FROM stock_snapshots s LEFT JOIN items i ON i.id = s.item_id
            WHERE s.cost_price > 0""".format(key=MERGE_KEY)):
        if r["id"] not in old_cost or r["d"] > old_cost[r["id"]][0]:
            old_cost[r["id"]] = (r["d"], money(r["c"]))
    for r in missing:
        cost = last[r["id"]]["price"] if r["id"] in last else old_cost.get(r["id"], ("", ZERO))[1]
        qty_ = money(r["qty"])
        out[r["id"]] = {
            "qty": ZERO,
            "cost": cost,
            "price": money(r["total"]) / qty_ if qty_ > ZERO else ZERO,
            "name": r["name"] or "",
            "unit": r["unit"] or "шт",
            "cards": 1,
            "konchilsya": True,
        }
    return out


def sold_qty(con: sqlite3.Connection, days: int,
             end: Optional[str] = None) -> Dict[str, Dict]:
    """Сколько продано по каждому товару за последние N полных дней.

    Окно — window(): [end − days, end), end по умолчанию — день
    выгрузки. Количество уже с вычетом возвратов — так его кладёт
    ingest. Если возвратов за окно больше, чем продаж, спрос — ноль, а
    не минус: отрицательные продажи давали отрицательный дневной спрос
    и прятали товар из заказа.
    """
    start, end = window(con, days, end)
    sql = """
        SELECT {key}           AS id,
               SUM(s.qty)      AS qty,
               SUM(s.total)    AS revenue,
               MAX(i.name_raw) AS name
        FROM sales s
        LEFT JOIN items i ON i.id = s.item_id
        WHERE s.sale_date >= ? AND s.sale_date < ? AND {opt}
        GROUP BY {key}
    """
    opt_sql, opt_args = opt_shart(con)
    sql = sql.format(key=MERGE_KEY, opt=opt_sql)
    out = {}
    for r in con.execute(sql, [start, end] + opt_args):
        out[r["id"]] = {
            "qty": max(money(r["qty"]), ZERO),
            "revenue": money(r["revenue"]),
            "name": r["name"] or "",
        }
    return out


def item_stats(con: sqlite3.Connection, days: int = 30,
               end: Optional[str] = None,
               goods_only: bool = False) -> List[ItemStat]:
    """Сводка по товарам для ABC и 80/20.

    Окно то же, что у sold_qty: [end − days, end).

    Себестоимость строки продажи — как её положила выгрузка (у учёта
    sold_supply_sum). Где её нет, SUM в SQL молча пропускал такие
    строки: прибыль товара выходила нулём, и он попадал в «продаются,
    но не зарабатывают» (найдено 24.10.2026). Теперь прибыль и себестоимость — только по
    строкам, где себестоимость известна, наценка — по выручке тех же
    строк, а cost_known говорит, всё ли посчитано.

    free_qty/free_cost — строки с количеством, но суммой 0: товар ушёл
    без денег (подарок, бонус или ошибка кассы). Их прибыль — минус
    себестоимость, и это надо называть, а не прятать в среднем.

    goods_only — без услуг: для ABC и заказа, но не для выручки.
    """
    start, end = window(con, days, end)

    sql = """
        SELECT {key}           AS id,
               SUM(s.qty)      AS qty,
               SUM(s.total)    AS revenue,
               SUM(CASE WHEN s.cost IS NOT NULL THEN s.cost END)   AS cost,
               SUM(CASE WHEN s.cost IS NOT NULL THEN s.total END)  AS costed_revenue,
               SUM(CASE WHEN s.cost IS NOT NULL THEN s.profit END) AS profit,
               SUM(CASE WHEN s.cost IS NULL THEN 1 ELSE 0 END)     AS no_cost,
               SUM(CASE WHEN s.qty > 0 AND COALESCE(s.total, 0) = 0
                        THEN s.qty ELSE 0 END)                    AS free_qty,
               SUM(CASE WHEN s.qty > 0 AND COALESCE(s.total, 0) = 0
                        THEN COALESCE(s.cost, 0) ELSE 0 END)      AS free_cost,
               COUNT(*)        AS rows_n,
               MAX(i.name_raw) AS name
        FROM sales s
        LEFT JOIN items i ON i.id = s.item_id
        WHERE s.sale_date >= ? AND s.sale_date < ? AND {opt}
        GROUP BY {key}
    """
    opt_sql, opt_args = opt_shart(con)
    sql = sql.format(key=MERGE_KEY, opt=opt_sql)

    skip = services(con) if goods_only else set()
    out: List[ItemStat] = []
    for r in con.execute(sql, [start, end] + opt_args):
        if r["id"] in skip:
            continue
        out.append(ItemStat(
            product_id=r["id"],
            name=r["name"] or "",
            qty=money(r["qty"]),
            revenue=money(r["revenue"]),
            profit=money(r["profit"]),
            cost=money(r["cost"]),
            free_qty=money(r["free_qty"]),
            free_cost=money(r["free_cost"]),
            sales_rows=r["rows_n"],
            costed_revenue=money(r["costed_revenue"]),
            cost_known=not r["no_cost"],
            cost_partly=bool(r["no_cost"]) and r["no_cost"] < r["rows_n"],
        ))
    return out


def last_purchase_price(con: sqlite3.Connection) -> Dict[str, Dict]:
    """Почём товар брали последний раз — цена для нового заказа.

    Цена дня — средневзвешенная по всем приходам последнего дня
    (Σ кол-во × цена / Σ кол-во): в один день товар бывает от двух
    поставщиков или двумя партиями, и «последняя строка» была бы
    случайной. Возвращает {ключ склейки: {price, date, qty}}.
    """
    rows = con.execute("""
        SELECT {key} AS id, p.purchase_date AS d, p.qty AS qty, p.price_uzs AS price
        FROM purchases p LEFT JOIN items i ON i.id = p.item_id
        WHERE p.qty > 0 AND p.price_uzs > 0""".format(key=MERGE_KEY))
    days: Dict[str, Dict] = {}
    for r in rows:
        d = days.get(r["id"])
        if d is None or r["d"] > d["date"]:
            d = days[r["id"]] = {"date": r["d"], "sum": ZERO, "qty": ZERO}
        elif r["d"] < d["date"]:
            continue
        q = money(r["qty"])
        d["sum"] += q * money(r["price"])
        d["qty"] += q
    return {k: {"price": v["sum"] / v["qty"], "date": v["date"], "qty": v["qty"]}
            for k, v in days.items() if v["qty"] > ZERO}


def recent_movement(con: sqlite3.Connection, days: int,
                    end: Optional[str] = None) -> Dict[str, Set[str]]:
    """Что за последние days дней продавалось и что приходило.

    Для мёртвого стока: окно ВКЛЮЧАЕТ день выгрузки — продажа сегодня
    утром уже значит, что товар живой. «Продавался» — была строка с
    количеством больше нуля: товар, который продали и вернули, всё
    равно покупают. «Приходил» — новый товар ещё не успел залежаться.
    """
    end = end or asof_date(con)
    stop = (date.fromisoformat(end) + timedelta(days=1)).isoformat()
    start = (date.fromisoformat(stop) - timedelta(days=days)).isoformat()
    sold = {r[0] for r in con.execute(
        "SELECT DISTINCT {key} FROM sales s LEFT JOIN items i ON i.id = s.item_id "
        "WHERE s.sale_date >= ? AND s.sale_date < ? AND s.qty > 0".format(key=MERGE_KEY),
        (start, stop))}
    came = {r[0] for r in con.execute(
        "SELECT DISTINCT {key} FROM purchases p LEFT JOIN items i ON i.id = p.item_id "
        "WHERE p.purchase_date >= ? AND p.purchase_date < ? AND p.qty > 0".format(key=MERGE_KEY),
        (start, stop))}
    return {"sold": sold, "arrived": came}


def stores(con: sqlite3.Connection) -> List[Dict]:
    return [dict(r) for r in con.execute("SELECT id, name FROM stores ORDER BY name")]


def suppliers(con: sqlite3.Connection) -> List[Dict]:
    return [dict(r) for r in
            con.execute("SELECT id, name, debt_uzs FROM suppliers ORDER BY name")]


def fx_rate(con: sqlite3.Connection, currency: str = "USD",
            on_date: Optional[str] = None) -> Optional[Dict]:
    """Курс на дату вместе с датой самого курса.

    Дата важна: в учёте курс не обновлялся с декабря 2025, и об этом
    надо говорить вслух, а не молча считать по нему.
    """
    on_date = on_date or date.today().isoformat()
    r = con.execute(
        "SELECT rate_date, rate FROM fx_rates "
        "WHERE currency = ? AND rate_date <= ? "
        "ORDER BY rate_date DESC LIMIT 1", (currency, on_date)).fetchone()
    if not r:
        return None
    return {"date": r["rate_date"], "rate": money(r["rate"])}


def extra_cards(con: sqlite3.Connection) -> Dict:
    """Сколько карточек в каталоге лишние: один товар заведён несколько раз.

    Единственное место, где это считается. Раньше число брали в двух
    местах по-разному — по name_key и по MERGE_KEY, — и Сторож данных
    с Снабженцем называли разные цифры об одном и том же. Для человека,
    который их читает, это хуже любой ошибки в формуле.

    Склейка идёт по тому же ключу, что и все остальные расчёты:
    артикул, если он есть, иначе нормализованное имя.
    """
    total = con.execute("SELECT COUNT(*) FROM items").fetchone()[0]
    merged = con.execute(
        "SELECT COUNT(DISTINCT {key}) FROM items i".format(key=MERGE_KEY)).fetchone()[0]
    return {"items": int(total), "merged": int(merged),
            "extra": int(total) - int(merged)}


def stock_duplicates(con: sqlite3.Connection,
                     on_date: Optional[str] = None) -> int:
    """Сколько строк остатков схлопнулось при сложении.

    Нужно для отчёта о качестве данных: большое число значит, что
    в учёте у товаров много вариантов, и об этом стоит сказать.
    Считаем в пределах склада: один товар на двух складах — две
    законные строки, а не дубль.
    """
    on_date = on_date or latest_stock_date(con)
    if not on_date:
        return 0
    r = con.execute(
        "SELECT COUNT(*) AS rows_n, COUNT(DISTINCT store_id || '|' || item_id) AS items_n "
        "FROM stock_snapshots WHERE snapshot_date = ?", (on_date,)).fetchone()
    return int(r["rows_n"]) - int(r["items_n"])


# Ключ строки заказа — по карточке сейчас, а не тот, что записали в день
# заказа. Ключ по имени меняется при переименовании товара в учёте: заказ
# «терял» свой товар, в пути выходил ноль, и назавтра агент предлагал
# тот же заказ второй раз. item_key — запасной, если карточки уже нет.
LINE_KEY = "COALESCE({key}, l.item_key, l.item_id)".format(key=MERGE_KEY)


def in_transit(con: sqlite3.Connection):
    """Сколько каждого товара заказано и ещё не пришло, и по каким заказам.

    Только чтение: если таблиц заказов ещё нет (старая база), в пути ноль.
    Пишет и сверяет с приходами db/orders.py, здесь — только взгляд.
    """
    from ..core.lifecycle import OPEN
    marks = ",".join("?" * len(OPEN))
    try:
        rows = con.execute(
            "SELECT {lk} AS id, o.id AS oid, "
            "MAX(l.qty - l.received_qty, 0) AS left "
            "FROM order_lines l JOIN orders o ON o.id = l.order_id "
            "LEFT JOIN items i ON i.id = l.item_id "
            "WHERE o.status IN ({m}) ORDER BY o.id".format(lk=LINE_KEY, m=marks), OPEN).fetchall()
    except sqlite3.OperationalError:
        return {}, {}
    qty: Dict[str, object] = {}
    who: Dict[str, List[int]] = {}
    for r in rows:
        if not r["left"]:
            continue
        qty[r["id"]] = qty.get(r["id"], ZERO) + money(r["left"])
        ids = who.setdefault(r["id"], [])
        if r["oid"] not in ids:          # две карточки одного товара в заказе
            ids.append(r["oid"])
    return qty, who


def in_drafts(con: sqlite3.Connection) -> Dict[str, List[Dict]]:
    """Что стоит в черновиках, ждущих «да»: {ключ товара: [{"order", "qty"}]}.

    Нужно утреннему расчёту, чтобы сравнение «в черновике было N, сейчас
    нужно M» приходило готовыми полями, а не собиралось агентом (24.11:
    «Tibbiy niqob теперь 10 шт 8 шт» — стрелка потерялась в зачёркивании).
    """
    try:
        rows = con.execute(
            "SELECT {lk} AS id, o.id AS oid, SUM(l.qty) AS qty "
            "FROM order_lines l JOIN orders o ON o.id = l.order_id "
            "LEFT JOIN items i ON i.id = l.item_id "
            "WHERE o.status = 'draft' GROUP BY {lk}, o.id ORDER BY o.id".format(lk=LINE_KEY)).fetchall()
    except sqlite3.OperationalError:
        return {}
    out: Dict[str, List[Dict]] = {}
    for r in rows:
        out.setdefault(r["id"], []).append({"order": r["oid"], "qty": money(r["qty"])})
    return out


def lead_po_tovaru(con: sqlite3.Connection) -> Dict[str, Dict]:
    """Срок доставки, который человек задал поставщику товара, по ключу склейки.

    Поставщик товара — тот, у кого брали последним (последний день прихода;
    в один день от двух — у кого больше штук). Срок — suppliers.default_lead_days,
    его ставят в дашборде («Правила» → сроки поставщиков, db/yetkazish.py).
    Не задан — товара здесь нет, и заказ берёт общий срок из настроек.
    Возвращает {ключ: {"days": int, "supplier": имя}}.
    """
    rows = con.execute("""
        SELECT {key} AS id, p.purchase_date AS d, p.qty AS qty,
               s.name AS supplier, s.default_lead_days AS days
        FROM purchases p
        LEFT JOIN items i ON i.id = p.item_id
        JOIN suppliers s ON s.id = p.supplier_id
        WHERE p.qty > 0""".format(key=MERGE_KEY))
    last: Dict[str, Dict] = {}
    for r in rows:
        cur = last.get(r["id"])
        if cur is None or (r["d"], r["qty"]) > (cur["d"], cur["qty"]):
            last[r["id"]] = {"d": r["d"], "qty": r["qty"], "supplier": r["supplier"], "days": r["days"]}
    return {k: {"days": int(v["days"]), "supplier": v["supplier"]}
            for k, v in last.items() if v["days"] is not None and int(v["days"]) > 0}
