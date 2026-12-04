"""Every query on the Marketing pages' tables (agentco/apps/marketing/models.py). Small tables (a row per brand and day,
a few dozen posts and conversations per brand): the ORM is enough."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Dict, Iterable, List, Optional

from django.db import models
from django.db.models import Count, Q

DAY_FIELDS = ("brand", "account", "day", "followers", "posts_total", "reach", "new_followers", "totals", "audience",
              "read_at")
SERIES_FIELDS = ("reach", "new_followers", "read_at")
POST_FIELDS = ("brand", "media_id", "posted_at", "kind", "caption", "link", "reach", "views", "likes", "comments",
               "shares", "saves", "watch_s", "score", "read_at")
THREAD_FIELDS = ("brand", "ref", "last_at", "waiting", "window_open", "messages", "read_at")
STORY_FIELDS = ("brand", "media_id", "posted_at", "kind", "link", "reach", "views", "replies", "shares", "follows",
                "profile_visits", "link_clicks", "navigation", "read_at")


class MarketingDayManager(models.Manager):
    def put(self, rows: Iterable[Dict[str, Any]]) -> int:
        objs = [self.model(**{k: r.get(k) for k in DAY_FIELDS if k in r}) for r in rows]
        if objs:
            self.bulk_create(objs, update_conflicts=True, unique_fields=["brand", "day"],
                             update_fields=[f for f in DAY_FIELDS if f not in ("brand", "day")])
        return len(objs)

    def put_series(self, rows: Iterable[Dict[str, Any]]) -> int:
        """Past days from Instagram's day-by-day numbers: their reach and new followers only (a day's own reading, its
        followers and audience, stays as it was)."""
        objs = [self.model(**{k: r.get(k) for k in DAY_FIELDS if k in r}) for r in rows]
        if objs:
            self.bulk_create(objs, update_conflicts=True, unique_fields=["brand", "day"], update_fields=list(SERIES_FIELDS))
        return len(objs)

    def days(self, start: date, end: date, brand: Optional[str] = None) -> List[Dict[str, Any]]:
        qs = self.filter(day__gte=start, day__lte=end)
        if brand is not None:
            qs = qs.filter(brand=brand)
        return list(qs.order_by("day", "brand").values("brand", "day", "followers", "reach", "new_followers", "totals"))

    def history(self, brand: str) -> List[Dict[str, Any]]:
        """Every kept day of a brand, oldest first."""
        return list(self.filter(brand=brand).order_by("day").values("day", "followers", "reach", "new_followers"))

    def latest(self) -> List[Dict[str, Any]]:
        """Each brand's newest day."""
        return list(self.order_by("brand", "-day").distinct("brand").values(*DAY_FIELDS))


class MarketingPostManager(models.Manager):
    def put(self, rows: Iterable[Dict[str, Any]]) -> int:
        objs = [self.model(**{k: r.get(k) for k in POST_FIELDS if k in r}) for r in rows]
        if objs:
            self.bulk_create(objs, update_conflicts=True, unique_fields=["brand", "media_id"],
                             update_fields=[f for f in POST_FIELDS if f not in ("brand", "media_id")])
        return len(objs)

    def top(self, since: datetime, until: datetime, brand: Optional[str] = None, limit: int = 12,
            min_reach: int = 100) -> List[Dict[str, Any]]:
        """The posts people loved most: ranked by score among those that reached `min_reach` people (a score per 100
        reached says little of a post six people saw), then the others by reach."""
        qs = self.filter(posted_at__gte=since, posted_at__lt=until)
        if brand is not None:
            qs = qs.filter(brand=brand)
        ranked = list(qs.filter(reach__gte=min_reach).order_by("-score", "-reach").values(*POST_FIELDS)[:limit])
        if len(ranked) < limit:
            ranked += list(qs.filter(reach__lt=min_reach).order_by("-reach", "-score").values(*POST_FIELDS)[:limit - len(ranked)])
        return ranked

    def of_brand(self, brand: str, limit: int = 200) -> List[Dict[str, Any]]:
        """A brand's kept posts, oldest first (the newest `limit`)."""
        rows = list(self.filter(brand=brand).order_by("-posted_at").values(*POST_FIELDS)[:limit])
        return rows[::-1]

    def counts(self, since: datetime, until: datetime) -> Dict[str, int]:
        rows = self.filter(posted_at__gte=since, posted_at__lt=until).values("brand").annotate(n=Count("id"))
        return {r["brand"]: r["n"] for r in rows}

    def find(self, shortcode: str = "", media_id: str = "") -> Optional[Dict[str, Any]]:
        """One of our kept posts by its link's shortcode (…/p/<code>/, …/reel/<code>/) or its media id: what a customer
        who sent it is asking about (the seller desk)."""
        if media_id:
            row = self.filter(media_id=media_id).values(*POST_FIELDS).first()
            if row:
                return row
        if shortcode:
            return (self.filter(Q(link__contains=f"/p/{shortcode}") | Q(link__contains=f"/reel/{shortcode}")
                                | Q(link__contains=f"/reels/{shortcode}") | Q(link__contains=f"/tv/{shortcode}"))
                    .order_by("-posted_at").values(*POST_FIELDS).first())
        return None


class MarketingStoryManager(models.Manager):
    def put(self, rows: Iterable[Dict[str, Any]]) -> int:
        """Each story's newest numbers: read every hour while it is up, the last reading stays."""
        objs = [self.model(**{k: r.get(k) for k in STORY_FIELDS if k in r}) for r in rows]
        if objs:
            self.bulk_create(objs, update_conflicts=True, unique_fields=["brand", "media_id"],
                             update_fields=[f for f in STORY_FIELDS if f not in ("brand", "media_id")])
        return len(objs)

    def of_brand(self, brand: str, since: datetime, limit: int = 60) -> List[Dict[str, Any]]:
        """A brand's kept stories posted since then, newest first."""
        return list(self.filter(brand=brand, posted_at__gte=since).order_by("-posted_at").values(*STORY_FIELDS)[:limit])


class MarketingThreadManager(models.Manager):
    def put(self, rows: Iterable[Dict[str, Any]]) -> int:
        objs = [self.model(**{k: r.get(k) for k in THREAD_FIELDS if k in r}) for r in rows]
        if objs:
            self.bulk_create(objs, update_conflicts=True, unique_fields=["brand", "ref"],
                             update_fields=[f for f in THREAD_FIELDS if f not in ("brand", "ref")])
        return len(objs)

    def listing(self, since: datetime, brand: Optional[str] = None, waiting: bool = False,
                limit: int = 200) -> List[Dict[str, Any]]:
        qs = self.filter(last_at__gte=since)
        if brand is not None:
            qs = qs.filter(brand=brand)
        if waiting:
            qs = qs.filter(waiting=True)
        return list(qs.order_by("-waiting", "-last_at").values("brand", "ref", "last_at", "waiting", "window_open",
                                                               "messages")[:limit])

    def by_brand(self, since: datetime) -> List[Dict[str, Any]]:
        rows = (self.filter(last_at__gte=since).values("brand")       # aliases apart from the fields they count
                .annotate(n_threads=Count("id"), n_waiting=Count("id", filter=Q(waiting=True)),
                          n_open=Count("id", filter=Q(waiting=True, window_open=True)))
                .order_by("brand"))
        return [{"brand": r["brand"], "threads": r["n_threads"], "waiting": r["n_waiting"], "window_open": r["n_open"]}
                for r in rows]


RIVAL_FIELDS = ("brand", "username", "followers", "posts_total", "posts", "error", "read_at")


class MarketingRivalManager(models.Manager):
    def put(self, rows: Iterable[Dict[str, Any]]) -> int:
        objs = [self.model(**{k: r.get(k) for k in RIVAL_FIELDS if k in r}) for r in rows]
        if objs:
            self.bulk_create(objs, update_conflicts=True, unique_fields=["brand", "username"],
                             update_fields=[f for f in RIVAL_FIELDS if f not in ("brand", "username")])
        return len(objs)

    def read_since(self, brand: str, since: datetime) -> List[str]:
        """The competitors of a brand read (well) since then: not read again before a day has passed."""
        return list(self.filter(brand=brand, read_at__gte=since, error__isnull=True).values_list("username", flat=True))

    def of_brand(self, brand: str) -> List[Dict[str, Any]]:
        return list(self.filter(brand=brand).order_by("-followers", "username").values(*RIVAL_FIELDS))


AD_DAY_FIELDS = ("brand", "day", "currency", "spend", "impressions", "clicks", "leads", "conversations", "video_views",
                 "read_at")
CAMPAIGN_FIELDS = ("brand", "campaign_id", "name", "status", "goal", "result_type", "currency", "daily_budget", "ends", "days",
                   "spend", "impressions", "reach", "clicks", "frequency", "ctr_pct", "results", "leads", "conversations",
                   "video_views", "warnings", "read_at")


class MarketingAdDayManager(models.Manager):
    def put(self, rows: Iterable[Dict[str, Any]]) -> int:
        objs = [self.model(**{k: r.get(k) for k in AD_DAY_FIELDS if k in r}) for r in rows]
        if objs:
            self.bulk_create(objs, update_conflicts=True, unique_fields=["brand", "day"],
                             update_fields=[f for f in AD_DAY_FIELDS if f not in ("brand", "day")])
        return len(objs)

    def of_brand(self, brand: str, since: date) -> List[Dict[str, Any]]:
        """A brand's kept days from `since`, oldest first."""
        return list(self.filter(brand=brand, day__gte=since).order_by("day").values(*AD_DAY_FIELDS))

    def kept(self, brand: str, start: date, end: date) -> int:
        """How many of a brand's days from `start` to `end` are kept."""
        return self.filter(brand=brand, day__gte=start, day__lte=end).count()


class MarketingCampaignManager(models.Manager):
    def replace(self, brand: str, rows: List[Dict[str, Any]]) -> int:
        """A brand's campaigns as just read: the others it had are dropped."""
        objs = [self.model(**{k: r.get(k) for k in CAMPAIGN_FIELDS if k in r}) for r in rows]
        self.filter(brand=brand).exclude(campaign_id__in=[o.campaign_id for o in objs]).delete()
        if objs:
            self.bulk_create(objs, update_conflicts=True, unique_fields=["brand", "campaign_id"],
                             update_fields=[f for f in CAMPAIGN_FIELDS if f not in ("brand", "campaign_id")])
        return len(objs)

    def of_brand(self, brand: str) -> List[Dict[str, Any]]:
        """A brand's campaigns, those that spent most first."""
        return list(self.filter(brand=brand).order_by("-spend", "name").values(*CAMPAIGN_FIELDS))


class MarketingSyncManager(models.Manager):
    def state(self, source: str = "instagram") -> Optional[Dict[str, Any]]:
        return self.filter(source=source).values("source", "last_run_at", "last_ok_at", "ok", "error", "counts").first()

    def started(self, source: str, at: datetime) -> None:
        self.update_or_create(source=source, defaults={"last_run_at": at})

    def succeeded(self, source: str, at: datetime, counts: Dict[str, Any]) -> None:
        self.update_or_create(source=source, defaults={"ok": True, "error": None, "last_ok_at": at, "counts": counts})

    def failed(self, source: str, error: str, counts: Optional[Dict[str, Any]] = None) -> None:
        defaults: Dict[str, Any] = {"ok": False, "error": str(error)[:300]}
        if counts is not None:
            defaults["counts"] = counts
        self.update_or_create(source=source, defaults=defaults)
