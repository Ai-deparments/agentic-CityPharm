"""The starter set (`hrapp starter`, 03.12): what a new company needs on day one so HR can work without filling every
settings page first — leave types, the three checklist templates (onboarding, probation, offboarding: «Asosiy», so they
start by themselves), the hiring stages with their roles, a work schedule, and the attendance / payroll settings rows.

Idempotent and safe on a working database: each part is made only while its own table is still empty (a company that
has already set up leave types, templates, stages or schedules keeps exactly what it has, even after deleting or
renaming a starter row). Real people are never touched. deploy/install.sh --bajar runs it after `hrapp migrate`.
"""

from __future__ import annotations

from datetime import time
from typing import Dict

from django.db import transaction
from django.utils import timezone

# the leave types (uz names: the company edits them in Settings → Time off)
LEAVE_TYPES = [   # legacy id, name, paid, colour
    ("starter-lt-annual", "Yillik taʼtil", True, "#2563eb"),
    ("starter-lt-sick", "Kasallik", True, "#ea580c"),
    ("starter-lt-unpaid", "Oʻz hisobidan", False, "#7c3aed"),
    ("starter-lt-maternity", "Tugʻruq taʼtili", True, "#db2777"),
]

# the checklist templates: kind → (name, description, tasks: name, type, assignee mode, offset days, anchor)
TEMPLATES = {
    "onboarding": ("Ishga kiritish", "Har yangi xodim uchun: ishga olinganda oʻzi boshlanadi", [
        ("Ish oʻrnini tayyorlash (stol, kompyuter, kirish kartasi)", "CHECKLIST", "HR_MANAGER", 1, "BEFORE"),
        ("Mehnat shartnomasini imzolash va yuklash", "UPLOAD", "HR_MANAGER", 0, "ON"),
        ("Pasport (ID-karta) nusxasini yuklash", "UPLOAD", "EMPLOYEE", 1, "AFTER"),
        ("Favqulodda aloqa maʼlumotlarini kiritish", "EMPLOYEE_INFORMATION", "EMPLOYEE", 1, "AFTER"),
        ("Jamoa bilan tanishtirish", "CHECKLIST", "LINE_MANAGER", 0, "ON"),
        ("Telegram botga ulanish (/start)", "CHECKLIST", "EMPLOYEE", 0, "ON"),
        ("Birinchi haftadan keyin suhbat", "CHECKLIST", "LINE_MANAGER", 7, "AFTER"),
    ]),
    "probation": ("Sinov muddati", "Ishga olinganda oʻzi boshlanadi; asosiy sana — sinov muddati tugaydigan kun", [
        ("Sinov muddati maqsadlarini kelishish", "CHECKLIST", "LINE_MANAGER", 83, "BEFORE"),
        ("Oraliq suhbat (45-kun)", "CHECKLIST", "LINE_MANAGER", 45, "BEFORE"),
        ("Sinov muddati boʻyicha qaror (davom ettirish / toʻxtatish)", "CHECKLIST", "LINE_MANAGER", 3, "BEFORE"),
        ("Qarorni hujjatlashtirish", "UPLOAD", "HR_MANAGER", 0, "ON"),
    ]),
    "offboarding": ("Ishdan chiqarish", "Xodim «Ishdan chiqmoqda» holatiga oʻtganda oʻzi boshlanadi", [
        ("Ishlarni topshirish", "CHECKLIST", "EMPLOYEE", 3, "BEFORE"),
        ("Noutbuk va kirish kartasini qaytarish", "CHECKLIST", "EMPLOYEE", 0, "ON"),
        ("Tizimlarga kirishni bekor qilish", "CHECKLIST", "HR_MANAGER", 0, "ON"),
        ("Yakuniy hisob-kitob (ish haqi, taʼtil)", "CHECKLIST", "HR_MANAGER", 0, "ON"),
        ("Chiqish suhbati", "CHECKLIST", "HR_MANAGER", 1, "BEFORE"),
    ]),
}

# the custom hiring stages between «Ariza» and «Taklif», with the behaviour each has (recruitment.models.StageRole)
STAGES = [("Saralash", "screening"), ("Suhbat", "interview")]

SCHEDULE = ("Standart ish vaqti", time(9), time(18), [6, 7], 60)


def _leave_types() -> int:
    from hrapp.apps.hr.time_off.models import LeaveType
    if LeaveType.objects.exists():
        return 0
    for order, (legacy, name, paid, color) in enumerate(LEAVE_TYPES):
        LeaveType.objects.create(legacy_id=legacy, name=name, paid=paid, color=color, sort_order=order)
    return len(LEAVE_TYPES)


def _templates() -> int:
    from hrapp.apps.hr.documents.models import ChecklistTemplate, ChecklistTemplateTask
    made = 0
    for kind, (name, description, tasks) in TEMPLATES.items():
        if ChecklistTemplate.objects.filter(kind=kind).exists():
            continue
        template = ChecklistTemplate.objects.create(legacy_id=f"starter-tpl-{kind}", kind=kind, name=name,
                                                    description=description, is_default=True, created_at=timezone.now())
        for order, (task, task_type, mode, offset, anchor) in enumerate(tasks, start=1):
            ChecklistTemplateTask.objects.create(template=template, order=order, name=task, type=task_type,
                                                 assignee_mode=mode, due_offset_days=offset, due_anchor=anchor)
        made += 1
    return made


def _stages() -> int:
    from hrapp.apps.hr.recruitment import services
    from hrapp.apps.hr.recruitment.models import RecruitmentStage, StageKind
    services.ensure_system_stages()
    if RecruitmentStage.objects.filter(kind=StageKind.CUSTOM).exists():
        return 0
    for name, role in STAGES:
        made = services.create_stage({"name": name})
        RecruitmentStage.objects.filter(id=made["id"]).update(role=role)
    return len(STAGES)


def _schedule() -> int:
    from hrapp.apps.hr.core.models import WorkSchedule
    if WorkSchedule.objects.exists():
        return 0
    name, start, end, days_off, lunch = SCHEDULE
    WorkSchedule.objects.create(legacy_id="starter-schedule", name=name, start_time=start, end_time=end,
                                days_off=days_off, break_minutes=lunch)
    return 1


def _settings() -> int:
    """The attendance, payroll and sheet settings rows, made with the pages' defaults when missing (late after 09:00:
    the starter schedule's start). Never changes a row that exists."""
    from hrapp.apps.hr.attendance import services as attendance
    from hrapp.apps.hr.attendance.models import AttendanceSettings
    from hrapp.apps.hr.payroll import services as payroll, sheet
    from hrapp.apps.hr.payroll.models import PayrollSettings, SheetConfig
    made = 0
    if not AttendanceSettings.objects.exists():
        row = attendance.settings()
        row.late_after = time(9)
        row.save(update_fields=["late_after"])
        made += 1
    if not PayrollSettings.objects.exists():
        payroll.settings_row()
        made += 1
    if not SheetConfig.objects.exists():
        sheet.config()
        made += 1
    return made


def _roles() -> int:
    try:
        from hrapp.apps.hr.auth.roles import ensure_hr_roles
    except ImportError:          # pragma: no cover — older layouts
        return 0
    ensure_hr_roles()
    return 0


@transaction.atomic
def starter() -> Dict[str, int]:
    """Make what is missing; returns how many rows of each part were made now (0 = it was there already)."""
    _roles()
    return {"leave_types": _leave_types(), "checklist_templates": _templates(), "hiring_stages": _stages(),
            "work_schedules": _schedule(), "settings": _settings()}
