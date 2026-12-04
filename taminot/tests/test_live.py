"""Живая лента дашборда (src/taminot/web/live.py).

Две половины. Журнал группы: inbox и say пишут в него то, что ленте
нужно (кто, кому, впущен ли), а лента читает и старые строки без этих
полей. Транскрипт агента: по хвосту видно, выполняет он инструмент,
слушает группу или ждёт. Сеть и настоящие сессии не нужны — всё на
поддельных файлах.

Запуск:  pytest tests/test_live.py -v
"""
from __future__ import annotations

import json
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

from src.taminot.agents import tg                      # noqa: E402
from src.taminot.web import live                       # noqa: E402

CHAT = -1001234


# ── транскрипт ──

def _a(*blocks, ts="2026-10-23T10:00:00.000Z"):
    return {"type": "assistant", "timestamp": ts,
            "message": {"role": "assistant", "content": list(blocks)}}


def _res(tid, ts="2026-10-23T10:00:05.000Z"):
    return {"type": "user", "timestamp": ts,
            "message": {"role": "user", "content": [
                {"type": "tool_result", "tool_use_id": tid, "content": "ok"}]}}


def _bash(tid, command, description=""):
    inp = {"command": command}
    if description:
        inp["description"] = description
    return {"type": "tool_use", "id": tid, "name": "Bash", "input": inp}


def test_tool_bez_rezultata_znachit_vypolnyaet():
    st = live.parse_tail([
        _a({"type": "text", "text": "Сейчас посчитаю."}),
        _a(_bash("t1", "/x/scripts/ask.sh order", "Считаю заказ на сегодня")),
    ])
    assert st["mode"] == "tool" and st["busy"] is True
    assert st["doing"]["kind"] == "bash"
    assert st["doing"]["text"] == "Считаю заказ на сегодня"
    assert st["doing"]["cmd"] == "ask.sh order"
    assert st["last_text"]["text"] == "Сейчас посчитаю."


def test_bez_opisaniya_berem_komandu():
    st = live.parse_tail([_a(_bash("t1", "/x/scripts/ask.sh dead"))])
    assert st["doing"]["text"] == "ask.sh dead"


def test_ask_inbox_eto_slushaet_gruppu():
    st = live.parse_tail([
        _a(_bash("t1", "/x/scripts/ask.sh order")), _res("t1"),
        _a(_bash("t2", "/x/scripts/ask.sh inbox", "Жду сообщений")),
    ])
    assert st["mode"] == "listening" and st["busy"] is False
    assert st["doing"]["kind"] == "inbox"


def test_rezultat_prishel_i_hod_zakonchen():
    rows = [_a(_bash("t1", "ls")), _res("t1")]
    assert live.parse_tail(rows)["mode"] == "thinking"
    rows.append(_a({"type": "text", "text": "Готово."}, ts="2026-10-23T10:00:09.000Z"))
    st = live.parse_tail(rows)
    assert st["mode"] == "idle" and st["busy"] is False and st["doing"] is None
    assert st["last_tool"]["cmd"] == "ls"
    assert st["last_at"] > 0


def test_say_i_sendmessage_po_chelovecheski():
    st = live.parse_tail([_a(
        {"type": "tool_use", "id": "a", "name": "SendMessage",
         "input": {"to": "taminot-tahlilchi", "summary": "вопрос про остатки", "message": "..."}},
        _bash("b", "/x/scripts/say.py boshliq \"длинный текст с ценами\""),
    )])
    assert st["doing"]["kind"] == "say"
    assert "ценами" not in json.dumps(st["doing"], ensure_ascii=False)
    send = live.describe("SendMessage", {"to": "taminot-tahlilchi", "summary": "вопрос"})
    assert send == {"kind": "send", "text": "вопрос", "cmd": "tahlilchi"}


def test_soobshchenie_kollegi_v_ocheredi():
    st = live.parse_tail([{
        "type": "attachment", "timestamp": "2026-10-23T10:01:00.000Z",
        "attachment": {"type": "queued_command", "prompt": "...",
                       "origin": {"name": "taminot-boshliq", "body": "Посчитай заказ"}}}])
    assert st["last_in"] == {"from": "boshliq", "text": "Посчитай заказ",
                             "at": st["last_in"]["at"]}


def test_hvost_s_oborvannoy_strokoy(tmp_path):
    p = tmp_path / "s.jsonl"
    stroki = [json.dumps(_a({"type": "text", "text": "x" * 50})) for _ in range(30)]
    stroki.append(json.dumps(_a(_bash("t9", "/x/scripts/ask.sh inbox"))))
    p.write_text("\n".join(stroki) + "\n")
    rows = live.read_tail(str(p), limit=600)        # первая строка режется посередине
    assert rows and all(isinstance(r, dict) for r in rows)
    assert live.agent_status(str(p))["mode"] == "listening"


def test_transkript_po_sessionid_ili_samyi_svezhiy(tmp_path):
    projects = tmp_path / "projects"
    cwd = "/Users/x/taminot-agent/agents/boshliq"
    d = projects / "-Users-x-taminot-agent-agents-boshliq"
    d.mkdir(parents=True)
    (d / "old.jsonl").write_text("{}\n")
    (d / "sid.jsonl").write_text("{}\n")
    os.utime(d / "old.jsonl", (1, 1))
    row = {"sessionId": "sid", "cwd": cwd}
    assert live.transcript_for("boshliq", row, "/Users/x/taminot-agent", str(projects)).endswith("sid.jsonl")
    # сессии нет — самый свежий в папке агента
    assert live.transcript_for("boshliq", None, "/Users/x/taminot-agent", str(projects)).endswith("sid.jsonl")
    assert live.transcript_for("narxchi", None, "/Users/x/taminot-agent", str(projects)) is None


# ── журнал группы ──

@pytest.fixture
def zhurnal(tmp_path, monkeypatch):
    p = tmp_path / "chat-otdel.jsonl"
    monkeypatch.setattr(tg, "CHAT_LOG", str(p))
    monkeypatch.setattr(tg, "_cache", {}, raising=False)       # своих ботов нет
    return p


def test_inbox_pishet_dlya_lenty(zhurnal, tmp_path, monkeypatch):
    """Впущенный, посторонний и голосовое постороннего — все в журнале,
    с пометкой, кому адресовано и впущен ли. Бот — нет."""
    import inbox

    ups = [
        {"update_id": 1, "message": {"message_id": 11, "date": 0, "chat": {"id": CHAT},
                                     "from": {"id": 1, "first_name": "Rustam"},
                                     "text": "@tahlilchi сколько осталось?"}},
        {"update_id": 2, "message": {"message_id": 12, "date": 0, "chat": {"id": CHAT},
                                     "from": {"id": 2, "first_name": "Чужой"}, "text": "привет"}},
        {"update_id": 3, "message": {"message_id": 13, "date": 0, "chat": {"id": CHAT},
                                     "from": {"id": 2, "first_name": "Чужой"},
                                     "voice": {"file_id": "f", "duration": 3}}},
        {"update_id": 4, "message": {"message_id": 14, "date": 0, "chat": {"id": CHAT},
                                     "from": {"id": 9, "is_bot": True}, "text": "я бот"}},
    ]

    def fake_call(method, _token=None, **kw):
        assert method == "getUpdates", "inbox полез в Telegram за чем-то кроме getUpdates: " + method
        return ups

    monkeypatch.setattr(inbox, "_cfg", lambda c: {"chat_id": CHAT, "allow": [1], "raw": {}})
    monkeypatch.setattr(inbox, "OFFSET_FILE", str(tmp_path / "offset"))
    monkeypatch.setattr(inbox.access, "remember", lambda u: None)
    monkeypatch.setattr(inbox.access, "kto", lambda uid: str(uid))
    monkeypatch.setattr(tg, "shared_token", lambda: "x")
    monkeypatch.setattr(tg, "call", fake_call)
    monkeypatch.setattr(tg, "nachat_pechatat", lambda *a: None)

    inbox.collect("citypharm", once=True, wait=0)

    feed = live.read_feed(str(zhurnal), CHAT)
    assert [(f["dir"], f["kto"], f["allowed"], f["voice"]) for f in feed] == [
        ("in", "Rustam", True, False),
        ("in", "Чужой", False, False),
        ("in", "Чужой", False, True),
    ]
    assert feed[0]["to"] == ["tahlilchi"] and feed[0]["from_id"] == 1
    assert all(f["hm"].count(":") == 2 for f in feed)            # время с секундами
    assert oct(os.stat(zhurnal).st_mode & 0o777) == "0o600"


def test_say_pishet_ishodyashchee(zhurnal, monkeypatch):
    from src.taminot.agents import BY_KEY
    monkeypatch.setattr(tg, "shared_token", lambda: "x")
    monkeypatch.setattr(tg, "call", lambda method, _token=None, **kw: {"message_id": 77})
    monkeypatch.setattr(tg, "perestat_pechatat", lambda k: None)
    tg.say(CHAT, BY_KEY["tahlilchi"], "Хватит на три дня")
    (f,) = live.read_feed(str(zhurnal), CHAT)
    assert (f["dir"], f["agent"], f["emoji"]) == ("out", "tahlilchi", BY_KEY["tahlilchi"].emoji)
    assert "Хватит на три дня" in f["text"]


def test_staryi_zhurnal_bez_poley_lenty(zhurnal):
    """Строки, записанные до ленты: направление угадывается по автору."""
    zhurnal.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in [
        {"at": "2026-10-23 09:00", "chat": CHAT, "kto": "Rustam", "mid": 1, "text": "привет"},
        {"at": "2026-10-23 09:01", "chat": CHAT, "kto": "boshliq", "mid": 2, "text": "салом"},
        {"at": "2026-10-23 09:02", "chat": CHAT, "kto": "otdel", "mid": 3, "text": "<b>мажлис</b>"},
        {"at": "2026-10-23 09:03", "chat": 555, "kto": "кто-то", "mid": 4, "text": "чужой чат"},
        "битая строка",
    ]) + "\n")
    feed = live.read_feed(str(zhurnal), CHAT)
    assert [(f["dir"], f["kto"], f["hm"]) for f in feed] == [
        ("in", "Rustam", "09:00"), ("out", "boshliq", "09:01"), ("out", "otdel", "09:02")]
    assert feed[1]["allowed"] is True and feed[2]["emoji"] == "📋"
    assert len({f["id"] for f in feed}) == 3


def test_lenta_obrezaet_dlinnoe_i_beret_hvost(zhurnal):
    with open(zhurnal, "w", encoding="utf-8") as fh:
        for i in range(150):
            fh.write(json.dumps({"at": "2026-10-23 09:00", "ts": 1792735200 + i, "chat": CHAT,
                                 "kto": "Rustam", "mid": i, "text": "я" * 3000, "dir": "in"},
                                ensure_ascii=False) + "\n")
    feed = live.read_feed(str(zhurnal), CHAT)
    assert len(feed) == live.FEED_LIMIT
    assert feed[-1]["ts"] > feed[0]["ts"]                         # новые снизу
    assert max(len(f["text"]) for f in feed) == live.TEXT_MAX


def test_collect_live_bez_sessiy(zhurnal, tmp_path, monkeypatch):
    """Агенты не подняты: все «off», лента всё равно отдаётся."""
    from src.taminot.web import state
    monkeypatch.setattr(live, "alive_agents", lambda ttl=0: ({}, ""))
    monkeypatch.setattr(state, "settings", lambda c: {"majlis": {"chat_id": CHAT}})
    root = tmp_path / "root"
    (root / ".telegram-state").mkdir(parents=True)
    (root / ".telegram-state" / "chat-otdel.jsonl").write_text(json.dumps(
        {"at": "2026-10-23 09:00", "chat": CHAT, "kto": "Rustam", "mid": 1, "text": "?"}) + "\n")
    out = live.collect_live(str(root), "citypharm", projects=str(tmp_path / "nope"))
    assert out["agents"] and {a["mode"] for a in out["agents"]} == {"off"}
    assert out["agents"][0]["key"] == "boshliq"
    assert not any(a["busy"] for a in out["agents"])
    assert out["feed"] and out["now"] > 0


def test_posledniy_otvet_iz_gruppy_a_ne_iz_sessii(zhurnal, tmp_path, monkeypatch):
    """24.10: на карточке агента «Последний ответ» показывал служебный
    текст сессии («Прочитал CLAUDE.md… я на смене») с разметкой. Теперь —
    последняя реплика агента в группе; не писал в группу — пусто."""
    from src.taminot.web import state
    zhurnal.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in [
        {"at": "2026-10-24 09:00", "ts": 1792818000, "chat": CHAT, "kto": "boshliq",
         "dir": "out", "mid": 1, "text": "Старое"},
        {"at": "2026-10-24 09:05", "ts": 1792818300, "chat": CHAT, "kto": "Rustam",
         "dir": "in", "mid": 2, "text": "цифрам верить?"},
        {"at": "2026-10-24 09:06", "ts": 1792818360, "chat": CHAT, "kto": "boshliq",
         "dir": "out", "mid": 3, "text": "**Да**, остатки\nсвежие: `ask.sh quality`"},
        {"at": "2026-10-24 09:07", "ts": 1792818420, "chat": 555, "kto": "tahlilchi",
         "dir": "out", "mid": 4, "text": "чужой чат"},
    ]) + "\n")
    said = live.last_said(str(zhurnal), CHAT, ["boshliq", "tahlilchi"])
    assert said == {"boshliq": {"text": "Да, остатки свежие: ask.sh quality", "at": 1792818360.0}}

    monkeypatch.setattr(live, "alive_agents", lambda ttl=0: ({}, ""))
    monkeypatch.setattr(state, "settings", lambda c: {"majlis": {"chat_id": CHAT}})
    monkeypatch.setattr(live, "agent_status", lambda path: live.parse_tail([
        _a({"type": "text", "text": "Прочитал CLAUDE.md, я на смене и жду."})]))
    root = tmp_path / "root"
    (root / ".telegram-state").mkdir(parents=True)
    (root / ".telegram-state" / "chat-otdel.jsonl").write_text(zhurnal.read_text())
    out = live.collect_live(str(root), "citypharm", projects=str(tmp_path / "nope"))
    po = {a["key"]: a for a in out["agents"]}
    assert po["boshliq"]["last_text"]["text"].startswith("Да, остатки")
    assert po["tahlilchi"]["last_text"] is None
