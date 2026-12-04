"""Заполнить профили ботов отдела: имя, «о себе», описание.

Аватарку боту может поставить только BotFather, а вот текст профиля он
ставит себе сам — setMyName / setMyShortDescription / setMyDescription.
Это одна http-строчка на поле вместо шести реплик BotFather'у, и
работает одинаково для ботов с любого аккаунта.

Описание — то, что человек видит, открыв бота в списке участников
группы. Для демонстрации это важно: девять карточек должны объяснять,
кто есть кто, без единого вопроса.
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import load_env  # noqa: E402

from src.taminot.agents import BOSHLIQ, ROSTER, tg  # noqa: E402


def agents():
    out = list(ROSTER)
    if BOSHLIQ not in out:
        out.append(BOSHLIQ)
    return out


def short_of(a) -> str:
    """«О себе» — одна строка под именем, до 120 символов."""
    return ("{} — {}.".format(a.name_ru, a.role))[:120]


def long_of(a) -> str:
    """Описание — что видно до первого сообщения, до 512 символов."""
    parts = ["{} ({})".format(a.name_ru, a.name_uz), "", a.role, "",
             "Когда говорю: " + a.when]
    if a.blocked:
        parts += ["", "Сейчас молчу: " + a.blocked]
    return "\n".join(parts)[:512]


def main() -> int:
    load_env.load()
    bad = 0
    for a in agents():
        rec = tg.bot_of(a)
        if not rec:
            print("%-12s бота нет — пропуск" % a.key)
            continue
        tok = rec["token"]
        try:
            tg.call("setMyName", _token=tok,
                    name="{} {}".format(a.emoji, a.name_uz))
            tg.call("setMyShortDescription", _token=tok,
                    short_description=short_of(a))
            tg.call("setMyDescription", _token=tok,
                    description=long_of(a))
            print("%-12s @%-26s профиль заполнен" % (a.key, rec["username"]))
        except Exception as e:
            bad += 1
            print("%-12s @%-26s ОШИБКА: %s" % (a.key, rec["username"],
                                               str(e)[:90]))
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
