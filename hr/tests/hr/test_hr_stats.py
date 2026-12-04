"""hr_stats (2026-11-26, the owner: «HR агент должен уметь давать ПОЛНУЮ статистику руководству HR: сотрудники,
вакансии, уроки»): marketplace/packages/hr-desk/stat.py counts every number in code — staff (statuses, filials,
departments, hired / left, turnover, probation, attendance, the pay fund), vacancies (the funnel per vacancy,
conversion, sources, interviews) and lessons (passed / weak / in progress / not started, scores, progress, overdue, per
course, per department, per person) — for a period and filters; rights per section are the cabinet's, and pay sums only
for someone with the payroll right. Every name here is invented."""

from __future__ import annotations

import contextlib
import importlib.util
import json
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Dict, Optional

import pytest
import yaml
from django.utils import timezone

from hrapp.apps.hr.access import HrCaller
from hrapp.apps.hr.attendance.models import AttendanceRecord
from hrapp.apps.hr.core.models import Department, EmployeeProfile, JobTitle, Office
from hrapp.apps.hr.onboarding.models import Lesson, LessonQuestion
from hrapp.apps.hr.payroll.models import PayrollProfile
from hrapp.apps.hr.recruitment.models import Candidate, CandidateActivity, Job, RecruitmentStage
from hrapp.apps.hr.recruitment.yollash_models import CandidateCard, InterviewSession
from hrapp.apps.staff.models import Employee

pytestmark = pytest.mark.django_db

ROOT = Path(__file__).resolve().parents[2]
PKG = ROOT / "marketplace/packages/hr-desk"
OWNER = {"name": "Egasi", "telegram_id": 1001, "owner": True}
HR_HEAD = {"name": "HR rahbar", "telegram_id": 2002}           # an HR web account: rights come from its permissions
STRANGER = {"name": "Sotuvchi", "telegram_id": 1003, "can_ask": ["hr"]}


def _load(name):
    spec = importlib.util.spec_from_file_location(f"test_hr_stats_{name}", PKG / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


cabinet = _load("cabinet")
stat = _load("stat")


@pytest.fixture(autouse=True)
def _demo(monkeypatch):
    monkeypatch.setenv("HR_ONEC_MODE", "demo")


def web_account(monkeypatch, *perms):
    """HR_HEAD's Telegram bound to a web account (scope ALL) holding exactly these page permissions."""
    principal = SimpleNamespace(id=77, realm="staff", can=lambda key: key in perms)
    caller = HrCaller(77, None, "ALL", False)
    from hrapp.apps.hr.payroll import agent
    monkeypatch.setattr(agent, "web_account_of",
                        lambda tid: (principal, caller) if str(tid) == str(HR_HEAD["telegram_id"]) else None)


# ------------------------------------------------------------------ the invented company
@pytest.fixture
def today():
    return stat._today()


@pytest.fixture
def world(today):
    chil, yun = Office.objects.create(name="Chilonzor filiali"), Office.objects.create(name="Yunusobod filiali")
    sav, omb = Department.objects.create(key="savdo", name="Savdo"), Department.objects.create(key="ombor", name="Ombor")
    sot, omj = JobTitle.objects.create(name="Sotuvchi"), JobTitle.objects.create(name="Omborchi")
    people = {}
    rows = (("Anvar", chil, sav, sot, "ACTIVE", date(2025, 1, 1)),
            ("Barno", yun, sav, sot, "PROBATION", today - timedelta(days=80)),      # probation ends in 10 days
            ("Charos", chil, omb, omj, "PROBATION", today - timedelta(days=100)),   # 90 days are over: still PROBATION
            ("Doniyor", yun, omb, omj, "ACTIVE", today - timedelta(days=5)),        # hired in the period
            ("Eldor", chil, sav, sot, "INACTIVE", date(2025, 3, 1)),                # left in the period
            ("Feruza", yun, sav, sot, "ON_LEAVE", date(2024, 6, 1)))
    for first, office, dep, job, status, hired in rows:
        left = status == "INACTIVE"
        st = Employee.objects.create(full_name=f"{first} Sinov", position="", status="left" if left else "active",
                                     start_date=hired, end_date=(today - timedelta(days=3)) if left else None)
        emp = EmployeeProfile.objects.create(employee=st, first_name=first, last_name="Sinov", hired_at=hired,
                                             office=office, department=dep, job_title=job, status=status)
        PayrollProfile.objects.create(employee=emp, base_salary=5_000_000 * 100)
        people[first] = emp
    for d in (today - timedelta(days=2), today - timedelta(days=1)):
        AttendanceRecord.objects.create(employee=people["Anvar"], work_date=d, kind="LATE", status="APPROVED")
        AttendanceRecord.objects.create(employee=people["Doniyor"], work_date=d, kind="ON_TIME", status="APPROVED")
    AttendanceRecord.objects.create(employee=people["Feruza"], work_date=today - timedelta(days=1), kind="ABSENT",
                                    status="APPROVED")
    return people


def period(today):
    return {"date_from": (today - timedelta(days=10)).isoformat(), "date_to": today.isoformat()}


# ------------------------------------------------------------------ staff
def test_staff_numbers_statuses_filials_hired_left_turnover_probation_attendance(world, today):
    with cabinet.read_only():
        out = stat.stats(cabinet, OWNER, section="xodimlar", **period(today))
    s = out["staff"]
    assert s["headcount"] == 5 and s["left_total_inactive"] == 1
    assert s["by_status"] == {"ACTIVE": 2, "PROBATION": 2, "ON_LEAVE": 1}
    assert s["by_filial"] == {"Yunusobod filiali": 3, "Chilonzor filiali": 2}
    assert s["by_department"] == {"Savdo": 3, "Ombor": 2}
    assert s["hired_in_period"]["count"] == 1 and s["hired_in_period"]["people"][0]["name"] == "Doniyor Sinov"
    assert s["left_in_period"]["count"] == 1 and s["left_in_period"]["people"][0]["name"] == "Eldor Sinov"
    t = s["turnover"]
    assert (t["left"], t["headcount_at_start"], t["headcount_at_end"], t["percent"]) == (1, 5, 5, 20.0)
    p = s["probation"]
    assert p["on_probation"] == 2
    assert [r["name"] for r in p["ending_within_14_days"]["people"]] == ["Barno Sinov"]
    assert p["ending_within_14_days"]["people"][0]["days_left"] == 10
    assert [r["name"] for r in p["already_over_still_probation"]["people"]] == ["Charos Sinov"]
    a = s["attendance"]
    assert a["day_records"]["LATE"] == 2 and a["day_records"]["ABSENT"] == 1 and a["day_records"]["ON_TIME"] == 2
    assert a["people_late"] == 1 and a["most_late"] == [{"name": "Anvar Sinov", "days": 2}]
    assert a["late_share_pct"] == 50.0
    assert any("PROBATION" in x for x in out["signals"]) and any("left in the period" in x for x in out["signals"])
    assert "vacancies" not in out and "lessons" not in out


def test_staff_filters_by_filial_and_department_as_the_person_says_them(world, today):
    with cabinet.read_only():
        chil = stat.stats(cabinet, OWNER, section="staff", filial="chilonzor", **period(today))["staff"]
        omb = stat.stats(cabinet, OWNER, section="staff", department="ombor", **period(today))["staff"]
        bad = stat.stats(cabinet, OWNER, section="staff", filial="Samarqand", **period(today))["staff"]
    assert chil["filters"] == {"filial": "Chilonzor filiali"} and chil["headcount"] == 2
    assert omb["filters"] == {"department": "Ombor"} and omb["headcount"] == 2
    assert "error" in bad and "Chilonzor filiali" in bad["filial_options"]


def test_the_pay_fund_is_the_pay_sheets_own_total_for_the_owner(world, today):
    with cabinet.read_only():
        out = stat.stats(cabinet, OWNER, section="staff", period="oy")
        sheet = cabinet.pay_sheet(cabinet.access(OWNER, "payroll"), today.strftime("%Y-%m"), rows=False)
    fund = out["staff"]["payroll_fund"]
    assert fund["month"] == today.strftime("%Y-%m")
    assert fund["totals"]["qolga"] == sheet["totals"]["qolga"] and fund["totals"]["qolga"] > 0
    assert fund["people"] == sheet["people"] == 5


# ------------------------------------------------------------------ rights
def test_without_the_payroll_right_no_sum_at_all(world, today, monkeypatch):
    web_account(monkeypatch, "hr.personal_info.view", "hr.attendance.view", "hr.recruitment.view", "hr.checklists.view")
    with cabinet.read_only():
        out = stat.stats(cabinet, HR_HEAD, **period(today))
    fund = out["staff"]["payroll_fund"]
    assert fund == {"hidden": "no payroll right: sums are not shown"}
    text = json.dumps(out, ensure_ascii=False)
    assert "qolga" not in text and "oklad" not in text and "500000" not in text
    assert out["staff"]["headcount"] == 5 and "lessons" in out and "vacancies" in out
    web_account(monkeypatch, "hr.personal_info.view", "hr.payroll.view")
    with cabinet.read_only():
        paid = stat.stats(cabinet, HR_HEAD, section="staff", **period(today))
    assert paid["staff"]["payroll_fund"]["totals"]["qolga"] > 0
    assert paid["staff"]["attendance"] == {"hidden": "no attendance right (hr.attendance.view)"}


def test_each_section_on_its_own_right_and_strangers_groups_nobody_are_refused(world, today, monkeypatch):
    web_account(monkeypatch, "hr.checklists.view")                  # lessons only
    with cabinet.read_only():
        out = stat.stats(cabinet, HR_HEAD, **period(today))
    assert out["staff"]["refused"] is True and out["vacancies"]["refused"] is True
    assert "people_with_lessons" in out["lessons"]
    assert out["lessons"]["materials"] == {"hidden": "no materials right (hr.settings.view)"}   # the Materials page's
    for asker in (STRANGER, None, dict(OWNER, in_group=True)):
        with cabinet.read_only():
            got = stat.stats(cabinet, asker)
        assert got.get("refused") is True and "staff" not in got, asker


# ------------------------------------------------------------------ vacancies
@pytest.fixture
def hiring(world, today):
    applied, _ = RecruitmentStage.objects.get_or_create(kind="APPLIED", defaults={"name": "Applied", "sort_order": 0})
    talk = RecruitmentStage.objects.create(name="Suhbat", kind="CUSTOM", sort_order=5)
    hired, _ = RecruitmentStage.objects.get_or_create(kind="HIRED", defaults={"name": "Hired", "sort_order": 90})
    rejected, _ = RecruitmentStage.objects.get_or_create(kind="REJECTED", defaults={"name": "Rejected", "sort_order": 99})
    now = timezone.now()
    sot = Job.objects.create(title="Sotuvchi", office="Chilonzor filiali", department="Savdo", quantity=2,
                             closing_date=today - timedelta(days=1), status="ACTIVE")
    omb = Job.objects.create(title="Omborchi", office="Yunusobod filiali", department="Ombor", status="ACTIVE")
    Job.objects.create(title="Kassir", office="Chilonzor filiali", department="Savdo", status="CLOSED")
    Job.objects.filter(id__in=[sot.id, omb.id]).update(created_at=now - timedelta(days=20))

    def cand(first, job, stage, origin, days_ago, score=None, decision=""):
        c = Candidate.objects.create(job=job, stage=stage, first_name=first, last_name="Nomzodov",
                                     phone="+998901112233", applied_at=today - timedelta(days=days_ago))
        CandidateCard.objects.create(candidate=c, origin=origin, score=score, decision=decision,
                                     decided_at=now if decision else None)
        return c
    c1 = cand("Nodira", sot, applied, "BOT", 2, score=80)
    c2 = cand("Otabek", sot, talk, "HH", 3)
    c3 = cand("Pulat", sot, hired, "TELEGRAM", 20)
    cand("Rano", sot, rejected, "MANUAL", 4, decision="REJECTED")
    cand("Sardor", None, applied, "HH", 1)                                        # the reserve
    CandidateActivity.objects.create(candidate=c3, job=sot, kind="STAGE_MOVED", to_stage=hired, at=now - timedelta(days=1))
    InterviewSession.objects.create(candidate=c1, job=sot, status="DONE", started_at=now - timedelta(days=1))
    InterviewSession.objects.create(candidate=c2, job=sot, status="ACTIVE", started_at=now - timedelta(days=2))
    return {"sot": sot, "omb": omb}


def test_vacancies_funnel_conversion_sources_interviews_counts_only(hiring, today):
    with cabinet.read_only():
        out = stat.stats(cabinet, OWNER, section="vakansiyalar", **period(today))
    v = out["vacancies"]
    assert v["vacancies"]["total"] == 3 and v["vacancies"]["open"] == 2
    assert v["vacancies"]["by_status"] == {"ACTIVE": 2, "CLOSED": 1}
    assert v["vacancies"]["people_needed_on_open"] == 3
    sot = next(r for r in v["vacancy_rows"] if r["title"] == "Sotuvchi")
    assert sot["candidates"] == 4 and sot["hired"] == 1 and sot["rejected"] == 1 and sot["interviewed"] == 2
    assert sot["by_stage"] == {"Applied": 1, "Suhbat": 1, "Hired": 1, "Rejected": 1}
    assert sot["conversion_to_hire_pct"] == 25.0 and sot["days_open"] == 20 and sot["days_to_first_hire"] == 19
    funnel = {f["stage"]: f["candidates"] for f in v["open_vacancies_candidates_by_current_stage"]}
    assert funnel["Applied"] == 1 and funnel["Suhbat"] == 1 and funnel["Hired"] == 1
    p = v["period"]
    assert p["candidates_added"] == 4                                  # Nodira, Otabek, Rano, Sardor (Pulat is older)
    assert p["sources_added"] == {"hh": 2, "bot": 1, "hr_manual": 1}
    assert p["interviews_started"] == 2 and p["interviews_by_status"] == {"ACTIVE": 1, "DONE": 1}
    assert p["interviewed_candidates_avg_card_score"] == 80.0 and p["hired"] == 1 and p["rejected"] == 1
    assert v["reserve"] == 1
    assert any("Sotuvchi" in s and "closing date" in s for s in out["signals"])
    assert any("Omborchi" in s and "no candidates" in s for s in out["signals"])
    text = json.dumps(out, ensure_ascii=False)
    for name in ("Nodira", "Otabek", "Pulat", "Rano", "Sardor", "Nomzodov", "+99890"):
        assert name not in text                                          # no candidate's name or contact


def test_vacancies_by_filial_leave_the_reserve_out(hiring, today):
    with cabinet.read_only():
        v = stat.stats(cabinet, OWNER, section="vacancies", filial="yunusobod", **period(today))["vacancies"]
    assert v["filters"] == {"filial": "Yunusobod filiali"} and v["vacancies"]["total"] == 1
    assert v["period"]["candidates_added"] == 0 and "reserve" not in v


# ------------------------------------------------------------------ lessons
@pytest.fixture
def lessons(world):
    now = timezone.now()
    p = world

    def lesson(who, title, status, **kw):
        return Lesson.objects.create(employee=p[who], title=title, duration_minutes=60, status=status, **kw)
    lesson("Anvar", "Kassa asoslari", "done", score=90, passed=True, finished_at=now - timedelta(days=1))
    lesson("Barno", "Kassa asoslari", "done", score=50, passed=False, finished_at=now - timedelta(days=2))
    lesson("Charos", "Ombor qoidalari", "active", ends_at=now - timedelta(hours=30))
    test = lesson("Doniyor", "Ombor qoidalari", "testing", test_ends_at=now + timedelta(hours=1))
    for i in range(4):
        LessonQuestion.objects.create(lesson=test, seq=i + 1, text=f"Savol {i}", reference="x",
                                      verdict="correct" if i < 2 else "")
    waiting = lesson("Feruza", "Kassa asoslari", "waiting", waiting_reason="no_telegram")
    Lesson.objects.filter(id=waiting.id).update(assigned_at=now - timedelta(days=3))
    return p


def test_lessons_passed_weak_progress_overdue_per_course_and_department(lessons, today):
    with cabinet.read_only():
        out = stat.stats(cabinet, OWNER, section="darslar", **period(today))
    d = out["lessons"]
    assert d["people_with_lessons"] == 5
    assert d["people_by_latest_lesson"] == {"passed": 1, "weak": 1, "in_progress": 2, "not_started": 1,
                                            "cancelled": 0, "no_score": 0}
    assert d["lessons"]["avg_score"] == 70.0 and d["lessons"]["pass_rate_pct"] == 50.0
    assert d["lessons"]["avg_progress_pct"] == 50.0                    # 100, 100, 0, 50, 0
    assert d["overdue"]["count"] == 2
    assert {r["name"] for r in d["overdue"]["people"]} == {"Charos Sinov", "Feruza Sinov"}
    kassa = next(c for c in d["by_course"] if c["title"] == "Kassa asoslari")
    assert (kassa["assigned"], kassa["passed"], kassa["weak"], kassa["not_started"], kassa["avg_score"]) == (3, 1, 1, 1, 70.0)
    deps = {g["department"]: g for g in d["by_department"]}
    assert deps["Ombor"]["in_progress"] == 2 and deps["Savdo"]["people"] == 3 and deps["Savdo"]["weak"] == 1
    assert {r["name"] for r in d["not_passed_latest"]["people"]} == {"Barno Sinov", "Charos Sinov", "Doniyor Sinov",
                                                                     "Feruza Sinov"}
    assert d["period"]["finished"] == 2 and d["period"]["passed"] == 1 and d["period"]["weak"] == 1
    assert any("overdue" in s for s in out["signals"])
    assert list(out)[:2] == ["how_to_answer", "signals"]                # first: what the engine's cut never loses
    assert out["lessons"]["materials"]["all_active"] == 0


def test_a_lesson_of_someone_who_left_is_not_overdue(lessons, today):
    Lesson.objects.create(employee=lessons["Eldor"], title="Kassa asoslari", duration_minutes=60, status="active",
                          ends_at=timezone.now() - timedelta(days=5))
    with cabinet.read_only():
        d = stat.stats(cabinet, OWNER, section="lessons", **period(today))["lessons"]
    assert d["overdue"]["count"] == 2 and "Eldor Sinov" not in {r["name"] for r in d["overdue"]["people"]}


def test_a_long_answer_is_shortened_to_fit_and_says_so(hiring, today):
    for i in range(60):
        Job.objects.create(title=f"Vakansiya raqam {i} uzun nom bilan " + "x" * 80, office="Chilonzor filiali",
                           department="Savdo", status="ACTIVE")
    with cabinet.read_only():
        out = stat.stats(cabinet, OWNER, **period(today))
    text = json.dumps(out, ensure_ascii=False)
    assert len(text) <= stat.ANSWER_CHARS and list(out)[:2] == ["how_to_answer", "signals"]
    assert out["vacancies"]["vacancies"]["total"] == 63                  # the totals stay whole
    assert len(out["vacancies"]["vacancy_rows"]) <= stat.VACANCY_CAP and "vacancy_rows_note" in out["vacancies"]


def test_a_section_that_fails_does_not_break_the_next_one(world, today, monkeypatch):
    from django.db import connection

    def broken(*a, **k):
        with connection.cursor() as c:
            c.execute("SELECT * FROM no_such_table_here")
    monkeypatch.setattr(stat, "vacancies", broken)
    with cabinet.read_only():
        out = stat.stats(cabinet, OWNER, **period(today))
    assert "error" in out["vacancies"] and out["staff"]["headcount"] == 5 and "people_with_lessons" in out["lessons"]


def test_lessons_of_one_person_and_one_department(lessons, today):
    with cabinet.read_only():
        one = stat.stats(cabinet, OWNER, section="lessons", who="Barno", **period(today))["lessons"]
        omb = stat.stats(cabinet, OWNER, section="lessons", department="Ombor", **period(today))["lessons"]
    assert one["filters"]["who"] == "Barno Sinov" and one["person_lessons"][0]["score"] == 50
    assert one["people_by_latest_lesson"]["weak"] == 1 and one["people_with_lessons"] == 1
    assert omb["people_with_lessons"] == 2 and omb["people_by_latest_lesson"]["in_progress"] == 2


# ------------------------------------------------------------------ the period
@pytest.mark.parametrize("word,start,end", [
    ("", date(2026, 11, 1), date(2026, 11, 26)), ("oy", date(2026, 11, 1), date(2026, 11, 26)),
    ("bugun", date(2026, 11, 26), date(2026, 11, 26)), ("сегодня", date(2026, 11, 26), date(2026, 11, 26)),
    ("kecha", date(2026, 11, 25), date(2026, 11, 25)), ("hafta", date(2026, 11, 23), date(2026, 11, 26)),
    ("otgan_hafta", date(2026, 11, 16), date(2026, 11, 22)), ("o'tgan oy", date(2026, 10, 1), date(2026, 10, 31)),
    ("прошлый месяц", date(2026, 10, 1), date(2026, 10, 31)), ("yil", date(2026, 1, 1), date(2026, 11, 26)),
    ("2026-09", date(2026, 9, 1), date(2026, 9, 30)), ("30", date(2026, 10, 28), date(2026, 11, 26)),
    ("7 kun", date(2026, 11, 20), date(2026, 11, 26)), ("14 дней", date(2026, 11, 13), date(2026, 11, 26)),
])
def test_the_period_words(word, start, end):
    got = stat.period_of(word, today=date(2026, 11, 26))
    assert (got["from"], got["to"]) == (start, end)


def test_own_dates_win_and_a_wrong_period_says_so():
    got = stat.period_of("oy", "2026-11-20", "2026-11-10", today=date(2026, 11, 26))
    assert (got["from"], got["to"]) == (date(2026, 11, 10), date(2026, 11, 20))
    assert "error" in stat.period_of("bir zamonlar", today=date(2026, 11, 26))
    for vague in ("3 oy", "2 hafta", "Q3", "last 2 weeks"):                 # never read as a number of days
        assert "error" in stat.period_of(vague, today=date(2026, 11, 26)), vague
    only_end = stat.period_of("", "", "2026-09-15", today=date(2026, 11, 26))
    assert (only_end["from"], only_end["to"]) == (date(2026, 9, 1), date(2026, 9, 15))
    assert "error" in stat.stats(cabinet, OWNER, section="moliya")


# ------------------------------------------------------------------ wired into the package and the agent
class FakeEngine:
    lang = "uz"

    def __init__(self, asker: Optional[Dict[str, Any]]) -> None:
        self._asker = asker

    def asker(self):
        return self._asker


class FakeStore:
    @contextlib.contextmanager
    def using(self):
        yield "default"


class FakeApp:
    config = {"probation_days": 60}

    def __init__(self, asker):
        self.engine, self.store = FakeEngine(asker), FakeStore()
        self.tools: Dict[str, Any] = {}
        self.contexts: list = []
        spec = importlib.util.spec_from_file_location("hr_desk_provider_stats", PKG / "provider.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        module.register(self)

    def tool(self, name):
        def deco(fn):
            self.tools[name] = fn
            return fn
        return deco

    def context(self, fn):
        self.contexts.append(fn)
        return fn


def test_the_tool_is_wired_granted_and_taught(world, today):
    app = FakeApp(OWNER)
    out = app.tools["hr_stats"](section="staff", **period(today))
    assert out["staff"]["probation"]["days"] == 60                       # the package's config
    assert {r["name"] for r in out["staff"]["probation"]["already_over_still_probation"]["people"]} == \
        {"Barno Sinov", "Charos Sinov"}
    assert EmployeeProfile.objects.count() == 6                          # read only
    assert FakeApp(STRANGER).tools["hr_stats"]().get("refused") is True
    pkg = yaml.safe_load((PKG / "package.yaml").read_text())
    assert "hr_stats" in pkg["grants"]["hr.head"] and "hr_stats" in pkg["grants"]["hr.payroll"]
    assert any(t["name"] == "hr_stats" for t in pkg["tools"])
    guide = app.contexts[0]({"department": "hr", "id": "hr.head"}, "")
    assert "hr_stats" in guide and "statistika" in guide
    head = yaml.safe_load((ROOT / "marketplace/departments/hr/agents/head.yaml").read_text())
    for lang in ("en", "uz"):
        assert "hr_stats" in head["prompt"][lang] and "30" in head["prompt"][lang]
