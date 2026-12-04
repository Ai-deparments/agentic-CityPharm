"""Сбор всего состояния агента в один словарь для дашборда.

Importers: web/server.py (единственный).

Главное правило здесь то же, что в CLAUDE.md: НИ ОДНОГО числа этот
модуль не считает сам. Он вызывает jobs/analyze.py и db/queries.py и
только раскладывает их результат по полкам. Если посчитать нельзя —
в словарь уходит None и причина словами, а не ноль и не заглушка.

Поэтому каждая сумма отдаётся двумя полями:
    raw — число для графика
    fmt — строка, как её напечатал money.fmt_auto для человека
Браузер не форматирует деньги сам: иначе на странице появится число,
которого не было в расчёте.
"""
from __future__ import annotations

import json
import os
import re
import sqlite3
import subprocess
import sys
import threading
from collections import defaultdict
from datetime import date, datetime
from typing import Dict, Optional

from ..core.money import ZERO, fmt_auto, money, round_to, uz_units
from ..core.order import terms
from ..db import queries as q
from ..jobs import analyze

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__)))))

# Модули расчётного ядра и то, что каждый отвечает на дашборде.
CORE_MODULES = [
    ("core/demand.py", "Дневной спрос", "среднее 30 дн., скачок 14 дн., сезон"),
    ("core/coverage.py", "На сколько хватит", "дни до нуля и риск дефицита"),
    ("core/order.py", "Сколько заказать", "объём с округлением вверх"),
    ("core/urgent.py", "Срочная часть", "упущенная прибыль против переплаты"),
    ("core/abc.py", "ABC и 80/20", "кто приносит прибыль"),
    ("core/overpay.py", "Переплата", "закупки дороже минимума в окне"),
    ("core/money.py", "Деньги", "Decimal, округление как в бухгалтерии"),
    ("render/verify.py", "Проверка чисел", "число не из расчёта — уходит шаблон"),
    ("core/leadtime.py", "Реальный срок поставки", "по последним 10 заказам"),
    ("core/supplier.py", "Выбор поставщика", "минимальная цена в окне 120 дн."),
    ("core/rating.py", "Рейтинг поставщиков", "40 срок + 40 цена + 20 брак"),
]

# Почему модули выше могут стоять без расчёта. Это факты разведки 16-17.10.2026,
# а не оценка сложности.
BLOCKED_REASONS = {
    "core/leadtime.py": "в учёте дата заказа и дата приёмки совпадают — "
                        "срок вычислить не из чего",
    "core/supplier.py": "цены закупок по поставщикам теперь есть (приходы "
                        "учёта за год), выбирать почти не из кого: основной поставщик один",
    "core/rating.py": "нет ни одного закрытого заказа с датами и браком",
}


# Узбекские тексты страницы. Ключ — русская строка, чтобы русский
# оставался единственным источником, а перевод не расходился молча.
UZ_MODULES = {
    "core/demand.py": ("Kunlik talab", "30 kunlik oʻrtacha, 14 kunlik sakrash, mavsum"),
    "core/coverage.py": ("Qancha yetadi", "nolgacha kunlar va taqchillik xavfi"),
    "core/order.py": ("Qancha buyurtma qilish", "yuqoriga yaxlitlangan hajm"),
    "core/urgent.py": ("Shoshilinch qism", "boy berilgan foyda va ortiqcha toʻlov"),
    "core/abc.py": ("ABC va 80/20", "foydani kim keltiradi"),
    "core/overpay.py": ("Ortiqcha toʻlov", "oynadagi minimumdan qimmat xaridlar"),
    "core/money.py": ("Pul", "Decimal, buxgalteriyadagidek yaxlitlash"),
    "render/verify.py": ("Raqamlarni tekshirish", "hisobdan boʻlmagan raqam — shablon ketadi"),
    "core/leadtime.py": ("Haqiqiy yetkazish muddati", "oxirgi 10 ta buyurtma boʻyicha"),
    "core/supplier.py": ("Yetkazib beruvchini tanlash", "120 kunlik oynadagi eng past narx"),
    "core/rating.py": ("Yetkazib beruvchilar reytingi", "40 muddat + 40 narx + 20 brak"),
}
UZ_BLOCKED = {
    "core/leadtime.py": "Hisob tizimida buyurtma sanasi va qabul sanasi bir xil — "
                        "muddatni hisoblashga asos yoʻq",
    "core/supplier.py": "yetkazib beruvchilar boʻyicha xarid narxlari endi bor "
                        "(hisob tizimi kirimlari), lekin tanlash deyarli yoʻq: asosiy yetkazib beruvchi bitta",
    "core/rating.py": "sanalari va braki bor birorta yopilgan buyurtma yoʻq",
}
UZ_TEAM = {   # key → (role, when, blocked)
    "qorovul": ("Bugun raqamlarga umuman ishonsa boʻladimi", "har kuni 08:30", ""),
    "tahlilchi": ("Pulni kim keltiradi, kim yeb qoʻyadi", "har oyning 1-sanasi va soʻrov boʻyicha", ""),
    "narxchi": ("Qayerda ortiqcha toʻladik va qaysi yetkazib beruvchidan olish kerak",
                "dushanba 08:15 va boshliq soʻrovi boʻyicha",
                ""),
    "kuzatuvchi": ("Buyurtmalarim qayerda va kim kechikyapti", "har kuni 09:00",
                   ""),
    "boshliq": ("Guruhga javob beradi, nima va kimdan buyurtma qilishni hal qiladi, "
                "arizani rasmiylashtiradi, majlisni olib boradi",
                "doim aloqada, majlis har kuni", ""),
}
UZ_KPI = {
    "Товаров в каталоге": "Katalogdagi tovarlar",
    "после склейки дублей по артикулу": "artikul boʻyicha dublikatlar birlashtirilgach",
    "Остаток в деньгах": "Qoldiq pulda",
    "по себестоимости на {}": "{} holatiga tannarx boʻyicha",
    "Выручка 30 дн.": "Tushum 30 kun",
    "как её считает учёт": "hisob tizimi hisoblaganidek",
    "Прибыль 30 дн.": "Foyda 30 kun",
    "net_profit учёта": "hisob tizimi net_profit",
    "Кончаются": "Tugayapti",
    "не дотянут до поставки": "yetkazib berishgacha yetmaydi",
    "Заказать сегодня": "Bugun buyurtma",
    "по верхним 12 позициям": "yuqoridagi 12 ta pozitsiya boʻyicha",
    "Потеряем без заказа": "Buyurtmasiz yoʻqotamiz",
    "упущенная прибыль за дни простоя": "boʻsh turgan kunlardagi boy berilgan foyda",
    "Мёртвый сток": "Oʻlik zaxira",
    "лежит без продаж 60 дн.": "60 kun sotuvsiz yotibdi",
}
MONTHS_UZ = ("yanvar", "fevral", "mart", "aprel", "may", "iyun", "iyul",
             "avgust", "sentabr", "oktabr", "noyabr", "dekabr")


def _uz_fmt(x):
    """Пост-проход для uz: единицы «млн/млрд/сум» → «mln/mlrd/soʻm».

    Не только в {raw, fmt}: готовые фразы разделов (note, text, detail…)
    тоже собираются из fmt_auto, и в узбекском тексте оставалось «734,5 млн».
    Числа не трогаем — только слово после них (закон 9)."""
    if isinstance(x, dict):
        return {k: _uz_fmt(v) for k, v in x.items()}
    if isinstance(x, list):
        return [_uz_fmt(v) for v in x]
    if isinstance(x, str):
        return uz_units(x)
    return x


MONTHS = ("января", "февраля", "марта", "апреля", "мая", "июня", "июля",
          "августа", "сентября", "октября", "ноября", "декабря")


def _date_ru(iso: Optional[str], short: bool = False, lang: str = "ru") -> str:
    """2026-10-19 → «19 октября». Человек читает дату, а не ISO.

    Проверке чисел такие строки не подлежат: verify.py даты игнорирует.
    """
    if not iso:
        return "—"
    try:
        d = date.fromisoformat(str(iso)[:10])
    except ValueError:
        return str(iso)
    months = MONTHS_UZ if lang == "uz" else MONTHS
    if short:
        return "{} {}".format(d.day, months[d.month - 1][:3])
    return "{} {}".format(d.day, months[d.month - 1])


def _m(value, places: int = 0) -> Dict:
    """Сумма для страницы: число для графика, строка для глаза."""
    if value is None:
        return {"raw": None, "fmt": "—"}
    d = money(value)
    return {"raw": float(round_to(d, places)), "fmt": fmt_auto(d)}


def _n(value, places: int = 1) -> Dict:
    """Количество или дни: без денежных единиц."""
    if value is None:
        return {"raw": None, "fmt": "—"}
    d = round_to(money(value), places)
    s = str(int(d)) if d == d.to_integral_value() else str(d)
    return {"raw": float(d), "fmt": s.replace(".", ",")}


# ─────────────────────────── готовность кода ───────────────────────────

_STUB = re.compile(r"raise\s+NotImplementedError")


def _module_state(rel: str) -> str:
    """Реализован модуль или это заглушка. Читаем сам файл, не память."""
    path = os.path.join(ROOT, "src", "taminot", rel)
    if not os.path.exists(path):
        return "missing"
    with open(path, encoding="utf-8") as fh:
        return "stub" if _STUB.search(fh.read()) else "ready"


_TESTS: Dict = {"key": None, "res": None, "thread": None}
_TESTS_LOCK = threading.Lock()


def _code_key() -> tuple:
    """Отпечаток кода: самое свежее время правки .py в src/ и tests/.
    Код не менялся — результат прогона тот же, гонять pytest незачем."""
    last, n = 0.0, 0
    for sub in ("src", "tests"):
        for d, _, files in os.walk(os.path.join(ROOT, sub)):
            for f in files:
                if f.endswith(".py"):
                    try:
                        last = max(last, os.path.getmtime(os.path.join(d, f)))
                        n += 1
                    except OSError:
                        pass
    return (last, n)


def _tests() -> Dict:
    """Результат тестов для страницы — без прогона на каждый запрос.

    До 28.10 pytest запускался на каждый /api/state: 16 из 17 секунд
    ответа (замер на сервере), и так раз в 30 с с каждой открытой
    вкладки. Теперь прогон один на версию кода, в фоне; пока он идёт,
    честно «проверяется», а не прошлое число как сегодняшнее.
    """
    key = _code_key()
    with _TESTS_LOCK:
        if _TESTS["key"] == key and _TESTS["res"] is not None:
            return _TESTS["res"]
        t = _TESTS["thread"]
        if t is None or not t.is_alive():
            def run(k=key):
                res = _tests_run()
                with _TESTS_LOCK:
                    _TESTS["key"], _TESTS["res"] = k, res
            t = threading.Thread(target=run, daemon=True, name="pytest")
            _TESTS["thread"] = t
            t.start()
    return {"ok": False, "pending": True, "passed": 0, "failed": 0, "skipped": 0,
            "failed_names": [], "skip_reasons": [], "error": "тесты ещё идут"}


def _tests_run() -> Dict:
    """Прогон тестов. Источник правды — pytest, не этот текст.

    Если pytest недоступен, честно говорим «не проверено», а не
    показываем прошлый результат как сегодняшний.
    """
    py = os.path.join(ROOT, ".venv", "bin", "python")
    if not os.path.exists(py):
        py = sys.executable
    try:
        p = subprocess.run([py, "-m", "pytest", "-q", "--tb=no", "-rs"],
                           cwd=ROOT, capture_output=True, text=True,
                           timeout=180)
        out = p.stdout + p.stderr
    except Exception as exc:                      # pytest нет или упал
        return {"ok": False, "error": str(exc)[:200]}

    def grab(word: str) -> Optional[int]:
        m = re.search(r"(\d+)\s+" + word, out)
        return int(m.group(1)) if m else None

    failed_names = re.findall(r"^FAILED\s+(\S+)", out, re.MULTILINE)
    skip_reasons = re.findall(r"^SKIPPED\s+\[\d+\]\s+(.+)$", out, re.MULTILINE)
    return {
        "ok": True,
        "passed": grab("passed") or 0,
        "failed": grab("failed") or 0,
        "skipped": grab("skipped") or 0,
        "failed_names": [n.split("::")[-1] for n in failed_names],
        "skip_reasons": sorted(set(
            r.split(":", 2)[-1].strip() for r in skip_reasons)),
    }


def readiness() -> Dict:
    mods = []
    for rel, title, what in CORE_MODULES:
        st = _module_state(rel)
        mods.append({
            "file": rel, "title": title, "what": what, "state": st,
            "blocked": BLOCKED_REASONS.get(rel) if st != "ready" else None,
        })
    ready_n = sum(1 for m in mods if m["state"] == "ready")
    return {"modules": mods, "ready": ready_n, "total": len(mods),
            "tests": _tests()}


# ─────────────────────────── дубли карточек ───────────────────────────

def duplicates(con: sqlite3.Connection) -> Dict:
    """Пересчёт отчёта docs/duplicates-report.md прямо из базы.

    Считается заново, а не берётся из файла: цифры в документе
    зафиксированы на 17.10.2026 и после новой выгрузки устареют.
    """
    def rows(sql, args=()):
        return con.execute(sql, args).fetchall()

    total = rows("SELECT COUNT(*) n FROM items")[0]["n"]
    by_article = rows("SELECT article, COUNT(*) n FROM items "
                      "WHERE article != '' GROUP BY article HAVING n > 1")
    by_name = rows("SELECT name_key, COUNT(*) n FROM items "
                   "GROUP BY name_key HAVING n > 1")
    by_barcode = rows("SELECT barcode, COUNT(*) n FROM items "
                      "WHERE barcode != '' GROUP BY barcode HAVING n > 1")

    # Себестоимость карточки — средневзвешенная по складам, как в
    # queries.stock_by_item: иначе «спрятанные деньги» здесь и остаток в
    # деньгах на главной считались бы по разным ценам.
    stock, cost = defaultdict(lambda: ZERO), {}
    for r in rows("""SELECT item_id, SUM(qty) q,
                            SUM(CASE WHEN qty > 0 AND cost_price > 0 THEN qty * cost_price END) cs,
                            SUM(CASE WHEN qty > 0 AND cost_price > 0 THEN qty END) cq,
                            AVG(NULLIF(cost_price,0)) c
                     FROM stock_snapshots
                     WHERE snapshot_date = (SELECT MAX(snapshot_date)
                                            FROM stock_snapshots)
                     GROUP BY item_id"""):
        stock[r["item_id"]] = money(r["q"])
        cost[r["item_id"]] = (money(r["cs"]) / money(r["cq"]) if r["cq"]
                              else money(r["c"]))

    sold = defaultdict(lambda: ZERO)
    for r in rows("SELECT item_id, SUM(qty) q FROM sales GROUP BY item_id"):
        sold[r["item_id"]] = money(r["q"])

    groups = defaultdict(list)
    for r in rows("SELECT {k} AS k, i.id, i.article, i.name_key, i.name_raw FROM items i"
                  .format(k=q.MERGE_KEY)):
        groups[r["k"]].append(r)

    split, ghost = [], []
    for members in groups.values():
        if len(members) < 2:
            continue
        with_stock = [m for m in members if stock[m["id"]] > ZERO]
        with_sales = [m for m in members if sold[m["id"]] > ZERO]
        if len(with_stock) > 1:
            tot = sum((stock[m["id"]] for m in with_stock), ZERO)
            # На экране учёта видна карточка с самым большим остатком, прочие —
            # нет. Деньги в прочих — каждая по своей цене: раньше всё
            # умножалось на цену первой карточки группы, а у неё цены
            # могло не быть вовсе — и «спрятано» выходило 0.
            ranked = sorted(with_stock, key=lambda m: (-stock[m["id"]], m["id"]))
            seen = stock[ranked[0]["id"]]
            hidden = sum((stock[m["id"]] * (cost.get(m["id"]) or ZERO) for m in ranked[1:]), ZERO)
            split.append({
                "name": members[0]["name_raw"],
                "cards": len(with_stock),
                "seen": _n(seen), "total": _n(tot),
                "money": _m(hidden),
                "_sort": float(round_to(hidden, 0)),
            })
        if with_sales:
            for m in with_stock:
                if sold[m["id"]] == ZERO:
                    val = stock[m["id"]] * (cost.get(m["id"]) or ZERO)
                    ghost.append({"name": m["name_raw"],
                                  "qty": _n(stock[m["id"]]),
                                  "money": _m(val),
                                  "_sort": float(round_to(val, 0))})

    split.sort(key=lambda x: -x["_sort"])
    ghost.sort(key=lambda x: -x["_sort"])
    hidden_total = sum((money(s["_sort"]) for s in split), ZERO)
    false_dead = sum((money(g["_sort"]) for g in ghost), ZERO)

    # Лишние карточки — одно число на весь проект (queries.extra_cards):
    # его же называет мажлис, и расходиться они не должны.
    extra = q.extra_cards(con)["extra"]
    return {
        "items": total,
        "extra_cards": extra,
        "by_article": len(by_article),
        "by_name": len(by_name),
        "by_barcode": len(by_barcode),
        "hidden_money": _m(hidden_total),
        "false_dead_money": _m(false_dead),
        "total_money": _m(hidden_total + false_dead),
        "split": split[:12],
        "ghost": ghost[:12],
    }


# ─────────────────────────── всё вместе ───────────────────────────

def settings(client: str, override: bool = True,
             root: Optional[str] = None) -> Dict:
    """Параметры расчёта. Источник правды — yaml, не этот словарь.

    Публичная: тем же конфигом пользуются scripts/document.py и
    агенты, а не только дашборд.

    Поверх yaml — то, что человек поменял в дашборде (web/nastroyki.py),
    только ключи из белого списка. override=False — чистый yaml: от него
    считаются пределы и «по умолчанию». Кэша нет: каждый вызов читает
    файлы заново, так что правка видна следующему расчёту сразу.
    """
    out = {}
    for name in ("settings.default.yaml",
                 os.path.join("clients", client + ".yaml")):
        path = os.path.join(root or ROOT, "config", name)
        if not os.path.exists(path):
            # Файла клиента нет — это опечатка в имени, а не «клиент без
            # настроек». 24.10 в копии проекта для другого клиента скрипты
            # по умолчанию звали чужого клиента: его файла там не было,
            # конфиг выходил без группы, и главный агент молча выбрасывал
            # каждое сообщение из группы как чужое.
            if name != "settings.default.yaml":
                raise FileNotFoundError(
                    "Нет config/clients/{}.yaml. Клиенты: {}".format(
                        client, ", ".join(sorted(
                            f[:-5] for f in os.listdir(os.path.dirname(path))
                            if f.endswith(".yaml")))))
            continue
        try:
            import yaml
            with open(path, encoding="utf-8") as fh:
                out.update(yaml.safe_load(fh) or {})
        except ImportError:
            raise RuntimeError(
                "Нет PyYAML, читать " + name + " нечем. Настройки клиента "
                "молча подменять значениями по умолчанию нельзя: "
                "pip install PyYAML")
    out.setdefault("client", client)
    if override:
        from . import nastroyki
        nastroyki.primenit(out, nastroyki.znacheniya(client, out, root))
    return out


def team() -> Dict:
    """Кто в отделе и кто из них сейчас на смене.

    Состав берётся из реестра agents/__init__.py — единственного места,
    где он описан. Живость сессий спрашиваем у самого Claude Code
    (`claude agents --json`): придумывать, что агент работает, нельзя
    ровно так же, как придумывать числа.
    """
    from ..agents import BOSHLIQ, ROSTER

    # Тот же `claude agents --json`, что у живой ленты, с её коротким
    # кэшем (web/live.py): вызов занимает полсекунды, а страница и лента
    # спрашивают каждые 3–30 с.
    from .live import alive_agents
    rows, err = alive_agents()
    if err:
        return {"members": _team_members({}), "alive": 0, "error": err}
    alive = {k: {"state": r.get("state") or r.get("status") or "?", "id": r.get("id") or ""}
             for k, r in rows.items()}

    return {"members": _team_members(alive), "alive": len(alive)}


def _team_members(alive: Dict) -> list:
    from ..agents import BOSHLIQ, ROSTER, tg
    # У кого заведён свой бот — показываем его @имя: по нему человек
    # находит агента в группе и понимает, кто именно написал.
    try:
        own = tg.bots(refresh=True)
    except Exception:
        own = {}
    members = []
    for a in list(ROSTER) + [BOSHLIQ]:
        live = alive.get(a.key)
        members.append({
            "key": a.key, "emoji": a.emoji, "name_uz": a.name_uz,
            "name_ru": a.name_ru, "role": a.role, "when": a.when,
            "blocked": a.blocked, "modules": a.modules,
            "session": "taminot-" + a.key,
            "live": bool(live), "state": (live or {}).get("state", ""),
            "can_count": bool(a.run) and not a.blocked,
            "bot": (own.get(a.key) or {}).get("username", ""),
        })
    return members


def collect(db_path: str, client: str = "citypharm", lang: str = "ru",
            budget: Optional[float] = None) -> Dict:
    """Всё состояние агента на языке lang (ru | uz). Числа те же.
    budget — «уложиться в N сум» на экране «Сегодня»."""
    lang = lang if lang in ("ru", "uz") else "ru"
    st = _collect(db_path, client, lang, budget)
    if lang != "uz":
        return st
    for m in st["readiness"].get("modules", []):
        tr = UZ_MODULES.get(m.get("file"))
        if tr:
            m["title"], m["what"] = tr
        if m.get("blocked"):
            m["blocked"] = UZ_BLOCKED.get(m["file"], m["blocked"])
    for m in st["team"].get("members", []):
        tr = UZ_TEAM.get(m["key"])
        if tr:
            m["role"], m["when"] = tr[0], tr[1]
            if m.get("blocked"):
                m["blocked"] = tr[2] or m["blocked"]
    for k in st.get("kpi", []):
        k["label"] = UZ_KPI.get(k["label"], k["label"])
        k["hint"] = UZ_KPI.get(k["hint"], k["hint"])
    if "error" in st and not st["meta"]["db_exists"]:
        st["error"] = ("Mahalliy yuklama yoʻq: {} fayli topilmadi. Hisoblarni "
                       "koʻrsatishga narsa yoʻq, agent raqam oʻylab topmaydi. "
                       "Hisob tizimidan yuklama (UCHET_API_TOKEN) yoki sahifani "
                       "tekshirish uchun demo-baza kerak.").format(db_path)
    return _uz_fmt(st)


def _dead_meta(con) -> Dict[str, Dict]:
    """Категория, последний приход и поставщик по ключу склейки — для «Мёртвого груза»."""
    from ..db import orders as O
    k = q.MERGE_KEY
    out: Dict[str, Dict] = defaultdict(dict)
    for r in con.execute("SELECT {k} AS id, MAX(NULLIF(i.category, '')) AS cat FROM items i "
                         "GROUP BY {k}".format(k=k)):
        out[r["id"]]["cat"] = r["cat"]
    for r in con.execute("SELECT {k} AS id, MAX(p.purchase_date) AS d FROM purchases p "
                         "JOIN items i ON i.id = p.item_id GROUP BY {k}".format(k=k)):
        out[r["id"]]["arrived"] = r["d"]
    for pid, sup in O.last_supplier_by_item(con).items():
        out[pid]["supplier"] = sup
    first = con.execute("SELECT MIN(purchase_date) d FROM purchases").fetchone()["d"]
    return {"items": out, "first_purchase": first}


# Давность прихода мёртвого товара, в днях от даты остатков. Мёртвым
# считается всё, что не продавалось DEAD_DAYS дней, но товар, пришедший
# позже, пролежал меньше этого срока — по нему судить рано, поэтому первые
# две группы отдельно. Старый — в скидку или вернуть поставщику.
DEAD_DAYS = 60
DEAD_AGE = (("d30", 30), ("d60", DEAD_DAYS), ("m6", 180), ("old", None))


def _dead_age(days: Optional[int]) -> str:
    if days is None:
        return "none"
    for key, top in DEAD_AGE:
        if top is None or days <= top:
            return key
    return "old"


def _collect(db_path: str, client: str, lang: str, budget: Optional[float] = None) -> Dict:
    """Всё состояние агента. Без базы — честный пустой ответ с причиной."""
    D = lambda iso, short=False: _date_ru(iso, short, lang)
    cfg = settings(client)
    meta = {
        "client": client,
        "db_path": db_path,
        "db_exists": os.path.exists(db_path),
        "demo": os.path.exists(db_path + ".demo"),
        "dry_run": bool(cfg.get("dry_run", True)),
        "generated_at": datetime.now().strftime("%d.%m.%Y %H:%M"),
        "today": date.today().isoformat(),
        "today_ru": D(date.today().isoformat()),
    }
    # Настройки целиком в ответ не кладём: страница их не читает, а в
    # них id людей, которых слушает группа (majlis.listen), — клиенту
    # это знать незачем. Что нужно странице, уже лежит в meta.
    state = {"meta": meta, "readiness": readiness(), "team": team()}

    if not meta["db_exists"]:
        state["error"] = (
            "Локальной выгрузки нет: файл {} не найден. Расчёты показать "
            "не на чем, а придумывать числа агент не будет. Нужна выгрузка "
            "из учёта (переменная UCHET_API_TOKEN) либо демо-база, "
            "чтобы проверить саму страницу.".format(db_path))
        return state

    lead, safety, cover = terms(cfg)

    order = analyze.morning_order(db_path, lead, safety, cover, limit=12, lang=lang)
    abc = analyze.abc_report(db_path, days=30, top=12, lang=lang, cfg=cfg)
    dead = analyze.dead_stock(db_path, days=DEAD_DAYS, top=12, lang=lang)
    try:
        quality_text = analyze.data_quality(db_path, lang=lang).text
    except Exception as exc:
        quality_text = ("Maʼlumotlar yangiligi tekshirilmadi: {}" if lang == "uz"
                        else "Свежесть данных не проверена: {}").format(exc)

    con = q.connect(db_path)
    try:
        stock = q.stock_by_item(con)
        stats30 = q.item_stats(con, 30)
        svc = q.services(con)
        stock_date = q.latest_stock_date(con)
        snapshots = con.execute(
            "SELECT COUNT(DISTINCT snapshot_date) n FROM stock_snapshots"
        ).fetchone()["n"]
        last_sale = con.execute(
            "SELECT MAX(sale_date) d FROM sales").fetchone()["d"]
        stores_n = len(q.stores(con))
        suppliers = q.suppliers(con)
        rate = q.fx_rate(con)
        dups = duplicates(con)
        dead_meta = _dead_meta(con)
        sales_daily = [
            {"date": D(r["d"], short=True), "iso": r["d"], "revenue": _m(r["v"]),
             "qty": _n(r["q"])}
            for r in con.execute(
                "SELECT sale_date d, SUM(total) v, SUM(qty) q FROM sales "
                "GROUP BY sale_date ORDER BY sale_date")]
    finally:
        con.close()

    stock_money = sum((s["qty"] * s["cost"] for s in stock.values()), ZERO)
    revenue30 = sum((money(s.revenue) for s in stats30), ZERO)
    profit30 = sum((money(s.profit) for s in stats30), ZERO)
    # Прибыль без закупочной цены не посчитана: выручка таких товаров в
    # «Выручке» есть, а в «Прибыли» их нет. Говорим это рядом с цифрой.
    # Считаем так же, как ABC: товары, у которых себестоимости нет ни у
    # одной строки. Раньше сюда шли и услуги, и товары, посчитанные
    # частично, — и подсказка расходилась с отчётом ABC (ревью 24.10).
    no_cost = sum(1 for s in stats30 if s.profit_unknown and s.product_id not in svc)
    # Весь заказ, как в тексте отчёта и на странице «Что закупить»: раньше
    # плитка брала верхние 12 позиций, а «Потеряем» — все.
    order_sum = sum((money(r["cost_total"]) for r in order.rows), ZERO)
    lost_sum = sum((money(r["lost_profit"]) for r in order.rows), ZERO)
    dead_sum = sum((money(r["money"]) for r in dead.rows), ZERO)

    state["freshness"] = {
        "stock_date": D(stock_date),
        "last_sale": D(last_sale),
        "snapshots": snapshots,
        "stale_days": ((date.today() - date.fromisoformat(stock_date)).days
                       if stock_date else None),
        "fx": ({"rate": _n(rate["rate"], 0), "date": D(rate["date"]),
                "stale_days": (date.today()
                               - date.fromisoformat(rate["date"])).days}
               if rate else None),
        "stores": stores_n,
        "suppliers": len(suppliers),
    }

    # Откуда и на какое время эти числа: демо или выгрузка учёта
    # (ingest/svezhest.py). Страница рисует это меткой в шапке.
    from ..ingest import svezhest
    state["freshness"]["manba"] = svezhest.sostoyanie(db_path, lang)

    state["kpi"] = [
        {"id": "catalog", "label": "Товаров в каталоге", "v": _n(len(stock), 0),
         "hint": "после склейки дублей по артикулу"},
        {"id": "stock_money", "label": "Остаток в деньгах", "v": _m(stock_money),
         "hint": (UZ_KPI["по себестоимости на {}"] if lang == "uz"
                  else "по себестоимости на {}").format(D(stock_date))},
        {"id": "revenue30", "label": "Выручка 30 дн.", "v": _m(revenue30),
         "hint": "как её считает учёт"},
        {"id": "profit30", "label": "Прибыль 30 дн.", "v": _m(profit30),
         "hint": ("hisob tizimi net_profit" if lang == "uz" else "net_profit учёта") + (
             "" if not no_cost else
             (" · {} ta tovarda xarid narxi yoʻq — foydasi kirmagan" if lang == "uz"
              else " · у {} тов. нет закупочной цены — их прибыли тут нет").format(no_cost))},
        {"id": "ending", "label": "Кончаются", "v": _n(len(order.rows), 0),
         "hint": "не дотянут до поставки", "alarm": len(order.rows) > 0},
        {"id": "order_today", "label": "Заказать сегодня", "v": _m(order_sum),
         "hint": ("butun buyurtma, {} ta pozitsiya" if lang == "uz"
                  else "весь заказ, {} поз.").format(len(order.rows))},
        {"id": "lost", "label": "Потеряем без заказа", "v": _m(lost_sum),
         "hint": "упущенная прибыль за дни простоя", "alarm": lost_sum > ZERO},
        {"id": "dead", "label": "Мёртвый сток", "v": _m(dead_sum),
         "hint": "лежит без продаж 60 дн."},
    ]

    state["order"] = {
        "text": order.text,
        "lead_days": lead, "safety_days": safety, "cover_after_days": cover,
        "rows": [{
            "name": r["name"],
            "stock": _n(r["stock"]), "daily": _n(r["daily"], 2),
            "basis": r["basis"],
            "days_left": _n(r["days_left"]), "empty_days": _n(r["empty_days"]),
            "order_qty": _n(r["order_qty"], 0),
            "price": _m(r["price"]) if r.get("price_known", True) else _m(None),
            "cost_total": _m(r["cost_total"]),
            # нет цены — потеря не посчитана, а не «0 сум»
            "lost_profit": _m(r["lost_profit"]) if r.get("lost_known", True) else _m(None),
        } for r in order.rows],
        "total_rows": len(order.rows),
    }

    a_rows = abc.rows
    state["abc"] = {
        "text": abc.text,
        "rows": [{"cls": r["class"], "name": r["name"],
                  "profit": _m(r["profit"]), "qty": _n(r["qty"])}
                 for r in a_rows],
        "counts": {c: sum(1 for r in a_rows if r["class"] == c)
                   for c in ("A", "B", "C")},
        "profit_by_class": {c: _m(sum((money(r["profit"]) for r in a_rows
                                       if r["class"] == c), ZERO))
                            for c in ("A", "B", "C")},
    }

    # Мёртвый груз целиком: таблица на странице ищет и листает по всем
    # позициям, а графики — пять групп, посчитанных здесь (закон 9).
    uz = lang == "uz"
    meta_i = dead_meta["items"]
    on = date.fromisoformat(stock_date) if stock_date else date.today()
    d_rows = []
    for r in dead.rows:
        mt = meta_i.get(r["id"], {})
        arr = mt.get("arrived")
        days = (on - date.fromisoformat(arr)).days if arr else None
        d_rows.append({**r, "cat": mt.get("cat") or ("Kategoriyasiz" if uz else "Без категории"),
                       "arrived": arr, "days": days, "age": _dead_age(days),
                       "supplier": mt.get("supplier") or "—"})
    from ..core.abc import dead_groups
    by_cat = dead_groups(d_rows, lambda r: r["cat"], top=5)
    by_age = dead_groups(d_rows, lambda r: r["age"], order=[k for k, _ in DEAD_AGE] + ["none"])
    state["dead"] = {
        "text": dead.text,
        "rows": [{"name": r["name"], "qty": _n(r["qty"]), "money": _m(r["money"]),
                  "cat": r["cat"], "supplier": r["supplier"], "age": r["age"],
                  "arrived": D(r["arrived"]) if r["arrived"] else "—", "days": r["days"]}
                 for r in d_rows],
        "total_rows": len(dead.rows),
        "total": _m(round_to(sum((money(r["money"]) for r in d_rows), ZERO), 0)),
        "by_cat": [{"name": g["key"] if g["key"] is not None else ("Boshqalar" if uz else "Другие"),
                    "rest": g["key"] is None,
                    "money": _m(g["money"]), "n": g["n"], "share": _n(g["share"])} for g in by_cat],
        "by_age": [{"key": g["key"], "money": _m(g["money"]), "n": g["n"], "share": _n(g["share"])}
                   for g in by_age],
        "since": D(dead_meta["first_purchase"]) if dead_meta["first_purchase"] else "—",
        "days": DEAD_DAYS,
    }

    state["quality"] = {"text": quality_text, "duplicates": dups}
    # Одно имя — одна строка, как на странице поставщиков: у OX бывает
    # несколько карточек одного поставщика, и «Обзор» показывал его
    # дважды, каждую со своим долгом (ревью 26.10).
    po_imeni: Dict = {}
    for s in suppliers:
        po_imeni[s["name"]] = po_imeni.get(s["name"], ZERO) + money(s.get("debt_uzs") or 0)
    state["suppliers"] = [{"name": k, "debt": _m(v)} for k, v in list(po_imeni.items())[:30]]
    state["sales_daily"] = sales_daily
    from . import pages
    try:
        state.update(pages.build(db_path, lang, _m, _n, D, order, abc, dead, cfg))
    except Exception as exc:                      # страница важнее одного раздела
        state["pages_error"] = str(exc)[:300]
    # Долг в карточке Billz — ноль у всех: Billz его не ведёт. Кто кому
    # должен на деле — из заказов, после зачёта (pages.py, core/dolg.py).
    post = {r["name"]: r for r in (state.get("postavshiki") or {}).get("rows", [])}
    for srow in state["suppliers"]:
        r = post.get(srow["name"])
        if r:
            srow["we"], srow["they"] = r["unpaid"], r.get("owes_us") or _m(0)
            srow["check"] = r.get("check") or _m(0)          # под вопросом, в we/they не входит
    # Остаток в деньгах честен к учёту, но одна опечатка в цене прихода
    # (себестоимость в 10+ раз выше цены продажи) может дать миллиарды.
    # Цифру не меняем — говорим рядом, сколько в ней от таких карточек.
    bad = [r for r in (state.get("tovary") or {}).get("rows", []) if r.get("suspect")]
    if bad:
        bad_money = sum((money(r["stock_money"]["raw"] or 0) for r in bad), ZERO)
        for k in state["kpi"]:
            if k["id"] == "stock_money":
                k["hint"] += (" · из них {} — {} карт. с ценой-опечаткой в учёте" if lang != "uz"
                              else " · shundan {} — hisob tizimida narxi xato {} ta kartochka").format(
                    uz_units(_m(bad_money)["fmt"]) if lang == "uz" else _m(bad_money)["fmt"], len(bad))
                k["alarm"] = True
    from . import pages_zakaz
    try:
        full = analyze.morning_order(db_path, lead, safety, cover, limit=10 ** 6, lang=lang)
        state.update(pages_zakaz.build(db_path, lang, _m, _n, D, full, cfg, budget))
    except Exception as exc:
        state["zakaz_error"] = str(exc)[:300]
    return state
