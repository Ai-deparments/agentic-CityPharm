"""Читает ключи доступа из .telegram-state и кладёт в окружение процесса.

Importers: scripts/*, src/taminot/agents/tg.py, запуски выгрузки из учёта.
Отдельный модуль, потому что ключи лежат в одном файле с правами 600
рядом с состоянием телеграм-канала, а не в окружении оболочки.
Ничего не печатает: значения — ключи доступа, им в логе не место.

Второй файл — config/mashina.conf: настройки этой машины без ключей
(где общий ящик отделов, где база склада, порты дашборда), строки
КЛЮЧ=значение. Его пишет deploy/setup_linux.sh на сервере; на маке
его нет, и всё как раньше. Окружение процесса главнее обоих файлов.
"""
from __future__ import annotations

import os
import pathlib

ROOT = pathlib.Path(__file__).resolve().parent.parent
PATH = ROOT / ".telegram-state" / ("." + "env")
MASHINA = ROOT / "config" / "mashina.conf"


def _iz(path: pathlib.Path) -> int:
    if not path.exists():
        return 0
    n = 0
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k, v = k.strip(), v.strip()
        if k and v:
            os.environ.setdefault(k, v)
            n += 1
    return n


def load() -> int:
    """Возвращает, сколько ключей положено. Сами значения не возвращает."""
    return _iz(PATH) + _iz(MASHINA)


def znachenie(imya: str) -> str:
    """Один ключ — из окружения или из файла ключей, без выкладки в окружение.

    Для дашборда: ему нужен только ключ учёта, а процесс запускает
    claude -p с копией своего окружения. Класть туда ключи ботов
    незачем — пусть их там и не будет.
    """
    if os.environ.get(imya):
        return os.environ[imya].strip()
    if not PATH.exists():
        return ""
    for line in PATH.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        if k.strip() == imya:
            return v.strip()
    return ""


def mashina() -> int:
    """Только настройки машины, без ключей: тем, кому ключи не нужны."""
    return _iz(MASHINA)
