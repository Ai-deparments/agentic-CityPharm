"""Reads and writes for the Settings → Integrations, Subscription and Notifications pages.

The catalogues (INTEGRATIONS, PLANS, NOTIFICATIONS) are product configuration — the same on every company — and are sent
to the page so the frontend holds no hardcoded list. The *state* (connected, the current plan, the invoices, each
person's switches) is the company's own, in this module's tables.

There is no real payment processor and no real OAuth handshake: `set_integration` records the connected flag and
`subscribe` records the chosen plan and appends an invoice. Licensing stays the provider's (hrapp quote / license).
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any, Dict, List, Optional

from hrapp.apps.hr.access import HrError
from hrapp.apps.hr.workspace.models import BillingRecord, IntegrationState, NotificationPref, Subscription

# ---- catalogues (product configuration; frontend-hr/src/features/settings/data/seed.ts) ----------------------------
INTEGRATIONS: List[Dict[str, Any]] = [
    {"id": "int-workable", "name": "Workable", "category": "ats", "tag": "ATS",
     "description": "Workable — nomzodlarni kuzatish tizimidan ham ko'proq: jamoalarga nomzod topish, baholash va to'g'ri tanlov qilishda yordam beradi.",
     "logo": {"bg": "#2f7f5d", "glyph": "w"}},
    {"id": "int-lever", "name": "Lever", "category": "ats", "tag": "ATS",
     "description": "Lever nomzodlarni kuzatish va ular bilan munosabatlarni boshqarish tizimini bitta platformada birlashtiradi — kichik va o'rta biznes uchun qulay, yirik kompaniyalar uchun ham yetarlicha kuchli.",
     "logo": {"bg": "#1f2430", "glyph": "lever"}},
    {"id": "int-slack", "name": "Slack", "category": "communication", "tag": "Chat",
     "description": "Ta'til tasdiqlari, tug'ilgan kun eslatmalari va kompaniya yangiliklarini jamoangiz foydalanadigan kanallarga to'g'ridan-to'g'ri yuboring.",
     "logo": {"bg": "#4a154b", "glyph": "#"}},
    {"id": "int-teams", "name": "Microsoft Teams", "category": "communication", "tag": "Chat",
     "description": "Davomat va ishga kiritish yangilanishlarini Teams'ga yuboring, xodimlar chat buyrug'i orqali ishga kelganini qayd etsin.",
     "logo": {"bg": "#4b53bc", "glyph": "T"}},
    {"id": "int-gcal", "name": "Google Calendar", "category": "calendar", "tag": "Kalendar",
     "description": "Tasdiqlangan ta'tillar, bayram kunlari va suhbat jadvallarini barchaning Google Calendar'iga sinxronlang.",
     "logo": {"bg": "#3576ef", "glyph": "31"}},
    {"id": "int-gusto", "name": "Gusto", "category": "payroll", "tag": "Ish haqi",
     "description": "Tasdiqlangan davomat va ish haqi tarkibini Gusto'ga uzating — ish haqini ma'lumotlarni qayta kiritmasdan hisoblang.",
     "logo": {"bg": "#f45d48", "glyph": "g"}},
]
INTEGRATION_IDS = {row["id"] for row in INTEGRATIONS}

# plan id -> display name and per-employee monthly price (whole so'm) for the two cycles; used to price `subscribe`.
PLANS: Dict[str, Dict[str, Any]] = {
    "essentials": {"name": "Essentials tarifi", "annualMonthly": 37_500, "monthly": 46_875},
    "perform": {"name": "Perform tarifi", "annualMonthly": 50_000, "monthly": 62_500},
    "engage": {"name": "Engage tarifi", "annualMonthly": 75_000, "monthly": 93_750},
}

NOTIFICATIONS: List[Dict[str, Any]] = [
    {"id": "notif-interview", "title": "Suhbat eslatmasi", "description": "Rejalashtirilgan ish suhbatlari haqida bildirishnoma olish", "default": True},
    {"id": "notif-invite", "title": "Jamoaga qo'shilish taklifi", "description": "Jamoaga taklif qilinganda elektron pochta orqali xabar olish", "default": False},
    {"id": "notif-mention", "title": "Doskada eslatib o'tish", "description": "Kimdir sizni doskada eslatib o'tganda bildirishnoma olish", "default": True},
    {"id": "notif-status", "title": "Xodim holati yangilanishi", "description": "Xodim holati yangilanganda bildirishnoma olish", "default": True},
]
NOTIFICATION_IDS = {row["id"] for row in NOTIFICATIONS}


def _today() -> date:
    try:
        from hrapp.runtime.clock import company_date
        return company_date()
    except Exception:  # noqa: BLE001 — no company clock in this process
        from django.utils import timezone
        return timezone.localdate()


# ---- integrations -------------------------------------------------------------------------------------------------
def integrations_payload() -> dict:
    connected = dict(IntegrationState.objects.values_list("key", "connected"))
    items = [{**row, "connected": bool(connected.get(row["id"], False))} for row in INTEGRATIONS]
    return {"items": items}


def set_integration(key: str, connected: bool) -> dict:
    if key not in INTEGRATION_IDS:
        raise HrError("unknown integration", "not_found", 404, {"id": "unknown"})
    IntegrationState.objects.update_or_create(key=key, defaults={"connected": bool(connected)})
    catalog = next(row for row in INTEGRATIONS if row["id"] == key)
    return {**catalog, "connected": bool(connected)}


# ---- subscription + billing ---------------------------------------------------------------------------------------
def _subscription_row() -> Subscription:
    row = Subscription.objects.order_by("id").first()
    if row is None:
        row = Subscription.objects.create()
    return row


def subscription_payload(row: Optional[Subscription] = None) -> dict:
    row = row or _subscription_row()
    return {"id": "current", "planId": row.plan_id, "employees": row.employees, "price": row.price, "cycle": row.cycle}


def plans_payload() -> dict:
    return {"items": [{"id": pid, **meta} for pid, meta in PLANS.items()]}


def billing_payload() -> dict:
    items = [{"id": str(r.id), "plan": r.plan, "status": r.status, "cycle": r.cycle,
              "createdAt": r.period_start.isoformat(), "endsAt": r.period_end.isoformat()}
             for r in BillingRecord.objects.all()]
    return {"items": items}


def _int(value: Any, key: str, *, low: int = 0, high: int = 1_000_000) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError):
        raise HrError("a whole number", "validation", 400, {key: "number"}) from None
    if number < low or number > high:
        raise HrError("out of range", "validation", 400, {key: f"{low}..{high}"})
    return number


def subscribe(body: dict) -> dict:
    """Move the company onto a plan and append an invoice (one billing period). No real payment is taken."""
    plan_id = str(body.get("planId", "")).strip()
    if plan_id not in PLANS:
        raise HrError("unknown plan", "validation", 400, {"planId": "unknown"})
    cycle = str(body.get("cycle", "monthly")).strip().lower()
    if cycle not in ("monthly", "annual"):
        raise HrError("monthly or annual", "validation", 400, {"cycle": "monthly | annual"})
    employees = _int(body.get("employees", 0), "employees", low=1)
    per_month = PLANS[plan_id]["annualMonthly"] if cycle == "annual" else PLANS[plan_id]["monthly"]
    months = 12 if cycle == "annual" else 1
    price = per_month * employees * months
    if "price" in body and body["price"] not in (None, ""):
        price = _int(body["price"], "price", high=10_000_000_000)      # the page's computed total, within bounds

    from django.utils import timezone
    now = timezone.now()                                    # the stored stamp is tz-aware, like every HR `*_at`
    today = _today()                                        # the billing period's dates are the company's day (clock.py)
    row = _subscription_row()
    row.plan_id, row.cycle, row.employees, row.price, row.status, row.started_at = plan_id, cycle, employees, price, "UNPAID", now
    row.save()
    cycle_number = BillingRecord.objects.count() + 1
    BillingRecord.objects.create(plan=PLANS[plan_id]["name"], status="UNPAID", cycle=cycle_number,
                                 period_start=today, period_end=today + timedelta(days=365 if cycle == "annual" else 30))
    return subscription_payload(row)


# ---- notification switches (per account) --------------------------------------------------------------------------
def notifications_payload(account_id: Optional[int]) -> dict:
    chosen: Dict[str, bool] = {}
    if account_id is not None:
        chosen = dict(NotificationPref.objects.filter(account_id=account_id).values_list("key", "enabled"))
    items = [{"id": row["id"], "title": row["title"], "description": row["description"],
              "enabled": bool(chosen.get(row["id"], row["default"]))} for row in NOTIFICATIONS]
    return {"items": items}


def save_notifications(account_id: Optional[int], rows: Any) -> dict:
    """Store the switches for this account. No account (the one-time operator key): nothing is stored (the switches are
    personal to a signed-in account), the defaults come back."""
    if account_id is None:
        return notifications_payload(None)
    if not isinstance(rows, list):
        raise HrError("a list of switches", "validation", 400, {"items": "list"})
    for row in rows:
        if not isinstance(row, dict):
            raise HrError("each switch is an object", "validation", 400, {"items": "object"})
        key = str(row.get("id", "")).strip()
        if key not in NOTIFICATION_IDS:
            continue                                   # ignore an unknown kind rather than fail the whole save
        NotificationPref.objects.update_or_create(account_id=account_id, key=key,
                                                  defaults={"enabled": bool(row.get("enabled", True))})
    return notifications_payload(account_id)
