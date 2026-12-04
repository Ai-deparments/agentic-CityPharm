"""Заказы поставщикам: запись, шаги, сверка с приходом учёта.

Importers: scripts/button_worker.py, scripts/zakaz.py, taminot.jobs.analyze,
taminot.web.pages, tests.

Здесь весь SQL заказов. Правила (кто подтверждает, куда можно перейти,
что считать «в пути») — в core/lifecycle.py, тут только их применение.

Три вещи, ради которых модуль существует:

1. Товар в пути. Подтверждённый, но не пришедший заказ вычитается из
   следующего расчёта — иначе агент каждое утро предлагает то же самое.
2. Сверка с приходом. Приход в учёте сам закрывает строки заказа, без
   человека. Отсюда настоящий срок поставки: от подтверждения до прихода.
3. Журнал. Каждый шаг — в order_events (кто, когда, по какому документу)
   и в audit_log (только на запись, требование ТЗ).

Подтверждает заказ только человек кнопкой в Telegram (закон 5): у
функции approve на входе telegram_id, который прислал сам Telegram, а
не текст от агента. Команда агента (scripts/zakaz.py) шаг approved
поставить не может — move() отказывает.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
from datetime import date, datetime
from decimal import Decimal
from typing import Dict, Iterable, List, Optional

from ..core import leadtime as LT
from ..core import lifecycle as L
from ..core.money import ZERO, fmt_auto, money, to_som
from ..core.order import LEAD_DAYS
from .queries import LINE_KEY, MERGE_KEY

# Приход без поставщика: в учёте имя пустое или «—». Это не поставщик —
# заказ ему не пишем, а его приход подходит к заказу любого поставщика.
# Без этого приходы не закрывали заказы, а заказы заводились «у никого».
# Базу из учёта OX выгрузка подписывает карточкой NO_SUPPLIER — та же
# «никто», поэтому её id и имя здесь же (найдено 24.10.2026).
NO_SUPPLIER = ("ox:none", "Без поставщика в OX")
_NOBODY = {"", "-", "—", NO_SUPPLIER[1].lower()}


def unknown_supplier(name: Optional[str], sid: Optional[str] = None) -> bool:
    return sid == NO_SUPPLIER[0] or (name or "").strip().lower() in _NOBODY


# Заказы одной заявки помечены одинаково: по поставщику на заказ, но
# лимит подтверждения — на всю бумагу (закон 5), см. approve().
ZAYAVKA_NOTE = "заявка {}"

SCHEMA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "schema.sql")


# ─────────────────────────── база ───────────────────────────

def _orders_ddl() -> str:
    text = open(SCHEMA, encoding="utf-8").read()
    m = re.search(r"CREATE TABLE IF NOT EXISTS orders \((.*?)\n\);", text, re.S)
    return "CREATE TABLE orders_new (" + m.group(1) + "\n);"


def _cols(con, table: str) -> List[str]:
    return [r[1] for r in con.execute("PRAGMA table_info({})".format(table))]


def ensure(con: sqlite3.Connection) -> None:
    """Довести базу до нужной схемы. Можно звать сколько угодно раз.

    Старая таблица orders не знала шагов confirmed/shipped/closed — CHECK
    в SQLite не меняется, поэтому таблица пересобирается с копированием
    строк. Новые таблицы и колонки добавляются без потери данных.
    """
    row = con.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='orders'").fetchone()
    if row and "'shipped'" not in row[0]:
        old = _cols(con, "orders")
        con.execute("PRAGMA foreign_keys=OFF")
        con.execute("DROP TABLE IF EXISTS orders_new")
        con.execute(_orders_ddl())
        keep = [c for c in old if c in _cols(con, "orders_new")]
        con.execute("INSERT INTO orders_new({0}) SELECT {0} FROM orders".format(",".join(keep)))
        con.execute("DROP TABLE orders")
        con.execute("ALTER TABLE orders_new RENAME TO orders")
        con.commit()
    with open(SCHEMA, encoding="utf-8") as fh:
        con.executescript(fh.read())
    if "rev" not in _cols(con, "orders"):
        try:
            con.execute("ALTER TABLE orders ADD COLUMN rev INTEGER NOT NULL DEFAULT 0")
        except sqlite3.OperationalError:
            # первая выкатка: колонку в ту же секунду добавила другая служба
            if "rev" not in _cols(con, "orders"):
                raise
    have = _cols(con, "order_lines")
    for col, ddl in (("name", "TEXT"), ("item_key", "TEXT"),
                     ("received_qty", "REAL NOT NULL DEFAULT 0")):
        if col not in have:
            con.execute("ALTER TABLE order_lines ADD COLUMN {} {}".format(col, ddl))
    con.commit()


def connect(db_path: str) -> sqlite3.Connection:
    con = sqlite3.connect(db_path, timeout=10)
    con.row_factory = sqlite3.Row
    ensure(con)
    return con


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _day(v) -> Optional[str]:
    if not v:
        return None
    return str(v)[:10]


def audit(con, action: str, actor: Optional[int] = None, order_id: Optional[int] = None,
          amount=None, before=None, after=None) -> None:
    con.execute(
        "INSERT INTO audit_log(ts, actor, action, order_id, amount_uzs, before_json, after_json) "
        "VALUES(?,?,?,?,?,?,?)",
        (_now(), actor, action, order_id, float(amount) if amount is not None else None,
         json.dumps(before, ensure_ascii=False, default=str) if before is not None else None,
         json.dumps(after, ensure_ascii=False, default=str) if after is not None else None))


def _event(con, order_id: int, status: str, actor: str = "", event_date=None,
           doc: str = "", note: str = "") -> None:
    con.execute(
        "INSERT INTO order_events(order_id, ts, status, event_date, actor, doc, note) "
        "VALUES(?,?,?,?,?,?,?)",
        (order_id, _now(), status, _day(event_date) or date.today().isoformat(),
         actor or None, doc or None, note or None))


# ─────────────────────────── люди ───────────────────────────

def user(con, tg_id) -> Optional[sqlite3.Row]:
    if tg_id is None:
        return None
    return con.execute("SELECT * FROM users WHERE telegram_id=? AND is_active=1",
                       (int(tg_id),)).fetchone()


def set_user(con, tg_id: int, name: str, role: str, limit=0, view_prices=False) -> None:
    con.execute(
        "INSERT INTO users(telegram_id, name, role, approve_limit_uzs, view_prices, is_active) "
        "VALUES(?,?,?,?,?,1) ON CONFLICT(telegram_id) DO UPDATE SET name=excluded.name, "
        "role=excluded.role, approve_limit_uzs=excluded.approve_limit_uzs, "
        "view_prices=excluded.view_prices, is_active=1",
        (int(tg_id), name, role, float(limit or 0), 1 if view_prices else 0))
    audit(con, "user_set", after={"telegram_id": tg_id, "name": name, "role": role,
                                  "limit": limit})
    con.commit()


# ─────────────────────────── поставщик ───────────────────────────

def supplier_id_for(con, name: str) -> str:
    """id поставщика по имени: сперва из учёта, иначе заводим свой «name:…»
    (так же делает ingest — чтобы приходы и заказы сходились)."""
    name = (name or "").strip() or "—"
    r = con.execute("SELECT id FROM suppliers WHERE lower(trim(name))=lower(?) "
                    "ORDER BY id LIKE 'name:%' LIMIT 1", (name,)).fetchone()
    if r:
        return r["id"]
    sid = "name:" + name
    con.execute("INSERT OR IGNORE INTO suppliers(id, name) VALUES(?,?)", (sid, name))
    return sid


def last_supplier_by_item(con) -> Dict[str, str]:
    """У кого товар брали последний раз — по ключу склейки."""
    out: Dict[str, str] = {}
    sql = """SELECT {key} AS id, s.name AS sup, s.id AS sid FROM purchases p
             JOIN items i ON i.id = p.item_id JOIN suppliers s ON s.id = p.supplier_id
             ORDER BY p.purchase_date, p.id""".format(key=MERGE_KEY)
    for r in con.execute(sql):
        if not unknown_supplier(r["sup"], r["sid"]):
            out[r["id"]] = r["sup"]
    return out


# ─────────────────────────── создание и подтверждение ───────────────────────────

def proposal_key(rows: Iterable[Dict], day: str, supplier: str) -> str:
    """Один и тот же расчёт в тот же день — один и тот же ключ.
    Второе нажатие «оформить» находит заказ, а не плодит дубль."""
    body = "|".join("{}:{}".format(r["id"], int(r["order_qty"]))
                    for r in sorted(rows, key=lambda r: str(r["id"])))
    return hashlib.sha1("{}|{}|{}".format(day, supplier, body).encode()).hexdigest()[:16]


def unit_price(r: Dict) -> Decimal:
    """Цена штуки строки расчёта, целыми сумами.

    Есть price — берём её. Строка старой бумаги без price — сумма ÷
    количество, округлённая до сума: тогда цена × количество сходится
    у бланка, заказа и итога одинаково.
    """
    if r.get("price") not in (None, ""):
        return to_som(r["price"])
    q = int(r.get("order_qty") or 0)
    return to_som(money(r.get("cost_total") or 0) / Decimal(q)) if q else ZERO


def create_draft(con, rows: List[Dict], supplier: str, actor_tg: Optional[int] = None,
                 actor_name: str = "", day: Optional[str] = None, note: str = "") -> Dict:
    """Записать заявку как заказ в шаге draft.

    rows — строки утреннего расчёта: id, name, order_qty, price, cost_total.
    Цена строки — закупочная за штуку из того же расчёта, в целых сумах;
    сумма строки = цена × количество, сумма заказа = сумма строк. Раньше
    цену получали делением суммы на количество с двумя знаками, и
    цена × количество расходилась с суммой заказа.
    """
    day = day or date.today().isoformat()
    rows = [r for r in rows if int(r.get("order_qty") or 0) > 0]
    if not rows:
        return {"id": None, "new": False, "reason": "строк нет"}
    key = proposal_key(rows, day, supplier)
    old = con.execute("SELECT id, status, total_uzs FROM orders WHERE proposal_key=?",
                      (key,)).fetchone()
    if old:
        return {"id": old["id"], "new": False, "status": old["status"],
                "total": money(old["total_uzs"])}
    price = {str(r["id"]): unit_price(r) for r in rows}
    total = sum((price[str(r["id"])] * int(r["order_qty"]) for r in rows), ZERO)
    sid = supplier_id_for(con, supplier)
    card = {}
    for r in rows:
        hit = con.execute("SELECT i.id FROM items i WHERE {} = ? ORDER BY i.id LIMIT 1"
                          .format(MERGE_KEY), (str(r["id"]),)).fetchone()
        if not hit:
            return {"id": None, "new": False,
                    "reason": "товара «{}» нет в справочнике — заказ не записан".format(
                        r.get("name") or r["id"])}
        card[str(r["id"])] = hit["id"]
    cur = con.execute(
        "INSERT INTO orders(supplier_id, created_at, status, total_uzs, proposal_key, "
        "created_by, note) VALUES(?,?,?,?,?,?,?)",
        (sid, _now(), "draft", float(total), key, actor_tg, note or None))
    oid = cur.lastrowid
    for r in rows:
        q = int(r["order_qty"])
        con.execute(
            "INSERT INTO order_lines(order_id, item_id, item_key, qty, price, currency, reason, name) "
            "VALUES(?,?,?,?,?,?,?,?)",
            (oid, card[str(r["id"])], str(r["id"]), q, float(price[str(r["id"])]), "UZS", "risk",
             r.get("name") or ""))
    _event(con, oid, "draft", actor_name or (str(actor_tg) if actor_tg else "agent"))
    audit(con, "order_draft", actor_tg, oid, total,
          after={"supplier": supplier, "lines": len(rows), "by": actor_name})
    con.commit()
    return {"id": oid, "new": True, "status": "draft", "total": total}


def approve(con, order_id: int, tg_id, cfg: Dict, rev: Optional[int] = None) -> Dict:
    """Подтвердить заказ. tg_id — от Telegram, из нажатия кнопки.

    Тест 15 ТЗ — права по роли и сумме. Тест 16 — второе нажатие
    отклоняется: шаг меняется только из draft, и UPDATE с условием на
    статус не даст двум нажатиям пройти даже одновременно.

    rev (24.11) — какую версию черновика человек видел, когда нажал: её
    несёт кнопка (knopki). Черновик с тех пор поправили — не утверждаем:
    человек подтверждает то, что видел, а не то, что стало. None — не
    проверять (вызов не от кнопки).

    Всё — под замком записи (BEGIN IMMEDIATE): правка черновика или другой
    части заявки не вклинится между проверкой права и записью.
    """
    con.commit()
    con.execute("BEGIN IMMEDIATE")
    try:
        r = _approve(con, order_id, tg_id, cfg, rev)
        if con.in_transaction:
            con.commit()
        return r
    except Exception:
        con.rollback()
        raise


def _approve(con, order_id: int, tg_id, cfg: Dict, rev: Optional[int]) -> Dict:
    o = con.execute("SELECT * FROM orders WHERE id=?", (order_id,)).fetchone()
    if not o:
        return {"ok": False, "reason": "нет заказа №{}".format(order_id)}
    if o["status"] != "draft":
        return {"ok": False, "reason": "заказ №{} уже {} — второй раз не подтверждаю".format(
            order_id, L.NAMES_RU.get(o["status"], o["status"]))}
    if rev is not None and int(o["rev"] or 0) != int(rev):
        audit(con, "approve_denied", int(tg_id) if tg_id else None, order_id, o["total_uzs"],
              after={"why": "устаревшая карточка", "card_rev": int(rev), "rev": int(o["rev"] or 0)})
        return {"ok": False, "reason": "заказ №{} поправили после этой карточки — утверждайте "
                                       "по новой карточке, там новая сумма".format(order_id)}
    u = user(con, tg_id)
    if not u:
        audit(con, "approve_denied", int(tg_id) if tg_id else None, order_id, o["total_uzs"],
              after={"why": "нет в списке"})
        con.commit()
        return {"ok": False, "reason": "вас нет в списке тех, кто подтверждает заказы"}
    # Лимит — на всю заявку, а не на её кусок. Заявка делится на заказы
    # по поставщику, и раньше каждый проверялся отдельно: бумагу на 12 млн
    # от трёх поставщиков по 4 млн кладовщик с пределом 5 млн утверждал
    # целиком — закон 5 обходился простым делением. Отклонённые и
    # отменённые части в сумму не входят.
    amount, parts = money(o["total_uzs"]), 1
    zayavka = (o["note"] or "").startswith(ZAYAVKA_NOTE.format(""))
    if zayavka:
        r = con.execute("SELECT COALESCE(SUM(total_uzs), 0) AS t, COUNT(*) AS n FROM orders "
                        "WHERE note = ? AND status NOT IN ('rejected', 'cancelled')",
                        (o["note"],)).fetchone()
        amount, parts = money(r["t"]), int(r["n"])
    limits = (cfg.get("big_order_uzs", 50_000_000), cfg.get("storekeeper_limit_uzs", 5_000_000),
              u["approve_limit_uzs"])
    v = L.can_approve(u["role"], amount, *limits)
    # Строка без цены даёт в сумму ноль, и бумага с такими строками
    # проходила под пределом кладовщика: сколько она стоит на самом деле,
    # не знает никто. Такую подтверждает только директор (ревью 24.10).
    if v.ok and u["role"] != "director":
        mine = ("o.note = ? AND o.status NOT IN ('rejected', 'cancelled')" if zayavka
                else "o.id = ?")
        n = con.execute("SELECT COUNT(*) FROM order_lines l JOIN orders o ON o.id = l.order_id "
                        "WHERE {} AND COALESCE(l.price, 0) <= 0".format(mine),
                        (o["note"] if zayavka else order_id,)).fetchone()[0]
        if n:
            v = L.Verdict(False, "в заявке есть строки без цены ({}) — сумма неизвестна, "
                                 "подтверждает только директор".format(n))
    # Предел — на день, а не на бумагу: иначе 12 млн режется на три
    # бумаги по 4 млн («document --limit 3»), и каждая проходит под
    # пределом 5 млн. Считаем, что этот человек уже подтвердил сегодня,
    # кроме частей этой же заявки — они уже в amount.
    if v.ok and u["role"] != "director":
        rest = ("AND (note IS NULL OR note != ?)" if zayavka else "AND id != ?")
        today = money(con.execute(
            "SELECT COALESCE(SUM(total_uzs), 0) FROM orders WHERE approved_by = ? "
            "AND substr(approved_at, 1, 10) = ? AND status NOT IN ('rejected', 'cancelled') "
            + rest, (u["telegram_id"], _now()[:10], o["note"] if zayavka else order_id)
        ).fetchone()[0])
        if today > ZERO:
            v2 = L.can_approve(u["role"], amount + today, *limits)
            if not v2.ok:
                v = L.Verdict(False, "сегодня вы уже подтвердили на {}, с этой бумагой выходит {}. "
                              "{}".format(fmt_auto(today), fmt_auto(amount + today),
                                          v2.reason[:1].upper() + v2.reason[1:]))
    if not v.ok:
        why = v.reason if parts == 1 else "{}: это {} — одна заявка из {} заказов, лимит на всю".format(
            v.reason, o["note"], parts)
        audit(con, "approve_denied", u["telegram_id"], order_id, o["total_uzs"],
              after={"why": why, "role": u["role"], "zayavka_total": str(amount)})
        con.commit()
        return {"ok": False, "reason": why}
    # Условие и на версию, а не только на шаг: с 24.11 черновик можно
    # поправить (set_line_qty). Замок выше это уже исключает; условие —
    # вторая страховка, если approve позовут внутри чужой транзакции.
    cur = con.execute("UPDATE orders SET status='approved', approved_by=?, approved_at=? "
                      "WHERE id=? AND status='draft' AND rev=?",
                      (u["telegram_id"], _now(), order_id, o["rev"]))
    if cur.rowcount != 1:
        now = con.execute("SELECT status FROM orders WHERE id=?", (order_id,)).fetchone()
        if now and now["status"] == "draft":
            return {"ok": False, "reason": "заказ №{} только что поправили — посмотрите новую "
                                           "карточку и нажмите ещё раз".format(order_id)}
        return {"ok": False, "reason": "заказ №{} уже подтверждён".format(order_id)}
    _event(con, order_id, "approved", u["name"])
    audit(con, "order_approved", u["telegram_id"], order_id, o["total_uzs"],
          before={"status": "draft"}, after={"status": "approved", "by": u["name"],
                                             "role": u["role"]})
    con.commit()
    return {"ok": True, "reason": "", "by": u["name"], "total": money(o["total_uzs"])}


def knopki(order_id: int, rev: int = 0) -> List[Dict]:
    """Ряд кнопок «Утвердить / Отклонить» под заказом.

    Один формат на всех: его ставит button_worker под записанной заявкой
    и zakaz.py karta под повторной карточкой, а ловит button_worker.decide.
    «Утвердить» несёт версию черновика (ok:N:rev): поправили после
    карточки — эта кнопка не утвердит. Старые кнопки ok:N (29.10) — это
    версия 0: работают, пока черновик не правили.
    """
    return [{"text": "✅ Утвердить заказ №{}".format(order_id),
             "callback_data": "ok:{}:{}".format(order_id, int(rev or 0))},
            {"text": "✖ Отклонить", "callback_data": "no:{}".format(order_id)}]


def razobrat_knopku(data: str):
    """«ok:7», «ok:7:2», «no:7» → (вид, номер, версия или None). Кривое — None."""
    parts = (data or "").split(":")
    try:
        if parts[0] not in ("ok", "no") or len(parts) not in (2, 3):
            return None
        n = int(parts[1])
        rev = int(parts[2]) if len(parts) == 3 else None
    except (ValueError, IndexError):
        return None
    if parts[0] == "ok" and rev is None:
        rev = 0                     # старая кнопка: утверждает только неправленый черновик
    return parts[0], n, rev


def _one(con, order_id: int) -> Optional[Dict]:
    o = con.execute("SELECT o.*, COALESCE(s.name, o.supplier_id) AS supplier FROM orders o "
                    "LEFT JOIN suppliers s ON s.id = o.supplier_id WHERE o.id=?",
                    (order_id,)).fetchone()
    if not o:
        return None
    d = dict(o)
    d["lines"] = [dict(r) for r in con.execute(
        "SELECT id, COALESCE(item_key, item_id) AS item_id, name, qty, price FROM order_lines "
        "WHERE order_id=? ORDER BY id", (order_id,))]
    return d


# Пометка правки черновика в order_events: по ней карточка и итог дня
# находят правку среди прочих записей шага draft.
PRAVKA = "правка:"
PRICHINA = "; причина: "
MAX_QTY = 100_000


def karta(con, order_id: int, today: Optional[date] = None) -> Dict:
    """Карточка черновика для группы: что утверждают и кнопки под ней.

    Зачем (24.11): человек спросил «где кнопка?», а она висела под
    сообщением 26-дневной давности. Карточку можно прислать заново —
    кнопки те же (knopki), право проверяет button_worker при нажатии,
    повторное «да» отсекает approve (шаг меняется только из draft).
    Числа — из базы, как записаны: цена строки × количество, сумма заказа.

    {"ok", "reason", "text", "markup"}; ok=False — заказа нет или он уже
    не черновик, тогда кнопки не нужны.
    """
    today = today or date.today()
    o = _one(con, order_id)
    if not o:
        return {"ok": False, "reason": "нет заказа №{}".format(order_id)}
    if o["status"] != "draft":
        return {"ok": False, "reason": "заказ №{} уже {} — кнопки не нужны".format(
            order_id, L.NAMES_RU.get(o["status"], o["status"]))}
    made = date.fromisoformat(str(o["created_at"])[:10])
    out = ["Заказ №{} у {} ждёт «да» с {} ({} дн.).".format(
        order_id, o["supplier"], made.strftime("%d.%m"), (today - made).days), ""]
    for i, ln in enumerate(o["lines"], 1):
        q = int(money(ln["qty"]))
        p = money(ln["price"])
        if p > ZERO:
            out.append("{}. {} — {} шт по {} = {}".format(
                i, ln["name"] or ln["item_id"], q, fmt_auto(p), fmt_auto(p * q)))
        else:
            out.append("{}. {} — {} шт, цены закупки нет".format(i, ln["name"] or ln["item_id"], q))
    out.append("")
    total = money(o["total_uzs"])
    bez = sum(1 for ln in o["lines"] if money(ln["price"]) <= ZERO)
    if total <= ZERO:
        out.append("Итого не посчитано: у строк нет закупочной цены.")
    elif bez:
        out.append("Итого: {} — без {} строк без цены, их сумма неизвестна.".format(fmt_auto(total), bez))
    else:
        out.append("Итого: {}.".format(fmt_auto(total)))
    ed = con.execute("SELECT event_date, note FROM order_events WHERE order_id=? "
                     "AND status='draft' AND note LIKE ? ORDER BY id DESC LIMIT 1",
                     (order_id, PRAVKA + "%")).fetchone()
    if ed:
        # Без причины: её пересказывает агент, а карточка — официальная
        # бумага бота рядом с кнопкой. Причина — в истории (zakaz show).
        out.append("Последняя правка {}: {}.".format(
            date.fromisoformat(ed["event_date"][:10]).strftime("%d.%m"),
            ed["note"][len(PRAVKA):].split(PRICHINA)[0].strip()))
    out.append("Утвердить может тот, у кого есть право на эту сумму — проверю при нажатии. "
               "Второй раз заказ не утвердится{}.".format(
                   ", а кнопки старых карточек после правки не сработают" if o["rev"] else
                   "; старые кнопки этого заказа тоже работают"))
    return {"ok": True, "reason": "", "text": "\n".join(out),
            "markup": json.dumps({"inline_keyboard": [knopki(order_id, o["rev"])]}, ensure_ascii=False)}


def set_line_qty(con, order_id: int, line_no: int, qty, actor_name: str, actor_tg: Optional[int],
                 why: str, extra: Optional[Dict] = None) -> Dict:
    """Поменять количество в строке ЧЕРНОВИКА. Не подтверждает ничего.

    line_no — номер строки, как в карточке и в «zakaz show» (с 1). Сумма
    строки и заказа — тем же правилом, что create_draft: цена строки (как
    записана) × количество, заказ = сумма строк. Версия черновика (rev)
    растёт: кнопки старых карточек его больше не утвердят (approve).
    Журнал: order_events (шаг draft, «правка: …» — было → стало, кто
    просил; причина) и audit_log (order_qty_edit, до и после, extra —
    например, номер сообщения человека).

    Кто вправе просить правку — решает вызывающий (scripts/zakaz.py по
    zashita.zakaz_pravka); здесь — только что можно править: черновик.
    Утвердить после правки — только человек кнопкой, approve проверит
    право на новую сумму.
    """
    why = (why or "").strip()
    if not why:
        return {"ok": False, "reason": "нужна причина правки: она идёт в историю заказа"}
    try:
        new = int(str(qty).strip())
    except (TypeError, ValueError):
        return {"ok": False, "reason": "количество — целое число штук, а пришло «{}»".format(qty)}
    if new <= 0 or new > MAX_QTY:
        return {"ok": False, "reason": "количество должно быть от 1 до {} шт; убрать строку — "
                                       "отклонить заказ кнопкой и собрать заново".format(MAX_QTY)}
    con.commit()
    # Замок записи на всё чтение-и-запись: две правки или правка и «да»
    # одновременно не перепишут друг друга.
    con.execute("BEGIN IMMEDIATE")
    try:
        r = _set_line_qty(con, order_id, int(line_no), new, actor_name, actor_tg, why, extra or {})
        if r["ok"]:
            con.commit()
        else:
            con.rollback()
        return r
    except Exception:
        con.rollback()
        raise


def _set_line_qty(con, order_id, line_no, new, actor_name, actor_tg, why, extra) -> Dict:
    o = _one(con, order_id)
    if not o:
        return {"ok": False, "reason": "нет заказа №{}".format(order_id)}
    if o["status"] != "draft":
        return {"ok": False, "reason": "заказ №{} уже {} — править можно только черновик, "
                                       "который ещё не утвердили".format(
                                           order_id, L.NAMES_RU.get(o["status"], o["status"]))}
    if not 1 <= line_no <= len(o["lines"]):
        return {"ok": False, "reason": "в заказе №{} строк {}, а не {}".format(
            order_id, len(o["lines"]), line_no)}
    ln = o["lines"][line_no - 1]
    old = int(money(ln["qty"]))
    if old == new:
        return {"ok": False, "reason": "в строке {} и так {} шт".format(line_no, new)}
    # Правка — поправить, а не заказать другое: больше чем вдесятеро (и
    # больше сотни) — это новый заказ, его собирают заново.
    if new > max(old * 10, 100):
        return {"ok": False, "reason": "{} → {} шт — это уже другой заказ: правкой — не больше "
                                       "чем вдесятеро; отклоните и соберите заново".format(old, new)}
    old_total = money(o["total_uzs"])
    total = to_som(sum((money(x["price"]) * (new if x["id"] == ln["id"] else int(money(x["qty"])))
                        for x in o["lines"]), ZERO))
    name = ln["name"] or ln["item_id"]
    cur = con.execute("UPDATE orders SET total_uzs=?, rev=rev+1 WHERE id=? AND status='draft' AND rev=?",
                      (float(total), order_id, o["rev"]))
    if cur.rowcount != 1:
        return {"ok": False, "reason": "заказ №{} только что изменили — посмотрите и "
                                       "повторите".format(order_id)}
    con.execute("UPDATE order_lines SET qty=? WHERE id=? AND order_id=?", (new, ln["id"], order_id))
    note = "{} строка {} «{}»: {} → {} шт, сумма {} → {}; просил {}{}{}".format(
        PRAVKA, line_no, name, old, new, fmt_auto(old_total), fmt_auto(total),
        actor_name or "—", PRICHINA, why[:300])
    _event(con, order_id, "draft", actor_name or "agent", note=note)
    audit(con, "order_qty_edit", int(actor_tg) if actor_tg else None, order_id, total,
          before={"line": line_no, "item": ln["item_id"], "qty": old, "total": str(old_total),
                  "rev": int(o["rev"] or 0)},
          after=dict({"line": line_no, "item": ln["item_id"], "qty": new, "total": str(total),
                      "rev": int(o["rev"] or 0) + 1, "by": actor_name, "why": why[:300]}, **extra))
    return {"ok": True, "reason": "", "name": name, "old": old, "new": new,
            "old_total": old_total, "total": total, "rev": int(o["rev"] or 0) + 1}


def reject(con, order_id: int, tg_id, why: str = "") -> Dict:
    o = con.execute("SELECT * FROM orders WHERE id=?", (order_id,)).fetchone()
    u = user(con, tg_id)
    if not o:
        return {"ok": False, "reason": "нет заказа №{}".format(order_id)}
    if not u or u["role"] not in ("director", "supply"):
        return {"ok": False, "reason": "отклонить может директор или снабженец"}
    cur = con.execute("UPDATE orders SET status='rejected' WHERE id=? AND status='draft'",
                      (order_id,))
    if cur.rowcount != 1:
        return {"ok": False, "reason": "заказ №{} уже {}".format(
            order_id, L.NAMES_RU.get(o["status"], o["status"]))}
    _event(con, order_id, "rejected", u["name"], note=why)
    audit(con, "order_rejected", u["telegram_id"], order_id, o["total_uzs"],
          after={"why": why})
    con.commit()
    return {"ok": True, "reason": ""}


def move(con, order_id: int, new: str, actor: str = "agent", event_date=None,
         doc: str = "", note: str = "", eta=None) -> Dict:
    """Отметить шаг-факт: отправлен, поставщик подтвердил, отгружен, пришёл.

    Подтвердить или отклонить отсюда нельзя — это решение о деньгах,
    только кнопкой человека.
    """
    if new in L.HUMAN_ONLY:
        return {"ok": False, "reason": "подтверждает или отклоняет только человек кнопкой в Telegram"}
    o = con.execute("SELECT * FROM orders WHERE id=?", (order_id,)).fetchone()
    if not o:
        return {"ok": False, "reason": "нет заказа №{}".format(order_id)}
    v = L.can_move(o["status"], new)
    if not v.ok:
        return {"ok": False, "reason": v.reason}
    sets, args = ["status=?"], [new]
    if eta:
        sets.append("promised_date=?"); args.append(_day(eta))
    if new == "received":
        sets.append("received_date=?"); args.append(_day(event_date) or date.today().isoformat())
    args += [order_id, o["status"]]
    cur = con.execute("UPDATE orders SET {} WHERE id=? AND status=?".format(", ".join(sets)), args)
    if cur.rowcount != 1:
        return {"ok": False, "reason": "заказ №{} только что изменили — повторите".format(order_id)}
    _event(con, order_id, new, actor, event_date, doc, note)
    audit(con, "order_" + new, None, order_id, o["total_uzs"],
          before={"status": o["status"]},
          after={"status": new, "by": actor, "doc": doc, "date": _day(event_date), "eta": _day(eta)})
    con.commit()
    return {"ok": True, "reason": ""}


def set_eta(con, order_id: int, eta, actor: str = "agent", doc: str = "") -> Dict:
    o = con.execute("SELECT * FROM orders WHERE id=?", (order_id,)).fetchone()
    if not o:
        return {"ok": False, "reason": "нет заказа №{}".format(order_id)}
    if o["status"] not in L.OPEN:
        return {"ok": False, "reason": "срок прихода ставится открытому заказу"}
    con.execute("UPDATE orders SET promised_date=? WHERE id=?", (_day(eta), order_id))
    _event(con, order_id, o["status"], actor, doc=doc, note="обещают привезти {}".format(_day(eta)))
    audit(con, "order_eta", None, order_id, None,
          before={"eta": o["promised_date"]}, after={"eta": _day(eta), "by": actor, "doc": doc})
    con.commit()
    return {"ok": True, "reason": ""}


# ─────────────────────────── в пути и приход ───────────────────────────

def in_transit(con) -> Dict[str, Decimal]:
    """Сколько каждого товара заказано и ещё не пришло."""
    q = """SELECT {lk} AS id, SUM(MAX(l.qty - l.received_qty, 0)) AS left
           FROM order_lines l JOIN orders o ON o.id = l.order_id
           LEFT JOIN items i ON i.id = l.item_id
           WHERE o.status IN ({m}) GROUP BY {lk}""".format(lk=LINE_KEY, m=",".join("?" * len(L.OPEN)))
    return {r["id"]: money(r["left"]) for r in con.execute(q, L.OPEN) if r["left"]}


def in_transit_orders(con) -> Dict[str, List[int]]:
    q = """SELECT DISTINCT {lk} AS id, o.id AS oid FROM order_lines l
           JOIN orders o ON o.id = l.order_id LEFT JOIN items i ON i.id = l.item_id
           WHERE o.status IN ({m})
           AND l.qty > l.received_qty ORDER BY o.id""".format(lk=LINE_KEY, m=",".join("?" * len(L.OPEN)))
    out: Dict[str, List[int]] = {}
    for r in con.execute(q, L.OPEN):
        out.setdefault(r["id"], []).append(r["oid"])
    return out


def match_arrivals(con) -> List[Dict]:
    """Сопоставить приходы учёта с нашими заказами и закрыть пришедшие.

    Пересчитывается с нуля каждый раз — результат не зависит от того,
    сколько раз запускали. Приход идёт старейшему заказу на этот товар
    (FIFO), не раньше даты подтверждения. Поставщик должен совпасть;
    приход без поставщика (unknown_supplier: «—» в учёте, «Без поставщика
    в OX») подходит любому — его часто не указывают. И наоборот: заказ,
    записанный на «—» (поставщик товара неизвестен), закрывает приход
    от любого поставщика.

    Честная граница: если подтвердили заказ, а следом пришёл товар по
    старому заказу, сделанному мимо агента, приход засчитается сюда.
    Человек это увидит в списке заказов и поправит.
    """
    orders = con.execute(
        "SELECT * FROM orders WHERE status IN ({}) AND approved_at IS NOT NULL "
        "ORDER BY approved_at, id".format(",".join("?" * (len(L.OPEN) + 2))),
        L.OPEN + ("received", "closed")).fetchall()
    if not orders:
        return []
    start = min(_day(o["approved_at"]) for o in orders)
    arr: Dict[str, List[List]] = {}
    sql = """SELECT {key} AS id, p.purchase_date AS d, p.qty AS q, p.supplier_id AS sid,
                    COALESCE(s.name, '') AS sname
             FROM purchases p JOIN items i ON i.id = p.item_id
             LEFT JOIN suppliers s ON s.id = p.supplier_id
             WHERE p.purchase_date >= ? ORDER BY p.purchase_date, p.id""".format(key=MERGE_KEY)
    for r in con.execute(sql, (start,)):
        arr.setdefault(r["id"], []).append([r["d"], money(r["q"]), r["sid"], r["sname"]])

    sup_name = {r["id"]: r["name"] for r in con.execute("SELECT id, name FROM suppliers")}
    changes = []
    for o in orders:
        since = _day(o["approved_at"])
        anyone = unknown_supplier(sup_name.get(o["supplier_id"]), o["supplier_id"])
        last_day, done = None, True
        for ln in con.execute("SELECT l.*, {lk} AS cur_key FROM order_lines l "
                              "LEFT JOIN items i ON i.id = l.item_id WHERE l.order_id=?"
                              .format(lk=LINE_KEY), (o["id"],)).fetchall():
            need, got = money(ln["qty"]), ZERO
            for a in arr.get(ln["cur_key"], []):
                if got >= need:
                    break
                d, q, sid, sname = a
                if d < since or q <= ZERO:
                    continue
                if not anyone and sid != o["supplier_id"] and not unknown_supplier(sname, sid):
                    continue
                take = min(q, need - got)
                a[1] = q - take
                got += take
                last_day = max(last_day or d, d)
            con.execute("UPDATE order_lines SET received_qty=? WHERE id=?", (float(got), ln["id"]))
            if got < need:
                done = False
        if done and o["status"] in L.OPEN:
            r = move(con, o["id"], "received", "учёт", last_day,
                     note="все строки пришли по приходам учёта")
            changes.append({"order": o["id"], "received": last_day, "ok": r["ok"]})
    con.commit()
    return changes


# ─────────────────────────── срок поставки ───────────────────────────

def lead_history(con, supplier_id: Optional[str] = None) -> List[Dict]:
    q = ("SELECT approved_at, received_date FROM orders WHERE status IN ('received','closed') "
         "AND approved_at IS NOT NULL AND received_date IS NOT NULL")
    args: list = []
    if supplier_id:
        q += " AND supplier_id=?"; args.append(supplier_id)
    return [{"ordered": _day(r["approved_at"]), "received": _day(r["received_date"])}
            for r in con.execute(q, args)]


def lead_stats(con, cfg: Dict, supplier_id: Optional[str] = None) -> LT.LeadStats:
    return LT.lead_time_stats(lead_history(con, supplier_id), cfg.get("lead_days", LEAD_DAYS),
                              cfg.get("leadtime_min_orders", 3), cfg.get("leadtime_sample", 10))


STAGES = (("approved", "sent"), ("sent", "confirmed"), ("confirmed", "shipped"),
          ("shipped", "received"))


def stage_days(con) -> Dict[str, List[int]]:
    """Сколько дней занимает каждый этап — по датам из документов.
    «Дорога» и «поставщик собирает» — разные беды, их полезно видеть врозь."""
    out: Dict[str, List[int]] = {"{}→{}".format(a, b): [] for a, b in STAGES}
    per: Dict[int, Dict[str, str]] = {}
    for r in con.execute("SELECT order_id, status, event_date FROM order_events ORDER BY id"):
        per.setdefault(r["order_id"], {}).setdefault(r["status"], r["event_date"])
    for steps in per.values():
        for a, b in STAGES:
            if steps.get(a) and steps.get(b):
                d = (date.fromisoformat(steps[b][:10]) - date.fromisoformat(steps[a][:10])).days
                if d >= 0:
                    out["{}→{}".format(a, b)].append(d)
    return out


# ─────────────────────────── чтение ───────────────────────────

def listing(con, statuses: Optional[Iterable[str]] = None, limit: int = 50) -> List[Dict]:
    q = ("SELECT o.*, COALESCE(s.name, o.supplier_id) AS supplier FROM orders o "
         "LEFT JOIN suppliers s ON s.id = o.supplier_id")
    args: list = []
    if statuses:
        st = list(statuses)
        q += " WHERE o.status IN ({})".format(",".join("?" * len(st))); args += st
    q += " ORDER BY o.id DESC LIMIT ?"; args.append(limit)
    out = []
    for o in con.execute(q, args).fetchall():
        lines = [dict(r) for r in con.execute(
            "SELECT COALESCE(item_key, item_id) AS item_id, name, qty, price, received_qty "
            "FROM order_lines WHERE order_id=? "
            "ORDER BY id", (o["id"],))]
        events = [dict(r) for r in con.execute(
            "SELECT status, event_date, actor, doc, note FROM order_events WHERE order_id=? "
            "ORDER BY id", (o["id"],))]
        d = dict(o)
        d["lines"], d["events"] = lines, events
        d["qty"] = sum(money(l["qty"]) for l in lines)
        d["received_qty"] = sum(money(l["received_qty"]) for l in lines)
        out.append(d)
    return out
