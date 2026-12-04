"""/api/hr/tma/* — the HR bot's Telegram Mini App (check-in, one's month, corrections; HR's «Bugun» board). Rules are in
checkin.py; here only who is asking.

Who: every call carries `Authorization: tma <initData>` — the string Telegram gave the Mini App. It is checked here with
the bot's token (HMAC-SHA256, key = HMAC("WebAppData", token): core.telegram.org/bots/webapps#validating-data-received-
via-the-mini-app), at most MAX_AGE old; the Telegram user id in it is matched to the staff list (employees.telegram_id,
active) and their HR profile. No valid signature → 401; signed but not on the staff list → 403 `not_linked`.

Role, decided here and only here: «hr» when the person's web account may edit attendance (hr.attendance.edit; their HR
scope, ALL or TEAM, from the same roles: access.caller_for), or the person is the company's owner (company.yaml
`channels.owner_chat`); else «employee» (only themself). An employee gets 403 on every hr/* call.

The stand only: with HR_TMA_DEV=1 (the environment or the company's .env), a request from this computer that is not at
the public address may name the Telegram id in `X-Tma-Dev: <id>` instead of a signature (like the candidate app's
dev-auth). Never at the public address.

No cookie is read or set, so the session's CSRF rule does not apply (csrf_exempt): another site cannot forge a valid
initData. Changes are JSON (JsonOnlyMiddleware).
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import time
from dataclasses import dataclass
from functools import wraps
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional
from urllib.parse import parse_qsl

from django.conf import settings as dj
from django.http import HttpRequest, HttpResponse
from django.views.decorators.csrf import csrf_exempt

from hrapp.apps.core.http import BodyError, answer, json_body, methods
from hrapp.apps.core.middleware import body_limit
from hrapp.apps.hr import files
from hrapp.apps.hr.access import HrCaller, HrError, caller_for
from hrapp.apps.hr.core.models import EmployeeProfile, Scope

from . import checkin, services

MAX_AGE = 24 * 3600                   # an initData older than a day is refused (the app is reopened from the bot)
HR_PERMISSION = "hr.attendance.edit"
SHEET_PATH = "/hr/payroll/employee"


# ------------------------------------------------------------------ settings of the company
def _company_env() -> Dict[str, str]:
    folder = getattr(dj, "COMPANY_DIR", None)
    if not folder:
        return {}
    try:
        from hrapp.envfile import read_env
        return read_env(Path(folder) / ".env")
    except Exception:  # noqa: BLE001
        return {}


def setting(name: str) -> str:
    return os.environ.get(name) or _company_env().get(name, "")


def _company() -> Dict[str, Any]:
    folder = getattr(dj, "COMPANY_DIR", None)
    if not folder or not (Path(folder) / "company.yaml").exists():
        return {}
    try:
        from hrapp.switch import read_company
        return read_company(Path(folder) / "company.yaml")[1] or {}
    except Exception:  # noqa: BLE001
        return {}


def bot_tokens() -> List[str]:
    """The tokens whose signature is accepted: HR_TMA_BOT_TOKEN when set, and the main bot's (the front `main`'s
    token_env, TELEGRAM_BOT_TOKEN by default) — the Mini App is opened from the HR bot."""
    names = ["HR_TMA_BOT_TOKEN"]
    front = ((_company().get("fronts") or {}).get("main") or {})
    names.append(str(front.get("token_env") or "TELEGRAM_BOT_TOKEN"))
    out: List[str] = []
    for n in names:
        v = setting(n)
        if v and v not in out:
            out.append(v)
    return out


def owner_telegram() -> Optional[int]:
    chat = str(((_company().get("channels") or {}).get("owner_chat")) or "").strip()
    return int(chat) if chat.isdigit() else None


def dev_mode() -> bool:
    return setting("HR_TMA_DEV").lower() in ("1", "true", "yes")


# ------------------------------------------------------------------ initData
class BadInitData(Exception):
    pass


def verify_init_data(raw: str, tokens: List[str], max_age: int = MAX_AGE, now: Optional[float] = None) -> Dict[str, Any]:
    """The Telegram user of a signed initData; raises BadInitData when no token's HMAC matches, it is too old, or it
    carries no user."""
    if not raw or not tokens or len(raw) > 8192:
        raise BadInitData("missing")
    pairs = parse_qsl(raw, keep_blank_values=True, strict_parsing=False)
    data = dict(pairs)
    given = data.pop("hash", "")
    if not given or len(pairs) != len(data) + 1:
        raise BadInitData("hash")
    check = "\n".join(f"{k}={v}" for k, v in sorted(data.items()))
    ok = False
    for token in tokens:
        secret = hmac.new(b"WebAppData", token.encode(), hashlib.sha256).digest()
        want = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
        if hmac.compare_digest(want, given.lower()):
            ok = True
            break
    if not ok:
        raise BadInitData("signature")
    try:
        auth_date = int(data.get("auth_date") or 0)
    except ValueError:
        raise BadInitData("auth_date") from None
    moment = time.time() if now is None else now
    if auth_date <= 0 or moment - auth_date > max_age or auth_date - moment > 300:
        raise BadInitData("expired")
    try:
        user = json.loads(data.get("user") or "{}")
    except ValueError:
        raise BadInitData("user") from None
    if not isinstance(user, dict) or not isinstance(user.get("id"), int):
        raise BadInitData("user")
    return user


# ------------------------------------------------------------------ who is asking
@dataclass(frozen=True)
class TmaCaller:
    employee: EmployeeProfile
    role: str                          # employee | hr
    hr: HrCaller                       # their HR scope (SELF for an employee)
    telegram_id: int

    @property
    def name(self) -> str:
        return self.employee.full_name


class Refusal(Exception):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status, self.code = status, code


def _telegram_id(request: HttpRequest) -> int:
    header = request.headers.get("Authorization") or ""
    if header[:4].lower() == "tma ":
        try:
            user = verify_init_data(header[4:].strip(), bot_tokens())
        except BadInitData:
            raise Refusal(401, "unauthorized", "Telegram imzosi tekshiruvdan oʻtmadi. Ilovani botdan qayta oching.") from None
        return int(user["id"])
    dev = (request.headers.get("X-Tma-Dev") or "").strip()
    if dev and dev.isdigit() and dev_mode() and not getattr(request, "hrapp_public", False):
        return int(dev)
    raise Refusal(401, "unauthorized", "Ilovani Telegramdagi HR botdan oching.")


def identify(request: HttpRequest) -> TmaCaller:
    tid = _telegram_id(request)
    emp = (EmployeeProfile.objects.select_related("office", "work_schedule", "job_title", "employee", "web_user")
           .filter(employee__telegram_id=tid, employee__status="active").first())
    if emp is None or emp.status not in checkin.ACTIVE:
        raise Refusal(403, "not_linked", "Siz xodimlar roʻyxatida topilmadingiz. HR boʻlimiga murojaat qiling.")
    principal = None
    if emp.web_user_id and emp.web_user is not None and getattr(emp.web_user, "is_active", True):
        principal = emp.web_user.principal()
    if principal is not None and principal.can(HR_PERMISSION):
        caller = caller_for(principal)
        if caller.employee is None:
            caller = HrCaller(caller.user_id, emp, caller.scope, False)
        return TmaCaller(emp, "hr", caller, tid)
    if owner_telegram() == tid:
        return TmaCaller(emp, "hr", HrCaller(principal.id if principal else None, emp, Scope.ALL, False), tid)
    return TmaCaller(emp, "employee", HrCaller(principal.id if principal else None, emp, Scope.SELF, False), tid)


def _error(status: int, code: str, message: str, **extra: Any) -> HttpResponse:
    return answer({"error": message, "code": code, **extra}, status)


def tma_view(hr_only: bool = False) -> Callable[[Callable[..., Any]], Callable[..., HttpResponse]]:
    def wrap(fn: Callable[..., Any]) -> Callable[..., HttpResponse]:
        @csrf_exempt
        @wraps(fn)
        def view(request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponse:
            try:
                who = identify(request)
                if hr_only and who.role != "hr":
                    return _error(403, "forbidden", "Bu boʻlim faqat HR uchun.")
                body: dict = {}
                if request.method == "POST":
                    try:
                        body = json_body(request) or {}
                    except BodyError:
                        return _error(400, "validation", "bad json")
                    if not isinstance(body, dict):
                        return _error(400, "validation", "bad json")
                return answer(fn(request, who, body, *args, **kwargs))
            except Refusal as exc:
                return _error(exc.status, exc.code, str(exc))
            except HrError as exc:
                extra = dict(getattr(exc, "extra", {}) or {})
                if exc.fields:
                    extra["fields"] = exc.fields
                return _error(exc.status, exc.code, str(exc), **extra)
        return view
    return wrap


def _sheet_url(request: HttpRequest) -> Optional[str]:
    base = setting("HR_WEB_URL").rstrip("/")
    if not base:
        host = request.get_host()
        https = (request.META.get("HTTP_X_FORWARDED_PROTO") or "").lower() == "https" or request.is_secure()
        base = f"{'https' if https else 'http'}://{host}"
    return base + SHEET_PATH


# ------------------------------------------------------------------ the views
@methods("GET")
@tma_view()
def me(request: HttpRequest, who: TmaCaller, body: dict) -> dict:
    return {"employee": checkin.employee_json(who.employee), "role": who.role,
            "company": str((_company().get("company") or {}).get("name") or ""),
            "webSheetUrl": _sheet_url(request) if who.role == "hr" else None,
            "now": services.now_utc().isoformat(), "timezone": services.zone_name_for(who.employee)}


@methods("GET")
@tma_view()
def today(request: HttpRequest, who: TmaCaller, body: dict) -> dict:
    return checkin.today_json(who.employee)


@body_limit(checkin.PHOTO_BODY_LIMIT)            # the selfie travels with the mark (base64 in the JSON)
@methods("POST")
@tma_view()
def check_in(request: HttpRequest, who: TmaCaller, body: dict) -> dict:
    return checkin.check_in(who.employee, body)


@body_limit(checkin.PHOTO_BODY_LIMIT)
@methods("POST")
@tma_view()
def check_out(request: HttpRequest, who: TmaCaller, body: dict) -> dict:
    return checkin.check_out(who.employee, body)


@csrf_exempt
@methods("GET")
def photo(request: HttpRequest, session_id: str, side: str) -> HttpResponse:
    """The selfie of one of the caller's own marks (an employee: only their own; HR: within their scope). The app
    fetches it with the signed initData and shows it in place; 404 for anything else."""
    from .models import AttendanceSession
    try:
        who = identify(request)
        if side not in ("in", "out") or not session_id.isdigit():
            raise HrError("not found", "not_found", 404)
        visible = who.hr.visible() if who.role == "hr" else EmployeeProfile.objects.filter(id=who.employee.id)
        row = AttendanceSession.objects.filter(id=int(session_id), employee__in=visible).first()
        if row is None:
            raise HrError("not found", "not_found", 404)
        return files.attachment(checkin.photo_path(row, side), f"belgi-{row.id}-{side}.jpg", "image/jpeg", inline=True)
    except Refusal as exc:
        return _error(exc.status, exc.code, str(exc))
    except HrError as exc:
        return _error(exc.status, exc.code, str(exc))


@methods("GET")
@tma_view()
def month(request: HttpRequest, who: TmaCaller, body: dict) -> dict:
    return checkin.month_json(who.employee, checkin.parse_month(request.GET.get("month"), services.zone_name_for(who.employee)))


@methods("GET")
@tma_view()
def requests(request: HttpRequest, who: TmaCaller, body: dict) -> dict:
    return checkin.my_requests(who.employee)


@methods("POST")
@tma_view()
def corrections(request: HttpRequest, who: TmaCaller, body: dict) -> dict:
    return checkin.request_correction(who.employee, body)


@methods("GET")
@tma_view(hr_only=True)
def hr_today(request: HttpRequest, who: TmaCaller, body: dict) -> dict:
    return checkin.board(who.hr, (request.GET.get("office") or "").strip() or None)


@methods("GET")
@tma_view(hr_only=True)
def hr_month(request: HttpRequest, who: TmaCaller, body: dict) -> dict:
    emp = services.employee_of(who.hr, request.GET.get("employee") or "")
    return checkin.month_json(emp, checkin.parse_month(request.GET.get("month"), services.zone_name_for(emp)))


@methods("GET")
@tma_view(hr_only=True)
def hr_corrections(request: HttpRequest, who: TmaCaller, body: dict) -> dict:
    return {"items": checkin.corrections_for(who.hr, (request.GET.get("status") or "PENDING").upper())}


@methods("POST")
@tma_view(hr_only=True)
def hr_decide(request: HttpRequest, who: TmaCaller, body: dict, correction_id: str, action: str) -> dict:
    if action not in ("approve", "reject"):
        raise HrError("not found", "not_found", 404)
    return checkin.decide(who.hr, who.name, correction_id, action == "approve", body.get("note"))
