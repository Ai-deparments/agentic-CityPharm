"""Exploring a connected system's own data when the built questions do not reach it (docs/integrations.md → Explore).

The built questions of a capability (its contract) are fast, cheap and checked; they cover what is usually asked. The
rest is still in the company's system — a deal's stage history in amoCRM, a document type MoySklad has but no question
asks for. A connector that lists the read-only endpoints of the system's official API (its EXPLORE list) lets an agent
read them: the engine's builtin `explore(capability, endpoint, params)` (agents with that capability's tools only) calls
the connector's `explore`, which calls `run` here with the connector's own way of calling its API (its key, pacing,
retries, errors without the key).

People's personal data never leaves through it (the owner's rule, 2026-10-14), whatever the system and whatever a
connector forgets: every answer passes `redact` here before anyone reads it. Fields that identify or describe a person
(birth date, passport, PINFL/SNILS/INPS, gender, marital status, citizenship, home address, salary, health, card numbers,
photos and faces) are removed; phone numbers and e-mails are masked (+998 90 *** ** 67, a***@mail.uz). Names and an
organisation's tax number stay: the business works with them (the model still reads people's names only as
placeholders: runtime/masking.py, like every tool's answer). Connectors also refuse such fields in what is asked. The
field names are agentco/personal.py's, shared with that masking.

What keeps it safe and cheap, in code: only listed endpoints, each with its method fixed (GET, or a POST the vendor
documents as a read: iiko, Verifix, REGOS read with POST); path values checked (no "/", "..", "?"); answers trimmed
(MAX_ITEMS rows of a list, MAX_STR characters of a text, MAX_CHARS in all) with a note on what was cut and how to ask
for less; never in demo mode (demo data has nothing to explore). Every number an answer takes from it is checked like
any tool's (runtime/grounding.py).

An EXPLORE entry: {"id": "lead_events", "method": "GET", "path": "/api/v4/events", "about": "what it returns, in one
line", "params": {"filter[type]": "lead_status_changed …", "limit": "≤ 100"}} — `params` documents what the vendor
accepts (any other parameter is passed on as the vendor's API decides); `{name}` in the path is filled from params,
and `choices: {"name": [...]}` limits it to those values (one path for many document types, only the business ones).
A connector may add keys of its own to an entry for its fetch (BILLZ `all_shops`, iiko `org`, `body`, `fixed`): the
list an agent reads shows only id, about, params and choices. Explore is offered only for a system connected for real
(Engine._explorable).
"""

from __future__ import annotations

import json
import re
from typing import Any, Callable, Dict, List, Optional, Tuple

# the fields that hold people's personal data: one list for the platform (masking before the model uses it too)
from .personal import DROP, EMAIL, EXACT_DROP, PHONE  # noqa: F401 — explore.DROP etc. stay importable

MAX_ITEMS = 50          # rows of any one list in an answer
MAX_STR = 400           # characters of any one text
MAX_CHARS = 12000       # the whole answer, as the model reads it
PATH_VALUE = re.compile(r"^[A-Za-z0-9_\-.:@ ]{1,120}$")
READ_METHODS = ("GET", "POST")


def catalog(system: str, endpoints: List[Dict[str, Any]]) -> Dict[str, Any]:
    """What can be read from this system: the first answer of explore."""
    return {"system": system,
            "endpoints": [{"id": e["id"], "about": e.get("about", ""), **({"params": e["params"]} if e.get("params") else {}),
                           **({"choices": e["choices"]} if e.get("choices") else {})} for e in endpoints],
            "how": "Call explore again with one endpoint id and its params. Ask for few rows (filters, dates, limits): "
                   f"lists are cut at {MAX_ITEMS} rows."}


def _kind(key: str) -> Optional[str]:
    k = str(key).strip().lower()
    if k in EXACT_DROP or DROP.search(k):
        return "drop"
    if PHONE.search(k):
        return "phone"
    if EMAIL.search(k):
        return "email"
    return None


def _mask(value: Any, kind: str) -> Any:
    if isinstance(value, (list, tuple)):
        return [_mask(v, kind) for v in value]
    if isinstance(value, dict):
        return {k: (_mask(v, kind) if k in ("value", "values", "number", "address") else v) for k, v in value.items()}
    if not isinstance(value, str) or not value.strip():
        return value
    if kind == "email" and "@" in value:
        name, _, domain = value.partition("@")
        return (name[:1] or "") + "***@" + domain
    digits = [i for i, ch in enumerate(value) if ch.isdigit()]
    if len(digits) < 5:
        return value
    hide = set(digits[len(digits) - 7:len(digits) - 2]) if len(digits) > 7 else set(digits[1:-2])
    return "".join("*" if i in hide else ch for i, ch in enumerate(value))


def redact(data: Any) -> Any:
    """People's personal data out of an answer: by the name of each field, and by a custom field's own label (amoCRM's
    {"field_code": "PHONE", "values": [...]}, MoySklad's attributes)."""
    if isinstance(data, list):
        return [redact(v) for v in data]
    if not isinstance(data, dict):
        return data
    label = next((str(data[k]) for k in ("field_code", "field_name", "code", "name", "label") if isinstance(data.get(k), str)), "")
    labelled = _kind(label) if label and any(k in data for k in ("value", "values")) else None
    out = {}
    for k, v in data.items():
        kind = _kind(k)
        if labelled and k in ("value", "values"):
            if labelled == "drop":
                continue
            out[k] = _mask(v, labelled)
        elif kind == "drop":
            continue
        elif kind in ("phone", "email"):
            out[k] = _mask(v, kind)
        else:
            out[k] = redact(v)
    return out


def _check(endpoints: List[Dict[str, Any]]) -> None:
    for e in endpoints:
        if str(e.get("method", "GET")).upper() not in READ_METHODS:
            raise ValueError(f"explore endpoint {e.get('id')}: only GET or a documented read POST")


def _fill(path: str, params: Dict[str, Any], choices: Optional[Dict[str, List[str]]] = None) -> Tuple[str, Dict[str, Any]]:
    """`{name}` in the path from params (checked: a value, never a path; one of its choices when it has some), the rest
    stays parameters."""
    rest = dict(params)
    for name in re.findall(r"\{(\w+)\}", path):
        value = rest.pop(name, None)
        if value is None:
            raise ValueError(f"this endpoint needs {name}" + (f": one of {', '.join(choices[name])}" if choices and name in choices else ""))
        value = str(value)
        if not PATH_VALUE.match(value) or ".." in value:
            raise ValueError(f"{name} is not a plain value")
        if choices and name in choices and value not in choices[name]:
            raise ValueError(f"{name} must be one of: {', '.join(choices[name])}")
        path = path.replace("{" + name + "}", value)
    return path, rest


def trim(data: Any, depth: int = 0) -> Tuple[Any, bool]:
    """The answer cut to what is worth reading: long lists, long texts and binary blobs; whether anything was cut."""
    cut = False
    if isinstance(data, dict):
        out = {}
        for k, v in data.items():
            if isinstance(v, str) and len(v) > 2000 and re.fullmatch(r"[A-Za-z0-9+/=\s]+", v[:2000]):
                out[k], cut = "(binary data left out)", True
                continue
            out[k], c = trim(v, depth + 1)
            cut = cut or c
        return out, cut
    if isinstance(data, list):
        items = []
        for v in data[:MAX_ITEMS]:
            item, c = trim(v, depth + 1)
            items.append(item)
            cut = cut or c
        if len(data) > MAX_ITEMS:
            items.append({"_more": len(data) - MAX_ITEMS})
            cut = True
        return items, cut
    if isinstance(data, str) and len(data) > MAX_STR:
        return data[:MAX_STR] + "…", True
    return data, False


def _fit(data: Any) -> Tuple[Any, bool]:
    """Within MAX_CHARS as the model reads it: halve the lists until it fits."""
    text = json.dumps(data, ensure_ascii=False, default=str)
    if len(text) <= MAX_CHARS:
        return data, False
    keep = MAX_ITEMS
    while keep > 1:
        keep //= 2

        def shrink(x: Any) -> Any:
            if isinstance(x, list):
                return [shrink(v) for v in x[:keep]] + ([{"_more": len(x) - keep}] if len(x) > keep else [])
            if isinstance(x, dict):
                return {k: shrink(v) for k, v in x.items()}
            return x
        small = shrink(data)
        if len(json.dumps(small, ensure_ascii=False, default=str)) <= MAX_CHARS:
            return small, True
    return {"_too_big": "the answer is too big to read: ask with filters or a smaller limit"}, True


def run(system: str, endpoints: List[Dict[str, Any]], fetch: Callable[[str, str, Dict[str, Any]], Any],
        endpoint: Optional[str], params: Optional[Dict[str, Any]], mode: str) -> Dict[str, Any]:
    """One explore call. `fetch(method, path, params)` is the connector's own API call (GET: params in the query; a read
    POST: params as the JSON body); it raises on errors, which the connector turns into {"error"} as for any tool."""
    _check(endpoints)
    if mode == "mock":
        return {"error": f"{system} is in demo mode: there is nothing of the company's to explore yet (connect it first)"}
    if not endpoint:
        return catalog(system, endpoints)
    entry = next((e for e in endpoints if e["id"] == endpoint), None)
    if entry is None:
        return {"error": f"no endpoint '{endpoint}' here; these can be read: {', '.join(e['id'] for e in endpoints)}"}
    if params is not None and not isinstance(params, dict):
        return {"error": "params must be an object of names and values"}
    try:
        path, rest = _fill(entry["path"], dict(params or {}), entry.get("choices"))
    except ValueError as exc:
        return {"error": str(exc)}
    data = fetch(str(entry.get("method", "GET")).upper(), path, rest)
    if isinstance(data, dict) and data.get("error") and len(data) <= 3:
        return data
    trimmed, cut = trim(redact(data))
    trimmed, cut2 = _fit(trimmed)
    answer = {"system": system, "endpoint": endpoint, "data": trimmed}
    if cut or cut2:
        answer["cut"] = "the answer was shortened: ask for fewer rows (filters, dates, a smaller limit) or the next page"
    return answer
