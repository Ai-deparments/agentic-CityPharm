#!/usr/bin/env python3
"""Лимит подписки Claude закончился — сказать группе, а не молчать.

    scripts/limit.py tekshir     проверить; если лимит — объявить и выйти с кодом 10
    scripts/limit.py holat       только напечатать, что видно, ничего не слать

Зачем. 02–03.11 у аккаунта отдела кончился недельный лимит. Сессии
агентов встали в blocked, группа замолчала, а сторожа поднимали главного
каждые полторы минуты — и каждый подъём тут же упирался в тот же лимит.
Человек писал в группу и не понимал, почему отдел молчит.

Модель здесь не нужна и недоступна: лимит как раз у неё. Поэтому это
код без модели. Он читает журнал сессий Claude Code на диске — туда
Claude пишет ответ сервера «usage_limit_reached» вместе с типом лимита
(seven_day — недельный, five_hour — сессионный) и временем сброса.

Что делает при лимите:
  1. Один раз на окно лимита пишет в группу, какой лимит кончился и
     когда откроется. Окно — время сброса: новое окно — новое объявление.
  2. Если в группу пишут впущенные люди, отвечает им коротко, что отдел
     на паузе — не чаще раза в полчаса. Обновления Telegram при этом не
     забирает: смещение inbox не двигается, и после сброса главный
     получит те же сообщения и ответит по существу.
  3. Выходит с кодом 10 — сторожа по нему не перезапускают агентов.

Чисел из учёта здесь нет, наружу (закон 3) — ничего: только своя группа.
"""
from __future__ import annotations

import argparse
import datetime as dt
import fcntl
import glob
import json
import os
import re
import sys
import time
from typing import Dict, List, Optional

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

STATE = os.path.join(ROOT, ".telegram-state")
OFFSET_FILE = os.path.join(STATE, "inbox-offset")
OTVET_FILE = os.path.join(STATE, "limit-otvet.json")
KOD_LIMIT = 10
OTVET_RAZ_V = 30 * 60          # отвечать людям не чаще раза в полчаса
BEZ_VREMENI = 30 * 60          # лимит без времени сброса считаем на полчаса
HVOST = 512 * 1024             # сколько читать с конца журнала

try:
    from zoneinfo import ZoneInfo
    TZ = ZoneInfo("Asia/Tashkent")
except Exception:              # pragma: no cover — без базы часовых поясов
    TZ = dt.timezone(dt.timedelta(hours=5))

MES_RU = ["января", "февраля", "марта", "апреля", "мая", "июня", "июля",
          "августа", "сентября", "октября", "ноября", "декабря"]
MES_UZ = ["январ", "феврал", "март", "апрел", "май", "июн", "июл",
          "август", "сентябр", "октябр", "ноябр", "декабр"]


# ── что видно в журнале ────────────────────────────────────────────

def _slug(path: str) -> str:
    """Папка проекта у Claude Code: все не буквы и не цифры — дефисы."""
    return re.sub(r"[^A-Za-z0-9]", "-", path)


def _papki(root: str, home: str) -> List[str]:
    return glob.glob(os.path.join(home, ".claude", "projects",
                                  _slug(root) + "-agents-*"))


def _hvost(path: str) -> List[Dict]:
    with open(path, "rb") as f:
        f.seek(0, 2)
        n = f.tell()
        f.seek(max(0, n - HVOST))
        kusok = f.read().decode("utf-8", "replace")
    out = []
    for line in kusok.splitlines():
        try:
            out.append(json.loads(line))
        except ValueError:
            continue           # первая строка хвоста обычно обрезана
    return out


def _vremya(z: Dict) -> float:
    try:
        return dt.datetime.fromisoformat(
            str(z.get("timestamp")).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return 0.0


def posledniy_otvet(root: str = ROOT, home: Optional[str] = None) -> Optional[Dict]:
    """Самый свежий ответ модели по всем агентам отдела.

    Аккаунт у отдела один, поэтому лимит у всех общий: достаточно
    последнего ответа любого агента. Свежий удачный ответ кого угодно
    значит, что лимита уже нет.
    """
    home = home or os.path.expanduser("~")
    luchshiy, t_luchshiy = None, 0.0
    for papka in _papki(root, home):
        fayly = sorted(glob.glob(os.path.join(papka, "*.jsonl")),
                       key=os.path.getmtime, reverse=True)[:2]
        for f in fayly:
            for z in _hvost(f):
                if z.get("type") != "assistant":
                    continue
                t = _vremya(z)
                if t >= t_luchshiy:
                    luchshiy, t_luchshiy = z, t
    return luchshiy


def limit_iz(z: Optional[Dict], now: Optional[float] = None) -> Optional[Dict]:
    """Лимит, если последний ответ — отказ по лимиту и окно ещё не прошло.

    Возвращает {"tip": seven_day|five_hour|…, "sbros": unix-время}.
    """
    if not z:
        return None
    if z.get("apiError") != "usage_limit_reached" and z.get("error") != "rate_limit":
        return None
    now = time.time() if now is None else now
    info = ((z.get("apiErrorParams") or {}).get("rate_limit_info")
            or z.get("quotaLimits") or {})
    tip = str(info.get("rateLimitType") or "")
    try:
        sbros = float(info.get("resetsAt") or 0)
    except (TypeError, ValueError):
        sbros = 0.0
    bez_vremeni = not sbros
    if bez_vremeni:
        sbros = _vremya(z) + BEZ_VREMENI
    if sbros <= now:
        return None
    return {"tip": tip, "sbros": int(sbros), "bez_vremeni": bez_vremeni}


# ── текст ──────────────────────────────────────────────────────────

def _kakoy(tip: str) -> Dict[str, str]:
    if "seven_day" in tip:
        return {"ru": "Недельный лимит", "uz": "ҳафталик лимити"}
    if "five_hour" in tip:
        return {"ru": "Сессионный (5-часовой) лимит", "uz": "сессия (5 соатлик) лимити"}
    return {"ru": "Лимит", "uz": "лимити"}


def _kogda(sbros: int, now: float) -> Dict[str, str]:
    t = dt.datetime.fromtimestamp(sbros, TZ)
    d = dt.datetime.fromtimestamp(now, TZ).date()
    chas = t.strftime("%H:%M")
    if t.date() == d:
        return {"ru": "сегодня в " + chas, "uz": "бугун соат " + chas + " да"}
    if t.date() == d + dt.timedelta(days=1):
        return {"ru": "завтра в " + chas, "uz": "эртага соат " + chas + " да"}
    return {"ru": "{} {} в {}".format(t.day, MES_RU[t.month - 1], chas),
            "uz": "{} {} соат {} да".format(t.day, MES_UZ[t.month - 1], chas)}


def obyavlenie(lim: Dict, now: Optional[float] = None) -> str:
    now = time.time() if now is None else now
    k = _kakoy(lim["tip"])
    if lim.get("bez_vremeni"):
        return ("⏸ {} Claude закончился, отдел на паузе. Когда откроется, "
                "сервер не сказал — как только откроется, отвечу на все сообщения.\n\n"
                "⏸ Claude {} тугади, бўлим танаффусда. Очилиши билан "
                "барча хабарларга жавоб бераман.").format(k["ru"], k["uz"])
    w = _kogda(lim["sbros"], now)
    return ("⏸ {} Claude закончился — отдел ответит {} (по Ташкенту). "
            "Сообщения не потеряются: отвечу на все, как только откроется.\n\n"
            "⏸ Claude {} тугади — бўлим {} жавоб беради (Тошкент вақти). "
            "Хабарлар йўқолмайди: очилиши билан ҳаммасига жавоб бераман."
            ).format(k["ru"], w["ru"], k["uz"], w["uz"])


def korotko(lim: Dict, now: Optional[float] = None) -> str:
    """Ответ человеку, который пишет во время паузы."""
    now = time.time() if now is None else now
    if lim.get("bez_vremeni"):
        return ("⏸ Отдел на паузе (лимит Claude). Отвечу, как только откроется.\n"
                "⏸ Бўлим танаффусда. Очилиши билан жавоб бераман.")
    w = _kogda(lim["sbros"], now)
    return ("⏸ Отдел на паузе (лимит Claude), отвечу {}.\n"
            "⏸ Бўлим танаффусда, {} жавоб бераман.").format(w["ru"], w["uz"])


# ── отправка ───────────────────────────────────────────────────────

def _metka(sbros: int) -> str:
    return os.path.join(STATE, "limit-elan-{}".format(sbros))


def _zanyat(path: str) -> bool:
    """Занять метку. Два сторожа зовут проверку одновременно — объявить
    должен один, поэтому создание файла атомарное (O_EXCL)."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    try:
        os.close(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
        return True
    except FileExistsError:
        return False


def _cfg(client: str) -> Dict:
    import access
    from src.taminot.web.state import settings
    m = (settings(client) or {}).get("majlis") or {}
    return {"chat_id": int(m.get("chat_id") or 0),
            "allow": set(access.allowed(m))}


def _offset() -> int:
    try:
        return int(open(OFFSET_FILE).read().strip())
    except (OSError, ValueError):
        return 0


def _json(path: str) -> Dict:
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def novye_lyudi(tg, token: str, cfg: Dict, uzhe: int) -> List[Dict]:
    """Новые сообщения впущенных людей — подсмотреть, не забирая.

    getUpdates со своим сохранённым смещением ничего не подтверждает:
    Telegram помечает обновления прочитанными, только когда смещение
    больше их номера. Смещение inbox мы не трогаем, значит после сброса
    главный получит всё это сам.
    """
    upd = tg.call("getUpdates", _token=token, offset=_offset(), timeout=0,
                  allowed_updates=json.dumps(["message"])) or []
    out = []
    for u in upd:
        if int(u.get("update_id") or 0) <= uzhe:
            continue
        m = u.get("message") or {}
        kto = m.get("from") or {}
        if kto.get("is_bot") or int((m.get("chat") or {}).get("id") or 0) != cfg["chat_id"]:
            continue
        if int(kto.get("id") or 0) not in cfg["allow"]:
            continue
        out.append({"update_id": int(u["update_id"]),
                    "message_id": m.get("message_id")})
    return out


def tekshir(client: str, tg=None, now: Optional[float] = None,
            home: Optional[str] = None, cfg: Optional[Dict] = None) -> int:
    now = time.time() if now is None else now
    lim = limit_iz(posledniy_otvet(ROOT, home), now)
    if not lim:
        return 0
    if tg is None:
        import load_env
        load_env.load()
        from src.taminot.agents import tg as _tg
        tg = _tg
    try:
        token = tg.shared_token()
        cfg = cfg or _cfg(client)
    except Exception as e:
        print("лимит есть, но написать в группу нечем: {}".format(e), file=sys.stderr)
        return KOD_LIMIT
    if not cfg["chat_id"]:
        return KOD_LIMIT

    metka = _metka(lim["sbros"])
    if _zanyat(metka):
        try:
            tg.send(cfg["chat_id"], obyavlenie(lim, now), _token=token)
            print("объявил в группе: {}".format(lim))
        except Exception as e:
            os.remove(metka)       # не вышло — пусть следующий круг повторит
            print("объявление не ушло: {}".format(e), file=sys.stderr)
        return KOD_LIMIT

    # Объявление уже висит. Ответить тем, кто пишет поверх него. Ближе
    # минуты к сбросу не смотрим: главный вот-вот сам встанет на inbox,
    # и два getUpdates на одном боте дерутся (409).
    if lim["sbros"] - now < 60:
        return KOD_LIMIT
    st = _json(OTVET_FILE)
    try:
        novye = novye_lyudi(tg, token, cfg, int(st.get("update_id") or 0))
    except Exception as e:
        print("не смог посмотреть группу: {}".format(e), file=sys.stderr)
        return KOD_LIMIT
    if not novye:
        return KOD_LIMIT
    st["update_id"] = max(n["update_id"] for n in novye)
    if now - float(st.get("at") or 0) >= OTVET_RAZ_V:
        try:
            tg.send(cfg["chat_id"], korotko(lim, now), _token=token,
                    reply_to=novye[-1]["message_id"])
            st["at"] = now
        except Exception as e:
            print("ответ не ушёл: {}".format(e), file=sys.stderr)
    with open(OTVET_FILE, "w", encoding="utf-8") as f:
        json.dump(st, f)
    return KOD_LIMIT


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("deystvie", choices=["tekshir", "holat"])
    p.add_argument("--client", default="citypharm")
    a = p.parse_args(argv)
    if a.deystvie == "holat":
        lim = limit_iz(posledniy_otvet())
        if not lim:
            print("лимита нет")
            return 0
        print(json.dumps(lim, ensure_ascii=False))
        print(obyavlenie(lim))
        return KOD_LIMIT
    # Оба сторожа зовут проверку по своим часам. Замок — чтобы ответ
    # человеку не ушёл дважды из-за гонки двух кругов.
    os.makedirs(STATE, exist_ok=True)
    with open(os.path.join(STATE, "limit.lock"), "w") as zamok:
        fcntl.flock(zamok, fcntl.LOCK_EX)
        return tekshir(a.client)


if __name__ == "__main__":
    sys.exit(main())
