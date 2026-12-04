"""Models of the comms module: notifications (+ preferences), internal messages, help center (FAQ, support tickets).

DATABASE_DESIGN.md V1 (notification, notification_preference), V10 (conversation, participant, message, reaction) and
V11 (faq_item, faq_like, support_ticket), flattened to the platform's rules: no org_id, BigAuto ids, legacy ids for the
frontend seeds. Reactions live as JSON on the message (one list of {emoji, employee_id}); receipts collapse into the
participant's last_read_at (DIRECT conversations only, the design's own suggestion).
"""

from __future__ import annotations

from django.conf import settings
from django.db import models

LEGACY = dict(max_length=64, unique=True, null=True, blank=True, help_text="the demo seed id (seed alias)")

MESSAGES_ENABLED = True            # the feature flag of the messages section (frontend-hr/features/messages)


# ----------------------------------------------------------------------------------------------- notifications


class NotificationKind(models.TextChoices):
    ALERT = "ALERT", "Alert"
    SYSTEM = "SYSTEM", "System"
    PEOPLE = "PEOPLE", "People"


class NotificationCategory(models.TextChoices):
    """The preference keys of the settings page (notifications.seed.ts PREFERENCES_SEED) plus a catch-all."""
    TIME_OFF = "time-off", "Time off"
    PERFORMANCE = "performance", "Performance"
    PAYROLL = "payroll", "Payroll"
    NEWS = "news", "News"
    JOBS = "jobs", "Jobs"
    SYSTEM = "system", "System"


class Notification(models.Model):
    """One item of the bell: always the recipient's own. A recipient is a web account or an employee (whose account may
    come later); at least one is set."""
    legacy_id = models.TextField(**LEGACY)
    recipient_user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.CASCADE,
                                       related_name="hr_notifications")
    recipient_employee = models.ForeignKey("hr.EmployeeProfile", null=True, blank=True, on_delete=models.CASCADE,
                                           related_name="notifications")
    kind = models.TextField(choices=NotificationKind.choices, default=NotificationKind.SYSTEM)
    category = models.TextField(choices=NotificationCategory.choices, default=NotificationCategory.SYSTEM)
    title = models.TextField()
    body = models.TextField(blank=True, default="")
    link = models.TextField(blank=True, default="", help_text="router path the item opens, e.g. /time-off")
    read_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "hr_notification"
        ordering = ["-created_at", "-id"]
        constraints = [
            models.CheckConstraint(condition=models.Q(kind__in=NotificationKind.values), name="hr_notification_kind"),
            models.CheckConstraint(condition=models.Q(category__in=NotificationCategory.values), name="hr_notification_category"),
            models.CheckConstraint(condition=models.Q(recipient_user__isnull=False) | models.Q(recipient_employee__isnull=False),
                                   name="hr_notification_recipient"),
        ]
        indexes = [
            models.Index(fields=["recipient_user", "read_at", "-created_at"], name="hr_notification_user_unread"),
            models.Index(fields=["recipient_employee", "read_at", "-created_at"], name="hr_notification_emp_unread"),
        ]

    @property
    def read(self) -> bool:
        return self.read_at is not None


class NotificationPreference(models.Model):
    """Per account and category: in-app on/off plus the delivery channels (e-mail, Telegram)."""
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="hr_notification_preferences")
    category = models.TextField(choices=NotificationCategory.choices)
    enabled = models.BooleanField(default=True)
    email_enabled = models.BooleanField(default=False)
    telegram_enabled = models.BooleanField(default=False)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "hr_notification_preference"
        constraints = [
            models.UniqueConstraint(fields=["user", "category"], name="hr_notification_pref_user_cat"),
            models.CheckConstraint(condition=models.Q(category__in=NotificationCategory.values), name="hr_notification_pref_category"),
        ]


# ----------------------------------------------------------------------------------------------- messages


class ThreadKind(models.TextChoices):
    DIRECT = "DIRECT", "Direct"
    GROUP = "GROUP", "Group"


class ChatThread(models.Model):
    legacy_id = models.TextField(**LEGACY)
    kind = models.TextField(choices=ThreadKind.choices, default=ThreadKind.DIRECT)
    direct_key = models.TextField(null=True, blank=True, unique=True,
                                  help_text="'<min employee id>:<max employee id>' of a DIRECT pair (idempotent)")
    title = models.TextField(blank=True, default="", help_text="GROUP threads only")
    last_message_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "hr_chat_thread"
        ordering = ["-last_message_at", "-id"]
        constraints = [models.CheckConstraint(condition=models.Q(kind__in=ThreadKind.values), name="hr_chat_thread_kind")]
        indexes = [models.Index(fields=["-last_message_at"], name="hr_chat_thread_last")]


class ChatParticipant(models.Model):
    thread = models.ForeignKey(ChatThread, on_delete=models.CASCADE, related_name="participants")
    employee = models.ForeignKey("hr.EmployeeProfile", on_delete=models.CASCADE, related_name="chat_participations")
    joined_at = models.DateTimeField(auto_now_add=True)
    muted = models.BooleanField(default=False)
    last_read_at = models.DateTimeField(null=True, blank=True)
    unread_count = models.PositiveIntegerField(default=0)

    class Meta:
        db_table = "hr_chat_participant"
        constraints = [models.UniqueConstraint(fields=["thread", "employee"], name="hr_chat_participant_unique")]
        indexes = [models.Index(fields=["employee", "muted"], name="hr_chat_participant_employee")]


class MessageKind(models.TextChoices):
    TEXT = "TEXT", "Text"
    VOICE = "VOICE", "Voice"
    IMAGE = "IMAGE", "Image"
    FILE = "FILE", "File"


class MessageStatus(models.TextChoices):
    SENT = "SENT", "Sent"
    DELIVERED = "DELIVERED", "Delivered"
    READ = "READ", "Read"


class ChatMessage(models.Model):
    legacy_id = models.TextField(**LEGACY)
    thread = models.ForeignKey(ChatThread, on_delete=models.CASCADE, related_name="messages")
    sender = models.ForeignKey("hr.EmployeeProfile", on_delete=models.PROTECT, related_name="sent_messages")
    kind = models.TextField(choices=MessageKind.choices, default=MessageKind.TEXT)
    text = models.TextField(blank=True, default="")
    attachments = models.JSONField(default=list, blank=True, help_text="[{url, name, size, mime}] — metadata only")
    duration_sec = models.PositiveIntegerField(null=True, blank=True)
    reactions = models.JSONField(default=list, blank=True, help_text="[{emoji, employee_id}]")
    status = models.TextField(choices=MessageStatus.choices, default=MessageStatus.SENT)
    sent_at = models.DateTimeField()

    class Meta:
        db_table = "hr_chat_message"
        ordering = ["sent_at", "id"]
        constraints = [
            models.CheckConstraint(condition=models.Q(kind__in=MessageKind.values), name="hr_chat_message_kind"),
            models.CheckConstraint(condition=models.Q(status__in=MessageStatus.values), name="hr_chat_message_status"),
        ]
        indexes = [models.Index(fields=["thread", "sent_at"], name="hr_chat_message_thread_sent")]


# ----------------------------------------------------------------------------------------------- help center


class Faq(models.Model):
    legacy_id = models.TextField(**LEGACY)
    question = models.TextField()
    answer = models.TextField()
    category = models.TextField(blank=True, default="general")
    sort_order = models.PositiveSmallIntegerField(default=0)
    published = models.BooleanField(default=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "hr_faq"
        ordering = ["sort_order", "id"]


class FaqLike(models.Model):
    faq = models.ForeignKey(Faq, on_delete=models.CASCADE, related_name="likes")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="hr_faq_likes")
    at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "hr_faq_like"
        constraints = [models.UniqueConstraint(fields=["faq", "user"], name="hr_faq_like_unique")]


class TicketCategory(models.TextChoices):
    ACCOUNT = "Account", "Account"
    EMPLOYEES = "Employees", "Employees"
    PAYROLL = "Payroll", "Payroll"
    TIME_OFF = "Time Off", "Time Off"
    ATTENDANCE = "Attendance", "Attendance"
    BILLING = "Billing", "Billing"
    OTHER = "Other", "Other"


class TicketStatus(models.TextChoices):
    OPEN = "OPEN", "Open"
    ANSWERED = "ANSWERED", "Answered"
    CLOSED = "CLOSED", "Closed"


class SupportTicket(models.Model):
    legacy_id = models.TextField(**LEGACY)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="hr_support_tickets")
    email = models.TextField()
    category = models.TextField(choices=TicketCategory.choices, default=TicketCategory.OTHER)
    subject = models.TextField()
    body = models.TextField()
    reference = models.TextField(unique=True, help_text="HR-1001 … shown to the user")
    status = models.TextField(choices=TicketStatus.choices, default=TicketStatus.OPEN)
    created_at = models.DateTimeField(auto_now_add=True)
    closed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "hr_support_ticket"
        ordering = ["-created_at", "-id"]
        constraints = [
            models.CheckConstraint(condition=models.Q(category__in=TicketCategory.values), name="hr_support_ticket_category"),
            models.CheckConstraint(condition=models.Q(status__in=TicketStatus.values), name="hr_support_ticket_status"),
        ]
        indexes = [models.Index(fields=["created_by", "-created_at"], name="hr_support_ticket_by")]
