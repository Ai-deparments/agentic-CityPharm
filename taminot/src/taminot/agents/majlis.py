"""Ежедневный мажлис отдела снабжения.

Importers: scripts/majlis.py, tests/test_agents.py

Что это. Агенты по очереди докладывают в группу, а главный агент
собирает из докладов одно решение. Порядок не случайный: сначала
говорит Сторож данных — можно ли вообще сегодня считать, — и только
потом остальные.

С 20.10 заказ и замороженные деньги докладывает сам главный: Снабженца
и Кладовщика в отделе больше нет. Поэтому он говорит дважды — открывает
расчётом заказа и закрывает решением, — а не пять раз подряд.

Про перекрёстные реплики. Агенты ссылаются друг на друга, но ссылки
не выдуманы для красоты: каждая берётся из посчитанного. Снабженец
упоминает Сторожа, только если тот реально нашёл дубли; Аналитик
вспоминает про заказ, только если верхняя позиция заказа правда
класса A. Нет факта — нет реплики.

Числа во всех текстах пришли из core/ через jobs/analyze.py. Здесь
их не считают и не форматируют заново — закон 9 CLAUDE.md.
"""
from __future__ import annotations

import datetime
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Dict, List, Optional

from ..core.money import ZERO, fmt_auto, money, plural, round_to
from ..core.order import terms
from ..jobs import analyze
from . import BOSHLIQ, BY_KEY, Agent, waiting

WEEKDAYS = ("понедельник", "вторник", "среда", "четверг",
            "пятница", "суббота", "воскресенье")
MONTHS = ("января", "февраля", "марта", "апреля", "мая", "июня", "июля",
          "августа", "сентября", "октября", "ноября", "декабря")


def date_ru(d: datetime.date) -> str:
    return "{} {}, {}".format(d.day, MONTHS[d.month - 1], WEEKDAYS[d.weekday()])


@dataclass
class Turn:
    """Одна реплика в мажлисе."""
    agent: Agent
    text: str
    # Числа, которые в этой реплике посчитаны — для render/verify.py.
    numbers: List[Decimal] = field(default_factory=list)
    names: List[str] = field(default_factory=list)


@dataclass
class Majlis:
    date: datetime.date
    turns: List[Turn]
    order_rows: List[Dict] = field(default_factory=list)
    order_total: Decimal = ZERO
    # Есть ли сегодня что подписывать — от этого зависит кнопка.
    needs_button: bool = False
    # О каких черновиках диспетчер напомнил: отметку ставит отправка
    # (scripts/majlis.py), не сборка — показ без --send не считается.
    eslatma: List[Dict] = field(default_factory=list)

    def as_text(self) -> str:
        return "\n\n".join(
            "{}\n{}".format(t.agent.signature(), t.text) for t in self.turns)


def _dup_note(quality_rows: Optional[Dict]) -> str:
    """Реплика главного в адрес Сторожа — только если дубли реально есть."""
    if not quality_rows:
        return ""
    extra = quality_rows.get("extra_cards") or 0
    if not extra:
        return ""
    return ("Qorovul {} {} нашёл — остатки считаю по склейке карточек, "
            "иначе заказал бы лишнего.".format(
                extra, plural(extra, "дубль", "дубля", "дублей")))


def build(db_path: str, cfg: Dict,
          today: Optional[datetime.date] = None) -> Majlis:
    """Собрать мажлис. Ничего не отправляет — только считает и строит текст."""
    today = today or datetime.date.today()
    weekly = today.strftime("%a") == (cfg.get("majlis") or {}).get("weekly_day", "Mon")
    turns: List[Turn] = []

    # ── 1. Сторож данных. Говорит первым: от него зависит, верить ли остальным
    qorovul = BY_KEY["qorovul"]
    q_rep = analyze.data_quality(db_path)
    dup = _duplicates_summary(db_path)
    turns.append(Turn(qorovul, q_rep.text, q_rep.numbers))

    # ── 2. Главный: что кончается и сколько заказать
    o_rep = analyze.morning_order(
        db_path,
        *terms(cfg))
    note = _dup_note(dup)
    turns.append(Turn(BOSHLIQ, (note + "\n\n" + o_rep.text) if note else o_rep.text,
                      o_rep.numbers + ([money(dup["extra_cards"])] if note else []),
                      o_rep.names))

    # ── 3. Аналитик. Про заказ вспоминает, только если верхняя позиция — класс A
    tah = BY_KEY["tahlilchi"]
    a_rep = analyze.abc_report(db_path)
    a_note = ""
    if o_rep.rows:
        top_name = o_rep.rows[0]["name"]
        cls = next((r["class"] for r in a_rep.rows if r["name"] == top_name), "")
        if cls == "A":
            a_note = ("То, что Boshliq поставил первым — {} — у меня "
                      "класс A. Потерять его дороже всего.".format(top_name))
    turns.append(Turn(tah, (a_note + "\n\n" + a_rep.text) if a_note else a_rep.text,
                      a_rep.numbers, a_rep.names))

    # ── 4. Замороженные деньги. Отдельной реплики больше нет — сравнение
    #       с заказом уходит в решение главного: это готовый ответ на
    #       вопрос «где взять денег», и место ему рядом с суммой заказа.
    d_rep = analyze.dead_stock(db_path)
    order_total = round_to(sum((money(r["cost_total"]) for r in o_rep.rows), ZERO), 0)
    dead_total = round_to(sum((money(r["money"]) for r in d_rep.rows), ZERO), 0)
    d_note = ""
    if order_total > ZERO and dead_total > order_total:
        d_note = ("На заказ нужно {}, а без движения на складе лежит {} — "
                  "больше, чем весь заказ. Деньги есть, просто не в том "
                  "товаре.".format(fmt_auto(order_total), fmt_auto(dead_total)))

    # ── 4б. Диспетчер поставок. Только когда есть что сказать: заказы
    #       после «да» в пути, опоздания или черновики без решения
    try:
        k_rep = BY_KEY["kuzatuvchi"].run({"db": db_path, "cfg": cfg, "today": today})
    except Exception:  # noqa: BLE001 — без таблицы заказов мажлис всё равно нужен
        k_rep = None
    if k_rep is not None and k_rep.text:
        turns.append(Turn(BY_KEY["kuzatuvchi"], k_rep.text, k_rep.numbers, k_rep.names))

    # ── 5. Те, кому нечем считать. Раз в неделю, чтобы не стать шумом
    if weekly:
        for ag in waiting():
            turns.append(Turn(ag, "Посчитать не могу: {}.\n\nМодуль написан "
                                  "и покрыт тестами — ждёт данных, не кода."
                              .format(ag.blocked), []))

    # ── 6. Главный. Одно решение, а не пересказ всего сказанного.
    #       Список замороженного — после решения: сначала что делать,
    #       потом подробности для того, кто захочет их прочитать.
    tail = [x for x in (d_note, d_rep.text) if x]
    v_text, v_nums = _verdict(o_rep, order_total, dead_total, dup)
    turns.append(Turn(BOSHLIQ, "\n\n".join([v_text] + tail),
                      [order_total, dead_total] + v_nums + d_rep.numbers,
                      o_rep.names + d_rep.names))

    eslatma = (k_rep.extra.get("eslatma") or []) if (k_rep is not None and k_rep.text) else []
    return Majlis(date=today, turns=turns, order_rows=o_rep.rows,
                  order_total=order_total, needs_button=bool(o_rep.rows),
                  eslatma=eslatma)


def _verdict(o_rep, order_total: Decimal, dead_total: Decimal,
             dup: Optional[Dict]):
    """Вывод начальника: что решаем сегодня. Одно действие, не список.

    Возвращает текст и числа, которые в нём названы, — для проверки
    render/verify.py: раньше в список шли только две суммы, а число
    позиций, потеря и число дублей в реплике оставались непроверенными.
    """
    if not o_rep.rows:
        out = ["Сегодня заказывать нечего — ни одна позиция не уходит в "
               "минус до прихода поставки."]
        if dead_total > ZERO:
            out.append("Единственное, что просит внимания — {} без движения "
                       "на складе.".format(fmt_auto(dead_total)))
        return "\n\n".join(out), []

    rows = o_rep.rows
    top = rows[0]
    no_price = sum(1 for r in rows if not r.get("price_known", True))
    nums = [money(len(rows)), money(no_price), top["lost_profit"], top["days_left"]]
    head = ("Решение на сегодня одно: подписать заявку на {} по {} {}"
            .format(fmt_auto(order_total), len(rows),
                    plural(len(rows), "позиции", "позициям", "позициям")))
    # Сумма заявки — только по позициям с ценой. Без этой оговорки
    # «заявка на X по N позициям» читалась бы как полная цена всех N.
    if no_price:
        head += (" — у {} из них закупочной цены нет, в сумму они не вошли"
                 .format(no_price))
    out = [head + "."]
    if top.get("lost_known", True) and money(top["lost_profit"]) > ZERO:
        out.append("Срочнее всего {} — потеряем {}, если не заказать."
                   .format(top["name"], fmt_auto(top["lost_profit"])))
    elif top.get("lost_known", True):
        # Ни у кого полка до прихода не опустеет — только запас тает.
        # «Потеряем 0 сум» звучало бы как «можно не заказывать».
        out.append("Срочнее всего {} — хватит на {} дн., до прихода дотянет, но без запаса."
                   .format(top["name"], str(round_to(top["days_left"], 1)).replace(".", ",")))
    else:
        out.append("Срочнее всего {} — хватит на {} дн.; потерю не посчитать, "
                   "нет цены.".format(top["name"],
                                      str(round_to(top["days_left"], 1)).replace(".", ",")))
    if dup and dup.get("extra_cards"):
        out.append("Qorovul просит почистить {} {} в учёте. "
                   "Это не срочно сегодня, но пока они есть, наши остатки "
                   "расходятся с экраном учёта.".format(
                       dup["extra_cards"], plural(dup["extra_cards"], "карточку-двойника",
                                                  "карточки-двойника", "карточек-двойников")))
        nums.append(money(dup["extra_cards"]))
    out.append("Нажми «Тасдиқлаш» — соберу заявку с подписями. "
               "Пока это бумага, а не заказ: наружу агент не отправляет "
               "ничего.")
    return "\n\n".join(out), nums


def _duplicates_summary(db_path: str) -> Optional[Dict]:
    """Сколько лишних карточек. Считает queries.extra_cards и только он:
    два агента не должны называть разные числа об одном и том же."""
    from ..db import queries as q
    con = q.connect(db_path)
    try:
        c = q.extra_cards(con)
    except Exception:
        return None
    finally:
        con.close()
    return {"items": c["items"], "merged": c["merged"],
            "extra_cards": c["extra"]}
