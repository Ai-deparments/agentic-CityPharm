"""Отчёты агента. Считает код, текст только оформляет числа.

Четыре отчёта:
  morning_order  — что кончается и что заказать (ТЗ, ежедневно 08:05)
  abc_report     — ABC и 80/20 (просил заказчик на встрече 15.10)
  dead_stock     — где застряли деньги (просил там же)
  data_quality   — свежесть и качество данных

Формат взят из демо «Строй Маркет»: жирный вывод первой строкой,
2-4 строки чисел, строка расчёта, «Фикрим:» с предложением.

Каждый отчёт возвращает и текст, и список посчитанных чисел — чтобы
verify.py мог проверить, что в тексте нет ничего придуманного.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Dict, List, Optional

from ..core import abc as abc_core
from ..core import coverage as cov
from ..core import demand as dem
from ..core import order as ord_
from ..core import urgent as urg
from ..core.money import (ZERO, days as d_fmt, fmt, fmt_auto as _fmt_auto,
                          fmt_mln, money, plural, qty as q_fmt, round_to,
                          to_som, uz_units)

# Язык текста: ru — для группы и агентов (как было), uz — для дашборда
# по кнопке. Числа одни и те же, меняются только слова вокруг них.
_LANG = "ru"


def fmt_auto(v) -> str:
    s = _fmt_auto(v)
    return uz_units(s) if _LANG == "uz" else s


def _t(ru: str, uz: str) -> str:
    return uz if _LANG == "uz" else ru


def _pl(n, one, few, many, uz):
    return uz if _LANG == "uz" else plural(n, one, few, many)


class _til:
    """with _til(lang): ... — тексты отчёта на этом языке, потом обратно."""
    def __init__(self, lang):
        self.lang = lang if lang in ("ru", "uz") else "ru"

    def __enter__(self):
        global _LANG
        self.prev, _LANG = _LANG, self.lang

    def __exit__(self, *exc):
        global _LANG
        _LANG = self.prev
from ..db import queries as q


@dataclass
class Report:
    """Готовый отчёт: текст для человека и числа для проверки."""
    title: str
    text: str
    numbers: List[Decimal] = field(default_factory=list)
    rows: List[Dict] = field(default_factory=list)
    # Названия товаров: цифры внутри них («Nurofen 200 mg») не
    # являются посчитанными величинами и проверке не подлежат.
    names: List[str] = field(default_factory=list)
    # Служебное для того, кто отправляет (не для текста): например, каким
    # черновикам напомнили — zakazy.report, отметку ставит мажлис.
    extra: Dict = field(default_factory=dict)

    def __str__(self) -> str:
        return self.text


# ─────────────────────────── утренний заказ ───────────────────────────

def _covered_line(covered: List[Dict]) -> str:
    """«Кончается, но уже едет» — одной строкой, без чисел заказа."""
    names = ", ".join(c["name"][:30] for c in covered[:3])
    more = len(covered) - 3
    tail = _t(" и ещё {}", " va yana {}").format(more) if more > 0 else ""
    return _t("Ещё {} {} кончаются, но уже едут по подтверждённым заказам — "
              "второй раз не заказываю: {}{}.",
              "Yana {} {} tugayapti, lekin tasdiqlangan buyurtmalar boʻyicha "
              "yoʻlda — qayta buyurtma qilmayman: {}{}.").format(
        len(covered), _pl(len(covered), "товар", "товара", "товаров", "ta tovar"),
        names, tail)


def morning_order(db_path: str,
                  lead_days: int = ord_.LEAD_DAYS,
                  safety_days: int = ord_.SAFETY_DAYS,
                  cover_after_days: int = ord_.COVER_AFTER_DAYS,
                  limit: int = 10, lang: str = "ru") -> Report:
    with _til(lang):
        return _morning_order(db_path, lead_days, safety_days,
                              cover_after_days, limit)


def _morning_order(db_path, lead_days, safety_days, cover_after_days,
                   limit) -> Report:
    """Что кончается и сколько заказать. Задача ТЗ на 08:05.

    lead_days по умолчанию — из настроек клиента (config/clients/<client>.yaml).
    """
    con = q.connect(db_path)
    try:
        stock = q.stock_for_order(con)
        s30 = q.sold_qty(con, 30)
        s14 = q.sold_qty(con, 14)
        stock_date = q.latest_stock_date(con)
        way, way_orders = q.in_transit(con)
        drafts = q.in_drafts(con)
        bought = q.last_purchase_price(con)
        # Свой срок у поставщика товара (задаёт человек в «Правилах») —
        # иначе общий lead_days. Просьба клиента 27.10.
        svoy = q.lead_po_tovaru(con)
    finally:
        con.close()

    nums: List[Decimal] = []
    risky: List[Dict] = []
    covered: List[Dict] = []     # кончается, но уже едет — второй раз не заказываем

    for pid, st in stock.items():
        qty30 = s30.get(pid, {}).get("qty", ZERO)
        qty14 = s14.get(pid, {}).get("qty", ZERO)
        if qty30 == ZERO and qty14 == ZERO:
            continue  # не продаётся — это мёртвый сток, другой отчёт

        daily = dem.daily_sales(qty30, qty14)
        ld = svoy.get(pid, {}).get("days") or lead_days
        # Минус в учёте для дней — ноль (coverage так и считает); заказ
        # ниже берёт остаток как есть и закрывает минус по формуле ТЗ.
        on_shelf = max(st["qty"], ZERO)
        c = cov.coverage(on_shelf, daily.value, ld, safety_days)
        if not c.at_risk:
            continue

        # Уже заказано и едет — считаем вместе с остатком, как ERP
        # считают «прогнозный остаток». Иначе завтра агент предложит
        # тот же заказ ещё раз. Пустые дни и потеря — тоже с учётом
        # едущего: раньше заказ вычитал его, а «простоим» и «потеряем»
        # считались так, будто ничего не едет, и завышались.
        in_tr = way.get(pid, ZERO)
        net = (cov.coverage(on_shelf + in_tr, daily.value, ld, safety_days)
               if in_tr > ZERO else c)
        if in_tr > ZERO and not net.at_risk:
            covered.append({"id": pid, "name": st["name"] or pid,
                            "in_transit": in_tr, "orders": way_orders.get(pid, [])})
            continue

        o = ord_.order_qty(daily.value, ld, safety_days,
                           cover_after_days, st["qty"], in_transit=in_tr)
        if o.qty <= 0:
            if in_tr > ZERO:
                covered.append({"id": pid, "name": st["name"] or pid,
                                "in_transit": in_tr, "orders": way_orders.get(pid, [])})
            continue

        # Цена заказа — почём брали в последний раз (средневзвешенная за
        # последний день прихода): по ней поставщик и выставит счёт.
        # Прихода за год нет — себестоимость остатка. Цена штуки целая,
        # сумма строки = цена × количество ровно: так бланк, заказ в
        # базе и итог сходятся до сума, а не «примерно».
        last = bought.get(pid)
        unit = last["price"] if last else st["cost"]
        price = to_som(unit) if unit > ZERO else ZERO
        price_known = price > ZERO
        cost_total = price * o.qty
        # Маржа — цена продажи минус та же закупочная цена. Не знаем
        # одной из цен — потерю не считаем, а не пишем «0 сум».
        margin_known = price_known and st["price"] > ZERO
        margin = st["price"] - price if margin_known else ZERO
        lost = urg.lost_profit(net.empty_days, daily.value, margin)

        risky.append({
            "id": pid,
            "name": st["name"] or pid,
            "stock": st["qty"],
            "konchilsya": bool(st.get("konchilsya")),
            "daily": daily.value,
            "basis": daily.basis,
            "days_left": c.days_left,
            "empty_days": net.empty_days,
            "order_qty": o.qty,
            "price": price,
            "price_known": price_known,
            "price_from": "purchase" if last else "stock",
            "cost_total": cost_total,
            "lost_profit": lost,
            "lost_known": margin_known,
            "margin": margin,
            "in_transit": in_tr,
            "transit_orders": way_orders.get(pid, []),
            "lead_used": ld,
            "lead_supplier": svoy.get(pid, {}).get("supplier") if pid in svoy else None,
            # В черновике, ждущем «да», этот товар уже стоит: сколько там
            # и сколько нужно по сегодняшнему расчёту — готовыми полями.
            "draft_orders": [d["order"] for d in drafts.get(pid, [])],
            "draft_qty": sum((d["qty"] for d in drafts.get(pid, [])), ZERO),
        })

    risky.sort(key=lambda r: (-r["lost_profit"], r["id"]))
    top = risky[:limit]
    # Одна сумма заказа на все места: весь заказ. Верхние позиции —
    # отдельной цифрой и с подписью. Раньше текст давал сумму верхних
    # 10, дашборд — верхних 12, а «потеряем» — по всем: три разных
    # «суммы заказа» об одном и том же.
    total_cost = sum((r["cost_total"] for r in risky), ZERO)
    top_cost = sum((r["cost_total"] for r in top), ZERO)
    total_lost = sum((r["lost_profit"] for r in risky), ZERO)
    no_price = sum(1 for r in risky if not r["price_known"])

    if not risky:
        text = _t("Сегодня заказывать нечего — ни один товар не уходит "
                  "в минус до прихода поставки.",
                  "Bugun buyurtma qilinadigan narsa yoʻq — hech bir tovar "
                  "yetkazib berish kelguncha tugamaydi.")
        cnums: List[Decimal] = []
        if covered:
            text += "\n\n" + _covered_line(covered)
            cnums = [money(len(covered)), money(len(covered) - 3)]
        return Report("Утренний заказ", text, cnums, [],
                      [c["name"][:30] for c in covered])

    lines = [_t("**{} {} кончаются раньше, чем придёт поставка.**",
                "**{} {} yetkazib berish kelishidan oldin tugaydi.**").format(
        len(risky), _pl(len(risky), "товар", "товара", "товаров", "ta tovar")), ""]
    for r in top:
        if r["konchilsya"]:
            # Billz не отдаёт нулевой остаток: товар кончился (queries.stock_for_order).
            lines.append(_t("{} — уже кончился, в магазинах 0.",
                            "{} — tugagan, doʻkonlarda 0.").format(r["name"][:44]))
        else:
            lines.append(_t("{} — осталось {}, хватит на {} дн.",
                            "{} — qoldi {}, {} kunga yetadi.").format(
                r["name"][:44], q_fmt(r["stock"]), d_fmt(r["days_left"])))
        if r["price_known"]:
            buy = _t("заказать {} шт по {} — {}", "{} dona {}dan — {}").format(
                r["order_qty"], fmt_auto(r["price"]), fmt_auto(r["cost_total"]))
        else:
            buy = _t("заказать {} шт, цены закупки нет", "{} dona, xarid narxi yoʻq").format(
                r["order_qty"])
        if r["empty_days"] <= ZERO:
            # До прихода дотянет, но страхового запаса не останется:
            # «простоим 0 дн. и потеряем 0 сум» читалось бы как «не нужно».
            tail = _t("до прихода дотянет, но без запаса на {} дн.",
                      "kelguncha yetadi, lekin {} kunlik zaxirasiz").format(safety_days)
            nums.append(money(safety_days))
        elif r["lost_known"]:
            tail = _t("иначе простоим {} дн. и потеряем {}",
                      "aks holda {} kun boʻsh turamiz va {} yoʻqotamiz").format(
                d_fmt(r["empty_days"]), fmt_auto(r["lost_profit"]))
        else:
            tail = _t("иначе простоим {} дн., потерю не посчитать — нет цены",
                      "aks holda {} kun boʻsh turamiz, narx yoʻq — yoʻqotishni hisoblab boʻlmaydi").format(
                d_fmt(r["empty_days"]))
        lines.append("   " + buy + ", " + tail)
        if r["draft_orders"]:
            # Было → стало стрелкой: зачёркнутое «~~10 шт~~ 8 шт» теряется в
            # уведомлении, при копировании и в журнале группы (24.11).
            nomera = ", №".join(str(x) for x in r["draft_orders"])
            if r["draft_qty"] != money(r["order_qty"]):
                lines.append(_t("   в черновике №{} (ждёт «да») стоит {} шт, сегодня нужно {}: было {} → стало {} шт",
                                "   №{} qoralamada (tasdiq kutmoqda) {} dona, bugun {} kerak: edi {} → boʻldi {} dona")
                             .format(nomera, q_fmt(r["draft_qty"]), r["order_qty"],
                                     q_fmt(r["draft_qty"]), r["order_qty"]))
            else:
                lines.append(_t("   уже стоит в черновике №{} (ждёт «да») — те же {} шт",
                                "   №{} qoralamada bor (tasdiq kutmoqda) — oʻsha {} dona")
                             .format(nomera, r["order_qty"]))
            nums.append(r["draft_qty"])
            nums.extend(money(x) for x in r["draft_orders"])
        if r["in_transit"] > ZERO:
            lines.append(_t("   ещё {} шт уже едут по заказу №{} — их вычел",
                            "   yana {} dona №{} buyurtma boʻyicha yoʻlda — ayirdim")
                         .format(q_fmt(r["in_transit"]),
                                 ", №".join(str(x) for x in r["transit_orders"])))
            nums.append(r["in_transit"])
            nums.extend(money(x) for x in r["transit_orders"])
        nums.extend([r["stock"], r["daily"], r["days_left"], r["empty_days"],
                     money(r["order_qty"]), r["price"], r["cost_total"], r["lost_profit"]])

    if len(risky) > limit:
        lines.append("")
        n = len(risky) - limit
        lines.append(_t("...и ещё {} {} помельче.", "...yana {} {}.").format(
            n, _pl(n, "позиция", "позиции", "позиций", "ta mayda pozitsiya")))
        nums.append(money(len(risky) - limit))

    lines.append("")
    whole = _t("Весь заказ — {} за {} {}", "Butun buyurtma — {}, {} {}").format(
        fmt_auto(total_cost), len(risky),
        _pl(len(risky), "позицию", "позиции", "позиций", "ta pozitsiya"))
    if len(risky) > len(top):
        whole += _t(", из них верхние {} — {}", ", shundan yuqoridagi {} tasi — {}").format(
            len(top), fmt_auto(top_cost))
    if no_price:
        whole += _t(" (не считая {} {} без цены)", " (narxi yoʻq {} ta pozitsiyasiz)").format(
            no_price, _pl(no_price, "позиции", "позиций", "позиций", ""))
    lines.append(whole + _t(". Если не заказать совсем — потеряем около {}.",
                            ". Umuman buyurtma qilinmasa — taxminan {} yoʻqotamiz.")
                 .format(fmt_auto(total_lost)))
    lines.append("")
    lines.append(_t("Фикрим: заказать верхние {} сегодня — у них самая большая "
                    "упущенная прибыль. Срок доставки {} дн., запас {} дн.",
                    "Fikrim: yuqoridagi {} tasini bugun buyurtma qilish — ularda "
                    "boy berilgan foyda eng katta. Yetkazish muddati {} kun, "
                    "zaxira {} kun.")
                 .format(len(top), lead_days, safety_days))

    nums.extend([total_cost, top_cost, total_lost, money(len(risky)), money(len(top)),
                 money(no_price), money(lead_days), money(safety_days)])

    if covered:
        lines.append("")
        lines.append(_covered_line(covered))
        nums.extend([money(len(covered)), money(len(covered) - 3)])

    if stock_date and stock_date != date.today().isoformat():
        lines.append("")
        lines.append(_t("Остатки на {} — свежее данных нет.",
                        "Qoldiqlar {} holatiga — yangiroq maʼlumot yoʻq.").format(stock_date))

    shown = [r["name"][:44] for r in risky] + [r["name"] for r in risky]
    shown += [c["name"][:30] for c in covered]
    return Report("Утренний заказ", "\n".join(lines), nums, risky, shown)


# ─────────────────────────── ABC и 80/20 ───────────────────────────

def abc_report(db_path: str, days: int = 30, top: int = 10,
               lang: str = "ru", cfg: Optional[Dict] = None) -> Report:
    with _til(lang):
        return _abc_report(db_path, days, top, abc_core.granicy(cfg if cfg is not None else _cfg_klienta()))


def _cfg_klienta() -> Dict:
    """Настройки клиента для тех, кто зовёт отчёт без них (агенты, ask.sh):
    границы ABC из «Правил» должны действовать и там, не только на дашборде."""
    try:
        from ..web import server
        from ..web.state import settings
        return settings(os.environ.get("CLIENT") or server.CLIENT)
    except Exception:
        return {}


def _abc_report(db_path, days, top, gr=(abc_core.A_SHARE, abc_core.B_SHARE)) -> Report:
    """ABC-анализ и правило 80/20. Прямой запрос заказчика."""
    con = q.connect(db_path)
    try:
        svc = q.services(con)
        alls = q.item_stats(con, days)
    finally:
        con.close()
    # Разбор — по товарам, без услуг. Но плитка «Прибыль 30 дн.» считает
    # всё, и прибыль услуг называем отдельно: иначе две цифры заработка
    # разошлись бы на неё без объяснения (ревью 24.10).
    everything = [i for i in alls if i.product_id not in svc]
    svc_profit = sum((i.profit for i in alls if i.product_id in svc), ZERO)

    # Без закупочной цены за год прибыль не посчитана совсем. Ноль ей
    # ставить нельзя: такие товары уходили в «не зарабатывают». В разбор
    # 80/20 они не входят, говорим о них отдельной строкой.
    items = [i for i in everything if not i.profit_unknown]
    unknown = [i for i in everything if i.profit_unknown]

    if not items and unknown:
        # Продажи есть, но ни у одного товара нет закупочной цены: «продаж
        # нет» было бы неправдой.
        u_rev = sum((i.revenue for i in unknown), ZERO)
        return Report("ABC и 80/20", _t(
            "Прибыль не посчитать: у {} {} с продажами нет закупочной цены за год "
            "(выручка {}). Какие товары приносят основную прибыль, станет видно, "
            "когда в учёте будут цены прихода.\n\n"
            "Фикрим: проверить в учёте, записана ли цена в приходах этих товаров.",
            "Foydani hisoblab boʻlmaydi: sotilgan {} ta{} tovarning yil davomida xarid narxi yoʻq "
            "(tushum {}). Qaysi tovarlar asosiy foyda keltirishi hisob tizimida kirim narxlari "
            "boʻlganda koʻrinadi.\n\n"
            "Fikrim: hisob tizimida shu tovarlar kirimida narx yozilganini tekshirish.").format(
            len(unknown), _pl(len(unknown), "товара", "товаров", "товаров", ""),
            fmt_auto(u_rev)), [money(len(unknown)), u_rev])
    if not items:
        return Report("ABC и 80/20", _t("Продаж за период нет, считать нечего.",
                                        "Davr uchun sotuv yoʻq, hisoblashga narsa yoʻq."), [])

    p = abc_core.pareto(items, "profit", *gr)
    nums: List[Decimal] = [p.total, p.net_total, money(p.items_total),
                           money(p.top_items), p.top_items_pct,
                           p.top_value_pct, money(p.tail_items),
                           p.tail_value_pct, money(p.loss_items),
                           money(p.zero_items), money(days)]

    a_count = sum(1 for r in p.rows if r.abc_class == "A")
    a_profit = round_to(sum((r.item.profit for r in p.rows
                             if r.abc_class == "A"), ZERO), 0)
    nums.extend([money(a_count), a_profit])

    lines = ["**{}**".format(_t(p.human(), p.human_uz())), ""]
    # net_total, а не total: total — база 80/20 без убыточных позиций,
    # и назвать её заработком значит завысить его на их сумму. Эта
    # же цифра стоит в KPI дашборда, и расходиться они не должны.
    lines.append(_t("За {} {} на товарах заработали {}.", "{} {}da tovarlardan {} ishlab topdik.").format(
        days, _pl(days, "день", "дня", "дней", "kun"), fmt_auto(p.net_total)))
    # Без этой строки класс A выходил больше всего заработка («заработали
    # 123 млн, класс A — 139 млн»), и директор видел противоречие.
    lost = p.total - p.net_total
    if lost > ZERO:
        lines[-1] = lines[-1][:-1] + _t(
            ": прибыльные товары дали {}, убыточные съели {}.",
            ": foydali tovarlar {} berdi, zarar keltirganlari {} yedi.").format(
            fmt_auto(p.total), fmt_auto(lost))
        nums.append(lost)
    if svc_profit != ZERO:
        lines[-1] += _t(" Ещё {} — на услугах, в разбор по товарам они не входят.",
                        " Yana {} — xizmatlardan, ular tovarlar tahliliga kirmaydi.").format(
            fmt_auto(svc_profit))
        nums.append(svc_profit)
    lines.append("")
    lines.append(_t("Класс A — {} {}, {} прибыли. На них и держимся.",
                    "A sinf — {} {}, {} foyda. Biz shularga tayanamiz.").format(
        a_count, _pl(a_count, "товар", "товара", "товаров", "ta tovar"),
        fmt_auto(a_profit)))
    lines.append("")
    lines.append(_t("Кто приносит деньги:", "Pulni kim keltiradi:"))
    for r in p.rows[:top]:
        it = r.item
        lines.append(_t("  {} · {} — {} с {} шт, наценка x{}",
                        "  {} · {} — {}, {} donadan, ustama x{}").format(
            r.abc_class, it.name[:40], fmt_auto(it.profit),
            q_fmt(it.qty), it.markup))
        nums.extend([it.profit, it.qty, it.markup])

    # Сначала самый большой убыток: раньше шли от нуля вниз, и в пятёрку
    # попадали позиции «в ноль», а не те, на которых теряем больше всего.
    losers = sorted((r for r in p.rows if r.item.profit <= ZERO and r.item.qty > ZERO),
                    key=lambda r: (r.item.profit, r.item.product_id))
    if losers:
        lines.append("")
        lines.append(_t("Продаются, но не зарабатывают — {} {}:",
                        "Sotiladi, lekin foyda keltirmaydi — {} {}:").format(
            len(losers), _pl(len(losers), "позиция", "позиции", "позиций", "ta pozitsiya")))
        for r in losers[:5]:
            lines.append(_t("  {} — {} шт, прибыль {}", "  {} — {} dona, foyda {}").format(
                r.item.name[:40], q_fmt(r.item.qty), fmt_auto(r.item.profit)))
            nums.extend([r.item.qty, r.item.profit])
        nums.append(money(len(losers)))

    # Строки продаж с количеством, но суммой 0: товар ушёл без денег.
    # Их прибыль — минус себестоимость, и в учёте не видно, подарок это или
    # ошибка кассы. Не прячем, а называем — пусть проверят в магазине.
    free = [i for i in items if i.free_qty > ZERO]
    if free:
        f_qty = sum((i.free_qty for i in free), ZERO)
        f_cost = sum((i.free_cost for i in free), ZERO)
        lines.append("")
        lines.append(_t("У {} {} есть продажи с суммой 0 — {} шт ушли без денег, "
                        "по закупке это {}. Подарок это или ошибка кассы, в учёте не видно — "
                        "стоит спросить в магазине.",
                        "{} ta tovarda summasi 0 boʻlgan sotuvlar bor — {} dona pulsiz ketgan, "
                        "xarid narxida bu {}. Sovgʻami yoki kassa xatosimi, hisob tizimida koʻrinmaydi — "
                        "doʻkondan soʻrash kerak.").format(
            len(free), _pl(len(free), "товара", "товаров", "товаров", ""),
            q_fmt(f_qty), fmt_auto(f_cost)))
        nums.extend([money(len(free)), f_qty, f_cost])
    if unknown:
        u_rev = sum((i.revenue for i in unknown), ZERO)
        lines.append("")
        lines.append(_t("У {} {} нет закупочной цены за год — прибыль по ним не посчитана "
                        "и в разбор не вошла (выручка {}).",
                        "{} ta tovarning yil davomida xarid narxi yoʻq — ular boʻyicha foyda "
                        "hisoblanmadi va tahlilga kirmadi (tushum {}).").format(
            len(unknown), _pl(len(unknown), "товара", "товаров", "товаров", ""),
            fmt_auto(u_rev)))
        nums.extend([money(len(unknown)), u_rev])

    lines.append("")
    lines.append(_t("Фикрим: следить в первую очередь за классом A — если "
                    "кончится что-то оттуда, потеряем больше всего. По убыточным "
                    "позициям поднять цену или убрать из закупки.",
                    "Fikrim: avvalo A sinfni kuzatish — u yerdan biror narsa "
                    "tugasa, eng koʻp yoʻqotamiz. Zarar keltirayotgan "
                    "pozitsiyalarda narxni koʻtarish yoki xariddan olib tashlash."))

    return Report("ABC и 80/20", "\n".join(lines), nums,
                  [{"class": r.abc_class, "name": r.item.name,
                    "profit": r.item.profit, "qty": r.item.qty} for r in p.rows],
                  [r.item.name[:40] for r in p.rows]
                  + [r.item.name for r in p.rows])


# ─────────────────────────── мёртвый сток ───────────────────────────

def dead_stock(db_path: str, days: int = 60, top: int = 10,
               lang: str = "ru") -> Report:
    with _til(lang):
        return _dead_stock(db_path, days, top)


def _dead_stock(db_path, days, top) -> Report:
    """Товар лежит, но не продаётся. Заказчик просил это на встрече."""
    con = q.connect(db_path)
    try:
        stock = q.stock_by_item(con)
        moved = q.recent_movement(con, days)
    finally:
        con.close()

    # Мёртвый — не продавался ни разу за окно и не приходил за него же.
    # Раньше сюда попадал товар, который привезли на прошлой неделе
    # (420 позиций, 219 млн 24.10.2026), и товар, который продали и
    # вернули: сумма за окно ноль, хотя покупают.
    frozen = []
    for pid, st in stock.items():
        if st["qty"] <= ZERO:
            continue
        if pid in moved["sold"] or pid in moved["arrived"]:
            continue
        frozen.append({
            "id": pid,
            "name": st["name"] or pid,
            "qty": st["qty"],
            "money": round_to(st["qty"] * st["cost"], 0),
        })

    frozen.sort(key=lambda r: (-r["money"], r["id"]))
    total = round_to(sum((r["money"] for r in frozen), ZERO), 0)
    nums: List[Decimal] = [total, money(len(frozen)), money(days)]

    if not frozen:
        return Report("Мёртвый сток", _t(
                      "За {} дней продавалось всё, что лежит на складе. "
                      "Замороженных денег нет.",
                      "{} kun ichida omborda yotgan hamma narsa sotildi. "
                      "Muzlagan pul yoʻq.").format(days), nums)

    lines = [_t("**На складе лежит {} без движения.**",
                "**Omborda {}lik tovar harakatsiz yotibdi.**").format(fmt_auto(total)), ""]
    lines.append(_t("{} {} не продавались ни разу за {} {} — и за это время не приходили.",
                    "{} {} {} {} davomida bir marta ham sotilmadi va kelmadi.").format(
        len(frozen), _pl(len(frozen), "позиция", "позиции", "позиций", "ta pozitsiya"),
        days, _pl(days, "день", "дня", "дней", "kun")))
    lines.append("")
    for r in frozen[:top]:
        lines.append(_t("  {} — {} шт на {}", "  {} — {} dona, {}").format(
            r["name"][:44], q_fmt(r["qty"]), fmt_auto(r["money"])))
        nums.extend([r["qty"], r["money"]])

    if len(frozen) > top:
        n = len(frozen) - top
        lines.append(_t("  ...и ещё {} {}.", "  ...yana {} {}.").format(
            n, _pl(n, "позиция", "позиции", "позиций", "ta pozitsiya")))
        nums.append(money(len(frozen) - top))

    lines.append("")
    lines.append(_t("Фикрим: по верхним позициям сделать скидку или вернуть "
                    "поставщику. Эти деньги сейчас просто лежат — их можно "
                    "вложить в то, что продаётся.",
                    "Fikrim: yuqoridagi pozitsiyalarga chegirma qilish yoki "
                    "yetkazib beruvchiga qaytarish. Bu pullar hozir shunchaki "
                    "yotibdi — ularni sotiladigan narsaga yoʻnaltirish mumkin."))

    shown = [r["name"][:44] for r in frozen] + [r["name"] for r in frozen]
    return Report("Мёртвый сток", "\n".join(lines), nums, frozen, shown)


# ─────────────────────────── качество данных ───────────────────────────

def data_quality(db_path: str, lang: str = "ru") -> Report:
    with _til(lang):
        return _data_quality(db_path)


def _data_quality(db_path: str) -> Report:
    """Можно ли вообще доверять расчётам сегодня.

    Отдельный отчёт, потому что молча считать по протухшим данным —
    худшее, что может сделать агент.
    """
    from ..ingest.svezhest import freshness

    f = freshness(db_path)
    con = q.connect(db_path)
    try:
        dups = q.stock_duplicates(con)
        rate = q.fx_rate(con)
        cards = q.extra_cards(con)
        items_n, uniq_n = cards["items"], cards["merged"]
        # Передачи по себестоимости в окне спроса (разбор 02.12, 29.11 «Склад»).
        okno = q.window(con, 30)[0]
        opt = [o for o in q.opt_kunlar(con) if o["sale_date"] >= okno]
    finally:
        con.close()

    # 30 — порог, который упоминается в тексте; без него верификатор
    # справедливо посчитает его чужим числом.
    nums = [money(dups), money(items_n), money(uniq_n), money(30),
            money(f["дней истории остатков"] or 0)]

    if f["тревога"]:
        lines = [_t("**Данные устарели: снимку остатков {} дн.**",
                    "**Maʼlumotlar eskirgan: qoldiqlar surati {} kunlik.**")
                 .format(f["снимку дней"]), ""]
    else:
        lines = [_t("**Данные свежие, считать можно.**",
                    "**Maʼlumotlar yangi, hisoblash mumkin.**"), ""]

    lines.append(_t("Остатки на {}, продажи по {}.",
                    "Qoldiqlar {} holatiga, sotuvlar {} gacha.").format(
        f["последний снимок остатков"], f["последняя продажа"]))
    # На какое время данные и демо ли это (ingest/svezhest.py).
    from ..ingest import svezhest
    metka = svezhest.sostoyanie(db_path, "uz" if _LANG == "uz" else "ru")["text"]
    if metka:
        lines.append(metka.rstrip(".") + ".")
    lines.append(_t("Истории остатков накоплено: {} дн.",
                    "Qoldiqlar tarixi toʻplangan: {} kun.").format(
        f["дней истории остатков"]))

    if (f["дней истории остатков"] or 0) < 30:
        lines.append(_t("Пока меньше 30 дней — поправку на дни без товара "
                        "считать рано, спрос может быть занижен.",
                        "Hozircha 30 kundan kam — tovar boʻlmagan kunlarga "
                        "tuzatish kiritishga erta, talab past koʻrinishi mumkin."))

    if dups:
        lines.append("")
        lines.append(_t("В остатках {} {} — у товаров есть варианты. "
                        "Количества складываются, иначе остаток вышел бы "
                        "заниженным.",
                        "Qoldiqlarda {} {} — tovarlarning variantlari bor. "
                        "Miqdorlar qoʻshiladi, aks holda qoldiq kam chiqardi.").format(
                         dups, _pl(dups, "дублирующая строка",
                                   "дублирующие строки",
                                   "дублирующих строк", "ta takroriy qator")))

    if items_n != uniq_n:
        dn = items_n - uniq_n
        lines.append(_t("{} {} в каталоге, а товаров на самом деле {} — "
                        "{} {}.",
                        "Katalogda {} {}, aslida tovar {} ta — {} {}.").format(
                         items_n, _pl(items_n, "карточка", "карточки",
                                      "карточек", "ta kartochka"),
                         uniq_n, dn,
                         _pl(dn, "лишняя", "лишние", "лишних", "tasi ortiqcha")))
        nums.append(money(items_n - uniq_n))

    for o in opt:
        lines.append("")
        lines.append(_t("🪝 {} {}: {} шт ушли почти по себестоимости — это передача, "
                        "а не продажа. В спрос, ABC и отчёты продаж не беру.",
                        "🪝 {} {}: {} dona deyarli tannarxda ketgan — bu sotuv emas, "
                        "koʻchirish. Talab, ABC va sotuv hisobotlariga qoʻshmayman.").format(
            o["store"] or "—", o["sale_date"][:10], q_fmt(money(o["qty"]))))
        nums.append(money(o["qty"]))

    if rate:
        stale = (date.today() - date.fromisoformat(rate["date"])).days
        lines.append("")
        # rate приходит из базы float-ом: «12000.0» в тексте для
        # директора выглядит как кусок лога, а не как курс.
        lines.append(_t("Курс USD {} от {} — не обновлялся {} дн.",
                        "USD kursi {}, {} dagi — {} kun yangilanmagan.").format(
            fmt(money(rate["rate"])), rate["date"], stale))
        nums.extend([rate["rate"], money(stale)])
        if stale > 60:
            lines.append(_t("Фикрим: курс устарел, валютные суммы будут "
                            "неточными. Попросить обновить в учёте.",
                            "Fikrim: kurs eskirgan, valyutadagi summalar "
                            "notoʻgʻri boʻladi. hisob tizimida yangilashni soʻrash."))

    return Report("Качество данных", "\n".join(lines), nums)
