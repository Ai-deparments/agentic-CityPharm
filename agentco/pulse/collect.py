"""The runtime collects the owner's page (docs/business-home.md): each block's contract question called directly — no
model, no AI cost — only for systems connected for real, each at its own interval (`every` minutes, claimed once per
slot), every reading kept (the page compares with this history). A demo answer is never kept; a failure is kept as a
failure (its kind, never its message: a message may carry an address or a key) and the page shows the last good value
as stale. After midnight, a block that compares with a whole day records yesterday's close once."""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple

from .. import contracts
from ..apps.pulse.models import PulseReading
from ..runtime import clock
from ..schema import PulseBlock
from .blocks import block_value, read_breakdown, resolve_args
from .platform import PLATFORM_BLOCKS, platform_value

STOCK_DAYS = 7          # "running out": fewer days of stock left than this, at the last 30 days' sales
SALES_DAYS = 30
SALES_ROWS = 500       # products asked of the sales: the contract's default (50 best sellers) would miss the rest


def active_blocks(org: Dict[str, Any]) -> List[Tuple[str, PulseBlock]]:
    """The blocks this company has: those of every capability connected for real, then the platform's own."""
    out: List[Tuple[str, PulseBlock]] = []
    for cap, conn in (org.get("connectors") or {}).items():
        if (conn or {}).get("mode") != "real":
            continue
        defined = contracts.load(cap)
        out += [(cap, block) for block in (defined.pulse if defined else [])]
    return out + [("platform", block) for block in PLATFORM_BLOCKS]


def aware(now: datetime) -> datetime:
    """The company's local time (runtime/clock.py gives it without a zone) with its zone, for timestamptz."""
    if now.tzinfo:
        return now
    zone = clock.company_tz()
    return now.replace(tzinfo=zone) if zone else now.astimezone()


class Unavailable(Exception):
    """A block that cannot be read now (a refusal of its system, a capability it needs not connected)."""


def _ask(engine, cap: str, tool: str, args: Dict[str, Any], asked: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
    """A contract question's answer; None for a demo answer or a tool this connector does not have. `asked`: the
    answers of this collection, so two blocks of one question ask it once."""
    fn = engine._impl(cap).get(tool)
    if fn is None:
        return None
    key = (cap, tool, json.dumps(args, sort_keys=True, default=str))
    if asked is not None and key in asked:
        answer = asked[key]
    else:
        answer = fn(**args)
        if asked is not None:
            asked[key] = answer
    if not isinstance(answer, dict) or answer.get("demo"):
        return None
    if answer.get("error"):
        raise Unavailable("unavailable" if answer.get("unavailable") or answer.get("needs_access") else "error")
    return answer


def stock_cover(engine, today: date, asked: Optional[Dict[str, Any]] = None) -> Tuple[float, List[Dict[str, Any]]]:
    """Products whose stock covers fewer than STOCK_DAYS days of their sales over the last SALES_DAYS days (stock
    `stock_levels` with pos `product_sales`), fewest days first. Never sold, or stock unknown: not counted."""
    if ((engine.org.get("connectors") or {}).get("pos") or {}).get("mode") != "real":
        raise Unavailable("unavailable")
    stock = _ask(engine, "stock", "stock_levels", {}, asked)
    sold = _ask(engine, "pos", "product_sales", resolve_args(
        {"date_from": f"{{days_ago:{SALES_DAYS}}}", "date_to": "{yesterday}", "group_by": "product",
         "limit": SALES_ROWS}, today), asked)
    if stock is None or sold is None:
        raise Unavailable("unavailable")
    have: Dict[str, Optional[float]] = {}                         # per product, every branch together
    shown: Dict[str, str] = {}
    for row in stock.get("rows") or []:
        name = str(row.get("product") or "").strip()
        if not name:
            continue
        key, n = name.casefold(), row.get("sellable")
        shown.setdefault(key, name)
        have[key] = None if n is None or have.get(key, 0.0) is None else have.get(key, 0.0) + float(n)
    per_day = {str(r.get("name") or "").strip().casefold(): float(r.get("units") or 0) / SALES_DAYS
               for r in sold.get("rows") or []}
    short = [{"label": shown[key], "value": round(n / per_day[key], 1)} for key, n in have.items()
             if n is not None and per_day.get(key, 0) > 0 and n / per_day[key] < STOCK_DAYS]
    short.sort(key=lambda r: r["value"])
    cut = bool(stock.get("truncated")) or len(sold.get("rows") or []) >= SALES_ROWS
    return float(len(short)), short[:50] + ([{"label": "…", "value": None}] if cut else [])   # a cut list: said


def _slot(now: datetime, every: int) -> str:
    return f"{now.date().isoformat()}#{(now.hour * 60 + now.minute) // every}"


def _record(engine, block: PulseBlock, at: datetime, value: Any = None, breakdown: Any = None,
            error: Optional[str] = None, close_of: Optional[date] = None) -> None:
    store = engine.store
    with store.using():
        readings = store.manager(PulseReading)
        if error is not None and close_of is None:
            last = readings.latest([block.id]).get(block.id)
            if not last or last["error"] is None:                 # audited when it starts failing, not every time
                store.audit("system", "pulse_error", {"block": block.id, "error": error})
        readings.record(block.id, at, value=value, breakdown=breakdown, error=error, close_of=close_of)


def _read(engine, cap: str, block: PulseBlock, at: datetime, asked: Dict[str, Any]) -> Tuple[Any, Any]:
    today = at.date()
    if cap == "platform":
        return platform_value(engine, block.id, at)
    if block.kind == "stock_cover":
        return stock_cover(engine, today, asked)
    answer = _ask(engine, cap, block.tool, resolve_args(block.args, today), asked)
    if answer is None:
        return None, None
    value = block_value(answer, block)
    if value is None:
        raise Unavailable("unknown")
    return value, (read_breakdown(answer, block.breakdown) if block.breakdown else None)


def _close(engine, cap: str, block: PulseBlock, at: datetime, asked: Dict[str, Any]) -> None:
    """Yesterday's whole-day number, once it is known: asked of the source for a block whose question takes a date,
    else the last good reading of yesterday. A failure records nothing (today's value stays fresh) and is tried again
    at the next collection."""
    yesterday = at.date() - timedelta(days=1)
    store = engine.store
    with store.using():
        if store.manager(PulseReading).has_close(block.id, yesterday):
            return
    try:
        if any(isinstance(v, str) and "{today}" in v for v in block.args.values()):
            answer = _ask(engine, cap, block.tool, resolve_args(block.args, yesterday), asked)
            value = block_value(answer, block) if answer else None
        else:
            start = at.replace(hour=0, minute=0, second=0, microsecond=0)
            with store.using():
                last = store.manager(PulseReading).last_between(block.id, start - timedelta(days=1), start)
            value = last["value"] if last else None
    except Exception:  # noqa: BLE001 — tried again next time
        return
    if value is not None:
        _record(engine, block, at, value=value, close_of=yesterday)


def collect_pulse(engine, now: datetime) -> Optional[str]:
    """Every block that is due at `now` (the company's local time), collected and kept. One failing block never stops
    the others. Says how many were collected, or None when none was due."""
    at = aware(now)
    done = 0
    asked: Dict[str, Any] = {}
    for cap, block in active_blocks(engine.org):
        if not engine.store.claim_schedule(f"pulse:{block.id}", _slot(now, block.every)):
            continue
        try:
            value, breakdown = _read(engine, cap, block, at, asked)
            if value is None:
                continue
            _record(engine, block, at, value=value, breakdown=breakdown)
            done += 1
        except Unavailable as why:
            _record(engine, block, at, error=str(why))
        except Exception as exc:  # noqa: BLE001 — one system down never stops the page
            _record(engine, block, at, error=type(exc).__name__)
        if block.compare != "none" and cap != "platform":
            _close(engine, cap, block, at, asked)
    return f"pulse: {done} block(s) collected" if done else None


def pulse_tick(engine, now: datetime) -> Optional[str]:
    """One beat of the collector's own thread (runtime/__main__.py): never inside the scheduler's loop, so a slow
    system never holds up reminders, schedules or the backup. Nothing on an ended or missing license."""
    gate = getattr(engine, "license", None)
    if gate is not None and gate.stopped(now.date()):
        return None
    return collect_pulse(engine, now)
