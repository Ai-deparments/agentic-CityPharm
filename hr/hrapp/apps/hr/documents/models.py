"""Models of the documents module: shared document folders and their files (V9__documents), company news
(V10__communications, the news part) and onboarding/offboarding checklists (V8__checklists).

File bytes never enter the database: `DocumentFile.stored_name` names a file under `services.files_dir()`
(data/hr-files/: the company's data, saved with it; never under static). Conventions: docs/integration/CONTRACTS.md §3.
"""

from __future__ import annotations

from django.conf import settings
from django.db import models

LEGACY = dict(max_length=64, unique=True, null=True, blank=True)


# ------------------------------------------------------------------ documents

class ShareScope(models.TextChoices):
    EVERYONE = "everyone"
    DEPARTMENT = "department"
    OFFICES = "offices"
    EMPLOYEE_GROUP = "employee-group"


class DocumentFolder(models.Model):
    legacy_id = models.TextField(**LEGACY)
    name = models.TextField()
    description = models.TextField(default="", blank=True)
    owner = models.ForeignKey("hr.EmployeeProfile", null=True, blank=True, on_delete=models.SET_NULL,
                              related_name="document_folders")
    share_scope = models.TextField(choices=ShareScope.choices, default=ShareScope.EVERYONE)
    created_at = models.DateTimeField()
    updated_at = models.DateTimeField()

    class Meta:
        db_table = "hr_document_folder"
        ordering = ["-created_at", "id"]
        constraints = [models.CheckConstraint(condition=models.Q(share_scope__in=ShareScope.values),
                                              name="hr_document_folder_share_scope")]
        indexes = [models.Index(fields=["created_at"], name="hr_document_folder_created")]


class DocumentShare(models.Model):
    """One target a folder is shared with: a department name, an office name or an employee group (V9 document_shares)."""
    folder = models.ForeignKey(DocumentFolder, on_delete=models.CASCADE, related_name="shares")
    target = models.TextField()

    class Meta:
        db_table = "hr_document_share"
        constraints = [models.UniqueConstraint(fields=["folder", "target"], name="hr_document_share_unique")]


class DocumentFile(models.Model):
    """A file in a shared folder (`folder`) or an employee's own document (`employee`); exactly one of them is set."""
    legacy_id = models.TextField(**LEGACY)
    folder = models.ForeignKey(DocumentFolder, null=True, blank=True, on_delete=models.CASCADE, related_name="files")
    employee = models.ForeignKey("hr.EmployeeProfile", null=True, blank=True, on_delete=models.CASCADE,
                                 related_name="document_files")
    name = models.TextField()
    mime = models.TextField()
    size_bytes = models.BigIntegerField()
    sha256 = models.TextField(default="", blank=True)
    stored_name = models.TextField(default="", blank=True)          # relative to services.files_dir(); "" for seeds
    uploaded_by = models.ForeignKey("hr.EmployeeProfile", null=True, blank=True, on_delete=models.SET_NULL,
                                    related_name="uploaded_documents")
    uploaded_at = models.DateTimeField()

    class Meta:
        db_table = "hr_document_file"
        ordering = ["-uploaded_at", "id"]
        constraints = [
            models.CheckConstraint(condition=models.Q(size_bytes__gte=0), name="hr_document_file_size"),
            models.CheckConstraint(condition=(models.Q(folder__isnull=False, employee__isnull=True)
                                              | models.Q(folder__isnull=True, employee__isnull=False)),
                                   name="hr_document_file_owner_one"),
        ]
        indexes = [models.Index(fields=["folder", "uploaded_at"], name="hr_document_file_folder"),
                   models.Index(fields=["employee", "uploaded_at"], name="hr_document_file_employee")]


# ------------------------------------------------------------------ news

class NewsStatus(models.TextChoices):
    PUBLISHED = "PUBLISHED"
    DRAFT = "DRAFT"


class NewsShare(models.TextChoices):
    EVERYONE = "everyone"
    MANAGERS = "managers"
    DEPARTMENT = "department"


class NewsArticle(models.Model):
    legacy_id = models.TextField(**LEGACY)
    title = models.TextField()
    body = models.TextField(default="", blank=True)                  # sanitised HTML, at most services.BODY_LIMIT bytes
    author = models.ForeignKey("hr.EmployeeProfile", null=True, blank=True, on_delete=models.SET_NULL,
                               related_name="news_articles")
    status = models.TextField(choices=NewsStatus.choices, default=NewsStatus.DRAFT)
    share = models.TextField(choices=NewsShare.choices, default=NewsShare.EVERYONE)
    department = models.ForeignKey("hr.Department", null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name="news_articles")   # the department when share = department
    cover_url = models.TextField(null=True, blank=True)
    date = models.DateField()                                        # publication (or the draft's last save)
    created_at = models.DateTimeField()
    updated_at = models.DateTimeField()

    class Meta:
        db_table = "hr_news_article"
        ordering = ["-created_at", "id"]
        constraints = [
            models.CheckConstraint(condition=models.Q(status__in=NewsStatus.values), name="hr_news_article_status"),
            models.CheckConstraint(condition=models.Q(share__in=NewsShare.values), name="hr_news_article_share"),
        ]
        indexes = [models.Index(fields=["status", "date"], name="hr_news_article_status_date")]


# ------------------------------------------------------------------ checklists

class ChecklistKind(models.TextChoices):
    """What a run is for — and so where its tasks come from (a task's «source», with `ChecklistRunTask.created_by_agent`):
    hiring, leaving, the probation period, or tasks HR (or an agent) gives by hand (one open `manual` run per person)."""
    ONBOARDING = "onboarding"
    OFFBOARDING = "offboarding"
    PROBATION = "probation"
    MANUAL = "manual"


class TaskType(models.TextChoices):
    CHECKLIST = "CHECKLIST"
    UPLOAD = "UPLOAD"
    EMPLOYEE_INFORMATION = "EMPLOYEE_INFORMATION"


class AssigneeMode(models.TextChoices):
    LINE_MANAGER = "LINE_MANAGER"
    HR_MANAGER = "HR_MANAGER"
    EMPLOYEE = "EMPLOYEE"
    SPECIFIC = "SPECIFIC"


class DueAnchor(models.TextChoices):
    BEFORE = "BEFORE"
    ON = "ON"
    AFTER = "AFTER"


class RunStatus(models.TextChoices):
    NOT_STARTED = "NOT_STARTED"
    IN_PROGRESS = "IN_PROGRESS"
    COMPLETED = "COMPLETED"


class ChecklistTemplate(models.Model):
    legacy_id = models.TextField(**LEGACY)
    kind = models.TextField(choices=ChecklistKind.choices)
    name = models.TextField()
    description = models.TextField(default="", blank=True)
    is_default = models.BooleanField(default=False, db_default=False,
                                     help_text="«Asosiy (avtomatik)»: started by itself on a hire, a dismissal or a probation "
                                               "(one per kind; the oldest of the kind when none is marked)")
    created_at = models.DateTimeField()

    class Meta:
        db_table = "hr_checklist_template"
        ordering = ["created_at", "id"]
        constraints = [models.CheckConstraint(condition=models.Q(kind__in=ChecklistKind.values),
                                              name="hr_checklist_template_kind")]
        indexes = [models.Index(fields=["kind"], name="hr_checklist_template_kind")]


class ChecklistTemplateTask(models.Model):
    legacy_id = models.TextField(**LEGACY)
    template = models.ForeignKey(ChecklistTemplate, on_delete=models.CASCADE, related_name="tasks")
    order = models.IntegerField()
    name = models.TextField()
    type = models.TextField(choices=TaskType.choices, default=TaskType.CHECKLIST)
    assignee_mode = models.TextField(choices=AssigneeMode.choices, default=AssigneeMode.HR_MANAGER)
    assignee = models.ForeignKey("hr.EmployeeProfile", null=True, blank=True, on_delete=models.SET_NULL,
                                 related_name="template_tasks")
    due_offset_days = models.IntegerField(default=0)
    due_anchor = models.TextField(choices=DueAnchor.choices, default=DueAnchor.ON)
    description = models.TextField(default="", blank=True)         # sanitised HTML

    class Meta:
        db_table = "hr_checklist_template_task"
        ordering = ["order", "id"]
        constraints = [
            models.CheckConstraint(condition=models.Q(type__in=TaskType.values), name="hr_checklist_template_task_type"),
            models.CheckConstraint(condition=models.Q(assignee_mode__in=AssigneeMode.values),
                                   name="hr_checklist_template_task_assignee"),
            models.CheckConstraint(condition=models.Q(due_anchor__in=DueAnchor.values),
                                   name="hr_checklist_template_task_anchor"),
            models.CheckConstraint(condition=models.Q(due_offset_days__gte=0), name="hr_checklist_template_task_offset"),
        ]
        indexes = [models.Index(fields=["template", "order"], name="hr_checklist_tpl_task_order")]


class ChecklistRun(models.Model):
    legacy_id = models.TextField(**LEGACY)
    kind = models.TextField(choices=ChecklistKind.choices)
    employee = models.ForeignKey("hr.EmployeeProfile", on_delete=models.CASCADE, related_name="checklist_runs")
    template = models.ForeignKey(ChecklistTemplate, null=True, blank=True, on_delete=models.SET_NULL, related_name="runs")
    office = models.TextField(default="", blank=True)
    key_date = models.DateField()                                   # join date / last working day
    status = models.TextField(choices=RunStatus.choices, default=RunStatus.NOT_STARTED)
    started_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    started_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name="+", help_text="who started it (None: started by itself on a hire / dismissal)")
    auto = models.BooleanField(default=False, db_default=False, help_text="started by itself (a hire, a dismissal)")

    class Meta:
        db_table = "hr_checklist_run"
        ordering = ["-key_date", "id"]
        constraints = [
            models.CheckConstraint(condition=models.Q(kind__in=ChecklistKind.values), name="hr_checklist_run_kind"),
            models.CheckConstraint(condition=models.Q(status__in=RunStatus.values), name="hr_checklist_run_status"),
        ]
        indexes = [models.Index(fields=["kind", "status"], name="hr_checklist_run_kind_status"),
                   models.Index(fields=["employee"], name="hr_checklist_run_employee")]


class ChecklistRunTask(models.Model):
    legacy_id = models.TextField(**LEGACY)
    run = models.ForeignKey(ChecklistRun, on_delete=models.CASCADE, related_name="tasks")
    order = models.IntegerField()
    name = models.TextField()
    type = models.TextField(choices=TaskType.choices, default=TaskType.CHECKLIST)
    assignee_mode = models.TextField(choices=AssigneeMode.choices, default=AssigneeMode.SPECIFIC)
    assignee = models.ForeignKey("hr.EmployeeProfile", null=True, blank=True, on_delete=models.SET_NULL,
                                 related_name="checklist_tasks")
    due_date = models.DateField(null=True, blank=True)
    description = models.TextField(default="", blank=True)
    completed = models.BooleanField(default=False)
    completed_at = models.DateField(null=True, blank=True)
    completed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                     related_name="+")
    created_at = models.DateTimeField(null=True, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name="+", help_text="who gave the task (a web account; None: a template)")
    created_by_agent = models.TextField(default="", blank=True, db_default="",
                                        help_text="the agent that gave it (its source is then «agent»)")
    notified_at = models.DateTimeField(null=True, blank=True,
                                       help_text="when the assignee was told in the bot: only then can it be held against them")
    reminded_before = models.DateField(null=True, blank=True, help_text="the «tomorrow» reminder went (for this due date)")
    reminded_due = models.DateField(null=True, blank=True, help_text="the «today» reminder went (for this due date)")
    archived_at = models.DateTimeField(null=True, blank=True,
                                       help_text="put away (03.12): no reminders, not in the rating, not overdue")
    archived_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                    related_name="+")
    remind_asked_at = models.DateTimeField(null=True, blank=True,
                                           help_text="HR asked to remind now: the bot's minute job sends it and clears this")

    class Meta:
        db_table = "hr_checklist_run_task"
        ordering = ["order", "id"]
        constraints = [
            models.CheckConstraint(condition=models.Q(type__in=TaskType.values), name="hr_checklist_run_task_type"),
            models.CheckConstraint(condition=models.Q(assignee_mode__in=AssigneeMode.values),
                                   name="hr_checklist_run_task_assignee"),
        ]
        indexes = [models.Index(fields=["run", "order"], name="hr_checklist_run_task_order"),
                   models.Index(fields=["assignee", "completed"], name="hr_checklist_run_task_todo")]


class ChecklistTaskEvent(models.Model):
    """A task's journal (03.12): who changed what and when, the comments, and what one bulk action did (`batch`) — the
    undo reads it. `task_id` is not a foreign key: the journal outlives a deleted task, and undoing the deletion puts
    the task back under its own id. `changes`: {field: [before, after]} of the task's own columns; a deletion keeps the
    whole row ({"snapshot": {...}})."""
    task_id = models.BigIntegerField()
    at = models.DateTimeField()
    by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    by_name = models.TextField(default="", blank=True, help_text="who, as shown (a web account, the bot's person, an agent)")
    kind = models.TextField(help_text="created | comment | edit | done | reopen | archive | due | assignee | remind | "
                                      "delete | undo")
    text = models.TextField(default="", blank=True)
    changes = models.JSONField(default=dict, blank=True)
    batch = models.TextField(default="", blank=True, help_text="one bulk action (or one save): what «Bekor qilish» undoes")
    undone = models.BooleanField(default=False)

    class Meta:
        db_table = "hr_checklist_task_event"
        ordering = ["at", "id"]
        indexes = [models.Index(fields=["task_id", "at"], name="hr_checklist_task_event_task"),
                   models.Index(fields=["batch"], name="hr_checklist_task_event_batch")]
