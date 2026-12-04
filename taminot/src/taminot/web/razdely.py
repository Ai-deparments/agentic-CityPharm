"""Карта доступа дашборда Taminot: какой раздел меню что открывает.

Importers: taminot.web.server, taminot.web.sprosit, tests/test_uchetki.py.

Ключи — id разделов из ui/app/components/Sidebar.tsx (RAZDELY). Тест
test_uchetki сверяет их с меню: новый раздел в меню без строки здесь —
красный тест, а не молча открытый или закрытый раздел. Чего нет в карте,
то учётка с частью разделов не получает (uchetki.vyrezat — белый список).

У раздела:
  state      пути в /api/state, которые нужны его экрану;
  live       /api/live (живая лента группы);
  ask        команды ask.sh, которые «Спросить ИИ» может звать для этого раздела.
"""
from __future__ import annotations

from typing import Dict, List, Tuple

# Нужно оболочке страницы при любом наборе разделов: шапка (свежесть остатков),
# подвал меню (сколько агентов на смене), метка «данные Billz на ЧЧ:ММ».
# Чисел клиента здесь нет.
VSEGDA_STATE = ("meta", "error", "pages_error", "zakaz_error", "team",
                "freshness.stock_date", "freshness.last_sale", "freshness.stale_days",
                "freshness.manba")

RAZDELY: Dict[str, Dict] = {
    "bugun": {"state": ("bugun",), "ask": ("order", "zakaz list", "zakaz late", "zakaz tolov", "zakaz show")},
    # Обзор — сводка: плитки и первая строка заказа/мёртвого стока, без их таблиц
    "obzor": {"state": ("kpi", "order.text", "order.total_rows", "dead.by_cat", "dead.total",
                        "dead.total_rows", "readiness", "sales_daily", "freshness"),
              "ask": ("team",)},
    "jonli": {"live": True, "ask": ("team",)},
    "zakaz": {"state": ("order",), "ask": ("order",)},
    "buyurtmalar": {"state": ("zakazy",), "ask": ("zakaz list", "zakaz late", "zakaz show")},
    "qimmat": {"state": ("qimmat",), "ask": ("prices",)},
    "ref": {"state": ("ref",), "ask": ("prices",)},
    "postavshiki": {"state": ("postavshiki", "dolgi.kind"), "ask": ("suppliers",)},
    "dolgi": {"state": ("dolgi", "suppliers"), "ask": ("debts",)},
    "tolov": {"state": ("tolov",), "ask": ("zakaz tolov", "debts")},
    # Отчёты: вкладки «деньги» (ABC), «мёртвый сток», «доверие к данным»
    "hisobot": {"state": ("abc", "dead", "quality", "readiness"), "ask": ("abc", "dead", "quality")},
    "plan": {"state": ("plan", "zakazy.drafts", "dolgi.kind", "dolgi.empty", "dolgi.billz_total"), "ask": ()},
    "tovary": {"state": ("tovary",), "ask": ()},
    "foyda": {"state": ("foyda",), "ask": ("zakaz foyda",)},
    "filialy": {"state": ("filialy",), "ask": ()},
    "qoidalar": {"state": ("qoidalar", "yetkazish"), "ask": ()},
    "otdel": {"state": ("team", "suppliers"), "ask": ("team",)},
}

VSE: Tuple[str, ...] = tuple(RAZDELY)

# ── роли-шаблоны (28.10) ──
# Выбрал роль при заведении учётки — галочки ставятся сами, потом их можно
# поправить руками. razdely None — все разделы, и новые тоже. Это единственное
# место с ролями дашборда; свои роли владелец
# заводит на экране «Пользователи», они лежат в auth.json («roli»).
#
# «Может подтверждать» (da) в этом дашборде — право менять: настройки, сроки
# доставки, сроки оплаты (ZAPIS ниже). Без него учётка только смотрит.
# Заказы поставщику подтверждают в Telegram по своему списку людей с пределом
# суммы (scripts/lyudi.py, core/lifecycle.can_approve); с учётками дашборда он
# пока не связан — предела суммы у роли здесь нет.
# Отдельного дашборда аналитики в этой сборке нет — нет и роли «Аналитик»: отчёты,
# товары и прибыль видят Директор и Наблюдатель, а свою роль владелец
# соберёт на экране «Пользователи».
ROLI: Dict[str, Dict] = {
    "vladelec": {"ru": "Владелец", "uz": "Ega", "vladelec": True, "razdely": None, "da": True,
                 "o_ru": "видит всё, заводит учётки и роли, назначает владельцев",
                 "o_uz": "hammasini koʻradi, hisob va rollarni ochadi, egalarni tayinlaydi"},
    "direktor": {"ru": "Директор", "uz": "Direktor", "razdely": None, "da": True,
                 "o_ru": "все разделы и может менять", "o_uz": "barcha boʻlimlar, oʻzgartira oladi"},
    "snabzhenec": {"ru": "Снабженец", "uz": "Taʼminotchi", "da": True,
                   "razdely": ["bugun", "obzor", "jonli", "zakaz", "buyurtmalar", "qimmat", "ref",
                               "postavshiki", "plan", "tovary", "otdel"],
                   "o_ru": "заказы, закупки, поставщики; меняет сроки оплаты поставщиков",
                   "o_uz": "buyurtmalar, xaridlar, yetkazib beruvchilar; toʻlov muddatini oʻzgartiradi"},
    "buhgalter": {"ru": "Бухгалтер", "uz": "Buxgalter", "da": True,
                  "razdely": ["obzor", "dolgi", "tolov", "postavshiki", "foyda"],
                  "o_ru": "долги, оплаты, прибыль по заказам; меняет сроки оплаты",
                  "o_uz": "qarzlar, toʻlovlar, buyurtmalar foydasi; toʻlov muddatini oʻzgartiradi"},
    "nablyudatel": {"ru": "Наблюдатель", "uz": "Kuzatuvchi", "da": False,
                    "razdely": [r for r in VSE if r != "qoidalar"],
                    "o_ru": "смотрит все разделы, кроме настроек; ничего не меняет",
                    "o_uz": "sozlamalardan boshqa hamma boʻlimni koʻradi; hech narsani oʻzgartirmaydi"},
}


def karta(chto: str) -> Dict[str, Tuple[str, ...]]:
    """Раздел → пути одного ответа (state)."""
    return {r: tuple(v.get(chto, ())) for r, v in RAZDELY.items()}


def s(chto: str) -> List[str]:
    """Разделы, у которых есть этот ответ: для 403 на прямой запрос."""
    return [r for r, v in RAZDELY.items() if v.get(chto)]


# Запись со страницы: какой раздел даёт право. Остальное — только смотреть.
ZAPIS: Dict[str, Tuple[str, ...]] = {
    "/api/settings": ("qoidalar",),
    "/api/yetkazish": ("qoidalar",),
    "/api/srok": ("dolgi", "tolov", "postavshiki"),
}


# ── журнал учёток — в audit_log базы Taminot, как сроки доставки ──

def podklyuchit_zhurnal(db_path: str = "") -> bool:
    """Кто кого завёл и что поменял — строкой audit_log (action uchetka_*).
    Базы нет (стенд без выгрузки, CLI на чистой машине) — остаётся файл
    рядом с auth.json: пустую базу ради журнала не заводим."""
    import json
    import os
    from . import auth
    from ..db import orders as O
    db = db_path or os.environ.get("TAMINOT_DB") or os.path.join(auth.ROOT, "data", "taminot.db")
    if not os.path.exists(db):
        return False

    def pisat(z: Dict) -> None:
        con = O.connect(db)
        try:
            con.execute("INSERT INTO audit_log(ts, actor, action, before_json, after_json) VALUES(?,?,?,?,?)",
                        (z["ts"], None, "uchetka_" + z["deystvie"],
                         json.dumps({"komu": z["komu"], "bylo": z["bylo"]}, ensure_ascii=False),
                         json.dumps({"by": z["kem"], "stalo": z["stalo"]}, ensure_ascii=False)))
            con.commit()
        finally:
            con.close()

    def chitat(n: int) -> List[Dict]:
        con = O.connect(db)
        try:
            rows = con.execute("SELECT ts, action, before_json, after_json FROM audit_log "
                               "WHERE action LIKE 'uchetka_%' ORDER BY id DESC LIMIT ?", (n,)).fetchall()
        finally:
            con.close()
        out = []
        for ts, action, b, a in rows:
            b, a = json.loads(b or "{}"), json.loads(a or "{}")
            out.append({"ts": ts, "deystvie": action[len("uchetka_"):], "kem": a.get("by"),
                        "komu": b.get("komu"), "bylo": b.get("bylo"), "stalo": a.get("stalo")})
        return out

    auth.ZHURNAL_PISAT, auth.ZHURNAL_CHITAT = pisat, chitat
    return True
