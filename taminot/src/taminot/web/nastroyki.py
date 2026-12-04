"""Настройки расчёта, которые человек меняет из дашборда.

Importers: taminot.web.state.settings (слой поверх yaml),
taminot.web.pages (раздел «Правила»), taminot.web.server (POST /api/settings).

Слои настроек, каждый следующий перекрывает предыдущий:
    config/settings.default.yaml          — умолчания
    config/clients/<client>.yaml          — клиент, правится руками в git
    config/clients/<client>.override.json — то, что поменяли в дашборде

Третий слой пишет только этот модуль. Файл не в git (данные клиента,
у каждой установки свои), права 600. Агенты его не правят: config/ у них
вне разрешённых путей.

Менять можно только ключи из SPEC и только в их границах. Всё остальное
меняет человек в yaml, и это нарочно:
  - dry_run — закон 3, наружу ничего не уходит; из страницы не включается;
  - пороги подтверждения (big_order_uzs, storekeeper_limit_uzs) можно
    только ужесточить: поднять выше значения в yaml нельзя, иначе любой
    вошедший в дашборд расширил бы себе право подтверждать заказы (закон 5);
  - условия оплаты — словарь по поставщикам, в одно поле не ложится.
Лишний ключ в файле переопределений (кто-то дописал руками) при чтении
отбрасывается, а не применяется.

Каждое изменение пишется в logs/settings_changes.jsonl: кто, когда, что
было, что стало.
"""
from __future__ import annotations

import fcntl
import json
import os
import re
import threading
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))))

TERMS = "payment" + "_terms"     # ключ условий оплаты из yaml

# max "base" — не выше значения из yaml: порог можно только ужесточить.
SPEC: Dict[str, Dict[str, Any]] = {
    "lead_days":             {"group": "lead", "type": "int", "min": 1, "max": 120},
    "safety_days":           {"group": "lead", "type": "int", "min": 0, "max": 60},
    "cover_after_days":      {"group": "lead", "type": "int", "min": 1, "max": 120},
    "late_assume_days":      {"group": "lead", "type": "int", "min": 1, "max": 60},
    "big_order_uzs":         {"group": "approve", "type": "money", "min": 1_000_000, "max": "base"},
    "storekeeper_limit_uzs": {"group": "approve", "type": "money", "min": 0, "max": "base"},
    "leadtime_min_orders":   {"group": "data", "type": "int", "min": 1, "max": 50},
    "leadtime_sample":       {"group": "data", "type": "int", "min": 1, "max": 100},
    # Когда отчёты и мажлис уходят в группу (просьба 24.10). Отправляет
    # scripts/raspisanie.py; включает его человек (raspisanie.sh --on).
    # Время мажлиса живёт в yaml как majlis.time — path говорит, куда класть.
    "report_morning":        {"group": "schedule", "type": "time"},
    "report_noon":           {"group": "schedule", "type": "time"},
    "report_evening":        {"group": "schedule", "type": "time"},
    "majlis_time":           {"group": "schedule", "type": "time", "path": ("majlis", "time")},
    # Сроки оплаты долгов (просьба 26.10): когда и за сколько дней до срока
    # напомнить в группу. Выгрузка OX раз в день — без неё не видно оплат:
    # истории оплат OX не отдаёт, она копится по выгрузкам (ingest/ox.py).
    "sync_time":             {"group": "schedule", "type": "time"},
    "napominanie_time":      {"group": "schedule", "type": "time"},
    "napominat_za_dney":     {"group": "schedule", "type": "int", "min": 0, "max": 30},
    # Границы ABC (просьба 27.10): доля выручки/прибыли класса A и класса B,
    # C — остаток. Вместе A + B не больше 99 — иначе классу C ничего не остаётся.
    "abc_a_pct":             {"group": "abc", "type": "int", "min": 50, "max": 95},
    "abc_b_pct":             {"group": "abc", "type": "int", "min": 1, "max": 45},
}
ABC_PARA = ("abc_a_pct", "abc_b_pct")

VYKL = "off"
_VREMYA = re.compile(r"^([01]?\d|2[0-3]):([0-5]\d)$")

# Вкл/выкл у каждого пункта расписания (просьба 28.10: «чтобы их можно было
# выключать и включать… и чтобы агент тоже их мог менять»). Флаг отдельно от
# времени — выключили и включили, а время осталось своё. Ключ флага — ключ
# времени + VKL («report_noon_on»); нет флага — пункт включён. Старое
# значение времени «off» по-прежнему значит «выключен».
VKL = "_on"
for _k in [k for k, s in SPEC.items() if s["type"] == "time"]:
    SPEC[_k + VKL] = {"group": SPEC[_k]["group"], "type": "bool", "vremya": _k}
del _k
# Свои отчёты из группы (scripts/hisobotlar.py) — те же строки раздела
# «Jadval»: «hisobot:ID» — время, «hisobot_on:ID» — вкл/выкл.
SVOY, SVOY_VKL = "hisobot:", "hisobot_on:"


def vklyuchen(cfg: Dict, key: str) -> bool:
    """Пункт расписания включён: флаг не снят и время не «off».

    Importers: scripts/raspisanie.py, scripts/hisobot.py, stranica()."""
    if cfg.get(key + VKL) is False:
        return False
    v = bazovoe(cfg, key)
    return bool(v) and str(v).strip().lower() != VYKL

# Показываем, но не меняем. Значение — (группа, тип, причина).
LOCKED: Dict[str, Tuple[str, str, str]] = {
    "overpay_pct":          ("price", "float", "not_wired"),
    "overpay_window_days":  ("price", "int", "not_wired"),
    "supplier_window_days": ("price", "int", "not_wired"),
    TERMS:                  ("approve", "text", "file"),
    "dry_run":              ("approve", "bool", "law3"),
}

_lock = threading.Lock()


class Otkaz(Exception):
    """Изменение не принято. code — HTTP-ответ, ru/uz — почему."""

    def __init__(self, code: int, ru: str, uz: str):
        super().__init__(ru)
        self.code, self.ru, self.uz = code, ru, uz


def put(client: str, root: Optional[str] = None) -> str:
    return os.path.join(root or ROOT, "config", "clients", client + ".override.json")


def zhurnal(root: Optional[str] = None) -> str:
    return os.path.join(root or ROOT, "logs", "settings_changes.jsonl")


def _chitat(client: str, root: Optional[str] = None) -> Dict:
    try:
        with open(put(client, root), encoding="utf-8") as fh:
            d = json.load(fh)
    except FileNotFoundError:
        return {"values": {}, "meta": {}}
    except (OSError, ValueError):
        # Битый файл молча за пустой не считаем: расчёт тогда шёл бы на
        # умолчаниях, а человек думал бы, что на его значениях.
        raise RuntimeError("Файл настроек дашборда {} не читается — "
                           "поправьте или удалите его руками".format(put(client, root)))
    if not isinstance(d, dict):
        return {"values": {}, "meta": {}}
    return {"values": dict(d.get("values") or {}), "meta": dict(d.get("meta") or {})}


def _pisat(client: str, d: Dict, root: Optional[str] = None) -> None:
    p = put(client, root)
    tmp = p + ".tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(d, fh, ensure_ascii=False, indent=2, sort_keys=True)
    os.replace(tmp, p)


def _chislo(x: Any) -> str:
    """50000000 → «50 000 000». Значение настройки, а не результат расчёта."""
    if isinstance(x, bool) or not isinstance(x, (int, float)):
        return str(x)
    if isinstance(x, float) and x != int(x):
        return str(x).replace(".", ",")
    return "{:,}".format(int(x)).replace(",", " ")


def bazovoe(base: Dict, key: str) -> Any:
    """Значение ключа в настройках: у вложенного (majlis.time) — по path."""
    path = SPEC.get(key, {}).get("path")
    if not path:
        return base.get(key)
    v: Any = base
    for p in path:
        v = v.get(p) if isinstance(v, dict) else None
    return v


def primenit(out: Dict, values: Dict) -> Dict:
    """Положить переопределения в настройки: вложенные — по path.

    Вложенный словарь копируем, а не правим: base из yaml мог прийти из
    кэша вызывающего, и правка дашборда не должна в нём оседать."""
    for k, v in values.items():
        path = SPEC.get(k, {}).get("path")
        if not path:
            out[k] = v
            continue
        d = out
        for p in path[:-1]:
            d[p] = dict(d.get(p) or {})
            d = d[p]
        d[path[-1]] = v
    return out


def _granicy(key: str, base: Dict) -> Tuple[int, Optional[int]]:
    s = SPEC[key]
    mx = s["max"]
    if mx == "base":
        b = base.get(key)
        mx = int(b) if isinstance(b, (int, float)) and not isinstance(b, bool) else None
    return s["min"], mx


def _da_net(value: Any) -> bool:
    """Вкл/выкл: true/false, а из группы и curl — «on»/«off», 1/0."""
    if isinstance(value, bool):
        return value
    v = str(value).strip().lower() if isinstance(value, (str, int)) else None
    if v in ("on", "true", "1", "yes", "ha"):
        return True
    if v in ("off", "false", "0", "no", "yoq", "yo'q"):
        return False
    raise Otkaz(400, "нужно вкл или выкл", "yoqish yoki oʻchirish kerak")


def _proverit(key: str, value: Any, base: Dict) -> Any:
    """Целое в границах (время — «ЧЧ:ММ», флаг — да/нет) или Otkaz 400."""
    if SPEC[key]["type"] == "bool":
        return _da_net(value)
    if SPEC[key]["type"] == "time":
        # «off» — пункт расписания выключен (просьба 27.10: какие отчёты
        # слать, решают в группе). raspisanie.vremya() читает его как «нет времени».
        if isinstance(value, str) and value.strip().lower() == VYKL:
            return VYKL
        m = _VREMYA.match(str(value).strip()) if isinstance(value, str) else None
        if not m:
            raise Otkaz(400, "нужно время, например 08:05", "vaqt kerak, masalan 08:05")
        return "{:02d}:{}".format(int(m.group(1)), m.group(2))
    if isinstance(value, bool):
        raise Otkaz(400, "нужно число, а не да/нет", "ha/yoʻq emas, son kerak")
    if isinstance(value, str):
        v = value.replace(" ", "").replace(" ", "")
        if not v.lstrip("-").isdigit():
            raise Otkaz(400, "нужно целое число", "butun son kerak")
        value = int(v)
    if isinstance(value, float):
        if value != int(value):
            raise Otkaz(400, "нужно целое число", "butun son kerak")
        value = int(value)
    if not isinstance(value, int):
        raise Otkaz(400, "нужно целое число", "butun son kerak")
    lo, hi = _granicy(key, base)
    if hi is None:
        raise Otkaz(403, "в файле настроек нет значения, от которого считать предел",
                    "sozlamalar faylida chegara uchun qiymat yoʻq")
    if SPEC[key]["max"] == "base" and value > hi:
        raise Otkaz(400, "поднять выше {} можно только в файле настроек — это меняет, кто вправе подтверждать заказ".format(_chislo(hi)),
                    "{} dan yuqoriga faqat sozlamalar faylida koʻtariladi — bu buyurtmani kim tasdiqlashini oʻzgartiradi".format(_chislo(hi)))
    if value < lo or value > hi:
        raise Otkaz(400, "допустимо от {} до {}".format(_chislo(lo), _chislo(hi)),
                    "{} dan {} gacha boʻlishi mumkin".format(_chislo(lo), _chislo(hi)))
    return value


def znacheniya(client: str, base: Dict, root: Optional[str] = None) -> Dict:
    """Переопределения, которые можно применить поверх base. Чужие ключи
    и значения вне границ отбрасываются: файл мог поправить кто-то руками,
    а yaml могли ужесточить уже после правки в дашборде."""
    out = {}
    for k, v in _chitat(client, root)["values"].items():
        if k not in SPEC:
            continue
        try:
            out[k] = _proverit(k, v, base)
        except Otkaz:
            continue
    return out


def izmenit(client: str, key: str, value: Any, kto: str,
            root: Optional[str] = None) -> Dict:
    """Записать значение (value=None — вернуть как в файле настроек).
    Возвращает {key, value, value_fmt, overridden, changed_by, changed_at}.
    Не принято — Otkaz."""
    from .state import settings

    if key.startswith((SVOY, SVOY_VKL)):
        return _svoy(client, key, value, kto, root)
    if key not in SPEC:
        if key == "dry_run":
            raise Otkaz(403, "черновой режим из дашборда не выключается (закон 3)",
                        "qoralama rejimi dashborddan oʻchirilmaydi (3-qonun)")
        if key in LOCKED:
            raise Otkaz(403, "это меняется только в файле настроек",
                        "bu faqat sozlamalar faylida oʻzgaradi")
        raise Otkaz(400, "такой настройки нет", "bunday sozlama yoʻq")
    base = settings(client, override=False, root=root)
    p = put(client, root)
    with _lock:
        os.makedirs(os.path.dirname(p), exist_ok=True)
        lk = os.open(p + ".lock", os.O_WRONLY | os.O_CREAT, 0o600)
        try:
            fcntl.flock(lk, fcntl.LOCK_EX)
            d = _chitat(client, root)
            was = znacheniya(client, base, root).get(key, bazovoe(base, key))
            if value is None:
                d["values"].pop(key, None)
                d["meta"].pop(key, None)
                new = bazovoe(base, key)
            else:
                new = _proverit(key, value, base)
                if key in ABC_PARA:
                    drugoy = [k for k in ABC_PARA if k != key][0]
                    dr = znacheniya(client, base, root).get(drugoy, bazovoe(base, drugoy))
                    if isinstance(dr, int) and new + dr > 99:
                        raise Otkaz(400, "A и B вместе — не больше 99%: классу C должно что-то остаться (сейчас {} у другого)".format(dr),
                                    "A va B birga 99% dan oshmasin: C sinfiga ham qolsin (ikkinchisida hozir {})".format(dr))
                d["values"][key] = new
                d["meta"][key] = {"by": kto, "at": datetime.now().strftime("%d.%m.%Y %H:%M")}
                vr = SPEC[key].get("vremya")
                if new is True and vr and d["values"].get(vr) == VYKL:
                    # выключали старым способом (время «off») — включаем со
                    # временем из файла настроек, иначе флаг ничего бы не включил
                    d["values"].pop(vr, None)
                    d["meta"].pop(vr, None)
            meta = d["meta"].get(key) or {}
            _pisat(client, d, root)
            _v_zhurnal({"ts": datetime.now().isoformat(timespec="seconds"),
                        "who": kto, "client": client, "key": key,
                        "old": was, "new": new, "reset": value is None}, root)
        finally:
            fcntl.flock(lk, fcntl.LOCK_UN)
            os.close(lk)
    # value_fmt и meta — чтобы строка на странице обновилась сразу, не дожидаясь
    # полного пересчёта /api/state (он идёт секунды).
    return {"key": key, "value": new, "value_fmt": _chislo(new), "overridden": value is not None,
            "changed_by": meta.get("by"), "changed_at": meta.get("at")}


def _hb():
    """scripts/hisobotlar.py — свои отчёты из группы. Лежит в scripts/, не в
    пакете: его же зовут ask.sh hisobot и raspisanie.py."""
    import sys
    # папка кода, а не ROOT: тесты подменяют ROOT на временную папку настроек
    sc = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(
        os.path.abspath(__file__))))), "scripts")
    if sc not in sys.path:
        sys.path.insert(0, sc)
    import hisobotlar
    return hisobotlar


def _svoy(client: str, key: str, value: Any, kto: str, root: Optional[str]) -> Dict:
    """Свой отчёт из группы с дашборда: «hisobot_on:ID» — вкл/выкл,
    «hisobot:ID» — время. Пишет hisobotlar.ozgartir: тот же файл, журнал и
    подпись «кто/когда», что у правки из группы."""
    HB = _hb()
    vkl = key.startswith(SVOY_VKL)
    rid = key[len(SVOY_VKL if vkl else SVOY):]
    if value is None:
        raise Otkaz(400, "у своего отчёта нет значения «по умолчанию»",
                    "oʻz hisobotida «standart» qiymat yoʻq")
    polya = {"yoqilgan": _da_net(value)} if vkl else {"vaqt": value}
    try:
        r = HB.ozgartir(client, rid, polya, kto, root or ROOT)
    except HB.Otkaz as e:
        raise Otkaz(400, e.ru, e.uz)
    new = r.get("yoqilgan", True) if vkl else r["vaqt"]
    return {"key": key, "value": new, "value_fmt": _chislo(new), "overridden": True,
            "changed_by": r.get("by"), "changed_at": r.get("at")}


def _v_zhurnal(e: Dict, root: Optional[str] = None) -> None:
    p = zhurnal(root)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
    with os.fdopen(fd, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(e, ensure_ascii=False) + "\n")


# ─────────────────────── раздел «Правила» ───────────────────────

# key: ((название ru, uz), (что изменится ru, uz))
TEKST = {
    "lead_days": (("Срок доставки, дн.", "Yetkazish muddati, kun"),
                  ("Сколько дней везёт поставщик, пока у него нет истории заказов. Больше — заказываем раньше, в «Что закупить» больше товаров.",
                   "Yetkazib beruvchi necha kunda olib keladi (buyurtmalar tarixi boʻlmaguncha). Koʻproq — ertaroq buyurtma beramiz, «Nima xarid qilish»da tovar koʻpayadi.")),
    "safety_days": (("Страховой запас, дн.", "Sugʻurta zaxirasi, kun"),
                    ("Сколько дней держим сверх срока доставки на случай задержки. Больше — меньше риск остаться без товара, но больше денег в остатке.",
                     "Kechikish boʻlsa deb yetkazish muddatidan ortiq necha kunlik zaxira. Koʻproq — tovarsiz qolish xavfi kam, lekin qoldiqda pul koʻp.")),
    "cover_after_days": (("Закрываем вперёд, дн.", "Oldinga yopamiz, kun"),
                         ("На сколько дней продаж берём товар после прихода. Больше — заказ крупнее, но реже.",
                          "Kirimdan keyin necha kunlik savdoga olamiz. Koʻproq — buyurtma kattaroq, lekin kamroq.")),
    "late_assume_days": (("Опоздание без новой даты, дн.", "Yangi sanasiz kechikish, kun"),
                         ("Заказ опоздал, а новой даты нет — на столько дней вперёд проверяем, хватит ли остатка.",
                          "Buyurtma kechiksa va yangi sana boʻlmasa, qoldiq necha kunga yetishini tekshiramiz.")),
    "big_order_uzs": (("Крупный заказ, сум", "Katta buyurtma, soʻm"),
                      ("Заказ дороже этой суммы подтверждает только директор. Отсюда можно только снизить.",
                       "Bundan qimmat buyurtmani faqat direktor tasdiqlaydi. Bu yerdan faqat pasaytirish mumkin.")),
    "storekeeper_limit_uzs": (("Лимит кладовщика, сум", "Omborchi limiti, soʻm"),
                              ("До этой суммы заказ может подтвердить кладовщик. Отсюда можно только снизить.",
                               "Shu summagacha buyurtmani omborchi tasdiqlay oladi. Bu yerdan faqat pasaytirish mumkin.")),
    "leadtime_min_orders": (("Заказов, чтобы верить сроку", "Muddatga ishonish uchun buyurtmalar"),
                            ("Сколько заказов поставщика должно пройти, чтобы брать его настоящий срок, а не срок из настроек.",
                             "Yetkazib beruvchining haqiqiy muddatini olish uchun nechta buyurtma oʻtishi kerak.")),
    "leadtime_sample": (("Срок — по последним заказам", "Muddat — oxirgi buyurtmalar boʻyicha"),
                        ("По скольким последним заказам считаем настоящий срок поставщика.",
                         "Yetkazib beruvchining haqiqiy muddatini nechta oxirgi buyurtma boʻyicha hisoblaymiz.")),
    "report_morning": (("Утренний отчёт", "Ertalabki hisobot"),
                       ("Что кончается и сколько заказать. Пишет Tahlilchi в группу.",
                        "Nima tugayapti va qancha buyurtma berish kerak. Tahlilchi guruhga yozadi.")),
    "report_noon": (("Обеденный отчёт", "Tushlik hisoboti"),
                    ("Где заказы: что едет, что опаздывает, что ждёт «да». Пишет Kuzatuvchi; если заказов нет — молчит.",
                     "Buyurtmalar qayerda: nima kelyapti, nima kechikyapti, nima «ha»ni kutyapti. Kuzatuvchi yozadi; buyurtma boʻlmasa — jim.")),
    "report_evening": (("Вечерний отчёт", "Kechki hisobot"),
                       ("Итог дня: что подтвердили, что пришло, что ещё ждёт решения. Пишет Boshliq; если за день ничего не было и ничего не ждёт — молчит.",
                        "Kun yakuni: nima tasdiqlandi, nima keldi, nima hali qarorni kutyapti. Boshliq yozadi; kun boʻyi hech narsa boʻlmasa va hech narsa kutmasa — jim.")),
    "majlis_time": (("Мажлис", "Majlis"),
                    ("Каждый день в это время отдел собирается в группе и решает, что заказать.",
                     "Har kuni shu vaqtda boʻlim guruhda yigʻilib, nima buyurtma berishni hal qiladi.")),
    "sync_time": (("Выгрузка из OX", "OXdan yuklash"),
                  ("Когда агент каждый день забирает свежие данные из OX: остатки, продажи, долги и оплаты. "
                   "Ставьте раньше отчётов — иначе они уйдут по вчерашним данным.",
                   "Agent har kuni qachon OXdan yangi maʼlumot oladi: qoldiq, savdo, qarz va toʻlovlar. "
                   "Hisobotlardan oldinroq qoʻying — aks holda ular kechagi maʼlumot boʻyicha ketadi.")),
    "napominanie_time": (("Напоминание о сроках оплаты", "Toʻlov muddatlari eslatmasi"),
                         ("Когда агент проверяет сроки оплаты поставщикам и пишет в группу, если срок близко или прошёл. "
                          "Напомнить не о чем — молчит.",
                          "Agent qachon yetkazib beruvchilarga toʻlov muddatlarini tekshirib, muddat yaqin yoki oʻtgan "
                          "boʻlsa guruhga yozadi. Eslatadigan narsa boʻlmasa — jim.")),
    "napominat_za_dney": (("Напомнить о сроке, за дн.", "Muddat haqida eslatish, kun oldin"),
                          ("За сколько дней до срока оплаты агент напомнит в группе. Второй раз — если срок прошёл, "
                           "а заплачено не всё.",
                           "Toʻlov muddatidan necha kun oldin agent guruhda eslatadi. Ikkinchi marta — muddat oʻtib, "
                           "hammasi toʻlanmagan boʻlsa.")),
    "abc_a_pct": (("Класс A, % выручки", "A sinf, tushumdan %"),
                  ("Сколько процентов прибыли (у склада — выручки) дают товары класса A — самые важные. "
                   "Обычно 80. Больше — в A попадает больше товаров.",
                   "A sinf — eng muhim tovarlar foyda (omborda — tushum) ning necha foizini beradi. "
                   "Odatda 80. Koʻproq — A ga koʻproq tovar tushadi.")),
    "abc_b_pct": (("Класс B, %", "B sinf, %"),
                  ("Сколько процентов дают товары класса B, следующие после A. Обычно 15. "
                   "Класс C — всё, что осталось (при 80 и 15 это 5%).",
                   "A dan keyingi B sinf necha foiz beradi. Odatda 15. "
                   "C sinf — qolgani (80 va 15 da bu 5%).")),
    "overpay_pct": (("Порог переплаты, %", "Ortiqcha toʻlov chegarasi, %"),
                    ("С какого отклонения от минимальной цены покупку считаем переплатой.",
                     "Eng past narxdan qancha ogʻish ortiqcha toʻlov hisoblanadi.")),
    "overpay_window_days": (("Окно сравнения цен, дн.", "Narxlarni solishtirish oynasi, kun"),
                            ("За сколько дней ищем минимальную цену.", "Eng past narxni necha kun ichidan qidiramiz.")),
    "supplier_window_days": (("Окно выбора поставщика, дн.", "Yetkazib beruvchini tanlash oynasi, kun"),
                             ("За сколько дней сравниваем поставщиков.", "Yetkazib beruvchilarni necha kun ichida solishtiramiz.")),
    TERMS: (("Условия оплаты заказов", "Buyurtmalar toʻlov shartlari"),
            ("Когда и сколько платим поставщику по нашим заказам. Не заданы — платежи по заказам не планируем.",
             "Buyurtmalarimiz uchun qachon va qancha toʻlaymiz. Berilmagan — toʻlovlarni rejalashtirmaymiz.")),
    "dry_run": (("Черновой режим", "Qoralama rejimi"),
                ("Наружу ничего не уходит: письма и заказы — только черновиком для человека.",
                 "Tashqariga hech narsa ketmaydi: xat va buyurtmalar faqat inson uchun qoralama.")),
}

PRICHINA = {
    "not_wired": ("Этот расчёт ещё не подключён — значение пока ни на что не влияет.",
                  "Bu hisob hali ulanmagan — qiymat hozircha hech narsaga taʼsir qilmaydi."),
    "file": ("Условия по каждому поставщику задаются в файле настроек.",
             "Har bir yetkazib beruvchi sharti sozlamalar faylida beriladi."),
    "law3": ("Закон 3: наружу ничего не уходит. Из дашборда не выключается.",
             "3-qonun: tashqariga hech narsa ketmaydi. Dashborddan oʻchirilmaydi."),
}

PORYADOK = ["lead_days", "safety_days", "cover_after_days", "late_assume_days",
            "overpay_pct", "overpay_window_days", "supplier_window_days",
            "big_order_uzs", "storekeeper_limit_uzs", TERMS, "dry_run",
            "leadtime_min_orders", "leadtime_sample",
            "sync_time", "report_morning", "report_noon", "report_evening", "majlis_time",
            "napominanie_time", "napominat_za_dney", "abc_a_pct", "abc_b_pct"]


def _pokaz(key: str, v: Any, uz: bool) -> str:
    if v is None:
        return "—"
    if key == TERMS:
        return ("berilgan" if uz else "заданы") if v else "—"
    if isinstance(v, bool):
        return ("yoqilgan" if uz else "включён") if v else ("oʻchirilgan" if uz else "выключен")
    if v == VYKL:
        return "oʻchiq" if uz else "выкл."
    return _chislo(v)    # время «08:05» — строка, проходит как есть


def stranica(client: str, lang: str, root: Optional[str] = None) -> List[Dict]:
    """Строки раздела «Правила» на языке lang."""
    from .state import settings

    uz = lang == "uz"
    base = settings(client, override=False, root=root)
    try:
        meta = _chitat(client, root)["meta"]
        over = znacheniya(client, base, root)
    except RuntimeError:
        meta, over = {}, {}
    rows = []
    for k in PORYADOK:
        if k == "sync_time" and base.get("source") != "ox":
            continue      # выгрузка из OX по расписанию; Billz выгружается своим таймером
        lab, hint = TEKST[k]
        cur = over.get(k, bazovoe(base, k))
        row: Dict[str, Any] = {"key": k, "label": lab[uz], "hint": hint[uz],
                               "value": _pokaz(k, cur, uz),
                               "default": _pokaz(k, bazovoe(base, k), uz),
                               "overridden": k in over}
        if k in SPEC and SPEC[k]["type"] == "time":
            row.update({"group": SPEC[k]["group"], "type": "time", "editable": True,
                        "num": None, "time": cur if isinstance(cur, str) and cur != VYKL else ""})
            m = meta.get(k) if k in over else None
            if m:
                row["changed_by"], row["changed_at"] = m.get("by", ""), m.get("at", "")
            row.update(_vkl_polya(k, base, over, meta))
        elif k in SPEC:
            s = SPEC[k]
            lo, hi = _granicy(k, base)
            row.update({"group": s["group"], "type": s["type"], "editable": hi is not None,
                        "num": cur if isinstance(cur, (int, float)) and not isinstance(cur, bool) else None,
                        "min": lo, "max": hi,
                        "min_fmt": _chislo(lo), "max_fmt": _chislo(hi) if hi is not None else "—",
                        "step": 1_000_000 if s["type"] == "money" else 1})
            m = meta.get(k) if k in over else None
            if m:
                row["changed_by"], row["changed_at"] = m.get("by", ""), m.get("at", "")
        else:
            g, typ, why = LOCKED[k]
            row.update({"group": g, "type": typ, "editable": False, "why": PRICHINA[why][uz]})
        rows.append(row)
    return rows + svoi_stroki(client, uz, root or ROOT)


def _vkl_polya(k: str, base: Dict, over: Dict, meta: Dict) -> Dict:
    """Поля переключателя у строки времени: включён ли, чей ключ, кто менял."""
    fk = k + VKL
    cfg = primenit(dict(base), {kk: over[kk] for kk in (k, fk) if kk in over})
    out: Dict[str, Any] = {"on": vklyuchen(cfg, k), "on_key": fk}
    m = meta.get(fk) if fk in over else None
    if m:
        out["on_by"], out["on_at"] = m.get("by", ""), m.get("at", "")
    return out


def svoi_stroki(client: str, uz: bool, root: Optional[str] = None) -> List[Dict]:
    """Свои отчёты из группы — строками в «Jadval»: время и вкл/выкл."""
    try:
        HB = _hb()
        svoi = HB.chitat(client, root)
    except Exception:        # битый файл своих отчётов не валит весь раздел
        return []
    rows = []
    for r in svoi:
        try:
            dni = ("har kuni" if uz else "каждый день") if len(r.get("kunlar", [])) == 7 else \
                ",".join(HB.KUNLAR[i] for i in r.get("kunlar", []))
            bl = ", ".join(HB.BLOKLAR[b][1 if uz else 0] for b in r.get("bloklar", []) if b in HB.BLOKLAR)
            hint = "{} · {} · {}".format(bl, dni, r.get("format", ""))
            on = bool(r.get("yoqilgan", True))
            rows.append({"key": SVOY + r["id"], "label": r.get("nom") or r["id"],
                         "hint": hint + (" · " + ("guruhda yaratilgan" if uz else "заведён в группе")),
                         "value": r["vaqt"], "default": r["vaqt"], "overridden": False,
                         "group": "schedule", "type": "time", "editable": True, "num": None,
                         "time": r["vaqt"], "svoy": True,
                         "on": on, "on_key": SVOY_VKL + r["id"],
                         "on_by": r.get("by", ""), "on_at": r.get("at", "")})
        except (KeyError, TypeError, IndexError):
            continue
    return rows
