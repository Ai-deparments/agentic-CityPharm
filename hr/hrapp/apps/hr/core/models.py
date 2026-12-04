"""Organisation core shared by every HR module (coordinator-owned; DATA_MAPPING.md §1).

The database is the company (ADR 001): no org_id. `legacy_id` keeps the former mock id so seeds and the frontend's
existing deep links keep working. The agent-readable registry stays `staff.Employee`; everything personal lives in the
module tables behind their own permissions (SECURITY_PLAN.md §3, decision D2).
"""

from __future__ import annotations

from django.conf import settings
from django.core.validators import RegexValidator
from django.db import models

LEGACY = dict(max_length=64, unique=True, null=True, blank=True, help_text="the demo seed id (seed alias)")


class Department(models.Model):
    legacy_id = models.TextField(**LEGACY)
    key = models.TextField(unique=True, validators=[RegexValidator(r"^[a-z][a-z0-9_-]{0,40}$")],
                           help_text="matches company.yaml department ids and staff.Employee.department")
    name = models.TextField()
    description = models.TextField(blank=True, default="")
    head = models.ForeignKey("hr.EmployeeProfile", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    parent = models.ForeignKey("self", null=True, blank=True, on_delete=models.SET_NULL, related_name="children",
                               help_text="the department above (Settings → Departments; Odoo's parent_id when linked)")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "hr_department"
        ordering = ["name"]


class Office(models.Model):
    legacy_id = models.TextField(**LEGACY)
    name = models.TextField(unique=True)
    address = models.TextField(blank=True, default="")
    city = models.TextField(blank=True, default="")
    timezone = models.TextField(default="Asia/Tashkent")
    is_headquarters = models.BooleanField(default=False)
    # what a candidate invited to an interview here is sent (recruitment/yollash/taklif.py): how to get there in words,
    # a picture and a short video — the bytes under hr/files.py's folder, named by the server (`stored_name`)
    directions = models.TextField(blank=True, default="", help_text="how to get there, in the company's words")
    guide_image = models.TextField(blank=True, default="", help_text="a picture of the way: hr/files.py stored name")
    guide_video = models.TextField(blank=True, default="", help_text="a video of the way (≤ 50 MB): hr/files.py stored name")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "hr_office"
        ordering = ["name"]


class JobTitle(models.Model):
    legacy_id = models.TextField(**LEGACY)
    name = models.TextField(unique=True)
    department = models.ForeignKey(Department, null=True, blank=True, on_delete=models.SET_NULL, related_name="job_titles")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "hr_job_title"
        ordering = ["name"]


class WorkSchedule(models.Model):
    legacy_id = models.TextField(**LEGACY)
    name = models.TextField(unique=True)
    start_time = models.TimeField()
    end_time = models.TimeField()
    days_off = models.JSONField(default=list, help_text="ISO weekday numbers, e.g. [6, 7]")
    break_minutes = models.PositiveIntegerField(default=60)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "hr_work_schedule"
        ordering = ["name"]


class CompanyProfile(models.Model):
    """One row: what the Settings → Company page edits (name, legal data, logo); the rest comes from company.yaml."""
    name = models.TextField()
    legal_name = models.TextField(blank=True, default="")
    tax_id = models.TextField(blank=True, default="")
    website = models.TextField(blank=True, default="")
    phone = models.TextField(blank=True, default="")
    email = models.TextField(blank=True, default="")
    currency = models.CharField(max_length=3, default="UZS")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "hr_company_profile"


class EmploymentType(models.TextChoices):
    FULLTIME = "FULLTIME", "Fulltime"
    PARTTIME = "PARTTIME", "Parttime"
    CONTRACTOR = "CONTRACTOR", "Contractor"


class EmployeeStatus(models.TextChoices):
    ACTIVE = "ACTIVE", "Active"
    ONBOARDING = "ONBOARDING", "Onboarding"
    PROBATION = "PROBATION", "Probation"
    ON_LEAVE = "ON_LEAVE", "On leave"
    OFFBOARDING = "OFFBOARDING", "Offboarding"
    INACTIVE = "INACTIVE", "Inactive"


class EmployeeProfile(models.Model):
    """The HR record, 1:1 with the agent-readable registry row (staff.Employee). Personal, bank and payroll data are NOT
    here: see hr.employees (PersonalInfo, Address, EmergencyContact) and hr.payroll (PayrollProfile)."""
    legacy_id = models.TextField(**LEGACY)
    employee = models.OneToOneField("staff.Employee", on_delete=models.CASCADE, related_name="hr_profile")
    web_user = models.OneToOneField(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                    related_name="hr_profile", help_text="the web account that is this person")
    first_name = models.TextField()
    last_name = models.TextField()
    work_email = models.TextField(blank=True, default="")
    work_phone = models.TextField(blank=True, default="", db_default="",                 # db_default: older code (a rollback) still inserts
                                  help_text="the work phone (a work contact, not personal)")
    handle = models.TextField(blank=True, default="", help_text="@mention handle shown in the UI")
    avatar_url = models.TextField(blank=True, default="")
    photo = models.TextField(blank=True, default="", help_text="the person's photo (hr/files.py stored name): shown in the "
                             "cabinet and sent to a candidate this person meets (recruitment/yollash/taklif.py)")
    job_title = models.ForeignKey(JobTitle, null=True, blank=True, on_delete=models.SET_NULL, related_name="employees")
    department = models.ForeignKey(Department, null=True, blank=True, on_delete=models.SET_NULL, related_name="employees")
    office = models.ForeignKey(Office, null=True, blank=True, on_delete=models.SET_NULL, related_name="employees")
    manager = models.ForeignKey("self", null=True, blank=True, on_delete=models.SET_NULL, related_name="reports")
    work_schedule = models.ForeignKey(WorkSchedule, null=True, blank=True, on_delete=models.SET_NULL, related_name="employees")
    employment_type = models.TextField(choices=EmploymentType.choices, default=EmploymentType.FULLTIME)
    status = models.TextField(choices=EmployeeStatus.choices, default=EmployeeStatus.ACTIVE)
    hired_at = models.DateField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "hr_employee_profile"
        ordering = ["last_name", "first_name"]
        constraints = [
            models.CheckConstraint(condition=models.Q(employment_type__in=EmploymentType.values), name="hr_profile_employment_type"),
            models.CheckConstraint(condition=models.Q(status__in=EmployeeStatus.values), name="hr_profile_status"),
        ]
        indexes = [models.Index(fields=["department", "status"], name="hr_profile_dept_status")]

    @property
    def full_name(self) -> str:
        return f"{self.first_name} {self.last_name}".strip()

    def team_ids(self) -> set[int]:
        """Ids of everyone under this person in the manager chain (TEAM scope, SECURITY_PLAN.md §2)."""
        seen: set[int] = set()
        frontier = [self.id]
        while frontier:
            found = list(EmployeeProfile.objects.filter(manager_id__in=frontier).values_list("id", flat=True))
            frontier = [i for i in found if i not in seen]
            seen.update(frontier)
        return seen


class Scope(models.TextChoices):
    ALL = "ALL", "All"
    TEAM = "TEAM", "Team"
    SELF = "SELF", "Self"


class RoleScope(models.Model):
    """The HR scope of a web role (blueprint _CONVENTIONS: ALL / TEAM / SELF); roles without a row act as ALL."""
    role = models.OneToOneField("accounts.Role", on_delete=models.CASCADE, related_name="hr_scope")
    scope = models.TextField(choices=Scope.choices, default=Scope.ALL)

    class Meta:
        db_table = "hr_role_scope"
        constraints = [models.CheckConstraint(condition=models.Q(scope__in=Scope.values), name="hr_role_scope_value")]
