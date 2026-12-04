"""Every message people exchange with the company's agents, the agents' work behind each answer, and the journal of
incoming updates (docs/conversations.md; why it is this way: docs/decisions/003–009).

    chats ──< conversations ──< messages >── participants (people app)
                     │               │
                     └──< runs >─────┘          the work behind an answer (a delegation is a child run)
    inbox                                       incoming updates, journaled before they are answered

Agents, departments and fronts are defined in company.yaml, not here: rows name them by their ids (text).
The company keeps its people's messages: nobody deletes them from a bot or the API (decisions/009).
"""

from __future__ import annotations

from django.contrib.postgres.fields import ArrayField
from django.contrib.postgres.indexes import GinIndex
from django.contrib.postgres.search import SearchVectorField
from django.db import models
from django.db.models import F, Func, Q, Value
from django.db.models.functions import Now

from agentco.apps.core.db import TextFallbackEncoder, length_at_most, length_between, same

from .managers import ChatManager, ConversationManager, InboxItemManager, MessageManager, RunManager


class Chat(models.Model):
    """A place where messages are exchanged: a private Telegram chat or group on one front, or an app's conversation."""

    class Kind(models.TextChoices):
        PRIVATE = "private"
        GROUP = "group"
        API = "api"

    id = models.BigAutoField(primary_key=True)
    front = models.TextField()                                # company.yaml fronts: main, hr-bot, app, …
    external_id = models.TextField()
    kind = models.TextField(choices=Kind.choices)
    title = models.TextField(null=True, blank=True)
    created_at = models.DateTimeField(db_default=Now())

    objects = ChatManager()

    class Meta:
        db_table = "chats"
        constraints = [
            models.UniqueConstraint(fields=["front", "external_id"], name="chats_front_external_id_key"),
            models.CheckConstraint(condition=length_between("external_id", 1, 200), name="chats_external_id_check"),
            models.CheckConstraint(condition=Q(kind__in=["private", "group", "api"]), name="chats_kind_check"),
        ]

    def __str__(self) -> str:
        return self.title or f"{self.front}:{self.external_id}"


class Conversation(models.Model):
    """One chat's conversation with one agent: what an agent remembers. /new sets `context_from`: the agent's recent
    memory starts there (older messages stay searchable until retention deletes them)."""

    id = models.BigAutoField(primary_key=True)
    chat = models.ForeignKey(Chat, on_delete=models.CASCADE, related_name="conversations")
    agent = models.TextField()                                # company.yaml: department.agent
    created_at = models.DateTimeField(db_default=Now())
    context_from = models.DateTimeField(null=True, blank=True)

    objects = ConversationManager()

    class Meta:
        db_table = "conversations"
        constraints = [models.UniqueConstraint(fields=["chat", "agent"], name="conversations_chat_id_agent_key")]

    def __str__(self) -> str:
        return f"{self.chat} · {self.agent}"


class Run(models.Model):
    """The work an agent did: one row per question, delegation, schedule or follow-up. A delegation points to the run
    that asked for it (parent) and to the question it serves (root). Tokens and cost are summed from `usage` when the
    run ends (usage stays the ledger; these columns are its per-run rollup)."""

    class Kind(models.TextChoices):
        QUESTION = "question"
        DELEGATION = "delegation"
        SCHEDULE = "schedule"
        FOLLOWUP = "followup"
        CONSOLE = "console"

    class Status(models.TextChoices):
        RUNNING = "running"
        DONE = "done"
        REFUSED = "refused"
        STOPPED = "stopped"
        FAILED = "failed"
        INTERRUPTED = "interrupted"

    id = models.BigAutoField(primary_key=True)
    parent = models.ForeignKey("self", on_delete=models.CASCADE, null=True, blank=True, related_name="children")
    root = models.ForeignKey("self", on_delete=models.CASCADE, null=True, blank=True, related_name="descendants")
    conversation = models.ForeignKey(Conversation, on_delete=models.SET_NULL, null=True, blank=True, related_name="runs")
    agent = models.TextField()
    kind = models.TextField(choices=Kind.choices)
    status = models.TextField(choices=Status.choices, db_default="running")
    task = models.TextField(null=True, blank=True)            # what was asked (not for questions: their message)
    started_at = models.DateTimeField(db_default=Now())
    finished_at = models.DateTimeField(null=True, blank=True)
    steps = models.IntegerField(db_default=0)
    tools = ArrayField(models.TextField(), default=list, blank=True)
    input_tokens = models.BigIntegerField(db_default=0)
    output_tokens = models.BigIntegerField(db_default=0)
    cost_usd = models.DecimalField(max_digits=14, decimal_places=6, db_default=0)
    error = models.TextField(null=True, blank=True)

    objects = RunManager()

    class Meta:
        db_table = "runs"
        constraints = [
            models.CheckConstraint(condition=Q(kind__in=["question", "delegation", "schedule", "followup", "console"]),
                                   name="runs_kind_check"),
            models.CheckConstraint(condition=Q(status__in=["running", "done", "refused", "stopped", "failed", "interrupted"]),
                                   name="runs_status_check"),
            models.CheckConstraint(condition=Q(steps__gte=0), name="runs_steps_check"),
            models.CheckConstraint(condition=Q(finished_at__isnull=True) | Q(finished_at__gte=F("started_at")),
                                   name="runs_check"),
            models.CheckConstraint(condition=same(Q(parent__isnull=True), Q(root__isnull=True)), name="runs_check1"),
        ]
        indexes = [
            models.Index(fields=["started_at"], name="runs_started"),
            models.Index(fields=["conversation", "started_at"], name="runs_conversation",
                         condition=Q(conversation__isnull=False)),
            models.Index(fields=["parent"], name="runs_parent", condition=Q(parent__isnull=False)),
            models.Index(fields=["root"], name="runs_root", condition=Q(root__isnull=False)),
            models.Index(fields=["started_at"], name="runs_running", condition=Q(status="running")),
        ]

    def __str__(self) -> str:
        return f"{self.kind} #{self.id} · {self.agent}"


class Message(models.Model):
    """Every message in and out. An incoming one has its sender (participant); an answer has none. A question and its
    answer share the run that made the answer."""

    class Direction(models.TextChoices):
        IN = "in"
        OUT = "out"

    class Status(models.TextChoices):
        RECEIVED = "received"           # in: being answered
        ANSWERED = "answered"
        FAILED = "failed"
        REFUSED = "refused"             # in: asked whom they may not ask (decisions/009)
        SENT = "sent"                   # out
        UNDELIVERED = "undelivered"

    id = models.BigAutoField(primary_key=True)
    created_at = models.DateTimeField(db_default=Now())
    conversation = models.ForeignKey(Conversation, on_delete=models.CASCADE, related_name="messages")
    participant = models.ForeignKey("people.Participant", on_delete=models.CASCADE, null=True, blank=True,
                                    related_name="messages")
    direction = models.TextField(choices=Direction.choices)
    status = models.TextField(choices=Status.choices)
    body = models.TextField()
    media = models.JSONField(null=True, blank=True, encoder=TextFallbackEncoder)   # in: {"voice": true}; out: [{"kind": "photo", "url": …}]
    external_id = models.TextField(null=True, blank=True)     # the Telegram message id
    run = models.ForeignKey(Run, on_delete=models.SET_NULL, null=True, blank=True, related_name="messages")
    error = models.TextField(null=True, blank=True)
    search = models.GeneratedField(                           # to_tsvector('simple', left(body, 100000)), kept by PostgreSQL
        expression=Func(Value("simple"), Func(F("body"), Value(100000), function="left"), function="to_tsvector",
                        output_field=SearchVectorField()),
        output_field=SearchVectorField(), db_persist=True, null=True)

    objects = MessageManager()

    class Meta:
        db_table = "messages"
        constraints = [
            models.CheckConstraint(condition=Q(direction__in=["in", "out"]), name="messages_direction_check"),
            models.CheckConstraint(condition=length_at_most("body", 200000), name="messages_body_check"),
            models.CheckConstraint(condition=same(Q(direction="in"), Q(participant__isnull=False)), name="messages_check"),
            models.CheckConstraint(
                condition=(Q(direction="in", status__in=["received", "answered", "failed", "refused"])
                           | Q(direction="out", status__in=["sent", "undelivered"])),
                name="messages_status_check"),
        ]
        indexes = [
            models.Index(fields=["conversation", "-created_at", "-id"], name="messages_conversation"),  # history, search
            models.Index(fields=["participant", "-created_at"], name="messages_participant",
                         condition=Q(participant__isnull=False)),
            models.Index(fields=["run"], name="messages_run", condition=Q(run__isnull=False)),
            models.Index(fields=["created_at"], name="messages_open", condition=Q(status="received")),
            models.Index(fields=["created_at"], name="messages_created"),            # retention, analytics
            GinIndex(fields=["search"], name="messages_search"),                     # search across all chats
        ]

    def __str__(self) -> str:
        return f"{self.direction} #{self.id}"


class InboxItem(models.Model):
    """An incoming update, written before it is answered: a crash or a restart loses none, a repeated delivery is
    answered once, and an answer that failed stays visible. Telegram updates use their update_id as the key; the HTTP
    API uses the caller's Idempotency-Key. Kept for a few days."""

    class Status(models.TextChoices):
        PENDING = "pending"
        PROCESSING = "processing"
        DONE = "done"
        FAILED = "failed"
        INTERRUPTED = "interrupted"

    id = models.BigAutoField(primary_key=True)
    front = models.TextField()
    key = models.TextField()
    fingerprint = models.TextField(null=True, blank=True)     # API: a hash of the request (a reused key is refused)
    payload = models.JSONField(null=True, blank=True)
    status = models.TextField(choices=Status.choices, db_default="pending")
    attempts = models.SmallIntegerField(db_default=0)
    received_at = models.DateTimeField(db_default=Now())
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    reply = models.ForeignKey(Message, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    error = models.TextField(null=True, blank=True)

    objects = InboxItemManager()

    class Meta:
        db_table = "inbox"
        verbose_name = "inbox item"
        constraints = [
            models.UniqueConstraint(fields=["front", "key"], name="inbox_front_key_key"),
            models.CheckConstraint(condition=length_between("key", 1, 300), name="inbox_key_check"),
            models.CheckConstraint(condition=Q(status__in=["pending", "processing", "done", "failed", "interrupted"]),
                                   name="inbox_status_check"),
        ]
        indexes = [
            models.Index(fields=["front", "id"], name="inbox_open", condition=Q(status__in=["pending", "processing"])),
            models.Index(fields=["received_at"], name="inbox_received"),
            models.Index(fields=["reply"], name="inbox_reply", condition=Q(reply__isnull=False)),
        ]

    def __str__(self) -> str:
        return f"{self.front}:{self.key}"
