"""The recruiter answers at a person's pace, not at once (the owner's words, 2026-11-19: «HR паузы, чтобы не сразу
писал»): yollash/human.py. The message is read after a few seconds, answered 20–90 s later together with whatever the
person wrote meanwhile, "typing…" before each bubble; nothing else waits for it. Every name here is invented."""

from __future__ import annotations

import threading
import time
from typing import Any, Dict, List

import pytest

from hrapp.apps.hr.recruitment.yollash import human
from hrapp.apps.hr.recruitment.yollash.bot import CandidateBot

from test_yollash import UID, FakeTransport, _company_clock, job, user  # noqa: F401


@pytest.fixture
def paced(monkeypatch):
    monkeypatch.setenv("HR_HUMAN_DELAY", "on")
    monkeypatch.setattr(human, "HUMAN_DELAY_MIN", 0.2)
    monkeypatch.setattr(human, "HUMAN_DELAY_MAX", 0.2)
    monkeypatch.setattr(human, "READ_MIN", 0.05)
    monkeypatch.setattr(human, "READ_MAX", 0.05)
    monkeypatch.setattr(human, "QUIET_SECONDS", 0.0)     # the quiet wait has its own test (test_yollash_led.py)


def update(text: str, uid: int = UID, n: int = 1) -> Dict[str, Any]:
    return {"update_id": n, "message": {"message_id": n, "chat": {"id": uid, "type": "private"}, "from": user(uid),
                                        "text": text}}


def test_the_numbers_are_a_persons_pace():
    for _ in range(50):
        assert 20 <= human.first_delay() <= 90
        assert 2 <= human.between() <= 6
        assert human.typing_for("x" * 1000) == 12                          # never more than 12 s a bubble
        assert 0.05 * 100 <= human.typing_for("x" * 100) <= 0.08 * 100


def test_off_in_tests_and_by_the_env(monkeypatch):
    assert not human.enabled()                                             # tests/conftest.py
    assert CandidateBot(FakeTransport()).pace() is False
    monkeypatch.setenv("HR_HUMAN_DELAY", "on")
    assert human.enabled()


def test_texts_written_during_a_pause_are_answered_as_one_and_a_command_stays_apart():
    items = [{"t": "salom"}, {"t": "ishga"}, {"t": "/start"}, {"t": None}, {"t": "qanaqa ish bor?"}]
    out = human.merge(items, lambda i: i["t"], lambda last, text: {"t": text})
    assert [i["t"] for i in out] == ["salom\nishga", "/start", None, "qanaqa ish bor?"]


def test_the_pacer_waits_reads_first_answers_all_at_once_and_blocks_nobody(paced):
    got: List[tuple] = []
    events: List[tuple] = []
    done = threading.Event()

    def answer(chat: int, items: List[Dict[str, Any]]) -> None:
        got.append((chat, [i["t"] for i in items], time.monotonic()))
        done.set()

    p = human.Pacer(answer, read=lambda chat: events.append(("read", chat, time.monotonic())))
    start = time.monotonic()
    p.add(1, {"t": "salom"})
    p.add(1, {"t": "ishga kirmoqchiman"})                                  # written during the pause
    p.add(2, {"t": "boshqa odam"})
    assert time.monotonic() - start < 0.05                                 # add() never waits
    assert p.busy(1) and p.busy(2)
    assert done.wait(2)
    time.sleep(0.3)
    mine = [g for g in got if g[0] == 1]
    assert len(mine) == 1 and mine[0][1] == ["salom", "ishga kirmoqchiman"]
    assert mine[0][2] - start >= 0.19                                      # not at once
    reads = [e for e in events if e[1] == 1]
    assert reads and reads[0][2] < mine[0][2]                              # read before the answer
    assert not p.busy(1) and not p.busy(2)


def test_the_bot_puts_messages_on_the_pause_and_never_handles_them_at_once(paced, monkeypatch):
    t = FakeTransport()
    bot = CandidateBot(t)
    assert bot.pace() is True
    queued: List[tuple] = []
    bot.pacer = human.Pacer(lambda chat, items: queued.append((chat, items)))
    monkeypatch.setattr(bot, "handle", lambda u: pytest.fail("handled at once"))
    offset = bot.handle_all([update("salom", n=5), update("yana", n=6)], 0)
    assert offset == 7 and not t.sent
    for _ in range(40):
        if queued:
            break
        time.sleep(0.05)
    assert queued and [u["message"]["text"] for u in queued[0][1]] == ["salom", "yana"]


@pytest.mark.django_db
def test_a_paced_answer_is_one_reply_with_typing_before_each_bubble(paced, monkeypatch, job):
    monkeypatch.setenv("HRAPP_BUBBLES", "on")
    slept: List[float] = []
    monkeypatch.setattr(human, "SLEEP", slept.append)
    t = FakeTransport()
    bot = CandidateBot(t)
    bot.pace()
    handled: List[str] = []
    real = bot.handle

    def handle(u: Dict[str, Any]) -> None:
        handled.append(u["message"]["text"])
        real(u)
    monkeypatch.setattr(bot, "handle", handle)
    bot._paced(UID, [update("/start"), update("salom", n=2), update("qanaqa ish bor", n=3)])
    assert handled == ["/start", "salom\nqanaqa ish bor"]                  # the two texts answered as one
    sends = [i for i, (m, _) in enumerate(t.calls) if m == "sendMessage"]
    assert sends and all(t.calls[i - 1][0] == "sendChatAction" for i in sends)  # "typing…" before every bubble
    assert any(s >= 1.5 for s in slept)                                    # typed for a while, not at once


def test_the_company_account_marks_read_and_types_only_at_a_pace(paced):
    from hrapp.apps.hr.recruitment.yollash.recruiter import AccountTransport

    class Account:
        def __init__(self) -> None:
            self.done: List[tuple] = []

        def send(self, peer: Any, text: str) -> int:
            self.done.append(("send", peer))
            return 1

        def typing(self, peer: Any) -> None:
            self.done.append(("typing", peer))

        def read(self, peer: Any) -> None:
            self.done.append(("read", peer))

    acc = Account()
    tr = AccountTransport(acc)
    tr.mark_read(5)
    tr.call("sendChatAction", chat_id=5, action="typing")
    tr.call("sendMessage", chat_id=5, text="Salom")
    assert acc.done == [("read", 5), ("typing", 5), ("send", 5)]


def test_the_serial_account_calls_the_account_on_its_own_thread():
    from hrapp.apps.hr.recruitment.yollash.tg_account import SerialAccount

    class Account:
        def where(self) -> str:
            return threading.current_thread().name

        def boom(self) -> None:
            raise ValueError("no")

    one = SerialAccount.open(Account)
    assert one is not None and one.where() == "hr-tg-account"
    with pytest.raises(ValueError):
        one.boom()
    assert SerialAccount.open(lambda: None) is None
    assert not hasattr(one, "typing")


def test_no_fixed_text_to_people_speaks_like_an_office():
    """The owner, 2026-11-19: the recruiter always writes in his voice (agents/style.py); no fixed text has «lavozim»,
    «nomzod», «maʼlumotlaringiz», «aynan mos», «soʻrovnoma» and the like."""
    from hrapp.apps.hr.agents import style
    from hrapp.apps.hr.recruitment.yollash import dialog, outreach, texts
    fixed = [v for row in texts.T.values() for v in row.values()]
    fixed += [a for row in texts.ACKS.values() for a in row] + [n for row in dialog.NUDGES.values() for n in row]
    for text in fixed:
        low = text.lower()
        assert not [w for w in style.BANNED if w in low], text
    assert style.TO_PEOPLE in dialog.SYSTEM and style.TO_PEOPLE in outreach.COMPOSE_SYSTEM
