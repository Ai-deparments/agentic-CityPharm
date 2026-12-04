"""Демо-выгрузка City Pharm: выдуманная аптечная сеть в тех же таблицах, что
наполняет настоящая выгрузка учёта.

    python -m src.taminot.ingest.demo --db data/taminot.db [--days 180] [--seed 7]

Importers: scripts/ask.sh (`ask.sh sync`, пока источник — demo),
tests/test_demo_ingest.py.

Зачем. Учётная система City Pharm ещё не известна (Billz, 1C или другое —
спросить клиента). Чтобы отдел и дашборд можно было показать и проверить,
здесь собирается выдуманная, но правдоподобная сеть: 6 филиалов в Ташкенте,
~230 позиций аптечного ассортимента, 6 дистрибьюторов, 180 дней продаж с
сезоном простуды, закупки с ценами, долги, залежавшийся товар и товар,
который вот-вот кончится. Все имена, цены и суммы выдуманы.

Закон 9. Рядом с базой кладётся файл <db>.demo: по нему шапка дашборда,
`ask.sh quality` и отчёты прямо говорят «демо-данные, учёт не подключён».
Настоящий адаптер (`ingest/<учёт>.py`) пишет те же таблицы:
stores, items, suppliers, stock_snapshots, sales, purchases,
billz_supplier_orders (заказы поставщику с оплатой и возвратом — форма
взята у шаблона, где учёт был Billz), fx_rates, ingest_log.

Всё детерминировано: то же зерно и та же дата «сегодня» дают ту же базу.
"""
from __future__ import annotations

import argparse
import math
import os
import random
import sqlite3
import sys
from datetime import date, datetime, timedelta
from typing import Dict, List, Tuple

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
SCHEMA = os.path.join(ROOT, "src", "taminot", "db", "schema.sql")

# ───────────────────────────── справочники ─────────────────────────────

# id, название, вес продаж (центр продаёт больше окраины)
STORES = [
    ("f01", "Yunusobod filiali", 1.35),
    ("f02", "Chilonzor filiali", 1.25),
    ("f03", "Sergeli filiali", 0.80),
    ("f04", "Mirzo Ulugʻbek filiali", 1.10),
    ("f05", "Yakkasaroy filiali", 0.95),
    ("f06", "Shayxontohur filiali", 0.75),
]

# id, название, срок поставки (дн.), отсрочка оплаты (дн.), наценка к базовой цене
SUPPLIERS = [
    ("s1", "Farm Distribyutor A", 2, 30, 1.00),
    ("s2", "MedLogistik", 3, 21, 1.03),
    ("s3", "Dorixona Taʼminot", 4, 30, 0.99),
    ("s4", "Shifo Trade", 2, 14, 1.05),
    ("s5", "Vita Import", 10, 45, 0.97),
    ("s6", "Tibbiy Buyumlar Savdo", 5, 30, 1.02),
]

CAT_DORI = "Dori-darmon"
CAT_VIT = "Vitaminlar"
CAT_GIG = "Gigiyena"
CAT_TIB = "Tibbiy buyumlar"
CAT_BOL = "Bolalar uchun"

# Сезонность: flu — простуда (пик в январе), summer — лето, flat — ровно.
# База: (название, категория, цена продажи сум, штук в день по сети, сезон, поставщики)
BASE: List[Tuple[str, str, int, float, str, Tuple[str, ...]]] = [
    ("Paratsetamol 500 mg №10", CAT_DORI, 3_500, 38, "flu", ("s1", "s2")),
    ("Paratsetamol 200 mg №10", CAT_DORI, 2_800, 12, "flu", ("s1", "s3")),
    ("Ibuprofen 200 mg №20", CAT_DORI, 9_000, 26, "flu", ("s1", "s2")),
    ("Ibuprofen 400 mg №10", CAT_DORI, 11_500, 14, "flu", ("s2", "s4")),
    ("Amoksitsillin 500 mg №16", CAT_DORI, 25_000, 11, "flu", ("s3", "s1")),
    ("Amoksiklav 625 mg №14", CAT_DORI, 78_000, 6, "flu", ("s5", "s3")),
    ("Azitromitsin 500 mg №3", CAT_DORI, 32_000, 8, "flu", ("s3", "s2")),
    ("Analgin 500 mg №10", CAT_DORI, 3_000, 18, "flat", ("s1", "s3")),
    ("Sitramon №10", CAT_DORI, 2_500, 16, "flat", ("s1", "s2")),
    ("No-shpa 40 mg №20", CAT_DORI, 24_000, 10, "flat", ("s5", "s2")),
    ("Aktivlashtirilgan koʻmir 250 mg №10", CAT_DORI, 1_800, 15, "summer", ("s1", "s3")),
    ("Regidron poroshok №20", CAT_DORI, 42_000, 4, "summer", ("s5", "s2")),
    ("Smekta 3 g №10", CAT_DORI, 38_000, 7, "summer", ("s5", "s4")),
    ("Loratadin 10 mg №10", CAT_DORI, 8_000, 9, "summer", ("s2", "s1")),
    ("Setirizin 10 mg №10", CAT_DORI, 12_000, 7, "summer", ("s2", "s3")),
    ("Omeprazol 20 mg №30", CAT_DORI, 15_000, 9, "flat", ("s3", "s1")),
    ("Pankreatin 25 ED №60", CAT_DORI, 14_000, 8, "flat", ("s1", "s3")),
    ("Validol 60 mg №10", CAT_DORI, 4_500, 8, "flat", ("s1", "s2")),
    ("Korvalol tomchi 25 ml", CAT_DORI, 7_000, 7, "flat", ("s3", "s1")),
    ("Lizinopril 10 mg №30", CAT_DORI, 18_000, 6, "flat", ("s3", "s2")),
    ("Amlodipin 5 mg №30", CAT_DORI, 16_000, 6, "flat", ("s3", "s1")),
    ("Metformin 850 mg №60", CAT_DORI, 28_000, 5, "flat", ("s5", "s3")),
    ("Aspirin kardio 100 mg №28", CAT_DORI, 36_000, 5, "flat", ("s5", "s2")),
    ("Ksilometazolin burun spreyi 0,1%", CAT_DORI, 16_000, 12, "flu", ("s2", "s4")),
    ("Yoʻtal siropi (oʻsimlik) 100 ml", CAT_DORI, 26_000, 10, "flu", ("s2", "s3")),
    ("Ambroksol 30 mg №20", CAT_DORI, 9_500, 11, "flu", ("s1", "s2")),
    ("Tomoq uchun pastilkalar №24", CAT_DORI, 22_000, 12, "flu", ("s4", "s2")),
    ("Grippga qarshi kukun №10", CAT_DORI, 48_000, 9, "flu", ("s5", "s4")),
    ("Interferon tomchi 5 ml", CAT_DORI, 35_000, 4, "flu", ("s5", "s3")),
    ("Diklofenak gel 50 g", CAT_DORI, 19_000, 6, "flat", ("s3", "s1")),
    ("Yod eritmasi 5% 10 ml", CAT_DORI, 3_500, 6, "flat", ("s1", "s6")),
    ("Brilliant yashil 1% 10 ml", CAT_DORI, 3_000, 5, "flat", ("s1", "s6")),
    ("Vodorod peroksid 3% 100 ml", CAT_DORI, 4_000, 9, "flat", ("s1", "s6")),
    ("Xlorgeksidin 0,05% 100 ml", CAT_DORI, 6_500, 8, "flat", ("s6", "s1")),
    ("Vitamin C 500 mg №30", CAT_VIT, 30_000, 12, "flu", ("s5", "s2")),
    ("Vitamin C shipuchiy 1000 mg №20", CAT_VIT, 45_000, 7, "flu", ("s5", "s4")),
    ("Vitamin D3 2000 ME №60", CAT_VIT, 65_000, 6, "flu", ("s5", "s2")),
    ("Multivitamin kompleks №30", CAT_VIT, 85_000, 4, "flat", ("s5", "s4")),
    ("Magniy B6 №50", CAT_VIT, 58_000, 5, "flat", ("s5", "s3")),
    ("Omega-3 1000 mg №60", CAT_VIT, 95_000, 3, "flat", ("s5", "s4")),
    ("Rux (sink) 25 mg №30", CAT_VIT, 40_000, 4, "flu", ("s5", "s2")),
    ("Temir preparati №30", CAT_VIT, 52_000, 3, "flat", ("s5", "s3")),
    ("Kalsiy D3 №60", CAT_VIT, 70_000, 4, "flat", ("s5", "s2")),
    ("Tibbiy niqob №50", CAT_GIG, 35_000, 9, "flu", ("s6", "s4")),
    ("Tibbiy niqob №10", CAT_GIG, 8_000, 14, "flu", ("s6", "s1")),
    ("Antiseptik qoʻl geli 100 ml", CAT_GIG, 15_000, 8, "flu", ("s6", "s4")),
    ("Nam salfetka antibakterial №72", CAT_GIG, 18_000, 9, "flat", ("s6", "s4")),
    ("Paxta disklari №120", CAT_GIG, 12_000, 7, "flat", ("s6", "s1")),
    ("Quyoshdan himoya kremi SPF50", CAT_GIG, 110_000, 2, "summer", ("s4", "s5")),
    ("Tish pastasi (sezgir tishlar) 75 ml", CAT_GIG, 32_000, 6, "flat", ("s4", "s6")),
    ("Bint steril 7×14", CAT_TIB, 5_000, 10, "flat", ("s6", "s1")),
    ("Bint elastik 1,5 m", CAT_TIB, 22_000, 4, "flat", ("s6", "s3")),
    ("Leykoplastir 2×500 cm", CAT_TIB, 6_500, 9, "flat", ("s6", "s1")),
    ("Bakteritsid plastir №20", CAT_TIB, 9_000, 11, "flat", ("s6", "s4")),
    ("Paxta 100 g", CAT_TIB, 7_500, 6, "flat", ("s6", "s1")),
    ("Shpris 5 ml", CAT_TIB, 1_200, 40, "flat", ("s6", "s1")),
    ("Shpris 2 ml", CAT_TIB, 1_000, 30, "flat", ("s6", "s1")),
    ("Shpris 10 ml", CAT_TIB, 1_500, 18, "flat", ("s6", "s3")),
    ("Termometr raqamli", CAT_TIB, 45_000, 4, "flu", ("s6", "s4")),
    ("Glyukometr test-poloskalari №50", CAT_TIB, 180_000, 3, "flat", ("s5", "s6")),
    ("Tonometr avtomatik", CAT_TIB, 420_000, 0.6, "flat", ("s5", "s6")),
    ("Ingalyator (nebulayzer)", CAT_TIB, 650_000, 0.4, "flu", ("s5", "s6")),
    ("Tibbiy qoʻlqop №100", CAT_TIB, 75_000, 3, "flat", ("s6", "s4")),
    ("Isitgich grelka", CAT_TIB, 55_000, 1, "flu", ("s6", "s4")),
    ("Bolalar paratsetamol siropi 100 ml", CAT_BOL, 28_000, 10, "flu", ("s2", "s4")),
    ("Nurofen bolalar siropi 100 ml", CAT_BOL, 55_000, 8, "flu", ("s5", "s2")),
    ("Bolalar yoʻtal siropi 100 ml", CAT_BOL, 34_000, 7, "flu", ("s2", "s4")),
    ("Bolalar vitaminlari (chaynaladigan) №30", CAT_BOL, 75_000, 4, "flu", ("s5", "s4")),
    ("Bolalar burun tomchisi 10 ml", CAT_BOL, 18_000, 8, "flu", ("s2", "s4")),
    ("Bolalar tagligi №4 (44 dona)", CAT_BOL, 120_000, 5, "flat", ("s4", "s6")),
    ("Bolalar kremi (taglik uchun) 50 ml", CAT_BOL, 24_000, 5, "flat", ("s4", "s6")),
    ("Soska-butilka 250 ml", CAT_BOL, 48_000, 2, "flat", ("s4", "s6")),
    ("Bolalar termometri (kontaktsiz)", CAT_BOL, 160_000, 0.8, "flu", ("s6", "s5")),
    ("Bolalar uchun regidratatsiya kukuni №10", CAT_BOL, 32_000, 3, "summer", ("s5", "s2")),
]

# Варианты фасовки: из одной базы — несколько позиций (как в живом каталоге
# аптеки: тот же препарат разной упаковки и производителя). Цена и спрос — доли.
VARIANTS = [("", 1.0, 1.0), (" (import)", 1.45, 0.35), (" (katta qadoq)", 1.8, 0.25)]

# Позиции, которые давно не продаются, — для «мёртвого стока».
DEAD = [
    ("Gomeopatik granulalar 10 g", CAT_DORI, 38_000, 26),
    ("Kosmetik loson (eski kolleksiya)", CAT_GIG, 64_000, 18),
    ("Ortopedik bandaj (L)", CAT_TIB, 240_000, 9),
    ("Ortopedik bandaj (XL)", CAT_TIB, 240_000, 7),
    ("Massajyor elektr", CAT_TIB, 380_000, 5),
    ("Bolalar sut aralashmasi (muddati yaqin)", CAT_BOL, 95_000, 24),
    ("Vitamin E 400 ME №30 (eski qadoq)", CAT_VIT, 48_000, 31),
    ("Siydik tahlili test-poloskalari №50", CAT_TIB, 135_000, 12),
    ("Tibbiy kompress qopchasi", CAT_TIB, 29_000, 20),
    ("Aromaterapiya moyi 10 ml", CAT_GIG, 42_000, 27),
    ("Kontakt linza eritmasi 360 ml", CAT_GIG, 70_000, 15),
    ("Kislorod yostigʻi", CAT_TIB, 310_000, 4),
]

# Позиции, которые кончаются сейчас: последние приходы им «забыли» заказать.
RUNNING_OUT = {
    "Paratsetamol 500 mg №10", "Ibuprofen 200 mg №20", "Nurofen bolalar siropi 100 ml",
    "Vitamin C 500 mg №30", "Tibbiy niqob №50", "Ksilometazolin burun spreyi 0,1%",
    "Grippga qarshi kukun №10", "Bolalar paratsetamol siropi 100 ml", "Termometr raqamli",
    "Shpris 5 ml", "Amoksitsillin 500 mg №16", "Ambroksol 30 mg №20",
    "Glyukometr test-poloskalari №50", "Tomoq uchun pastilkalar №24",
}


def season(kind: str, d: date) -> float:
    """Множитель спроса на дату: простуда — пик в середине января."""
    doy = d.timetuple().tm_yday
    if kind == "flu":
        return 1.0 + 0.85 * math.cos(2 * math.pi * (doy - 15) / 365.0)
    if kind == "summer":
        return 1.0 + 0.6 * math.cos(2 * math.pi * (doy - 200) / 365.0)
    return 1.0


def norm(name: str) -> str:
    return " ".join(name.lower().split())


def catalog(rnd: random.Random) -> List[Dict]:
    """Список позиций: id, название, категория, цена, спрос, сезон, поставщики."""
    out: List[Dict] = []
    n = 0
    for name, cat, price, daily, kind, sups in BASE:
        for suf, kp, kd in VARIANTS:
            if suf and daily * kd < 1.0 and price > 300_000:
                continue
            n += 1
            p = int(round(price * kp / 100.0) * 100)
            out.append({"id": "cp-{:04d}".format(n), "name": name + suf, "cat": cat, "price": p,
                        "cost": int(round(p * rnd.uniform(0.74, 0.84) / 100.0) * 100),
                        "daily": daily * kd, "kind": kind, "sups": sups,
                        "dead": False, "out": (name + suf) in RUNNING_OUT})
    for name, cat, price, stock in DEAD:
        n += 1
        out.append({"id": "cp-{:04d}".format(n), "name": name, "cat": cat, "price": price,
                    "cost": int(round(price * 0.78 / 100.0) * 100), "daily": 0.0, "kind": "flat",
                    "sups": ("s5", "s6"), "dead": True, "out": False, "dead_stock": stock})
    return out


# ───────────────────────────── сборка ─────────────────────────────

def build(db_path: str, days: int = 180, seed: int = 7, today: date = None) -> Dict[str, int]:
    today = today or date.today()
    rnd = random.Random(seed)
    if os.path.exists(db_path):
        os.remove(db_path)
    for ext in ("-wal", "-shm"):
        if os.path.exists(db_path + ext):
            os.remove(db_path + ext)
    os.makedirs(os.path.dirname(db_path) or ".", exist_ok=True)
    con = sqlite3.connect(db_path)
    with open(SCHEMA, encoding="utf-8") as fh:
        con.executescript(fh.read())
    cur = con.cursor()

    for sid, name, _w in STORES:
        cur.execute("INSERT INTO stores(id, name) VALUES(?,?)", (sid, name))
    sup = {s[0]: s for s in SUPPLIERS}
    for sid, name, lead, defer, _k in SUPPLIERS:
        cur.execute("INSERT INTO suppliers(id, name, default_lead_days, deferral_days, debt_uzs) "
                    "VALUES(?,?,?,?,0)", (sid, name, lead, defer))
    cur.execute("INSERT INTO fx_rates(rate_date, currency, rate) VALUES(?,?,?)",
                (today.isoformat(), "USD", 12_650))

    items = catalog(rnd)
    for i, it in enumerate(items):
        cur.execute("INSERT INTO items(id, article, barcode, name_raw, name_key, unit, brand, category) "
                    "VALUES(?,?,?,?,?,?,?,?)",
                    (it["id"], "CP{:05d}".format(10000 + i), "47800{:08d}".format(1000 + i),
                     it["name"], norm(it["name"]), "шт", None, it["cat"]))

    start = today - timedelta(days=days - 1)
    sale_rows: List[tuple] = []
    snap_rows: List[tuple] = []
    # закупки: (дата прихода, поставщик, товар, штук, цена)
    purch: List[Tuple[date, str, str, float, int]] = []

    for it in items:
        irnd = random.Random("{}-{}".format(seed, it["id"]))
        # цена у каждого поставщика своя; иногда у второго — дороже (переплата)
        price_at = {s: int(round(it["cost"] * sup[s][4] * irnd.uniform(0.99, 1.02) / 100.0) * 100)
                    for s in it["sups"]}
        main_sup = it["sups"][0]
        lead = sup[main_sup][2]
        # на складе каждого филиала: целевой запас ~ 24 дня, точка заказа — срок + 10 дней
        stock: Dict[str, float] = {}
        pending: List[Tuple[date, Dict[str, float], str]] = []
        for sid, _n, w in STORES:
            if it["dead"]:
                stock[sid] = max(1, round(it["dead_stock"] * w / 6.0 * irnd.uniform(0.6, 1.4)))
            else:
                stock[sid] = math.ceil(it["daily"] * w / 6.0 * 24 * irnd.uniform(0.7, 1.3))
        if it["dead"]:
            # мёртвый сток: пришёл давно, с тех пор ни одной продажи
            d0 = start - timedelta(days=irnd.randint(20, 90))
            purch.append((d0, it["sups"][0], it["id"], float(sum(stock.values())), price_at[it["sups"][0]]))
        cutoff = today - timedelta(days=lead + irnd.randint(18, 26)) if it["out"] else None
        for k in range(days):
            d = start + timedelta(days=k)
            # приходы, которые доехали сегодня
            still = []
            for arr, by_store, s_id in pending:
                if arr <= d:
                    for sid, q in by_store.items():
                        stock[sid] += q
                else:
                    still.append((arr, by_store, s_id))
            pending = still
            for sid, _n, w in STORES:
                if not it["dead"]:
                    lam = it["daily"] * w / 6.0 * season(it["kind"], d)
                    lam *= 1.12 if d.weekday() in (0, 5) else (0.9 if d.weekday() == 6 else 1.0)
                    want = lam * irnd.uniform(0.55, 1.45)
                    q = float(int(want) + (1 if irnd.random() < want - int(want) else 0))
                    q = min(q, stock[sid])
                    if q > 0:
                        stock[sid] -= q
                        sale_rows.append((d.isoformat(), sid, it["id"], q, it["price"],
                                          q * it["price"], q * it["cost"], q * (it["price"] - it["cost"])))
                # снимок остатка: последние 60 дней — каждый день, раньше — по понедельникам
                if (today - d).days < 60 or d.weekday() == 0:
                    snap_rows.append((d.isoformat(), sid, it["id"], stock[sid], it["cost"], it["price"]))
            # заказ дистрибьютору по понедельникам и четвергам
            if it["dead"] or d.weekday() not in (0, 3) or (cutoff and d >= cutoff):
                continue
            order: Dict[str, float] = {}
            for sid, _n, w in STORES:
                lam = it["daily"] * w / 6.0 * season(it["kind"], d)
                in_way = sum(b.get(sid, 0) for _a, b, _s in pending)
                if stock[sid] + in_way < lam * (lead + 10):
                    order[sid] = float(math.ceil(lam * 24 - stock[sid] - in_way))
            order = {s: q for s, q in order.items() if q > 0}
            if not order:
                continue
            s_id = main_sup if irnd.random() < 0.8 else it["sups"][1]
            arr = d + timedelta(days=sup[s_id][2])
            pending.append((arr, order, s_id))
            if arr <= today:
                price = price_at[s_id]
                # изредка — партия дороже обычного (переплата по сравнению с минимумом)
                if irnd.random() < 0.06:
                    price = int(round(price * irnd.uniform(1.04, 1.12) / 100.0) * 100)
                purch.append((arr, s_id, it["id"], sum(order.values()), price))

    cur.executemany("INSERT INTO sales(sale_date, store_id, item_id, qty, price, total, cost, profit, check_no) "
                    "VALUES(?,?,?,?,?,?,?,?,'demo')", sale_rows)
    cur.executemany("INSERT INTO stock_snapshots(snapshot_date, store_id, item_id, qty, cost_price, sell_price) "
                    "VALUES(?,?,?,?,?,?)", snap_rows)
    cur.executemany("INSERT INTO purchases(purchase_date, supplier_id, item_id, qty, unit, price, currency, "
                    "fx_rate, price_uzs) VALUES(?,?,?,?,'шт',?,'UZS',1,?)",
                    [(d.isoformat(), s, i, q, p, p) for d, s, i, q, p in purch])

    # Заказы поставщику (накладные прихода) с отметками оплаты: по поставщику и дню.
    docs: Dict[Tuple[str, date], float] = {}
    for d, s, _i, q, p in purch:
        docs[(s, d)] = docs.get((s, d), 0.0) + q * p
    orows = []
    for n, ((s, d), total) in enumerate(sorted(docs.items(), key=lambda x: (x[0][1], x[0][0]))):
        drnd = random.Random("{}-doc-{}".format(seed, n))
        defer = sup[s][3]
        due = d + timedelta(days=defer)
        age = (today - d).days
        if due < today - timedelta(days=10):
            paid = total if drnd.random() < 0.96 else round(total * 0.5, -3)   # старые почти все оплачены
        elif due < today:
            paid = 0.0 if drnd.random() < 0.45 else total                       # часть просрочена
        else:
            paid = round(total * drnd.choice([0, 0, 0, 0.3, 0.5]), -3)          # свежие: аванс или ничего
        returned = round(total * 0.08, -3) if drnd.random() < 0.03 and age > 20 else 0.0
        orows.append(("so-{:05d}".format(n + 1), s, sup[s][1], "Kirim №{:05d}".format(n + 1),
                      d.isoformat() + " 10:00:00", d.isoformat() + " 15:00:00", due.isoformat(),
                      1.0, 1.0, round(total), paid, returned, "supplier_order", None, 0.0))
    # Поставщик, которому переплатили: всё оплачено, последняя накладная —
    # на 15 % больше суммы. Он должен нам (долг в обе стороны).
    idx = [i for i, r in enumerate(orows) if r[1] == "s4"]
    for i in idx:
        r = list(orows[i])
        r[10] = r[9] if i != idx[-1] else round(r[9] * 1.15, -3)
        orows[i] = tuple(r)
    cur.executemany("INSERT INTO billz_supplier_orders(id, supplier_id, supplier_name, name, created_at, "
                    "accepted_at, payment_date, qty, accepted_qty, supply_sum, paid, returned, type, "
                    "original_id, refunded) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", orows)

    now = datetime.combine(today, datetime.min.time()).replace(hour=7, minute=30).isoformat(sep=" ")
    for kind in ("stock", "sales", "purchases", "suppliers"):
        cur.execute("INSERT INTO ingest_log(file_name, kind, received_at, rows_ok, status) "
                    "VALUES(?,?,?,?, 'ok')", ("demo:" + kind, kind, now,
                                              {"stock": len(snap_rows), "sales": len(sale_rows),
                                               "purchases": len(purch), "suppliers": len(SUPPLIERS)}[kind]))
    con.commit()
    counts = {t: con.execute("SELECT COUNT(*) FROM " + t).fetchone()[0]
              for t in ("stores", "items", "suppliers", "stock_snapshots", "sales", "purchases",
                        "billz_supplier_orders")}
    con.close()
    with open(db_path + ".demo", "w", encoding="utf-8") as fh:
        fh.write("Демо-база City Pharm, собрана src/taminot/ingest/demo.py (seed={}). "
                 "Все имена и числа выдуманы.\n".format(seed))
    return counts


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Собрать демо-базу City Pharm")
    ap.add_argument("--db", default=os.environ.get("TAMINOT_DB") or os.path.join(ROOT, "data", "taminot.db"))
    ap.add_argument("--days", type=int, default=180)
    ap.add_argument("--seed", type=int, default=7)
    a = ap.parse_args(argv)
    db = os.path.abspath(a.db)
    counts = build(db, a.days, a.seed)
    print("демо-база: {}".format(db))
    for k, v in counts.items():
        print("  {:<22} {}".format(k, v))
    print("метка демо: {}.demo".format(db))
    return 0


if __name__ == "__main__":
    sys.exit(main())
