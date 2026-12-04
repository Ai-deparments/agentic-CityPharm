"""The Marketing pages' tables (docs/marketing.md → Marketing pages): what the runtime last read from each brand's
Instagram account. A brand is its name as META_BRANDS writes it ("" for a company with one account)."""

from __future__ import annotations

from django.db import models
from django.db.models import Q

from agentco.apps.core.db import length_at_most, length_between

from .managers import (MarketingAdDayManager, MarketingCampaignManager, MarketingDayManager, MarketingPostManager,
                       MarketingRivalManager, MarketingStoryManager, MarketingSyncManager, MarketingThreadManager)


class MarketingDay(models.Model):
    """One brand's account on one day of the company's clock, as last read that day: followers, the last 24 hours'
    numbers as Instagram counts them, and who the followers are."""
    id = models.BigAutoField(primary_key=True)
    brand = models.TextField(blank=True, default="")
    account = models.TextField(blank=True, default="")               # @username
    day = models.DateField()
    followers = models.IntegerField(null=True, blank=True)
    posts_total = models.IntegerField(null=True, blank=True)
    reach = models.IntegerField(null=True, blank=True)               # that day (a past day), the last 24 hours (today)
    new_followers = models.IntegerField(null=True, blank=True)       # followers gained that day (Instagram: 30 days)
    totals = models.JSONField(null=True, blank=True)                 # {profile_views, …, reach_30d, views_30d, …}
    audience = models.JSONField(null=True, blank=True)               # {age, gender, city: [[name, %]]}
    read_at = models.DateTimeField()

    objects = MarketingDayManager()

    class Meta:
        db_table = "marketing_days"
        constraints = [
            models.UniqueConstraint(fields=["brand", "day"], name="marketing_days_brand_day_key"),
            models.CheckConstraint(condition=length_at_most("brand", 60), name="marketing_days_brand_check"),
            models.CheckConstraint(condition=length_at_most("account", 100), name="marketing_days_account_check"),
        ]
        indexes = [models.Index(fields=["day"], name="marketing_days_day")]

    def __str__(self) -> str:
        return f"{self.brand or '-'} {self.day}"


class MarketingPost(models.Model):
    """One of a brand's recent posts or reels with its numbers, as last read."""
    id = models.BigAutoField(primary_key=True)
    brand = models.TextField(blank=True, default="")
    media_id = models.TextField()
    posted_at = models.DateTimeField()
    kind = models.TextField()                                         # reel | photo | carousel | video
    caption = models.TextField(blank=True, default="")
    link = models.TextField(null=True, blank=True)
    reach = models.IntegerField(default=0)
    views = models.IntegerField(default=0)
    likes = models.IntegerField(default=0)
    comments = models.IntegerField(default=0)
    shares = models.IntegerField(default=0)
    saves = models.IntegerField(default=0)
    watch_s = models.FloatField(null=True, blank=True)               # a reel's average watch time
    score = models.FloatField(default=0)                              # shares ×4, saves ×3, comments ×2, likes, per 100 reached
    read_at = models.DateTimeField()

    objects = MarketingPostManager()

    class Meta:
        db_table = "marketing_posts"
        constraints = [
            models.UniqueConstraint(fields=["brand", "media_id"], name="marketing_posts_brand_media_key"),
            models.CheckConstraint(condition=length_at_most("brand", 60), name="marketing_posts_brand_check"),
            models.CheckConstraint(condition=length_between("media_id", 1, 40), name="marketing_posts_media_check"),
            models.CheckConstraint(condition=length_between("kind", 1, 20), name="marketing_posts_kind_check"),
            models.CheckConstraint(condition=length_at_most("caption", 300), name="marketing_posts_caption_check"),
            models.CheckConstraint(condition=Q(link__isnull=True) | length_at_most("link", 300),
                                   name="marketing_posts_link_check"),
        ]
        indexes = [models.Index(fields=["brand", "posted_at"], name="marketing_posts_brand_posted")]

    def __str__(self) -> str:
        return f"{self.brand or '-'} {self.media_id}"


class MarketingStory(models.Model):
    """One of a brand's stories with its numbers as last read while it was up: Instagram keeps a story and its numbers
    only for its 24 hours, so the hourly read is what keeps the stories of the weeks before."""
    id = models.BigAutoField(primary_key=True)
    brand = models.TextField(blank=True, default="")
    media_id = models.TextField()
    posted_at = models.DateTimeField()
    kind = models.TextField()                                         # photo | video
    link = models.TextField(null=True, blank=True)
    reach = models.IntegerField(default=0)
    views = models.IntegerField(default=0)
    replies = models.IntegerField(default=0)
    shares = models.IntegerField(default=0)
    follows = models.IntegerField(default=0)
    profile_visits = models.IntegerField(default=0)
    link_clicks = models.IntegerField(default=0)
    navigation = models.JSONField(null=True, blank=True)             # {taps_forward, taps_back, exits, next_account}
    read_at = models.DateTimeField()

    objects = MarketingStoryManager()

    class Meta:
        db_table = "marketing_stories"
        constraints = [
            models.UniqueConstraint(fields=["brand", "media_id"], name="marketing_stories_brand_media_key"),
            models.CheckConstraint(condition=length_at_most("brand", 60), name="marketing_stories_brand_check"),
            models.CheckConstraint(condition=length_between("media_id", 1, 40), name="marketing_stories_media_check"),
            models.CheckConstraint(condition=length_between("kind", 1, 20), name="marketing_stories_kind_check"),
            models.CheckConstraint(condition=Q(link__isnull=True) | length_at_most("link", 300),
                                   name="marketing_stories_link_check"),
        ]
        indexes = [models.Index(fields=["brand", "posted_at"], name="marketing_stories_brand_posted")]

    def __str__(self) -> str:
        return f"{self.brand or '-'} {self.media_id}"


class MarketingThread(models.Model):
    """One Instagram Direct conversation as last read: its last messages, who wrote each (customer or company), whether
    the customer waits and whether Instagram's 24-hour reply window is open. `ref` is an opaque hash of Meta's
    conversation id; the customer is never named."""
    id = models.BigAutoField(primary_key=True)
    brand = models.TextField(blank=True, default="")
    ref = models.TextField()
    last_at = models.DateTimeField()
    waiting = models.BooleanField(default=False)
    window_open = models.BooleanField(default=False)
    messages = models.JSONField(default=list)                         # [{from: customer|company, at, text}]
    read_at = models.DateTimeField()

    objects = MarketingThreadManager()

    class Meta:
        db_table = "marketing_threads"
        constraints = [
            models.UniqueConstraint(fields=["brand", "ref"], name="marketing_threads_brand_ref_key"),
            models.CheckConstraint(condition=length_at_most("brand", 60), name="marketing_threads_brand_check"),
            models.CheckConstraint(condition=length_between("ref", 1, 40), name="marketing_threads_ref_check"),
        ]
        indexes = [models.Index(fields=["last_at"], name="marketing_threads_last")]

    def __str__(self) -> str:
        return f"{self.brand or '-'} {self.ref}"


class MarketingRival(models.Model):
    """A competitor's public account as last read for one brand (Instagram business discovery: followers and its
    posts' likes and comments; their reach and views Instagram does not give)."""
    id = models.BigAutoField(primary_key=True)
    brand = models.TextField(blank=True, default="")
    username = models.TextField()
    followers = models.IntegerField(null=True, blank=True)
    posts_total = models.IntegerField(null=True, blank=True)
    posts = models.JSONField(default=list)                           # [{date, type, caption, likes, comments, link}]
    error = models.TextField(null=True, blank=True)                  # why it could not be read, a sentence
    read_at = models.DateTimeField()

    objects = MarketingRivalManager()

    class Meta:
        db_table = "marketing_rivals"
        constraints = [
            models.UniqueConstraint(fields=["brand", "username"], name="marketing_rivals_brand_user_key"),
            models.CheckConstraint(condition=length_at_most("brand", 60), name="marketing_rivals_brand_check"),
            models.CheckConstraint(condition=length_between("username", 1, 40), name="marketing_rivals_user_check"),
            models.CheckConstraint(condition=Q(error__isnull=True) | length_at_most("error", 300),
                                   name="marketing_rivals_error_check"),
        ]

    def __str__(self) -> str:
        return f"{self.brand or '-'} @{self.username}"


class MarketingAdDay(models.Model):
    """One brand's ad account on one day (the account's own clock), as Meta counts it: spend, impressions, clicks, the
    people the ads brought (leads, Direct/Messenger conversations started) and 3-second video views."""
    id = models.BigAutoField(primary_key=True)
    brand = models.TextField(blank=True, default="")
    day = models.DateField()
    currency = models.TextField()
    spend = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    impressions = models.IntegerField(default=0)
    clicks = models.IntegerField(default=0)
    leads = models.IntegerField(default=0)
    conversations = models.IntegerField(default=0)
    video_views = models.IntegerField(default=0)
    read_at = models.DateTimeField()

    objects = MarketingAdDayManager()

    class Meta:
        db_table = "marketing_ad_days"
        constraints = [
            models.UniqueConstraint(fields=["brand", "day"], name="marketing_ad_days_brand_day_key"),
            models.CheckConstraint(condition=length_at_most("brand", 60), name="marketing_ad_days_brand_check"),
            models.CheckConstraint(condition=length_between("currency", 1, 10), name="marketing_ad_days_currency_check"),
        ]

    def __str__(self) -> str:
        return f"{self.brand or '-'} {self.day}"


class MarketingCampaign(models.Model):
    """One campaign of a brand's ad account as last read: its settings and its numbers over the window read (`days`),
    the result its goal counts, the people it brought and the connector's warnings. A campaign the account no longer
    lists is dropped at the next read."""
    id = models.BigAutoField(primary_key=True)
    brand = models.TextField(blank=True, default="")
    campaign_id = models.TextField()
    name = models.TextField(blank=True, default="")
    status = models.TextField(blank=True, default="")
    goal = models.TextField(blank=True, default="")
    result_type = models.TextField(blank=True, default="")
    currency = models.TextField()
    daily_budget = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    ends = models.DateField(null=True, blank=True)
    days = models.IntegerField()
    spend = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    impressions = models.IntegerField(default=0)
    reach = models.IntegerField(default=0)
    clicks = models.IntegerField(default=0)
    frequency = models.FloatField(null=True, blank=True)
    ctr_pct = models.FloatField(null=True, blank=True)
    results = models.IntegerField(default=0)
    leads = models.IntegerField(default=0)
    conversations = models.IntegerField(default=0)
    video_views = models.IntegerField(default=0)
    warnings = models.JSONField(default=list)
    read_at = models.DateTimeField()

    objects = MarketingCampaignManager()

    class Meta:
        db_table = "marketing_campaigns"
        constraints = [
            models.UniqueConstraint(fields=["brand", "campaign_id"], name="marketing_campaigns_brand_campaign_key"),
            models.CheckConstraint(condition=length_at_most("brand", 60), name="marketing_campaigns_brand_check"),
            models.CheckConstraint(condition=length_between("campaign_id", 1, 40), name="marketing_campaigns_id_check"),
            models.CheckConstraint(condition=length_at_most("name", 200), name="marketing_campaigns_name_check"),
            models.CheckConstraint(condition=length_at_most("status", 40), name="marketing_campaigns_status_check"),
            models.CheckConstraint(condition=length_at_most("goal", 40), name="marketing_campaigns_goal_check"),
            models.CheckConstraint(condition=length_at_most("result_type", 60), name="marketing_campaigns_result_check"),
            models.CheckConstraint(condition=length_between("currency", 1, 10), name="marketing_campaigns_currency_check"),
        ]

    def __str__(self) -> str:
        return f"{self.brand or '-'} {self.campaign_id}"


class MarketingSync(models.Model):
    """How the last read of a source went: one row per source ("instagram", "meta_ads")."""
    id = models.BigAutoField(primary_key=True)
    source = models.TextField()
    last_run_at = models.DateTimeField(null=True, blank=True)
    last_ok_at = models.DateTimeField(null=True, blank=True)
    ok = models.BooleanField(null=True, blank=True)
    error = models.TextField(null=True, blank=True)                  # a sentence, never a key
    counts = models.JSONField(null=True, blank=True)                 # {brands, days, posts, threads, failed: [brand…]}

    objects = MarketingSyncManager()

    class Meta:
        db_table = "marketing_sync"
        constraints = [
            models.UniqueConstraint(fields=["source"], name="marketing_sync_source_key"),
            models.CheckConstraint(condition=length_between("source", 1, 40), name="marketing_sync_source_check"),
            models.CheckConstraint(condition=Q(error__isnull=True) | length_at_most("error", 300),
                                   name="marketing_sync_error_check"),
        ]

    def __str__(self) -> str:
        return self.source
