"""Routing (docs/fronts.md → Routing): a message nobody was named in goes to the agent whose work it is.

Before, a plain private message went to the front's entry (the COO on the main bot), which delegated to a head, which
delegated to the agent, each of them writing the answer again: a parts question took 237 s that way against 21 s asked
of the configurator by name. Now one short model call (`Engine.route`) reads the message, the last exchanges of the
chat and the one-line role of every agent this person may ask through this front, and names one; that agent answers
directly. Unsure, several departments, small talk or the company as a whole: the usual agent answers, as before.

Never routed: what a person names ("/konfigurator …", a bare "/konfigurator" that switches the chat), a private chat
bound to one agent, a group given one agent, a document or photo. A follow-up ("cheaper?", "and with AMD?") goes to the
agent that answered the chat last: the router is shown the chat's last exchanges (kept in memory, RECENT_SECONDS).

The call is masked like every other (runtime/masking.py: people's details only as placeholders), counted in `usage`
under ROUTER and audited `routed` (whom it went to, how many it chose from, how long it took; never the text).
HRAPP_ROUTING=off (the company's .env) switches it off: every plain message goes to the usual agent again.
"""

from __future__ import annotations

import os
import re
import threading
import time
from collections import deque
from typing import Any, Deque, Dict, Hashable, Iterable, List, Optional, Tuple

ROUTER = "router"            # usage and audit rows of the routing calls (not an agent)
TIER = "T1"                  # low effort: naming one agent needs no deliberation
RECENT = 3                   # the chat's last exchanges the router is shown
RECENT_SECONDS = 30 * 60     # older exchanges are forgotten (as a bare "/ceo" switch is)
CLIP = 300                   # characters of each earlier message the router sees
MESSAGE_CLIP = 2000          # characters of the new message
EVERYONE_READS = {"builtin", "knowledge"}   # tool prefixes that tell agents apart in nothing

Exchange = Tuple[float, str, str, str]   # (when, agent, what was asked, what it answered)


def enabled() -> bool:
    return os.environ.get("HRAPP_ROUTING", "on").strip().lower() not in ("off", "0", "false", "no")


def _clip(text: Any, n: int) -> str:
    text = " ".join(str(text or "").split())
    return text if len(text) <= n else text[: n - 1] + "…"


def system_text(company: str, agents: Dict[str, Dict[str, Any]], departments: Dict[str, Any],
                candidates: Iterable[str], usual: str) -> str:
    """The router's instructions: whom it may name (id — name · persona, department: role · what it reads) and how to
    choose. What it reads are its tools' capabilities and packages: an agent answers only from those."""
    lines = []
    for a in candidates:
        info = agents[a]
        persona = info.get("persona")
        name = info.get("name") or a
        who = f"{name} · {persona}" if persona and persona != name else name
        dept = (departments.get(info.get("department") or "") or {}).get("name") or info.get("department") or ""
        reads = sorted({t.split(":", 1)[0] for t in info.get("tools") or [] if ":" in t} - EVERYONE_READS)
        lines.append(f"- {a} — {who}" + (f", {dept}" if dept else "")
                     + (f": {_clip(info.get('role'), 240)}" if info.get("role") else "")
                     + (f" · reads: {', '.join(reads)}" if reads else ""))
    listed = "\n".join(lines)
    return (f"You route one message written to {company} to the AI agent who should answer it. You never answer the "
            f"message itself.\n\nThe agents this person may ask (id — name · persona, department: what they do · "
            f"what it reads):\n{listed}\n\n"
            "Name the one agent whose own work the message is: the most specific one (a worker rather than its head) "
            "when one clearly fits. An agent answers only from what it reads: when the message needs the company's "
            "data (sales, stock, debts, attendance, staff …), name one that reads it. "
            "When the message continues what the chat was just talking about (a follow-up or a "
            "short reply such as \"yes\", \"cheaper?\", \"and with AMD?\", a number, a correction), name the agent that "
            "answered it, unless the message clearly turns to another agent's work. When it needs several departments, "
            f"is a greeting or small talk, asks about the company as a whole, or you are not sure: {usual}.\n"
            "Reply with the id alone, nothing else.")


def question(text: str, recent: Iterable[Exchange]) -> str:
    """What the router reads: the chat's last exchanges (oldest first), then the new message."""
    said = []
    for _, agent, asked, answered in recent:
        said.append(f"[the person] {_clip(asked, CLIP)}")
        if answered:
            said.append(f"[{agent} answered] {_clip(answered, CLIP)}")
    earlier = ("Earlier in this chat (oldest first):\n" + "\n".join(said) + "\n\n") if said else ""
    return f"{earlier}The new message:\n{_clip(text, MESSAGE_CLIP)}"


def parse(reply: str, candidates: Iterable[str]) -> Optional[str]:
    """The agent id the router named, when it named exactly one of `candidates`; None for anything else (two names
    are a router that is not sure)."""
    text = str(reply or "")
    named = [a for a in candidates if re.search(rf"(?<![\w.#-]){re.escape(a)}(?![\w#-]|\.\w)", text)]
    return named[0] if len(named) == 1 else None


class Recent:
    """Each chat's last exchanges, in memory only (a restart forgets them, as it forgets a "/ceo" switch)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._chats: Dict[Hashable, Deque[Exchange]] = {}

    def get(self, key: Optional[Hashable]) -> List[Exchange]:
        if key is None:
            return []
        now = time.time()
        with self._lock:
            kept = [x for x in self._chats.get(key, ()) if now - x[0] <= RECENT_SECONDS]
            if not kept:
                self._chats.pop(key, None)
            return kept

    def add(self, key: Optional[Hashable], agent: str, asked: str, answered: str) -> None:
        if key is None:
            return
        with self._lock:
            chat = self._chats.setdefault(key, deque(maxlen=RECENT))
            chat.append((time.time(), agent, _clip(asked, CLIP), _clip(answered, CLIP)))
            if len(self._chats) > 5000:                   # a bound: the oldest chat goes
                self._chats.pop(next(iter(self._chats)))

    def forget(self, key: Optional[Hashable]) -> None:
        with self._lock:
            self._chats.pop(key, None)
