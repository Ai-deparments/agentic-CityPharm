"""Reading a block's number from a contract answer (docs/business-home.md). Only the source's numbers: a list is
summed (each currency apart) or counted, nothing else. Paths:

    summary.present                 a field
    branches[].revenue              each row's field, summed ({currency: amount} maps summed per currency)
    accounts[].balance@currency     each row's field, summed per the row's `currency`
    count(people[status=late])      rows where a field equals (or `!=`) a value (`a|b`: either; several conditions with
                                    `,`; null, true and false as written); count(people[]) = every row
    breakdown rows: cameras[online=false]   only the rows that match

A missing or null number gives None (unknown), never 0: one unknown part makes the whole sum unknown.
"""

from __future__ import annotations

import re
from datetime import date, timedelta
from typing import Any, Dict, List, Optional, Tuple, Union

Value = Union[float, Dict[str, float], None]
MAX_ROWS = 50
_COUNT = re.compile(r"^count\((\w+)\[([^\]]*)\]\)$")
_LIST = re.compile(r"^([\w.]+)\[([^\]]*)\]$")
_COND = re.compile(r"^(\w+)(!=|=)(.*)$")
_DAYS_AGO = re.compile(r"^\{days_ago:(\d{1,3})\}$")


def resolve_args(args: Dict[str, Any], today: date) -> Dict[str, Any]:
    """A block's arguments with {today}, {yesterday}, {days_ago:N} (YYYY-MM-DD) and {month} (YYYY-MM) of the
    company's day."""
    def one(v: Any) -> Any:
        if isinstance(v, dict):
            return {k: one(x) for k, x in v.items()}
        if not isinstance(v, str):
            return v
        if v == "{today}":
            return today.isoformat()
        if v == "{month}":
            return today.strftime("%Y-%m")
        if v == "{yesterday}":
            return (today - timedelta(days=1)).isoformat()
        m = _DAYS_AGO.match(v)
        return (today - timedelta(days=int(m.group(1)))).isoformat() if m else v
    return {k: one(v) for k, v in (args or {}).items()}


def _field(obj: Any, dotted: str) -> Any:
    for part in [p for p in dotted.split(".") if p]:
        if not isinstance(obj, dict):
            return None
        obj = obj.get(part)
    return obj


def _written(v: Any) -> str:
    """A field's value as a filter writes it: null, true, false, or the text."""
    return "null" if v is None else ("true" if v else "false") if isinstance(v, bool) else str(v)


def _matches(row: Any, conditions: str) -> bool:
    """`status=present|late,check_out=null`: every condition holds (`a|b`: either; `!=`: none of them)."""
    if not isinstance(row, dict):
        return False
    for cond in [c for c in conditions.split(",") if c.strip()]:
        m = _COND.match(cond.strip())
        if not m:
            return False
        hit = _written(row.get(m.group(1))) in set(m.group(3).split("|"))
        if hit != (m.group(2) == "="):
            return False
    return True


def _rows(answer: Any, path: str) -> Optional[List[Any]]:
    """The list a path names — `rows`, `rows[]`, or `rows[status=late]` (only the rows that match)."""
    m = _LIST.match(path.strip())
    rows = _field(answer, m.group(1) if m else path)
    if not isinstance(rows, list):
        return None
    return [r for r in rows if _matches(r, m.group(2))] if m and m.group(2).strip() else rows


def _number(v: Any) -> Optional[float]:
    if isinstance(v, bool) or v is None:
        return None
    try:
        n = float(v)
    except (TypeError, ValueError):
        return None
    return n if n == n else None


def _add(total: Dict[str, float], key: str, n: float) -> None:
    total[key] = total.get(key, 0.0) + n


def _amount(v: Any) -> Value:
    """A number, or a {currency: amount} map, as floats; None when any part is unknown."""
    if isinstance(v, dict):
        out: Dict[str, float] = {}
        for cur, x in v.items():
            n = _number(x)
            if n is None:
                return None
            out[str(cur)] = n
        return out
    return _number(v)


def read_value(answer: Any, path: str) -> Value:
    if not isinstance(answer, dict) or answer.get("error") or not path:
        return None
    m = _COUNT.match(path.strip())
    if m:
        rows = _rows(answer, f"{m.group(1)}[{m.group(2)}]")
        return float(len(rows)) if rows is not None else None
    if "[]" not in path:
        return _amount(_field(answer, path))
    head, _, rest = path.partition("[]")
    rest, _, group = rest.lstrip(".").partition("@")
    rows = _rows(answer, head)
    if rows is None:
        return None
    numbers: List[float] = []
    per: Dict[str, float] = {}
    for row in rows:
        v = _amount(_field(row, rest) if rest else row)
        if v is None:
            return None
        if group:
            if isinstance(v, dict):
                return None
            _add(per, str(_field(row, group) or ""), v)
        elif isinstance(v, dict):
            for cur, n in v.items():
                _add(per, cur, n)
        else:
            numbers.append(v)
    if group or per:
        return per if not numbers else None
    return float(sum(numbers))


def block_value(answer: Any, block: Any) -> Value:
    """A block's number from an answer; with `block.currency` (a path to the answer's one currency) an amount becomes
    {currency: amount}."""
    value = read_value(answer, block.value)
    if value is None or not getattr(block, "currency", None) or isinstance(value, dict):
        return value
    currency = _field(answer, block.currency)
    return {str(currency): value} if currency else value


def _size(v: Any) -> Optional[float]:
    if isinstance(v, dict):
        nums = [n for n in (_number(x) for x in v.values()) if n is not None]
        return max(nums) if nums else None
    return _number(v)


def read_breakdown(answer: Any, spec: Any) -> List[Dict[str, Any]]:
    """What is behind the number: [{label, value}], largest first when the values are amounts (texts keep the source's
    order), at most MAX_ROWS."""
    rows = _rows(answer, spec.rows) if isinstance(answer, dict) and not answer.get("error") else None
    if not rows:
        return []
    out = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        raw = _field(row, spec.value)
        value = _amount(raw) if isinstance(raw, (int, float, dict)) and not isinstance(raw, bool) else raw
        out.append({"label": str(_field(row, spec.label) or ""), "value": value})
    if out and all(_size(r["value"]) is not None for r in out):
        out.sort(key=lambda r: -(_size(r["value"]) or 0))
    return out[:MAX_ROWS]


def catalog_blocks(catalog: Any) -> List[Tuple[str, Any]]:
    """Every capability's pulse blocks: [(capability id, PulseBlock)]."""
    return [(cap_id, block) for cap_id, cap in catalog.capabilities.items() for block in cap.pulse]
