"""The owner's page assembled from the kept readings (docs/business-home.md): pure, no database and no outside system.

    top        the first available block of each of the slots sales, money, people (lowest rank wins)
    attention  blocks of the slot attention whose value meets their `attention_when` (nothing wrong: none)
    second     the slot second, plus the blocks an account added, in its layout's order
    waiting    the company's blocks with nothing to show now (never answered, or a past day's "today")

A comparison needs a real point: the reading nearest the same moment a week ago (the caller's `history` keeps it to
a few minutes), or yesterday's close; without one its state is "none" (grey). The difference is between two source
numbers in the main currency; amounts are never converted.
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta
from typing import Any, Callable, Dict, List, Optional, Tuple

TOP = ("sales", "money", "people")
FRESH = timedelta(minutes=30)       # a value older than this (and 3 × its block's interval) is stale: said on the card
_WHEN = re.compile(r"^\s*(>=|<=|>|<|=)\s*(-?\d+(?:\.\d+)?)\s*$")


def _name(text: Any, lang: str) -> str:
    if isinstance(text, dict):
        return str(text.get(lang) or text.get("en") or next(iter(text.values()), ""))
    return str(text or "")


def _split(value: Any, currency: str) -> Tuple[Optional[float], Optional[str], Dict[str, float]]:
    """(the big number, its currency, the other currencies)."""
    if isinstance(value, dict):
        if not value:
            return 0.0, currency, {}
        main = currency if currency in value else max(value, key=lambda c: value[c])
        return float(value[main]), main, {c: float(v) for c, v in value.items() if c != main}
    return (float(value), None, {}) if value is not None else (None, None, {})


def _of(value: Any, currency: Optional[str]) -> Optional[float]:
    if isinstance(value, dict):
        return float(value[currency]) if currency in value else None
    return float(value) if value is not None and currency is None else None


def _compare(block: Any, main: Optional[float], currency: Optional[str], history: Callable, closes: Callable,
             at: datetime) -> Dict[str, Any]:
    """`at`: the moment of the value shown (now, or an older value's own time): compared with a week before it."""
    out = {"state": "none", "good": None, "pct": None, "against": block.compare}
    if block.compare == "none" or main is None:
        return out
    point = history(block.id, at - timedelta(days=7)) if block.compare == "same_time_last_week" else closes(block.id)
    before = _of((point or {}).get("value"), currency)
    if before is None:
        return out
    state = "up" if main > before else "down" if main < before else "flat"
    good = None if state == "flat" or block.good == "none" else (state == block.good)
    pct = round((main - before) / abs(before) * 100, 1) if before else None
    return {"state": state, "good": good, "pct": pct, "against": block.compare}


def _wrong(block: Any, main: Optional[float]) -> bool:
    m = _WHEN.match(block.attention_when or "")
    if not m or main is None:
        return False
    limit = float(m.group(2))
    return {">": main > limit, "<": main < limit, ">=": main >= limit, "<=": main <= limit, "=": main == limit}[m.group(1)]


def cards(blocks: List[Tuple[str, Any]], latest: Dict[str, Dict[str, Any]],
          history: Callable[[str, datetime], Optional[Dict[str, Any]]],
          closes: Callable[[str], Optional[Dict[str, Any]]], currency: str, now: datetime,
          lang: str) -> Dict[str, Dict[str, Any]]:
    """Each block with something to show, as the page's card: {id, name, unit, main, currency, others, compare,
    stale_since, at}."""
    out: Dict[str, Dict[str, Any]] = {}
    for cap, block in blocks:
        row = latest.get(block.id)
        if not row:
            continue
        value, at, failed = row.get("value"), row.get("at"), False
        if row.get("error") is not None:
            good = row.get("last_good")
            if not good:
                continue
            value, at, failed = good["value"], good["at"], True
        if not isinstance(at, datetime) or _past_period(block, at, now):
            continue                                    # yesterday's "today", last month's "this month": not shown
        main, cur, others = _split(value, currency)
        if main is None:
            continue
        stale = failed or now - at > max(timedelta(minutes=3 * block.every), FRESH)
        out[block.id] = {"id": block.id, "name": _name(block.name, lang), "unit": block.unit, "main": main,
                         "currency": cur, "others": others,
                         "compare": _compare(block, main, cur, history, closes, at if stale else now),
                         "stale_since": at.isoformat() if stale else None, "at": at.isoformat()}
    return out


def _past_period(block: Any, at: datetime, now: datetime) -> bool:
    """A value of "today" read on an earlier day, or of "this month" in an earlier month, on the company's clock."""
    words = " ".join(str(v) for v in (block.args or {}).values())
    local = at.astimezone(now.tzinfo) if now.tzinfo else at
    if "{today}" in words and local.date() < now.date():
        return True
    return "{month}" in words and (local.year, local.month) < (now.year, now.month)


def assemble(blocks: List[Tuple[str, Any]], latest: Dict[str, Dict[str, Any]],
             history: Callable[[str, datetime], Optional[Dict[str, Any]]],
             closes: Callable[[str], Optional[Dict[str, Any]]], layout: Optional[List[Dict[str, Any]]],
             currency: str, now: datetime, lang: str) -> Dict[str, Any]:
    cards_ = cards(blocks, latest, history, closes, currency, now, lang)
    hidden = {e["id"] for e in layout or [] if e.get("hidden")}
    order = [e["id"] for e in layout or [] if not e.get("hidden")]
    added = [e["id"] for e in layout or [] if e.get("added") and not e.get("hidden") and e["id"] in cards_]
    shown = [(cap, b) for cap, b in blocks if b.id in cards_ and b.id not in hidden]
    top = []
    for slot in TOP:
        mine = sorted((b for cap, b in shown if b.slot == slot), key=lambda b: b.rank)
        if mine:
            top.append(cards_[mine[0].id])
    attention = [cards_[b.id] for cap, b in shown if b.slot == "attention" and _wrong(b, cards_[b.id]["main"])]
    used = {c["id"] for c in top + attention}
    second_ids = [b.id for cap, b in shown if b.slot == "second"]
    second_ids += [i for i in added if i not in used and i not in second_ids]          # only what the account added
    rank = {i: n for n, i in enumerate(order)}
    second_ids.sort(key=lambda i: rank.get(i, -1))        # the layout's order; a block it never listed first
    return {"empty": not any(cap != "platform" for cap, b in blocks), "top": top, "attention": attention,
            "second": [cards_[i] for i in second_ids],
            "available": [{"id": b.id, "name": cards_[b.id]["name"]} for cap, b in blocks if b.id in cards_],
            "hidden": sorted(i for i in hidden if i in cards_), "added": added,
            "waiting": [{"id": b.id, "name": _name(b.name, lang)} for cap, b in blocks
                        if cap != "platform" and b.id not in cards_],
            "as_of": now.isoformat()}
