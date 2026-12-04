"""Завести созданных ботов в группу отдела.

Бот не может вступить сам — его добавляет человек. Делаем это личным
аккаунтом, тем же, на котором боты заведены.

Запускается повторно: кто уже в группе, того пропускаем. Поэтому можно
звать после каждой порции созданных ботов.
"""
from __future__ import annotations

import asyncio
import json
import os
import random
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
STATE = os.path.join(ROOT, ".telegram-state", "bots.json")
PAUSE = (5, 9)


def chat_id() -> int:
    """Id группы из конфига клиента.

    Скрипт запускается питоном MCP-окружения — PyYAML там нет, и тянуть
    его туда ради одной строки незачем. Поэтому yaml по возможности, а
    иначе построчно.
    """
    path = os.path.join(ROOT, "config", "clients", "citypharm.yaml")
    try:
        import yaml
        with open(path, encoding="utf-8") as f:
            return int(yaml.safe_load(f)["majlis"]["chat_id"])
    except ImportError:
        import re
        with open(path, encoding="utf-8") as f:
            m = re.search(r"^\s*chat_id:\s*(-?\d+)", f.read(), re.M)
        if not m:
            raise RuntimeError("в %s нет majlis.chat_id" % path)
        return int(m.group(1))


def agents():
    out = list(ROSTER)
    if BOSHLIQ not in out:
        out.append(BOSHLIQ)
    return out


async def main():
    from telethon import TelegramClient
    from telethon.tl.functions.channels import InviteToChannelRequest

    if not os.path.exists(STATE):
        print("реестра ботов нет — сначала scripts/make_bots.py"); return
    with open(STATE, encoding="utf-8") as f:
        bots = json.load(f)

    # Личная сессия одна на всех: занято — не лезем.
    session_lock.acquire('bots_to_group', wait=20)
    cli = TelegramClient(SESSION, API_ID, API_HASH)
    await cli.connect()
    if not await cli.is_user_authorized():
        print("сессия не авторизована"); return

    group = await cli.get_entity(chat_id())
    print("группа: %s\n" % getattr(group, "title", chat_id()))

    inside = set()
    async for u in cli.iter_participants(group):
        if u.username:
            inside.add(u.username.lower())

    added = 0
    for a in agents():
        rec = bots.get(a.key)
        if not rec:
            print("%-12s бота ещё нет" % a.key); continue
        uname = rec["username"]
        if uname.lower() in inside:
            print("%-12s @%-26s уже в группе" % (a.key, uname)); continue
        try:
            await cli(InviteToChannelRequest(group, [uname]))
            print("%-12s @%-26s добавлен" % (a.key, uname))
            added += 1
        except Exception as e:
            print("%-12s @%-26s НЕ добавлен: %s: %s"
                  % (a.key, uname, type(e).__name__, str(e)[:90]))
        await asyncio.sleep(random.uniform(*PAUSE))

    await cli.disconnect()
    session_lock.release()
    print("\nдобавлено: %d" % added)


try:
    asyncio.run(main())
except session_lock.Busy as e:
    print('занято:', e)
    raise SystemExit(1)
finally:
    session_lock.release()
