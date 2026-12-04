"""Payroll (DATABASE_DESIGN V6, DOMAIN_MODEL Payroll context) — the most sensitive HR data (SECURITY_PLAN D2).

Money is BigIntegerField minor units (tiyin; the UI shows whole so'm = amount // 100), currency ISO-4217.
A period moves DRAFT → CALCULATED → FROZEN → PAID (services.TRANSITIONS); records of a FROZEN/PAID period are immutable
(the service refuses with HrError code "state", 409). Full bank account numbers leave the server only through the
reveal endpoint (hr.bank_info.edit, audited); every other answer carries `**** 1234`.
"""

from __future__ import annotations

from django.db import models

LEGACY = dict(max_length=64, unique=True, null=True, blank=True)


class SalaryBasis(models.TextChoices):
    FIXED_DAY = "FIXED_DAY", "Fixed working days"
    CALENDAR_DAY = "CALENDAR_DAY", "Calendar days"


class PayrollSettings(models.Model):
    """One row: what Settings → Payroll edits."""
    currency = models.CharField(max_length=3, default="UZS")
    salary_basis = models.TextField(choices=SalaryBasis.choices, default=SalaryBasis.FIXED_DAY)
    working_days = models.PositiveSmallIntegerField(default=20)
    overtime_multiplier = models.DecimalField(max_digits=4, decimal_places=2, default=1.5)
    overtime_rounding_minutes = models.PositiveSmallIntegerField(default=30)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "hr_payroll_settings"
        constraints = [
            models.CheckConstraint(condition=models.Q(salary_basis__in=SalaryBasis.values), name="hr_payroll_settings_salary_basis"),
            models.CheckConstraint(condition=models.Q(working_days__gte=1, working_days__lte=31), name="hr_payroll_settings_working_days"),
        ]


class ComponentKind(models.TextChoices):
    EARNING = "EARNING", "Earning"
    DEDUCTION = "DEDUCTION", "Deduction"


class ComponentMethod(models.TextChoices):
    FIXED = "FIXED", "Fixed amount"
    PERCENT = "PERCENT", "Percent of gross"
    SALES_PERCENT = "SALES_PERCENT", "Percent of the person's own sales (payroll v2)"


class PayrollComponent(models.Model):
    """A recurring earning or deduction applied when a period is calculated (transport, meal, income tax…)."""
    key = models.TextField(unique=True)
    label = models.TextField()
    label_ru = models.TextField(blank=True, default="", help_text="payroll v2: the payslip's Russian label")
    kind = models.TextField(choices=ComponentKind.choices, default=ComponentKind.EARNING)
    method = models.TextField(choices=ComponentMethod.choices, default=ComponentMethod.FIXED)
    amount = models.BigIntegerField(default=0, help_text="minor units when FIXED")
    percent = models.DecimalField(max_digits=5, decimal_places=2, default=0, help_text="of gross when PERCENT")
    enabled = models.BooleanField(default=True)
    taxable = models.BooleanField(default=True)
    position = models.PositiveSmallIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "hr_payroll_component"
        ordering = ["position", "key"]
        constraints = [
            models.CheckConstraint(condition=models.Q(kind__in=ComponentKind.values), name="hr_payroll_component_kind"),
            models.CheckConstraint(condition=models.Q(method__in=ComponentMethod.values), name="hr_payroll_component_method"),
            models.CheckConstraint(condition=models.Q(amount__gte=0), name="hr_payroll_component_amount"),
            models.CheckConstraint(condition=models.Q(percent__gte=0, percent__lte=100), name="hr_payroll_component_percent"),
        ]


class RepeatUnit(models.TextChoices):
    WEEKLY = "WEEKLY", "Weekly"
    MONTHLY = "MONTHLY", "Monthly"
    QUARTERLY = "QUARTERLY", "Quarterly"


class Eligibility(models.TextChoices):
    ALL_ACTIVE = "ALL_ACTIVE", "All active"
    FULLTIME = "FULLTIME", "Fulltime"
    PARTTIME = "PARTTIME", "Parttime"
    CONTRACTOR = "CONTRACTOR", "Contractor"


class PayCycle(models.Model):
    legacy_id = models.TextField(**LEGACY)
    name = models.TextField()
    description = models.TextField(blank=True, default="")
    repeat_every = models.PositiveSmallIntegerField(default=1)
    repeat_unit = models.TextField(choices=RepeatUnit.choices, default=RepeatUnit.MONTHLY)
    cut_off_date = models.DateField()
    person_in_charge = models.ForeignKey("hr.EmployeeProfile", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    review_days_before = models.PositiveSmallIntegerField(default=5)
    criteria = models.TextField(choices=Eligibility.choices, default=Eligibility.ALL_ACTIVE)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "hr_pay_cycle"
        ordering = ["-created_at"]
        constraints = [
            models.CheckConstraint(condition=models.Q(repeat_unit__in=RepeatUnit.values), name="hr_pay_cycle_repeat_unit"),
            models.CheckConstraint(condition=models.Q(criteria__in=Eligibility.values), name="hr_pay_cycle_criteria"),
            models.CheckConstraint(condition=models.Q(repeat_every__gte=1), name="hr_pay_cycle_repeat_every"),
        ]


class PayrollProfile(models.Model):
    """One employee's compensation and bank details. `account_number`/`iban` are never serialized in full except by
    services.reveal_bank (hr.bank_info.edit + audit)."""
    employee = models.OneToOneField("hr.EmployeeProfile", on_delete=models.CASCADE, related_name="payroll_profile")
    base_salary = models.BigIntegerField(default=0, help_text="monthly, minor units")
    currency = models.CharField(max_length=3, default="UZS")
    bank_name = models.TextField(blank=True, default="")
    bank_branch = models.TextField(blank=True, default="")
    bank_swift = models.TextField(blank=True, default="")
    account_name = models.TextField(blank=True, default="")
    account_number = models.TextField(blank=True, default="")
    iban = models.TextField(blank=True, default="")
    dependents = models.JSONField(default=list, help_text="[{name, relationship}]")
    last_working_date = models.DateField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "hr_payroll_profile"
        constraints = [models.CheckConstraint(condition=models.Q(base_salary__gte=0), name="hr_payroll_profile_base_salary")]


class PeriodStatus(models.TextChoices):
    DRAFT = "DRAFT", "Draft"
    CALCULATED = "CALCULATED", "Calculated"
    FROZEN = "FROZEN", "Frozen"
    PAID = "PAID", "Paid"


class PayrollPeriod(models.Model):
    legacy_id = models.TextField(**LEGACY)
    pay_cycle = models.ForeignKey(PayCycle, null=True, blank=True, on_delete=models.SET_NULL, related_name="periods")
    period_start = models.DateField()
    period_end = models.DateField()
    pay_date = models.DateField(null=True, blank=True)
    status = models.TextField(choices=PeriodStatus.choices, default=PeriodStatus.DRAFT)
    calculated_at = models.DateTimeField(null=True, blank=True)
    frozen_at = models.DateTimeField(null=True, blank=True)
    paid_at = models.DateTimeField(null=True, blank=True)
    # 0007_payroll_fix: something the calculation reads changed after it ran (an event, a correction, an advance, sales,
    # a manual line, a salary, the rules; 0010: a person's status/type/dates, the cycle, attendance, or — found by the
    # freeze's own recalculation — anything else). The period is "stale" until it is recalculated, never frozen stale.
    stale_since = models.DateTimeField(null=True, blank=True, help_text="set by a change after the calculation; cleared by it")
    stale_reasons = models.JSONField(default=list, blank=True, help_text="what changed: adjustment, correction, advance, sales, "
                                                                          "manual, salary, rules, employee, cycle, attendance, inputs")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "hr_payroll_period"
        ordering = ["-period_start"]
        constraints = [
            models.CheckConstraint(condition=models.Q(status__in=PeriodStatus.values), name="hr_payroll_period_status"),
            models.CheckConstraint(condition=models.Q(period_end__gte=models.F("period_start")), name="hr_payroll_period_dates"),
            models.UniqueConstraint(fields=["period_start", "period_end"], name="hr_payroll_period_unique"),
            models.CheckConstraint(condition=~models.Q(status__in=["FROZEN", "PAID"]) | models.Q(stale_since__isnull=True),
                                   name="hr_payroll_period_closed_not_stale"),
        ]

    @property
    def immutable(self) -> bool:
        return self.status in (PeriodStatus.FROZEN, PeriodStatus.PAID)

    @property
    def stale(self) -> bool:
        return self.stale_since is not None


class PeriodClosed(Exception):
    """A change to the money of a FROZEN or PAID period (its records, their lines, its payslip lines, its fine and
    bonus events, its repayments, the sales of its month): refused here in save()/delete(), in the services (409
    `state`) and, for whatever bypasses both (a queryset's update() or delete(), raw SQL), by the database's own
    triggers (migration 0005_payroll_v2). A correction goes in as a line of the next open period."""


def _closed(status) -> bool:
    return status in (PeriodStatus.FROZEN, PeriodStatus.PAID)


def period_closed(period_id, using: str = "default") -> bool:
    if not period_id:
        return False
    status = PayrollPeriod.objects.db_manager(using).filter(id=period_id).values_list("status", flat=True).first()
    return bool(status) and _closed(status)


def record_closed(record_id, using: str = "default") -> bool:
    if not record_id:
        return False
    status = PayrollRecord.objects.db_manager(using).filter(id=record_id).values_list("period__status", flat=True).first()
    return bool(status) and _closed(status)


class ClosedGuard(models.Model):
    """save() and delete() refuse while the row's period is closed (`_closed_now`), as it is now and as it was."""

    class Meta:
        abstract = True

    def _closed_now(self, using: str) -> bool:      # pragma: no cover — every subclass says how
        raise NotImplementedError

    def _refuse_if_closed(self, using: str) -> None:
        if self._closed_now(using):
            raise PeriodClosed(f"{type(self).__name__}: the period is closed")
        if self.pk is not None:
            before = type(self).objects.db_manager(using).filter(pk=self.pk).first()
            if before is not None and before._closed_now(using):
                raise PeriodClosed(f"{type(self).__name__}: the period is closed")

    def save(self, *args, **kwargs):
        self._refuse_if_closed(kwargs.get("using") or self._state.db or "default")
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        self._refuse_if_closed(kwargs.get("using") or self._state.db or "default")
        return super().delete(*args, **kwargs)


class PayrollRecord(ClosedGuard):
    """One employee × one period. Totals are kept so lists need no line sums; lines carry the breakdown. Read-only
    once its period is FROZEN or PAID (ClosedGuard here, triggers in the database)."""
    legacy_id = models.TextField(**LEGACY)
    period = models.ForeignKey(PayrollPeriod, on_delete=models.CASCADE, related_name="records")
    employee = models.ForeignKey("hr.EmployeeProfile", on_delete=models.CASCADE, related_name="payroll_records")
    currency = models.CharField(max_length=3, default="UZS")
    base_salary = models.BigIntegerField(default=0)
    actual = models.BigIntegerField(default=0, help_text="base salary prorated by worked days")
    gross = models.BigIntegerField(default=0)
    total_deductions = models.BigIntegerField(default=0, help_text="positive number")
    net = models.BigIntegerField(default=0)
    worked_days = models.PositiveSmallIntegerField(default=0)
    deficit_minutes = models.IntegerField(default=0)
    actual_minutes = models.IntegerField(default=0)
    carry_over_minutes = models.IntegerField(default=0)
    # 0010_payroll_fix2: why the base is what it is when it is not one salary for the whole period (a salary changed
    # inside it, or the last working day falls in it): the payslip's base line says it, Uzbek and Russian
    base_reason = models.TextField(blank=True, default="", help_text="the base split by days (Uzbek); empty: one salary, whole period")
    base_reason_ru = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "hr_payroll_record"
        constraints = [
            models.UniqueConstraint(fields=["period", "employee"], name="hr_payroll_record_unique"),
            models.CheckConstraint(condition=models.Q(net=models.F("gross") - models.F("total_deductions")), name="hr_payroll_record_net"),
        ]
        indexes = [models.Index(fields=["employee", "period"], name="hr_payroll_record_emp_period")]

    def _closed_now(self, using: str) -> bool:
        return period_closed(self.period_id, using)


class LineCategory(models.TextChoices):
    RECURRING = "RECURRING", "Recurring"
    ONE_OFF = "ONE_OFF", "One-off"
    OFFSET = "OFFSET", "Offset"
    OVERTIME = "OVERTIME", "Overtime"
    DEDUCTION = "DEDUCTION", "Deduction"
    # payroll v2 (2026-11-17): each amount the rules add is its own line with its reason
    COMMISSION = "COMMISSION", "Percent of own sales"
    KPI = "KPI", "KPI tier uplift"
    SENIORITY = "SENIORITY", "Seniority bonus"
    BONUS = "BONUS", "Bonus event"
    FINE = "FINE", "Fine event (manual or lateness)"
    ADVANCE = "ADVANCE", "Advance repayment"
    DEBT = "DEBT", "Debt repayment"
    CORRECTION = "CORRECTION", "Correction of a closed period"


# Which side of the payslip a line is on: earnings add to gross, deductions (negative amounts) to total deductions;
# OFFSET and CORRECTION are signed and go by their sign.
EARNING_CATEGORIES = frozenset({LineCategory.RECURRING, LineCategory.ONE_OFF, LineCategory.OVERTIME, LineCategory.COMMISSION,
                                LineCategory.KPI, LineCategory.SENIORITY, LineCategory.BONUS})
DEDUCTION_CATEGORIES = frozenset({LineCategory.DEDUCTION, LineCategory.FINE, LineCategory.ADVANCE, LineCategory.DEBT})
SIGNED_CATEGORIES = frozenset({LineCategory.OFFSET, LineCategory.CORRECTION})


def is_deduction(category: str, amount: int) -> bool:
    return category in DEDUCTION_CATEGORIES or (category in SIGNED_CATEGORIES and amount < 0)


class OvertimeType(models.TextChoices):
    REGULAR = "Regular", "Regular"
    WEEKEND = "Weekend", "Weekend"
    HOLIDAY = "Holiday", "Holiday"


class PayrollRecordLine(ClosedGuard):
    """One amount of a record: a recurring/one-off/offset item (signed), an overtime entry, or a deduction (negative).
    v2: every line says why in both languages (`label`/`reason` Uzbek, `label_ru`/`reason_ru` Russian)."""
    record = models.ForeignKey(PayrollRecord, on_delete=models.CASCADE, related_name="lines")
    category = models.TextField(choices=LineCategory.choices)
    label = models.TextField()
    label_ru = models.TextField(blank=True, default="")
    reason = models.TextField(blank=True, default="", help_text="why this amount (Uzbek): the rule and its inputs")
    reason_ru = models.TextField(blank=True, default="")
    amount = models.BigIntegerField(help_text="signed minor units")
    minutes = models.IntegerField(default=0, help_text="overtime only; signed")
    overtime_type = models.TextField(choices=OvertimeType.choices, blank=True, default="")
    component = models.ForeignKey(PayrollComponent, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    position = models.PositiveSmallIntegerField(default=0)

    class Meta:
        db_table = "hr_payroll_record_line"
        ordering = ["position", "id"]
        constraints = [
            models.CheckConstraint(condition=models.Q(category__in=LineCategory.values), name="hr_payroll_record_line_category"),
            models.CheckConstraint(condition=models.Q(overtime_type="") | models.Q(overtime_type__in=OvertimeType.values),
                                   name="hr_payroll_record_line_ot_type"),
        ]
        indexes = [models.Index(fields=["record", "category"], name="hr_payroll_line_record_cat")]

    def _closed_now(self, using: str) -> bool:
        return record_closed(self.record_id, using)


class PayslipStatus(models.TextChoices):
    PAID = "PAID", "Paid"
    PROCESSING = "PROCESSING", "Processing"


class Payslip(models.Model):
    """What the employee sees: issued from a record when the period is frozen (PROCESSING) and marked PAID with it."""
    legacy_id = models.TextField(**LEGACY)
    record = models.OneToOneField(PayrollRecord, on_delete=models.CASCADE, related_name="payslip")
    employee = models.ForeignKey("hr.EmployeeProfile", on_delete=models.CASCADE, related_name="payslips")
    period_start = models.DateField()
    period_end = models.DateField()
    pay_date = models.DateField()
    status = models.TextField(choices=PayslipStatus.choices, default=PayslipStatus.PROCESSING)
    currency = models.CharField(max_length=3, default="UZS")
    gross = models.BigIntegerField(default=0)
    total_deductions = models.BigIntegerField(default=0, help_text="negative, as shown")
    net = models.BigIntegerField(default=0)
    worked_days = models.PositiveSmallIntegerField(default=0)
    overtime_minutes = models.IntegerField(default=0)
    bank_name = models.TextField(blank=True, default="")
    account_masked = models.TextField(blank=True, default="", help_text="**** 1234 — never the full number")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "hr_payslip"
        ordering = ["-period_start"]
        constraints = [models.CheckConstraint(condition=models.Q(status__in=PayslipStatus.values), name="hr_payslip_status")]
        indexes = [models.Index(fields=["employee", "period_start"], name="hr_payslip_emp_period")]


class PayslipLine(ClosedGuard):
    payslip = models.ForeignKey(Payslip, on_delete=models.CASCADE, related_name="lines")
    kind = models.TextField(choices=ComponentKind.choices)
    label = models.TextField()
    label_ru = models.TextField(blank=True, default="")
    reason = models.TextField(blank=True, default="")
    reason_ru = models.TextField(blank=True, default="")
    category = models.TextField(blank=True, default="", help_text="the record line's category it came from")
    amount = models.BigIntegerField(help_text="signed minor units; deductions negative")
    position = models.PositiveSmallIntegerField(default=0)

    class Meta:
        db_table = "hr_payslip_line"
        ordering = ["position", "id"]
        constraints = [models.CheckConstraint(condition=models.Q(kind__in=ComponentKind.values), name="hr_payslip_line_kind")]

    def _closed_now(self, using: str) -> bool:
        record_id = Payslip.objects.db_manager(using).filter(id=self.payslip_id).values_list("record_id", flat=True).first()
        return record_closed(record_id, using)


# ====================================================================== payroll v2 (2026-11-17)
# Fines and bonuses (a catalog and events per person per period), advances and debts with their repayments, sales per
# seller per month (imported from Excel/CSV) for the percent-of-sales component, KPI tiers, seniority and lateness
# rules. Money is minor units (BigInteger), percents are Decimals; services compute with Decimal, never float.

class AdjustmentKind(models.TextChoices):
    FINE = "FINE", "Fine"
    BONUS = "BONUS", "Bonus"
    CORRECTION = "CORRECTION", "Correction of a closed period (signed)"


class AdjustmentType(models.Model):
    """The fines (and bonuses) catalog: what each is for, a fixed amount or a percent (a fine: of the month's gross; a
    bonus: of the base salary), and which web roles may apply it (empty: whoever may edit payroll)."""
    key = models.TextField(unique=True)
    kind = models.TextField(choices=[(k, l) for k, l in AdjustmentKind.choices if k != "CORRECTION"], default=AdjustmentKind.FINE)
    label = models.TextField(help_text="what it is for (Uzbek)")
    label_ru = models.TextField(blank=True, default="")
    method = models.TextField(choices=[(ComponentMethod.FIXED, "Fixed amount"), (ComponentMethod.PERCENT, "Percent of base salary")],
                              default=ComponentMethod.FIXED)
    amount = models.BigIntegerField(default=0, help_text="minor units when FIXED")
    percent = models.DecimalField(max_digits=7, decimal_places=4, default=0,
                                  help_text="when PERCENT: a fine takes it of the month's gross, a bonus of the base salary")
    allowed_roles = models.JSONField(default=list, help_text="web role keys that may apply it; [] = anyone with hr.payroll.edit")
    active = models.BooleanField(default=True)
    position = models.PositiveSmallIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "hr_payroll_adjustment_type"
        ordering = ["position", "id"]
        constraints = [
            models.CheckConstraint(condition=models.Q(kind__in=["FINE", "BONUS"]), name="hr_payroll_adj_type_kind"),
            models.CheckConstraint(condition=models.Q(method__in=["FIXED", "PERCENT"]), name="hr_payroll_adj_type_method"),
            models.CheckConstraint(condition=models.Q(amount__gte=0), name="hr_payroll_adj_type_amount"),
            models.CheckConstraint(condition=models.Q(percent__gte=0, percent__lte=100), name="hr_payroll_adj_type_percent"),
        ]


class AdjustmentSource(models.TextChoices):
    MANUAL = "MANUAL", "Added by HR"
    ATTENDANCE = "ATTENDANCE", "Lateness from attendance (automatic)"
    AGENT = "AGENT", "Added by an agent on an approval"


class AdjustmentStatus(models.TextChoices):
    ACTIVE = "ACTIVE", "Active"
    CANCELLED = "CANCELLED", "Cancelled"


class PayrollAdjustment(ClosedGuard):
    """One fine, bonus or correction for one person in one period. FINE/BONUS amounts are positive (the kind gives the
    side); a CORRECTION is signed and names the closed period it corrects. `effective_amount` is what the last
    calculation put on the payslip (signed, minor units). An automatic lateness fine (source ATTENDANCE) is rebuilt by
    every calculation of an open period; a cancelled one stays cancelled."""
    employee = models.ForeignKey("hr.EmployeeProfile", on_delete=models.CASCADE, related_name="payroll_adjustments")
    period = models.ForeignKey(PayrollPeriod, on_delete=models.CASCADE, related_name="adjustments")
    kind = models.TextField(choices=AdjustmentKind.choices)
    type = models.ForeignKey(AdjustmentType, null=True, blank=True, on_delete=models.PROTECT, related_name="events")
    reason = models.TextField(blank=True, default="")
    reason_ru = models.TextField(blank=True, default="")
    method = models.TextField(default=ComponentMethod.FIXED)
    amount = models.BigIntegerField(default=0, help_text="minor units; FINE/BONUS ≥ 0, CORRECTION signed")
    percent = models.DecimalField(max_digits=7, decimal_places=4, default=0)
    effective_amount = models.BigIntegerField(null=True, blank=True, help_text="signed effect on net at the last calculation")
    source = models.TextField(choices=AdjustmentSource.choices, default=AdjustmentSource.MANUAL)
    status = models.TextField(choices=AdjustmentStatus.choices, default=AdjustmentStatus.ACTIVE)
    occurred_on = models.DateField(null=True, blank=True)
    note = models.TextField(blank=True, default="")
    detail = models.JSONField(default=dict, help_text="ATTENDANCE: {unit, units, days: [{date, minutes}]}")
    corrects_period = models.ForeignKey(PayrollPeriod, null=True, blank=True, on_delete=models.PROTECT, related_name="corrections")
    created_by = models.TextField(blank=True, default="", help_text="web user name or agent:<id>")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "hr_payroll_adjustment"
        ordering = ["period_id", "employee_id", "id"]
        constraints = [
            models.CheckConstraint(condition=models.Q(kind__in=AdjustmentKind.values), name="hr_payroll_adj_kind"),
            models.CheckConstraint(condition=models.Q(source__in=AdjustmentSource.values), name="hr_payroll_adj_source"),
            models.CheckConstraint(condition=models.Q(status__in=AdjustmentStatus.values), name="hr_payroll_adj_status"),
            models.CheckConstraint(condition=models.Q(method__in=["FIXED", "PERCENT"]), name="hr_payroll_adj_method"),
            models.CheckConstraint(condition=models.Q(kind="CORRECTION") | models.Q(amount__gte=0), name="hr_payroll_adj_amount_sign"),
            models.CheckConstraint(condition=models.Q(percent__gte=0, percent__lte=100), name="hr_payroll_adj_percent"),
            models.CheckConstraint(condition=~models.Q(kind="CORRECTION") | models.Q(corrects_period__isnull=False),
                                   name="hr_payroll_adj_correction_period"),
        ]
        indexes = [models.Index(fields=["period", "employee"], name="hr_payroll_adj_period_emp"),
                   models.Index(fields=["employee", "period"], name="hr_payroll_adj_emp_period")]

    def _closed_now(self, using: str) -> bool:
        return period_closed(self.period_id, using)


class AdvanceKind(models.TextChoices):
    ADVANCE = "ADVANCE", "Advance on salary"
    DEBT = "DEBT", "Debt (a loan, a shortage, damage)"


class AdvanceStatus(models.TextChoices):
    OPEN = "OPEN", "Being repaid"
    CLOSED = "CLOSED", "Repaid"
    CANCELLED = "CANCELLED", "Cancelled"


class Advance(models.Model):
    """An advance or a debt a person repays from their pay: `installment` a month from `start_month` until the
    balance (principal − repayments) is zero. What one month cannot take (the net is too small) stays in the balance
    and is carried to the next."""
    employee = models.ForeignKey("hr.EmployeeProfile", on_delete=models.CASCADE, related_name="payroll_advances")
    kind = models.TextField(choices=AdvanceKind.choices, default=AdvanceKind.ADVANCE)
    label = models.TextField(blank=True, default="")
    principal = models.BigIntegerField(help_text="minor units, > 0")
    installment = models.BigIntegerField(help_text="minor units a month, > 0")
    start_month = models.DateField(help_text="the first day of the first month it is repaid in")
    issued_on = models.DateField()
    status = models.TextField(choices=AdvanceStatus.choices, default=AdvanceStatus.OPEN)
    created_by = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "hr_payroll_advance"
        ordering = ["-issued_on", "-id"]
        constraints = [
            models.CheckConstraint(condition=models.Q(kind__in=AdvanceKind.values), name="hr_payroll_advance_kind"),
            models.CheckConstraint(condition=models.Q(status__in=AdvanceStatus.values), name="hr_payroll_advance_status"),
            models.CheckConstraint(condition=models.Q(principal__gt=0), name="hr_payroll_advance_principal"),
            models.CheckConstraint(condition=models.Q(installment__gt=0), name="hr_payroll_advance_installment"),
        ]
        indexes = [models.Index(fields=["employee", "status"], name="hr_payroll_advance_emp_status")]


class AdvanceRepayment(ClosedGuard):
    """What one period took of an advance or a debt (written by the calculation; fixed once the period is closed)."""
    advance = models.ForeignKey(Advance, on_delete=models.CASCADE, related_name="repayments")
    period = models.ForeignKey(PayrollPeriod, on_delete=models.CASCADE, related_name="repayments")
    amount = models.BigIntegerField(help_text="minor units, > 0")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "hr_payroll_advance_repayment"
        ordering = ["period_id", "id"]
        constraints = [
            models.UniqueConstraint(fields=["advance", "period"], name="hr_payroll_repayment_once"),
            models.CheckConstraint(condition=models.Q(amount__gt=0), name="hr_payroll_repayment_amount"),
        ]
        indexes = [models.Index(fields=["period"], name="hr_payroll_repayment_period")]

    def _closed_now(self, using: str) -> bool:
        return period_closed(self.period_id, using)


class SalesImport(models.Model):
    """One Excel/CSV file of sales read on the page: which columns were used and what matched (never the file itself)."""
    file_name = models.TextField()
    sheet = models.TextField(blank=True, default="")
    mapping = models.JSONField(default=dict, help_text="{seller, amount, date} → the file's column names")
    months = models.JSONField(default=list)
    rows = models.PositiveIntegerField(default=0)
    matched = models.PositiveIntegerField(default=0)
    unmatched = models.PositiveIntegerField(default=0)
    created_by = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "hr_payroll_sales_import"
        ordering = ["-created_at", "-id"]


class SalesFigure(models.Model):
    """One seller's own sales in one month (minor units): what the percent-of-sales component and the KPI tiers read.
    An import replaces the month's figure; a closed month's figures never change (the services and a trigger)."""
    employee = models.ForeignKey("hr.EmployeeProfile", on_delete=models.CASCADE, related_name="sales_figures")
    month = models.DateField(help_text="the first day of the month")
    amount = models.BigIntegerField(help_text="minor units")
    rows = models.PositiveIntegerField(default=0)
    source = models.ForeignKey(SalesImport, null=True, blank=True, on_delete=models.PROTECT, related_name="figures")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "hr_payroll_sales"
        ordering = ["month", "employee_id"]
        constraints = [
            models.UniqueConstraint(fields=["employee", "month"], name="hr_payroll_sales_once"),
            models.CheckConstraint(condition=models.Q(amount__gte=0), name="hr_payroll_sales_amount"),
        ]
        indexes = [models.Index(fields=["month"], name="hr_payroll_sales_month")]


class KpiTier(models.Model):
    """A KPI tier of a percent-of-sales component: when the month's own sales reach `min_sales`, the rate is `percent`
    (the highest tier reached wins; the payslip shows the base line and the uplift as its own line)."""
    component = models.ForeignKey(PayrollComponent, on_delete=models.CASCADE, related_name="kpi_tiers")
    min_sales = models.BigIntegerField(help_text="minor units")
    percent = models.DecimalField(max_digits=7, decimal_places=4)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "hr_payroll_kpi_tier"
        ordering = ["component_id", "min_sales"]
        constraints = [
            models.UniqueConstraint(fields=["component", "min_sales"], name="hr_payroll_kpi_tier_once"),
            models.CheckConstraint(condition=models.Q(min_sales__gt=0), name="hr_payroll_kpi_tier_min"),
            models.CheckConstraint(condition=models.Q(percent__gte=0, percent__lte=100), name="hr_payroll_kpi_tier_percent"),
        ]


class SeniorityRepeat(models.TextChoices):
    MONTHLY = "MONTHLY", "Every month once reached (only the highest rule)"
    ONCE = "ONCE", "Once, in the month it is reached"


class SeniorityRule(models.Model):
    """A seniority bonus: after `months` of work (from the hire date), `amount` — every month or once."""
    months = models.PositiveSmallIntegerField()
    amount = models.BigIntegerField(help_text="minor units")
    repeat = models.TextField(choices=SeniorityRepeat.choices, default=SeniorityRepeat.MONTHLY)
    label = models.TextField(blank=True, default="")
    label_ru = models.TextField(blank=True, default="")
    active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "hr_payroll_seniority_rule"
        ordering = ["months", "id"]
        constraints = [
            models.UniqueConstraint(fields=["months", "repeat"], name="hr_payroll_seniority_once"),
            models.CheckConstraint(condition=models.Q(months__gte=1, months__lte=600), name="hr_payroll_seniority_months"),
            models.CheckConstraint(condition=models.Q(amount__gt=0), name="hr_payroll_seniority_amount"),
            models.CheckConstraint(condition=models.Q(repeat__in=SeniorityRepeat.values), name="hr_payroll_seniority_repeat"),
        ]


class LatenessUnit(models.TextChoices):
    MINUTE = "MINUTE", "Per minute late"
    HOUR = "HOUR", "Per started hour of each late day"
    DAY = "DAY", "Per late day"


class LatenessRule(models.Model):
    """One row: the automatic lateness fine read from the attendance module at each calculation."""
    enabled = models.BooleanField(default=False)
    unit = models.TextField(choices=LatenessUnit.choices, default=LatenessUnit.DAY)
    amount = models.BigIntegerField(default=0, help_text="minor units per unit")
    grace_minutes = models.PositiveSmallIntegerField(default=0, help_text="a day late by this much or less is not counted")
    monthly_cap = models.BigIntegerField(default=0, help_text="minor units; 0 = no cap")
    label = models.TextField(default="Kechikish jarimasi")
    label_ru = models.TextField(default="Штраф за опоздание")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "hr_payroll_lateness_rule"
        constraints = [
            models.CheckConstraint(condition=models.Q(unit__in=LatenessUnit.values), name="hr_payroll_lateness_unit"),
            models.CheckConstraint(condition=models.Q(amount__gte=0, monthly_cap__gte=0), name="hr_payroll_lateness_amounts"),
            models.CheckConstraint(condition=models.Q(grace_minutes__lte=600), name="hr_payroll_lateness_grace"),
        ]


class SalaryChange(models.Model):
    """Every change of a person's base salary, kept: from what to what, from which day, who changed it and why — so
    a change is visible, never silent. Written by services.save_profile. A period pays each salary for the calendar days
    it was in force (calc.base_pay, 18.11): a change from 01.01.2027 never touches November; one from 25.11 pays 6 of
    November's 30 days."""
    employee = models.ForeignKey("hr.EmployeeProfile", on_delete=models.CASCADE, related_name="salary_changes")
    old_amount = models.BigIntegerField(help_text="minor units")
    new_amount = models.BigIntegerField(help_text="minor units")
    effective_from = models.DateField()
    reason = models.TextField(blank=True, default="")
    changed_by = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "hr_payroll_salary_change"
        ordering = ["-effective_from", "-id"]
        constraints = [models.CheckConstraint(condition=models.Q(old_amount__gte=0, new_amount__gte=0), name="hr_payroll_salary_change_amounts")]
        indexes = [models.Index(fields=["employee", "-effective_from"], name="hr_payroll_salary_change_emp")]


# ====================================================================== the month's payroll sheet (owner 20.11)
# "Ish haqi → Xodimlar ish haqi": every employee of a month in one table built from the people and the rules (never
# empty), its columns configurable (hide; add a manual number or a formula), a bonus given from the row, the month
# closed in three confirmations into the archive (a snapshot of its inputs and columns), a closed month changed only
# after finance approves a request, every change kept with before/after for ever. Money: whole so'm (BigInteger).

class SheetConfig(models.Model):
    """One row: the sheet's columns for the company (hidden keys, own columns) and the default KPI percent."""
    hidden = models.JSONField(default=list, help_text="column keys not shown")
    custom_columns = models.JSONField(default=list, help_text="[{key, label, kind: manual|formula, formula, format: money|number}]")
    kpi_percent = models.DecimalField(max_digits=6, decimal_places=2, default=10, help_text="KPI = oklad_davomat × this % (a person's own % overrides)")
    order = models.JSONField(default=list, blank=True, help_text="column keys in the order shown; the rest keep their place after")
    updated_by = models.TextField(blank=True, default="")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "hr_payroll_sheet_config"
        constraints = [models.CheckConstraint(condition=models.Q(kpi_percent__gte=0, kpi_percent__lte=100), name="hr_payroll_sheet_config_kpi")]


class SheetMonthStatus(models.TextChoices):
    OPEN = "OPEN", "Open"
    CLOSED = "CLOSED", "Closed (archive, read-only)"


class SheetMonth(models.Model):
    """A month of the sheet once it is closed: its snapshot (the columns and every row's inputs at closing; the values
    are computed from them by sheet.compute, the same function the open month and the finance API use)."""
    month = models.DateField(unique=True, help_text="the first day of the month")
    status = models.TextField(choices=SheetMonthStatus.choices, default=SheetMonthStatus.OPEN)
    snapshot = models.JSONField(default=dict, help_text="{columns, hidden, kpiPercent, rows: [inputs]}")
    closed_at = models.DateTimeField(null=True, blank=True)
    closed_by = models.TextField(blank=True, default="")
    edited = models.BooleanField(default=False, help_text="changed after closing (with finance's approval)")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "hr_payroll_sheet_month"
        ordering = ["-month"]
        constraints = [models.CheckConstraint(condition=models.Q(status__in=SheetMonthStatus.values), name="hr_payroll_sheet_month_status")]


class SheetBonus(models.Model):
    """A bonus given from a person's row of an open month (whole so'm, with its reason)."""
    month = models.DateField()
    employee = models.ForeignKey("hr.EmployeeProfile", on_delete=models.CASCADE, related_name="sheet_bonuses")
    amount = models.BigIntegerField()
    reason = models.TextField()
    created_by = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    cancelled_at = models.DateTimeField(null=True, blank=True)
    cancelled_by = models.TextField(blank=True, default="")

    class Meta:
        db_table = "hr_payroll_sheet_bonus"
        ordering = ["month", "employee_id", "id"]
        constraints = [models.CheckConstraint(condition=models.Q(amount__gt=0), name="hr_payroll_sheet_bonus_amount")]
        indexes = [models.Index(fields=["month", "employee"], name="hr_payroll_sheet_bonus_month")]


class SheetCell(models.Model):
    """A typed value of one person's cell in an open month: a manual column, a person's KPI %, the card amount when
    typed or imported (source "manual" | "1c")."""
    month = models.DateField()
    employee = models.ForeignKey("hr.EmployeeProfile", on_delete=models.CASCADE, related_name="sheet_cells")
    column = models.TextField()
    value = models.DecimalField(max_digits=18, decimal_places=2)
    source = models.TextField(default="manual")
    updated_by = models.TextField(blank=True, default="")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "hr_payroll_sheet_cell"
        constraints = [models.UniqueConstraint(fields=["month", "employee", "column"], name="hr_payroll_sheet_cell_once")]
        indexes = [models.Index(fields=["month"], name="hr_payroll_sheet_cell_month")]


class EditRequestStatus(models.TextChoices):
    PENDING = "PENDING", "Waiting for finance"
    APPROVED = "APPROVED", "Approved: HR may change the month"
    REJECTED = "REJECTED", "Rejected by finance"
    DONE = "DONE", "HR finished the changes"


class SheetEditRequest(models.Model):
    """HR asks finance to change a closed month (the reason is required); finance approves or rejects; an approved
    request lets HR change the month until HR finishes it. Never deleted."""
    month = models.ForeignKey(SheetMonth, on_delete=models.PROTECT, related_name="edit_requests")
    reason = models.TextField()
    status = models.TextField(choices=EditRequestStatus.choices, default=EditRequestStatus.PENDING)
    requested_by = models.TextField()
    requested_at = models.DateTimeField(auto_now_add=True)
    decided_by = models.TextField(blank=True, default="")
    decided_at = models.DateTimeField(null=True, blank=True)
    decision_note = models.TextField(blank=True, default="")
    finished_at = models.DateTimeField(null=True, blank=True)
    changes_count = models.PositiveIntegerField(default=0)

    class Meta:
        db_table = "hr_payroll_sheet_edit_request"
        ordering = ["-requested_at", "-id"]
        constraints = [models.CheckConstraint(condition=models.Q(status__in=EditRequestStatus.values), name="hr_payroll_sheet_edit_request_status")]


class SheetChange(models.Model):
    """One change of a closed month (or of an open month's cell or bonus): what, whose, before and after, who, when,
    under which approved request. Kept for ever."""
    month = models.DateField()
    request = models.ForeignKey(SheetEditRequest, null=True, blank=True, on_delete=models.PROTECT, related_name="changes")
    employee = models.ForeignKey("hr.EmployeeProfile", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    employee_name = models.TextField(blank=True, default="")
    column = models.TextField()
    before = models.TextField(blank=True, default="")
    after = models.TextField(blank=True, default="")
    total_before = models.BigIntegerField(null=True, blank=True, help_text="the row's qoʻlga before")
    total_after = models.BigIntegerField(null=True, blank=True)
    note = models.TextField(blank=True, default="")
    changed_by = models.TextField(blank=True, default="")
    changed_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "hr_payroll_sheet_change"
        ordering = ["-changed_at", "-id"]
        indexes = [models.Index(fields=["month", "-changed_at"], name="hr_payroll_sheet_change_month")]
