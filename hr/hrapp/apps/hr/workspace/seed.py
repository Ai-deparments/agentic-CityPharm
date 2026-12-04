"""The workspace module's demo seed (./manage.py hr_seed_demo): the demo company («Namuna Savdo») on the Perform plan, Slack and
Google Calendar connected, and a short invoice history. Idempotent. `purge` removes it.

Only the demo command seeds this — a real company starts empty (no plan, nothing connected, no invoices): the pages then
show the honest "not connected / free plan / no history" states.
"""

from __future__ import annotations

from datetime import date

from django.db import transaction

from hrapp.apps.hr.workspace.models import BillingRecord, IntegrationState, NotificationPref, Subscription

CONNECTED = ("int-slack", "int-gcal")
BILLING = [
    ("Perform tarifi", "UNPAID", 3, date(2023, 1, 20), date(2023, 4, 20)),
    ("Perform tarifi", "PAID_OFF", 2, date(2022, 10, 20), date(2023, 1, 20)),
    ("Perform tarifi", "PAID_OFF", 1, date(2022, 7, 20), date(2022, 10, 20)),
    ("Bepul tarif", "NOT_ACTIVE", 0, date(2022, 7, 1), date(2022, 7, 19)),
]


def seed() -> dict[str, int]:
    with transaction.atomic(using=Subscription.objects.db):
        row = Subscription.objects.order_by("id").first() or Subscription()
        row.plan_id, row.cycle, row.employees, row.price, row.status = "perform", "monthly", 100, 5_000_000, "UNPAID"
        row.save()
        for key in CONNECTED:
            IntegrationState.objects.update_or_create(key=key, defaults={"connected": True})
        if not BillingRecord.objects.exists():
            for plan, status, cycle, start, end in BILLING:
                BillingRecord.objects.create(plan=plan, status=status, cycle=cycle, period_start=start, period_end=end)
    return {"subscription": Subscription.objects.count(), "integrations": IntegrationState.objects.count(),
            "billing": BillingRecord.objects.count()}


def purge() -> dict[str, int]:
    with transaction.atomic(using=Subscription.objects.db):
        billing = BillingRecord.objects.all().delete()[0]
        integrations = IntegrationState.objects.all().delete()[0]
        subs = Subscription.objects.all().delete()[0]
        prefs = NotificationPref.objects.all().delete()[0]
    return {"billing_removed": billing, "integrations_removed": integrations, "subscription_removed": subs,
            "notification_prefs_removed": prefs}
