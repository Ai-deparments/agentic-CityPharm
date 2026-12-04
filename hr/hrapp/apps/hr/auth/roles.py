"""The four HR roles as web roles (SECURITY_PLAN.md §2), their permission matrix and the upsert that seeds them.

The matrix is the HRMS's SECURITY_REQUIREMENTS.md §3.4 (23 sections × 4 roles): VE → `hr.<section>.view` +
`hr.<section>.edit`, V → `hr.<section>.view`, — → nothing. Every HR role but the employee's also holds `hr.pages` (may
open /hr): the cabinet is HR's (the owner, 03.12) — an employee checks in, asks for leave and sees their own requests in
the HR bot's Mini App (tma/), which never reads the web roles' `hr.pages`.
`hr_admin` holds every `hr.*` through the grant `hr.*` and its matrix is immutable (SR-AUTHZ-8); the other three
may be edited on Settings → Permissions. Scope (ALL / TEAM / SELF) is `hr.RoleScope`, one row per role.

    from hrapp.apps.hr.auth.roles import ensure_hr_roles
    ensure_hr_roles()          # idempotent: the coordinator calls it from a data migration and from the seed
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, FrozenSet, Iterable, List, Optional, Tuple

from django.db import transaction

from hrapp.apps.accounts.models import Role, RolePermission
from hrapp.apps.accounts.permissions import PERMISSIONS
from hrapp.apps.hr.core.models import RoleScope, Scope

VIEW_EDIT, VIEW, NONE = "view_edit", "view", "none"
LEVELS: Tuple[str, ...] = (VIEW_EDIT, VIEW, NONE)

# Section keys in the order of the matrix (the permission key is hr.<key>.view / hr.<key>.edit).
SECTIONS: Tuple[str, ...] = (
    "profile_picture", "personal_info", "address", "emergency_contact", "offboarding", "bank_info", "job_information",
    "work_schedule", "time_off", "attendance", "payroll", "documents",
    "recruitment", "checklists", "time_off_admin", "attendance_admin", "payroll_admin", "documents_module", "news",
    "reports", "settings", "billing", "messages",
)

# The UI's labels for the sections (the Settings → Permissions pages show these; en/uz as the platform does).
SECTION_LABELS: Dict[str, Dict[str, str]] = {
    "profile_picture": {"en": "Profile picture", "uz": "Profil rasmi"},
    "personal_info": {"en": "Personal information", "uz": "Shaxsiy ma'lumotlar"},
    "address": {"en": "Address", "uz": "Manzil"},
    "emergency_contact": {"en": "Emergency contact", "uz": "Favqulodda aloqa"},
    "offboarding": {"en": "Offboarding details", "uz": "Ishdan bo'shatish"},
    "bank_info": {"en": "Bank info", "uz": "Bank ma'lumotlari"},
    "job_information": {"en": "Job information", "uz": "Lavozim ma'lumotlari"},
    "work_schedule": {"en": "Work schedule", "uz": "Ish jadvali"},
    "time_off": {"en": "Time off", "uz": "Ta'til"},
    "attendance": {"en": "Attendance", "uz": "Davomat"},
    "payroll": {"en": "Payroll", "uz": "Ish haqi"},
    "documents": {"en": "Documents", "uz": "Hujjatlar"},
    "recruitment": {"en": "Recruitment", "uz": "Ishga qabul"},
    "checklists": {"en": "Checklists", "uz": "Nazorat ro'yxatlari"},
    "time_off_admin": {"en": "Time-off settings", "uz": "Ta'til sozlamalari"},
    "attendance_admin": {"en": "Attendance settings", "uz": "Davomat sozlamalari"},
    "payroll_admin": {"en": "Payroll settings", "uz": "Ish haqi sozlamalari"},
    "documents_module": {"en": "Shared documents", "uz": "Umumiy hujjatlar"},
    "news": {"en": "News", "uz": "Yangiliklar"},
    "reports": {"en": "Reports", "uz": "Hisobotlar"},
    "settings": {"en": "Settings", "uz": "Sozlamalar"},
    "billing": {"en": "Billing", "uz": "To'lov"},
    "messages": {"en": "Messages", "uz": "Xabarlar"},
}

# The matrix, column by column (SECURITY_REQUIREMENTS.md §3.4, rows 1–23).
_VE, _V, _N = VIEW_EDIT, VIEW, NONE
_ADMIN = {s: _VE for s in SECTIONS}
_SPECIALIST = {**_ADMIN, "bank_info": _V, "payroll": _V, "payroll_admin": _V, "billing": _N}
_MANAGER = {
    "profile_picture": _V, "personal_info": _V, "address": _V, "emergency_contact": _V, "offboarding": _V,
    "bank_info": _N, "job_information": _VE, "work_schedule": _VE, "time_off": _VE, "attendance": _VE, "payroll": _N,
    # time_off / attendance VE: a manager approves leave requests and attendance corrections of their direct reports
    # (the owner's decision, 2026-11-10; hr.access.HrCaller.decides_for keeps it to direct reports, never oneself).
    "documents": _V, "recruitment": _N, "checklists": _V, "time_off_admin": _N, "attendance_admin": _N,
    "payroll_admin": _N, "documents_module": _V, "news": _V, "reports": _N, "settings": _N, "billing": _N,
    "messages": _VE,
}
_EMPLOYEE = {
    "profile_picture": _VE, "personal_info": _VE, "address": _VE, "emergency_contact": _VE, "offboarding": _V,
    "bank_info": _V, "job_information": _V, "work_schedule": _V, "time_off": _V, "attendance": _V, "payroll": _N,
    "documents": _VE, "recruitment": _N, "checklists": _N, "time_off_admin": _N, "attendance_admin": _N,
    "payroll_admin": _N, "documents_module": _V, "news": _V, "reports": _N, "settings": _N, "billing": _N,
    "messages": _VE,
}


@dataclass(frozen=True)
class HrRole:
    key: str
    name: Dict[str, str]                 # {en, uz}
    description: Dict[str, str]
    scope: str                           # Scope.ALL | TEAM | SELF
    matrix: Dict[str, str]               # section → level
    immutable: bool = False              # the Admin matrix never changes (SR-AUTHZ-8)
    wildcard: bool = False               # granted as hr.* (every hr permission, present and future)
    cabinet: bool = True                 # holds `hr.pages` (may open the web cabinet /hr)

    def grants(self) -> FrozenSet[str]:
        """The permission keys this role holds."""
        if self.wildcard:
            return frozenset({"hr.*", "hr.pages"})
        return frozenset(({"hr.pages"} if self.cabinet else set()) | set(grants_of(self.matrix)))


def grants_of(matrix: Dict[str, str]) -> List[str]:
    """The permission keys a section → level matrix spells out."""
    out: List[str] = []
    for section, level in matrix.items():
        if level in (VIEW, VIEW_EDIT):
            out.append(f"hr.{section}.view")
        if level == VIEW_EDIT:
            out.append(f"hr.{section}.edit")
    return out


def matrix_of(grants: Iterable[str]) -> Dict[str, str]:
    """Section → level from a role's permission keys (`*` and `hr.*` are VIEW_EDIT everywhere)."""
    have = set(grants)
    if "*" in have or "hr.*" in have:
        return {s: VIEW_EDIT for s in SECTIONS}
    out: Dict[str, str] = {}
    for s in SECTIONS:
        if f"hr.{s}.edit" in have:
            out[s] = VIEW_EDIT
        elif f"hr.{s}.view" in have:
            out[s] = VIEW
        else:
            out[s] = NONE
    return out


HR_ROLES: Tuple[HrRole, ...] = (
    HrRole("hr_admin", {"en": "HR Administrator", "uz": "HR Administrator"},
           {"en": "Sees and changes everything in HR.", "uz": "HR bo'limida hamma narsani ko'radi va o'zgartiradi."},
           Scope.ALL, _ADMIN, immutable=True, wildcard=True),
    HrRole("hr_specialist", {"en": "Human Resource", "uz": "Inson resurslari"},
           {"en": "Manages every employee record and hiring; payroll and bank details read-only.",
            "uz": "Barcha xodim yozuvlari va ishga qabulni boshqaradi; ish haqi va bank ma'lumotlari faqat ko'rish."},
           Scope.ALL, _SPECIALIST),
    HrRole("hr_manager", {"en": "Manager", "uz": "Rahbar"},
           {"en": "Sees their team; changes job information and schedules.",
            "uz": "O'z jamoasini ko'radi; lavozim ma'lumotlari va jadvallarni o'zgartiradi."},
           Scope.TEAM, _MANAGER),
    HrRole("hr_employee", {"en": "Employee", "uz": "Xodim"},
           {"en": "Manages their own details and requests.", "uz": "O'z ma'lumotlari va so'rovlarini mustaqil boshqaradi."},
           Scope.SELF, _EMPLOYEE, cabinet=False),
)
HR_ROLE_KEYS: FrozenSet[str] = frozenset(r.key for r in HR_ROLES)


def hr_role(key: str) -> Optional[HrRole]:
    return next((r for r in HR_ROLES if r.key == key), None)


def _check_known() -> None:
    for role in HR_ROLES:
        for grant in role.grants():
            if grant != "hr.*" and grant not in PERMISSIONS:
                raise KeyError(f"HR role {role.key} grants unknown permission {grant} (accounts/permissions.py)")


@transaction.atomic
def ensure_hr_roles(language: str = "en") -> Dict[str, int]:
    """Upsert the four HR roles, their grants and their scope rows. Idempotent: run twice = the same rows.
    A role that already exists keeps its name and description (a company may have renamed it) and, unless
    `immutable`, its edited grants are kept too — only `hr.pages` follows the spec (added back to a cabinet role, taken
    from one that is not: the employee's). Returns counts
    {roles_created, roles_updated}."""
    _check_known()
    created = updated = 0
    for spec in HR_ROLES:
        role, made = Role.objects.get_or_create(
            key=spec.key, defaults={"name": spec.name[language], "description": spec.description[language], "builtin": True})
        if made:
            created += 1
        else:
            updated += 1
        wanted = spec.grants()
        have = set(role.grants.values_list("permission", flat=True))
        if made or spec.immutable:
            RolePermission.objects.filter(role=role).exclude(permission__in=wanted).delete()
            missing = wanted - have
        else:
            missing = {"hr.pages"} - have if spec.cabinet else set()
            if not spec.cabinet:
                RolePermission.objects.filter(role=role, permission="hr.pages").delete()
        RolePermission.objects.bulk_create([RolePermission(role=role, permission=p) for p in sorted(missing)],
                                           ignore_conflicts=True)
        RoleScope.objects.update_or_create(role=role, defaults={"scope": spec.scope})
    return {"roles_created": created, "roles_updated": updated}
