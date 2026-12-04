"""Замок на telethon-сессию личного аккаунта.

Два клиента, одновременно подключённых с одним auth-ключом, Telegram
встречает ошибкой AUTH_KEY_DUPLICATED и сессию убивает — аккаунт
разлогинивается на этом «устройстве». Чинится только повторным входом
по коду с телефона, то есть руками и не сейчас.

Поэтому любой скрипт, который берёт личную сессию, сначала берёт этот
замок. Занято — скрипт честно говорит, кто держит, и не лезет.
"""
from __future__ import annotations

import errno
import os
import time

LOCK = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__))))), ".telegram-state",
    "session.lock")


class Busy(Exception):
    pass


def acquire(who: str, wait: float = 0.0) -> None:
    """Взять замок. wait — сколько секунд подождать освобождения."""
    os.makedirs(os.path.dirname(LOCK), exist_ok=True)
    deadline = time.time() + wait
    while True:
        try:
            fd = os.open(LOCK, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            os.write(fd, "{} pid={}\n".format(who, os.getpid()).encode())
            os.close(fd)
            return
        except OSError as e:
            if e.errno != errno.EEXIST:
                raise
            holder = _holder()
            if not _alive(holder):
                # Держатель умер, не прибрав за собой — замок протух.
                os.unlink(LOCK)
                continue
            if time.time() >= deadline:
                raise Busy("личную сессию держит {}. Дождись его или "
                           "останови — два клиента на одном ключе "
                           "разлогинивают аккаунт.".format(holder or "кто-то"))
            time.sleep(2)


def release() -> None:
    try:
        os.unlink(LOCK)
    except FileNotFoundError:
        pass


def _holder() -> str:
    try:
        with open(LOCK, encoding="utf-8") as f:
            return f.read().strip()
    except OSError:
        return ""


def _alive(holder: str) -> bool:
    if "pid=" not in holder:
        return True          # непонятно — считаем занятым, так безопаснее
    try:
        pid = int(holder.rsplit("pid=", 1)[1])
    except ValueError:
        return True
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
