"""Time off (DATABASE_DESIGN.md V4__time_off, DOMAIN_MODEL.md Time Off context): leave types, policies and their
assignment, holidays, the balance ledger (BalanceEvent) with its per-year cache (LeaveBalance), and requests with the
state machine PENDING → APPROVED | REJECTED | CANCELLED (APPROVED → CANCELLED too), every transition kept in
LeaveRequestEvent. Attachments are metadata only (a name), never bytes. No org_id: the database is the company."""

from __future__ import annotations

from django.conf import settings
from django.db import models

LEGACY = dict(max_length=64, unique=True, null=True, blank=True)


class LeaveUnit(models.TextChoices):
    DAYS = "DAYS", "Days"
    HOURS = "HOURS", "Hours"


class AssignDate(models.TextChoices):
    JOIN = "UPON_JOIN_DATE", "Upon join date"
    PROBATION = "AFTER_PROBATION", "After probation"
    YEAR_START = "START_OF_YEAR", "Start of the year"


class AccrualFrequency(models.TextChoices):
    YEARLY = "YEARLY", "Yearly"
    MONTHLY = "MONTHLY", "Monthly"


class DurationAllowed(models.TextChoices):
    HOURLY = "HOURLY", "Hourly"
    HALF_DAY = "HALF_DAY", "Half day"
    FULL_DAY = "FULL_DAY", "Full day"


class RequestStatus(models.TextChoices):
    PENDING = "PENDING", "Pending"
    APPROVED = "APPROVED", "Approved"
    REJECTED = "REJECTED", "Rejected"
    CANCELLED = "CANCELLED", "Cancelled"


class BalanceEventType(models.TextChoices):
    TAKE_TIME_OFF = "TAKE_TIME_OFF", "Take Time Off"
    ACCRUAL = "ACCRUAL", "Accrual"
    CARRY_OVER = "CARRY_OVER", "Carry Over"
    ADJUSTMENT = "ADJUSTMENT", "Adjustment"


class LeaveType(models.Model):
    legacy_id = models.TextField(**LEGACY)
    name = models.TextField()
    color = models.CharField(max_length=16, blank=True, default="")
    paid = models.BooleanField(default=False)
    unit = models.TextField(choices=LeaveUnit.choices, default=LeaveUnit.DAYS)
    enabled = models.BooleanField(default=True)
    requires_approval = models.BooleanField(default=True)
    sort_order = models.SmallIntegerField(default=0)
    deleted_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "hr_leave_type"
        ordering = ["sort_order", "name"]
        constraints = [models.CheckConstraint(condition=models.Q(unit__in=LeaveUnit.values), name="hr_leave_type_unit")]
        indexes = [models.Index(fields=["enabled", "deleted_at"], name="hr_leave_type_enabled")]


class LeavePolicy(models.Model):
    legacy_id = models.TextField(**LEGACY)
    name = models.TextField()
    leave_type = models.ForeignKey(LeaveType, on_delete=models.RESTRICT, related_name="policies")
    description = models.TextField(blank=True, default="")
    eligibility = models.TextField(blank=True, default="")
    assign_date = models.TextField(choices=AssignDate.choices, default=AssignDate.JOIN)
    accrual_frequency = models.TextField(choices=AccrualFrequency.choices, default=AccrualFrequency.YEARLY)
    entitlement_days = models.DecimalField(max_digits=6, decimal_places=2, default=0, help_text="per year")
    max_carry_over_days = models.DecimalField(max_digits=6, decimal_places=2, default=0)
    max_balance_days = models.DecimalField(max_digits=6, decimal_places=2, null=True, blank=True)
    carry_over_month = models.SmallIntegerField(default=12)
    carry_over_day = models.SmallIntegerField(default=31)
    duration_allowed = models.TextField(choices=DurationAllowed.choices, default=DurationAllowed.FULL_DAY)
    deleted_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "hr_leave_policy"
        ordering = ["name"]
        constraints = [
            models.CheckConstraint(condition=models.Q(assign_date__in=AssignDate.values), name="hr_leave_policy_assign_date"),
            models.CheckConstraint(condition=models.Q(accrual_frequency__in=AccrualFrequency.values), name="hr_leave_policy_accrual_frequency"),
            models.CheckConstraint(condition=models.Q(duration_allowed__in=DurationAllowed.values), name="hr_leave_policy_duration_allowed"),
            models.CheckConstraint(condition=models.Q(carry_over_month__gte=1, carry_over_month__lte=12), name="hr_leave_policy_carry_over_month"),
            models.CheckConstraint(condition=models.Q(carry_over_day__gte=1, carry_over_day__lte=31), name="hr_leave_policy_carry_over_day"),
        ]
        indexes = [models.Index(fields=["leave_type"], name="hr_leave_policy_type")]


class LeavePolicyAssignment(models.Model):
    policy = models.ForeignKey(LeavePolicy, on_delete=models.CASCADE, related_name="assignments")
    employee = models.ForeignKey("hr.EmployeeProfile", on_delete=models.CASCADE, related_name="leave_policies")
    effective_from = models.DateField()
    effective_to = models.DateField(null=True, blank=True)

    class Meta:
        db_table = "hr_leave_policy_assignment"
        constraints = [models.UniqueConstraint(fields=["policy", "employee", "effective_from"], name="hr_lpa_unique")]
        indexes = [models.Index(fields=["employee"], name="hr_lpa_employee")]


class Holiday(models.Model):
    legacy_id = models.TextField(**LEGACY)
    name = models.TextField()
    date_from = models.DateField()
    date_to = models.DateField()
    office = models.ForeignKey("hr.Office", null=True, blank=True, on_delete=models.CASCADE, related_name="holidays")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "hr_holiday"
        ordering = ["date_from"]
        constraints = [models.CheckConstraint(condition=models.Q(date_to__gte=models.F("date_from")), name="hr_holiday_range")]
        indexes = [models.Index(fields=["date_from"], name="hr_holiday_from")]


class LeaveRequest(models.Model):
    legacy_id = models.TextField(**LEGACY)
    employee = models.ForeignKey("hr.EmployeeProfile", on_delete=models.CASCADE, related_name="leave_requests")
    leave_type = models.ForeignKey(LeaveType, on_delete=models.RESTRICT, related_name="requests")
    date_from = models.DateField()
    date_to = models.DateField()
    total_days = models.DecimalField(max_digits=6, decimal_places=2, help_text="inclusive calendar days (half-days allowed)")
    status = models.TextField(choices=RequestStatus.choices, default=RequestStatus.PENDING)
    note = models.TextField(blank=True, default="")
    attachment_name = models.TextField(null=True, blank=True, help_text="metadata only, never bytes")
    assignee = models.ForeignKey("hr.EmployeeProfile", null=True, blank=True, on_delete=models.SET_NULL, related_name="covered_leaves")
    decided_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    decided_at = models.DateTimeField(null=True, blank=True)
    decision_comment = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "hr_time_off_request"
        ordering = ["-date_from", "-id"]
        constraints = [
            models.CheckConstraint(condition=models.Q(status__in=RequestStatus.values), name="hr_time_off_request_status"),
            models.CheckConstraint(condition=models.Q(date_to__gte=models.F("date_from")), name="hr_time_off_request_range"),
            models.CheckConstraint(condition=models.Q(total_days__gt=0), name="hr_time_off_request_total_days"),
        ]
        indexes = [
            models.Index(fields=["employee", "-date_from"], name="hr_tor_employee_from"),
            models.Index(fields=["status", "date_from"], name="hr_tor_status_from"),
            models.Index(fields=["leave_type"], name="hr_tor_type"),
        ]


class LeaveRequestEvent(models.Model):
    """One transition of a request (who decided, when, with what comment)."""
    request = models.ForeignKey(LeaveRequest, on_delete=models.CASCADE, related_name="events")
    from_status = models.TextField(blank=True, default="")
    to_status = models.TextField(choices=RequestStatus.choices)
    by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    at = models.DateTimeField(auto_now_add=True)
    comment = models.TextField(blank=True, default="")
    # the HR bot (time_off/bot.py, 03.12): a new request told to the HR people who decide it, a decision to the
    # employee — once; `told_at` set when it went (or was not for anyone), `tell_tries` while nobody could be reached.
    told_at = models.DateTimeField(null=True, blank=True)
    tell_tries = models.SmallIntegerField(default=0)

    class Meta:
        db_table = "hr_time_off_request_event"
        ordering = ["at", "id"]
        constraints = [models.CheckConstraint(condition=models.Q(to_status__in=RequestStatus.values), name="hr_tor_event_to_status")]
        indexes = [models.Index(fields=["request", "at"], name="hr_tor_event_request_at")]


class BalanceEvent(models.Model):
    """The ledger ("Qoldiq tarixi"): the balance of an employee × type × year is the sum of its change_days."""
    legacy_id = models.TextField(**LEGACY)
    employee = models.ForeignKey("hr.EmployeeProfile", on_delete=models.CASCADE, related_name="balance_events")
    leave_type = models.ForeignKey(LeaveType, on_delete=models.RESTRICT, related_name="balance_events")
    event_date = models.DateField()
    event = models.TextField(choices=BalanceEventType.choices)
    change_days = models.DecimalField(max_digits=6, decimal_places=2)
    changed_by = models.ForeignKey("hr.EmployeeProfile", null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
                                   help_text="null = the office / system")
    request = models.ForeignKey(LeaveRequest, null=True, blank=True, on_delete=models.SET_NULL, related_name="balance_events")
    note = models.TextField(blank=True, default="")
    period_year = models.SmallIntegerField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "hr_balance_event"
        ordering = ["-event_date", "-id"]
        constraints = [
            models.CheckConstraint(condition=models.Q(event__in=BalanceEventType.values), name="hr_balance_event_event"),
            models.UniqueConstraint(fields=["request", "event"], condition=models.Q(request__isnull=False), name="hr_balance_event_request_event"),
        ]
        indexes = [models.Index(fields=["employee", "leave_type", "-event_date"], name="hr_balance_event_emp_type_date")]


class LeaveBalance(models.Model):
    """Cache of the ledger per employee × type × year: entitled (Σ accrual + carry over), used (−Σ take), pending (open
    requests), days = Σ ledger = what the UI card shows."""
    legacy_id = models.TextField(**LEGACY)
    employee = models.ForeignKey("hr.EmployeeProfile", on_delete=models.CASCADE, related_name="leave_balances")
    leave_type = models.ForeignKey(LeaveType, on_delete=models.RESTRICT, related_name="balances")
    period_year = models.SmallIntegerField()
    entitled_days = models.DecimalField(max_digits=6, decimal_places=2, default=0)
    used_days = models.DecimalField(max_digits=6, decimal_places=2, default=0)
    pending_days = models.DecimalField(max_digits=6, decimal_places=2, default=0)
    days = models.DecimalField(max_digits=6, decimal_places=2, default=0)
    description = models.TextField(blank=True, default="")
    recomputed_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "hr_leave_balance"
        constraints = [models.UniqueConstraint(fields=["employee", "leave_type", "period_year"], name="hr_leave_balance_unique")]
