"""ABC-анализ и правило 80/20.

Прямое требование заказчика. Из записи встречи 15.10.2026, дословно:

    «prodaj bo'yicha o'sha abc analizda dedingizku o'sha analizda...
     menga yozib yuborsang 80 ga bor nima degani — 80% sotib turib
     foiz 20% ini olib kelotgan, 20% 80% olib»

То есть: 80% товаров приносят 20% прибыли, а 20% товаров — остальные 80%.
Директор хочет видеть, какие именно это товары.

ABC по классике:
    A — товары, дающие первые 80% выбранной меры
    B — следующие 15%
    C — последние 5%

Мера настраивается: прибыль (как просил заказчик), выручка или количество.
Источник — Billz `/v1/product-general-table`, где на каждую продажу уже
есть net_profit, net_sales и sold_measurement_value.

Всё в Decimal: складывая 369 строк во float, можно разойтись с кассой
на несколько сум, см. money.py.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Dict, Iterable, List, Optional, Sequence

from .money import ZERO, Number, money, pct, plural, round_to

# Границы классов по умолчанию. Свои — в настройках клиента: abc_a_pct,
# abc_b_pct («Правила» дашборда, просьба 27.10 «настраивать проценты ABC»).
A_SHARE = Decimal("0.80")
B_SHARE = Decimal("0.95")  # A + B


def granicy(cfg: Optional[Dict] = None):
    """(a_share, b_share) из настроек: abc_a_pct — доля класса A, abc_b_pct —
    класса B, C — остаток. Нет или криво — классика 80/15/5."""
    cfg = cfg or {}
    try:
        a, b = int(cfg.get("abc_a_pct", 80)), int(cfg.get("abc_b_pct", 15))
    except (TypeError, ValueError):
        return A_SHARE, B_SHARE
    if not (1 <= a <= 99 and 1 <= b <= 99 and a + b <= 99):
        return A_SHARE, B_SHARE
    return Decimal(a) / 100, Decimal(a + b) / 100

MEASURES = ("profit", "revenue", "qty")


@dataclass
class ItemStat:
    """Сводка по одному товару за период."""
    product_id: str
    name: str
    qty: Decimal = ZERO
    revenue: Decimal = ZERO
    profit: Decimal = ZERO
    cost: Decimal = ZERO
    returned_qty: Decimal = ZERO
    free_qty: Decimal = ZERO       # отдано по нулевой цене
    free_cost: Decimal = ZERO      # во сколько это обошлось
    sales_rows: int = 0
    # Выручка тех строк, где себестоимость известна. None — известна
    # везде (Billz), тогда это просто revenue.
    costed_revenue: Optional[Decimal] = None
    cost_known: bool = True        # себестоимость есть у всех строк
    cost_partly: bool = False      # у части строк есть, у части нет

    @property
    def margin_pct(self) -> Decimal:
        """Прибыль в процентах от выручки. Нет выручки — ноль."""
        return pct(self.profit, self._rev())

    @property
    def markup(self) -> Decimal:
        """Во сколько раз цена выше себестоимости. Нет себестоимости — ноль.

        Делим выручку тех же строк, у которых есть себестоимость: иначе
        строки без себестоимости раздували наценку.
        """
        if self.cost <= ZERO:
            return ZERO
        return round_to(self._rev() / self.cost, 2)

    @property
    def profit_unknown(self) -> bool:
        """Прибыль не посчитана совсем: себестоимости нет ни у одной строки."""
        return not self.cost_known and not self.cost_partly

    def _rev(self) -> Decimal:
        return self.revenue if self.costed_revenue is None else self.costed_revenue

    def measure(self, name: str) -> Decimal:
        if name == "profit":
            return self.profit
        if name == "revenue":
            return self.revenue
        if name == "qty":
            return self.qty
        raise ValueError("мера должна быть одной из {}, получено {}".format(MEASURES, name))


@dataclass(frozen=True)
class AbcRow:
    """Товар с его классом и местом в накоплении."""
    item: ItemStat
    abc_class: str              # "A" | "B" | "C"
    share: Decimal              # доля товара в общей мере, проценты
    cumulative_share: Decimal   # накопленная доля сверху, проценты
    rank: int


@dataclass(frozen=True)
class ParetoResult:
    """Ответ на вопрос заказчика «сколько процентов товаров дают 80%»."""
    measure: str
    total: Decimal          # база правила 80/20: только прибыльные позиции
    net_total: Decimal      # сколько заработали на самом деле, с убытками
    items_total: int
    top_items: int
    top_items_pct: Decimal
    top_value_pct: Decimal
    tail_items: int         # прибыльные, не вошедшие в верхние
    tail_value_pct: Decimal
    rows: List[AbcRow] = field(default_factory=list)
    # В «остальных» раньше сидели и убыточные: «остальные 300 дают
    # оставшиеся 20%», хотя часть из них в минус (ревью 24.10).
    loss_items: int = 0     # мера меньше нуля
    zero_items: int = 0     # мера ровно ноль

    def human(self) -> str:
        """Формулировка для директора, а не для таблицы."""
        # Проценты печатаем по-русски, через запятую: в остальных
        # отчётах числа выглядят так же, и «43.1%» рядом с «5,6 млн»
        # читается как чужая вставка.
        #
        # Долю верхних печатаем настоящую, а не «80%»: граница 80% — это
        # где остановиться, а набранная доля всегда чуть больше. Было
        # «приносят 80%… остальные дают оставшиеся 17,7%» — в сумме не 100.
        p = lambda v: str(v).replace(".", ",")
        of = plural(self.items_total, "товара", "товаров", "товаров")
        if not self.top_items:
            return "Из {} {} ни один не принёс прибыли за период.".format(self.items_total, of)
        s = "Из {} {} {} {} {}% прибыли. Это {}% ассортимента.".format(
            self.items_total, of, self.top_items,
            plural(self.top_items, "приносит", "приносят", "приносят"),
            p(self.top_value_pct), p(self.top_items_pct))
        if self.tail_items:
            s += " Ещё {} {} в плюс {} оставшиеся {}%.".format(
                self.tail_items, plural(self.tail_items, "товар", "товара", "товаров"),
                plural(self.tail_items, "даёт", "дают", "дают"), p(self.tail_value_pct))
        if self.loss_items:
            s += " {} {} — в минус.".format(
                self.loss_items, plural(self.loss_items, "товар", "товара", "товаров"))
        if self.zero_items:
            s += " {} {} — в ноль.".format(
                self.zero_items, plural(self.zero_items, "товар", "товара", "товаров"))
        return s

    def human_uz(self) -> str:
        """То же по-узбекски, те же числа."""
        p = lambda v: str(v).replace(".", ",")
        if not self.top_items:
            return "{} ta tovardan birortasi ham davr mobaynida foyda keltirmadi.".format(
                self.items_total)
        s = "{} ta tovardan {} tasi foydaning {}% ini keltiradi. Bu assortimentning {}%.".format(
            self.items_total, self.top_items, p(self.top_value_pct), p(self.top_items_pct))
        if self.tail_items:
            s += " Yana {} ta tovar plyusda — qolgan {}% ni beradi.".format(
                self.tail_items, p(self.tail_value_pct))
        if self.loss_items:
            s += " {} tasi zararda.".format(self.loss_items)
        if self.zero_items:
            s += " {} tasi nolda.".format(self.zero_items)
        return s


def _qty_of(row: Dict) -> Decimal:
    """Количество с вычетом возвратов.

    В учёте есть net_sold_measurement_value — уже за вычетом. Но он
    бывает нулевым, когда продажа и возврат в одной строке, поэтому
    запасной путь считает руками. Складывать sold без вычета returned
    нельзя: возвраты задвоят продажи.
    """
    net = money(row.get("net_sold_measurement_value"))
    if net != ZERO:
        return net
    return money(row.get("sold_measurement_value")) - money(row.get("returned_measurement_value"))


def aggregate_sales(sales: Iterable[Dict]) -> List[ItemStat]:
    """Свернуть строки продаж учёта по товарам.

    Отдельно считаются позиции с нулевой выручкой: товар отдали бесплатно
    или списали. На реальных данных такие строки есть, и если смешать их
    с продажами, средняя маржа поедет вниз без объяснения.
    """
    by_id: Dict[str, ItemStat] = {}
    for row in sales:
        pid = str(row.get("product_id") or row.get("product_name") or "")
        if not pid:
            continue
        it = by_id.get(pid)
        if it is None:
            it = ItemStat(product_id=pid, name=str(row.get("product_name") or ""))
            by_id[pid] = it
        elif not it.name:
            it.name = str(row.get("product_name") or "")

        q = _qty_of(row)
        rev = money(row.get("net_sales"))
        sup = money(row.get("sold_supply_sum"))

        it.qty += q
        it.revenue += rev
        it.profit += money(row.get("net_profit"))
        it.cost += sup
        it.returned_qty += money(row.get("returned_measurement_value"))
        it.sales_rows += 1

        if rev == ZERO and q > ZERO:
            it.free_qty += q
            it.free_cost += sup

    return list(by_id.values())


def classify_abc(items: Sequence[ItemStat],
                 measure: str = "profit", a_share: Decimal = A_SHARE,
                 b_share: Decimal = B_SHARE) -> List[AbcRow]:
    """Разложить товары на A, B и C по выбранной мере.

    Сортировка по убыванию, накопление сверху, границы A_SHARE и B_SHARE.
    Товары с нулевой или отрицательной мерой попадают в C: денег они
    не приносят, и прятать их не надо — директор просил видеть и такие.

    Сортировка устойчивая: при равной мере порядок задаётся product_id,
    иначе два одинаковых прогона могли бы дать разные ранги.
    """
    if measure not in MEASURES:
        raise ValueError("мера должна быть одной из {}".format(MEASURES))

    positive = [i for i in items if i.measure(measure) > ZERO]
    rest = [i for i in items if i.measure(measure) <= ZERO]

    positive.sort(key=lambda i: (-i.measure(measure), i.product_id))
    rest.sort(key=lambda i: (-i.measure(measure), i.product_id))

    total = sum((i.measure(measure) for i in positive), ZERO)
    rows: List[AbcRow] = []
    acc = ZERO
    rank = 0

    for it in positive:
        rank += 1
        v = it.measure(measure)
        # Класс определяется накоплением ДО этого товара, а не после.
        # Иначе товар, который пересекает границу 80%, уезжает в B,
        # и при одном товаре с долей 82% класс A оказывается пустым.
        # По классике A — это товары, которые ВМЕСТЕ дают первые 80%,
        # включая тот, на котором порог перешагнули.
        before = acc / total if total > ZERO else ZERO
        acc += v
        cum = acc / total if total > ZERO else ZERO
        if before < a_share:
            cls = "A"
        elif before < b_share:
            cls = "B"
        else:
            cls = "C"
        rows.append(AbcRow(item=it, abc_class=cls,
                           share=pct(v, total, 2),
                           cumulative_share=round_to(cum * Decimal(100), 2),
                           rank=rank))

    for it in rest:
        rank += 1
        rows.append(AbcRow(item=it, abc_class="C", share=ZERO,
                           cumulative_share=Decimal("100.00"), rank=rank))

    return rows


def pareto(items: Sequence[ItemStat], measure: str = "profit",
           a_share: Decimal = A_SHARE, b_share: Decimal = B_SHARE) -> ParetoResult:
    """Правило 80/20 в том виде, в каком его спросил заказчик (80 — из настроек)."""
    rows = classify_abc(items, measure, a_share, b_share)
    positive = [r for r in rows if r.item.measure(measure) > ZERO]
    total = sum((r.item.measure(measure) for r in positive), ZERO)

    top = 0
    acc = ZERO
    for r in positive:
        acc += r.item.measure(measure)
        top += 1
        if total > ZERO and acc / total >= a_share:
            break

    items_total = len(rows)
    tail = len(positive) - top
    loss = sum(1 for r in rows if r.item.measure(measure) < ZERO)
    top_value = sum((r.item.measure(measure) for r in positive[:top]), ZERO)
    top_value_pct = pct(top_value, total, 1)

    # total — база для 80/20, в ней только прибыльные позиции: брать
    # 80% от суммы, где часть слагаемых отрицательные, арифметически
    # бессмысленно. Но сказать директору «заработали total» нельзя —
    # это завышение ровно на сумму убыточных. Для таких фраз net_total.
    net_total = sum((r.item.measure(measure) for r in rows), ZERO)

    return ParetoResult(
        measure=measure,
        total=total,
        net_total=net_total,
        items_total=items_total,
        top_items=top,
        top_items_pct=pct(top, items_total, 1),
        top_value_pct=top_value_pct,
        tail_items=tail,
        tail_value_pct=round_to(Decimal(100) - top_value_pct, 1),
        rows=rows,
        loss_items=loss,
        zero_items=items_total - len(positive) - loss,
    )


def dead_stock(items: Sequence[ItemStat],
               stock: Dict[str, Number],
               cost_per_unit: Optional[Dict[str, Number]] = None) -> List[Dict]:
    """Мёртвый сток: лежит на складе, но за период не продавалось.

    Из той же записи встречи — заказчик объяснял на примере машины:
    деньги в товаре стоят денег, и он хочет видеть, где они застряли.

    Возвращает позиции с остатком и нулевыми продажами, с суммой
    замороженных денег по себестоимости, по убыванию суммы.
    """
    sold = set(i.product_id for i in items if i.qty > ZERO)
    by_id = dict((i.product_id, i) for i in items)
    cost_per_unit = cost_per_unit or {}

    out: List[Dict] = []
    for pid, qty in stock.items():
        q = money(qty)
        if q <= ZERO or pid in sold:
            continue
        unit = money(cost_per_unit.get(pid))
        if unit == ZERO:
            it = by_id.get(pid)
            if it is not None and it.qty > ZERO:
                unit = it.cost / it.qty
        out.append({
            "product_id": pid,
            "name": by_id[pid].name if pid in by_id else "",
            "qty": q,
            "frozen_money": round_to(q * unit, 0),
        })

    out.sort(key=lambda d: (-d["frozen_money"], d["product_id"]))
    return out


def dead_groups(rows: Sequence[Dict], key, top: int = 5,
                order: Optional[Sequence[str]] = None) -> List[Dict]:
    """Мёртвый сток по группам: сколько денег и позиций в каждой и какая это доля.

    Нужно для графиков «где застряли деньги» (по категориям) и «как давно
    завезли» (по давности прихода): директору понятнее пять кусков, чем
    список из двух тысяч строк.

    rows — строки мёртвого стока с полем "money"; key(row) — имя группы.
    Без order: группы по убыванию суммы, всё после top сливается в одну
    группу с ключом None («остальное»), она всегда последняя.
    С order: ровно эти группы в этом порядке, пустые — с нулём, без слияния.
    share — процент от общей суммы, один знак.
    """
    sums: Dict[Optional[str], Decimal] = {}
    cnt: Dict[Optional[str], int] = {}
    for r in rows:
        k = key(r)
        sums[k] = sums.get(k, ZERO) + money(r["money"])
        cnt[k] = cnt.get(k, 0) + 1
    total = sum(sums.values(), ZERO)

    if order is not None:
        keys: List[Optional[str]] = list(order)
    else:
        ranked = sorted(sums, key=lambda k: (-sums[k], str(k)))
        keys = ranked[:top]
        rest = ranked[top:]
        if rest:
            sums[None] = sum((sums[k] for k in rest), ZERO)
            cnt[None] = sum(cnt[k] for k in rest)
            keys.append(None)
    return [{"key": k, "money": sums.get(k, ZERO), "n": cnt.get(k, 0),
             "share": pct(sums.get(k, ZERO), total)} for k in keys]
