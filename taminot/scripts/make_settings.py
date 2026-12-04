#!/opt/citypharm-taminot/.venv/bin/python
"""Личные настройки каждому агенту: свой код он правит сам.

Importers: никто. Зовётся из start_agents.sh перед подъёмом сессий,
рядом с make_personas.py и по той же причине — источник правды реестр
в коде, а не файл, который кто-то однажды написал руками.

Зачем это есть. 20.10 Документовед уткнулся в то, что бланк заявки
написан по-русски, а заказчику нужен узбекский: текст зашит в
`render/document.py`, а правка `src/**` агенту запрещена. Он сделал
единственное, что мог, — попросил разрешения у человека и встал.
У заказчика человека рядом не будет, и агент встанет насовсем.

Поэтому право править код даётся по зоне из реестра: у каждого агента
в `modules` перечислено, что именно его. Документовед правит бланк и
пропись, Аналитик — свои запросы, и никто не лезет в чужое.

Что НЕ выдаётся никому и почему. Правка `tests/**` закрыта: агент,
которому разрешено менять и код, и тест на него, всегда может
«починить» красный тест, переписав ожидание. Двадцать приёмочных
тестов — единственная внешняя проверка, что расчёт не поехал, и
менять их должен человек.
"""
from __future__ import annotations

import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from src.taminot.agents import BOSHLIQ, ROSTER  # noqa: E402

OBSHIE = os.path.join(ROOT, "agents", "settings.json")


def put_modulya(m: str) -> str:
    """Реальный путь модуля. В реестре они записаны по-разному: у всех
    относительно src/taminot/, а у дежурного — scripts/inbox.py от корня.
    Угадывать нельзя: право, выданное на несуществующий путь, выглядит
    выданным и не работает."""
    for kandidat in (os.path.join("src", "taminot", m), m):
        if os.path.exists(os.path.join(ROOT, kandidat)):
            return kandidat
    return ""


def zona(agent) -> list:
    """Права на свой код: ровно то, что числится за агентом в реестре."""
    prava = []
    for m in getattr(agent, "modules", []) or []:
        rel = put_modulya(m)
        if not rel:
            print("  пропущен несуществующий модуль: " + m)
            continue
        prava.append("Edit(//{}/{})".format(ROOT.lstrip("/"), rel))
    return prava


def obshie() -> dict:
    """Общий файл с подставленными путями этой машины. В нём не пишут
    /Users/<кто-то>: на другом маке такое разрешение выглядит выданным,
    а агенту отказывают — 20.10 так встал главный на мини-маке."""
    with open(OBSHIE, encoding="utf-8") as fh:
        txt = fh.read()
    for k, v in (("{ROOT_SLUG}", ROOT.replace("/", "-")), ("{ROOT}", ROOT),
                 ("{HOME}", os.path.expanduser("~"))):
        txt = txt.replace(k, v)
    return json.loads(txt)


def sdelat(agent) -> str:
    cfg = obshie()

    prava = zona(agent)
    if prava:
        cfg["permissions"]["allow"] = list(cfg["permissions"]["allow"]) + prava
        # Снимаем общий запрет на src/**, иначе он перебьёт разрешение
        # на свои файлы, и агент снова окажется там же, где был.
        cfg["permissions"]["deny"] = [
            d for d in cfg["permissions"]["deny"] if d != "Edit(src/**)"]
        cfg["_зона"] = [
            "Этому агенту разрешено править свой код: " +
            ", ".join(getattr(agent, "modules", [])),
            "Остальной src/** закрыт поимённо ниже.",
        ]
        # Чужое закрываем явно: общий Edit(src/**) снят, и без этого
        # списка агент получил бы весь расчётный слой.
        moi = {put_modulya(m) for m in (getattr(agent, "modules", []) or [])}
        chuzhie = set()
        for a in list(ROSTER) + [BOSHLIQ]:
            for m in getattr(a, "modules", []) or []:
                rel = put_modulya(m)
                if rel and rel not in moi:
                    chuzhie.add(rel)
        cfg["permissions"]["deny"] += [
            "Edit(//{}/{})".format(ROOT.lstrip("/"), rel)
            for rel in sorted(chuzhie)]

    put = os.path.join(ROOT, "agents", agent.key, "settings.json")
    os.makedirs(os.path.dirname(put), exist_ok=True)
    with open(put, "w", encoding="utf-8") as fh:
        json.dump(cfg, fh, ensure_ascii=False, indent=2)
    return put


if __name__ == "__main__":
    for a in list(ROSTER) + [BOSHLIQ]:
        p = sdelat(a)
        mods = ", ".join(getattr(a, "modules", []) or []) or "—"
        print("{:<12} своя зона: {}".format(a.key, mods))
