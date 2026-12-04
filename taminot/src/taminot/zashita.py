"""Кому деньги. Решает код по конфигу клиента, а не персона и не агент.

Importers: scripts/zakaz.py (zakaz_pravka), tests/test_bagi_24_11.py.

Денежные команды (order, debts, prices, document) показывают суммы всем,
кого бот слушает: группа отдела одна. Поэтому правило о деньгах — одно на
все отделы и решается кодом, а не персоной:

  Группа — один экран на всех: что увидел один впущенный, увидели все.
  Поэтому деньги в группу — только если право есть у каждого, кого бот
  слушает. Право — у хозяев (majlis.listen.owners) и у тех, кто записан в
  majlis.listen.pul конфига клиента. Пусто — закрыто (fail closed).

Классы данных — как там же: ish (штуки, даты, названия) и pul (суммы,
цены, оплаты, долг). Без права колонка pul вырезается, строка остаётся;
команда, которая вся про деньги, отвечает одной фразой RAD.
"""
from __future__ import annotations

import re
from typing import Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

SINF = ("ish", "pul")

RAD = ("Суммы не показываю: право на деньги есть не у всех, кто читает группу. "
       "Штуки и даты — можно.")

# Название колонки, по которому видно, что в ней деньги. Ловим широко:
# лишний раз спрятать цену дешевле, чем один раз показать.
DENGI = re.compile(
    r"(narx|summa|sum$|price|oplata|to.?lov|pul|money|foyda|profit|marja|margin|ustama|"
    r"nacenka|tannarx|qarz|debt|usd|dollar|\$|uzs|so.?m$|kurs|tushum|xarajat|cost|"
    r"сумм|цен|оплат|долг|себестоим|прибыл|марж|наценк|доллар|выручк)", re.I)


def sinf(nom: str, tur: str = "", pul_blokda: bool = False, nomsiz: bool = False) -> str:
    """Класс колонки: pul или ish.

    tur — вид значений из снимка (sana, son, matn, aralash, bosh);
    pul_blokda — колонка в денежном блоке (там, где Oplata): там всё, кроме
    даты, — доллары, хоть и называется «Prixod»;
    nomsiz — у колонки нет шапки: что в ней, не знаем, и числа прячем.
    """
    if tur == "sana":
        return "ish"
    if pul_blokda and not re.match(r"(?i)^(sana|дата)", nom):
        return "pul"
    if nomsiz:
        return "pul" if tur in ("son", "aralash") else "ish"
    return "pul" if DENGI.search(str(nom or "").split("#")[0]) else "ish"


def _ids(xs) -> List[int]:
    out = []
    for x in xs or ():
        try:
            out.append(int(x))
        except (TypeError, ValueError):
            continue
    return out


def guruh_pul(majlis: Mapping, allowed: Optional[Iterable[int]] = None) -> bool:
    """Можно ли суммы в группу отдела.

    majlis — раздел `majlis` конфига клиента; allowed — кого бот слушает
    сейчас (scripts/access.allowed: конфиг + выданные командой /allow).
    Хозяева — owners, а если их нет, то allow (как в scripts/access.owners).
    """
    listen = (majlis or {}).get("listen") or {}
    egalar = set(_ids(listen.get("owners"))) or set(_ids(listen.get("allow")))
    pravo = egalar | set(_ids(listen.get("pul")))
    vse = egalar | set(_ids(listen.get("allow") if allowed is None else allowed))
    return bool(vse) and vse <= pravo


def kesish(kolonki: Sequence[Dict], pul: bool) -> Tuple[List[Dict], List[str]]:
    """Оставить колонки, которые можно показать. Возвращает (колонки, имена вырезанных)."""
    if pul:
        return list(kolonki), []
    ost = [k for k in kolonki if k.get("sinf") != "pul"]
    return ost, [k["nom"] for k in kolonki if k.get("sinf") == "pul"]


# ───────────────────── правка черновика заказа (24.11) ─────────────────────

# Роли из users (db/orders.py), которые решают по черновику: те же, кому
# reject() даёт отклонить заказ. Утверждение — отдельно, по сумме (approve).
ZAKAZ_ROLI = ("director", "supply")


def zakaz_pravka(majlis: Mapping, uid, allowed: Iterable[int], rol: Optional[str]) -> Tuple[bool, str]:
    """Можно ли по просьбе человека uid поменять количество в черновике заказа.

    Количество — это сумма заказа, то есть деньги. Поэтому просить правку
    может только тот, у кого право на деньги по конфигу клиента (хозяева и
    majlis.listen.pul — как guruh_pul) или кто решает по заказам в списке
    users (директор, снабженец). И только впущенный в группу: выгнанного
    командой /deny роль в базе не спасает. Утвердить правка не может —
    утверждает человек кнопкой, approve проверит право на новую сумму.
    """
    try:
        uid = int(uid)
    except (TypeError, ValueError):
        return False, "не знаю, кто просил: нужен числовой id человека из inbox (--kto)"
    listen = (majlis or {}).get("listen") or {}
    egalar = set(_ids(listen.get("owners"))) or set(_ids(listen.get("allow")))
    if uid in egalar:
        return True, ""
    if uid not in set(_ids(allowed)):
        return False, "человека с id {} нет среди тех, кого слушает группа".format(uid)
    if uid in set(_ids(listen.get("pul"))) or (rol or "") in ZAKAZ_ROLI:
        return True, ""
    return False, ("у него нет права менять заказ: это деньги. Поправить может директор, "
                   "снабженец или хозяин группы — пусть он попросит")
