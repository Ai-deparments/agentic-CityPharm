#!/usr/bin/env python3
"""Доверие папкам агентов отдела. Запускает человек — это настройка
безопасности Claude Code, агенту и сессии-помощнику её не трогать.

Importers: никто, точка входа.

    python3 scripts/doverie.py           поставить
    python3 scripts/doverie.py --check   только посмотреть

Каждый агент живёт в своей папке agents/<ключ>/ (scripts/make_personas.py).
В папке, которой Claude Code ещё не доверяет, `claude --bg` не стартует
вовсе: сразу выходит с «Workspace not trusted» (у склада проверено
25.10). На маке папки уже отмечены; на новой машине — этим скриптом
(перенесён из отдела склада, его scripts/doverie.py).

Ставит ровно один флаг — hasTrustDialogAccepted, и только для папок
agents/<ключ>/ из реестра. Остальное в ~/.claude.json не трогает. Файл
перезаписывают и открытые сессии Claude Code, поэтому после записи
перечитываем: флаг пропал — повторить, когда открытых сессий меньше.
"""
from __future__ import annotations

import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

from src.taminot.agents import BOSHLIQ, ROSTER  # noqa: E402

CFG = os.path.expanduser("~/.claude.json")


def papki() -> list:
    return [os.path.join(ROOT, "agents", a.key) for a in list(ROSTER) + [BOSHLIQ]]


def _prochitat() -> dict:
    with open(CFG, encoding="utf-8") as fh:
        return json.load(fh)


def _doverena(d: dict, p: str) -> bool:
    return bool(((d.get("projects") or {}).get(p) or {}).get("hasTrustDialogAccepted"))


def main(argv) -> int:
    if not os.path.exists(CFG):
        print("нет {} — сначала войди в claude под этим пользователем (просто запусти claude)".format(CFG))
        return 1
    d = _prochitat()
    nado = [p for p in papki() if not _doverena(d, p)]
    for p in papki():
        print("{:<40} {}".format(os.path.relpath(p, ROOT), "доверена" if p not in nado else "НЕ доверена"))
    if "--check" in argv or not nado:
        return 0
    import make_personas
    make_personas.write()               # папок может ещё не быть
    proj = d.setdefault("projects", {})
    for p in nado:
        proj.setdefault(p, {})["hasTrustDialogAccepted"] = True
    tmp = CFG + ".doverie.tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(d, fh, ensure_ascii=False, indent=2)
    os.replace(tmp, CFG)
    time.sleep(2)
    poteryano = [p for p in papki() if not _doverena(_prochitat(), p)]
    if poteryano:
        print("\nфлаг пропал у {} папок — файл перезаписала открытая сессия. Повтори, когда открытых "
              "сессий меньше.".format(len(poteryano)))
        return 1
    print("\nпапки агентов доверены: {}".format(len(nado)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
