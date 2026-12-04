"""Answers come as several short chat messages, not one wall of text (the owner's words, 2026-11-19: «рекрутер должен
писать частями, а не одним сообщением целиком»): runtime/bubbles.py cuts a reply into bubbles; the staff bot
(TelegramGateway.send_bubbles), the candidate bot and the company account (CandidateBot.send) send them in order with
"typing…" between, the buttons under the last; a list stays whole; a short reply stays one message. Every name here is
invented."""

from __future__ import annotations

from typing import Any, Dict, List

import pytest

from hrapp.runtime import bubbles
from hrapp.runtime.telegram import TelegramGateway

LONG = ("Hop, qaradim. Rezervda 12 ta odam bor, shundan 4 tasi Telegramdan.\n\n"
        "Eng kuchlisi K-7: sotuvda 3 yil tajriba, kassani biladi, Chilonzorda yashaydi. Suhbatda 82 ball oldi, "
        "javoblari aniq edi. Hali unga hech kim yozmagan.\n\n"
        "Nomzodlar:\n- K-7 · sotuvchi · 82\n- K-3 · kassir · 74\n- K-9 · omborchi · 61\n\n"
        "Xohlasangiz K-7 ga hozir yozdiraman, rekruter suhbatni oʻzi oʻtkazadi.")


@pytest.fixture
def on(monkeypatch):
    monkeypatch.setenv("HRAPP_BUBBLES", "on")
    monkeypatch.setenv("HRAPP_BUBBLE_PAUSE", "0")


def test_a_long_answer_becomes_short_bubbles_in_order_and_a_list_stays_whole(on):
    parts = bubbles.split(LONG)
    assert 3 <= len(parts) <= bubbles.MAX_PARTS
    assert parts[0].startswith("Hop, qaradim.") and parts[-1].startswith("Xohlasangiz K-7")
    listed = next(p for p in parts if "- K-7" in p)
    assert listed.startswith("Nomzodlar:") and "- K-3" in listed and "- K-9" in listed      # the list, with its intro
    assert all(len(p) <= 400 for p in parts)
    assert " ".join(" ".join(p.split()) for p in parts) == " ".join(LONG.split())          # nothing lost, nothing moved


def test_a_short_answer_stays_one_message(on):
    assert bubbles.split("Hop, 2 ta yangi nomzod bor.") == ["Hop, 2 ta yangi nomzod bor."]
    assert bubbles.split("") == []


def test_a_long_paragraph_is_cut_between_sentences():
    text = " ".join(f"Bu {i}-gap, unda bir oz soʻz bor." for i in range(1, 30))
    parts = bubbles.split(text)
    assert len(parts) > 1 and all(p.endswith(".") for p in parts)


class Calls:
    def __init__(self) -> None:
        self.calls: List[tuple] = []

    def __call__(self, method: str, **params: Any) -> Dict[str, Any]:
        self.calls.append((method, params))
        return {"message_id": len(self.calls)}


def test_the_staff_bot_sends_bubbles_in_order_typing_between_and_buttons_on_the_last(on):
    gw = object.__new__(TelegramGateway)                    # only the sending: no engine, no polling
    calls = Calls()
    gw.call = calls
    gw.sleep = lambda s: None
    keyboard = {"inline_keyboard": [[{"text": "Ha", "callback_data": "x"}]]}
    gw.send_bubbles("42", LONG, buttons=keyboard)
    sent = [p for m, p in calls.calls if m == "sendMessage"]
    assert len(sent) == len(bubbles.split(LONG)) >= 3
    assert sent[0]["text"].startswith("Hop, qaradim.") and "Xohlasangiz" in sent[-1]["text"]
    assert [("reply_markup" in p) for p in sent] == [False] * (len(sent) - 1) + [True]
    methods = [m for m, _ in calls.calls]
    assert methods[0] == "sendMessage" and methods.count("sendChatAction") == len(sent) - 1
    for a, b in zip(methods, methods[1:]):                   # "typing…" before every bubble but the first
        if b == "sendMessage" and a == "sendMessage":
            pytest.fail("two bubbles without a typing pause between them")


@pytest.mark.django_db
def test_the_candidate_bot_and_the_company_account_write_in_parts_buttons_on_the_last(on, monkeypatch):
    from hrapp.apps.hr.recruitment.yollash import bot as bot_module
    from hrapp.apps.hr.recruitment.yollash.bot import CandidateBot
    from test_yollash import FakeTransport
    monkeypatch.setattr(bot_module, "SLEEP", lambda s: None)
    t = FakeTransport()
    b = CandidateBot(t)
    markup = {"inline_keyboard": [[{"text": "Ha", "callback_data": "yes"}]]}
    text = ("Zoʻr, rahmat! Maʼlumotlaringizni saqladim.\n\n"
            "Endi bir nechta qisqa savol beraman, javobni yozma yoki ovozli yuborishingiz mumkin.\n\n"
            "Boshlaymizmi?")
    b.send(77, text, markup)
    assert [p["text"] for p in t.sent] == ["Zoʻr, rahmat! Maʼlumotlaringizni saqladim.",
                                           "Endi bir nechta qisqa savol beraman, javobni yozma yoki ovozli yuborishingiz mumkin.",
                                           "Boshlaymizmi?"]
    assert [("reply_markup" in p) for p in t.sent] == [False, False, True]
    assert [m for m, _ in t.calls].count("sendChatAction") == 2


def test_bubbles_off_keeps_one_message(monkeypatch):
    monkeypatch.setenv("HRAPP_BUBBLES", "off")
    assert not bubbles.enabled()
