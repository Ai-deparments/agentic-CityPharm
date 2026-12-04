"""`hrapp starter` (03.12): a clean database gets what HR needs on day one, once; a second run, or a company that set
things up itself, changes nothing."""

from __future__ import annotations

import pytest
from django.utils import timezone

from hrapp.apps.hr.attendance.models import AttendanceSettings
from hrapp.apps.hr.core.models import WorkSchedule
from hrapp.apps.hr.documents.models import ChecklistTemplate, ChecklistTemplateTask
from hrapp.apps.hr.payroll.models import PayrollSettings, SheetConfig
from hrapp.apps.hr.recruitment.models import RecruitmentStage, StageKind
from hrapp.apps.hr.starter import starter
from hrapp.apps.hr.time_off.models import LeaveType

pytestmark = pytest.mark.django_db


def test_a_clean_database_gets_the_starter_set_once():
    first = starter()
    assert first == {"leave_types": 4, "checklist_templates": 3, "hiring_stages": 2, "work_schedules": 1, "settings": 3}
    defaults = {t.kind: t for t in ChecklistTemplate.objects.filter(is_default=True)}
    assert set(defaults) == {"onboarding", "probation", "offboarding"}
    assert all(ChecklistTemplateTask.objects.filter(template=t).count() >= 4 for t in defaults.values())
    stages = list(RecruitmentStage.objects.order_by("sort_order").values_list("name", "kind", "role"))
    assert stages == [("Ariza", StageKind.APPLIED, ""), ("Saralash", StageKind.CUSTOM, "screening"),
                      ("Suhbat", StageKind.CUSTOM, "interview"), ("Taklif", StageKind.OFFERED, ""),
                      ("Ishga olingan", StageKind.HIRED, ""), ("Rad etilgan", StageKind.REJECTED, "")]
    assert AttendanceSettings.objects.get().late_after.hour == 9
    counts = lambda: (LeaveType.objects.count(), ChecklistTemplate.objects.count(), ChecklistTemplateTask.objects.count(),   # noqa: E731
                      RecruitmentStage.objects.count(), WorkSchedule.objects.count(), AttendanceSettings.objects.count(),
                      PayrollSettings.objects.count(), SheetConfig.objects.count())
    before = counts()
    assert starter() == {"leave_types": 0, "checklist_templates": 0, "hiring_stages": 0, "work_schedules": 0, "settings": 0}
    assert counts() == before


def test_what_the_company_set_up_itself_is_kept():
    LeaveType.objects.create(name="Oʻz turi")
    ChecklistTemplate.objects.create(kind="onboarding", name="Bizning ishga kiritish", created_at=timezone.now())
    WorkSchedule.objects.create(name="Smenali", start_time="08:00", end_time="20:00")
    made = starter()
    assert made["leave_types"] == 0 and made["work_schedules"] == 0
    assert made["checklist_templates"] == 2                         # probation and offboarding only
    assert list(LeaveType.objects.values_list("name", flat=True)) == ["Oʻz turi"]
    assert not ChecklistTemplate.objects.filter(kind="onboarding", is_default=True).exists()
    # a renamed or removed starter stage is not brought back
    RecruitmentStage.objects.filter(name="Saralash").update(name="Telefon suhbati")
    RecruitmentStage.objects.filter(name="Suhbat").delete()
    starter()
    assert set(RecruitmentStage.objects.filter(kind=StageKind.CUSTOM).values_list("name", flat=True)) == {"Telefon suhbati"}
