"""Leave in the HR bot (03.12): a new request goes to the HR people who decide it, privately in the company's HR bot,
with «Tasdiqlash» / «Rad etish»; the decision goes back to the employee. The same way as the interview invitations
(recruitment/yollash/taklif.py): the hr-desk package's minute job calls `tell_pending`, a press is its chat command
/tatil <request>.<op>[.<value>] → `press`, and the rights are checked here in code on every press, never from words.

    a request is made (the Mini App, the cabinet) → LeaveRequestEvent PENDING, told_at empty
    → `tell_pending`: to everyone who may decide for that employee (`decider`: the owner, HR's approvers, an HR web
      account with hr.time_off.edit bound to the person's Telegram on the staff list — each within HrCaller.decides_for),
      a short line «Laylo A. — Yillik taʼtil, 12–19 dekabr (8 kun)» with the buttons
    → «Tasdiqlash» → services.decide APPROVED; «Rad etish» → a reason (buttons) → services.decide REJECTED
    → the decision's event → `tell_pending` tells the employee (their own Telegram on the staff list).

A request already decided in the cabinet is never asked again: a PENDING event whose request is no longer pending is
marked told without a message. Nothing here reaches a model; the employee's note is shown trimmed.
"""

from __future__ import annotations

import re
from datetime import date, timedelta
from typing import Any, Callable, Dict, List, Optional, Tuple

from django.db import transaction
from django.utils import timezone

from hrapp.apps.hr.access import HrCaller, HrError
from hrapp.apps.hr.core.models import EmployeeProfile, Scope

from . import services
from .models import LeaveBalance, LeaveRequest, LeaveRequestEvent, RequestStatus

COMMAND = "tatil"                         # the hr-desk package's chat command
FRONT = "main"                            # the company's HR bot
EDIT = "hr.time_off.edit"
FRESH = timedelta(days=2)                 # older news is not sent (e.g. the bot was off for a week)
MAX_TRIES = 10                            # nobody reachable for ~10 minutes: the cabinet still has it
ARG = re.compile(r"^(\d{1,12})\.([a-z]{1,2})(?:\.(\d{1,2}))?$")
LIVE = ("ACTIVE", "PROBATION", "ON_LEAVE", "ONBOARDING", "OFFBOARDING")

MONTHS = {"uz": ["yanvar", "fevral", "mart", "aprel", "may", "iyun", "iyul", "avgust", "sentabr", "oktabr", "noyabr", "dekabr"],
          "ru": ["января", "февраля", "марта", "апреля", "мая", "июня", "июля", "августа", "сентября", "октября", "ноября",
                 "декабря"]}
REASONS = ({"uz": "Bu kunlarda ish koʻp", "ru": "В эти дни много работы"},
           {"uz": "Boshqa sanani tanlang", "ru": "Выберите другие даты"},
           {"uz": "Qoldiq yetarli emas", "ru": "Недостаточно дней"},
           {"uz": "Boshqa sabab — HR bilan gaplashing", "ru": "Другая причина — поговорите с HR"})

TEXT = {
    "new": {"uz": "🗓 Yangi taʼtil soʻrovi", "ru": "🗓 Новая заявка на отпуск"},
    "who": {"uz": "{name} — {type}", "ru": "{name} — {type}"},
    "when": {"uz": "{span} ({days} kun)", "ru": "{span} ({days} дн.)"},
    "note": {"uz": "Izoh: {note}", "ru": "Комментарий: {note}"},
    "left": {"uz": "Qoldiq: {days} kun", "ru": "Остаток: {days} дн."},
    "page": {"uz": "Kabinetda: {link}", "ru": "В кабинете: {link}"},
    "b.yes": {"uz": "✅ Tasdiqlash", "ru": "✅ Одобрить"},
    "b.no": {"uz": "Rad etish", "ru": "Отклонить"},
    "b.back": {"uz": "‹ Orqaga", "ru": "‹ Назад"},
    "why": {"uz": "Nega rad etilmoqda? Sabab xodimga boradi.", "ru": "Почему отклоняете? Причину увидит сотрудник."},
    "approved": {"uz": "✅ Tasdiqlandi: {who}, {span}.", "ru": "✅ Одобрено: {who}, {span}."},
    "rejected": {"uz": "Rad etildi: {who}, {span}.\nSabab: {why}", "ru": "Отклонено: {who}, {span}.\nПричина: {why}"},
    "decided": {"uz": "Bu soʻrov allaqachon koʻrib chiqilgan ({status}).", "ru": "Эта заявка уже рассмотрена ({status})."},
    "gone": {"uz": "Soʻrov topilmadi.", "ru": "Заявка не найдена."},
    "stale": {"uz": "Bu tugma eskirgan.", "ru": "Эта кнопка устарела."},
    "no.rights": {"uz": "Bu soʻrovni hal qilish huquqingiz yoʻq.", "ru": "У вас нет права решать эту заявку."},
    "private": {"uz": "Faqat bot bilan shaxsiy chatda.", "ru": "Только в личном чате с ботом."},
    "list": {"uz": "Kutilayotgan taʼtil soʻrovlari:", "ru": "Заявки на отпуск, ждущие решения:"},
    "list.none": {"uz": "Kutilayotgan taʼtil soʻrovi yoʻq.", "ru": "Заявок на отпуск, ждущих решения, нет."},
    "e.approved": {"uz": "✅ Taʼtil soʻrovingiz tasdiqlandi: {type}, {span} ({days} kun).",
                   "ru": "✅ Ваша заявка на отпуск одобрена: {type}, {span} ({days} дн.)."},
    "e.added": {"uz": "🗓 HR sizga taʼtil qoʻshdi: {type}, {span} ({days} kun).",
                "ru": "🗓 HR оформил вам отпуск: {type}, {span} ({days} дн.)."},
    "e.rejected": {"uz": "Taʼtil soʻrovingiz rad etildi: {type}, {span}.\nSabab: {why}",
                   "ru": "Ваша заявка на отпуск отклонена: {type}, {span}.\nПричина: {why}"},
    "e.cancelled": {"uz": "Taʼtilingiz bekor qilindi: {type}, {span}.", "ru": "Ваш отпуск отменён: {type}, {span}."},
    "status.APPROVED": {"uz": "tasdiqlangan", "ru": "одобрена"},
    "status.REJECTED": {"uz": "rad etilgan", "ru": "отклонена"},
    "status.CANCELLED": {"uz": "bekor qilingan", "ru": "отменена"},
}


def say(key: str, lang: str, **kw: Any) -> str:
    words = TEXT[key]
    return (words.get(lang) or words["uz"]).format(**kw)


def lang_of(person: Optional[Dict[str, Any]], default: str = "uz") -> str:
    lang = str((person or {}).get("language") or default or "uz")
    return lang if lang in ("uz", "ru") else "uz"


def _clip(text: Any, limit: int) -> str:
    one = " ".join(str(text or "").split())
    return one if len(one) <= limit else one[: limit - 1].rstrip() + "…"


def span(start: date, end: date, lang: str) -> str:
    """«12–19 dekabr», «28 noyabr – 3 dekabr», «5 dekabr»; the year only when it is not this one."""
    months = MONTHS.get(lang) or MONTHS["uz"]
    year = "" if start.year == end.year == timezone.localdate().year else f" {end.year}"
    if start == end:
        return f"{start.day} {months[start.month - 1]}{year}"
    if (start.year, start.month) == (end.year, end.month):
        return f"{start.day}–{end.day} {months[end.month - 1]}{year}"
    return f"{start.day} {months[start.month - 1]} – {end.day} {months[end.month - 1]}{year}"


def _days(value: Any) -> str:
    f = float(value)
    return str(int(f)) if f.is_integer() else f"{f:g}"


def short_name(p: EmployeeProfile) -> str:
    return _clip(p.full_name, 60) or "—"


# ------------------------------------------------------------------ who may decide (code, never the words)
def _profile_of(telegram_id: Any) -> Optional[EmployeeProfile]:
    key = str(telegram_id or "").strip()
    if not key.isdigit():
        return None
    return (EmployeeProfile.objects.filter(employee__telegram_id=int(key), employee__status="active", status__in=LIVE)
            .first())


def decider(person: Optional[Dict[str, Any]], telegram_id: Any) -> Optional[HrCaller]:
    """The HR scope of the person pressing, when they may decide leave: the owner and HR's approvers (company.yaml) —
    everyone; an HR web account with hr.time_off.edit bound to this Telegram on the staff list — its own scope (a
    manager: their direct reports). None for anyone else."""
    if person is None or telegram_id is None:
        return None
    own = _profile_of(telegram_id)
    if person.get("owner") or ({"hr", "*"} & set(person.get("approver_for") or [])):
        return HrCaller(own.web_user_id if own is not None else None, own, Scope.ALL, False)
    try:
        from hrapp.apps.hr.payroll.agent import web_account_of
        web = web_account_of(telegram_id)
    except Exception:  # noqa: BLE001 — no HR tables: nobody but the owner and the approvers
        web = None
    if not web:
        return None
    principal, caller = web
    if not principal.can(EDIT):
        return None
    return caller


def recipients(api: Any) -> List[Tuple[int, Dict[str, Any], HrCaller]]:
    """Everyone who may decide some leave and can be reached privately in the HR bot (the people of company.yaml and
    the staff list's bound accounts, each checked by `decider` and the bot's own rule, CompanyAPI.may_use)."""
    from hrapp.apps.staff.models import Employee
    ids: List[int] = []
    for p in api.people() or []:
        key = str(p.get("telegram_id") or "").strip()
        if key.isdigit():
            ids.append(int(key))
    ids += [int(t) for t in Employee.objects.filter(status="active", telegram_id__isnull=False)
            .values_list("telegram_id", flat=True)]
    out: List[Tuple[int, Dict[str, Any], HrCaller]] = []
    for tid in dict.fromkeys(ids):
        person = api.person_on(FRONT, tid)
        if person is None or not api.may_use(FRONT, person):
            continue
        caller = decider(person, tid)
        if caller is not None:
            out.append((tid, person, caller))
    return out


# ------------------------------------------------------------------ the messages
def _b(text: str, request_id: int, op: str, value: Any = None) -> Dict[str, str]:
    arg = f"{request_id}.{op}" + (f".{value}" if value is not None else "")
    return {"text": text[:64], "command": COMMAND, "arg": arg}


def buttons(row: LeaveRequest, lang: str) -> List[List[Dict[str, str]]]:
    return [[_b(say("b.yes", lang), row.id, "a"), _b(say("b.no", lang), row.id, "r")]]


def link(base: str) -> str:
    return f"{str(base or '').rstrip('/')}/hr/time-off/requests"


def summary(row: LeaveRequest, lang: str, base: str = "") -> str:
    lines = [say("new", lang), "",
             say("who", lang, name=short_name(row.employee), type=_clip(row.leave_type.name, 60)),
             say("when", lang, span=span(row.date_from, row.date_to, lang), days=_days(row.total_days))]
    if row.note.strip():
        lines.append(say("note", lang, note=_clip(row.note, 300)))
    balance = LeaveBalance.objects.filter(employee=row.employee, leave_type=row.leave_type,
                                          period_year=row.date_from.year).first()
    if balance is not None and float(balance.entitled_days or 0) > 0:
        lines.append(say("left", lang, days=_days(balance.days)))
    if base:
        lines.append(say("page", lang, link=link(base)))
    return "\n".join(lines)[:3800]


def _employee_text(event: LeaveRequestEvent, lang: str) -> Optional[str]:
    row = event.request
    kw = {"type": _clip(row.leave_type.name, 60), "span": span(row.date_from, row.date_to, lang), "days": _days(row.total_days)}
    if event.to_status == RequestStatus.APPROVED:
        first = row.events.order_by("at", "id").first()
        by_hr = first is not None and first.by_id is not None and first.by_id != row.employee.web_user_id
        return say("e.added" if by_hr else "e.approved", lang, **kw)
    if event.to_status == RequestStatus.REJECTED:
        return say("e.rejected", lang, why=_clip(event.comment, 300) or "—", **kw)
    if event.to_status == RequestStatus.CANCELLED and event.by_id is not None and event.by_id != row.employee.web_user_id:
        return say("e.cancelled", lang, **kw)       # HR cancelled it; one's own cancel needs no message
    return None


def tell_pending(tell: Callable[..., bool], api: Any, base: str = "", default_lang: str = "uz") -> int:
    """The minute job (hr-desk): each untold event of the last two days — a new request to its deciders, a decision to
    the employee. Returns how many messages went."""
    went = 0
    since = timezone.now() - FRESH
    with transaction.atomic():
        events = list(LeaveRequestEvent.objects.select_for_update(skip_locked=True, of=("self",))
                      .filter(told_at__isnull=True, at__gte=since)
                      .select_related("request__employee__employee", "request__leave_type").order_by("id")[:30])
        people: Optional[List[Tuple[int, Dict[str, Any], HrCaller]]] = None
        for event in events:
            row = event.request
            told = 0
            done = True
            if event.to_status == RequestStatus.PENDING:
                if row.status == RequestStatus.PENDING:
                    if people is None:
                        people = recipients(api)
                    for tid, person, caller in people:
                        if not caller.decides_for(row.employee) or not caller.visible().filter(id=row.employee_id).exists():
                            continue
                        lang = lang_of(person, default_lang)
                        if tell(tid, summary(row, lang, base), buttons(row, lang)):
                            told += 1
                    done = told > 0
            else:
                staff = getattr(row.employee, "employee", None)
                tid = getattr(staff, "telegram_id", None)
                if tid:
                    lang = lang_of(api.person_on(FRONT, tid), default_lang)
                    text = _employee_text(event, lang)
                    if text is not None:
                        told = 1 if tell(tid, text, None) else 0
                        done = told > 0
            event.tell_tries += 1
            if done or event.tell_tries >= MAX_TRIES:
                event.told_at = timezone.now()
            event.save(update_fields=["told_at", "tell_tries"])
            went += told
    return went


# ------------------------------------------------------------------ a press: /tatil <id>.<op>[.<value>]
def _say(text: str) -> Dict[str, Any]:
    return {"text": text, "buttons": [], "replace": True}


def waiting(caller: HrCaller, lang: str) -> Dict[str, Any]:
    rows = [r for r in LeaveRequest.objects.filter(status=RequestStatus.PENDING, employee__in=caller.visible())
            .select_related("employee", "leave_type").order_by("date_from")[:20] if caller.decides_for(r.employee)]
    if not rows:
        return {"text": say("list.none", lang), "buttons": []}
    return {"text": say("list", lang),
            "buttons": [[_b(f"{short_name(r.employee)} — {span(r.date_from, r.date_to, lang)}"[:60], r.id, "v")] for r in rows]}


def press(ctx: Dict[str, Any], base: str = "", default_lang: str = "uz") -> Dict[str, Any]:
    person, tid = ctx.get("person"), ctx.get("telegram_id")
    lang = lang_of(person, ctx.get("lang") or default_lang)
    if ctx.get("chat_kind") != "private":
        return {"text": say("private", lang), "buttons": []}
    caller = decider(person, tid)
    if caller is None:
        return {"text": say("no.rights", lang), "buttons": []}
    arg = str(ctx.get("arg") or "").strip()
    if not arg:
        return waiting(caller, lang)
    m = ARG.match(arg)
    if not m:
        return _say(say("stale", lang))
    request_id, op, value = int(m.group(1)), m.group(2), m.group(3)
    row = (LeaveRequest.objects.select_related("employee", "leave_type").filter(id=request_id, employee__in=caller.visible())
           .first())
    if row is None or not caller.decides_for(row.employee):
        return _say(say("gone", lang) if row is None else say("no.rights", lang))
    who, when = short_name(row.employee), span(row.date_from, row.date_to, lang)
    if row.status != RequestStatus.PENDING:
        return _say(say("decided", lang, status=say("status." + row.status, lang) if ("status." + row.status) in TEXT
                        else row.status.lower()))
    if op == "v":
        return {"text": summary(row, lang, base), "buttons": buttons(row, lang), "replace": True}
    if op == "r" and value is None:
        reasons = [[_b(words.get(lang) or words["uz"], row.id, "r", i)] for i, words in enumerate(REASONS)]
        return {"text": summary(row, lang) + "\n\n" + say("why", lang),
                "buttons": reasons + [[_b(say("b.back", lang), row.id, "v")]], "replace": True}
    try:
        if op == "a":
            services.decide(caller, row.id, RequestStatus.APPROVED, {}, caller.user_id)
            return _say(say("approved", lang, who=who, span=when))
        if op == "r" and value is not None and int(value) < len(REASONS):
            why = REASONS[int(value)].get(lang) or REASONS[int(value)]["uz"]
            services.decide(caller, row.id, RequestStatus.REJECTED, {"comment": why}, caller.user_id)
            return _say(say("rejected", lang, who=who, span=when, why=why))
    except HrError as exc:
        return _say(str(exc))
    return _say(say("stale", lang))
