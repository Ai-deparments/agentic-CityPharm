#!/usr/bin/env python3
"""Почта отделов: как агенты разных команд пишут друг другу на одной машине.

    pochta.py send  --ot ombor --komu taminot --tip zakanchivaetsya \
                    --tema "Скоро закончится 3 товара" --telo '{"...": 1}' \
                    [--klyuch ombor-2026-10-20]
    pochta.py take  --komu taminot            забрать новое (и брошенное)
    pochta.py wait  --komu taminot --sek 540  ждать, пока придёт
    pochta.py close --kto taminot ID "что сделано"
    pochta.py list  [--komu taminot] [-n 20]

Почему не переписка сессий Claude и не Telegram. Telegram не показывает
ботам сообщения других ботов, а переписку сессий решено не брать: она
живёт, пока жив получатель, и не оставляет следа. Здесь письмо лежит в
файле, пока его не закроют, и вся история видна.

Доставка «хотя бы раз». `take` помечает письмо взятым; если взявший не
закрыл его за POVTOR секунд (упал посреди работы), письмо отдаётся снова.
Отправитель может передать `--klyuch`: письмо с тем же ключом второй раз
не создаётся — повторный запуск утреннего расчёта не плодит дублей.

Файл общий для всех отделов и не принадлежит ни одному проекту:
~/otdel-pochta/pochta.db (или POCHTA_DB). Только стандартная
библиотека и синтаксис Python 3.9 — склад живёт на 3.9.

Права файла — 600 (POCHTA_MODE). На маке отделы живут под одним
пользователем, и чужим там читать нечего. На сервере у склада и
Taminot разные пользователи: ящик лежит в общей папке с общей группой
(/opt/otdel-pochta, 2770), и там POCHTA_MODE=660 — иначе каждый
connect() отрезал бы второй отдел от ящика.
"""
import argparse
import json
import os
import sqlite3
import sys
import time
from datetime import datetime

POVTOR = 600        # через сколько секунд взятое, но не закрытое, отдаётся снова

SCHEMA = """
CREATE TABLE IF NOT EXISTS pisma (
    id       INTEGER PRIMARY KEY,
    ot       TEXT NOT NULL,
    komu     TEXT NOT NULL,
    tip      TEXT NOT NULL,
    tema     TEXT NOT NULL,
    telo     TEXT NOT NULL DEFAULT '{}',
    klyuch   TEXT UNIQUE,
    sozdano  TEXT NOT NULL,
    vzyato   TEXT,
    raz      INTEGER NOT NULL DEFAULT 0,
    zakryto  TEXT,
    otvet    TEXT
);
CREATE INDEX IF NOT EXISTS pisma_komu ON pisma(komu, zakryto);
"""


def put() -> str:
    return os.environ.get("POCHTA_DB") or os.path.expanduser("~/otdel-pochta/pochta.db")


def prava() -> int:
    """Права файла ящика: POCHTA_MODE восьмеричным числом, по умолчанию 600.
    Мусор в переменной — тоже 600: шире, чем просили, открывать нельзя."""
    try:
        m = int(os.environ.get("POCHTA_MODE") or "600", 8)
    except ValueError:
        return 0o600
    return m if 0 < m <= 0o660 and not m & 0o007 else 0o600


def _seychas() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _prava(p, m) -> None:
    """Права ящика и его -wal/-shm: пишут в них все отделы."""
    for f in (p, p + "-wal", p + "-shm"):
        try:
            os.chmod(f, m)
        except OSError:
            pass                                   # нет такого или файл чужого отдела: права ставит хозяин


def connect(path=None) -> sqlite3.Connection:
    p = path or put()
    os.makedirs(os.path.dirname(os.path.abspath(p)), exist_ok=True)
    m = prava()                                    # в письмах цифры клиента
    if not os.path.exists(p):
        # Файл заводим сами и сразу с нужными правами: -wal и -shm SQLite
        # создаёт с правами файла на этот момент. Завёл бы он сам — вышло
        # бы 644 по umask, и второй отдел не смог бы писать в ящик.
        try:
            os.close(os.open(p, os.O_RDONLY | os.O_CREAT, m))
        except OSError:
            pass
    _prava(p, m)
    conn = sqlite3.connect(p, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")       # отделы пишут одновременно
    conn.executescript(SCHEMA)
    _prava(p, m)
    return conn


def _dict(r) -> dict:
    d = dict(r)
    try:
        d["telo"] = json.loads(d["telo"] or "{}")
    except ValueError:
        pass
    return d


def send(ot, komu, tip, tema, telo=None, klyuch=None, conn=None) -> dict:
    """Положить письмо. Возвращает {"id", "novoe"}; при повторе ключа novoe=False."""
    conn = conn or connect()
    if klyuch:
        r = conn.execute("SELECT id FROM pisma WHERE klyuch=?", (klyuch,)).fetchone()
        if r:
            return {"id": r["id"], "novoe": False}
    with conn:
        cur = conn.execute(
            "INSERT INTO pisma(ot,komu,tip,tema,telo,klyuch,sozdano) VALUES(?,?,?,?,?,?,?)",
            (ot, komu, tip, tema, json.dumps(telo or {}, ensure_ascii=False), klyuch, _seychas()))
    return {"id": cur.lastrowid, "novoe": True}


def take(komu, conn=None, povtor=POVTOR) -> list:
    """Забрать незакрытые письма: новые и те, что взяли и бросили."""
    conn = conn or connect()
    granica = datetime.fromtimestamp(time.time() - povtor).isoformat(timespec="seconds")
    with conn:
        rows = conn.execute(
            "SELECT * FROM pisma WHERE komu=? AND zakryto IS NULL "
            "AND (vzyato IS NULL OR vzyato < ?) ORDER BY id", (komu, granica)).fetchall()
        for r in rows:
            conn.execute("UPDATE pisma SET vzyato=?, raz=raz+1 WHERE id=?", (_seychas(), r["id"]))
    return [_dict(r) for r in rows]


def close(pid, kto, otvet="", conn=None) -> bool:
    """Закрыть письмо. Закрыть может только адресат — чужое не закроешь."""
    conn = conn or connect()
    with conn:
        n = conn.execute("UPDATE pisma SET zakryto=?, otvet=? WHERE id=? AND komu=? AND zakryto IS NULL",
                         (_seychas(), otvet, int(pid), kto)).rowcount
    return n == 1


def spisok(komu=None, n=20, conn=None) -> list:
    conn = conn or connect()
    if komu:
        rows = conn.execute("SELECT * FROM pisma WHERE komu=? OR ot=? ORDER BY id DESC LIMIT ?",
                            (komu, komu, n)).fetchall()
    else:
        rows = conn.execute("SELECT * FROM pisma ORDER BY id DESC LIMIT ?", (n,)).fetchall()
    return [_dict(r) for r in rows]


def wait(komu, sek, conn=None, shag=1.0) -> list:
    """Ждать письмо до sek секунд. Опрос файла раз в секунду — это питон,
    не модель: агент спит внутри одного вызова и токенов не тратит."""
    conn = conn or connect()
    konec = time.time() + max(0, sek)
    while True:
        got = take(komu, conn)
        if got or time.time() >= konec:
            return got
        time.sleep(shag)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Почта отделов")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("send")
    s.add_argument("--ot", required=True)
    s.add_argument("--komu", required=True)
    s.add_argument("--tip", required=True)
    s.add_argument("--tema", required=True)
    s.add_argument("--telo", default="{}", help="JSON")
    s.add_argument("--klyuch")
    t = sub.add_parser("take")
    t.add_argument("--komu", required=True)
    w = sub.add_parser("wait")
    w.add_argument("--komu", required=True)
    w.add_argument("--sek", type=int, default=540)
    c = sub.add_parser("close")
    c.add_argument("--kto", required=True)
    c.add_argument("id", type=int)
    c.add_argument("otvet", nargs="?", default="")
    l = sub.add_parser("list")
    l.add_argument("--komu")
    l.add_argument("-n", type=int, default=20)
    a = ap.parse_args(argv)

    if a.cmd == "send":
        try:
            telo = json.loads(a.telo)
        except ValueError:
            sys.exit("--telo должен быть JSON")
        out = send(a.ot, a.komu, a.tip, a.tema, telo, a.klyuch)
    elif a.cmd == "take":
        out = take(a.komu)
    elif a.cmd == "wait":
        out = wait(a.komu, a.sek)
    elif a.cmd == "close":
        if not close(a.id, a.kto, a.otvet):
            sys.exit("письмо {} не найдено, уже закрыто или адресовано не {}".format(a.id, a.kto))
        out = {"id": a.id, "zakryto": True}
    else:
        out = spisok(a.komu, a.n)
    print(json.dumps(out, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
