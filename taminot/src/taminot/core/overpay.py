"""Контроль переплаты. Задача ТЗ на понедельник, 08:15.

Правило ТЗ: каждая закупка сравнивается с минимальной ценой того же
товара в окне ±30 дней; расхождение выше порога (по умолчанию 2%)
попадает в отчёт.

Проверки на числах — tests/test_core_math.py.

Переплата = (цена закупки − минимальная цена в окне) × количество.
То есть сколько денег можно было не тратить.

ОТКРЫТЫЙ ВОПРОС к заказчику (не включать без согласования).
Правило не смотрит на объём партии. Срочная закупка 20 штук дороже
плановых 500 — это не переплата, а разные сделки: за скорость и за
маленькую партию всегда платят больше. При пороге 2% такие срабатывания
забьют отчёт, и его перестанут читать. Параметр min_qty_ratio для этого
принимается, но по умолчанию не влияет — иначе разойдёмся с
engine-reference.js заказчика.

Вторая ловушка, уже на реальных данных Billz: в истории закупок есть
дубли — 17 февраля четыре заказа подряд на одну сумму, 6 апреля три.
Похоже на повторные проведения. Молча выбрасывать их нельзя, поэтому
они помечаются признаком и считаются отдельно.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Dict, Iterable, List, Optional, Sequence

from .money import ZERO, Number, fmt_mln, money, pct, round_to

DEFAULT_THRESHOLD_PCT = Decimal("2")
DEFAULT_WINDOW_DAYS = 30


@dataclass(frozen=True)
class Purchase:
    """Одна закупка. Приводится из учёта или Excel до вызова."""
    purchase_date: date
    product_id: str
    product_name: str
    supplier: str
    qty: Decimal
    price: Decimal          # цена за единицу, в сумах
    order_id: str = ""


@dataclass(frozen=True)
class Overpay:
    purchase: Purchase
    best_price: Decimal
    best_supplier: str
    best_date: Optional[date]
    diff_per_unit: Decimal
    diff_pct: Decimal
    amount: Decimal         # сколько переплатили всего
    is_duplicate: bool      # похоже на повторное проведение
    reason: str


def _as_date(value) -> Optional[date]:
    if isinstance(value, date):
        return value
    if not value:
        return None
    try:
        return datetime.strptime(str(value)[:10], "%Y-%m-%d").date()
    except ValueError:
        return None


def to_purchases(rows: Iterable[Dict]) -> List[Purchase]:
    """Привести сырые записи к Purchase. Строки без даты или цены пропускаются."""
    out: List[Purchase] = []
    for r in rows:
        d = _as_date(r.get("purchase_date") or r.get("date") or r.get("created_at"))
        price = money(r.get("price") or r.get("supply_price") or r.get("purchasingPrice"))
        qty = money(r.get("qty") or r.get("quantity") or r.get("amount"))
        pid = str(r.get("product_id") or r.get("productId") or r.get("product_name") or "")
        if d is None or price <= ZERO or qty <= ZERO or not pid:
            continue
        supplier = r.get("supplier")
        if isinstance(supplier, dict):
            supplier = supplier.get("name")
        out.append(Purchase(
            purchase_date=d,
            product_id=pid,
            product_name=str(r.get("product_name") or ""),
            supplier=str(supplier or ""),
            qty=qty,
            price=price,
            order_id=str(r.get("order_id") or r.get("id") or ""),
        ))
    return out


def find_overpay(purchases: Sequence[Purchase],
                 window_days: int = DEFAULT_WINDOW_DAYS,
                 threshold_pct: Number = DEFAULT_THRESHOLD_PCT,
                 min_qty_ratio: Optional[Number] = None) -> List[Overpay]:
    """Найти закупки дороже, чем было можно.

    window_days   — окно сравнения в обе стороны от даты закупки
    threshold_pct — порог в процентах, ниже него не считаем переплатой
    min_qty_ratio — если задан, сравниваются только закупки сопоставимого
                    объёма: эталонная партия не может быть больше текущей
                    более чем во столько раз. Не из ТЗ, см. докстринг.

    Результат отсортирован по сумме переплаты, по убыванию. Порядок
    устойчивый: при равных суммах — по order_id, чтобы два одинаковых
    прогона давали один и тот же отчёт.
    """
    threshold = money(threshold_pct)
    ratio = money(min_qty_ratio) if min_qty_ratio is not None else None

    by_product: Dict[str, List[Purchase]] = {}
    for p in purchases:
        by_product.setdefault(p.product_id, []).append(p)

    # Дубли: тот же товар, та же цена, то же количество, тот же день.
    seen: Dict[tuple, int] = {}
    for p in purchases:
        key = (p.product_id, p.purchase_date, p.price, p.qty)
        seen[key] = seen.get(key, 0) + 1

    out: List[Overpay] = []
    for p in purchases:
        window = [
            q for q in by_product[p.product_id]
            if q is not p
            and abs((q.purchase_date - p.purchase_date).days) <= window_days
            and (ratio is None or q.qty * ratio >= p.qty)
        ]
        if not window:
            continue

        best = min(window, key=lambda q: (q.price, q.purchase_date, q.order_id))
        if best.price >= p.price:
            continue

        diff = p.price - best.price
        diff_pct = pct(diff, best.price, 1)
        if diff_pct < threshold:
            continue

        amount = round_to(diff * p.qty, 0)
        dup = seen.get((p.product_id, p.purchase_date, p.price, p.qty), 1) > 1

        reason = ("{} брали у «{}» по {} за шт, а {} у «{}» было по {} — "
                  "на {}% дороже, переплата {}").format(
            (p.product_name[:34] or p.product_id),
            p.supplier, p.price,
            best.purchase_date.isoformat(), best.supplier, best.price,
            diff_pct, fmt_mln(amount))
        if dup:
            reason += ". Внимание: в этот день такая же закупка записана несколько раз"

        out.append(Overpay(
            purchase=p, best_price=best.price, best_supplier=best.supplier,
            best_date=best.purchase_date, diff_per_unit=diff,
            diff_pct=diff_pct, amount=amount, is_duplicate=dup, reason=reason,
        ))

    out.sort(key=lambda o: (-o.amount, o.purchase.order_id, o.purchase.product_id))
    return out


def total_overpay(items: Sequence[Overpay], skip_duplicates: bool = False) -> Decimal:
    """Сумма переплаты. При skip_duplicates повторные проведения не считаются."""
    return round_to(sum(
        (o.amount for o in items if not (skip_duplicates and o.is_duplicate)),
        ZERO), 0)
