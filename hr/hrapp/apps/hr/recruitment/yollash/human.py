"""A recruiter's pace instead of an instant answer (the owner's words, 2026-11-19: «HR паузы, чтобы не сразу писал»).

A person's message is not answered at once. Per chat (`Pacer`): it is read a few seconds after it came (the account
marks it read; a bot cannot), the recruiter "thinks", and only HUMAN_DELAY_MIN–HUMAN_DELAY_MAX seconds after the first
unanswered message the answer is made; whatever the person wrote meanwhile is answered together with it (`merge`: the
texts in a row as one message), and never before the person has been quiet QUIET_SECONDS: «salom» / «ha» /
«qiziq» / «ismim …» / «93…» are one turn with one answer. An answer is not sent when they wrote again while it was made
or typed (`Pacer.pending`, bot.CandidateBot._deliver): the turn is made again with the new message. Then each bubble shows "typing…" for as long as typing it would take
(TYPE_PER_CHAR_MIN–MAX seconds a character, at most TYPE_MAX), with BETWEEN_MIN–BETWEEN_MAX seconds between bubbles.

Nothing waits on it: each chat's pause runs on its own small daemon thread, so the bot's polling, the outbound loop
and the other conversations go on. The answer itself is made under the bot's `turn` lock and sent after it is let go
(bot.CandidateBot._paced), so one chat's typing never holds up another's answer.

Every number is here. HR_HUMAN_DELAY=off answers at once, as before (tests/conftest.py sets it; the tests of this
pace switch it on with small numbers).
"""

from __future__ import annotations

import os
import random
import threading
import time
from typing import Any, Callable, Dict, List, Optional

HUMAN_DELAY_MIN = 20.0       # seconds from the first unanswered message to the answer being made
HUMAN_DELAY_MAX = 90.0
READ_MIN = 3.0               # seconds until the message is marked read (never later than the answer)
READ_MAX = 12.0
TYPE_PER_CHAR_MIN = 0.05     # "typing…" before a bubble: seconds a character
TYPE_PER_CHAR_MAX = 0.08
TYPE_MIN = 1.5               # …but at least this, and at most TYPE_MAX
TYPE_MAX = 12.0
BETWEEN_MIN = 2.0            # the pause between two bubbles of one answer
BETWEEN_MAX = 6.0
QUIET_SECONDS = 6.0          # the answer waits until the person has been quiet this long (several short messages in a
                             # row — «salom» / «ha» / «qiziq» / «ismim …» / «93…» — are one turn: the owner, 2026-11-19)
QUIET_MAX = 60.0             # …but never longer than this past the pause itself (someone who never stops typing)
CLOCK = time.monotonic

SLEEP = time.sleep           # tests make it instant or short


def enabled() -> bool:
    return os.environ.get("HR_HUMAN_DELAY", "on").strip().lower() not in ("off", "0", "no", "false")


def first_delay() -> float:
    return random.uniform(HUMAN_DELAY_MIN, max(HUMAN_DELAY_MIN, HUMAN_DELAY_MAX))


def read_after(delay: float) -> float:
    return min(delay, random.uniform(READ_MIN, max(READ_MIN, READ_MAX)))


def typing_for(text: str) -> float:
    per = random.uniform(TYPE_PER_CHAR_MIN, max(TYPE_PER_CHAR_MIN, TYPE_PER_CHAR_MAX))
    return max(min(TYPE_MIN, TYPE_MAX), min(TYPE_MAX, len(text or "") * per))


def between() -> float:
    return random.uniform(BETWEEN_MIN, max(BETWEEN_MIN, BETWEEN_MAX))


def merge(items: List[Dict[str, Any]], text_of: Callable[[Dict[str, Any]], Optional[str]],
          joined: Callable[[Dict[str, Any], str], Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Messages written during one pause as the units to answer: plain texts in a row become one (the last one's
    fields, the texts joined by new lines); anything else (a command, a voice message, a contact, a button) stays
    on its own, in order. `text_of(item)` is its plain text or None; `joined(last, text)` makes the joined one."""
    out: List[Dict[str, Any]] = []
    run: List[Dict[str, Any]] = []

    def flush() -> None:
        if len(run) == 1:
            out.append(run[0])
        elif run:
            out.append(joined(run[-1], "\n".join(str(text_of(i)) for i in run)))
        run.clear()

    for item in items:
        text = text_of(item)
        if text and not text.lstrip().startswith("/"):
            run.append(item)
        else:
            flush()
            out.append(item)
    flush()
    return out


class Pacer:
    """One pause per chat. `add(chat, item)` returns at once; the chat's thread waits, calls `read(chat)` once the
    message is "read", then `answer(chat, items)` with everything that came meanwhile; what comes while it answers
    gets a pause of its own afterwards."""

    def __init__(self, answer: Callable[[int, List[Dict[str, Any]]], None],
                 read: Optional[Callable[[int], None]] = None, name: str = "hr-pace") -> None:
        self.answer, self.read, self.name = answer, read, name
        self._lock = threading.Lock()
        self._waiting: Dict[int, List[Dict[str, Any]]] = {}
        self._last: Dict[int, float] = {}

    def add(self, chat: int, item: Dict[str, Any]) -> None:
        with self._lock:
            self._last[chat] = CLOCK()
            if chat in self._waiting:
                self._waiting[chat].append(item)          # its thread answers it with the rest
                return
            self._waiting[chat] = [item]
        threading.Thread(target=self._run, args=(chat,), daemon=True, name=f"{self.name}-{chat}").start()

    def busy(self, chat: int) -> bool:
        with self._lock:
            return chat in self._waiting

    def pending(self, chat: int) -> bool:
        """Whether the person wrote again since the answer being made or sent was started (that answer is then not
        sent: the turn is made again with the new message, never two answers in a row)."""
        with self._lock:
            return bool(self._waiting.get(chat))

    def _quiet(self, chat: int) -> None:
        """Wait until the person has been quiet QUIET_SECONDS (at most QUIET_MAX): the messages of one breath are one
        turn."""
        until = CLOCK() + QUIET_MAX
        while True:
            with self._lock:
                gap = CLOCK() - self._last.get(chat, 0.0)
            left = QUIET_SECONDS - gap
            if left <= 0 or CLOCK() >= until:
                return
            SLEEP(min(left, max(0.0, until - CLOCK())))

    def _run(self, chat: int) -> None:
        while True:
            delay = first_delay()
            seen = read_after(delay)
            SLEEP(seen)
            if self.read is not None:
                try:
                    self.read(chat)
                except Exception:  # noqa: BLE001 — a missing read mark never stops an answer
                    pass
            SLEEP(max(0.0, delay - seen))
            self._quiet(chat)
            with self._lock:
                items = self._waiting.get(chat) or []
                self._waiting[chat] = []
            if items:
                try:
                    self.answer(chat, items)
                except Exception as exc:  # noqa: BLE001 — never the words: they may name people
                    print(f"hr pace: {type(exc).__name__}", flush=True)
            with self._lock:
                if not self._waiting.get(chat):
                    self._waiting.pop(chat, None)
                    self._last.pop(chat, None)
                    return
