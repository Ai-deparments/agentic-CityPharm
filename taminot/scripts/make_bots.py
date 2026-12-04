"""Создать по телеграм-боту на каждого агента отдела.

Программного способа завести бота у Telegram нет: только разговор с
@BotFather. Поэтому скрипт разговаривает с ним от личного аккаунта,
как это сделал бы человек, и забирает выданные токены.

Запускается повторно безопасно: уже созданные боты пропускаются, их
токены лежат в .telegram-state/bots.json. Токены в вывод не печатаются.

  python scripts/make_bots.py            создать недостающих
  python scripts/make_bots.py --faces    разослать аватарки и описания
"""
from __future__ import annotations

import asyncio
import json
import random
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from src.taminot.agents import BOSHLIQ, ROSTER  # noqa: E402
from src.taminot.agents import session_lock  # noqa: E402

# Личный аккаунт Telegram человека, который заводит ботов (Telethon).
# Значения — только из окружения на машине этого человека, не из репозитория:
# TG_SESSION — путь к файлу сессии, TG_API_ID / TG_API_HASH — его приложение my.telegram.org.
SESSION = os.environ.get("TG_SESSION", "")
API_ID = int(os.environ.get("TG_API_ID") or 0)
API_HASH = os.environ.get("TG_API_HASH", "")
BF = "BotFather"

STATE = os.path.join(ROOT, ".telegram-state", "bots.json")
AVATARS = os.path.join(ROOT, "assets", "avatars")

TOKEN_RE = re.compile(r"\b(\d{8,12}:[A-Za-z0-9_-]{30,})\b")
# BotFather режет создание ботов подряд и сам называет, сколько ждать.
# Это не ошибка, а нормальный режим: ловим число и досыпаем.
THROTTLE_RE = re.compile(r"try again in (\d+) seconds", re.I)

# Пауза перед каждой репликой BotFather'у. Человек не отвечает боту
# через 200 мс, и очередь без пауз он режет быстрее.
PAUSE = (6, 10)
BETWEEN_BOTS = 90

# Занятое имя — обычное дело, @taminot_* короткие и разбираются быстро.
# Поэтому у каждого агента очередь вариантов, а не одно имя.
def usernames(key: str):
    return ["citypharm_%s_bot" % key, "cp_taminot_%s_bot" % key,
            "citypharm_%s_uz_bot" % key, "cptaminot_%s_bot" % key]


def agents():
    out = list(ROSTER)
    if BOSHLIQ not in out:
        out.append(BOSHLIQ)
    return out


def load():
    if os.path.exists(STATE):
        with open(STATE, encoding="utf-8") as f:
            return json.load(f)
    return {}


def save(d):
    os.makedirs(os.path.dirname(STATE), exist_ok=True)
    with open(STATE, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=2)
    os.chmod(STATE, 0o600)          # это ключи, не конфиг


def mask(tok: str) -> str:
    return tok.split(":")[0] + ":…" + tok[-4:]


class Talk:
    """Разговор с BotFather: сказать и дождаться следующей его реплики."""

    def __init__(self, cli):
        self.cli = cli
        self.last = None

    async def prime(self):
        msgs = await self.cli.get_messages(BF, limit=1)
        self.last = msgs[0].id if msgs else 0

    async def say(self, text, wait=25.0, tries=6):
        """Сказать и дождаться ответа. Напоролись на лимит — переждать и повторить."""
        for attempt in range(tries):
            r = await self._once(text, wait)
            m = THROTTLE_RE.search(r)
            if not m:
                return r
            pause = int(m.group(1)) + 20
            print("      лимит BotFather, жду %d с (попытка %d из %d)"
                  % (pause, attempt + 1, tries), flush=True)
            await asyncio.sleep(pause)
        return r

    async def _once(self, text, wait):
        await asyncio.sleep(random.uniform(*PAUSE))
        await self.cli.send_message(BF, text)
        deadline = asyncio.get_event_loop().time() + wait
        while asyncio.get_event_loop().time() < deadline:
            await asyncio.sleep(1.5)
            msgs = await self.cli.get_messages(BF, limit=3)
            fresh = [m for m in msgs if m.id > self.last and not m.out]
            if fresh:
                self.last = max(m.id for m in fresh)
                return "\n".join((m.message or "") for m in reversed(fresh))
        return ""


async def create_one(t, agent, state):
    label = "%s %s" % (agent.emoji, agent.name_uz)
    r = await t.say("/newbot")
    if "how are we going to call it" not in r.lower() and "choose a name" not in r.lower():
        return None, "BotFather ответил не тем: %s" % r[:120].replace("\n", " ")

    r = await t.say(label)
    if "username" not in r.lower():
        return None, "имя не принято: %s" % r[:120].replace("\n", " ")

    for uname in usernames(agent.key):
        r = await t.say(uname)
        m = TOKEN_RE.search(r)
        if m:
            return {"username": uname, "name": label, "token": m.group(1)}, None
        low = r.lower()
        if "taken" in low or "already" in low or "invalid" in low or "busy" in low:
            continue
        return None, "непонятный ответ на имя: %s" % r[:140].replace("\n", " ")
    return None, "все варианты имени заняты"


async def set_faces(t, agent, rec):
    """Аватарка, описание и «что умеет» — то, что видно в профиле."""
    png = os.path.join(AVATARS, agent.key + ".png")
    steps = []

    if os.path.exists(png):
        r = await t.say("/setuserpic")
        if "choose a bot" in r.lower() or "select" in r.lower() or "/" in r:
            await asyncio.sleep(random.uniform(*PAUSE))
            await t.cli.send_message(BF, "@" + rec["username"])
            await asyncio.sleep(random.uniform(*PAUSE))
            await t.cli.send_file(BF, png)
            await asyncio.sleep(6)
            msgs = await t.cli.get_messages(BF, limit=2)
            t.last = max(m.id for m in msgs) if msgs else t.last
            ok = any("success" in (m.message or "").lower() for m in msgs)
            steps.append("аватар " + ("ок" if ok else "?"))

    about = "%s — %s. Часть отдела снабжения Taminot." % (agent.name_uz, agent.name_ru)
    r = await t.say("/setabouttext")
    if "choose a bot" in r.lower() or "select" in r.lower():
        await t.say("@" + rec["username"])
        r = await t.say(about[:120])
        steps.append("about " + ("ок" if "success" in r.lower() else "?"))

    desc = "%s\n\n%s\n\nКогда говорю: %s" % (agent.name_ru, agent.role, agent.when)
    r = await t.say("/setdescription")
    if "choose a bot" in r.lower() or "select" in r.lower():
        await t.say("@" + rec["username"])
        r = await t.say(desc[:500])
        steps.append("описание " + ("ок" if "success" in r.lower() else "?"))

    return ", ".join(steps) or "нечего ставить"


async def main():
    from telethon import TelegramClient

    faces = "--faces" in sys.argv
    state = load()

    # Личная сессия одна на всех: занято — не лезем.
    session_lock.acquire('make_bots', wait=20)
    cli = TelegramClient(SESSION, API_ID, API_HASH)
    await cli.connect()
    if not await cli.is_user_authorized():
        print("сессия не авторизована — остановлено"); return
    me = await cli.get_me()
    print("от имени: %s (+%s)\n" % (me.first_name, me.phone))

    t = Talk(cli)
    await t.prime()

    for a in agents():
        if faces:
            rec = state.get(a.key)
            if not rec:
                print("%-12s пропуск: бот ещё не создан" % a.key); continue
            res = await set_faces(t, a, rec)
            print("%-12s @%-26s %s" % (a.key, rec["username"], res))
            await asyncio.sleep(random.uniform(*PAUSE))
            continue

        if a.key in state:
            print("%-12s уже есть: @%s" % (a.key, state[a.key]["username"]))
            continue
        rec, err = await create_one(t, a, state)
        if err:
            print("%-12s НЕ создан — %s" % (a.key, err))
            await asyncio.sleep(BETWEEN_BOTS)
            continue
        state[a.key] = rec
        save(state)
        print("%-12s @%-26s токен %s" % (a.key, rec["username"], mask(rec["token"])))
        await asyncio.sleep(BETWEEN_BOTS)

    await cli.disconnect()
    session_lock.release()
    print("\nвсего ботов в реестре: %d" % len(state))


try:
    asyncio.run(main())
except session_lock.Busy as e:
    print('занято:', e)
    raise SystemExit(1)
finally:
    session_lock.release()
