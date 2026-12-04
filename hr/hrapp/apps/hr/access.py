"""Shared helpers every HR view uses (coordinator-owned): the caller's HR identity and scope, and client-visible errors.

    from hrapp.apps.hr.access import HrError, hr_caller, refused

A view:   @methods("GET") @requires("hr.time_off.view") def mine(request): caller = hr_caller(request) ...
Scope (SECURITY_PLAN.md §2): ALL sees every employee; TEAM the caller's reports (manager chain) and itself; SELF only
itself. Outside the scope the answer is 404, never 403 (blueprint rule).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from django.db.models import QuerySet
from django.http import HttpRequest, HttpResponse

from hrapp.apps.accounts.access import who
from hrapp.apps.core.http import answer
from hrapp.apps.hr.core.models import EmployeeProfile, RoleScope, Scope


class HrError(Exception):
    """An error the client may see: `code` ("validation" | "not_found" | "conflict" | "forbidden" | "state"), HTTP status,
    optional per-field messages {field: message}."""

    def __init__(self, message: str, code: str = "validation", status: int = 400, fields: Optional[dict] = None):
        super().__init__(message)
        self.code, self.status, self.fields = code, status, fields or {}


def refused(exc: Exception) -> HttpResponse:
    """The JSON answer for an HrError; anything else is a plain 404 so nothing internal leaks."""
    if isinstance(exc, HrError):
        body = {"error": str(exc), "code": exc.code}
        if exc.fields:
            body["fields"] = exc.fields
        return answer(body, exc.status)
    return answer({"error": "not found", "code": "not_found"}, 404)


@dataclass(frozen=True)
class HrCaller:
    user_id: Optional[int]
    employee: Optional[EmployeeProfile]
    scope: str                # ALL | TEAM | SELF — the widest scope among the caller's roles
    is_operator: bool         # the one-time terminal key (no account yet): acts as ALL

    def visible(self) -> QuerySet:
        """Employees this caller may see — the base of every per-employee query."""
        qs = EmployeeProfile.objects.all()
        if self.scope == Scope.ALL or self.is_operator:
            return qs
        if self.employee is None:
            return qs.none()
        if self.scope == Scope.TEAM:
            return qs.filter(id__in=self.employee.team_ids() | {self.employee.id})
        return qs.filter(id=self.employee.id)

    def may_see(self, employee_id: int) -> bool:
        return self.visible().filter(id=employee_id).exists()

    def decides_for(self, employee: EmployeeProfile) -> bool:
        """Whether this caller may decide for `employee` — approve or reject their leave, approve or correct their
        attendance, change their request — once the view has checked the section's `.edit`. Never for oneself
        (SR-AUTHZ-12). Scope ALL (HR Admin, HR, the owner): anyone. Scope TEAM (a manager): a direct report only — the
        owner's decision, 2026-11-10; the rest of the chain below stays visible but is decided by its own manager or
        by HR. Scope SELF: nobody."""
        if self.employee is not None and employee.id == self.employee.id:
            return False
        if self.scope == Scope.ALL or self.is_operator:
            return True
        if self.scope == Scope.TEAM and self.employee is not None:
            return employee.manager_id == self.employee.id
        return False


def hr_caller(request: HttpRequest) -> HrCaller:
    return caller_for(who(request))


def caller_for(person) -> HrCaller:
    """The HR identity and scope of a Principal (a signed-in web account, the one-time key's holder, or None) — the
    same rule for a request and for an agent's tool acting for the web account of the person who asked (payroll v2)."""
    if person is None:
        return HrCaller(None, None, Scope.SELF, False)
    if person.realm == "operator":
        return HrCaller(None, None, Scope.ALL, True)
    user_id = person.id if person.realm == "staff" else None
    employee = EmployeeProfile.objects.filter(web_user_id=user_id).first() if user_id else None
    # No RoleScope row at all: the grants decide — the owner ('*') or an 'hr.*' role sees everyone. The grants are read
    # directly: can() is for registered permission keys and raises on a wildcard.
    scopes = set(RoleScope.objects.filter(role__member_links__user_id=user_id).values_list("scope", flat=True)) if user_id else set()
    if Scope.ALL in scopes or (not scopes and ({"*", "hr.*"} & set(person.permissions))):
        scope = Scope.ALL
    elif Scope.TEAM in scopes:
        scope = Scope.TEAM
    else:
        scope = Scope.SELF
    return HrCaller(user_id, employee, scope, False)
