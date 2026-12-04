"""People and apps on the other side of a conversation, their accounts on each channel, and who has written to the
company's bots (docs/conversations.md, docs/permissions.md).

Who someone is in the company — name, role, whom they may ask — is company.yaml `people:`, not a table: a member's row
here only links to that list by name (`member_name`), so the database never holds a second copy that could drift.
"""

from __future__ import annotations

from django.db import models
from django.db.models import Q
from django.db.models.functions import Lower, Now

from agentco.apps.core.db import length_at_most, length_between, null_or, same

from .managers import ParticipantManager, TelegramContactManager


class Participant(models.Model):
    """A person or an app that talks to the agents. Members are company.yaml people; guests are people in a linked
    Telegram group who are not members; an app is an API front's own calls."""

    class Kind(models.TextChoices):
        MEMBER = "member"
        GUEST = "guest"
        APP = "app"

    id = models.BigAutoField(primary_key=True)
    kind = models.TextField(choices=Kind.choices)
    member_name = models.TextField(unique=True, null=True, blank=True)       # company.yaml people[].name
    display_name = models.TextField()
    created_at = models.DateTimeField(db_default=Now())

    objects = ParticipantManager()

    class Meta:
        db_table = "participants"
        constraints = [
            models.CheckConstraint(condition=Q(kind__in=["member", "guest", "app"]), name="participants_kind_check"),
            models.CheckConstraint(condition=length_between("display_name", 1, 200), name="participants_display_name_check"),
            models.CheckConstraint(condition=same(Q(kind="member"), Q(member_name__isnull=False)), name="participants_check"),
        ]

    def __str__(self) -> str:
        return self.display_name


class ParticipantIdentity(models.Model):
    """One account of a participant on one channel: a Telegram user id, or the user name an app sends to the API.
    The same member on Telegram and in the company's app is one participant with two identities."""

    class Channel(models.TextChoices):
        TELEGRAM = "telegram"
        API = "api"

    id = models.BigAutoField(primary_key=True)
    participant = models.ForeignKey(Participant, on_delete=models.CASCADE, related_name="identities")
    channel = models.TextField(choices=Channel.choices)
    external_id = models.TextField()
    username = models.TextField(null=True, blank=True)
    created_at = models.DateTimeField(db_default=Now())

    class Meta:
        db_table = "participant_identities"
        verbose_name_plural = "participant identities"
        constraints = [
            models.UniqueConstraint(fields=["channel", "external_id"], name="participant_identities_channel_external_id_key"),
            models.CheckConstraint(condition=Q(channel__in=["telegram", "api"]), name="participant_identities_channel_check"),
            models.CheckConstraint(condition=length_between("external_id", 1, 200),
                                   name="participant_identities_external_id_check"),
        ]
        indexes = [models.Index(fields=["participant"], name="identities_participant")]

    def __str__(self) -> str:
        return f"{self.channel}:{self.external_id}"


class TelegramContact(models.Model):
    """Someone who wrote to one of the company's bots in a private chat, with access or not (the Bot users page).
    Only who they are on Telegram, when and how often — never what they wrote. Someone without access is forgotten
    90 days after their last message (the nightly upkeep)."""

    telegram_id = models.BigIntegerField(primary_key=True)
    username = models.TextField(null=True, blank=True)
    first_name = models.TextField(db_default="", blank=True)
    last_name = models.TextField(db_default="", blank=True)
    language = models.TextField(null=True, blank=True)
    front = models.TextField()                                # the bot they wrote to last (company.yaml fronts)
    messages = models.IntegerField(db_default=1)              # private messages to the bots
    first_seen = models.DateTimeField(db_default=Now())
    last_seen = models.DateTimeField(db_default=Now())
    hidden_at = models.DateTimeField(null=True, blank=True)   # "not ours": off the waiting list, no more replies
    hidden_by = models.TextField(null=True, blank=True)
    told_at = models.DateTimeField(null=True, blank=True)     # the bot last said their request is waiting (once a day)

    objects = TelegramContactManager()

    class Meta:
        db_table = "telegram_contacts"
        constraints = [
            models.CheckConstraint(condition=null_or("username", length_between("username", 1, 64)),
                                   name="telegram_contacts_username_check"),
            models.CheckConstraint(condition=length_at_most("first_name", 200), name="telegram_contacts_first_name_check"),
            models.CheckConstraint(condition=length_at_most("last_name", 200), name="telegram_contacts_last_name_check"),
            models.CheckConstraint(condition=null_or("language", length_at_most("language", 16)),
                                   name="telegram_contacts_language_check"),
            models.CheckConstraint(condition=length_between("front", 1, 64), name="telegram_contacts_front_check"),
            models.CheckConstraint(condition=Q(messages__gte=0), name="telegram_contacts_messages_check"),
            models.CheckConstraint(condition=null_or("hidden_by", length_at_most("hidden_by", 200)),
                                   name="telegram_contacts_hidden_by_check"),
        ]
        indexes = [
            models.Index(fields=["last_seen"], name="telegram_contacts_last_seen"),   # newest first; gone quiet
            models.Index(Lower("username"), name="telegram_contacts_username"),       # @username in any case
        ]

    def __str__(self) -> str:
        return f"@{self.username}" if self.username else " ".join(p for p in (self.first_name, self.last_name) if p)
