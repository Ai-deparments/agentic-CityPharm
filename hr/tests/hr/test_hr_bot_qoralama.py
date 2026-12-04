"""The animated "thinking" draft in a private chat with the HR bot (the owner's words, 2026-12-02: «сделай анимацию,
которую мы для Суннат ака делали»): Progress sends Telegram's sendRichMessageDraft with a <tg-thinking> block, a live
AI Actions icon chosen by the step's emoji and the step's words, escaped; Telegram refusing it → the plain
sendMessageDraft as before; refusing that too → the ⏳; HRAPP_RICH_DRAFT=off → the plain draft. No network: the
gateway's `call` is a fake. Every name here is invented."""

from __future__ import annotations

from contextlib import contextmanager
from typing import Any, Dict, List

import pytest

from hrapp.runtime.telegram import GEAR, Progress, TelegramGateway, TelegramError, thinking_html
from hrapp.setup_text import MESSAGES

BRAIN, LENS, DOC = "5535039193190760468", "5537511986251694100", "5537207975581581325"


class FakeApi:
    def __init__(self, lang: str = "uz") -> None:
        self.lang = lang

    def say(self, key: str, **kw: Any) -> str:
        return MESSAGES[key][self.lang].format(**kw)


class Calls:
    def __init__(self, refuse: tuple = ()) -> None:
        self.calls: List[tuple] = []
        self.refuse = set(refuse)

    def __call__(self, method: str, **params: Any) -> Dict[str, Any]:
        if method in self.refuse:
            raise TelegramError(method, "Bad Request: method not found", 404)
        self.calls.append((method, params))
        return {"message_id": len(self.calls)}


@contextmanager
def no_typing(*_a, **_k):
    yield


def gateway(refuse: tuple = (), lang: str = "uz") -> TelegramGateway:
    gw = object.__new__(TelegramGateway)                    # only the drafts: no engine, no polling
    gw.call = Calls(refuse)
    gw.api = FakeApi(lang)
    gw.progress = {}
    gw.typing = no_typing                                   # no "typing…" thread here
    return gw


@pytest.fixture(autouse=True)
def rich_on(monkeypatch):
    monkeypatch.delenv("HRAPP_RICH_DRAFT", raising=False)


def test_thinking_block_takes_the_icon_of_the_steps_emoji_and_escapes_the_words():
    h = thinking_html("🧠 Hamza · HR bosh boshligʻi (HBB) savolingizni koʻrib chiqyapti…")
    assert h == (f'<tg-thinking><tg-emoji emoji-id="{BRAIN}">🧠</tg-emoji> '
                 "Hamza · HR bosh boshligʻi (HBB) savolingizni koʻrib chiqyapti</tg-thinking>")
    assert f'emoji-id="{LENS}"' in thinking_html("🔎 Hamza: employees list")
    assert f'emoji-id="{DOC}"' in thinking_html("📄 Faylni o'qiyapman…")
    assert f'emoji-id="{GEAR}"' in thinking_html("↪️ Laylo ishga qo'shildi…")      # no icon of its own: the gear
    assert f'emoji-id="{GEAR}"' in thinking_html("Hech qanday belgisiz")
    bad = thinking_html('🔎 <b>Ali</b> & "x": <tg-emoji emoji-id="1">')
    assert "<b>" not in bad and "&lt;b&gt;Ali&lt;/b&gt; &amp;" in bad
    assert bad.count("<tg-emoji") == 1 and bad.endswith("</tg-thinking>")
    assert len(thinking_html("🔎 " + "x" * 2000)) < 500


def test_a_private_chat_gets_the_rich_thinking_draft_and_its_steps():
    gw = gateway(lang="ru")
    p = Progress(gw, "777")
    assert p.start()
    method, params = gw.call.calls[0]
    assert method == "sendRichMessageDraft" and params["chat_id"] == 777
    html = params["rich_message"]["html"]
    assert html.startswith(f'<tg-thinking><tg-emoji emoji-id="{GEAR}">⚙️</tg-emoji> Думаю')    # their language
    p.add("🧠 Hamza · HR bosh boshligʻi (HBB) разбирает ваш вопрос…")
    p.sent_at = 0.0
    p.tick()
    method, params = gw.call.calls[-1]
    assert method == "sendRichMessageDraft" and f'emoji-id="{BRAIN}"' in params["rich_message"]["html"]
    assert "Hamza" in params["rich_message"]["html"]
    assert {c[1]["draft_id"] for c in gw.call.calls} == {p.draft_id}                  # one draft, animated
    p.stop()
    p.sent_at = 0.0
    p.add("🔎 Hamza: x")
    p.tick()
    assert len(gw.call.calls) == 2                                                     # nothing after the end


def test_telegram_refusing_the_rich_draft_falls_back_to_the_plain_one_for_good():
    gw = gateway(refuse=("sendRichMessageDraft",))
    p = Progress(gw, "777")
    assert p.start()
    assert gw.call.calls == [("sendMessageDraft", {"chat_id": 777, "draft_id": p.draft_id, "text": ""})]
    assert p.rich is False
    p.add("🔎 Hamza: employees list")
    p.sent_at = 0.0
    p.tick()
    assert gw.call.calls[-1] == ("sendMessageDraft", {"chat_id": 777, "draft_id": p.draft_id,
                                                      "text": "🔎 Hamza: employees list"})


def test_no_drafts_at_all_means_the_hourglass():
    gw = gateway(refuse=("sendRichMessageDraft", "sendMessageDraft"))
    with gw.working("777", None, private=True, trace="tg-1") as progress:
        assert progress is None
    assert [c[0] for c in gw.call.calls] == ["sendMessage", "deleteMessage"]
    assert gw.call.calls[0][1]["text"] == "⏳"


def test_the_rich_draft_works_through_working_in_a_private_chat():
    gw = gateway()
    with gw.working("777", None, private=True, trace="tg-3") as progress:
        assert progress is not None and gw.progress["tg-3"] is progress
    assert [c[0] for c in gw.call.calls] == ["sendRichMessageDraft"]
    assert "O'ylayapman" in gw.call.calls[0][1]["rich_message"]["html"]
    assert gw.progress == {}


def test_a_group_never_gets_a_draft():
    gw = gateway()
    with gw.working("-100123", 5, private=False, trace="tg-2") as progress:
        assert progress is None
    assert [c[0] for c in gw.call.calls] == ["sendMessage", "deleteMessage"]
    assert gw.call.calls[0][1]["text"] == "⏳"


def test_the_switch_keeps_the_plain_draft(monkeypatch):
    monkeypatch.setenv("HRAPP_RICH_DRAFT", "off")
    gw = gateway()
    p = Progress(gw, "777")
    assert p.start()
    assert [c[0] for c in gw.call.calls] == ["sendMessageDraft"]
    assert gw.call.calls[0][1]["text"] == ""
