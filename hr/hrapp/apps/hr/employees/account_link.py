"""Which web account is this employee (EmployeeProfile.web_user) — set by a person, never guessed (03.12).

Without the link an HR account is nobody on the staff list: a task with the role «HR» has no one to do it, the Mini App
does not know the HR person is HR, and «decides for» cannot tell their own leave from someone else's. So:

    GET  employees/<ref>/web-account   {"linked": {id, username, displayName, status} | null, "options": [...]}
    POST employees/<ref>/web-account   {"userId": <id> | null}      — bind (an account bound elsewhere: 409) / unbind

Both need `hr.settings.edit` (who manages the accounts' access already) and the employee within the caller's scope.
`options` are the active accounts not bound to anyone yet. The CLI binds the owner at `hrapp owner --employee …` and any
account at `hrapp users link NAME --employee …` through `link` here.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from django.db import transaction
from django.http import HttpRequest, HttpResponse

from hrapp.apps.accounts.access import audit_change, requires
from hrapp.apps.accounts.models import WebUser
from hrapp.apps.core.http import BodyError, answer, json_body, methods
from hrapp.apps.hr.access import HrError, hr_caller, refused
from hrapp.apps.hr.core.models import EmployeeProfile

from . import services


def _account(user: Optional[WebUser]) -> Optional[Dict[str, Any]]:
    if user is None:
        return None
    return {"id": user.id, "username": user.username, "displayName": user.display_name, "status": user.status}


def state(profile: EmployeeProfile) -> Dict[str, Any]:
    taken = EmployeeProfile.objects.filter(web_user__isnull=False).values_list("web_user_id", flat=True)
    free: List[WebUser] = list(WebUser.objects.filter(status="active").exclude(id__in=taken).order_by("display_name"))
    return {"linked": _account(profile.web_user if profile.web_user_id else None),
            "options": [_account(u) for u in free]}


@transaction.atomic
def link(profile: EmployeeProfile, user_id: Any) -> EmployeeProfile:
    """Bind `profile` to the web account `user_id` (None: unbind). An account is one person: bound elsewhere → 409."""
    profile = EmployeeProfile.objects.select_for_update().get(pk=profile.pk)
    if user_id in (None, ""):
        profile.web_user = None
    else:
        if not str(user_id).isdigit():
            raise HrError("userId: an account id is needed", "validation", 400, {"userId": "invalid"})
        user = WebUser.objects.filter(id=int(user_id)).first()
        if user is None:
            raise HrError("account not found", "not_found", 404)
        if user.status != "active":
            raise HrError("this account is switched off", "validation", 400, {"userId": "disabled"})
        other = EmployeeProfile.objects.filter(web_user=user).exclude(pk=profile.pk).first()
        if other is not None:
            raise HrError(f"this account is already {other.full_name}", "conflict", 409, {"userId": "taken"})
        profile.web_user = user
    profile.save(update_fields=["web_user", "updated_at"])
    return profile


@methods("GET", "POST")
@requires("hr.settings.edit")
def web_account(request: HttpRequest, ref: str) -> HttpResponse:
    try:
        profile = services.find(hr_caller(request), ref)
        if request.method == "POST":
            body = json_body(request)
            if not isinstance(body, dict) or "userId" not in body:
                raise HrError("userId is needed (null unbinds)", "validation", 400, {"userId": "required"})
            profile = link(profile, body.get("userId"))
            audit_change(request, request.person, "hr.employees.web_account", id=profile.id, account=profile.web_user_id)
            profile.refresh_from_db()
        return answer(state(profile))
    except (HrError, BodyError) as exc:
        return refused(exc if isinstance(exc, HrError) else HrError("bad json", "validation", 400))


# ------------------------------------------------------------------ the terminal (hrapp owner / hrapp users link)
LIVE = ("ACTIVE", "PROBATION", "ON_LEAVE", "ONBOARDING", "OFFBOARDING")


def _profile_by_ref(alias: str, ref: str) -> Optional[EmployeeProfile]:
    """An employee by id, legacy id (emp-001), work e-mail or full name — only when exactly one matches."""
    qs = EmployeeProfile.objects.using(alias)
    ref = str(ref or "").strip()
    if not ref:
        return None
    if ref.isdigit() and len(ref) <= 18:
        return qs.filter(id=int(ref)).first()
    hit = qs.filter(legacy_id=ref).first() or (qs.filter(work_email__iexact=ref).first() if "@" in ref else None)
    if hit is not None:
        return hit
    found = by_name(alias, ref)
    return found[0] if len(found) == 1 else None


def by_name(alias: str, name: str) -> List[EmployeeProfile]:
    """The working employees whose full name is exactly `name` (case and spacing aside): never a guess by parts."""
    want = " ".join(str(name or "").split()).casefold()
    words = want.split()
    if not words:
        return []
    qs = EmployeeProfile.objects.using(alias).filter(status__in=LIVE, first_name__iexact=words[0])
    return [p for p in qs if " ".join(p.full_name.split()).casefold() == want]


def cli_link(alias: str, username: str, employee_ref: Optional[str]) -> str:
    """Bind the web account `username` to the employee `employee_ref` (empty: unbind). Returns what happened, one line;
    raises HrError with the reason (not found, two match, bound elsewhere)."""
    user = WebUser.objects.using(alias).filter(username=username).first()
    if user is None:
        raise HrError(f"no web account {username}", "not_found", 404)
    with transaction.atomic(using=alias):
        if not employee_ref:
            EmployeeProfile.objects.using(alias).filter(web_user=user).update(web_user=None)
            return f"{username}: no employee now"
        profile = _profile_by_ref(alias, employee_ref)
        if profile is None:
            raise HrError(f"no single employee «{employee_ref}» (give the id, emp-… or the work e-mail)", "not_found", 404)
        other = EmployeeProfile.objects.using(alias).filter(web_user=user).exclude(pk=profile.pk).first()
        if other is not None:
            raise HrError(f"{username} is {other.full_name} already (unbind it first)", "conflict", 409)
        if profile.web_user_id and profile.web_user_id != user.id:
            raise HrError(f"{profile.full_name} has another web account", "conflict", 409)
        EmployeeProfile.objects.using(alias).filter(pk=profile.pk).update(web_user=user)
        return f"{username} = {profile.full_name} (#{profile.id})"
