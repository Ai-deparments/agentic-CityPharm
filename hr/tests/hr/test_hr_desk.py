"""The HR desk (2026-11-19, the owner: «сделай чтобы он всё мог мне давать и читать: от ЗП до сотрудников, давомат и даже
резерв, полностью»): the owner — and HR's approvers, and HR web accounts with the page's permission — read candidates and
the reserve with contacts, resume, the recruiter's dialog and outreach status, employees with contacts, each person's pay
and attendance; anybody else, a group, or a run nobody asked gets a refusal from the code (hrapp/apps/hr/agents/full.py,
marketplace/packages/hr-desk). One search finds a candidate by words of their resume. «write to candidate» drafts and
approves the first message for the owner, and asks for an approval for someone who may read but not decide. The
platform's masking still hides the values from the model and gives the owner the real ones. «suhbat oʻtkaz» is an
interview, not «отказ». Every name and number here is invented."""

from __future__ import annotations

import contextlib
import importlib.util
import json
from datetime import date
from pathlib import Path
from typing import Any, Dict, List, Optional

import pytest

from hrapp.apps.hr.agents import full, style
from hrapp.apps.hr.attendance.models import AttendanceRecord
from hrapp.apps.hr.core.models import EmployeeProfile
from hrapp.apps.hr.payroll.models import PayrollPeriod, PayrollRecord
from hrapp.apps.hr.recruitment.yollash import outreach
from hrapp.apps.hr.recruitment.yollash_models import BotChat, OutreachMessage, OutreachStatus
from hrapp.apps.staff.models import Employee

pytestmark = pytest.mark.django_db

ROOT = Path(__file__).resolve().parents[2]
OWNER = {"name": "Egasi", "telegram_id": 1001, "owner": True}
HR_APPROVER = {"name": "Kadrlar", "telegram_id": 1002, "approver_for": ["hr"], "can_ask": ["hr"]}
STRANGER = {"name": "Sotuvchi", "telegram_id": 1003, "can_ask": ["hr"]}
PHONE = "+998901112233"


@pytest.fixture
def world():
    staff = Employee.objects.create(full_name="Dilshod Testov", position="Kassir", status="active", phone=PHONE,
                                    telegram_id=5005)
    p = EmployeeProfile.objects.create(employee=staff, first_name="Dilshod", last_name="Testov",
                                       work_email="dilshod@example.uz", hired_at=date(2025, 3, 1))
    period = PayrollPeriod.objects.create(period_start=date(2026, 10, 1), period_end=date(2026, 10, 31), status="CALCULATED")
    PayrollRecord.objects.create(period=period, employee=p, base_salary=600_000_000, actual=600_000_000,
                                 gross=650_000_000, total_deductions=50_000_000, net=600_000_000, worked_days=22)
    AttendanceRecord.objects.create(employee=p, work_date=date(2026, 11, 3), kind="LATE", logged_min=420)
    AttendanceRecord.objects.create(employee=p, work_date=date(2026, 11, 4), kind="ON_TIME", logged_min=480)
    cand = outreach._reserve_card(origin="TELEGRAM", ref="tg:ishchilar:77", url="https://t.me/ishchilar/77",
                                  first_name="Behzod Rezervov", headline="Sotuv menejeri",
                                  skills="1C, kassa, mijozlar bilan ishlash", city="Toshkent",
                                  summary="Elektronika doʻkonida 4 yil sotuvchi boʻlganman, noutbuk va planshetlarni yaxshi bilaman",
                                  username="behzod_rez", user_id=7007, phone="+998 93 444 55 66")
    BotChat.objects.create(telegram_user_id=7007, chat_id=7007, consent_at=cand.created_at,
                           data={"talk": [{"by": "bot", "text": "Salom! Eʼloningizni koʻrdim", "at": "2026-11-18 10:00"},
                                          {"by": "person", "text": "ha qiziq", "at": "2026-11-18 10:05"}]})
    return {"profile": p, "candidate": cand}


# ------------------------------------------------------------------ who may read
def test_the_owner_reads_salary_staff_contacts_attendance_and_the_reserve(world):
    acc = full.access(OWNER, "payroll")
    assert isinstance(acc, full.Access) and acc.everyone
    pay = full.payroll(acc, period="2026-10")
    assert pay["records"][0]["employee"] == "Dilshod Testov" and pay["records"][0]["net_som"] == 6_000_000
    staff = full.staff_list(full.access(OWNER, "staff"))
    assert staff["employees"][0]["phone"] == PHONE and staff["employees"][0]["work_email"] == "dilshod@example.uz"
    att = full.attendance(full.access(OWNER, "attendance"), date_from="2026-11-01", date_to="2026-11-30")
    assert att["summary"][0]["LATE"] == 1 and att["days"][0]["kind"] == "LATE"
    card = full.candidate(full.access(OWNER, "recruitment"), "Behzod")
    assert card["phone"] == "+998 93 444 55 66" and card["telegram_username"] == "behzod_rez"
    assert card["pool"] == "reserve" and "noutbuk" in card["resume"] and card["source"] == "TELEGRAM"
    assert [d["by"] for d in card["dialog"]] == ["recruiter", "candidate"]
    assert "age" not in card and "gender" not in card                         # never a reason, never given
    one = full.person(full.access(OWNER, "staff"), "Testov")
    assert one["base_salary_som"] is None or isinstance(one["base_salary_som"], int)
    assert one["payslips"][0]["gross_som"] == 6_500_000


def test_an_hr_approver_reads_too_but_a_stranger_a_group_and_nobody_do_not(world):
    assert isinstance(full.access(HR_APPROVER, "payroll"), full.Access)
    for asker in (STRANGER, None, dict(OWNER, in_group=True)):
        for section in full.SECTIONS:
            out = full.access(asker, section)
            assert isinstance(out, dict) and out["refused"] is True, (asker, section)


def test_the_package_tools_refuse_a_stranger_and_answer_the_owner(world):
    app = FakeApp(STRANGER)
    for name, kw in (("hr_payroll", {"period": "2026-10"}), ("hr_staff", {}), ("hr_attendance", {}),
                     ("hr_candidate", {"who": "Behzod"}), ("hr_search", {"words": "noutbuk"}),
                     ("write_to_candidate", {"who": "Behzod"})):
        out = app.tools[name](**kw)
        assert out.get("refused") is True, name
        assert PHONE not in json.dumps(out, ensure_ascii=False) and "Behzod" not in json.dumps(out, ensure_ascii=False)
    owner = FakeApp(OWNER)
    assert owner.tools["hr_payroll"](period="2026-10")["records"][0]["net_som"] == 6_000_000
    assert owner.tools["hr_candidates"](pool="reserve")["candidates"][0]["phone"] == "+998 93 444 55 66"
    assert OutreachMessage.objects.count() == 0


# ------------------------------------------------------------------ search
def test_search_finds_a_candidate_by_words_of_the_resume(world):
    out = FakeApp(OWNER).tools["hr_search"](words="planshet sotuvchi")
    assert [c["candidate"] for c in out["candidates"]] == ["Behzod Rezervov"]
    assert "resume" in out["candidates"][0]["matched_in"]
    assert full.search(full.access(OWNER, "staff"), "kassir")["employees"][0]["employee"] == "Dilshod Testov"


# ------------------------------------------------------------------ write to a candidate
def test_the_owner_writes_to_a_candidate_draft_approved_at_once(world):
    out = FakeApp(OWNER).tools["write_to_candidate"](who="@behzod_rez")
    assert out["done"] is True and out["status"] == OutreachStatus.APPROVED
    msg = OutreachMessage.objects.get()
    assert msg.candidate_id == world["candidate"].id and msg.status == OutreachStatus.APPROVED and msg.approved_at
    assert msg.hozir_at is not None                     # a person said «write»: not held by the night (27.11)


def test_someone_who_may_read_but_not_decide_gets_a_platform_approval_then_it_runs(world, monkeypatch):
    reader = {"name": "Kuzatuvchi", "telegram_id": 1004}
    monkeypatch.setattr(full, "access", lambda asker, section: full.Access(False, caller=None, principal=None))
    app = FakeApp(reader)
    out = app.tools["write_to_candidate"](who="K-%d" % world["candidate"].id)
    assert out["status"] == "needs_approval" and app.engine.proposed == [("hr-desk:write_to_candidate",
                                                                          {"who": "K-%d" % world["candidate"].id})]
    assert OutreachMessage.objects.count() == 0                               # nothing drafted until a person approves
    from hrapp.runtime import acting
    with acting.calling("hr.recruiter", 12, "Egasi"):                         # the engine runs the approved call
        done = app.tools["write_to_candidate"](who="K-%d" % world["candidate"].id)
    assert done["done"] is True and OutreachMessage.objects.get().status == OutreachStatus.APPROVED
    assert OutreachMessage.objects.get().hozir_at is not None


# ------------------------------------------------------------------ the words and the style
def test_suhbat_otkaz_is_an_interview_never_a_rejection():
    for lang in ("en", "uz"):
        text = style.for_agent(lang)
        assert "suhbat otkaz" in text and "«отказ»" in text and "write_to_candidate" in text
    assert "NEVER the Russian «отказ»" in style.INTERVIEW_WORDS["en"]
    app = FakeApp(OWNER)
    said = app.contexts[0]({"id": "hr.head", "department": "hr"}, "unga yoz va suhbat otkaz")
    assert "conduct" in said or "o'tkazish" in said
    assert app.contexts[0]({"id": "hr.onboarding", "department": "hr"}, "x") is None
    assert app.contexts[0]({"id": "savdo.head", "department": "savdo"}, "x") is None


def test_the_style_carries_no_names_or_numbers():
    import re
    text = json.dumps([style.TO_STAFF, style.DESK, style.INTERVIEW_WORDS], ensure_ascii=False)
    assert not re.search(r"\d{5,}", text)


# ------------------------------------------------------------------ the package wired to a fake engine
class FakeEngine:
    lang = "uz"

    def __init__(self, asker: Optional[Dict[str, Any]]) -> None:
        self._asker = asker
        self.proposed: List[tuple] = []

    def asker(self):
        return self._asker

    def propose(self, ref, args):
        self.proposed.append((ref, args))
        return {"status": "needs_approval", "approval_id": 12, "message": "sent for approval"}


class FakeStore:
    @contextlib.contextmanager
    def using(self):
        yield "default"


class FakeApp:
    def __init__(self, asker: Optional[Dict[str, Any]]) -> None:
        self.engine, self.store = FakeEngine(asker), FakeStore()
        self.tools: Dict[str, Any] = {}
        self.contexts: List[Any] = []
        spec = importlib.util.spec_from_file_location("hr_desk_provider", ROOT / "marketplace/packages/hr-desk/provider.py")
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
