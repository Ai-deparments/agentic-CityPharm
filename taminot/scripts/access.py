"""Кто может говорить с отделом, и кто это меняет.

Importers: scripts/inbox.py. Больше никто.

Три списка, и путать их нельзя:

  owners  — кто раздаёт доступ. Только из конфига клиента, командой
            не меняется. Иначе первый же впущенный человек впустил бы
            своих, и список перестал бы что-либо значить.
  allow   — кто может спрашивать. Склеивается из конфига (постоянные)
            и файла выдач (те, кого впустили командой).
  seen    — журнал всех, кто писал в группу, включая не впущенных.
            Нужен ради `/allow @username`: Bot API не умеет находить
            человека по юзернейму, метода такого нет вообще. Поэтому
            юзернейм превращается в id только по памяти о том, кто уже
            писал. Для остальных есть ответ на сообщение.

Выдачи лежат не в конфиге клиента, а в `.telegram-state/access.json`.
Конфиг — это договорённость с заказчиком, она правится человеком и
едет в репозиторий. Выдача доступа — рабочий факт, меняется в чате за
секунду и в репозиторий ехать не должна.
"""
from __future__ import annotations

import json
import os
import time
from typing import Dict, List, Optional, Tuple

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STATE = os.path.join(ROOT, ".telegram-state")
# Не `access.json`: это имя уже занято плагином telegram, который
# держит здесь свой dmPolicy и свой список. Общий файл двух хозяев —
# это чужие ключи, затёртые при первой же записи.
GRANTS = os.path.join(STATE, "access-otdel.json")
SEEN = os.path.join(STATE, "seen-otdel.json")


def _load(path: str) -> Dict:
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return {}


def _save(path: str, data: Dict) -> None:
    os.makedirs(STATE, exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=2, sort_keys=True)
    os.replace(tmp, path)          # чтобы не остаться с обрезанным файлом


# ───────────────────────── журнал виденных ─────────────────────────

def remember(user: Dict) -> None:
    """Запомнить, что человек писал. Зовётся на каждое сообщение."""
    uid = str(user.get("id") or "")
    if not uid:
        return
    d = _load(SEEN)
    d[uid] = {
        "username": (user.get("username") or "").lower(),
        "name": " ".join(x for x in [user.get("first_name"),
                                     user.get("last_name")] if x),
        "at": time.strftime("%Y-%m-%d %H:%M"),
    }
    _save(SEEN, d)


def by_username(name: str) -> Optional[int]:
    """Юзернейм -> id, если этот человек уже писал в группу."""
    name = name.lstrip("@").lower()
    for uid, rec in _load(SEEN).items():
        if (rec.get("username") or "") == name:
            return int(uid)
    return None


def kto(uid: int) -> str:
    """Как назвать человека в ответе. Нет в журнале — по номеру."""
    rec = _load(SEEN).get(str(uid)) or {}
    nick = rec.get("username")
    imya = rec.get("name")
    if imya and nick:
        return "{} (@{})".format(imya, nick)
    return imya or (("@" + nick) if nick else "id {}".format(uid))


# ───────────────────────── списки доступа ─────────────────────────

def owners(cfg: Dict) -> List[int]:
    """Хозяева. Пусто в конфиге — значит хозяева те, кто в allow:
    иначе после добавления `owners:` старый конфиг остался бы вообще
    без хозяина и командовать было бы некому."""
    o = [int(x) for x in ((cfg.get("listen") or {}).get("owners") or [])]
    return o or [int(x) for x in ((cfg.get("listen") or {}).get("allow") or [])]


def allowed(cfg: Dict) -> List[int]:
    iz_cfg = [int(x) for x in ((cfg.get("listen") or {}).get("allow") or [])]
    vydany = [int(x) for x in _load(GRANTS).get("allow", {})]
    return sorted(set(iz_cfg) | set(vydany))


def grant(uid: int, kem: int) -> bool:
    """Впустить. False — уже был."""
    d = _load(GRANTS)
    d.setdefault("allow", {})
    if str(uid) in d["allow"]:
        return False
    d["allow"][str(uid)] = {"by": kem, "at": time.strftime("%Y-%m-%d %H:%M")}
    _save(GRANTS, d)
    return True


def revoke(uid: int, cfg: Dict) -> Tuple[bool, str]:
    """Выгнать. Постоянных из конфига командой не трогаем: доступ,
    записанный в договорённость с заказчиком, снимается правкой
    договорённости, а не сообщением в чат."""
    if uid in [int(x) for x in ((cfg.get("listen") or {}).get("allow") or [])]:
        return False, "он записан в конфиге клиента — убирать оттуда руками"
    d = _load(GRANTS)
    if str(uid) not in (d.get("allow") or {}):
        return False, "его и так нет в списке"
    del d["allow"][str(uid)]
    _save(GRANTS, d)
    return True, ""
