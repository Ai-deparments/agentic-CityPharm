"""What the auth module's views answer: who is signed in (for the HR shell) and the roles the Settings → Permissions
pages read and change. Business rules live here; views stay thin."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from django.db import transaction

from hrapp.apps.accounts.models import Role, RolePermission, UserRole, WebUser
from hrapp.apps.accounts.permissions import Principal
from hrapp.apps.hr.access import HrCaller, HrError
from hrapp.apps.hr.core.models import EmployeeProfile, RoleScope, Scope
from hrapp.runtime.clock import company_date
from hrapp.apps.hr.auth.roles import (LEVELS, SECTION_LABELS, SECTIONS, VIEW, VIEW_EDIT, grants_of, hr_role,
                                        matrix_of)

# Roles the Permissions pages show: the HR roles and any role that grants something in HR (the owner's `*` too).
_HR_GRANT_PREFIXES = ("hr.", "*")


def me_payload(person: Principal, caller: HrCaller) -> Dict[str, Any]:
    """GET /api/hr/me — the signed-in caller as the HR shell reads it (lib/http.ts HrMe)."""
    employee = caller.employee
    email = None
    if person.realm == "staff" and person.id is not None:      # the caller's own address, for the account menu
        email = WebUser.objects.filter(id=person.id).values_list("email", flat=True).first()
    return {
        "user": {
            "id": person.id,
            "username": person.username,
            "displayName": person.name,
            "email": email,
            "roles": list(person.roles),
            "permissions": sorted(person.permissions),
        },
        "employee": _employee(employee),
        "scope": caller.scope,
        "today": company_date().isoformat(),        # the company's day (its clock), for pages' default periods
    }


def _employee(profile: Optional[EmployeeProfile]) -> Optional[Dict[str, Any]]:
    if profile is None:
        return None
    return {
        "id": profile.id,
        "legacyId": profile.legacy_id,
        "firstName": profile.first_name,
        "lastName": profile.last_name,
        "departmentId": profile.department_id,
        "managerId": profile.manager_id,
    }


# ------------------------------------------------------------------ roles


def _is_hr_role(role: Role, grants: List[str]) -> bool:
    return hr_role(role.key) is not None or any(g == "*" or g.startswith("hr.") for g in grants)


def _members(role_ids: List[int]) -> Dict[int, List[Dict[str, Any]]]:
    """Who holds each role, oldest grant first: the account's name and its HR employee record (ids only)."""
    links = list(UserRole.objects.filter(role_id__in=role_ids).order_by("granted_at", "user_id")
                 .values_list("role_id", "user_id", "user__display_name"))
    profiles = {web_user_id: (pk, legacy) for web_user_id, pk, legacy in EmployeeProfile.objects
                .filter(web_user_id__in={u for _, u, _ in links}).values_list("web_user_id", "id", "legacy_id")}
    out: Dict[int, List[Dict[str, Any]]] = {}
    for role_id, user_id, name in links:
        employee_id, legacy_id = profiles.get(user_id, (None, None))
        out.setdefault(role_id, []).append({"userId": user_id, "displayName": name, "employeeId": employee_id,
                                            "employeeLegacyId": legacy_id})
    return out


def _role_payload(role: Role, grants: List[str], scope: str, members: List[Dict[str, Any]], detail: bool = False) -> Dict[str, Any]:
    spec = hr_role(role.key)
    out = {
        "id": role.id,
        "key": role.key,
        "name": role.name,
        "description": role.description,
        "isDefault": role.key == "hr_admin",                 # the UI's "default" = the immutable admin matrix
        "isBuiltin": bool(role.builtin),
        "immutable": bool(spec and spec.immutable) or "*" in grants,
        "scope": scope.lower(),                              # all | team | self, as the UI spells it
        "permissions": matrix_of(grants),
        "memberCount": len(members),
        "members": members,
    }
    if detail:
        out["memberIds"] = [m["userId"] for m in members]
    return out


def list_roles() -> List[Dict[str, Any]]:
    scopes = dict(RoleScope.objects.values_list("role_id", "scope"))
    shown = []
    for role in Role.objects.order_by("id").prefetch_related("grants"):
        grants = [g.permission for g in role.grants.all()]
        if _is_hr_role(role, grants):
            shown.append((role, grants))
    members = _members([role.id for role, _ in shown])
    return [_role_payload(role, grants, scopes.get(role.id, Scope.ALL), members.get(role.id, [])) for role, grants in shown]


def get_role(role_id: int) -> Dict[str, Any]:
    role = Role.objects.filter(id=role_id).prefetch_related("grants").first()
    if role is None:
        raise HrError("role not found", "not_found", 404)
    grants = [g.permission for g in role.grants.all()]
    if not _is_hr_role(role, grants):
        raise HrError("role not found", "not_found", 404)
    scope = RoleScope.objects.filter(role=role).values_list("scope", flat=True).first() or Scope.ALL
    return _role_payload(role, grants, scope, _members([role.id]).get(role.id, []), detail=True)


def sections() -> List[Dict[str, Any]]:
    """The sections × levels the Permissions page draws."""
    return [{"key": s, "label": SECTION_LABELS[s], "levels": list(LEVELS)} for s in SECTIONS]


@transaction.atomic
def set_permission(role_id: int, section: str, level: str, actor: Principal) -> Dict[str, Any]:
    """Change one section's level for a role that may be edited (SR-AUTHZ-8: the admin matrix is immutable;
    SR-AUTHZ-10: nobody raises a level they do not hold themselves, nor a role they are a member of)."""
    if section not in SECTIONS:
        raise HrError("unknown section", "validation", 400, {"section": "unknown"})
    if level not in LEVELS:
        raise HrError("unknown level", "validation", 400, {"level": "unknown"})
    role = Role.objects.select_for_update().filter(id=role_id).first()
    if role is None:
        raise HrError("role not found", "not_found", 404)
    grants = list(role.grants.values_list("permission", flat=True))
    if not _is_hr_role(role, grants):
        raise HrError("role not found", "not_found", 404)
    spec = hr_role(role.key)
    if (spec and spec.immutable) or "*" in grants or "hr.*" in grants:
        raise HrError("this role's permissions cannot be changed", "forbidden", 403)
    wanted = set(grants_of({section: level}))
    if level in (VIEW, VIEW_EDIT) and not all(actor.can(p) for p in wanted):
        raise HrError("you cannot grant more than you hold", "forbidden", 403)
    if actor.id is not None and actor.realm == "staff" and level == VIEW_EDIT and \
            UserRole.objects.filter(role=role, user_id=actor.id).exists() and f"hr.{section}.edit" not in grants:
        raise HrError("you cannot raise a role you hold", "forbidden", 403)
    own = {f"hr.{section}.view", f"hr.{section}.edit"}
    RolePermission.objects.filter(role=role, permission__in=own - wanted).delete()
    RolePermission.objects.bulk_create([RolePermission(role=role, permission=p) for p in sorted(wanted - set(grants))],
                                       ignore_conflicts=True)
    return get_role(role.id)


_SCOPE_RANK = {Scope.SELF: 0, Scope.TEAM: 1, Scope.ALL: 2}


@transaction.atomic
def set_scope(role_id: int, scope: str, actor: Principal, actor_scope: str) -> Dict[str, Any]:
    """Change whose records a role reaches (all | team | self). The admin matrix and `*` roles stay ALL (SR-AUTHZ-8);
    nobody gives a scope wider than their own, nor changes the scope of a role they hold (SR-AUTHZ-10)."""
    wanted = scope.upper()
    if wanted not in Scope.values:
        raise HrError("unknown scope", "validation", 400, {"scope": "unknown"})
    role = Role.objects.select_for_update().filter(id=role_id).first()
    if role is None:
        raise HrError("role not found", "not_found", 404)
    grants = list(role.grants.values_list("permission", flat=True))
    if not _is_hr_role(role, grants):
        raise HrError("role not found", "not_found", 404)
    spec = hr_role(role.key)
    if (spec and spec.immutable) or "*" in grants or "hr.*" in grants:
        raise HrError("this role's scope cannot be changed", "forbidden", 403)
    if _SCOPE_RANK[wanted] > _SCOPE_RANK.get(actor_scope, 0):
        raise HrError("you cannot give a scope wider than your own", "forbidden", 403)
    if actor.id is not None and actor.realm == "staff" and UserRole.objects.filter(role=role, user_id=actor.id).exists():
        raise HrError("you cannot change the scope of a role you hold", "forbidden", 403)
    RoleScope.objects.update_or_create(role=role, defaults={"scope": wanted})
    return get_role(role.id)


def list_users() -> List[Dict[str, Any]]:
    """Web accounts and the HR roles each holds (the role-members UI), names only."""
    roles = {r.id: r for r in Role.objects.prefetch_related("grants")}
    hr_ids = {rid for rid, r in roles.items() if _is_hr_role(r, [g.permission for g in r.grants.all()])}
    links: Dict[int, List[str]] = {}
    for user_id, role_id in UserRole.objects.filter(role_id__in=hr_ids).values_list("user_id", "role_id"):
        links.setdefault(user_id, []).append(roles[role_id].key)
    profiles = dict(EmployeeProfile.objects.filter(web_user_id__in=links.keys()).values_list("web_user_id", "id"))
    out = []
    for user in WebUser.objects.filter(id__in=links.keys()).order_by("display_name"):
        out.append({"id": user.id, "username": user.username, "displayName": user.display_name,
                    "status": user.status, "roles": sorted(links[user.id]), "employeeId": profiles.get(user.id)})
    return out
