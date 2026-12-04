"""Employee management (DOMAIN_MODEL.md §2 People, DATABASE_DESIGN.md V2__people.sql): the HR record around the
coordinator's EmployeeProfile. Personal data lives here behind its own permission sections (personal_info, address,
emergency_contact, job_information, documents) and never in staff.Employee, which the agents read. Bank fields belong to
the payroll module and are not modelled here."""

from __future__ import annotations

from django.db import models

from hrapp.apps.hr.core.models import LEGACY, EmploymentType

PROFILE = "hr.EmployeeProfile"


class Gender(models.TextChoices):
    FEMALE = "Female", "Female"
    MALE = "Male", "Male"


class MaritalStatus(models.TextChoices):
    SINGLE = "Single", "Single"
    MARRIED = "Married", "Married"
    DIVORCED = "Divorced", "Divorced"
    WIDOWED = "Widowed", "Widowed"


class BirthdayVisibility(models.TextChoices):
    EVERYONE = "EVERYONE", "Everyone"
    TEAM = "TEAM", "Team"
    NOBODY = "NOBODY", "Nobody"


class AccountStatus(models.TextChoices):
    ACTIVATED = "ACTIVATED", "Activated"
    NEED_INVITATION = "NEED_INVITATION", "Needs invitation"


class DocumentKind(models.TextChoices):
    PERSONAL = "PERSONAL", "Personal"
    PAYSLIP = "PAYSLIP", "Payslip"


class EmployeeCard(models.Model):
    """Directory fields the UI shows that the core profile lacks: the employee number, the account state, the avatar tint."""
    profile = models.OneToOneField(PROFILE, on_delete=models.CASCADE, related_name="card")
    employee_no = models.TextField(unique=True)
    account_status = models.TextField(choices=AccountStatus.choices, default=AccountStatus.NEED_INVITATION)
    avatar_tint = models.TextField(default="green")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "hr_employee_card"
        constraints = [models.CheckConstraint(condition=models.Q(account_status__in=AccountStatus.values),
                                              name="hr_employee_card_account_status")]


class PersonalInfo(models.Model):
    """Section personal_info: hr.personal_info.view / .edit. Phone and personal e-mail are shown to HR, never to agents."""
    profile = models.OneToOneField(PROFILE, on_delete=models.CASCADE, related_name="personal")
    legal_name = models.TextField(blank=True, default="")
    gender = models.TextField(choices=Gender.choices, null=True, blank=True)
    birth_date = models.DateField(null=True, blank=True)
    nationality = models.TextField(blank=True, default="")
    marital_status = models.TextField(choices=MaritalStatus.choices, null=True, blank=True)
    personal_tax_id = models.TextField(blank=True, default="")
    social_insurance = models.TextField(blank=True, default="")
    health_insurance = models.TextField(blank=True, default="")
    phone = models.TextField(blank=True, default="")
    personal_email = models.TextField(blank=True, default="")
    timezone = models.TextField(blank=True, default="")
    birthday_visibility = models.TextField(choices=BirthdayVisibility.choices, default=BirthdayVisibility.EVERYONE)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "hr_personal_info"
        constraints = [
            models.CheckConstraint(condition=models.Q(gender__isnull=True) | models.Q(gender__in=Gender.values),
                                   name="hr_personal_info_gender"),
            models.CheckConstraint(condition=models.Q(marital_status__isnull=True) | models.Q(marital_status__in=MaritalStatus.values),
                                   name="hr_personal_info_marital_status"),
            models.CheckConstraint(condition=models.Q(birthday_visibility__in=BirthdayVisibility.values),
                                   name="hr_personal_info_birthday_visibility"),
        ]


class EmployeeAddress(models.Model):
    """Section address: the one primary address the UI edits."""
    profile = models.OneToOneField(PROFILE, on_delete=models.CASCADE, related_name="address")
    primary = models.TextField(blank=True, default="")
    country = models.TextField(blank=True, default="")
    state = models.TextField(blank=True, default="")
    city = models.TextField(blank=True, default="")
    post_code = models.TextField(blank=True, default="")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "hr_employee_address"


class EmergencyContact(models.Model):
    """Section emergency_contact; the UI reads the first one."""
    profile = models.ForeignKey(PROFILE, on_delete=models.CASCADE, related_name="emergency_contacts")
    full_name = models.TextField()
    phone = models.TextField(blank=True, default="")
    relation = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "hr_emergency_contact"
        ordering = ["id"]
        indexes = [models.Index(fields=["profile"], name="hr_emergency_contact_profile")]


class JobTimelineEvent(models.Model):
    """Section job_information: one job change (title, position type, employment type, line manager) from a date."""
    legacy_id = models.TextField(**LEGACY)
    profile = models.ForeignKey(PROFILE, on_delete=models.CASCADE, related_name="job_events")
    effective_date = models.DateField()
    job_title = models.TextField(blank=True, default="")
    position_type = models.TextField(blank=True, default="")
    employment_type = models.TextField(choices=EmploymentType.choices, default=EmploymentType.FULLTIME)
    line_manager = models.ForeignKey(PROFILE, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "hr_job_timeline_event"
        ordering = ["effective_date", "id"]
        constraints = [models.CheckConstraint(condition=models.Q(employment_type__in=EmploymentType.values),
                                              name="hr_job_timeline_event_employment_type")]
        indexes = [models.Index(fields=["profile", "effective_date"], name="hr_job_event_profile_date")]


class EmploymentContract(models.Model):
    """Section job_information: a signed contract; `end_date` NULL = open-ended."""
    legacy_id = models.TextField(**LEGACY)
    profile = models.ForeignKey(PROFILE, on_delete=models.CASCADE, related_name="contracts")
    number = models.TextField(blank=True, default="")
    name = models.TextField(blank=True, default="")
    type = models.TextField(blank=True, default="")
    start_date = models.DateField()
    end_date = models.DateField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "hr_employment_contract"
        ordering = ["start_date", "id"]
        constraints = [models.CheckConstraint(condition=models.Q(end_date__isnull=True) | models.Q(end_date__gte=models.F("start_date")),
                                              name="hr_employment_contract_dates")]
        indexes = [models.Index(fields=["profile", "start_date"], name="hr_contract_profile_date")]


class EmployeeDocument(models.Model):
    """Section documents: a file's metadata (the bytes come later: `storage_key` is empty until then)."""
    legacy_id = models.TextField(**LEGACY)
    profile = models.ForeignKey(PROFILE, on_delete=models.CASCADE, related_name="documents")
    kind = models.TextField(choices=DocumentKind.choices, default=DocumentKind.PERSONAL)
    name = models.TextField()
    size_kb = models.PositiveIntegerField(default=0)
    storage_key = models.TextField(blank=True, default="")
    uploaded_at = models.DateField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "hr_employee_document"
        ordering = ["uploaded_at", "id"]
        constraints = [models.CheckConstraint(condition=models.Q(kind__in=DocumentKind.values), name="hr_employee_document_kind")]
        indexes = [models.Index(fields=["profile", "kind"], name="hr_document_profile_kind")]
