"""Small database helpers for the apps:

- the CHECK constraints models declare (Meta.constraints): the rules the database enforces, written next to the fields
  they guard, so a developer reads them in models.py and Django's validation knows them too;
- raw SQL for the queries the ORM cannot write as well (managers.py): `fetch`, `fetch_one`, `run`, with rows as dicts
  (column → value), on the connection a manager was given (`using`). The ORM is for the rest.
"""

from __future__ import annotations

import json
from typing import Any, Dict, List, Optional, Sequence

from django.db import connections
from django.db.models import Q
from django.db.models.functions import Length
from django.db.models.lookups import Exact, GreaterThanOrEqual, LessThanOrEqual


def length_between(field: str, low: int, high: int) -> Q:
    """length(field) BETWEEN low AND high."""
    return Q(GreaterThanOrEqual(Length(field), low)) & Q(LessThanOrEqual(Length(field), high))


def length_at_most(field: str, high: int) -> Q:
    """length(field) <= high."""
    return Q(LessThanOrEqual(Length(field), high))


def length_is(field: str, size: int) -> Q:
    """length(field) = size."""
    return Q(Exact(Length(field), size))


def null_or(field: str, condition: Q) -> Q:
    """field IS NULL OR condition."""
    return Q(**{f"{field}__isnull": True}) | condition


def same(a: Q, b: Q) -> Q:
    """(a) = (b): both true or both false (a CHECK like `(kind = 'member') = (member_name IS NOT NULL)`)."""
    return (a & b) | (~a & ~b)


JSON_TYPES = (114, 3802)        # json, jsonb: Django has psycopg return them as text (its JSONField decodes them)


class TextFallbackEncoder(json.JSONEncoder):
    """JSON for values a tool may hand back in-process (a Path, a date): written as their text, as the runtime always
    wrote them, instead of refusing to store the record."""

    def default(self, o: Any) -> Any:
        return str(o)


def rows(cursor: Any) -> List[Dict[str, Any]]:
    """A cursor's rows as dicts (column → value), JSON columns decoded as everywhere else in the platform."""
    if cursor.description is None:
        return []
    names = [c.name for c in cursor.description]
    decode = [i for i, c in enumerate(cursor.description) if c.type_code in JSON_TYPES]
    out = []
    for r in cursor.fetchall():
        if decode:
            r = list(r)
            for i in decode:
                if isinstance(r[i], str):
                    r[i] = json.loads(r[i])
        out.append(dict(zip(names, r)))
    return out


def fetch(using: str, sql: str, args: Sequence[Any] = ()) -> List[Dict[str, Any]]:
    """Run one statement (%s placeholders) on the `using` database; its rows."""
    with connections[using].cursor() as cursor:
        cursor.execute(sql, list(args) if args else None)
        return rows(cursor)


def fetch_one(using: str, sql: str, args: Sequence[Any] = ()) -> Optional[Dict[str, Any]]:
    found = fetch(using, sql, args)
    return found[0] if found else None


def run(using: str, sql: str, args: Sequence[Any] = ()) -> int:
    """Run one statement; how many rows it changed."""
    with connections[using].cursor() as cursor:
        cursor.execute(sql, list(args) if args else None)
        return max(cursor.rowcount, 0)


def has_table(using: str, name: str) -> bool:
    """Whether the database has this table yet (a database read as it is, before its first start)."""
    return bool(fetch_one(using, "SELECT to_regclass(%s) IS NOT NULL AS ok", (name,))["ok"])
