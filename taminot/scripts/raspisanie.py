#!/usr/bin/env python
"""Отчёты и мажлис в группу по расписанию из настроек.

Importers: никто. Зовёт launchd раз в минуту (scripts/raspisanie.sh --on);
руками:

    .venv/bin/python scripts/raspisanie.py            что и когда уйдёт (ничего не шлёт)
    .venv/bin/python scripts/raspisanie.py --send     отправить то, чему пора

Время — из настроек вместе с правками дашборда (раздел «Правила»):
report_morning, report_noon, report_evening и majlis.time. Просьба
24.10: «чтобы можно было менять, когда отправлять отчёты… и когда
каждый день делать мажлис». Поэтому время читаем на каждом запуске, а не
вшиваем в launchd: поменяли в дашборде — следующая минута уже по-новому.

Каждый пункт уходит раз в день: отметка в .telegram-state/. Мак спал и
время прошло — догоняем, если опоздали не больше чем на DOGNAT минут:
утренний отчёт после обеда уже только мешает.

Вкл/выкл (просьба 28.10): у каждого пункта флаг в настройках
(nastroyki.vklyuchen — дашборд «Jadval» и ask.sh hisobot off/on).
Выключенный в своё время пишет в лог одну строку «выключен — не шлю»
и до завтра молчит. С --send каждая строка лога — с датой и временем.
"""
from __future__ import annotations

import argparse
import os
import sys
from datetime import datetime, time as dtime, timedelta

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import load_env                                           # noqa: E402
from src.taminot.agents import BOSHLIQ, BY_KEY            # noqa: E402
from src.taminot.agents import tg                         # noqa: E402
from src.taminot.web import nastroyki                     # noqa: E402
from src.taminot.web.state import settings                # noqa: E402

DOGNAT = 90

# ключ настройки, кто пишет, что за отчёт
PUNKTY = (
    ("report_morning", "tahlilchi", "utro"),
    ("report_noon", "kuzatuvchi", "obed"),
    ("report_evening", BOSHLIQ.key, "vecher"),
    ("majlis_time", BOSHLIQ.key, "majlis"),
    # Просьба 26.10: свежая выгрузка из OX каждый день (без неё не видно
    # оплат) и напоминание о сроках оплаты долгов поставщикам.
    ("sync_time", "", "sync"),
    ("napominanie_time", "narxchi", "sroki"),
)


def vremya(cfg: dict, key: str):
    """«08:05» из настроек → time; пусто или криво — None (пункт выключен)."""
    v = nastroyki.bazovoe(cfg, key)
    try:
        h, m = str(v).strip().split(":")
        return dtime(int(h), int(m))
    except (ValueError, AttributeError):
        return None


def pora(now: datetime, t) -> bool:
    start = datetime.combine(now.date(), t)
    return start <= now < start + timedelta(minutes=DOGNAT)


def metka(key: str, day) -> str:
    return os.path.join(ROOT, ".telegram-state",
                        "raspisanie-{}-{}".format(key, day.isoformat()))


def tekst(kind: str, db: str, cfg: dict) -> str:
    if kind == "utro":
        from src.taminot.core.order import terms
        from src.taminot.jobs import analyze
        return analyze.morning_order(db, *terms(cfg)).text
    from src.taminot.jobs import zakazy
    if kind == "obed":
        # О черновиках, ждущих «да», говорит только утренний мажлис (24.11).
        return zakazy.report(db, cfg, drafts="none").text
    return zakazy.itog(db).text


def vygruzka(db: str, cfg: dict) -> str:
    """Выгрузка из OX, как ask.sh sync. У клиента не на OX — не наша."""
    if cfg.get("source") != "ox":
        return "не OX — пропускаю"
    from src.taminot.ingest.ox import sync
    from src.taminot.jobs import posle_sync
    try:
        r = sync(db, days=90, reports=(cfg.get("ox") or {}).get("reports"),
                 services=cfg.get("services") or [])
        posle_sync.run(db)
    except Exception as e:  # noqa: BLE001
        return "сбой: {}".format(str(e)[:200])
    return "выгрузка: {} оплат замечено".format(r.get("oplaty_sobytiy", 0))


def napominanie(db: str, cfg: dict, day):
    from src.taminot.jobs import zakazy
    return zakazy.napominanie(db, cfg, day)


def sroki_otmetit(db: str, ids: list, cfg: dict, day) -> None:
    """Напоминание ушло — отметить сроки; прошедшие и оплаченные закрыть (db/sroki.py)."""
    from src.taminot.db import orders as O
    from src.taminot.db import sroki as SR
    con = O.connect(db)
    try:
        SR.otmetit(con, ids)
        SR.zakryt_oplachennye(con, day, SR.za_dney(cfg))
    finally:
        con.close()


def vykl(key: str, now: datetime, out: list) -> None:
    """Выключенный пункт: одна строка в лог в его время, а не каждую минуту."""
    put = metka(key + "-vykl", now.date())
    if not os.path.exists(put):
        otmetit(put)
        out.append((key, "выключен — не шлю"))


def otmetit(put: str) -> None:
    os.makedirs(os.path.dirname(put), exist_ok=True)
    with open(put, "w") as fh:
        fh.write(datetime.now().strftime("%H:%M"))


def odin(kind: str, agent: str, put: str, db: str, client: str, cfg: dict, chat, now) -> str:
    """Отправить один пункт, которому пора. Возвращает строку для лога."""
    if kind == "majlis":
        # Отметку — до отправки: мажлис из нескольких реплик, и сбой
        # посередине при повторе через минуту дал бы группе второй.
        # Лучше не получить, чем получить дважды (как в majlis.py).
        otmetit(put)
        import majlis
        r = majlis.run(db, client, send=True)
        return "мажлис: {}".format(r.get("sent", 0))
    if kind == "sync":
        # Отметку — до выгрузки: она долгая, и сбой не должен
        # повторяться каждую минуту и дёргать OX. Не вышло — завтра.
        otmetit(put)
        return vygruzka(db, cfg)
    if kind == "sroki":
        r, ids = napominanie(db, cfg, now.date())
        if r.text.strip():
            tg.say(chat, BY_KEY.get(agent, BOSHLIQ), r.text)
        sroki_otmetit(db, ids, cfg, now.date())
        otmetit(put)
        return "отправлен" if r.text.strip() else "нечего сказать"
    txt = tekst(kind, db, cfg)
    if txt.strip():
        tg.say(chat, BY_KEY.get(agent, BOSHLIQ), txt)
    # одно сообщение: не ушло — отметки нет, повторим через минуту
    otmetit(put)
    return "отправлен" if txt.strip() else "нечего сказать"


def run(db: str, client: str, send: bool, now=None) -> list:
    cfg = settings(client)
    now = now or datetime.now()
    chat = (cfg.get("majlis") or {}).get("chat_id")
    out = []
    for key, agent, kind in PUNKTY:
        if kind == "sync" and cfg.get("source") != "ox":
            continue      # Billz выгружается своим таймером (taminot-svezhie / taminot-sync)
        t = vremya(cfg, key)
        on = nastroyki.vklyuchen(cfg, key)
        if t is None:
            if not send:
                out.append((key, "выключен"))
            continue
        if not send:
            out.append((key, "{:%H:%M}".format(t) + ("" if on else " выключен")))
            continue
        put = metka(key, now.date())
        if not pora(now, t) or os.path.exists(put):
            continue
        if not on:
            vykl(key, now, out)
            continue
        if not chat:
            raise SystemExit("Нет majlis.chat_id в config/clients/{}.yaml".format(client))
        try:
            out.append((key, odin(kind, agent, put, db, client, cfg, chat, now)))
        except Exception as exc:  # noqa: BLE001 — один пункт не валит остальные
            # Отметки нет (кроме мажлиса и выгрузки — у них она до отправки):
            # через минуту попробуем снова, пока не выйдет окно DOGNAT.
            out.append((key, "упал: {}".format(str(exc)[:200])))
    out += svoi(db, client, cfg, chat, send, now)
    return out


def svoi(db: str, client: str, cfg: dict, chat, send: bool, now) -> list:
    """Свои отчёты из группы (scripts/hisobotlar.py, ask.sh hisobot yangi):
    свой состав, время и дни недели."""
    import hisobotlar as HB
    out = []
    for r in HB.chitat(client):
        key = "svoy:" + r["id"]
        on = r.get("yoqilgan", True)
        try:
            t = dtime(*map(int, r["vaqt"].split(":")))
        except (ValueError, KeyError, AttributeError):
            continue
        if not send:
            dni = "каждый день" if len(r.get("kunlar", [])) == 7 else ",".join(
                HB.KUNLAR[i] for i in r.get("kunlar", []))
            out.append((key, "{:%H:%M} {}".format(t, dni) + ("" if on else " выключен")))
            continue
        if now.weekday() not in r.get("kunlar", range(7)):
            continue
        put = metka("svoy-" + r["id"], now.date())
        if not pora(now, t) or os.path.exists(put):
            continue
        if not on:
            vykl("svoy-" + r["id"], now, out)
            continue
        if not chat:
            raise SystemExit("Нет majlis.chat_id в config/clients/{}.yaml".format(client))
        # Отметку — до отправки: отчёт из нескольких сообщений и файлов,
        # сбой посередине при повторе через минуту дал бы группе второй.
        otmetit(put)
        try:
            out.append((key, HB.otpravit(r, db, cfg, chat)))
        except Exception as exc:                  # один отчёт не валит остальные
            out.append((key, "упал: {}".format(str(exc)[:200])))
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=os.path.join(ROOT, "data", "taminot.db"))
    ap.add_argument("--client", default=os.environ.get("CLIENT", "citypharm"))
    ap.add_argument("--send", action="store_true",
                    help="отправить то, чему пора (без флага только показывает)")
    a = ap.parse_args()
    load_env.load()
    for k, v in run(a.db, a.client, a.send):
        # в логе службы — с датой: по нему потом ищут, что ушло и что нет
        print(("{:%Y-%m-%d %H:%M} ".format(datetime.now()) if a.send else "")
              + "{:<16} {}".format(k, v), flush=True)
