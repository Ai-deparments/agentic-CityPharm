"""An answer as several short chat messages instead of one wall of text (the owner's words, 2026-11-19: «рекрутер
должен писать частями, а не одним сообщением целиком»).

`split(text)` cuts a reply into natural chat bubbles: one paragraph each, a long paragraph cut between sentences into
pieces of one to three sentences; a list, a table or a code block stays whole with the line that introduces it (a list
cut in the middle reads worse than a long message). A short reply stays one message. At most MAX_PARTS bubbles: the
rest joins the last one. The order is the caller's: it sends them one by one, the buttons (if any) under the last.

`pause(text)` is the small typing pause before a bubble (seconds), as a person would take to type it. Tests switch
bubbles off with HRAPP_BUBBLES=off (tests/conftest.py) unless they test them; HRAPP_BUBBLE_PAUSE=0 drops the pause.
"""

from __future__ import annotations

import os
import re
from typing import List

SHORT = 260            # a reply this short (one paragraph) stays one message
PART = 320             # a prose bubble is cut near this many characters, between sentences
MAX_PARTS = 6
SENTENCE = re.compile(r"[^.!?…]+(?:[.!?…]+|$)\s*")


def enabled() -> bool:
    return os.environ.get("HRAPP_BUBBLES", "on").lower() not in ("off", "0", "no", "false")


def pause(text: str) -> float:
    """Seconds of "typing…" before a bubble: longer for a longer one, never more than 2.5 s."""
    try:
        scale = float(os.environ.get("HRAPP_BUBBLE_PAUSE", "1"))
    except ValueError:
        scale = 1.0
    return max(0.0, min(2.5, 0.5 + len(text or "") / 160)) * scale


def _sentences(paragraph: str) -> List[str]:
    """A prose paragraph cut into pieces of whole sentences, each near PART characters (1–3 sentences)."""
    out: List[str] = []
    cur = ""
    for s in (m.group(0) for m in SENTENCE.finditer(paragraph)):
        if not s.strip():
            continue
        if cur and (len(cur) + len(s) > PART or cur.count(". ") + cur.count("? ") + cur.count("! ") >= 2):
            out.append(cur.strip())
            cur = ""
        cur += s
    if cur.strip():
        out.append(cur.strip())
    return out or [paragraph.strip()]


def _blocks(text: str) -> List[str]:
    """Paragraphs (split on empty lines), a ``` code block kept whole even across empty lines."""
    blocks: List[str] = []
    cur: List[str] = []
    fence = False
    for line in text.split("\n"):
        if line.strip().startswith("```"):
            fence = not fence
        if not line.strip() and not fence:
            if cur:
                blocks.append("\n".join(cur))
                cur = []
            continue
        cur.append(line)
    if cur:
        blocks.append("\n".join(cur))
    return [b.strip("\n") for b in blocks if b.strip()]


def split(text: str) -> List[str]:
    """The reply as chat bubbles, in order. "" → []."""
    text = (text or "").strip()
    if not text:
        return []
    blocks = _blocks(text)
    if len(blocks) == 1 and len(text) <= SHORT:
        return [text]
    parts: List[str] = []
    for block in blocks:
        lines = [l for l in block.split("\n") if l.strip()]
        listy = len(lines) > 1 or block.lstrip().startswith(("```", "|"))
        if listy:
            # the line that introduces a list ("Mana 3 ta nomzod:") goes with it
            if parts and parts[-1].rstrip().endswith(":") and "\n" not in parts[-1]:
                parts[-1] = parts[-1] + "\n" + block
            else:
                parts.append(block)
        elif len(block) > PART:
            parts.extend(_sentences(block))
        else:
            parts.append(block)
    if len(parts) > MAX_PARTS:
        parts = parts[:MAX_PARTS - 1] + ["\n\n".join(parts[MAX_PARTS - 1:])]
    return [p for p in parts if p.strip()]
