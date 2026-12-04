"""The Settings areas that are the company's own state, not the organisation core: third-party integrations, the
subscription + its billing history, and each account's notification switches (frontend-hr/src/features/settings
→ Integrations, Subscription, Notifications). The core (company, offices, departments, job titles, schedules) is
`hr.core`; this module holds only what the former mock kept in a browser collection.

The *catalogue* of integrations, plans and notification kinds is product configuration (services.py constants, the same
on every company); only the *state* here is the company's — what is connected, which plan it is on, the invoices it has
run, and which switches each person turned off. ADR 017: one company per database, so no org id.
"""

from __future__ import annotations

from django.conf import settings
from django.db import models


class IntegrationState(models.Model):
    """Whether one catalogue integration (services.INTEGRATIONS) is connected. One row per integration key, made the
    first time it is toggled."""

    key = models.TextField(unique=True, help_text="an integration id from services.INTEGRATIONS, e.g. int-slack")
    connected = models.BooleanField(default=False)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "hr_integration_state"


class Subscription(models.Model):
    """The company's current plan (one row). An empty `plan_id` is the free/no-plan state. Licensing is ultimately the
    provider's (hrapp quote / license); this row is what the HR Subscription page shows and the checkout updates."""

    plan_id = models.TextField(blank=True, default="", help_text="a plan id from services.PLANS, or '' for no paid plan")
    cycle = models.TextField(default="monthly", help_text="monthly | annual")
    employees = models.PositiveIntegerField(default=0)
    price = models.BigIntegerField(default=0, help_text="whole so'm (UZS) for the cycle")
    status = models.TextField(default="NOT_ACTIVE", help_text="UNPAID | PAID_OFF | NOT_ACTIVE")
    started_at = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "hr_subscription"


class BillingRecord(models.Model):
    """One invoice/period of the subscription, appended when a plan is chosen. The history starts empty (no invented
    invoices) and grows as the company subscribes."""

    plan = models.TextField()
    status = models.TextField(default="UNPAID", help_text="UNPAID | PAID_OFF | NOT_ACTIVE")
    cycle = models.PositiveIntegerField(default=0, help_text="the billing cycle number")
    period_start = models.DateField()
    period_end = models.DateField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "hr_billing_record"
        ordering = ["-period_start", "-id"]


class NotificationPref(models.Model):
    """One account's switch for one notification kind (services.NOTIFICATIONS). A kind with no row is the catalogue
    default. Personal to the signed-in account — never shared."""

    account = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    key = models.TextField(help_text="a notification id from services.NOTIFICATIONS, e.g. notif-interview")
    enabled = models.BooleanField(default=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "hr_notification_pref"
        constraints = [models.UniqueConstraint(fields=["account", "key"], name="hr_notification_pref_unique")]
