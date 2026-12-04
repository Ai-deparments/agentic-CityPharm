"""Where an HR row came from — Odoo or a person's hand — and which of its fields Odoo owns (02.12: «наш HR берёт инфу из
Odoo, а добавленное вручную помечается»).

A row is "from Odoo" when it has an ExternalRef (source "odoo") of one of its kind's Odoo models; otherwise it was added
by hand. The sync (odoo.py) keeps in the ref's `data.owned` the fields Odoo gave a value at the last sync, as the API's
own keys: those are not edited here (`guard` refuses with code `odoo.owned`, the page shows them closed with «Odoo’da
oʻzgartiriladi»), the rest stays ours. `data.archived`: archived (or gone) in Odoo — the row is kept, only marked.

Every answer that lists rows asks `marks(kind, ids)` once (one query), never per row.
"""

from __future__ import annotations

from typing import Any, Dict, Iterable, List, Optional

from hrapp.apps.hr.access import HrError

from .models import ExternalRef

SOURCE = "odoo"
KINDS: Dict[str, tuple] = {
    "employee": ("hr.employee",),
    "department": ("hr.department",),
    "office": ("hr.work.location", "res.company"),
    "job_title": ("hr.job", "hr.employee.job_title"),
    "leave_type": ("hr.leave.type",),
    "leave": ("hr.leave",),
}
ALL = "*"                       # data.owned == ["*"]: every field (a leave from Odoo is Odoo's whole)
MANUAL = {"source": "manual", "locked": [], "odooArchived": False}


def refs(kind: str, ids: Iterable[int]) -> Dict[int, ExternalRef]:
    ids = [int(i) for i in ids if i is not None]
    if not ids:
        return {}
    out: Dict[int, ExternalRef] = {}
    for r in ExternalRef.objects.filter(source=SOURCE, model__in=KINDS[kind], object_id__in=ids).order_by("id"):
        out.setdefault(int(r.object_id), r)
    return out


def mark_of(ref: Optional[ExternalRef]) -> Dict[str, Any]:
    if ref is None:
        return dict(MANUAL)
    data = ref.data or {}
    return {"source": "odoo", "locked": list(data.get("owned") or []), "odooArchived": bool(data.get("archived")),
            "odooAt": ref.synced_at.isoformat() if ref.synced_at else None}


def marks(kind: str, ids: Iterable[int]) -> Dict[int, Dict[str, Any]]:
    """{row id: {"source": "odoo"|"manual", "locked": [api keys], "odooArchived": bool}} for every id given."""
    ids = [int(i) for i in ids if i is not None]
    found = refs(kind, ids)
    return {i: mark_of(found.get(i)) for i in ids}


def mark(kind: str, row_id: Optional[int]) -> Dict[str, Any]:
    return marks(kind, [row_id]).get(int(row_id), dict(MANUAL)) if row_id is not None else dict(MANUAL)


def linked_ids(kind: str) -> List[int]:
    return list(ExternalRef.objects.filter(source=SOURCE, model__in=KINDS[kind]).values_list("object_id", flat=True))


def owned(kind: str, row_id: Optional[int]) -> set:
    if row_id is None:
        return set()
    ref = refs(kind, [row_id]).get(int(row_id))
    return set((ref.data or {}).get("owned") or []) if ref is not None else set()


def guard(kind: str, row_id: Optional[int], keys: Iterable[str]) -> None:
    """Refuses (409 odoo.owned) when any of `keys` is a field Odoo owns on this row — before anything is written."""
    have = owned(kind, row_id)
    if not have:
        return
    hit = sorted(have if ALL in have else set(keys) & have)
    if hit:
        raise HrError("Odoo’dan keladi, Odoo’da oʻzgartiriladi / приходит из Odoo, меняется в Odoo: " + ", ".join(hit),
                      "odoo.owned", 409, {k: "odoo" for k in hit})


def guard_delete(kind: str, row_id: Optional[int]) -> None:
    """A live row from Odoo is not removed here: the next sync would bring it back — archive it in Odoo. One archived
    (or gone) in Odoo may go: that is the person's decision, the sync never makes it again."""
    ref = refs(kind, [row_id]).get(int(row_id)) if row_id is not None else None
    if ref is not None and not (ref.data or {}).get("archived"):
        raise HrError("Odoo’dan keladi: Odoo’da arxivlang / приходит из Odoo: архивируйте в Odoo", "odoo.owned", 409)
