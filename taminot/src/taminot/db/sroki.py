"""Сроки оплаты долгов поставщикам и история оплат: чтение и запись.

Importers: web/server.py (POST /api/srok), web/pages.py (раздел «Долги»,
карточка поставщика), jobs/zakazy.py (платежи, «Сегодня»),
scripts/raspisanie.py (напоминание в группу), scripts/postavshiki.py
(ask.sh debts).

Счёт — core/dolg.py (k_oplate, stadiya, komu_napomnit). Здесь — откуда
берутся числа:
  долг сейчас — тот же, что на странице долгов: у OX карточки, склеенные
                по имени (DL.ox_kartochki), у учёта — итог поставщика
                после зачёта (DL.svod);
  оплаты      — у OX события ox_oplaty (ingest/ox.py): разница снимков
                накладных между выгрузками, дата — когда оплату заметила
                выгрузка. У учёта истории оплат нет — пусто.

Срок назначает и снимает только человек из дашборда: деньги решает
человек (закон 5). Срок — на сумму: не указали — на весь долг того дня.
Так новая накладная после назначения не раздувает обещанное.
"""
from __future__ import annotations

import re
import sqlite3
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Dict, List, Optional, Tuple

from ..core import dolg as DL
from ..core.money import ZERO, fmt_auto, money, to_som, uz_units

MAX_DNEY = 365          # дальше года срок не назначаем
MAX_PRIM = 200          # примечание к сроку, символов
_CHISLO = re.compile(r"-?[0-9][0-9 \u00a0]*([.,][0-9]+)?")


class Otkaz(Exception):
    """Срок не принят: ru/uz — почему, для человека."""

    def __init__(self, ru: str, uz: str):
        super().__init__(ru)
        self.ru, self.uz = ru, uz


def za_dney(cfg: Dict) -> int:
    """За сколько дней до срока напоминать — настройка napominat_za_dney (3)."""
    try:
        return max(0, int(cfg.get("napominat_za_dney", 3)))
    except (TypeError, ValueError):
        return 3


def _has(con, table: str) -> bool:
    return con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
                       (table,)).fetchone() is not None


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def dolgi(con) -> Dict[str, Decimal]:
    """Сколько мы должны каждому поставщику сейчас, по имени, только плюс."""
    if _has(con, "ox_supplier_debts"):
        d, _ = DL.ox_kartochki(dict(r) for r in con.execute(
            "SELECT d.*, s.name FROM ox_supplier_debts d "
            "LEFT JOIN suppliers s ON s.id = d.supplier_id WHERE d.total != 0"))
        return {x["name"]: x["total"] for x in d}
    if _has(con, "billz_supplier_orders"):
        sv = DL.svod(DL.ostatki(DL.iz_billz(con.execute("SELECT * FROM billz_supplier_orders"))))
        return {x.name: x.net for x in sv if x.net > ZERO}
    return {}


def _srok(r) -> DL.Srok:
    return DL.Srok(supplier=r["supplier"], srok=r["srok"], summa=r["summa"], sozdano=r["sozdano"],
                   id=r["id"], kto=r["kto"], primechanie=r["primechanie"] or "",
                   napomnili=r["napomnili"])


def aktivnye(con) -> List[DL.Srok]:
    if not _has(con, "dolg_sroki"):
        return []
    return [_srok(r) for r in con.execute(
        "SELECT * FROM dolg_sroki WHERE status = 'aktiv' ORDER BY srok, supplier")]


def _imena(con) -> Dict[str, str]:
    return {str(r[0]): r[1] or "—" for r in con.execute("SELECT id, name FROM suppliers")}


def oplaty(con, na_postavshika: int = 50) -> Dict[str, List[Dict]]:
    """История оплат по имени поставщика, свежие сверху. У учёта — пусто."""
    if not _has(con, "ox_oplaty"):
        return {}
    im = _imena(con)
    out: Dict[str, List[Dict]] = {}
    for r in con.execute("SELECT * FROM ox_oplaty ORDER BY zamecheno DESC, id DESC"):
        xs = out.setdefault(im.get(str(r["supplier_id"]), "—"), [])
        if len(xs) < na_postavshika:
            xs.append(dict(r))
    return out


def oplacheno_posle(con, sroki: List[DL.Srok]) -> Dict[str, Decimal]:
    """Сколько закрыто у каждого поставщика после назначения его срока.

    Считаем всё, что выгрузка заметила позже назначения: оплаты, отмены и
    закрытые накладные. Оплата, которую сделали до назначения, а выгрузка
    увидела после, тоже попадёт сюда: дат оплат учёт не отдаёт.
    """
    if not sroki or not _has(con, "ox_oplaty"):
        return {}
    im = _imena(con)
    s_by = {s.supplier: s.sozdano for s in sroki}
    out: Dict[str, Decimal] = {}
    for r in con.execute("SELECT supplier_id, summa, zamecheno FROM ox_oplaty"):
        name = im.get(str(r["supplier_id"]))
        since = s_by.get(name)
        if since is not None and (r["zamecheno"] or "") >= since:
            out[name] = out.get(name, ZERO) + to_som(r["summa"])
    return out


def nakladnye(con) -> Dict[str, List[Dict]]:
    """Накладные с долгом по имени поставщика, старые сверху (OX)."""
    if not _has(con, "ox_debt_docs"):
        return {}
    im = _imena(con)
    out: Dict[str, List[Dict]] = {}
    for r in con.execute("SELECT * FROM ox_debt_docs ORDER BY import_time, doc_id"):
        out.setdefault(im.get(str(r["supplier_id"]), "—"), []).append(dict(r))
    return out


def istoriya_s(con) -> Optional[str]:
    """С какой выгрузки копится история оплат (ISO), None — ещё ни одной."""
    if not _has(con, "ingest_log"):
        return None
    r = con.execute("SELECT MIN(received_at) FROM ingest_log "
                    "WHERE kind = 'oplaty' AND status = 'ok'").fetchone()
    return r[0] if r and r[0] else None


def srez(con, today: Optional[date] = None, za_dney: int = 3) -> Dict[str, Dict]:
    """Действующие сроки по имени поставщика: срок, долг, сколько осталось, стадия."""
    today = today or date.today()
    sroki = aktivnye(con)
    if not sroki:
        return {}
    dl = dolgi(con)
    op = oplacheno_posle(con, sroki)
    out: Dict[str, Dict] = {}
    for s in sroki:
        d, o = dl.get(s.supplier, ZERO), op.get(s.supplier, ZERO)
        out[s.supplier] = {"srok": s, "dolg": d, "oplacheno": o,
                           "ostalos": DL.k_oplate(s, d, o),
                           "stadiya": DL.stadiya(s, d, o, today, za_dney),
                           "dney": DL.dney_do(s, today)}
    return out


# ─────────────────────────── запись ───────────────────────────

def naznachit(con, supplier: str, srok, summa=None, primechanie: str = "", kto: str = "",
              today: Optional[date] = None) -> Dict:
    """Назначить срок. Прежний срок поставщика закрывается (zamenyon)."""
    today = today or date.today()
    supplier = " ".join(str(supplier or "").split())
    d = dolgi(con).get(supplier, ZERO)
    if d <= ZERO:
        raise Otkaz("Поставщику «{}» мы сейчас ничего не должны — срок назначать не к чему.".format(supplier or "—"),
                    "«{}» yetkazib beruvchiga hozir qarzimiz yoʻq — muddat belgilashga asos yoʻq.".format(
                        supplier or "—"))
    try:
        sd = date.fromisoformat(str(srok or "")[:10])
    except ValueError:
        raise Otkaz("Не понял дату срока.", "Muddat sanasini tushunmadim.")
    if sd < today:
        raise Otkaz("Этот день уже прошёл — выберите сегодня или позже.",
                    "Bu kun oʻtib ketgan — bugun yoki keyinroq kunni tanlang.")
    if sd > today + timedelta(days=MAX_DNEY):
        raise Otkaz("Срок дальше чем через год — так далеко не назначаем.",
                    "Muddat bir yildan uzoq — bunchalik uzoq belgilanmaydi.")
    if summa is None or str(summa).strip() == "":
        s = d
    else:
        if isinstance(summa, bool) or not _CHISLO.fullmatch(str(summa).strip()):
            raise Otkaz("Не понял сумму — нужны только цифры.", "Summani tushunmadim — faqat raqamlar kerak.")
        s = to_som(money(summa))
        if s <= ZERO:
            raise Otkaz("Сумма должна быть больше нуля.", "Summa noldan katta boʻlishi kerak.")
        if s > d:
            raise Otkaz("Сумма больше долга — мы должны {}. Больше, чем должны, платить не надо.".format(fmt_auto(d)),
                        "Summa qarzdan katta — qarzimiz {}. Qarzdan ortiq toʻlanmaydi.".format(uz_units(fmt_auto(d))))
    prim = " ".join(str(primechanie or "").split())
    if len(prim) > MAX_PRIM:
        raise Otkaz("Примечание длиннее {} символов.".format(MAX_PRIM),
                    "Izoh {} belgidan uzun.".format(MAX_PRIM))
    now = _now()
    with con:
        con.execute("UPDATE dolg_sroki SET status = 'zamenyon', zakryto = ?, kto_zakryl = ? "
                    "WHERE supplier = ? AND status = 'aktiv'", (now, kto, supplier))
        cur = con.execute(
            "INSERT INTO dolg_sroki(supplier, srok, summa, dolg_pri, primechanie, kto, sozdano) "
            "VALUES(?,?,?,?,?,?,?)", (supplier, sd.isoformat(), float(s), float(d), prim, kto, now))
    return {"id": cur.lastrowid, "supplier": supplier, "srok": sd.isoformat(),
            "summa": float(s), "dolg": float(d)}


def snyat(con, supplier: str, kto: str = "") -> Dict:
    supplier = " ".join(str(supplier or "").split())
    with con:
        n = con.execute("UPDATE dolg_sroki SET status = 'snyat', zakryto = ?, kto_zakryl = ? "
                        "WHERE supplier = ? AND status = 'aktiv'", (_now(), kto, supplier)).rowcount
    if not n:
        raise Otkaz("У поставщика нет срока — снимать нечего.",
                    "Yetkazib beruvchida muddat yoʻq — olib tashlashga hech narsa yoʻq.")
    return {"supplier": supplier, "snyat": True}


def otmetit(con, napomnili: List[Tuple[int, str]]) -> None:
    """Напоминание ушло: (id срока, стадия). Стадия SEGODNYA пишется как SKORO."""
    now = _now()
    with con:
        con.executemany("UPDATE dolg_sroki SET napomnili = ?, napomnili_v = ? WHERE id = ?",
                        [(DL.PROSROCHEN if st == DL.PROSROCHEN else DL.SKORO, now, i)
                         for i, st in napomnili])


def zakryt_oplachennye(con, today: Optional[date] = None, za_dney: int = 3) -> int:
    """Срок прошёл, а платить уже нечего — закрыть: в списках он больше не нужен."""
    today = today or date.today()
    ids = [v["srok"].id for v in srez(con, today, za_dney).values()
           if v["stadiya"] == DL.OPLACHEN and v["dney"] < 0]
    if ids:
        with con:
            con.executemany("UPDATE dolg_sroki SET status = 'oplachen', zakryto = ?, kto_zakryl = 'учёт' "
                            "WHERE id = ?", [(_now(), i) for i in ids])
    return len(ids)
