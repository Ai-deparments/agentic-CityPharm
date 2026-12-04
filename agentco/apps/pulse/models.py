"""The owner's business page (docs/business-home.md): what the runtime collected from the company's systems, kept so
the page compares with its own history ("same time last week", yesterday's close), and each web account's layout.

A reading is the source's number (or a failure: the error's type, never its text with a key in it), with what is behind
it (the breakdown rows). Never personal data: blocks give amounts, counts and names, as their contracts say.
"""

from __future__ import annotations

from django.db import models
from django.db.models import Q
from django.db.models.functions import Now

from agentco.apps.accounts.models import WebUser
from agentco.apps.core.db import length_at_most, length_between

from .managers import PulseLayoutManager, PulseReadingManager


class PulseReading(models.Model):
    id = models.BigAutoField(primary_key=True)
    block = models.TextField()                                  # "pos.sales_today": a contract's pulse block id
    at = models.DateTimeField()
    value = models.JSONField(null=True, blank=True)             # a number, or {currency: amount}
    breakdown = models.JSONField(null=True, blank=True)         # [{label, value}]
    error = models.TextField(null=True, blank=True)             # why it could not be read (a type, never a key)
    close_of = models.DateField(null=True, blank=True)          # a whole day's closing number, asked after midnight

    objects = PulseReadingManager()

    class Meta:
        db_table = "pulse_readings"
        indexes = [
            # a block's latest reading, the one nearest a moment (a week ago), a day's readings, the closes
            models.Index(fields=["block", "at"], name="pulse_readings_block_at"),
        ]
        constraints = [
            models.CheckConstraint(condition=length_between("block", 1, 80), name="pulse_readings_block_check"),
            models.CheckConstraint(condition=Q(value__isnull=False) | Q(error__isnull=False),
                                   name="pulse_readings_something_check"),
            models.CheckConstraint(condition=Q(error__isnull=True) | length_at_most("error", 300),
                                   name="pulse_readings_error_check"),
        ]

    def __str__(self) -> str:
        return f"{self.block} at {self.at}"


class PulseLayout(models.Model):
    """One web account's page: the blocks in its order, each shown or hidden; none = the defaults."""
    id = models.BigAutoField(primary_key=True)
    user = models.ForeignKey(WebUser, on_delete=models.CASCADE, related_name="pulse_layouts", db_index=False)
    blocks = models.JSONField()                                 # [{"id": "bank.cash", "hidden": false}]
    changed_at = models.DateTimeField(db_default=Now())

    objects = PulseLayoutManager()

    class Meta:
        db_table = "pulse_layouts"
        constraints = [
            models.UniqueConstraint(fields=["user"], name="pulse_layouts_one_per_user"),
        ]

    def __str__(self) -> str:
        return f"layout of {self.user_id}"
