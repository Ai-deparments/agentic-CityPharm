"""The payroll agent's own tools (payroll v2, 2026-11-17), served by the package marketplace/packages/hr-payroll-desk.

Decision 017 holds here as for every HR agent: what reaches the model is anonymized aggregates only — counts, statuses,
the catalog's rules, totals over at least `MIN_GROUP` people — never a person's name, number or money (decisions
017/018). The one per-person answer, a payslip explained, never goes through the model or to a group: it is sent by
`app.tell` as a private message to the person who asked, and only when their web account may see that payslip (the
same permission and scope as the HR pages: hr.payroll.view within their scope; SELF = their own). The model gets
{sent, lines} back.

Changing a period's state is a write tool: `payroll_calculate` runs only on a person's approval (the engine saves the
exact call; `acting.current()` names the approval) and only DRAFT → CALCULATED or a recalculation; freezing and paying
stay with people on the web page.
"""

from __future__ import annotations

from datetime import date
from typing import Any, Callable, Dict, List, Optional

from django.db.models import Count, Sum

from hrapp.apps.hr.access import HrCaller, HrError, caller_for
from hrapp.apps.hr.agents.data import MIN_GROUP, clean
from hrapp.apps.hr.core.models import EmployeeProfile, Scope

from . import calc, services, v2
from .models import (AdjustmentKind, AdjustmentStatus, AdjustmentType, Advance, AdvanceStatus, PayrollAdjustment, PayrollPeriod,
                     PayrollRecord, PeriodStatus)

EVERYONE = HrCaller(None, None, Scope.ALL, True)             # the agent's own aggregate reads: all, never one person


# ------------------------------------------------------------------ periods
def _find_period(value: Any) -> Optional[PayrollPeriod]:
    """A period by its id, "YYYY-MM" (the period holding that month's first day) or "YYYY-MM-DD"; "" = the latest."""
    text = str(value or "").strip()
    if not text:
        return PayrollPeriod.objects.order_by("-period_start").first()
    if text.isdigit():
        return PayrollPeriod.objects.filter(id=int(text)).first()
    try:
        day = date.fromisoformat(text + "-01" if len(text) == 7 else text)
    except ValueError:
        return None
    return PayrollPeriod.objects.filter(period_start__lte=day, period_end__gte=day).order_by("period_start").first()


def _head(p: PayrollPeriod) -> dict:
    return {"period_ref": p.id, "month": p.period_start.strftime("%Y-%m"), "start": p.period_start.isoformat(),
            "end": p.period_end.isoformat(), "status": p.status, "closed": p.immutable,
            # changed after its calculation (0007_payroll_fix): the figures are old until it is recalculated
            "stale": p.stale, "stale_reasons": list(p.stale_reasons) if p.stale else None}


def _sum_if_group(n: int, value: int) -> Optional[int]:
    """A total about fewer than MIN_GROUP people is one person's money in disguise: withheld (None)."""
    return value if n >= MIN_GROUP else None


# ------------------------------------------------------------------ tools
def payroll_status(period: Any = None) -> dict:
    """The salary sheet first (Ish haqi jadvali, 03.12: where a month is paid and closed — sheet_agent): a month's state,
    people, totals over ≥ 3 people, per department, what needs attention; the older payroll periods only when the
    company still has them (`periods` / `legacy_period`)."""
    from . import sheet_agent
    legacy = PayrollPeriod.objects.exists()
    if not legacy or sheet_agent.has_sheet():
        if period not in (None, ""):
            out = sheet_agent.month_status(period)
            if legacy and "error" not in out:
                p = _find_period(period)
                if p is not None:
                    out["legacy_period"] = _legacy_status(p)
            return out
        out = {"sheet_months": sheet_agent.months_overview()}
        if legacy:
            out["periods"] = [{**_head(p), "people": p.records.count()} for p in PayrollPeriod.objects.order_by("-period_start")[:6]]
        return clean(out)
    return _legacy(period)


def _legacy_status(p: PayrollPeriod) -> dict:
    agg = PayrollRecord.objects.filter(period=p).aggregate(n=Count("id"), gross=Sum("gross"), net=Sum("net"))
    n = agg["n"] or 0
    return {**_head(p), "people": n, "gross_total": _sum_if_group(n, agg["gross"] or 0),
            "net_total": _sum_if_group(n, agg["net"] or 0), "unit": "minor (1/100 so'm)"}


def _legacy(period: Any = None) -> dict:
    """The older payroll periods (PayrollPeriod), for a company without the sheet."""
    if period not in (None, ""):
        p = _find_period(period)
        if p is None:
            return {"error": "no such period (YYYY-MM, YYYY-MM-DD or its id)"}
        agg = PayrollRecord.objects.filter(period=p).aggregate(n=Count("id"), gross=Sum("gross"), net=Sum("net"))
        n = agg["n"] or 0
        summary = v2.period_summary(EVERYONE, p.id)
        return clean({**_head(p), "people": n, "gross_total": _sum_if_group(n, agg["gross"] or 0),
                      "net_total": _sum_if_group(n, agg["net"] or 0), "unit": "minor (1/100 so'm)",
                      "attention": [{"code": w["code"], "count": w["count"]} for w in summary["warnings"]],
                      "withheld": None if n >= MIN_GROUP else f"totals are withheld under {MIN_GROUP} people"})
    rows = []
    for p in PayrollPeriod.objects.order_by("-period_start")[:6]:
        rows.append({**_head(p), "people": p.records.count()})
    return clean({"periods": rows})


def payroll_adjustments(period: Any = None) -> dict:
    """The fines and bonuses catalog (each one's rule), the lateness, KPI and seniority rules, and for a period how many
    fines, bonuses and corrections there are (sums only over ≥ 3 people); open advances and debts the same way."""
    rules = v2.rules_json()
    out: Dict[str, Any] = {
        "catalog": [{"kind": t.kind, "label_uz": t.label, "label_ru": t.label_ru, "method": t.method, "fixed_amount": t.amount,
                     "percent": str(t.percent.normalize()), "only_some_roles": bool(t.allowed_roles), "active": t.active}
                    for t in AdjustmentType.objects.order_by("position", "id")],
        "rules": {"sales_percent": rules["sales"] and {"enabled": rules["sales"]["enabled"], "percent": rules["sales"]["percent"]},
                  "kpi_tiers": [{"min_sales": t["minSales"], "percent": t["percent"]} for t in rules["kpiTiers"]],
                  "seniority": [{"months": r["months"], "amount": r["amount"], "repeat": r["repeat"]} for r in rules["seniority"]],
                  "lateness": {k: rules["lateness"][k] for k in ("enabled", "unit", "amount", "graceMinutes", "monthlyCap")}},
        "unit": "minor (1/100 so'm)",
    }
    p = _find_period(period) if period not in (None, "") else None
    if period not in (None, "") and p is None:
        return {"error": "no such period (YYYY-MM, YYYY-MM-DD or its id)"}
    if p is not None:
        kinds = []
        for kind in (AdjustmentKind.FINE, AdjustmentKind.BONUS, AdjustmentKind.CORRECTION):
            qs = PayrollAdjustment.objects.filter(period=p, kind=kind, status=AdjustmentStatus.ACTIVE)
            people = qs.values("employee_id").distinct().count()
            total = qs.aggregate(t=Sum("effective_amount"))["t"] or 0
            kinds.append({"kind": kind, "events": qs.count(), "people": people, "effect_total": _sum_if_group(people, total)})
        out["period"] = {**_head(p), "events": kinds,
                         "automatic_lateness_fines": PayrollAdjustment.objects.filter(period=p, source="ATTENDANCE",
                                                                                     status=AdjustmentStatus.ACTIVE).count()}
    open_adv = Advance.objects.filter(status=AdvanceStatus.OPEN)
    people = open_adv.values("employee_id").distinct().count()
    repaid = sum(r for r in open_adv.annotate(r=Sum("repayments__amount")).values_list("r", flat=True) if r)
    principal = open_adv.aggregate(t=Sum("principal"))["t"] or 0
    out["open_advances_and_debts"] = {"count": open_adv.count(), "people": people,
                                      "balance_total": _sum_if_group(people, principal - repaid)}
    return clean(out)


def payroll_calculate(period: Any, dry_run: bool = False, approved: Callable[[], bool] = lambda: False) -> dict:
    """Calculate (or recalculate) a DRAFT or CALCULATED period — only on a person's approval. Never freezes or pays."""
    p = _find_period(period)
    if p is None:
        return {"error": "no such period (YYYY-MM, YYYY-MM-DD or its id)"}
    if p.immutable:
        return {"error": f"the period {p.period_start:%Y-%m} is {p.status}: closed months are read-only; a correction goes into the next open period on the web page"}
    people = services.eligible(p).count()
    if dry_run:
        verb = "Qayta hisoblash" if p.status == PeriodStatus.CALCULATED else "Hisoblash"
        verb_ru = "Пересчитать" if p.status == PeriodStatus.CALCULATED else "Рассчитать"
        return {"preview": f"{verb}: {p.period_start:%Y-%m} ({p.status} → CALCULATED), {people} xodim. Muzlatish va toʻlash — faqat odam, sahifada.\n"
                           f"{verb_ru}: {p.period_start:%Y-%m} ({p.status} → CALCULATED), сотрудников: {people}. Заморозка и выплата — только человек на странице.",
                "pinned": {"period": str(p.id)}}
    if not approved():
        return {"error": "a period is calculated only on a person's approval; nothing was changed"}
    try:
        done = services.transition(p.id, "calculate")
    except HrError as exc:
        return {"error": str(exc)}
    summary = v2.period_summary(EVERYONE, done.id)
    return clean({**_head(done), "people": done.records.count(), "calculated": True,
                  "attention": [{"code": w["code"], "count": w["count"]} for w in summary["warnings"]]})


# ------------------------------------------------------------------ one payslip, explained privately
def web_account_of(telegram_id: Any):
    """The web account (and its HR scope) of the person who asked: their bound Telegram account on the staff list →
    their HR record → its web account. None when any link is missing or the account is switched off."""
    from hrapp.apps.staff.models import Employee
    key = str(telegram_id or "").strip()
    if not key.isdigit():
        return None
    staff = Employee.objects.filter(telegram_id=int(key), status="active").first()     # someone who left: nothing
    profile = EmployeeProfile.objects.filter(employee=staff).select_related("web_user").first() if staff else None
    user = profile.web_user if profile is not None else None
    if user is None or user.status != "active":
        return None
    person = user.principal()
    return person, caller_for(person)


def _find_employee(caller: HrCaller, who: str) -> List[EmployeeProfile]:
    from hrapp import sheets
    k = sheets.key(who)
    if not k:
        return []
    found = []
    for emp in caller.visible().only("id", "first_name", "last_name", "legacy_id", "work_email"):
        if k in {sheets.key(emp.full_name), sheets.key(emp.legacy_id), sheets.key(str(emp.id)), sheets.key(emp.work_email)} - {""}:
            found.append(emp)
    return found


def payslip_text(record: PayrollRecord, lang: str) -> str:
    ru = lang == "ru"
    cur = "сум" if ru else "soʻm"
    emp, p = record.employee, record.period
    head = (f"Расчётный лист: {emp.full_name}, {p.period_start:%Y-%m} ({p.status})" if ru
            else f"Hisob-varaq: {emp.full_name}, {p.period_start:%Y-%m} ({p.status})")
    out = [head, ""]
    if record.actual or record.base_salary:          # a base split by days says how (as the frozen payslip's base line)
        out.append(f"• {'Основной оклад' if ru else 'Asosiy maosh'}: {calc.som(record.actual)} {cur} — "
                   + (((record.base_reason_ru or record.base_reason) or f"рабочих дней: {record.worked_days}") if ru
                      else (record.base_reason or f"{record.worked_days} ish kuni")))
    for l in sorted(record.lines.all(), key=lambda l: (l.position, l.id)):
        label = (l.label_ru or l.label) if ru else l.label
        reason = (l.reason_ru or l.reason) if ru else l.reason
        sign = "−" if l.amount < 0 else "+"
        out.append(f"{sign} {label}: {calc.som(abs(l.amount))} {cur}" + (f" — {reason}" if reason else ""))
    out += ["", f"{'Начислено' if ru else 'Jami hisoblangan'}: {calc.som(record.gross)} {cur}",
            f"{'Удержано' if ru else 'Ushlab qolingan'}: {calc.som(record.total_deductions)} {cur}",
            f"{'К выплате' if ru else 'Qoʻlga'}: {calc.som(record.net)} {cur}"]
    return "\n".join(out)


def payroll_explain_payslip(employee: str, period: Any, asker: Optional[dict], tell: Callable[[Any, str], bool], lang: str = "uz") -> dict:
    """Explain one person's payslip, line by line with the reasons, to the person who asked — privately, never in the
    answer. Only for a web account allowed to see it (hr.payroll.view within its scope; SELF = one's own)."""
    if not asker or not asker.get("telegram_id"):
        return {"error": "a payslip is explained only to the person who asked, in a private message; nobody asked here"}
    found = web_account_of(asker.get("telegram_id"))
    if found is None:
        return {"error": "the person who asked has no active HR web account linked to their Telegram account: they read payslips on the HR page"}
    person, caller = found
    if not person.can("hr.payroll.view"):              # as on the HR pages: no payroll permission, no payslip — not even one's own
        return {"error": "the asker's HR web account has no payroll permission"}
    matches = _find_employee(caller, employee)         # within their scope: SELF = their own, TEAM = their team, ALL = anyone
    if not matches:
        return {"error": "no such person among those the asker may see"}
    if len(matches) > 1:
        return {"error": f"{len(matches)} people match: ask with the employee number"}
    emp = matches[0]
    qs = PayrollRecord.objects.filter(employee=emp, period__status__in=[PeriodStatus.CALCULATED, PeriodStatus.FROZEN, PeriodStatus.PAID])
    if period not in (None, ""):
        p = _find_period(period)
        if p is None:
            return {"error": "no such period (YYYY-MM, YYYY-MM-DD or its id)"}
        qs = qs.filter(period=p)
    record = qs.select_related("period", "employee").prefetch_related("lines").order_by("-period__period_start").first()
    if record is None:
        return {"error": "no calculated payslip for that person and period"}
    text = payslip_text(record, lang if lang in ("uz", "ru") else "uz")
    sent = bool(tell(asker["telegram_id"], text))
    if not sent:
        return {"sent": False, "error": "the private message could not be sent (the person has not opened the bot?)"}
    return {"sent": True, "privately": True, "lines": record.lines.count() + (1 if record.actual or record.base_salary else 0),
            "month": record.period.period_start.strftime("%Y-%m"),
            "say": "sent to the person who asked as a private message; the amounts are not repeated here or in any group"}
