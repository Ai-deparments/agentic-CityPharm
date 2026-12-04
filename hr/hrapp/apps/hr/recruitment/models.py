"""Recruitment (DATABASE_DESIGN.md V7, DOMAIN_MODEL.md → Recruitment context): jobs, the one company-wide pipeline of
stages (system stages APPLIED/OFFERED/HIRED/REJECTED are locked; CUSTOM ones are the company's), each job's ordered
subset, candidates with their timeline, comments, evaluations, files (metadata only), sent e-mails (a record, no SMTP)
and templates. `legacy_id` keeps the frontend seed ids (`job-3d-designer`, `st-applied`, `cand-nilufar`).

The database is the company: no org_id. Department and office are kept by name as the UI edits them, with an optional
link to the core rows when they exist.
"""

from __future__ import annotations

from django.conf import settings
from django.db import models

from hrapp.apps.hr.core.models import LEGACY, EmploymentType

from .candidate_index import IndexedQuerySet


class StageKind(models.TextChoices):
    APPLIED = "APPLIED", "Applied"
    CUSTOM = "CUSTOM", "Custom"
    OFFERED = "OFFERED", "Offered"
    HIRED = "HIRED", "Hired"
    REJECTED = "REJECTED", "Rejected"


class StageRole(models.TextChoices):
    """What the code does with a custom stage — by its role, never by its name (renaming keeps the behaviour)."""
    MANUAL = "", "Manual"                     # only a column: people move candidates by hand
    SCREENING = "screening", "Screening"      # a candidate the recruiter bot has finished talking to (scored) lands here
    INTERVIEW = "interview", "Interview"      # an interview invitation sent from the HR bot or the cabinet moves here


class JobStatus(models.TextChoices):
    ACTIVE = "ACTIVE", "Active"
    UNACTIVE = "UNACTIVE", "Unactive"
    CLOSED = "CLOSED", "Closed"


class Rating(models.TextChoices):
    STRONG_NO = "STRONG_NO", "Strong no"
    NO = "NO", "No"
    NOT_SURE = "NOT_SURE", "Not sure"
    YES = "YES", "Yes"
    EXCELLENT = "EXCELLENT", "Excellent"


class ActivityKind(models.TextChoices):
    STAGE_MOVED = "STAGE_MOVED", "Stage moved"
    EMAIL_SENT = "EMAIL_SENT", "Email sent"
    EVALUATED = "EVALUATED", "Evaluated"
    CREATED = "CREATED", "Created"
    COMMENTED = "COMMENTED", "Commented"
    INVITED = "INVITED", "Invited to an interview"


class TagKind(models.TextChoices):
    TAG = "TAG", "Tag"
    SOURCE = "SOURCE", "Source"


class FileKind(models.TextChoices):
    CV = "CV", "CV"
    PHOTO = "PHOTO", "Photo"
    ATTACHMENT = "ATTACHMENT", "Attachment"


class RecruitmentStage(models.Model):
    """One ordered pipeline for the company; `locked` = a system stage (not CUSTOM): never renamed, moved or removed."""
    legacy_id = models.TextField(**LEGACY)
    name = models.TextField()
    kind = models.TextField(choices=StageKind.choices, default=StageKind.CUSTOM)
    role = models.TextField(choices=StageRole.choices, default=StageRole.MANUAL, blank=True, db_default="",
                            help_text="a custom stage's behaviour (StageRole); system stages act by their kind")
    sort_order = models.IntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "hr_recruitment_stage"
        ordering = ["sort_order", "id"]
        constraints = [
            models.CheckConstraint(condition=models.Q(kind__in=StageKind.values), name="hr_recruitment_stage_kind"),
            models.UniqueConstraint(fields=["kind"], condition=~models.Q(kind="CUSTOM"), name="hr_recruitment_stage_one_system"),
        ]

    @property
    def locked(self) -> bool:
        return self.kind != StageKind.CUSTOM


class Job(models.Model):
    legacy_id = models.TextField(**LEGACY)
    title = models.TextField()
    department = models.TextField(blank=True, default="")
    office = models.TextField(blank=True, default="")
    department_ref = models.ForeignKey("hr.Department", null=True, blank=True, on_delete=models.SET_NULL, related_name="jobs")
    office_ref = models.ForeignKey("hr.Office", null=True, blank=True, on_delete=models.SET_NULL, related_name="jobs")
    employment_type = models.TextField(choices=EmploymentType.choices, default=EmploymentType.FULLTIME)
    quantity = models.PositiveIntegerField(default=1)
    closing_date = models.DateField(null=True, blank=True)
    description = models.TextField(blank=True, default="", help_text="sanitised HTML")
    status = models.TextField(choices=JobStatus.choices, default=JobStatus.ACTIVE)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    hiring_team = models.ManyToManyField("hr.EmployeeProfile", through="hr.JobHiringTeamMember", related_name="hiring_jobs", blank=True)
    stages = models.ManyToManyField(RecruitmentStage, through="hr.JobStage", related_name="jobs", blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = IndexedQuerySet.as_manager()          # bulk writes keep the candidate search index current

    class Meta:
        db_table = "hr_job"
        ordering = ["-created_at", "-id"]
        constraints = [
            models.CheckConstraint(condition=models.Q(status__in=JobStatus.values), name="hr_job_status"),
            models.CheckConstraint(condition=models.Q(employment_type__in=EmploymentType.values), name="hr_job_employment_type"),
            models.CheckConstraint(condition=models.Q(quantity__gte=1), name="hr_job_quantity"),
        ]
        indexes = [models.Index(fields=["status", "-created_at"], name="hr_job_status_created")]


class JobHiringTeamMember(models.Model):
    job = models.ForeignKey(Job, on_delete=models.CASCADE, related_name="team_links")
    employee = models.ForeignKey("hr.EmployeeProfile", on_delete=models.CASCADE, related_name="hiring_team_links")

    class Meta:
        db_table = "hr_job_hiring_team_member"
        constraints = [models.UniqueConstraint(fields=["job", "employee"], name="hr_jhtm_unique")]
        indexes = [models.Index(fields=["employee"], name="hr_jhtm_employee")]


class JobStage(models.Model):
    job = models.ForeignKey(Job, on_delete=models.CASCADE, related_name="stage_links")
    stage = models.ForeignKey(RecruitmentStage, on_delete=models.CASCADE, related_name="job_links")
    sort_order = models.IntegerField(default=0)

    class Meta:
        db_table = "hr_job_stage"
        ordering = ["sort_order", "id"]
        constraints = [models.UniqueConstraint(fields=["job", "stage"], name="hr_job_stage_unique")]


class RecruitmentTag(models.Model):
    legacy_id = models.TextField(**LEGACY)
    name = models.TextField()
    kind = models.TextField(choices=TagKind.choices, default=TagKind.TAG)

    class Meta:
        db_table = "hr_recruitment_tag"
        ordering = ["kind", "name"]
        constraints = [
            models.CheckConstraint(condition=models.Q(kind__in=TagKind.values), name="hr_recruitment_tag_kind"),
            models.UniqueConstraint(fields=["kind", "name"], name="hr_recruitment_tag_kind_name"),
        ]


class Candidate(models.Model):
    legacy_id = models.TextField(**LEGACY)
    job = models.ForeignKey(Job, null=True, blank=True, on_delete=models.CASCADE, related_name="candidates",
                            help_text="NULL = the reserve: an outbound candidate not yet put on a vacancy (yollash_models)")
    stage = models.ForeignKey(RecruitmentStage, on_delete=models.PROTECT, related_name="candidates")
    first_name = models.TextField()
    last_name = models.TextField()
    email = models.TextField(blank=True, default="")
    phone = models.TextField(blank=True, default="")
    cover_letter = models.TextField(blank=True, default="")
    source = models.ForeignKey(RecruitmentTag, null=True, blank=True, on_delete=models.SET_NULL, related_name="sourced_candidates")
    tags = models.ManyToManyField(RecruitmentTag, through="hr.CandidateTag", related_name="candidates", blank=True)
    reject_reason = models.TextField(blank=True, default="")
    avatar_tint = models.TextField(default="green")
    applied_at = models.DateField()
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = IndexedQuerySet.as_manager()          # bulk writes keep the candidate search index current

    class Meta:
        db_table = "hr_candidate"
        ordering = ["-applied_at", "-id"]
        indexes = [models.Index(fields=["job", "stage"], name="hr_candidate_job_stage"),
                   models.Index(fields=["applied_at"], name="hr_candidate_applied")]

    @property
    def full_name(self) -> str:
        return f"{self.first_name} {self.last_name}".strip()


class CandidateTag(models.Model):
    candidate = models.ForeignKey(Candidate, on_delete=models.CASCADE, related_name="tag_links")
    tag = models.ForeignKey(RecruitmentTag, on_delete=models.CASCADE, related_name="candidate_links")

    class Meta:
        db_table = "hr_candidate_tag"
        constraints = [models.UniqueConstraint(fields=["candidate", "tag"], name="hr_candidate_tag_unique")]


class CandidateFile(models.Model):
    """CV / photo / attachment: one per kind. The bytes, when uploaded, are a file under hr/files.py's folder named by
    `stored_name` (empty: a name only — the older JSON doors, the seeds — whose download answers 404)."""
    candidate = models.ForeignKey(Candidate, on_delete=models.CASCADE, related_name="files")
    kind = models.TextField(choices=FileKind.choices)
    name = models.TextField()
    content_type = models.TextField(blank=True, default="")
    size = models.BigIntegerField(default=0)
    stored_name = models.TextField(blank=True, default="", help_text="the bytes under hr/files.py's folder; '' = a name only")
    sha256 = models.TextField(blank=True, default="")
    uploaded_at = models.DateTimeField(auto_now_add=True)

    objects = IndexedQuerySet.as_manager()          # bulk writes keep the candidate search index current

    class Meta:
        db_table = "hr_candidate_file"
        constraints = [
            models.CheckConstraint(condition=models.Q(kind__in=FileKind.values), name="hr_candidate_file_kind"),
            models.UniqueConstraint(fields=["candidate", "kind"], name="hr_candidate_file_one_per_kind"),
        ]


class CandidateComment(models.Model):
    legacy_id = models.TextField(**LEGACY)
    candidate = models.ForeignKey(Candidate, on_delete=models.CASCADE, related_name="comments")
    author = models.ForeignKey("hr.EmployeeProfile", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    body = models.TextField()
    at = models.DateTimeField()

    objects = IndexedQuerySet.as_manager()          # bulk writes keep the candidate search index current

    class Meta:
        db_table = "hr_candidate_comment"
        ordering = ["at", "id"]
        indexes = [models.Index(fields=["candidate", "at"], name="hr_candidate_comment_at")]


class CandidateEvaluation(models.Model):
    """One per reviewer (OQ-recruitment-6); the UI shows the latest."""
    candidate = models.ForeignKey(Candidate, on_delete=models.CASCADE, related_name="evaluations")
    reviewer = models.ForeignKey("hr.EmployeeProfile", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    reviewer_user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    rating = models.TextField(choices=Rating.choices)
    note = models.TextField(blank=True, default="")
    at = models.DateTimeField()

    objects = IndexedQuerySet.as_manager()          # bulk writes keep the candidate search index current

    class Meta:
        db_table = "hr_candidate_evaluation"
        ordering = ["-at", "-id"]
        constraints = [models.CheckConstraint(condition=models.Q(rating__in=Rating.values), name="hr_candidate_evaluation_rating")]


class EmailTemplate(models.Model):
    legacy_id = models.TextField(**LEGACY)
    name = models.TextField()
    subject = models.TextField()
    stage = models.ForeignKey(RecruitmentStage, on_delete=models.PROTECT, related_name="email_templates")
    body = models.TextField(blank=True, default="", help_text="HTML with {{variables}}")
    locked = models.BooleanField(default=False)
    system_key = models.TextField(null=True, blank=True, unique=True)
    last_modified = models.DateField()

    class Meta:
        db_table = "hr_email_template"
        ordering = ["name"]


class CandidateEmail(models.Model):
    """Sending = this record (append-only). No SMTP: delivery is a later step."""
    candidate = models.ForeignKey(Candidate, on_delete=models.CASCADE, related_name="emails")
    template = models.ForeignKey(EmailTemplate, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    subject = models.TextField()
    body = models.TextField()
    sent_by = models.ForeignKey("hr.EmployeeProfile", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    at = models.DateTimeField()
    delivery_status = models.TextField(default="RECORDED")

    class Meta:
        db_table = "hr_candidate_email"
        ordering = ["-at", "-id"]


class CandidateActivity(models.Model):
    """The timeline (append-only)."""
    legacy_id = models.TextField(**LEGACY)
    candidate = models.ForeignKey(Candidate, on_delete=models.CASCADE, related_name="activities")
    job = models.ForeignKey(Job, null=True, blank=True, on_delete=models.CASCADE, related_name="activities")
    actor = models.ForeignKey("hr.EmployeeProfile", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    kind = models.TextField(choices=ActivityKind.choices)
    from_stage = models.ForeignKey(RecruitmentStage, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    to_stage = models.ForeignKey(RecruitmentStage, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    reason = models.TextField(blank=True, default="")
    detail = models.TextField(blank=True, default="")
    at = models.DateTimeField()

    class Meta:
        db_table = "hr_candidate_activity"
        ordering = ["-at", "-id"]
        constraints = [models.CheckConstraint(condition=models.Q(kind__in=ActivityKind.values), name="hr_candidate_activity_kind")]
        indexes = [models.Index(fields=["candidate", "-at"], name="hr_candidate_activity_cand"),
                   models.Index(fields=["job", "-at"], name="hr_candidate_activity_job")]


from .yollash_models import *  # noqa: E402,F401,F403  — recruiting: the candidate bot, cards, reserve, outreach
from .search_models import *  # noqa: E402,F401,F403  — the candidate search index (candidate_index.py)
from .zaxira_models import *  # noqa: E402,F401,F403  — the reserve from job sites (zaxira/)
