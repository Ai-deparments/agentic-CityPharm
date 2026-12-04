"""Долги с поставщиками в обе стороны: кто кому должен и сколько.

Importers: web/pages.py (раздел «Долги», поставщики, план), jobs/zakazy.py
(календарь платежей), db/sroki.py (сроки оплаты), ingest/ox.py (оплаты
по снимкам накладных), tests/test_dolg.py.

Требование 26.10.2026: видеть не только «мы должны поставщику», но и
«поставщик должен нам». Пример заказчика: за приход должны были 200 млн,
заплатили 250 — поставщик должен нам 50.

Остаток по заказу поставщику:

    (сумма заказа − вернули товаром) − (оплатили − поставщик вернул деньгами)

  плюс  — мы должны поставщику;
  минус — поставщик должен нам: переплатили или вернули товар после оплаты.

Непринятый заказ товара нам не дал — долга за товар по нему нет. Но если
по нему уже платили, это аванс: поставщик должен нам товар или деньги.

По поставщику остатки складываются с зачётом: +30 млн по одному заказу и
−50 по другому — это «поставщик должен нам 20», а не «мы должны 30 и нам
50». Так же 24.10 решили для авансов OX (ревью): две карточки одного
поставщика с +5 и −1 давали «долг 5 и аванс 1» вместо «долг 4».

Что показали живые данные Billz 26.10.2026 (только чтение, проба по
счётчикам, без сумм):
  * возврат поставщику — отдельный документ returned_supplier_order со
    ссылкой на исходный заказ; его сумма уже сидит в total_returned_amount
    исходного (6 из 6 сошлись). Второй раз его не считаем;
  * у принятых заказов сумма — за принятое количество (заказано = принято
    у всех), так что «сумма − возврат» и есть цена товара, что у нас;
  * возврата денег поставщиком (returned_payments) Billz не отметил ни
    разу. Поэтому «вернули товар после оплаты» значит «поставщик должен
    нам», пока деньги не вернут и это не отметят;
  * в карточке поставщика долг и баланс — 0 у всех: долг Billz там не ведёт;
  * почти все «вернули товар после оплаты» — заказ вернули целиком в
    первые дни после того, как его завели. Так в учёте исправляют ошибку
    ввода: возвращают заказ и заводят заново. Если оплату отметили и на
    новом заказе, «долг нам» по старому не настоящий. Такие помечаем
    (Ostatok.ves) и просим проверить первыми.

Под вопросом (Ostatok.vopros) — два случая, где по отметкам не понять,
кто кому должен на самом деле:
  * аванс: оплатили, а товар не принят. Либо товар ещё едет, либо его
    приняли другим заказом — тогда эта оплата закрывает тот заказ. На
    живых данных такой висел больше полугода;
  * вернули весь заказ после оплаты — частое исправление ввода (выше).
Их показываем отдельно и просим проверить, но в «должен нам», в итоги и в
зачёт не берём. До ревью 26.10 аванс зачитывался против настоящего долга
за принятый товар, и тот молча пропадал из «мы должны».

Отметка об оплате в учёте — не банк: за границу платят мимо учёта. Поэтому
всё здесь — «по отметкам учёта», и сверка с бухгалтерией пишется в тексте.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Dict, Iterable, List, Mapping, Optional, Tuple

from .money import ZERO, Number, money, to_som

MY = "we"         # мы должны поставщику
ON = "they"       # поставщик должен нам

# Почему вышел остаток. Для текста человеку: «переплатили» и «вернули
# товар после оплаты» — разные разговоры с поставщиком.
UNPAID = "unpaid"         # оплачено меньше, чем стоит принятый товар
OVERPAID = "overpaid"     # оплачено больше суммы заказа
RETURNED = "returned"     # оплатили, потом вернули часть товара
ADVANCE = "advance"       # оплатили, а товар ещё не принят

VOZVRAT = "returned_supplier_order"     # тип документа возврата в учёте


@dataclass(frozen=True)
class Zakaz:
    """Один заказ поставщику, как его отдал учёт. Даты — ISO-строки."""
    supplier: str
    doc: str = ""
    total: Number = 0              # сумма заказа по закупочным ценам
    returned: Number = 0           # вернули поставщику товаром
    paid: Number = 0               # отмечено оплаченным
    refunded: Number = 0           # поставщик вернул нам деньгами
    accepted: bool = True          # товар принят на склад
    accepted_at: Optional[str] = None
    created_at: Optional[str] = None
    returned_at: Optional[str] = None   # последний возврат по заказу
    due: Optional[str] = None      # «дата оплаты» из учёта
    kind: str = ""                 # тип документа в учёте


@dataclass(frozen=True)
class Ostatok:
    """Остаток по одному заказу. amount всегда больше нуля, до сума.

    since — с какого дня остаток висит: приёмка; у возврата после оплаты —
    день возврата; у аванса — день, когда завели заказ.
    ves — у RETURNED вернули весь заказ: похоже на исправление в учёте.
    """
    zakaz: Zakaz
    side: str          # MY | ON
    amount: Decimal
    why: str           # UNPAID | OVERPAID | RETURNED | ADVANCE
    since: Optional[str] = None
    ves: bool = False

    @property
    def vopros(self) -> bool:
        """Под вопросом: аванс без приёмки или весь заказ вернули после оплаты."""
        return self.why == ADVANCE or self.ves


@dataclass
class Svod:
    """Поставщик целиком, с зачётом: что мы ему, что он нам, итог.

    vopros — остатки под вопросом: в my/on и в итог не входят.
    """
    name: str
    my: Decimal = ZERO        # сумма заказов, где должны мы
    on: Decimal = ZERO        # сумма заказов, где должен он
    n_my: int = 0
    n_on: int = 0
    vopros: Decimal = ZERO
    n_vopros: int = 0

    @property
    def net(self) -> Decimal:
        """Плюс — мы должны, минус — он нам."""
        return self.my - self.on

    @property
    def side(self) -> str:
        return MY if self.net > ZERO else (ON if self.net < ZERO else "")

    @property
    def left(self) -> Decimal:
        return abs(self.net)


def ostatok(z: Zakaz) -> Optional[Ostatok]:
    """Кто кому должен по одному заказу. None — квиты или это возврат."""
    if z.kind == VOZVRAT:
        return None
    paid = money(z.paid) - money(z.refunded)
    if not z.accepted:
        left = to_som(paid)
        return Ostatok(z, ON, left, ADVANCE, z.created_at) if left > ZERO else None
    left = to_som(money(z.total) - money(z.returned) - paid)
    since = z.accepted_at or z.created_at
    if left > ZERO:
        return Ostatok(z, MY, left, UNPAID, since)
    if left < ZERO:
        # Заплатили не больше суммы заказа, а остаток в нашу пользу —
        # значит, его дал возврат товара, а не лишний платёж.
        if money(z.returned) > ZERO and paid <= money(z.total):
            ves = to_som(money(z.returned)) >= to_som(money(z.total))
            return Ostatok(z, ON, -left, RETURNED, z.returned_at or since, ves)
        return Ostatok(z, ON, -left, OVERPAID, since)
    return None


def iz_billz(rows: Iterable[Mapping]) -> List[Zakaz]:
    """Строки billz_supplier_orders (адаптер учёта или ingest/demo.py) — в заказы.

    Сами возвраты остаются в списке с kind=VOZVRAT: ostatok их пропустит,
    а дата последнего возврата уходит в исходный заказ. В базе до
    26.10.2026 колонок type/original_id/refunded нет — тогда возврат
    узнаётся только по нулю принятого, и ostatok его тоже пропустит:
    оплат у возвратов учёте не ведёт.
    """
    rows = [dict(r) for r in rows]
    last: Dict[str, str] = {}
    for r in rows:
        if r.get("type") == VOZVRAT and r.get("original_id"):
            d = r.get("accepted_at") or r.get("created_at") or ""
            if d > last.get(r["original_id"], ""):
                last[r["original_id"]] = d
    return [Zakaz(supplier=r.get("supplier_name") or "—", doc=r.get("name") or "",
                  total=r.get("supply_sum"), returned=r.get("returned"), paid=r.get("paid"),
                  refunded=r.get("refunded"), accepted=(r.get("accepted_qty") or 0) > 0,
                  accepted_at=r.get("accepted_at") or None, created_at=r.get("created_at") or None,
                  returned_at=last.get(r.get("id") or "") or None,
                  due=r.get("payment_date") or None, kind=r.get("type") or "")
            for r in rows]


def ostatki(zakazy: Iterable[Zakaz]) -> List[Ostatok]:
    """Все ненулевые остатки: сверху крупные."""
    out = [o for o in (ostatok(z) for z in zakazy) if o is not None]
    out.sort(key=lambda o: (-o.amount, o.zakaz.supplier, o.zakaz.doc))
    return out


def svod(rows: Iterable[Ostatok]) -> List[Svod]:
    """По поставщику с зачётом. Сверху — у кого итог больше.

    Остатки под вопросом идут отдельно и ни с чем не зачитываются.
    """
    by: Dict[str, Svod] = {}
    for r in rows:
        s = by.setdefault(r.zakaz.supplier, Svod(r.zakaz.supplier))
        if r.vopros:
            s.vopros += r.amount
            s.n_vopros += 1
        elif r.side == MY:
            s.my += r.amount
            s.n_my += 1
        else:
            s.on += r.amount
            s.n_on += 1
    return sorted(by.values(), key=lambda s: (-s.left, s.name))


def itogi(rows: List[Svod]) -> Dict[str, Decimal]:
    """Итоги после зачёта: сколько мы должны всем и сколько все — нам.

    Складываем итоги поставщиков, а не заказы: у кого после зачёта ноль,
    тот в итоги не входит ни с одной стороны.
    """
    return {"my": sum((s.net for s in rows if s.net > ZERO), ZERO),
            "on": sum((-s.net for s in rows if s.net < ZERO), ZERO),
            "n_my": sum(1 for s in rows if s.net > ZERO),
            "n_on": sum(1 for s in rows if s.net < ZERO)}


# ─────────────────────────── OX ───────────────────────────

OX_SUMMY = ("total", "overdue", "b0_30", "b31_60", "b61_90", "b90_plus")


def ox_kartochki(rows: Iterable[Mapping]) -> Tuple[List[Dict], List[Dict]]:
    """Карточки долга OX (строки ox_supplier_debts с полем name) — по имени.

    Возвращает (долги, авансы): после склейки total > 0 — мы должны,
    total < 0 — наш аванс, поставщик должен нам; ноль — квиты, ни там ни
    там. Одна функция для страницы долгов и календаря платежей.

    Каждая сумма карточки сначала до сума, потом склейка: так плитка,
    строки таблицы и платежи сходятся до сума. До ревью 26.10 страница
    округляла после склейки, а платежи — по карточкам, и аванс расходился.
    Склейка — потому что у OX бывает несколько карточек одного поставщика:
    +5 и −1 — это «долг 4», а не «долг 5 и аванс 1» (ревью 24.10).
    Просрочка и корзины давности у долга — не больше самого долга: аванс
    одной карточки уменьшает долг, а просрочка другой осталась бы целой.
    """
    by: Dict[str, Dict] = {}
    for r in rows:
        r = dict(r)
        r["name"] = r.get("name") or "—"
        for f in OX_SUMMY:
            r[f] = to_som(r.get(f) or 0)
        o = by.get(r["name"])
        if o is None:
            by[r["name"]] = r
            continue
        o["docs"] = (o.get("docs") or 0) + (r.get("docs") or 0)
        for f in OX_SUMMY:
            o[f] += r[f]
        for f in ("oldest", "nearest_due"):
            if r.get(f) and (not o.get(f) or r[f] < o[f]):
                o[f] = r[f]
    dolgi = [d for d in by.values() if d["total"] > ZERO]
    for d in dolgi:
        for f in OX_SUMMY[1:]:
            d[f] = min(max(d[f], ZERO), d["total"])
    return dolgi, [d for d in by.values() if d["total"] < ZERO]


# ─────────────────────────── сроки оплаты ───────────────────────────
#
# Просьба 26.10.2026: долгу назначают срок, за несколько дней до него —
# напоминание «срок близко, надо оплатить», и видна история оплат. В
# учёте сроков нет (в OX у поставщиков не задано), поэтому срок назначает
# человек. Здесь только счёт: сколько осталось заплатить к сроку и в
# какой он стадии. Хранит сроки db/sroki.py.

PROSROCHEN = "prosrochen"     # срок прошёл, а платить ещё есть что
SEGODNYA = "segodnya"         # срок сегодня
SKORO = "skoro"               # до срока не больше za_dney дней
POZZHE = "pozzhe"             # срок дальше
OPLACHEN = "oplachen"         # к сроку платить уже нечего
BLIZKO = (PROSROCHEN, SEGODNYA, SKORO)


@dataclass(frozen=True)
class Srok:
    """Срок оплаты долга поставщику. Даты — ISO-строки.

    summa — сколько заплатить к сроку; None — весь долг, сколько его ни
    будет. napomnili — о какой стадии уже напомнили в группу: SKORO
    (близко или сегодня) или PROSROCHEN.
    """
    supplier: str
    srok: str
    summa: Optional[Number] = None
    sozdano: str = ""
    id: int = 0
    kto: str = ""
    primechanie: str = ""
    napomnili: Optional[str] = None


def k_oplate(s: Srok, dolg: Number, oplacheno: Number = 0) -> Decimal:
    """Сколько ещё заплатить к сроку, до сума.

    dolg — сколько мы должны поставщику сейчас, после зачёта; oplacheno —
    сколько заплатили после того, как назначили срок. Срок на сумму — она
    минус оплаченное, но не больше долга: больше, чем должны, не платим.
    Срок на весь долг — сам долг: оплаты его уже уменьшили.
    """
    d = max(to_som(dolg), ZERO)
    if s.summa is None:
        return d
    return min(max(to_som(money(s.summa) - money(oplacheno)), ZERO), d)


def dney_do(s: Srok, today: date) -> int:
    """Сколько дней до срока: 0 — сегодня, минус — срок прошёл."""
    return (date.fromisoformat(s.srok[:10]) - today).days


def stadiya(s: Srok, dolg: Number, oplacheno: Number, today: date, za_dney: int) -> str:
    if k_oplate(s, dolg, oplacheno) <= ZERO:
        return OPLACHEN
    d = dney_do(s, today)
    if d < 0:
        return PROSROCHEN
    if d == 0:
        return SEGODNYA
    return SKORO if d <= za_dney else POZZHE


def komu_napomnit(sroki: Iterable[Srok], dolgi: Mapping[str, Number],
                  oplacheno: Mapping[str, Number], today: date,
                  za_dney: int) -> List[Tuple[Srok, str, Decimal]]:
    """О каких сроках пора напомнить в группу: (срок, стадия, сколько платить).

    Напоминаний на срок не больше двух: когда до него za_dney дней или
    меньше (или он сегодня) и когда он прошёл, а заплатить ещё есть что.
    Какое уже ушло — в Srok.napomnili. Назначили срок, когда до него уже
    меньше za_dney дней, — первое уходит при следующем запуске.
    """
    out = []
    for s in sroki:
        d, op = dolgi.get(s.supplier, 0), oplacheno.get(s.supplier, 0)
        st = stadiya(s, d, op, today, za_dney)
        if st == PROSROCHEN:
            nado = s.napomnili != PROSROCHEN
        else:
            nado = st in (SEGODNYA, SKORO) and not s.napomnili
        if nado:
            out.append((s, st, k_oplate(s, d, op)))
    out.sort(key=lambda x: (x[0].srok, -x[2], x[0].supplier))
    return out


# Как учёт закрыл часть долга между двумя выгрузками.
OPLATA = "paid"           # по накладной оплачено больше, чем в прошлый раз
OTMENA = "otmena"         # оплачено меньше: оплату в учёте отменили
ZAKRYTA = "zakryta"       # накладная пропала из долгов: оплатили до конца или вернули товар


def sravnit_nakladnye(bylo: Mapping[str, Mapping], stalo: Mapping[str, Mapping]) -> List[Dict]:
    """Оплаты между двумя снимками накладных одного поставщика.

    bylo и stalo — накладные с долгом по id, поля paid (оплачено) и
    outstanding (осталось). Учёт не отдаёт ни платежей, ни их дат — только
    сколько оплачено по накладной сейчас. Поэтому оплата — разница снимков:
    выросло «оплачено» — OPLATA на разницу, уменьшилось — OTMENA с минусом,
    накладной больше нет среди долгов — ZAKRYTA на то, что по ней
    оставалось (оплатили или вернули товар — учёт не говорит). Новая
    накладная, по которой уже что-то оплачено, — OPLATA на эту сумму.
    Суммы до сума; порядок — как в stalo, потом закрытые.
    """
    out: List[Dict] = []
    for k, n in stalo.items():
        b = bylo.get(k)
        d = to_som(n.get("paid") or 0) - (to_som(b.get("paid") or 0) if b is not None else ZERO)
        if d > ZERO:
            out.append({"doc": k, "summa": d, "kak": OPLATA})
        elif d < ZERO:
            out.append({"doc": k, "summa": d, "kak": OTMENA})
    for k, b in bylo.items():
        if k not in stalo and to_som(b.get("outstanding") or 0) != ZERO:
            out.append({"doc": k, "summa": to_som(b.get("outstanding") or 0), "kak": ZAKRYTA})
    return out
