"""Every query on the business page's tables (docs/business-home.md). Rows go out as dicts."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any, Dict, Iterable, List, Optional

from django.db import models
from django.db.models.functions import Now

COLUMNS = ("block", "at", "value", "breakdown", "error", "close_of")


class PulseReadingManager(models.Manager):
    def record(self, block: str, at: datetime, value: Any = None, breakdown: Any = None, error: Optional[str] = None,
               close_of: Optional[date] = None) -> int:
        row = self.create(block=block, at=at, value=value, breakdown=breakdown,
                          error=(str(error)[:300] if error is not None else None), close_of=close_of)
        return row.id

    def latest(self, blocks: Iterable[str]) -> Dict[str, Dict[str, Any]]:
        """Each block's last reading (closes left out); when it failed, `last_good`: the last value and its time."""
        out: Dict[str, Dict[str, Any]] = {}
        for block in dict.fromkeys(blocks):
            row = self.filter(block=block, close_of__isnull=True).order_by("-at", "-id").values(*COLUMNS).first()
            if row is None:
                continue
            if row["error"] is not None:
                good = self.filter(block=block, close_of__isnull=True, error__isnull=True) \
                    .order_by("-at", "-id").values("value", "at", "breakdown").first()
                row["last_good"] = good
            out[block] = row
        return out

    def nearest(self, block: str, at: datetime, within: timedelta) -> Optional[Dict[str, Any]]:
        """The good reading nearest to `at`, no further than `within` from it (None: nothing to compare with)."""
        near = self.filter(block=block, close_of__isnull=True, error__isnull=True, at__gte=at - within, at__lte=at + within)
        rows = list(near.values(*COLUMNS))
        return min(rows, key=lambda r: abs((r["at"] - at).total_seconds())) if rows else None

    def last_between(self, block: str, start: datetime, end: datetime) -> Optional[Dict[str, Any]]:
        """The last good reading from `start` until before `end` (yesterday's close of a block asked without a date)."""
        return (self.filter(block=block, close_of__isnull=True, error__isnull=True, at__gte=start, at__lt=end)
                .order_by("-at", "-id").values(*COLUMNS).first())

    def has_close(self, block: str, day: date) -> bool:
        return self.filter(block=block, close_of=day).exists()

    def day(self, block: str, start: datetime, end: datetime) -> List[Dict[str, Any]]:
        return list(self.filter(block=block, close_of__isnull=True, error__isnull=True, at__gte=start, at__lt=end)
                    .order_by("at").values("at", "value"))

    def closes(self, block: str, since: date) -> List[Dict[str, Any]]:
        """Whole days' closing numbers from `since` on, oldest first."""
        return list(self.filter(block=block, close_of__gte=since, error__isnull=True)
                    .order_by("close_of").values("close_of", "value"))

    def purge(self, before: datetime) -> int:
        return self.filter(at__lt=before).delete()[0]


class PulseLayoutManager(models.Manager):
    def of(self, user_id: int) -> Optional[List[Dict[str, Any]]]:
        row = self.filter(user_id=user_id).values("blocks").first()
        return row["blocks"] if row else None

    def save(self, user_id: int, blocks: List[Dict[str, Any]]) -> None:
        self.update_or_create(user_id=user_id, defaults={"blocks": blocks, "changed_at": Now()})
