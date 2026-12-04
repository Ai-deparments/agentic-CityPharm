"""Attendance (DATABASE_DESIGN.md V5__attendance, DOMAIN_MODEL.md → Attendance): one record per employee and day,
its clock sessions, the one settings row, the geofenced locations, QR tokens (hash only) and paid-time adjustments.

No org_id: the database is the company. Minutes are integers; `work_date` is the day in the location's (else the
office's, else the company's) timezone, kept on the record as `timezone`. Nothing here is personal data beyond the
employee link; coordinates of a session are never stored (the platform's attendance package dropped them too).
"""

from __future__ import annotations

from django.conf import settings
from django.db import models
from django.db.models import Q

from hrapp.apps.core.db import length_between

LEGACY = dict(max_length=64, unique=True, null=True, blank=True, help_text="the demo seed id (seed alias)")


class HoursCalculation(models.TextChoices):
    EVERY_VALID = "EVERY_VALID", "Every valid session"
    FIRST_LAST = "FIRST_LAST", "First clock-in to last clock-out"


class CycleUnit(models.TextChoices):
    WEEKLY = "WEEKLY", "Weekly"
    MONTHLY = "MONTHLY", "Monthly"


class QrUnit(models.TextChoices):
    SECOND = "SECOND", "Second"
    MINUTE = "MINUTE", "Minute"
    HOUR = "HOUR", "Hour"


class QrSecurity(models.TextChoices):
    PUBLIC_URL = "PUBLIC_URL", "Public URL"
    SIGNED_IN = "SIGNED_IN", "Signed in"
    OFFICE_NETWORK = "OFFICE_NETWORK", "Office network"


class ClockDevice(models.TextChoices):
    DESKTOP = "DESKTOP", "Desktop"
    MOBILE = "MOBILE", "Mobile"


class LocationPolicy(models.TextChoices):
    DENY_OUTSIDE = "DENY_OUTSIDE", "Deny outside"
    ALLOW_WITH_NOTE = "ALLOW_WITH_NOTE", "Allow with a note"
    ALLOW_ANYWHERE = "ALLOW_ANYWHERE", "Allow anywhere"


class RecordKind(models.TextChoices):
    """The UI's `kind` (ON_TIME | LATE | ABSENT) plus the days that are neither worked nor missed."""
    ON_TIME = "ON_TIME", "On time"
    LATE = "LATE", "Late"
    ABSENT = "ABSENT", "Absent"
    ON_LEAVE = "ON_LEAVE", "On leave"
    HOLIDAY = "HOLIDAY", "Holiday"


class RecordStatus(models.TextChoices):
    PENDING = "PENDING", "Pending"
    APPROVED = "APPROVED", "Approved"
    REJECTED = "REJECTED", "Rejected"


class SessionSource(models.TextChoices):
    WEB = "WEB", "Web clock button"
    QR = "QR", "QR code"
    TELEGRAM = "TELEGRAM", "Telegram check-in (checkin_marks)"
    MANUAL = "MANUAL", "Entered by HR"
    SEED = "SEED", "Seed data"
    TURNIKET = "TURNIKET", "Turnstile (TimePay Face ID)"


class AttendanceSettings(models.Model):
    """One row (the Settings → Attendance page); `attendance.services.settings()` makes it with the UI's defaults."""
    legacy_id = models.TextField(**LEGACY)
    hours_calculation = models.TextField(choices=HoursCalculation.choices, default=HoursCalculation.EVERY_VALID)
    cycle_start_date = models.DateField()
    cycle_every = models.PositiveSmallIntegerField(default=1)
    cycle_unit = models.TextField(choices=CycleUnit.choices, default=CycleUnit.MONTHLY)
    repeat_on = models.TextField(default="1")
    office = models.ForeignKey("hr.Office", null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
                               help_text="null = every office")
    qr_every = models.PositiveSmallIntegerField(default=5)
    qr_unit = models.TextField(choices=QrUnit.choices, default=QrUnit.SECOND)
    qr_security = models.TextField(choices=QrSecurity.choices, default=QrSecurity.PUBLIC_URL)
    edit_window_days = models.PositiveSmallIntegerField(default=31)
    late_after = models.TimeField(default="08:00")
    auto_close_hours = models.PositiveSmallIntegerField(
        default=3, help_text="an open session is closed by itself this many hours after the person's scheduled end "
                             "(at that end, marked auto_closed); the check-in Mini App, 20.11")
    photo_required = models.BooleanField(
        default=True, help_text="«Keldim» and «Ketdim» in the Mini App need a selfie from the front camera (owner 21.11); "
                                "the photo is a file in the company's HR files, its name on the session")
    version = models.IntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "hr_attendance_settings"
        constraints = [
            models.CheckConstraint(condition=Q(hours_calculation__in=HoursCalculation.values), name="hr_attendance_settings_hours_calculation"),
            models.CheckConstraint(condition=Q(cycle_unit__in=CycleUnit.values), name="hr_attendance_settings_cycle_unit"),
            models.CheckConstraint(condition=Q(cycle_every__in=[1, 2, 3, 4, 6, 12]), name="hr_attendance_settings_cycle_every"),
            models.CheckConstraint(condition=Q(qr_unit__in=QrUnit.values), name="hr_attendance_settings_qr_unit"),
            models.CheckConstraint(condition=Q(qr_security__in=QrSecurity.values), name="hr_attendance_settings_qr_security"),
            models.CheckConstraint(condition=Q(qr_every__in=[1, 5, 10, 15, 30, 60]), name="hr_attendance_settings_qr_every"),
            models.CheckConstraint(condition=Q(repeat_on__regex=r"^(MONDAY|TUESDAY|WEDNESDAY|THURSDAY|FRIDAY|SATURDAY|SUNDAY|[1-9]|[12][0-9]|3[01]|LAST)$"),
                                   name="hr_attendance_settings_repeat_on"),
        ]


class AttendanceLocation(models.Model):
    """A place people clock in at: which devices, QR, geofence (radius in km around the address), and what happens
    outside it. Soft-deleted so old sessions keep their place."""
    legacy_id = models.TextField(**LEGACY)
    name = models.TextField()
    office = models.ForeignKey("hr.Office", null=True, blank=True, on_delete=models.SET_NULL, related_name="attendance_locations")
    devices = models.JSONField(default=list, help_text='["DESKTOP", "MOBILE"]')
    qr_code = models.BooleanField(default=False)
    geofencing = models.BooleanField(default=False)
    address = models.TextField(blank=True, default="")
    latitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    longitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    radius_km = models.DecimalField(max_digits=5, decimal_places=2, default=1)
    policy = models.TextField(choices=LocationPolicy.choices, default=LocationPolicy.DENY_OUTSIDE)
    timezone = models.TextField(default="Asia/Tashkent")
    version = models.IntegerField(default=0)
    deleted_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "hr_attendance_location"
        ordering = ["name"]
        constraints = [
            models.CheckConstraint(condition=Q(policy__in=LocationPolicy.values), name="hr_attendance_location_policy"),
            models.CheckConstraint(condition=Q(radius_km__gt=0) & Q(radius_km__lte=50), name="hr_attendance_location_radius_km"),
        ]
        indexes = [models.Index(fields=["office", "deleted_at"], name="hr_att_location_office_live")]


class AttendanceRecord(models.Model):
    """One employee's one day: kind, schedule and logged/paid/overtime minutes, and its approval state."""
    legacy_id = models.TextField(**LEGACY)
    employee = models.ForeignKey("hr.EmployeeProfile", on_delete=models.PROTECT, related_name="attendance_records")
    work_date = models.DateField()
    kind = models.TextField(choices=RecordKind.choices, default=RecordKind.ON_TIME)
    schedule_min = models.IntegerField(default=480)
    logged_min = models.IntegerField(default=0)
    paid_min = models.IntegerField(default=0)
    overtime_min = models.IntegerField(default=0)
    status = models.TextField(choices=RecordStatus.choices, default=RecordStatus.PENDING)
    approved_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    approved_at = models.DateTimeField(null=True, blank=True)
    reject_reason = models.TextField(null=True, blank=True)
    note = models.TextField(null=True, blank=True)
    timezone = models.TextField(default="Asia/Tashkent")
    version = models.IntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "hr_attendance_record"
        ordering = ["-work_date"]
        constraints = [
            models.UniqueConstraint(fields=["employee", "work_date"], name="hr_attendance_record_emp_date"),
            models.CheckConstraint(condition=Q(kind__in=RecordKind.values), name="hr_attendance_record_kind"),
            models.CheckConstraint(condition=Q(status__in=RecordStatus.values), name="hr_attendance_record_status"),
            models.CheckConstraint(condition=Q(schedule_min__gte=0) & Q(logged_min__gte=0) & Q(paid_min__gte=0) & Q(overtime_min__gte=0),
                                   name="hr_attendance_record_minutes"),
            models.CheckConstraint(condition=Q(note__isnull=True) | Q(note__regex=r"^.{0,200}$"), name="hr_attendance_record_note_len"),
        ]
        indexes = [
            models.Index(fields=["work_date", "status"], name="hr_att_record_date_status"),
            models.Index(fields=["work_date", "kind"], name="hr_att_record_date_kind"),
        ]


class AttendanceSession(models.Model):
    """A clock-in/clock-out pair (`clock_session` in the design). At most one open session per employee. Where it
    happened is a location (and the place name shown), never coordinates."""
    employee = models.ForeignKey("hr.EmployeeProfile", on_delete=models.PROTECT, related_name="attendance_sessions")
    record = models.ForeignKey(AttendanceRecord, null=True, blank=True, on_delete=models.SET_NULL, related_name="sessions")
    work_date = models.DateField()
    clock_in_at = models.DateTimeField()
    clock_out_at = models.DateTimeField(null=True, blank=True)
    clock_in_location = models.ForeignKey(AttendanceLocation, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    clock_out_location = models.ForeignKey(AttendanceLocation, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    clock_in_place = models.TextField(blank=True, default="", help_text="the place name shown in the UI's location cell")
    clock_out_place = models.TextField(blank=True, default="")
    device = models.TextField(choices=ClockDevice.choices, null=True, blank=True)
    source = models.TextField(choices=SessionSource.choices, default=SessionSource.WEB)
    qr_token = models.ForeignKey("hr.AttendanceQrToken", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    note = models.TextField(null=True, blank=True)
    # the check-in Mini App (20.11): how far from the branch and how sure the phone was — never the position itself
    in_distance_m = models.IntegerField(null=True, blank=True)
    in_accuracy_m = models.IntegerField(null=True, blank=True)
    out_distance_m = models.IntegerField(null=True, blank=True)
    out_accuracy_m = models.IntegerField(null=True, blank=True)
    auto_closed = models.BooleanField(default=False, help_text="nobody checked out: closed at the scheduled end")
    # the selfie taken at the mark (owner 21.11): the stored file's name under the HR files folder (files.keep), never
    # the bytes in the database; "" = no photo (photo not required then, or a mark from elsewhere)
    in_photo = models.TextField(blank=True, default="")
    out_photo = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "hr_attendance_session"
        ordering = ["clock_in_at"]
        constraints = [
            models.UniqueConstraint(fields=["employee"], condition=Q(clock_out_at__isnull=True), name="hr_attendance_session_open"),
            models.CheckConstraint(condition=Q(clock_out_at__isnull=True) | Q(clock_out_at__gte=models.F("clock_in_at")), name="hr_attendance_session_order"),
            models.CheckConstraint(condition=Q(source__in=SessionSource.values), name="hr_attendance_session_source"),
            models.CheckConstraint(condition=Q(device__isnull=True) | Q(device__in=ClockDevice.values), name="hr_attendance_session_device"),
        ]
        indexes = [models.Index(fields=["employee", "-work_date"], name="hr_att_session_emp_date")]


class PaidTimeAdjustment(models.Model):
    """The Edit Paid Time modal: what was asked, by whom, and the decision (the record goes back to PENDING)."""
    record = models.ForeignKey(AttendanceRecord, on_delete=models.CASCADE, related_name="adjustments")
    requested_paid_min = models.IntegerField()
    note = models.TextField(null=True, blank=True)
    requested_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    requested_at = models.DateTimeField()
    status = models.TextField(choices=RecordStatus.choices, default=RecordStatus.PENDING)
    decided_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    decided_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "hr_attendance_paid_time_adjustment"
        constraints = [
            models.CheckConstraint(condition=Q(requested_paid_min__gte=0) & Q(requested_paid_min__lte=1440), name="hr_attendance_pta_minutes"),
            models.CheckConstraint(condition=Q(status__in=RecordStatus.values), name="hr_attendance_pta_status"),
        ]
        indexes = [models.Index(fields=["record", "-requested_at"], name="hr_att_pta_record")]


class AttendanceQrToken(models.Model):
    """A QR token shown on the kiosk: only its SHA-256 is kept; it expires after the settings' interval."""
    location = models.ForeignKey(AttendanceLocation, null=True, blank=True, on_delete=models.CASCADE, related_name="qr_tokens")
    token_hash = models.TextField(unique=True)
    generated_at = models.DateTimeField()
    expires_at = models.DateTimeField()
    consumed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "hr_attendance_qr_token"
        indexes = [models.Index(fields=["location", "-expires_at"], name="hr_att_qr_location_expires")]


class CorrectionKind(models.TextChoices):
    FORGOT_IN = "FORGOT_IN", "Forgot to check in"
    FORGOT_OUT = "FORGOT_OUT", "Forgot to check out"
    OTHER = "OTHER", "Other"


class AttendanceCorrection(models.Model):
    """«Belgilashni unutdim»: an employee asks to fix one day's marks (times on the company's clock) with a reason;
    HR approves (the day's sessions are rewritten from it, source MANUAL, the record APPROVED) or rejects with a note.
    Never decided by the person themself (HrCaller.decides_for). Every step is also in the journal."""
    employee = models.ForeignKey("hr.EmployeeProfile", on_delete=models.CASCADE, related_name="attendance_corrections")
    work_date = models.DateField()
    kind = models.TextField(choices=CorrectionKind.choices, default=CorrectionKind.OTHER)
    clock_in = models.TimeField(null=True, blank=True)
    clock_out = models.TimeField(null=True, blank=True)
    reason = models.TextField()
    status = models.TextField(choices=RecordStatus.choices, default=RecordStatus.PENDING)
    requested_via = models.TextField(default="TMA")
    decided_by = models.TextField(null=True, blank=True, help_text="the decider's name as shown")
    decided_by_employee = models.ForeignKey("hr.EmployeeProfile", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    decided_at = models.DateTimeField(null=True, blank=True)
    decision_note = models.TextField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "hr_attendance_correction"
        ordering = ["-created_at"]
        constraints = [
            models.CheckConstraint(condition=Q(kind__in=CorrectionKind.values), name="hr_attendance_correction_kind"),
            models.CheckConstraint(condition=Q(status__in=RecordStatus.values), name="hr_attendance_correction_status"),
            models.CheckConstraint(condition=length_between("reason", 3, 300), name="hr_attendance_correction_reason"),
            models.CheckConstraint(condition=Q(clock_in__isnull=False) | Q(clock_out__isnull=False) | Q(kind="OTHER"),
                                   name="hr_attendance_correction_times"),
            models.UniqueConstraint(fields=["employee", "work_date"], condition=Q(status="PENDING"),
                                    name="hr_attendance_correction_one_pending"),
        ]
        indexes = [models.Index(fields=["status", "-created_at"], name="hr_att_corr_status")]


class AttendanceJournal(models.Model):
    """What happened to attendance and who did it: check-ins and outs (from where: TMA / WEB), refusals (outside the
    branch), auto-closing, correction requests and decisions. Ids and minutes only — never a position, never a reason
    text beyond the correction row itself."""
    at = models.DateTimeField()
    employee = models.ForeignKey("hr.EmployeeProfile", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    event = models.TextField()
    actor = models.TextField(default="", blank=True)
    detail = models.JSONField(default=dict, blank=True)

    class Meta:
        db_table = "hr_attendance_journal"
        ordering = ["-at"]
        indexes = [models.Index(fields=["employee", "-at"], name="hr_att_journal_emp")]


class TimePayMatch(models.TextChoices):
    """How a TimePay user got its employee (timepay.py): automatically by phone or by name, or by the owner by hand.
    MANUAL with no employee = the owner said «nobody»: never matched automatically again."""
    NONE = "", "Not matched"
    PHONE = "PHONE", "By phone"
    NAME = "NAME", "By name"
    MANUAL = "MANUAL", "By hand"


class TimePayUser(models.Model):
    """A TimePay (Hikvision Face ID through the TimePay cloud) user ↔ an employee. `timepay_id` is TimePay's own user
    id (the old HR's device_users key `timepay:<id>`). The name and the phone are what TimePay last sent: only to match
    and to show the owner who is not matched yet."""
    timepay_id = models.TextField(unique=True)
    employee = models.ForeignKey("hr.EmployeeProfile", null=True, blank=True, on_delete=models.SET_NULL,
                                 related_name="timepay_users")
    full_name = models.TextField(blank=True, default="")
    phone = models.TextField(blank=True, default="")
    matched_by = models.TextField(choices=TimePayMatch.choices, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "hr_timepay_user"
        ordering = ["full_name"]
        constraints = [
            models.CheckConstraint(condition=Q(matched_by__in=TimePayMatch.values), name="hr_timepay_user_matched_by"),
        ]

    def __str__(self) -> str:
        return f"timepay:{self.timepay_id} {self.full_name}".strip()


class TimePayEvent(models.Model):
    """Every turnstile pass TimePay gave us (the pull or the webhook), raw, never lost: matched ones carry the employee,
    unmatched ones (employee empty) wait for a mapping and are attached when it comes. `key` makes the same pass taken
    twice one row: "<timepay user id>|<day>|<HH:MM:SS>" (the old HR's UNIQUE(person_id, day, at)); a payload that could
    not be read is kept under "raw:<sha256 of it>" with `reason`."""
    key = models.TextField(unique=True)
    timepay_id = models.TextField(blank=True, default="")
    employee = models.ForeignKey("hr.EmployeeProfile", null=True, blank=True, on_delete=models.SET_NULL,
                                 related_name="timepay_events")
    work_date = models.DateField(null=True, blank=True)
    at = models.DateTimeField(null=True, blank=True, help_text="the pass, on the company's clock")
    direction = models.TextField(blank=True, default="", help_text="in | out | '' (TimePay's action IN / OUT)")
    full_name = models.TextField(blank=True, default="")
    branch_name = models.TextField(blank=True, default="")
    mode = models.TextField(blank=True, default="", help_text="TimePay's source, e.g. FACE_ID")
    via = models.TextField(default="pull", help_text="pull | webhook")
    reason = models.TextField(blank=True, default="", help_text="why it is not on anyone's day (unmatched, unreadable)")
    raw = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "hr_timepay_event"
        ordering = ["at"]
        indexes = [
            models.Index(fields=["work_date"], name="hr_timepay_event_day"),
            models.Index(fields=["employee", "work_date"], name="hr_timepay_event_emp_day"),
            models.Index(fields=["timepay_id"], name="hr_timepay_event_user"),
        ]
