"""The seller desk's tables (docs/seller-desk.md): the company's customers who write to its seller on Telegram (the
seller's own bot), Instagram Direct (each brand's account) and amoCRM's chats (its Salesbot), every line of every conversation as the customer and
the company saw it (the customer, the AI seller, staff from the page, staff by hand in the Instagram app), the orders,
leads and handoffs the seller saved, what it looked for and what customers asked for that is out of stock or not sold
here, and each channel's switch. Staff read and answer them on the Marketing department's Seller pages."""

from __future__ import annotations

from django.db import models
from django.db.models import Q

from agentco.apps.core.db import length_at_most, length_between, null_or

from .managers import (SellerChannelManager, SellerCustomerManager, SellerDemandManager, SellerDesignManager,
                       SellerMessageManager, SellerOrderManager, SellerSearchManager, SellerSeenManager,
                       SellerSettingManager, SellerTesterManager)

CHANNELS = ("tg", "ig", "amo", "tga")   # amo: amoCRM's chats, through its Salesbot; tga: the company's Telegram account
FORM = "form"                       # a person who filled a Meta instant form (lead ads): a lead, never a chat (forms.py)
CUSTOMER_CHANNELS = CHANNELS + (FORM,)
STAGES = ("new", "need", "offer", "decision", "ordered", "lost")      # the customer card's sales stage
HEATS = ("cold", "warm", "hot")                                          # how interested the customer is
DIRECTIONS = ("in", "out")
AUTHORS = ("customer", "bot", "staff", "staff_app")                      # staff_app: by hand in the Instagram app
KINDS = ("dm", "command", "comment", "comment_reply")
ORDER_KINDS = ("order", "lead", "handoff")
ORDER_STATUSES = ("new", "in_progress", "done", "cancelled")
DELIVERY = ("", "delivery", "pickup")
DEMAND_STATUSES = ("out_of_stock", "not_sold")
SETTINGS = ("test_mode", "lead_notify", "reply_delay")                   # the page's settings (seller_settings)
TEST_SCOPES = ("telegram", "instagram")                                  # whom a tester is: the bot and the account, or Direct


def one_of(field: str, values) -> Q:
    return Q(**{f"{field}__in": list(values)})


class SellerCustomer(models.Model):
    """A customer of one channel account: a Telegram private chat with the seller's bot or with the company's own
    Telegram account (channel "tga", through services/telegram-account), an Instagram user who wrote
    to one brand's account (`brand` as META_BRANDS names it; "" for Telegram, amoCRM and a single account), or an
    amoCRM contact who wrote in one of the chats amoCRM connects. `ref` is the channel's own id (Telegram chat id,
    Instagram-scoped user id, amoCRM contact id). While `paused_until` is ahead, staff answers this
    customer and the seller stays silent; `missed` holds what was written meanwhile, for the seller's next answer."""
    id = models.BigAutoField(primary_key=True)
    channel = models.TextField()
    brand = models.TextField(blank=True, default="")
    ref = models.TextField()
    name = models.TextField(blank=True, default="")
    username = models.TextField(blank=True, default="")
    source = models.TextField(blank=True, default="")                  # ad:<id> · title | link:<ref> | story:<id> | post:<id> | tg:<start> | organic
    paused_until = models.DateTimeField(null=True, blank=True)
    taken_by = models.TextField(null=True, blank=True)                 # the staff member who has the customer
    missed = models.JSONField(default=list)                            # ["Customer: …", "Shop staff: …"]
    stage = models.TextField(null=True, blank=True)
    heat = models.TextField(null=True, blank=True)
    stage_by = models.TextField(null=True, blank=True)
    stage_at = models.DateTimeField(null=True, blank=True)
    # amoCRM: the customer's lead, the evening question that went to them, and their lead closed as not sold when they
    # stayed silent until the next evening (SELLER_EVENING; the owner, 2026-11-14)
    lead = models.TextField(null=True, blank=True)
    nudged_at = models.DateTimeField(null=True, blank=True)
    closed_at = models.DateTimeField(null=True, blank=True)
    # amoCRM: the brand whose account the chat came through, found by the desk from its source (the pages show and
    # filter by it; the owner, 2026-11-14). Never part of the customer's key: `brand` stays "" for amoCRM.
    amo_brand = models.TextField(blank=True, db_default="")          # in the database: the desk's SQL inserts leave it
    created_at = models.DateTimeField()
    updated_at = models.DateTimeField()

    objects = SellerCustomerManager()

    class Meta:
        db_table = "seller_customers"
        constraints = [
            models.UniqueConstraint(fields=["channel", "brand", "ref"], name="seller_customers_channel_ref_key"),
            models.CheckConstraint(condition=one_of("channel", CUSTOMER_CHANNELS),
                                   name="seller_customers_channel_check"),
            models.CheckConstraint(condition=length_at_most("brand", 60), name="seller_customers_brand_check"),
            models.CheckConstraint(condition=length_at_most("amo_brand", 60), name="seller_customers_amo_brand_check"),
            models.CheckConstraint(condition=length_between("ref", 1, 40), name="seller_customers_ref_check"),
            models.CheckConstraint(condition=length_at_most("name", 200), name="seller_customers_name_check"),
            models.CheckConstraint(condition=length_at_most("username", 100), name="seller_customers_username_check"),
            models.CheckConstraint(condition=length_at_most("source", 300), name="seller_customers_source_check"),
            models.CheckConstraint(condition=null_or("taken_by", length_between("taken_by", 1, 80)),
                                   name="seller_customers_taken_check"),
            models.CheckConstraint(condition=null_or("stage", one_of("stage", STAGES)),
                                   name="seller_customers_stage_check"),
            models.CheckConstraint(condition=null_or("heat", one_of("heat", HEATS)), name="seller_customers_heat_check"),
            models.CheckConstraint(condition=null_or("stage_by", length_between("stage_by", 1, 80)),
                                   name="seller_customers_stage_by_check"),
            models.CheckConstraint(condition=null_or("lead", length_between("lead", 1, 40)),
                                   name="seller_customers_lead_check"),
        ]

    def __str__(self) -> str:
        return f"{self.channel}:{self.ref}"


class SellerMessage(models.Model):
    """One line of a conversation: `in` (customer → company) or `out`; author customer / bot (the AI seller) / staff
    (from the page, `staff` names who) / staff_app (by hand in the Instagram app); kind dm / command / comment /
    comment_reply. `error`: the line was not delivered — held (staff had the customer), ai_off, test_mode, or why the
    channel refused it. `mid` is the channel's message id, kept once (channels may deliver an event twice). `media`:
    what the page needs to show a photo, voice or file ([{kind, file_id | url, name, mime}]); tokens never."""
    id = models.BigAutoField(primary_key=True)
    customer = models.ForeignKey(SellerCustomer, on_delete=models.CASCADE, db_column="customer_id",
                                 related_name="messages")
    direction = models.TextField()
    author = models.TextField()
    kind = models.TextField(default="dm")
    text = models.TextField(blank=True, default="")
    mid = models.TextField(null=True, blank=True)
    staff = models.TextField(null=True, blank=True)
    error = models.TextField(null=True, blank=True)
    media = models.JSONField(null=True, blank=True)
    created_at = models.DateTimeField()

    objects = SellerMessageManager()

    class Meta:
        db_table = "seller_messages"
        constraints = [
            models.UniqueConstraint(fields=["mid"], name="seller_messages_mid_key"),
            models.CheckConstraint(condition=one_of("direction", DIRECTIONS), name="seller_messages_direction_check"),
            models.CheckConstraint(condition=one_of("author", AUTHORS), name="seller_messages_author_check"),
            models.CheckConstraint(condition=one_of("kind", KINDS), name="seller_messages_kind_check"),
            models.CheckConstraint(condition=length_at_most("text", 20000), name="seller_messages_text_check"),
            models.CheckConstraint(condition=null_or("mid", length_between("mid", 1, 200)),
                                   name="seller_messages_mid_check"),
            models.CheckConstraint(condition=null_or("staff", length_between("staff", 1, 80)),
                                   name="seller_messages_staff_check"),
            models.CheckConstraint(condition=null_or("error", length_between("error", 1, 500)),
                                   name="seller_messages_error_check"),
        ]
        indexes = [
            models.Index(fields=["customer", "id"], name="seller_messages_customer"),     # a conversation, newest page
            models.Index(fields=["created_at"], name="seller_messages_time"),             # today's numbers
        ]

    def __str__(self) -> str:
        return f"{self.customer_id} {self.direction} {self.author}"


class SellerOrder(models.Model):
    """What the seller saved for a person to act on: a confirmed order, a lead (wants to buy: a phone, or on Telegram
    the chat itself; what they asked and the sum worked out with them; its row in the company's Google Sheet when it
    has one) or a handoff (needs a person). Staff moves it through new → in_progress → done | cancelled."""
    id = models.BigAutoField(primary_key=True)
    customer = models.ForeignKey(SellerCustomer, on_delete=models.CASCADE, db_column="customer_id",
                                 related_name="orders")
    kind = models.TextField()
    summary = models.TextField(blank=True, default="")
    items = models.JSONField(default=list)                             # [{name, quantity, unit, price}]
    name = models.TextField(blank=True, default="")
    phone = models.TextField(blank=True, default="")
    delivery = models.TextField(blank=True, default="")
    address = models.TextField(blank=True, default="")
    source = models.TextField(blank=True, default="")
    link = models.TextField(blank=True, db_default="")                # where it came from, to open: a form lead's ad
    asked = models.TextField(blank=True, db_default="")               # a lead: what the customer asked, in a few words
    amount = models.BigIntegerField(null=True, blank=True)            # a lead: the sum the seller worked out, so'm
    sheet_url = models.TextField(blank=True, db_default="")           # a lead: its row in the company's Google Sheet
    status = models.TextField(default="new")
    handled_by = models.TextField(null=True, blank=True)
    handled_at = models.DateTimeField(null=True, blank=True)
    assigned_to = models.TextField(null=True, blank=True)               # the amoCRM user its task went to (in turn)
    created_at = models.DateTimeField()

    objects = SellerOrderManager()

    class Meta:
        db_table = "seller_orders"
        constraints = [
            models.CheckConstraint(condition=one_of("kind", ORDER_KINDS), name="seller_orders_kind_check"),
            models.CheckConstraint(condition=one_of("status", ORDER_STATUSES), name="seller_orders_status_check"),
            models.CheckConstraint(condition=one_of("delivery", DELIVERY), name="seller_orders_delivery_check"),
            models.CheckConstraint(condition=length_at_most("summary", 2000), name="seller_orders_summary_check"),
            models.CheckConstraint(condition=length_at_most("name", 200), name="seller_orders_name_check"),
            models.CheckConstraint(condition=length_at_most("phone", 40), name="seller_orders_phone_check"),
            models.CheckConstraint(condition=length_at_most("address", 500), name="seller_orders_address_check"),
            models.CheckConstraint(condition=length_at_most("source", 300), name="seller_orders_source_check"),
            models.CheckConstraint(condition=length_at_most("link", 500), name="seller_orders_link_check"),
            models.CheckConstraint(condition=length_at_most("asked", 1000), name="seller_orders_asked_check"),
            models.CheckConstraint(condition=null_or("amount", Q(amount__gte=0)), name="seller_orders_amount_check"),
            models.CheckConstraint(condition=length_at_most("sheet_url", 500), name="seller_orders_sheet_url_check"),
            models.CheckConstraint(condition=null_or("handled_by", length_between("handled_by", 1, 80)),
                                   name="seller_orders_handled_check"),
            models.CheckConstraint(condition=null_or("assigned_to", length_between("assigned_to", 1, 40)),
                                   name="seller_orders_assigned_check"),
        ]
        indexes = [
            models.Index(fields=["customer", "kind", "created_at"], name="seller_orders_customer"),
            models.Index(fields=["kind", "status", "id"], name="seller_orders_kind_status"),   # the Orders page
        ]

    def __str__(self) -> str:
        return f"{self.kind} #{self.id}"


class SellerSearch(models.Model):
    """What the seller looked for while answering (a product, a price) and how many it found (null: the search
    failed)."""
    id = models.BigAutoField(primary_key=True)
    customer = models.ForeignKey(SellerCustomer, on_delete=models.CASCADE, db_column="customer_id",
                                 related_name="searches")
    tool = models.TextField(blank=True, default="")
    query = models.TextField()
    found_count = models.IntegerField(null=True, blank=True)
    created_at = models.DateTimeField()

    objects = SellerSearchManager()

    class Meta:
        db_table = "seller_searches"
        constraints = [
            models.CheckConstraint(condition=length_at_most("tool", 80), name="seller_searches_tool_check"),
            models.CheckConstraint(condition=length_between("query", 1, 500), name="seller_searches_query_check"),
        ]
        indexes = [
            models.Index(fields=["customer", "created_at"], name="seller_searches_customer"),
            models.Index(fields=["created_at"], name="seller_searches_time"),            # the Demand page
        ]


class SellerDemand(models.Model):
    """A product a customer asked for that is out of stock or not sold here; once a day per customer and query."""
    id = models.BigAutoField(primary_key=True)
    customer = models.ForeignKey(SellerCustomer, on_delete=models.CASCADE, db_column="customer_id",
                                 related_name="demand")
    query = models.TextField()
    status = models.TextField()
    product = models.TextField(blank=True, default="")
    created_at = models.DateTimeField()

    objects = SellerDemandManager()

    class Meta:
        db_table = "seller_demand"
        constraints = [
            models.CheckConstraint(condition=one_of("status", DEMAND_STATUSES), name="seller_demand_status_check"),
            models.CheckConstraint(condition=length_between("query", 1, 200), name="seller_demand_query_check"),
            models.CheckConstraint(condition=length_at_most("product", 300), name="seller_demand_product_check"),
        ]
        indexes = [
            models.Index(fields=["customer", "query", "created_at"], name="seller_demand_customer"),
            models.Index(fields=["created_at"], name="seller_demand_time"),              # the Demand page
        ]


class SellerChannel(models.Model):
    """One channel's switch and state: the AI seller answers there unless `ai_off` (then customers' messages still
    arrive and staff answers); Telegram's polling offset."""
    channel = models.TextField(primary_key=True)
    ai_off = models.BooleanField(default=False)
    off_by = models.TextField(null=True, blank=True)
    off_at = models.DateTimeField(null=True, blank=True)
    poll_offset = models.BigIntegerField(null=True, blank=True)

    objects = SellerChannelManager()

    class Meta:
        db_table = "seller_channels"
        constraints = [
            models.CheckConstraint(condition=one_of("channel", CHANNELS), name="seller_channels_channel_check"),
            models.CheckConstraint(condition=null_or("off_by", length_between("off_by", 1, 80)),
                                   name="seller_channels_off_by_check"),
        ]

    def __str__(self) -> str:
        return self.channel


class SellerSeen(models.Model):
    """An event already taken (a Telegram update, an Instagram message or comment): channels may deliver one twice.
    Rows older than a week are dropped by the desk."""
    id = models.BigAutoField(primary_key=True)
    key = models.TextField()
    created_at = models.DateTimeField()

    objects = SellerSeenManager()

    class Meta:
        db_table = "seller_seen"
        constraints = [
            models.UniqueConstraint(fields=["key"], name="seller_seen_key_key"),
            models.CheckConstraint(condition=length_between("key", 1, 200), name="seller_seen_key_check"),
        ]
        indexes = [models.Index(fields=["created_at"], name="seller_seen_time")]           # the weekly drop


class SellerDesign(models.Model):
    """A round of sign designs the seller made for a customer (seller-desk:make_designs; the owner, 2026-11-21): the
    variants (`[{"n", "style", "picture"}]`, pictures kept in the company's seller-pictures folder), shown to the
    customer as one numbered picture (`collage`), and the one they liked (`chosen`, seller-desk:design_chosen), which
    goes with their lead to the managers."""
    id = models.BigAutoField(primary_key=True)
    customer = models.ForeignKey(SellerCustomer, on_delete=models.CASCADE, db_column="customer_id",
                                 related_name="designs")
    text = models.TextField()
    details = models.TextField(blank=True, default="")
    variants = models.JSONField(default=list)
    collage = models.TextField(blank=True, default="")
    chosen = models.SmallIntegerField(null=True, blank=True)
    created_at = models.DateTimeField()
    chosen_at = models.DateTimeField(null=True, blank=True)

    objects = SellerDesignManager()

    class Meta:
        db_table = "seller_designs"
        indexes = [models.Index(fields=["customer", "id"], name="seller_designs_customer")]   # a customer's latest
        constraints = [
            models.CheckConstraint(condition=length_between("text", 1, 200), name="seller_designs_text_check"),
            models.CheckConstraint(condition=null_or("chosen", Q(chosen__gte=1)), name="seller_designs_chosen_check"),
        ]

    def __str__(self) -> str:
        return f"designs #{self.id}"


class SellerSetting(models.Model):
    """A setting staff change on Marketing → Messages, one row each. `test_mode`: only the testers (seller_testers, and
    .env's SELLER_TESTERS) get the seller's answers; once flipped on the page it wins over .env's SELLER_LIVE.
    `lead_notify`: the Telegram account the main bot tells of each new lead, its `value` "<telegram id> <label>"
    (seller 0011; none: the package's `notify`, the owner by default). `reply_delay`: the seconds the desk waits for a
    customer's next message before answering them all (seller 0013; none: .env's SELLER_REPLY_DELAY)."""
    name = models.TextField(primary_key=True)
    active = models.BooleanField()
    value = models.TextField(blank=True, db_default="")
    changed_by = models.TextField()
    changed_at = models.DateTimeField()

    objects = SellerSettingManager()

    class Meta:
        db_table = "seller_settings"
        constraints = [
            models.CheckConstraint(condition=one_of("name", SETTINGS), name="seller_settings_name_check"),
            models.CheckConstraint(condition=length_between("changed_by", 1, 80), name="seller_settings_changed_by_check"),
        ]

    def __str__(self) -> str:
        return self.name


class SellerTester(models.Model):
    """Who gets the seller's answers in test mode, added on the page: on Telegram (the bot and the account) a Telegram
    id or @username, on Instagram an Instagram-scoped id or @username (`who`: digits, or the username in lower case
    without @)."""
    id = models.BigAutoField(primary_key=True)
    scope = models.TextField()
    who = models.TextField()
    added_by = models.TextField()
    added_at = models.DateTimeField()

    objects = SellerTesterManager()

    class Meta:
        db_table = "seller_testers"
        constraints = [
            models.UniqueConstraint(fields=["scope", "who"], name="seller_testers_one_each"),
            models.CheckConstraint(condition=one_of("scope", TEST_SCOPES), name="seller_testers_scope_check"),
            models.CheckConstraint(condition=length_between("who", 1, 80), name="seller_testers_who_check"),
            models.CheckConstraint(condition=length_between("added_by", 1, 80), name="seller_testers_added_by_check"),
        ]

    def __str__(self) -> str:
        return f"{self.scope}:{self.who}"
